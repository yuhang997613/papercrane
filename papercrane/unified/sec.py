# sec.py - NT-like management & permission kernel for papercrane.unified
# Accounts + groups + privileges + access tokens + DACL/ACE + Security
# Reference Monitor + integrity levels + object registry + audit log.
from __future__ import annotations
import base64
import hashlib
import hmac
import json
import os
import secrets
import struct
import threading
import time
from pathlib import Path
from ._util import read_json, write_json, now_iso


def _b32decode(s):
    """Decode a (possibly unpadded / spaced) base32 secret."""
    s = ''.join(str(s).upper().split())
    if '=' not in s:
        s += '=' * ((8 - len(s) % 8) % 8)
    return base64.b32decode(s)


def _totp(secret_b32, t=None, digits=6, step=30):
    """RFC 6238 TOTP code (HMAC-SHA1, dynamic truncation, no deps)."""
    if t is None:
        t = time.time()
    counter = int(float(t)) // int(step)
    msg = struct.pack('>Q', counter)
    digest = hmac.new(_b32decode(secret_b32), msg, hashlib.sha1).digest()
    o = digest[-1] & 0x0f
    val = ((digest[o] & 0x7f) << 24 | digest[o + 1] << 16
           | digest[o + 2] << 8 | digest[o + 3])
    return '%0*d' % (int(digits), val % (10 ** int(digits)))


def _verify_totp(secret_b32, code, window=1, t=None, step=30):
    """Accept the presented code if it matches a step in [-window, window]."""
    if t is None:
        t = time.time()
    presented = str(code).strip().replace(' ', '')
    if not presented:
        return False
    base = int(float(t)) // int(step)
    for off in range(-int(window), int(window) + 1):
        if _totp(secret_b32, (base + off) * int(step), step=step) \
                == presented:
            return True
    return False


def _parse_expiry(v):
    """Normalize expiry input to epoch-seconds float (or None).

    Accepts None, a numeric epoch (int/float or numeric string), an ISO
    'YYYY-MM-DDTHH:MM:SS' string, or a bare 'YYYY-MM-DD' date."""
    if v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip()
    if not s:
        return None
    if 'T' in s:
        try:
            return time.mktime(time.strptime(s, '%Y-%m-%dT%H:%M:%S'))
        except ValueError:
            pass
    try:
        return float(s)
    except ValueError:
        pass
    try:
        return time.mktime(time.strptime(s, '%Y-%m-%d'))
    except ValueError:
        pass
    raise SecError('invalid expiry: %r (use ISO YYYY-MM-DDTHH:MM:SS or '
                   'epoch seconds)' % (v,))


R_READ, R_WRITE, R_EXEC, R_DELETE, R_MANAGE = 1, 2, 4, 8, 16
R_FULL = 31
RIGHTS = {'READ': R_READ, 'WRITE': R_WRITE, 'EXECUTE': R_EXEC,
          'DELETE': R_DELETE, 'MANAGE': R_MANAGE, 'FULL': R_FULL}

PRIVILEGES = ['SeChangeNotify', 'SeSecurity', 'SeAudit', 'SeManage',
              'SeBackup', 'SeRestore', 'SeAssignPrimaryToken',
              'SeShutdown', 'SeTcb']
PRIV_GROUPS = {
    'Administrators': ['SeManage', 'SeSecurity', 'SeAudit', 'SeBackup',
                       'SeRestore', 'SeShutdown', 'SeAssignPrimaryToken',
                       'SeTcb'],
    'Users': ['SeChangeNotify'],
    'Agents': ['SeChangeNotify'],
    'Guests': [],
}
INTEGRITY = {'SYSTEM': 4, 'Administrators': 4, 'Users': 2, 'Guests': 1}

# Built-in demo credentials shipped for the bootstrap ADMIN/USER/GUEST
# accounts. Never stored as plaintext; only ever compared by hashing the
# credential against the account's salt (see SecKernel._demo_cred_match).
DEMO_CREDS = ('admin', 'user', 'guest')


class SecError(Exception):
    pass


class AccessToken:
    """Subject identity after a successful logon (NT token analogue)."""

    def __init__(self, uid, groups, privileges, integrity=2, is_system=False):
        self.uid = uid
        self.groups = list(groups)
        self.privileges = set(privileges)
        self.integrity = int(integrity)
        self.is_system = bool(is_system)

    def principals(self):
        out = {'user:' + self.uid}
        out.update('group:' + g for g in self.groups)
        return out

    def has_priv(self, priv):
        return priv in self.privileges

    def to_dict(self):
        return {'uid': self.uid, 'groups': self.groups,
                'privileges': sorted(self.privileges),
                'integrity': self.integrity, 'is_system': self.is_system}

    def __repr__(self):
        return 'Token(%s, groups=%s, integrity=%d)' % (
            self.uid, self.groups, self.integrity)


