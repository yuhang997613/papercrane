# keys.py - KeyVault: encrypt-at-rest channel keys under a host master key.
#
# Channel key files live at <root>/keys/<name>.key and are stored as
#     'PCFER:' + Fernet-token(master, raw_key)
# so key material is encrypted at rest (cryptography.fernet.Fernet).
# Plaintext key files written by earlier code paths (no 'PCFER:' prefix) are
# migrated to the encrypted form on first access.
#
# Master key resolution (first match wins):
#   1. env PC_MASTER_KEY        - hex-encoded 32 bytes (host-level secret)
#   2. env PC_MASTER_KEY_FILE   - path to a file holding 32 raw bytes
#   3. <root>/master.key        - auto-created 32 random bytes (plaintext;
#                                 host-level secret - protect the file; see the
#                                 master.key.note sidecar written next to it)
#
# Channel-key rotation: current key is archived to keys/<name>.key.<epoch>
# (encrypted at rest too); <keep> newest archives are retained for
# in-flight-frame grace. Auto-rotation policy per channel:
# keys/<name>.policy.json {"rotate_days": N}.
#
# Master-key rotation (rotate_master_key): every channel key file (current,
# archived, and legacy plaintext files) is re-encrypted under the NEW master
# and <root>/master.key is replaced. The OLD master is kept as an UNDO escrow
# at <root>/master.key.old.<epoch>, encrypted with the NEW master, so a
# committed-but-unwanted rotation can be rolled back with
# undo_master_rotation(). Escrows are deliberately NOT an automatic-decryption
# fallback: an escrow can only be opened by the master that performed the
# rotation, so a lost/corrupt master.key cannot be recovered from them. True
# disaster recovery is provided by the passphrase escrow (export_keys /
# import_keys, AES-256-GCM + PBKDF2) below.
#
# Crash-safety note for master rotation: channel key files are re-encrypted
# (tmp + fsync) before the escrow is written and BEFORE the master file is
# replaced. If the process dies between replacing some key files and replacing
# master.key, the old master file is still present while some keys are already
# new-encrypted; there is no automatic fallback (by design), so recover such a
# partial state by re-running rotation with the intended new master or from a
# passphrase escrow taken beforehand.
#
# Explicit keys & vault custody: QuantumChannel(key=...) takes key material
# that bypasses the vault entirely and is NEVER persisted. On request such
# keys can be taken into vault custody with import_explicit_key(name,
# raw_key): the raw key is stored under keys/<name>.key in the same
# 'PCFER:' + Fernet(master) form get_channel_key uses, after which ordinary
# vault access (QuantumChannel(key=None)) resolves it like any other channel
# key and every vault feature (rotation, policy, escrow, master rotation)
# applies to it. remove_channel_key(name) deletes a channel's current file,
# its retained archives and its policy; the next vault access mints fresh key
# material. There is deliberately NO unauthenticated raw-export path: raw key
# material can only leave the vault through the passphrase escrow
# (export_keys / import_keys above), which covers current channel keys.
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import secrets
import threading
import time
from pathlib import Path

_PREFIX = b'PCFER:'

_ESCROW_PREFIX = b'PCESC:'
_ESCROW_FMT = 'pc-keyvault-escrow-1'
_ESCROW_ITERS = 200000
_ESCROW_KEEP = 2            # newest master.key.old.<epoch> files retained
_MASTER_ARG_HELP = 'must be 32 bytes given as 64 hex chars or raw bytes'

_KEY_FILE_RE = re.compile(r'^(.+)\.key(\.\d+)?$')

_MASTER_NOTE = (
    'master.key holds the host-level master secret that encrypts every '
    'channel key at rest (Fernet). It is 32 random bytes, plaintext on disk by '
    'design - treat it like a root password: keep it off shared storage, back '
    'it up, and never commit it. Override the location at runtime with the '
    'PC_MASTER_KEY (hex) or PC_MASTER_KEY_FILE (path) environment variables.'
)


class KeyVaultError(Exception):
    """Raised for vault-level problems (crypto missing, wrong master, I/O)."""


