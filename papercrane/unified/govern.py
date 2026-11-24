# govern.py - papercrane.unified governance & multi-tenant deepening
# (v1.3.0): audit hash chain, RBAC permission points, namespace quota /
# rate limiting and versioned key envelopes.
from __future__ import annotations

import hashlib
import hmac
import json
import time
from pathlib import Path

# ------------------------------------------------------------ RBAC points
PERMISSIONS = {
    'viewer': {'health', 'metrics', 'relations', 'redis', 'submodule'},
    'operator': {'health', 'metrics', 'relations', 'redis', 'submodule',
                 'evolve', 'pipeline', 'seed'},
    'admin': {'health', 'metrics', 'relations', 'redis', 'submodule',
              'evolve', 'pipeline', 'seed', 'release', 'rollback'},
}


def check_permission(principal, action, role=None, roles=None):
    """Fine-grained permission point check for the ops surface."""
    role = role or (roles or {}).get(str(principal)) or 'viewer'
    allowed = PERMISSIONS.get(role, set())
    ok = action in allowed
    return {'ok': ok, 'principal': str(principal), 'role': role,
            'action': str(action),
            'reason': 'ok' if ok else 'role-%s-lacks-%s' % (role, action)}


# ------------------------------------------------------- audit hash chain
def chain_hash(prev, row):
    blob = json.dumps(row, ensure_ascii=False, sort_keys=True).encode()
    h = hashlib.sha256()
    h.update((prev or 'GENESIS').encode())
    h.update(blob)
    return h.hexdigest()


def append_chained(manager, kind, target, event, status='OK', extra=None,
                   chain_file=None):
    """Append one ledger row AND its hash-chain link (tamper evident)."""
    row = {'ts': time.strftime('%Y-%m-%dT%H:%M:%S'), 'kind': str(kind),
           'target': str(target), 'event': str(event), 'status': str(status),
           'extra': dict(extra or {})}
    f = Path(chain_file) if chain_file else (Path(manager.root)
                                             / 'audit-chain.jsonl')
    prev = 'GENESIS'
    if f.is_file():
        try:
            last = [x for x in f.read_text(encoding='utf-8').splitlines()
                    if x.strip()]
            if last:
                prev = json.loads(last[-1]).get('hash') or 'GENESIS'
        except Exception:
            prev = 'GENESIS'
    link = {'row': row, 'prev': prev, 'hash': chain_hash(prev, row)}
    f.parent.mkdir(parents=True, exist_ok=True)
    with open(str(f), 'a', encoding='utf-8', newline='') as fh:
        fh.write(json.dumps(link, ensure_ascii=False) + chr(10))
    try:
        manager.ledger().append(kind, target, event, status=status,
                                changed=False,
                                extra=dict(extra or {},
                                           chain=link['hash'][:16]))
    except Exception:
        pass
    return link


def verify_chain(chain_file):
    """Recompute the whole chain; reports the first broken link."""
    f = Path(chain_file)
    if not f.is_file():
        return {'ok': False, 'reason': 'no chain file', 'links': 0}
    prev = 'GENESIS'
    n = 0
    for line in f.read_text(encoding='utf-8').splitlines():
        if not line.strip():
            continue
        link = json.loads(line)
        n += 1
        if link.get('prev') != prev:
            return {'ok': False, 'reason': 'broken-prev', 'at': n,
                    'links': n}
        payload = link.get('row')
        if payload is None:
            payload = link.get('record') or {}
        want = chain_hash(prev, payload)
        if want != link.get('hash'):
            return {'ok': False, 'reason': 'hash-mismatch', 'at': n,
                    'links': n}
        prev = link['hash']
    return {'ok': True, 'links': n, 'head': prev}


def sign_chain(chain_file, key=None, out=None, kms=None):
    """Sign the chain head (release provenance / tamper seal).

    With kms=<kms.HsmKms | SoftHsm | provider> the signature comes from the
    key back end instead of a raw in-process HMAC key, so the sealing key
    never has to live in the caller: the KMS wraps/signs it."""
    v = verify_chain(chain_file)
    if not v.get('ok'):
        return {'ok': False, 'reason': v.get('reason')}
    rec = {'chain': str(chain_file), 'head': v['head'], 'links': v['links'],
           'ts': time.time()}
    if kms is not None:
        sig = kms.sign(str(v['head']).encode())
        rec.update({'alg': sig.get('alg', 'HMAC-SHA256'),
                    'signature': sig.get('signature'),
                    'key_id': sig.get('key_id')})
        try:
            rec['key_backend'] = (kms.stats() or {}).get('backend')
        except Exception:
            rec['key_backend'] = None
    else:
        kb = key if isinstance(key, bytes) else str(key or '').encode()
        rec.update({'alg': 'HMAC-SHA256',
                    'signature': hmac.new(kb, str(v['head']).encode(),
                                          hashlib.sha256).hexdigest()})
    p = Path(out) if out else Path(str(chain_file) + '.sig.json')
    with open(str(p), 'w', encoding='utf-8', newline='') as f:
        f.write(json.dumps(rec, ensure_ascii=False, indent=1))
    rec['ok'] = True
    rec['path'] = str(p)
    return rec