class SecKernel:
    """Security kernel: accounts, logon, object registry, SRM, audit."""

    def __init__(self, root, boot=True, habits_dir=None, anchor=None,
                 extra_anchors=None):
        self.root = Path(root)
        # optional habit-fingerprint store for login-risk (ELNN) gating
        self._habits_dir = (Path(habits_dir) if habits_dir is not None
                            else None)
        (self.root / 'objects').mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        # C2: additional out-of-band anchors (paths), resolved once;
        # env PC_SEAL_ANCHOR_EXTRA holds os.pathsep-joined extra paths.
        self._extra_anchors = []
        if extra_anchors:
            self._extra_anchors = [Path(a) for a in extra_anchors]
        elif os.environ.get('PC_SEAL_ANCHOR_EXTRA'):
            self._extra_anchors = [Path(a) for a in os.environ.get(
                'PC_SEAL_ANCHOR_EXTRA').split(os.pathsep) if a]
        # C1: integrity verification cache (invalidated by every _seal)
        self._iv_cache = {'ts': 0.0, 'ok': None, 'tampered': None}
        self._acct = self.root / 'accounts.json'
        self._pol = self.root / 'policy.json'
        self._aud = self.root / 'audit.jsonl'
        self._seal_key = self.root / 'seal.key'
        self._seal_rec = self.root / 'seal.json'
        self._ev = 0
        # out-of-band integrity anchor, resolved once at construction
        # (explicit > PC_SEAL_ANCHOR env > sibling of the store root) so a
        # mid-session env change cannot silently redirect the anchor.
        self._anchor = self._resolve_anchor(anchor)
        # C2: extra out-of-band anchors (paths); env PC_SEAL_ANCHOR_EXTRA
        self._extra_anchors = []
        if extra_anchors:
            self._extra_anchors = [Path(a) for a in extra_anchors]
        elif os.environ.get('PC_SEAL_ANCHOR_EXTRA'):
            self._extra_anchors = [Path(a) for a in os.environ.get(
                'PC_SEAL_ANCHOR_EXTRA').split(os.pathsep) if a]
        # C1: integrity verification cache (invalidated by every _seal)
        self._iv_cache = {'ts': 0.0, 'ok': None}
        if boot:
            self._boot()

    def _default_policy(self):
        return {'password_min_len': 4, 'max_fail_attempts': 5,
                'lockout_seconds': 60, 'audit': True,
                'integrity_cache_s': 1.0,
                'owner_full_control': True, 'default_integrity': 2,
                'name': 'papercrane-nt',
                # --- security-kernel extensions (NT-like) ---
                'password_max_age_days': 0,
                'account_expiry_enabled': True,
                'totp_window': 1,
                'login_2fa': 'off',
                'habit_risk_threshold': 0.35,
                # --- lockdown / integrity extensions ---
                'integrity_check_on_logon': False,
                'integrity_enforce': False,
                'enforce_must_change': False,
                'demo_passwords_denied': False}

    def policy(self, key=None):
        pol = read_json(self._pol, self._default_policy())
        if key is None:
            return pol
        return pol.get(key, self._default_policy().get(key))

    def set_policy(self, **kw):
        pol = read_json(self._pol, self._default_policy())
        pol.update(kw)
        write_json(self._pol, pol)
        self._seal()
        return pol

    def _boot(self):
        acct = read_json(self._acct)
        if acct is None:
            acct = {'users': {}, 'groups': {}}
            for g, privs in PRIV_GROUPS.items():
                acct['groups'][g] = {'sid': 'S-1-5-32-PC-' + g,
                                     'privileges': privs,
                                     'members': []}
            acct['users']['SYSTEM'] = {'sid': 'S-1-5-18', 'pw': None,
                                       'salt': '', 'groups': [],
                                       'integrity': 4, 'created': now_iso(),
                                       'fails': 0, 'locked_until': 0,
                                       'expires_at': None,
                                       'password_changed_at': time.time(),
                                       'totp_enabled': False,
                                       'totp_secret': None,
                                       'must_change': False}
            for name, pw, groups in (
                    ('ADMIN', 'admin', ['Administrators', 'Users']),
                    ('USER', 'user', ['Users']),
                    ('GUEST', 'guest', ['Guests'])):
                salt = secrets.token_hex(8)
                acct['users'][name] = {'sid': 'S-1-5-21-PC-0-' + name,
                                       'pw': self._hash(pw, salt),
                                       'salt': salt, 'groups': groups,
                                       'integrity': 2,
                                       'created': now_iso(), 'fails': 0,
                                       'locked_until': 0,
                                       'expires_at': None,
                                       'password_changed_at': time.time(),
                                       'totp_enabled': False,
                                       'totp_secret': None,
                                       'must_change': False}
                for g in groups:
                    if name not in acct['groups'][g]['members']:
                        acct['groups'][g]['members'].append(name)
            write_json(self._acct, acct)
            write_json(self._pol, self._default_policy())
            # fresh defaults are the integrity baseline
            self._seal()
        elif not self._seal_rec.exists():
            # pre-seal store (accounts.json already existed): restore the
            # out-of-band anchor record when present (self-heal), else
            # establish the baseline now so verify_integrity has something
            # to compare.
            if not self._restore_seal_from_anchor():
                self._seal()
        # Boot-time demo-credential warning: detection/reporting only, once
        # per boot, when policy still permits demo passwords and any account
        # is reachable with one. Never re-emitted on logon/lockdown.
        self._audit_demo_passwords_warning()

    def _audit_demo_passwords_warning(self):
        """Emit one 'security.demo_passwords' WARN audit event per boot.

        Fires only when policy 'demo_passwords_denied' is False (the
        default) and demo_risk_report() finds at least one account whose
        stored hash matches a demo credential. Purely diagnostic: no
        credential is logged and no behaviour changes."""
        if self.policy('demo_passwords_denied'):
            return
        report = self.demo_risk_report()
        if not report['demo_accounts']:
            return
        self._audit({'action': 'security.demo_passwords',
                     'decision': 'WARN',
                     'reason': 'demo credentials present',
                     'users': [a['user'] for a in report['demo_accounts']]})

    @staticmethod
    def _hash(pw, salt):
        import hashlib
        return hashlib.sha256((salt + pw).encode('utf-8')).hexdigest()

    def _acct_state(self):
        return read_json(self._acct, {'users': {}, 'groups': {}})

    def _save_acct(self, acct):
        write_json(self._acct, acct)
        self._seal()

    # ------------------------------------------------------------------
    # State-integrity sealing: HMAC-SHA256 tags over the canonical JSON of
    # accounts.json + policy.json + every objects/*.json. The seal key
    # lives out-of-band in seal.key; the per-part record lives in
    # seal.json AND is mirrored to an out-of-band anchor file
    # (explicit anchor > PC_SEAL_ANCHOR env > sibling of the store root).
    # Sealing detects (never prevents) direct-disk edits made around the
    # kernel; the anchor copy defeats wholesale record forgery without the
    # key and lets boot re-establish a lost seal.json (self-heal).
    # ------------------------------------------------------------------
    def _resolve_anchor(self, anchor):
        """Resolve the out-of-band seal-anchor path.

        Order: explicit anchor argument > PC_SEAL_ANCHOR env var (path
        string) > default '<root.parent>/.pc-anchor-' + sha256(root.name)
        first 12 hex chars."""
        if anchor is not None:
            return Path(anchor)
        env = (os.environ.get('PC_SEAL_ANCHOR') or '').strip()
        if env:
            return Path(env)
        h = hashlib.sha256(self.root.name.encode('utf-8')).hexdigest()[:12]
        return self.root.parent / ('.pc-anchor-' + h)

    def _atomic_write_json(self, path, obj):
        """Write a JSON file atomically (tmp sibling + os.replace)."""
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.parent / ('.' + path.name + '.tmp' + secrets.token_hex(4))
        tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1),
                       encoding='utf-8')
        os.replace(str(tmp), str(path))

    def _seal_key_bytes(self):
        """Return the 32-byte HMAC key, creating seal.key on first use."""
        if not self._seal_key.exists():
            self._seal_key.write_bytes(secrets.token_bytes(32))
        return self._seal_key.read_bytes()

    def _seal_candidates(self):
        """Store files (root-relative) that take part in the integrity seal."""
        rels = ['accounts.json']
        if self._pol.exists():
            rels.append('policy.json')
        for f in sorted((self.root / 'objects').glob('*.json')):
            rels.append(f.relative_to(self.root).as_posix())
        return rels

    def _canonical_bytes(self, path):
        """Deterministic seal input: sorted-keys, compact JSON, UTF-8."""
        obj = read_json(path)
        return json.dumps(obj, ensure_ascii=False, sort_keys=True,
                          separators=(',', ':')).encode('utf-8')

    def _seal(self):
        """Recompute and persist per-part HMAC-SHA256 tags for the store.

        Called automatically after every kernel mutation that writes
        accounts.json / policy.json / objects/*.json, and at boot after
        defaults are created, so seal.json always matches the last
        legitimately committed state. The identical record is mirrored to
        the out-of-band anchor; an anchor write failure is audited and
        ignored so the in-store seal is never corrupted by it."""
        with self._lock:
            self._iv_cache = {'ts': 0.0, 'ok': None}  # C1: invalidate cache
            key = self._seal_key_bytes()
            parts, concat = [], b''
            for rel in self._seal_candidates():
                canon = self._canonical_bytes(self.root / rel)
                tag = hmac.new(key, canon, hashlib.sha256).hexdigest()
                parts.append({'p': rel, 'h': tag})
                # length-prefixed canonical concatenation (unambiguous)
                concat += struct.pack('>I', len(canon)) + canon
            rec = {'parts': parts,
                   'h': hmac.new(key, concat, hashlib.sha256).hexdigest(),
                   'ts': now_iso()}
            # in-store record first: it must always reflect the last
            # legitimate commit even when the anchor mirror is unwritable.
            self._atomic_write_json(self._seal_rec, rec)
            try:
                self._atomic_write_json(self._anchor, rec)
            except Exception as exc:
                self._audit({'action': 'seal.anchor_write_failed',
                             'decision': 'DENY',
                             'reason': 'anchor write failed: %s' % exc,
                             'anchor': str(self._anchor)})
            return rec

    def _anchor_status(self):
        """Out-of-band anchor: path, presence, equality vs in-store record."""
        present = bool(self._anchor.exists())
        match = False
        if present and self._seal_rec.exists():
            try:
                match = (read_json(self._anchor) == read_json(self._seal_rec))
            except Exception:
                match = False
        return {'path': str(self._anchor), 'present': present,
                'match': match}

    def _restore_seal_from_anchor(self):
        """Boot self-heal: recreate a lost seal.json from the anchor.

        True only when the anchor held a parseable seal record and the
        restore write succeeded."""
        if not self._anchor.exists():
            return False
        try:
            rec = json.loads(self._anchor.read_text(encoding='utf-8'))
        except Exception:
            return False
        if not isinstance(rec, dict) or not isinstance(rec.get('parts'), list):
            return False
        self._atomic_write_json(self._seal_rec, rec)
        return True

    def session_risk(self, user):
        """E3: continuous session risk from the ELNN habit fingerprint."""
        nov = 1.0
        try:
            if self._habits_dir is not None:
                from .habits import HabitFingerprint
                hf = HabitFingerprint(self._habits_dir, user)
                nov, _an = hf.novelty_of('logon', otype='session')
        except Exception:
            nov = 1.0
        tier = 'low'
        if nov >= 0.55:
            tier = 'high'
        elif nov >= 0.25:
            tier = 'medium'
        return {'user': user, 'novelty': round(float(nov), 4), 'tier': tier}

    def verify_integrity(self, quiet=False):
        """Recompute the seal; report {'ok','checked','tampered','anchor'}.

        Detects any direct-disk change (add / remove / content edit) to
        accounts.json, policy.json or objects/*.json since the last seal
        and reports the out-of-band anchor status ('anchor': {'path',
        'present', 'match'}). With policy 'integrity_enforce' on, ok also
        turns False for a missing/mismatched anchor (fail-closed); with it
        off (default) the anchor is reported but ok reflects in-store
        tampering only. Records an 'integrity.verify' VIOLATION audit
        event when broken (suppressed when quiet=True)."""
        anchor = self._anchor_status()
        tampered = []
        if not self._seal_key.exists():
            tampered.append('seal.key')
        if not self._seal_rec.exists():
            tampered.append('seal.json')
        if tampered:
            res = {'ok': False, 'checked': 0,
                   'tampered': sorted(set(tampered)), 'anchor': anchor}
            if not quiet:
                self._audit({'action': 'integrity.verify',
                             'decision': 'VIOLATION',
                             'reason': 'seal record missing',
                             'tampered': res['tampered'], 'checked': 0,
                             'anchor': anchor})
            return res
        key = self._seal_key.read_bytes()
        stored = {}
        for p in (read_json(self._seal_rec, {}) or {}).get('parts', []):
            stored[p['p']] = p['h']
        checked = 0
        tampered = []
        for rel in self._seal_candidates():
            if rel not in stored:
                tampered.append(rel)      # file appeared out-of-band
                continue
            try:
                got = hmac.new(key, self._canonical_bytes(self.root / rel),
                               hashlib.sha256).hexdigest()
            except Exception:
                got = None                # unreadable / invalid JSON part
            checked += 1
            if got != stored[rel] and rel not in tampered:
                tampered.append(rel)
        for rel in stored:                # sealed part deleted on disk
            if rel not in tampered and not (self.root / rel).exists():
                tampered.append(rel)
        tampered = sorted(set(tampered))
        # C2: extra out-of-band anchors must all be present and matching
        anchors = [anchor]
        for ap in self._extra_anchors:
            am = {'path': str(ap), 'present': False, 'match': False}
            try:
                if ap.exists():
                    am['present'] = True
                    am['match'] = (read_json(ap, None)
                                   == read_json(self._seal_rec, None))
            except Exception:
                pass
            anchors.append(am)
        ok = not tampered
        if (bool(self.policy('integrity_enforce'))
                and any((not a['present'] or not a['match'])
                        for a in anchors)):
            ok = False                    # enforce on: fail closed
        res = {'ok': ok, 'checked': checked, 'tampered': tampered,
               'anchor': anchor, 'anchors': anchors}
        self._iv_cache = {'ts': time.time(), 'ok': ok}
        if not ok and not quiet:
            self._audit({'action': 'integrity.verify',
                         'decision': 'VIOLATION',
                         'reason': ('anchor mismatch' if not tampered
                                    else 'seal mismatch'),
                         'tampered': tampered, 'checked': checked,
                         'anchor': anchor})
        return res

    def check_enforced(self):
        """Blocking integrity gate for non-logon entry points (e.g. guard()).

        Returns True when policy 'integrity_enforce' is off, so default
        behaviour of every existing entry point is unchanged. When it is
        on, runs a quiet verify_integrity() and returns False (fail-closed)
        for any in-store tampering or a missing / mismatched out-of-band
        anchor. Callers decide the reaction - logon() audits 'integrity
        violation (enforced)' and raises SecError with code
        INTEGRITY_VIOLATION."""
        if not self.policy('integrity_enforce'):
            return True
        ttl = float(self.policy('integrity_cache_s') or 0.0)
        cache = getattr(self, '_iv_cache', {})
        if ttl > 0 and (time.time() - float(cache.get('ts', 0.0))) < ttl:
            return bool(cache.get('ok'))
        v = self.verify_integrity(quiet=True)
        ok = bool(v['ok'] and v['anchor']['present']
                  and v['anchor']['match'])
        for a in v.get('anchors', []):
            if not (a['present'] and a['match']):
                ok = False
        return ok

    def users(self):
        return sorted(self._acct_state()['users'].keys())

    def groups(self):
        g = self._acct_state()['groups']
        return {k: {'sid': v['sid'], 'privileges': v['privileges'],
                    'members': list(v['members'])} for k, v in g.items()}

    def _integrity_of(self, user):
        iv = [int(user.get('integrity', 2))]
        for g in user.get('groups', []):
            if g in INTEGRITY:
                iv.append(INTEGRITY[g])
        return max(iv)

    def _group_privs(self, acct, groups):
        privs = set()
        for g in groups:
            gr = acct['groups'].get(g)
            if gr:
                privs.update(gr.get('privileges', []))
        return sorted(privs)

    def logon(self, name, pw, second_factor=None):
        """Authenticate and build an AccessToken (NT logon analogue).

        Extensions: account expiry, password max age, and (when the
        login_2fa policy is 'auto' + habits are wired + TOTP enabled) a
        risk-based second factor. second_factor is a TOTP code."""
        # optional cold-path integrity gate (default off -> hot path skipped)
        if self.policy('integrity_check_on_logon'):
            v = self.verify_integrity()
            if not v['ok']:
                err = SecError('logon failed: state integrity violation')
                err.code = 'INTEGRITY_VIOLATION'
                raise err
        acct = self._acct_state()
        u = acct['users'].get(name)
        if u is None:
            self._audit({'action': 'logon', 'uid': name, 'decision': 'DENY',
                         'reason': 'unknown user'})
            raise SecError('logon failed: unknown user ' + name)
        if u.get('pw') is None and name != 'SYSTEM':
            raise SecError('logon failed: account disabled ' + name)
        # (enforce) blocking integrity gate BEFORE password verification
        # when policy 'integrity_enforce' is on (default off -> hot path
        # untouched). Fail-closed: in-store tamper OR missing/mismatched
        # out-of-band anchor denies even a correct credential.
        if not self.check_enforced():
            self._audit({'action': 'logon', 'uid': name,
                         'decision': 'DENY',
                         'reason': 'integrity violation (enforced)'})
            err = SecError('integrity violation: store tampered or anchor '
                           'missing')
            err.code = 'INTEGRITY_VIOLATION'
            raise err
        now = time.time()
        if u.get('locked_until', 0) > now:
            raise SecError('logon failed: account locked until %.0fs' %
                           (u['locked_until'] - now))
        if self._hash(str(pw), u['salt']) != u['pw']:
            u['fails'] = u.get('fails', 0) + 1
            if u['fails'] >= self.policy('max_fail_attempts'):
                u['locked_until'] = now + self.policy('lockout_seconds')
                u['fails'] = 0
                self._save_acct(acct)
                self._audit({'action': 'logon', 'uid': name,
                             'decision': 'DENY',
                             'reason': 'account locked (too many failures)'})
                raise SecError('logon failed: account locked')
            self._save_acct(acct)
            self._audit({'action': 'logon', 'uid': name, 'decision': 'DENY',
                         'reason': 'bad password'})
            raise SecError('logon failed: bad password for ' + name)
        u['fails'] = 0
        u['locked_until'] = 0
        self._save_acct(acct)
        # (A0) demo credentials denied once the hash matched; this must not
        # count toward lockout fails (they were reset above, never bumped).
        if (self.policy('demo_passwords_denied')
                and str(pw) in ('admin', 'user', 'guest')):
            self._audit({'action': 'logon', 'uid': name, 'decision': 'DENY',
                         'reason': 'demo password rejected'})
            raise SecError('logon failed: demo password rejected, change '
                           'required')
        # (A) account expiry
        if (self.policy('account_expiry_enabled') and u.get('expires_at')
                and now > float(u['expires_at'])):
            self._audit({'action': 'logon', 'uid': name, 'decision': 'DENY',
                         'reason': 'account expired'})
            raise SecError('logon failed: account expired ' + name)
        # (A) password maximum age
        pma = self.policy('password_max_age_days')
        pca = u.get('password_changed_at')
        if pma and pca is not None \
                and now > float(pca) + int(pma) * 86400:
            self._audit({'action': 'logon', 'uid': name, 'decision': 'DENY',
                         'reason': 'password expired'})
            raise SecError('logon failed: password expired, change required')
        # (C) login risk (ELNN habit novelty) + TOTP second factor
        reason = 'ok'
        if self._second_factor_required(name, u):
            if not second_factor:
                err = SecError('logon failed: second factor required for '
                               + name)
                err.code = 'SECOND_FACTOR_REQUIRED'
                self._audit({'action': 'logon', 'uid': name,
                             'decision': 'DENY',
                             'reason': 'second factor required'})
                raise err
            secret = u.get('totp_secret')
            if not secret or not _verify_totp(
                    secret, second_factor,
                    window=self.policy('totp_window'), t=now):
                err = SecError('logon failed: second factor denied for '
                               + name)
                err.code = 'SECOND_FACTOR_DENIED'
                self._audit({'action': 'logon', 'uid': name,
                             'decision': 'DENY',
                             'reason': 'second factor denied'})
                raise err
            reason = 'ok 2fa'
        # (D) mandatory password change gate (post-authentication)
        if u.get('must_change') and self.policy('enforce_must_change'):
            err = SecError('logon failed: password change required')
            err.code = 'PASSWORD_CHANGE_REQUIRED'
            self._audit({'action': 'logon', 'uid': name, 'decision': 'DENY',
                         'reason': 'password change required'})
            raise err
        privs = self._group_privs(acct, u['groups'])
        tok = AccessToken(name, u['groups'], privs,
                          self._integrity_of(u), name == 'SYSTEM')
        self._audit({'action': 'logon', 'uid': name, 'decision': 'ALLOW',
                     'reason': reason, 'token': tok.to_dict()})
        return tok

    def _second_factor_required(self, name, u):
        """Risk decision for login_2fa == 'auto'.

        Novelty comes from the ELNN habit fingerprint: 1.0 when the user
        has no profile yet. Requires a code when the account enabled TOTP
        and the logon looks novel (novelty == 1.0 or above threshold)."""
        pol = self.policy()
        if pol.get('login_2fa') != 'auto':
            return False
        if not u.get('totp_enabled'):
            return False
        if self._habits_dir is None:
            return False  # kernel not wired to a habit store -> skip risk
        novelty = 1.0
        try:
            from .habits import HabitFingerprint
            hf = HabitFingerprint(self._habits_dir, name)
            novelty, _anom = hf.novelty_of('logon', '-')
        except Exception:
            novelty = 1.0  # no usable profile -> treat as unknown (risky)
        if novelty is None:
            novelty = 1.0
        threshold = float(pol.get('habit_risk_threshold', 0.35))
        return novelty >= 1.0 or novelty > threshold

    def token(self, name):
        """Token without password check (SYSTEM bootstrap / tests)."""
        acct = self._acct_state()
        u = acct['users'].get(name)
        if u is None:
            raise SecError('no such user ' + name)
        privs = self._group_privs(acct, u['groups'])
        return AccessToken(name, u['groups'], privs, self._integrity_of(u),
                           name == 'SYSTEM')

    def create_user(self, name, pw, groups=None, min_len=None,
                    expires_at=None, must_change=False):
        """Create account enforcing the password policy (NT-like)."""
        if not name or len(name) < 2 or ':' in name:
            raise SecError('invalid user name: %r' % name)
        ml = min_len if min_len is not None else self.policy('password_min_len')
        if len(str(pw)) < ml:
            raise SecError('password too short (min %d)' % ml)
        acct = self._acct_state()
        if name in acct['users']:
            raise SecError('user exists: ' + name)
        salt = secrets.token_hex(8)
        groups = list(groups or ['Users'])
        acct['users'][name] = {'sid': 'S-1-5-21-PC-' + str(len(acct['users']) + 1)
                               + '-' + name, 'pw': self._hash(pw, salt),
                               'salt': salt, 'groups': groups, 'integrity': 2,
                               'created': now_iso(), 'fails': 0,
                               'locked_until': 0,
                               'expires_at': _parse_expiry(expires_at),
                               'password_changed_at': time.time(),
                               'totp_enabled': False, 'totp_secret': None,
                               'must_change': bool(must_change)}
        for g in groups:
            gr = acct['groups'].get(g)
            if gr is not None and name not in gr['members']:
                gr['members'].append(name)
        self._save_acct(acct)
        self._audit({'action': 'user.create', 'uid': name, 'decision': 'ALLOW',
                     'reason': 'account created'})
        return name

    def remove_user(self, name):
        acct = self._acct_state()
        u = acct['users'].pop(name, None)
        if u is None:
            raise SecError('no such user: ' + name)
        for g in acct['groups'].values():
            if name in g['members']:
                g['members'].remove(name)
        self._save_acct(acct)
        return True

    def passwd(self, name, new_pw, changed_at=None):
        acct = self._acct_state()
        u = acct['users'].get(name)
        if u is None:
            raise SecError('no such user: ' + name)
        if len(str(new_pw)) < self.policy('password_min_len'):
            raise SecError('password too short (min %d)'
                           % self.policy('password_min_len'))
        u['salt'] = secrets.token_hex(8)
        u['pw'] = self._hash(new_pw, u['salt'])
        # reset the password-age clock; changed_at override is test-only
        u['password_changed_at'] = (float(changed_at)
                                    if changed_at is not None else time.time())
        u['must_change'] = False  # a fresh password satisfies the change
        self._save_acct(acct)
        return True

    def set_expiry(self, name, iso_or_epoch_or_None):
        """Set or clear an account's expiration (ISO string / epoch)."""
        acct = self._acct_state()
        u = acct['users'].get(name)
        if u is None:
            raise SecError('no such user: ' + name)
        u['expires_at'] = _parse_expiry(iso_or_epoch_or_None)
        self._save_acct(acct)
        return u['expires_at']

    def clear_expiry(self, name):
        """Alias: remove any expiration from an account."""
        return self.set_expiry(name, None)

    def _demo_cred_match(self, u):
        """Return the plaintext demo credential matching a stored hash, else
        None.

        Compares self._hash(demo, salt) against the account's stored hash -
        the demo plaintext itself is a code constant and is never persisted.
        A user with no password (e.g. SYSTEM) can never match."""
        stored = u.get('pw')
        if stored is None:
            return None
        salt = u.get('salt', '') or ''
        for demo in DEMO_CREDS:
            if stored == self._hash(demo, salt):
                return demo
        return None

    def demo_risk_report(self):
        """Accounts still reachable with a built-in demo credential.

        Returns {'demo_accounts': [{'user', 'demo_cred', 'must_change',
        'totp_enabled'}, ...], 'policy_demo_denied': bool,
        'lockdown_recommended': bool}. Only accounts whose stored hash
        equals the salted hash of a demo credential appear; the matched
        demo_cred is reported so the operator knows which plaintext works.
        Detection/reporting only - changes nothing."""
        acct = self._acct_state()
        demo_accounts = []
        for name in sorted(acct['users']):
            u = acct['users'][name]
            cred = self._demo_cred_match(u)
            if cred is None:
                continue
            demo_accounts.append({'user': name, 'demo_cred': cred,
                                  'must_change': bool(u.get('must_change',
                                                            False)),
                                  'totp_enabled': bool(u.get('totp_enabled',
                                                            False))})
        denied = bool(self.policy('demo_passwords_denied'))
        return {'demo_accounts': demo_accounts,
                'policy_demo_denied': denied,
                'lockdown_recommended': bool(demo_accounts) and not denied}

    def accounts_report(self):
        """Per-account summary: expiry state, password age, TOTP status,
        demo-credential risk ('demo_risk': True when the stored hash matches
        a demo credential)."""
        acct = self._acct_state()
        now = time.time()
        expiry_on = bool(self.policy('account_expiry_enabled'))
        out = []
        for name in sorted(acct['users']):
            u = acct['users'][name]
            exp = u.get('expires_at')
            pca = u.get('password_changed_at')
            age = ((now - float(pca)) / 86400.0 if pca is not None else None)
            out.append({'user': name, 'expires_at': exp,
                        'expired': bool(expiry_on and exp is not None
                                        and now > float(exp)),
                        'password_age_days': (round(age, 2)
                                              if age is not None else None),
                        'totp_enabled': bool(u.get('totp_enabled')),
                        'must_change': bool(u.get('must_change', False)),
                        'demo_risk': self._demo_cred_match(u) is not None})
        return out

    def enable_totp(self, token, name):
        """Admin-managed TOTP enrolment (needs SeManage or SYSTEM)."""
        self._require_admin(token)
        acct = self._acct_state()
        u = acct['users'].get(name)
        if u is None:
            raise SecError('no such user: ' + name)
        secret = base64.b32encode(secrets.token_bytes(20)).decode('ascii')
        secret = secret.rstrip('=')
        u['totp_secret'] = secret
        u['totp_enabled'] = True
        self._save_acct(acct)
        self._audit({'action': 'totp.enable', 'uid': name,
                     'decision': 'ALLOW',
                     'reason': 'enrolled by ' + str(getattr(token, 'uid',
                                                            '?'))})
        return {'user': name, 'secret_b32': secret,
                'note': ('otpauth://totp/papercrane:%s?secret=%s&issuer='
                         'papercrane' % (name, secret))}

    def disable_totp(self, token, name):
        """Admin-managed TOTP revocation (needs SeManage or SYSTEM)."""
        self._require_admin(token)
        acct = self._acct_state()
        u = acct['users'].get(name)
        if u is None:
            raise SecError('no such user: ' + name)
        u['totp_secret'] = None
        u['totp_enabled'] = False
        self._save_acct(acct)
        self._audit({'action': 'totp.disable', 'uid': name,
                     'decision': 'ALLOW',
                     'reason': 'disabled by ' + str(getattr(token, 'uid',
                                                            '?'))})
        return True

    def force_change(self, token, name, on=True):
        """Admin-managed must-change flag (needs SeManage or SYSTEM)."""
        self._require_admin(token)
        acct = self._acct_state()
        u = acct['users'].get(name)
        if u is None:
            raise SecError('no such user: ' + name)
        u['must_change'] = bool(on)
        self._save_acct(acct)
        self._audit({'action': 'passwd.force_change', 'uid': name,
                     'decision': 'ALLOW',
                     'reason': ('must change required by %s' % token.uid)
                     if on else ('must-change cleared by %s' % token.uid)})
        return bool(on)

    def lockdown(self, token):
        """Production lockdown (needs SeManage or SYSTEM).

        Hardens policy (min length 8, max age 90d, 5 fails / 300s lockout,
        enforce must-change, deny demo passwords), rotates the built-in
        ADMIN/USER/GUEST credentials to fresh random values marked
        must_change, and returns the one-time mapping so the operator can
        hand them out. Audit: 'lockdown' ALLOW."""
        self._require_admin(token)
        pol = self.policy()
        pol.update({'password_min_len': 8, 'password_max_age_days': 90,
                    'max_fail_attempts': 5, 'lockout_seconds': 300,
                    'enforce_must_change': True,
                    'demo_passwords_denied': True})
        write_json(self._pol, pol)
        self._seal()
        rotated = {}
        acct = self._acct_state()
        for name in ('ADMIN', 'USER', 'GUEST'):
            u = acct['users'].get(name)
            if u is None:
                continue
            new_pw = secrets.token_urlsafe(12)
            salt = secrets.token_hex(8)
            u['salt'] = salt
            u['pw'] = self._hash(new_pw, salt)
            u['password_changed_at'] = time.time()
            u['must_change'] = True
            u['expires_at'] = None
            u['fails'] = 0
            u['locked_until'] = 0
            rotated[name] = new_pw
        self._save_acct(acct)
        self._audit({'action': 'lockdown', 'uid': getattr(token, 'uid', '?'),
                     'decision': 'ALLOW', 'reason': 'credentials rotated',
                     'rotated': sorted(rotated)})
        return {'rotated': rotated, 'policy': dict(pol)}

    def _require_admin(self, token):
        if not (getattr(token, 'is_system', False)
                or (token is not None and token.has_priv('SeManage'))):
            raise SecError('access denied: SeManage or SYSTEM required')

    def _audit(self, ev):
        if not self.policy('audit'):
            return ev
        with self._lock:
            self._ev += 1
            ev = dict(ev)
            ev.setdefault('ts', now_iso())
            ev.setdefault('event_id', self._ev)
            with open(str(self._aud), 'a', encoding='utf-8') as f:
                f.write(json.dumps(ev, ensure_ascii=False) + chr(10))
        return ev

    def audit_tail(self, n=20):
        if not self._aud.exists():
            return []
        rows = [json.loads(x) for x in
                open(str(self._aud), encoding='utf-8') if x.strip()]
        return rows[-n:]

    def _obj_file(self, otype, name):
        import hashlib
        h = hashlib.sha256((otype + ':' + str(name)).encode('utf-8')).hexdigest()[:20]
        return self.root / 'objects' / ('%s-%s.json' % (otype, h))

    def register(self, otype, name, owner, aces=None, min_integrity=None):
        """Register a securable object (creator + default ACL)."""
        with self._lock:
            f = self._obj_file(otype, name)
            if f.exists():
                return read_json(f)
            sec = {'otype': otype, 'name': str(name), 'owner': owner,
                   'aces': aces if aces is not None else [
                       {'effect': 'allow', 'who': 'user:' + owner,
                        'rights': R_FULL},
                       {'effect': 'allow', 'who': 'group:Administrators',
                        'rights': R_FULL}],
                   'min_integrity': (min_integrity if min_integrity is not None
                                     else self.policy('default_integrity'))}
            write_json(f, sec)
            self._seal()
            return sec

    def acl(self, otype, name):
        f = self._obj_file(otype, name)
        return read_json(f) if f.exists() else None

    def grant(self, token, otype, name, who, rights):
        return self._edit_acl(token, otype, name, who, rights, 'allow')

    def deny(self, token, otype, name, who, rights):
        return self._edit_acl(token, otype, name, who, rights, 'deny')

    def _edit_acl(self, token, otype, name, who, rights, effect):
        sec = self.acl(otype, name)
        if sec is None:
            sec = self.register(otype, name, token.uid)
        if not (token.is_system or token.has_priv('SeManage')
                or token.uid == sec['owner']):
            self._audit({'action': 'acl.' + effect, 'uid': token.uid,
                         'otype': otype, 'obj': str(name), 'decision': 'DENY',
                         'reason': 'not owner / no SeManage'})
            raise SecError('access denied: need SeManage or ownership of '
                           + otype + ':' + str(name))
        r = RIGHTS[rights] if isinstance(rights, str) else int(rights)
        ace = {'effect': effect, 'who': who, 'rights': r}
        sec = dict(sec)
        sec['aces'] = [a for a in sec['aces']
                       if not (a['who'] == who and a['effect'] == effect)]
        if effect == 'deny':
            sec['aces'].insert(0, ace)
        else:
            sec['aces'].append(ace)
        write_json(self._obj_file(otype, name), sec)
        self._seal()
        return sec

    def chown(self, token, otype, name, new_owner):
        sec = self.acl(otype, name) or self.register(otype, name, token.uid)
        if not (token.is_system or token.has_priv('SeManage')
                or token.uid == sec['owner']):
            raise SecError('access denied: need SeManage or ownership')
        sec = dict(sec)
        sec['owner'] = new_owner
        write_json(self._obj_file(otype, name), sec)
        self._seal()
        return sec

    def check(self, token, otype, name, right, action='access'):
        """Security Reference Monitor: returns True/False (no raise)."""
        desired = RIGHTS[right] if isinstance(right, str) else int(right)
        if token is None:
            return False
        if token.is_system:
            self._audit({'action': action, 'uid': token.uid, 'otype': otype,
                         'obj': str(name), 'right': right, 'decision': 'ALLOW',
                         'reason': 'SYSTEM'})
            return True
        sec = self.acl(otype, str(name))
        if sec is None:
            sec = self.register(otype, str(name), token.uid)
            self._audit({'action': action, 'uid': token.uid, 'otype': otype,
                         'obj': str(name), 'right': right, 'decision': 'ALLOW',
                         'reason': 'created (owner)'})
            return True
        if token.integrity < sec.get('min_integrity', 2) and not token.has_priv(
                'SeSecurity'):
            self._audit({'action': action, 'uid': token.uid, 'otype': otype,
                         'obj': str(name), 'right': right, 'decision': 'DENY',
                         'reason': 'integrity below object'})
            return False
        matched = None
        for ace in sec.get('aces', []):
            if ace['who'] in token.principals() and (ace['rights'] & desired):
                matched = ace
                break
        if matched is not None:
            ok = matched['effect'] == 'allow'
            self._audit({'action': action, 'uid': token.uid, 'otype': otype,
                         'obj': str(name), 'right': right,
                         'decision': 'ALLOW' if ok else 'DENY',
                         'reason': 'ace ' + matched['effect'] + ' by '
                                    + matched['who']})
            return ok
        if (self.policy('owner_full_control')
                and sec.get('owner') == token.uid):
            self._audit({'action': action, 'uid': token.uid, 'otype': otype,
                         'obj': str(name), 'right': right, 'decision': 'ALLOW',
                         'reason': 'owner full control'})
            return True
        if token.has_priv('SeManage'):
            self._audit({'action': action, 'uid': token.uid, 'otype': otype,
                         'obj': str(name), 'right': right, 'decision': 'ALLOW',
                         'reason': 'SeManage privilege'})
            return True
        self._audit({'action': action, 'uid': token.uid, 'otype': otype,
                     'obj': str(name), 'right': right, 'decision': 'DENY',
                     'reason': 'no matching allow ACE'})
        return False

    def guard(self, token, otype, name, right, action='access'):
        """Enforce: raise SecError when denied."""
        if not self.check(token, otype, name, right, action=action):
            raise SecError('access denied: ' + action + ' ' + otype + ':'
                           + str(name) + ' needs ' + right + ' (uid='
                           + getattr(token, 'uid', '?') + ')')
        return True

    def note(self, token, action, otype='-', name='-', extra=None):
        """Record a user action for habit learning (audit event)."""
        ev = {'action': action, 'uid': getattr(token, 'uid', '-'),
              'otype': otype, 'obj': str(name), 'decision': 'ALLOW',
              'reason': 'habit', 'right': '-'}
        if extra:
            ev['extra'] = extra
        return self._audit(ev)

    def stats(self):
        return {'users': len(self.users()), 'groups': len(self.groups()),
                'audit_events': len(self.audit_tail(10 ** 9)),
                'objects': len(list((self.root / 'objects').glob('*.json')))}