class KeyVault:
    """Encrypt-at-rest key store + rotation for QuantumChannel keys."""

    def __init__(self, root):
        self.root = Path(root)
        self.keys_dir = self.root / 'keys'
        self.keys_dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._master = self._load_master()
        self._fernet = self._make_fernet(self._master)

    # ------------------------------------------------------------- master key
    def _load_master(self):
        env = os.environ.get('PC_MASTER_KEY', '') or ''
        if env:
            try:
                raw = bytes.fromhex(env)
            except ValueError:
                raise KeyVaultError(
                    'PC_MASTER_KEY must be hex-encoded bytes '
                    '(64 hex chars for 32 bytes)')
            return self._checked(raw, 'PC_MASTER_KEY')
        envf = os.environ.get('PC_MASTER_KEY_FILE', '') or ''
        if envf:
            p = Path(envf)
            if not p.exists():
                raise KeyVaultError(
                    'PC_MASTER_KEY_FILE points to a missing file: %s' % p)
            return self._checked(p.read_bytes(), 'PC_MASTER_KEY_FILE')
        p = self.root / 'master.key'
        if p.exists():
            return self._checked(p.read_bytes(), 'master.key')
        raw = secrets.token_bytes(32)
        self._atomic_write(p, raw)
        try:
            note = p.with_name(p.name + '.note')
            if not note.exists():
                note.write_text(_MASTER_NOTE, encoding='utf-8')
        except OSError:
            pass  # note is best-effort documentation only
        return raw

    @staticmethod
    def _checked(raw, src):
        if len(raw) != 32:
            raise KeyVaultError(
                '%s must hold exactly 32 bytes of key material (got %d)'
                % (src, len(raw)))
        return raw

    @staticmethod
    def _make_fernet(master):
        try:
            from cryptography.fernet import Fernet
        except Exception as exc:  # pragma: no cover
            raise KeyVaultError(
                'KeyVault requires the cryptography package '
                '(pip install cryptography): %s' % exc)
        return Fernet(base64.urlsafe_b64encode(master))

    @staticmethod
    def _make_aesgcm():
        try:
            from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        except Exception as exc:  # pragma: no cover
            raise KeyVaultError(
                'KeyVault requires the cryptography package '
                '(pip install cryptography): %s' % exc)
        return AESGCM

    def _parse_master_arg(self, value, what='master'):
        """Normalize a 32-byte master given as 64 hex chars or raw bytes."""
        if isinstance(value, str):
            s = value.strip()
            try:
                raw = bytes.fromhex(s)
            except ValueError:
                raise KeyVaultError('%s %s' % (what, _MASTER_ARG_HELP))
        elif isinstance(value, (bytes, bytearray)):
            raw = bytes(value)
        else:
            raise KeyVaultError('%s %s' % (what, _MASTER_ARG_HELP))
        if len(raw) != 32:
            raise KeyVaultError(
                '%s must be exactly 32 bytes (got %d)' % (what, len(raw)))
        return raw

    # ------------------------------------------------------------- primitives
    @staticmethod
    def _atomic_write(p, data):
        """Durably write bytes via tmp + os.replace (atomic publish)."""
        tmp = p.with_name(p.name + '.tmp')
        with open(str(tmp), 'wb') as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(str(tmp), str(p))

    def _token_bytes(self, raw):
        return _PREFIX + self._fernet.encrypt(raw)

    def _read_existing(self, p):
        """Raw key bytes from an existing key file (no create / no migrate).

        Raises KeyVaultError when the file exists but cannot be decrypted with
        the current master (wrong master or corruption)."""
        data = p.read_bytes()
        if data.startswith(_PREFIX):
            try:
                return self._fernet.decrypt(data[len(_PREFIX):])
            except Exception as exc:
                raise KeyVaultError(
                    'cannot decrypt %s (wrong master key or corrupt file): %s'
                    % (p, exc))
        return data  # legacy plaintext from an earlier code path

    def _read_raw(self, p, create=True):
        """Raw key bytes for file p; legacy plaintext files migrate in place."""
        if not p.exists():
            if not create:
                raise KeyVaultError('no key file: %s' % p)
            raw = secrets.token_bytes(32)
            self._atomic_write(p, self._token_bytes(raw))
            return raw
        data = p.read_bytes()
        if data.startswith(_PREFIX):
            try:
                return self._fernet.decrypt(data[len(_PREFIX):])
            except Exception as exc:
                raise KeyVaultError(
                    'cannot decrypt %s (wrong master key or corrupt file): %s'
                    % (p, exc))
        raw = data  # legacy plaintext from an earlier code path
        try:
            self._atomic_write(p, self._token_bytes(raw))  # migrate at rest
        except OSError:
            pass  # migration is best-effort; plaintext still round-trips
        return raw

    def _archives(self, name):
        base = name + '.key.'
        out = []
        for p in self.keys_dir.glob(base + '*'):
            suffix = p.name[len(base):]
            try:
                n = int(suffix)
            except ValueError:
                continue
            out.append((n, p))
        return [p for _, p in sorted(out, reverse=True)]

    def _prune(self, name, keep):
        archs = self._archives(name)
        for p in archs[keep:]:
            try:
                p.unlink()
            except OSError:
                pass
        return min(len(archs), max(0, keep))

    @staticmethod
    def _validate_name(name):
        """Reject channel names that could escape keys_dir or look like
        dotfiles / parent dirs (path separators, NUL, leading '.', '..')."""
        if not isinstance(name, str) or not name:
            raise KeyVaultError('channel name must be a non-empty string')
        if ('/' in name or '\\' in name or '\x00' in name
                or name in ('.', '..') or name.startswith('.')):
            raise KeyVaultError('invalid channel name: %r' % (name,))

    def _remove_archives(self, name):
        """Unlink every keys/<name>.key.<epoch> archive for one channel.

        Returns the number of files removed. String-prefix matching (no glob),
        so an unusual-but-valid name can never match sibling channels."""
        prefix = name + '.key.'
        removed = 0
        for entry in self.keys_dir.iterdir():
            if not entry.is_file() or not entry.name.startswith(prefix):
                continue
            try:
                int(entry.name[len(prefix):])
            except ValueError:
                continue  # not an epoch archive of this channel
            try:
                entry.unlink()
                removed += 1
            except OSError:
                pass
        return removed

    # ---- master-rotation helpers (all callers must hold self._lock) ----
    def _key_files(self):
        """Every channel key file in keys_dir: current *.key plus history
        *.key.<epoch>. Excludes tmp files and *.policy.json."""
        out = []
        for p in self.keys_dir.iterdir():
            if p.is_file() and _KEY_FILE_RE.match(p.name):
                out.append(p)
        return out

    def _escrow_files(self):
        """<root>/master.key.old.<epoch> files, newest epoch first."""
        out = []
        for p in self.root.iterdir():
            if not p.is_file():
                continue
            try:
                n = int(p.name.split('.old.')[-1])
            except ValueError:
                continue
            if p.name.startswith('master.key.old.'):
                out.append((n, p))
        out.sort(key=lambda e: e[0], reverse=True)
        return [p for _, p in out]

    def _prune_escrows(self, keep=_ESCROW_KEEP):
        for p in self._escrow_files()[keep:]:
            try:
                p.unlink()
            except OSError:
                pass

    def _publish_master(self, raw):
        """Atomically replace <root>/master.key with new raw bytes (the file
        rotate/undo write even when the previous master came from an env var;
        note: env vars still take precedence on the next fresh load)."""
        p = self.root / 'master.key'
        self._atomic_write(p, raw)
        try:
            note = p.with_name(p.name + '.note')
            if not note.exists():
                note.write_text(_MASTER_NOTE, encoding='utf-8')
        except OSError:
            pass

    def _build_reencrypted_tmps(self, fernet):
        """(a)+(b) fsynced tmp copies of every key file under <fernet>."""
        tmps = []
        for p in self._key_files():
            raw = self._read_existing(p)
            t = p.with_name(p.name + '.tmp')
            payload = _PREFIX + fernet.encrypt(raw)
            with open(str(t), 'wb') as f:
                f.write(payload)
                f.flush()
                os.fsync(f.fileno())
            tmps.append((p, t))
        return tmps

    @staticmethod
    def _commit_tmps(tmps):
        """(d) atomically publish each fsynced tmp over its target."""
        for p, t in tmps:
            os.replace(str(t), str(p))

    @staticmethod
    def _cleanup_tmps(tmps):
        for _, t in tmps:
            try:
                t.unlink()
            except OSError:
                pass

    # ------------------------------------------------------------- public API
    def get_channel_key(self, name):
        """Current raw key bytes for a channel (create on demand, migrate
        legacy plaintext files to the encrypted form on first access)."""
        with self._lock:
            return self._read_raw(self.keys_dir / (name + '.key'))

    def channel_key_history(self, name):
        """[current key] + retained old keys (newest first) as raw bytes."""
        with self._lock:
            cur = self._read_raw(self.keys_dir / (name + '.key'))
            hist = [cur]
            for p in self._archives(name):
                try:
                    hist.append(self._read_raw(p, create=False))
                except KeyVaultError:
                    continue  # undecryptable archive - skip in grace chain
            return hist

    def rotate_channel_key(self, name, keep=3):
        """Archive the current key to <name>.key.<epoch> and mint a fresh one.

        Archives are encrypted at rest too; <keep> newest archives are
        retained so frames already in flight keep verifying (grace period).
        Returns {'key_id', 'kept_old', 'rotated_at'}."""
        with self._lock:
            cur = self.keys_dir / (name + '.key')
            old = self._read_raw(cur)
            base = name + '.key.'
            n = int(time.time())
            arch = self.keys_dir / (base + str(n))
            while arch.exists():
                n += 1
                arch = self.keys_dir / (base + str(n))
            self._atomic_write(arch, self._token_bytes(old))
            fresh = secrets.token_bytes(32)
            self._atomic_write(cur, self._token_bytes(fresh))
            kept = self._prune(name, keep)
            return {'key_id': hashlib.sha256(fresh).hexdigest()[:8],
                    'kept_old': kept,
                    'rotated_at': time.time()}

    def channel_key_info(self, name):
        """{'key_id','age_s','encrypted','next_rotate_in_s'} for a channel."""
        with self._lock:
            p = self.keys_dir / (name + '.key')
            raw = self._read_raw(p)
            try:
                age = max(0.0, time.time() - p.stat().st_mtime)
            except OSError:
                age = 0.0
            try:
                enc = p.read_bytes().startswith(_PREFIX)
            except OSError:
                enc = False
            rd = (self.policy_info(name).get('rotate_days') or 0)
            nxt = max(0.0, rd * 86400.0 - age) if rd > 0 else None
            return {'key_id': hashlib.sha256(raw).hexdigest()[:8],
                    'age_s': round(age, 3),
                    'encrypted': bool(enc),
                    'next_rotate_in_s': nxt}

    def set_channel_policy(self, name, rotate_days=None):
        """Persist keys/<name>.policy.json {'rotate_days': N}. Passing None
        removes the policy (auto-rotation disabled)."""
        with self._lock:
            pol = self.keys_dir / (name + '.policy.json')
            if rotate_days is None:
                try:
                    pol.unlink()
                except OSError:
                    pass
                return {}
            rd = int(rotate_days)
            data = json.dumps({'rotate_days': rd}, ensure_ascii=False,
                              sort_keys=True)
            self._atomic_write(pol, data.encode('utf-8'))
            return {'rotate_days': rd}

    def policy_info(self, name):
        """Current policy dict for a channel (default {'rotate_days': 0})."""
        pol = self.keys_dir / (name + '.policy.json')
        if not pol.exists():
            return {'rotate_days': 0}
        try:
            d = json.loads(pol.read_text(encoding='utf-8'))
            return {'rotate_days': int(d.get('rotate_days') or 0)}
        except Exception:
            return {'rotate_days': 0}

    # ------------------------------------------ explicit-key vault custody
    def info_channel(self, name):
        """Metadata for a vault-managed channel - reuses channel_key_info.

        Kept as a distinct name so imported explicit keys are inspected with
        the same vocabulary as the rest of the vault API; see channel_key_info
        for the returned dict (key_id / age_s / encrypted /
        next_rotate_in_s)."""
        return self.channel_key_info(name)

    def import_explicit_key(self, name, raw_key, overwrite=False):
        """Take an externally generated channel key into vault custody.

        QuantumChannel(key=...) accepts explicit bytes that bypass the vault
        and are never persisted; this method is the opt-in vault-managed
        counterpart. The raw key is written to keys/<name>.key encrypted at
        rest under the host master ('PCFER:' + Fernet), byte-for-byte the same
        file format get_channel_key creates, so afterwards ordinary vault
        access (QuantumChannel(key=None)) resolves it like any other channel
        key and rotation, policy, passphrase escrow and master rotation all
        apply to it.

        raw_key must be exactly 32 bytes of key material (bytes/bytearray).
        Raises KeyVaultError when keys/<name>.key already exists unless
        overwrite=True (default False); existing archives/history are never
        touched by an import. Returns {'name', 'raw_len', 'key_id',
        'encrypted': True, 'overwrote': bool}."""
        with self._lock:
            self._validate_name(name)
            if isinstance(raw_key, bytearray):
                raw = bytes(raw_key)
            elif isinstance(raw_key, bytes):
                raw = raw_key
            else:
                raise KeyVaultError(
                    'raw_key must be bytes holding exactly 32 bytes of key '
                    'material')
            if len(raw) != 32:
                raise KeyVaultError(
                    'explicit key must be exactly 32 bytes (got %d)'
                    % len(raw))
            target = self.keys_dir / (name + '.key')
            existed = target.exists()
            if existed and not overwrite:
                raise KeyVaultError(
                    'channel %r already has a vault key; pass '
                    'overwrite=True to replace it' % (name,))
            self._atomic_write(target, self._token_bytes(raw))
            return {'name': name,
                    'raw_len': len(raw),
                    'key_id': hashlib.sha256(raw).hexdigest()[:8],
                    'encrypted': True,
                    'overwrote': existed}

    def remove_channel_key(self, name):
        """Delete a channel's vault key material and state.

        Removes keys/<name>.key (current), every retained
        keys/<name>.key.<epoch> archive, and any keys/<name>.policy.json.
        Destructive: frames already in flight under the removed keys stop
        verifying, and the next vault access (get_channel_key /
        QuantumChannel(key=None)) mints fresh random key material. Returns
        the number of files removed (0 when the channel already has no key
        material)."""
        with self._lock:
            self._validate_name(name)
            removed = 0
            cur = self.keys_dir / (name + '.key')
            try:
                cur.unlink()
                removed += 1
            except OSError:
                pass
            removed += self._remove_archives(name)
            pol = self.keys_dir / (name + '.policy.json')
            try:
                pol.unlink()
                removed += 1
            except OSError:
                pass
            return removed

    # ------------------------------------------------------ master rotation
    def rotate_master_key(self, new_hex_or_raw=None, keep_old=True):
        """Rotate the host master key and re-encrypt every channel key file.

        new_hex_or_raw: 64 hex chars or 32 raw bytes; None draws a fresh
        secrets.token_bytes(32). keep_old=True writes the OLD master to
        <root>/master.key.old.<epoch> encrypted under the NEW master (an undo
        escrow; the two newest escrows are retained). Crash-safe ordering:
        (a) fsync tmp re-encryptions of every key file (legacy plaintext files
        migrate), (c) write the escrow, (d) atomically replace key files,
        (e) atomically replace master.key. On failure before (e) the old
        master.key is still present but some keys may already be new-encrypted
        (no automatic fallback - see module docstring). Returns
        {'old_key_id','new_key_id','reencrypted': n_files}."""
        with self._lock:
            new_master = (secrets.token_bytes(32)
                          if new_hex_or_raw is None
                          else self._parse_master_arg(new_hex_or_raw,
                                                      'new master'))
            old_master = self._master
            old_id = hashlib.sha256(old_master).hexdigest()[:16]
            new_id = hashlib.sha256(new_master).hexdigest()[:16]
            new_fernet = self._make_fernet(new_master)
            tmps = []
            try:
                tmps = self._build_reencrypted_tmps(new_fernet)  # (a) (b)
                n_files = len(tmps)
                if keep_old:                                     # (c)
                    epoch = int(time.time())
                    esc = self.root / ('master.key.old.%d' % epoch)
                    while esc.exists():
                        epoch += 1
                        esc = self.root / ('master.key.old.%d' % epoch)
                    self._atomic_write(esc, new_fernet.encrypt(old_master))
                    self._prune_escrows(_ESCROW_KEEP)
                self._commit_tmps(tmps)                          # (d)
                tmps = []
                self._publish_master(new_master)                 # (e)
            except Exception:
                self._cleanup_tmps(tmps)
                raise
            self._master = new_master
            self._fernet = new_fernet
            return {'old_key_id': old_id, 'new_key_id': new_id,
                    'reencrypted': n_files}

    def undo_master_rotation(self):
        """Roll back to the newest master this vault can still open.

        Undo is only possible for a completed rotation: the current master
        decrypts the newest escrow, whose plaintext is the master that
        governed BEFORE that rotation. All channel key files are re-encrypted
        under that old master, master.key is restored, and the escrow is
        removed, so repeated calls walk the chain back one rotation at a time.
        Returns {'restored_key_id','reencrypted','removed_escrow'}."""
        with self._lock:
            escrows = self._escrow_files()
            if not escrows:
                raise KeyVaultError(
                    'undo_master_rotation: no master.key.old.<epoch> escrow '
                    'present')
            esc = None
            old_master = None
            for p in escrows:  # newest first
                try:
                    m = self._fernet.decrypt(p.read_bytes())
                except Exception:
                    continue
                if len(m) == 32:
                    esc, old_master = p, m
                    break
            if esc is None:
                raise KeyVaultError(
                    'undo_master_rotation: no escrow can be opened by the '
                    'current master (escrows are undo points only for '
                    'rotations made from this master)')
            old_fernet = self._make_fernet(old_master)
            tmps = []
            try:
                tmps = self._build_reencrypted_tmps(old_fernet)
                n_files = len(tmps)
                self._commit_tmps(tmps)
                tmps = []
                self._publish_master(old_master)
            except Exception:
                self._cleanup_tmps(tmps)
                raise
            try:
                esc.unlink()
            except OSError:
                pass  # stale escrow is skipped by later undos if it remains
            self._master = old_master
            self._fernet = old_fernet
            return {'restored_key_id': hashlib.sha256(
                        old_master).hexdigest()[:16],
                    'reencrypted': n_files,
                    'removed_escrow': esc.name}

    def validate_only_master(self, hex_or_raw):
        """True iff hex_or_raw is the master governing this vault (read-only).

        A candidate master is accepted when it decrypts the first existing
        Fernet-encrypted channel key file. If no Fernet-encrypted channel keys
        exist (empty vault / only legacy plaintext files), falls back to
        comparing against the vault's current master bytes. Never raises for a
        mismatch and never mutates state; malformed input returns False."""
        try:
            cand = self._parse_master_arg(hex_or_raw, 'candidate master')
        except KeyVaultError:
            return False
        cand_fernet = self._make_fernet(cand)
        with self._lock:
            saw_encrypted = False
            for p in sorted(self._key_files()):
                if not p.name.endswith('.key'):  # archives have no role here
                    continue
                data = p.read_bytes()
                if not data.startswith(_PREFIX):
                    continue  # legacy plaintext cannot validate a master
                saw_encrypted = True
                try:
                    cand_fernet.decrypt(data[len(_PREFIX):])
                    return True
                except Exception:
                    continue
            if saw_encrypted:
                return False
            return cand == self._master

    # -------------------------------------------------- passphrase escrow

    def master_steward(self):
        """C4: master-key stewardship report (age/due/escrows)."""
        import os as _os2
        f = self.root / 'master.key'
        age_days = 0.0
        if f.exists():
            import time as _t2
            age_days = (time.time() - _os2.path.getmtime(str(f))) / 86400.0
        esc = sorted(self.root.glob('master.key.old.*'))
        chans = (self.root / 'keys').glob('*.key')
        return {'age_days': round(age_days, 2), 'escrows': len(esc),
                'rotate_recommended': bool(age_days > 90 and len(esc) >= 2),
                'channels': len(list(chans))}

    # ------------------------------------------- C4 rotation plan (v0.14)
    @staticmethod
    def _pol_path(root):
        return Path(root) / 'keys' / 'rotation.json'

    def set_rotation_policy(self, rotate_after_days=90,
                            window='02:00-05:00'):
        """C4: rotation plan policy - master age threshold (days) and the
        nightly re-encryption window ('HH:MM-HH:MM', local clock)."""
        n = int(rotate_after_days)
        if n < 0:
            raise KeyVaultError('rotate_after_days must be >= 0')
        pol = {'rotate_after_days': n, 'window': str(window),
               'updated': time.time()}
        d = self.root / 'keys'
        d.mkdir(parents=True, exist_ok=True)
        self._atomic_write(d / 'rotation.json',
                           json.dumps(pol, ensure_ascii=False,
                                      indent=1).encode('utf-8'))
        return pol

    def rotation_policy(self):
        """Current rotation-plan policy (defaults: 90 days, 02:00-05:00)."""
        try:
            dd = json.loads(self._pol_path(self.root).read_text(
                encoding='utf-8'))
            return {'rotate_after_days': int(dd.get('rotate_after_days', 90)),
                    'window': str(dd.get('window') or '02:00-05:00')}
        except Exception:
            return {'rotate_after_days': 90, 'window': '02:00-05:00'}

    def rotation_plan(self):
        """C4: half-automatic rotation plan: master.age, due, alarm."""
        f = self.root / 'master.key'
        age_days = 0.0
        if f.exists():
            age_days = (time.time() - os.path.getmtime(str(f))) / 86400.0
        pol = self.rotation_policy()
        n = pol['rotate_after_days']
        due = age_days >= n
        esc = sorted(self.root.glob('master.key.old.*'))
        return {'age_days': round(age_days, 2),
                'rotate_after_days': n,
                'days_until_due': round(max(0.0, n - age_days), 2),
                'due': bool(due),
                'escrow_ready': bool(len(esc) >= 2),
                'alarm': ('ROTATE-DUE' if due else 'OK'),
                'window': pol['window']}

    def night_window(self, when=None, window=None, tz=None):
        """True when the given epoch (default now) falls inside the
        nightly re-encryption window. Supports wrap-around windows.
        Returns (in_window, hour).

        tz selects the clock the window is evaluated against:
          None/'local' -> host local clock (time.localtime)
          'utc'        -> UTC clock (time.gmtime) - same window policy on
                          every node regardless of its timezone
          IANA name    -> real timezone with DST transitions, e.g.
                          'Asia/Shanghai' (no DST) or 'America/New_York'
                          (DST-aware) via zoneinfo; unknown names raise
                          KeyVaultError
          int/float    -> fixed UTC offset in hours (e.g. 8 = UTC+8),
                          DST-free deterministic scheduling
        """
        win = (window or self.rotation_policy()['window']).split('-')
        try:
            h1 = int(win[0].strip().split(':')[0])
            h2 = int(win[1].strip().split(':')[0])
        except Exception:
            h1, h2 = 2, 5
        if tz is None or tz == 'local':
            tm = time.localtime(when)
            hour = tm.tm_hour
        elif tz == 'utc':
            tm = time.gmtime(when)
            hour = tm.tm_hour
        elif isinstance(tz, str):
            # IANA timezone name - real DST transitions via the tz db
            from datetime import datetime
            from zoneinfo import ZoneInfo
            try:
                dt = datetime.fromtimestamp(
                    time.time() if when is None else float(when),
                    ZoneInfo(tz))
            except Exception as exc:
                raise KeyVaultError('unknown timezone %r: %s' % (tz, exc))
            hour = dt.hour
        else:
            # fixed numeric UTC offset (DST-free deterministic clock)
            tm = time.gmtime(when)
            try:
                off = int(float(tz))
            except Exception:
                off = 0
            hour = (tm.tm_hour + off) % 24
        if h1 <= h2:
            return (h1 <= hour < h2), hour
        return (hour >= h1 or hour < h2), hour

    def night_reencrypt_window(self, force=False, tz=None):
        """C4: half-automatic master rotation inside the nightly window.
        Rotates only when the plan is DUE (master.age >= rotate_after_days)
        AND the configured clock is inside the nightly window (or
        force=True). Outside the window the rotation is deferred and the
        alarm stays up; when not due it is a no-op. The rotation itself is
        the crash-safe rotate_master_key (escrow + re-encrypt every key
        file). tz is passed to night_window ('local' | 'utc' | offset)."""
        plan = self.rotation_plan()
        in_win, hour = self.night_window(tz=tz)
        if not plan['due']:
            return {'rotated': False, 'reason': 'not-due',
                    'in_window': in_win, 'hour': hour, 'plan': plan}
        if not in_win and not force:
            return {'rotated': False, 'reason': 'outside-window',
                    'in_window': in_win, 'hour': hour, 'plan': plan}
        res = self.rotate_master_key()
        plan2 = self.rotation_plan()
        return {'rotated': True,
                'reason': 'force' if force else 'window',
                'in_window': in_win, 'hour': hour,
                'window': plan['window'], 'tz': tz,
                'old_key_id': res.get('old_key_id'),
                'new_key_id': res.get('new_key_id'),
                'reencrypted': res.get('reencrypted'),
                'due_after': plan2['due']}

    # --------------------------------- C4 explicit-key persist policy
    def set_explicit_key_policy(self, require_persist=True):
        """C4: force explicit keys into vault custody. When enabled,
        handing raw key material directly to QuantumChannel (bypass mode,
        never persisted) is BLOCKED - explicit keys must be imported via
        import_explicit_key so the vault always holds them."""
        pol = {'explicit_key_persist_required': bool(require_persist),
               'updated': time.time()}
        d = self.root / 'keys'
        d.mkdir(parents=True, exist_ok=True)
        self._atomic_write(d / 'policy.json',
                           json.dumps(pol, ensure_ascii=False,
                                      indent=1).encode('utf-8'))
        return pol

    def explicit_key_policy(self):
        """Current explicit-key persist policy (default OFF - no change
        to legacy behaviour)."""
        try:
            dd = json.loads((self.root / 'keys' / 'policy.json').read_text(
                encoding='utf-8'))
            return {'require_persist': bool(
                        dd.get('explicit_key_persist_required')),
                    'set_at': dd.get('updated')}
        except Exception:
            return {'require_persist': False, 'set_at': None}

    def export_keys(self, passphrase, path=None):
        """Export every current channel key to a passphrase-encrypted bundle.

        Bundle: {"fmt": "pc-keyvault-escrow-1", "ts": <unix>, "keys":
        {name: {"type": "fernet"|"plain", "data": urlsafe-b64(raw 32 bytes)}}}
        where type mirrors the on-disk form at export time. The bundle is
        encrypted with AES-256-GCM (random 12-byte nonce) under a key derived
        from the passphrase via hashlib.pbkdf2_hmac('sha256', salt=16 bytes,
        200000 iters). Written as 'PCESC:' + urlsafe-b64(salt|nonce|ct),
        atomically. path=None -> <root>/keyvault-escrow-<epoch>.pcesc.
        Returns the path written. Use import_keys to restore, including into a
        vault with a different master."""
        with self._lock:
            if isinstance(passphrase, str):
                passphrase = passphrase.encode('utf-8')
            elif not isinstance(passphrase, (bytes, bytearray)):
                raise KeyVaultError('escrow passphrase must be str or bytes')
            keys = {}
            for p in sorted(self._key_files()):
                if not p.name.endswith('.key'):
                    continue  # current keys only; archives stay behind
                name = p.name[:-4]
                raw = self._read_existing(p)
                typ = 'fernet' if p.read_bytes().startswith(_PREFIX) else 'plain'
                keys[name] = {
                    'type': typ,
                    'data': base64.urlsafe_b64encode(raw).decode('ascii'),
                }
            bundle = json.dumps({'fmt': _ESCROW_FMT,
                                 'ts': int(time.time()),
                                 'keys': keys},
                                ensure_ascii=False, sort_keys=True)
            salt = secrets.token_bytes(16)
            nonce = secrets.token_bytes(12)
            dk = hashlib.pbkdf2_hmac('sha256', passphrase, salt,
                                     _ESCROW_ITERS, dklen=32)
            try:
                ct = self._make_aesgcm()(dk).encrypt(
                    nonce, bundle.encode('utf-8'), None)
            except KeyVaultError:
                raise
            except Exception as exc:
                raise KeyVaultError('escrow export failed: %s' % exc)
            blob = _ESCROW_PREFIX + base64.urlsafe_b64encode(
                salt + nonce + ct)
            if path is None:
                path = self.root / ('keyvault-escrow-%d.pcesc'
                                    % int(time.time()))
            out = Path(path)
            self._atomic_write(out, blob)
            return str(out)

    def import_keys(self, path, passphrase, overwrite=False):
        """Restore exported channel keys from a passphrase escrow file.

        Every name in the bundle is written back as keys/<name>.key encrypted
        with the CURRENT master ('PCFER:' + Fernet(current)), so the restored
        files integrate with this vault - same or different master from the
        export vault. Names already present are skipped (counted separately)
        unless overwrite=True. Wrong passphrase, truncated or corrupt files
        raise KeyVaultError('escrow decrypt failed'). Returns
        {'imported': n, 'skipped': m}."""
        with self._lock:
            if isinstance(passphrase, str):
                passphrase = passphrase.encode('utf-8')
            elif not isinstance(passphrase, (bytes, bytearray)):
                raise KeyVaultError('escrow passphrase must be str or bytes')
            blob = Path(path).read_bytes()
            if not blob.startswith(_ESCROW_PREFIX):
                raise KeyVaultError('escrow decrypt failed')
            try:
                payload = base64.urlsafe_b64decode(blob[len(_ESCROW_PREFIX):])
            except Exception:
                raise KeyVaultError('escrow decrypt failed')
            if len(payload) < 28:
                raise KeyVaultError('escrow decrypt failed')
            salt, nonce, ct = payload[:16], payload[16:28], payload[28:]
            dk = hashlib.pbkdf2_hmac('sha256', passphrase, salt,
                                     _ESCROW_ITERS, dklen=32)
            try:
                plain = self._make_aesgcm()(dk).decrypt(nonce, ct, None)
            except Exception:
                raise KeyVaultError('escrow decrypt failed')
            try:
                bundle = json.loads(plain.decode('utf-8'))
            except Exception:
                raise KeyVaultError('escrow decrypt failed')
            if bundle.get('fmt') != _ESCROW_FMT:
                raise KeyVaultError('unsupported escrow format: %r'
                                    % bundle.get('fmt'))
            entries = bundle.get('keys') or {}
            if not isinstance(entries, dict):
                raise KeyVaultError('escrow decrypt failed')
            imported = skipped = 0
            for name, info in entries.items():
                if not isinstance(name, str) or not name:
                    raise KeyVaultError('invalid channel name in escrow: %r'
                                        % (name,))
                if ('/' in name or '\\' in name or '\x00' in name
                        or name in ('.', '..') or name.startswith('.')):
                    raise KeyVaultError('invalid channel name in escrow: %r'
                                        % (name,))
                if not isinstance(info, dict):
                    raise KeyVaultError('escrow decrypt failed')
                if info.get('type') not in ('fernet', 'plain'):
                    raise KeyVaultError('escrow decrypt failed')
                try:
                    raw = base64.urlsafe_b64decode(info.get('data') or '')
                except Exception:
                    raise KeyVaultError('escrow decrypt failed')
                if len(raw) != 32:
                    raise KeyVaultError('escrow decrypt failed')
                target = self.keys_dir / (name + '.key')
                if target.exists() and not overwrite:
                    skipped += 1
                    continue
                # store Fernet(current master) so files integrate with vault
                self._atomic_write(target, self._token_bytes(raw))
                imported += 1
            return {'imported': imported, 'skipped': skipped}