def verify_chain_signature(chain_file, key=None, sig_file=None, kms=None):
    v = verify_chain(chain_file)
    p = Path(sig_file) if sig_file else Path(str(chain_file) + '.sig.json')
    if not p.is_file():
        return {'ok': False, 'reason': 'no signature'}
    rec = json.loads(p.read_text(encoding='utf-8'))
    if kms is not None:
        sig = kms.sign(str(rec.get('head')).encode(),
                       key_id=rec.get('key_id')) if rec.get('key_id') \
            else kms.sign(str(rec.get('head')).encode())
        want = sig.get('signature')
    else:
        kb = key if isinstance(key, bytes) else str(key or '').encode()
        want = hmac.new(kb, str(rec.get('head')).encode(),
                        hashlib.sha256).hexdigest()
    return {'ok': bool(v.get('ok')) and want == rec.get('signature'),
            'chain_ok': v.get('ok'), 'head_matches': rec.get('head')
            == v.get('head'), 'key_id': rec.get('key_id'),
            'key_backend': rec.get('key_backend')}


# ------------------------------------------------- quota / rate limiting
class QuotaGuard:
    """Per-namespace quota + rate limit for the global redis, so one
    tenant cannot exhaust the shared server."""

    def __init__(self, runtime, max_keys=10000, max_ops_per_s=200.0):
        self.rt = runtime
        self.max_keys = int(max_keys)
        self.max_ops_per_s = float(max_ops_per_s)
        self._win = {'t': 0.0, 'n': 0}
        self.rejected = 0

    def admit(self, ops=1):
        now = time.time()
        if now - self._win['t'] >= 1.0:
            self._win = {'t': now, 'n': 0}
        if self._win['n'] + ops > self.max_ops_per_s:
            self.rejected += 1
            return {'ok': False, 'reason': 'rate-limited',
                    'window_ops': self._win['n']}
        keys = len(self.rt.keyspace())
        if keys > self.max_keys:
            self.rejected += 1
            return {'ok': False, 'reason': 'namespace-quota-exceeded',
                    'keys': keys, 'max_keys': self.max_keys}
        self._win['n'] += ops
        return {'ok': True, 'window_ops': self._win['n'], 'keys': keys}

    def stats(self):
        return {'max_keys': self.max_keys,
                'max_ops_per_s': self.max_ops_per_s,
                'window_ops': self._win['n'], 'rejected': self.rejected,
                'keys': len(self.rt.keyspace())}


# ------------------------------------------------ key envelope versioning
def envelope_v2(raw, key_id, aad=b''):
    """Versioned key envelope: 'PCFV2:<key_id>:<aad_b64>:<hex payload>'.
    v1 ('PCFER:'/plaintext) files keep working - readers dispatch on the
    prefix, so a store can be migrated one key at a time."""
    import base64
    if isinstance(raw, str):
        raw = raw.encode()
    return b'PCFV2:' + str(key_id).encode() + b':' + base64.urlsafe_b64encode(
        aad) + b':' + raw.hex().encode()


def parse_envelope(blob):
    """Return {'version', 'key_id', 'aad', 'payload'} for any envelope."""
    if isinstance(blob, str):
        blob = blob.encode()
    if blob.startswith(b'PCFV2:'):
        rest = blob[len(b'PCFV2:'):]
        key_id, aad_b64, hex_payload = rest.split(b':', 2)
        import base64
        return {'version': 2, 'key_id': key_id.decode(),
                'aad': base64.urlsafe_b64decode(aad_b64),
                'payload': bytes.fromhex(hex_payload.decode())}
    if blob.startswith(b'PCFER:'):
        return {'version': 1, 'key_id': None, 'aad': b'',
                'payload': blob}
    return {'version': 0, 'key_id': None, 'aad': b'', 'payload': blob}
