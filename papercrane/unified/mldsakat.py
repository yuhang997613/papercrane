import hashlib
import json
import os
import subprocess, os
from papercrane.unified import mldsa as M

def run_keygen(path):
    d = json.load(open(path, encoding='utf-8'))
    res = {}
    for g in d['testGroups']:
        name = g['parameterSet']
        n = ok = 0
        first = None
        for t in g['tests']:
            n += 1
            pk, sk = M.keygen(bytes.fromhex(t['seed']), name)
            pk_ok = pk.hex().upper() == t['pk'].upper()
            sk_ok = sk.hex().upper() == t['sk'].upper()
            if pk_ok and sk_ok:
                ok += 1
            elif first is None:
                exp = bytes.fromhex(t['pk'])
                diff = next((i for i in range(min(len(pk), len(exp)))
                             if pk[i] != exp[i]), -1)
                first = {'tcId': t['tcId'], 'pk_ok': pk_ok, 'sk_ok': sk_ok,
                         'len': [len(pk), len(exp)],
                         'first_diff_byte': diff,
                         'exp': exp[max(0, diff - 2):diff + 6].hex().upper(),
                         'got': pk[max(0, diff - 2):diff + 6].hex().upper()}
        res[name] = {'passed': ok, 'total': n, 'first_fail': first}
    return res


def run_siggen(path, name='ML-DSA-44', limit=None, pure_only=True):
    """Sign the ACVP sigGen vectors. Deterministic signing uses rnd = 0^32,
    and the message is wrapped per FIPS 204 Algorithm 2 (pure interface:
    0x00 || |ctx| || ctx || M)."""
    import json
    from papercrane.unified.mldsa import sign_internal
    from papercrane.unified.mldsa import verify_internal
    d = json.load(open(path, encoding='utf-8'))
    n = ok = 0
    first = None
    for g in d['testGroups']:
        if g.get('parameterSet') != name:
            continue
        if pure_only and g.get('preHash') != 'pure':
            continue
        for t in g.get('tests', []):
            if limit and n >= limit:
                break
            n += 1
            sk = bytes.fromhex(t['sk'])
            msg = bytes.fromhex(t['message'])
            ctx = bytes.fromhex(t['context'])
            mprime = b'\x00' + bytes([len(ctx)]) + ctx + msg
            sig = sign_internal(sk, mprime, name)
            if sig.hex().upper() == t['signature'].upper():
                ok += 1
            elif first is None:
                exp = bytes.fromhex(t['signature'])
                diff = next((i for i in range(min(len(sig), len(exp)))
                             if sig[i] != exp[i]), -1)
                first = {'tcId': t['tcId'], 'len': [len(sig), len(exp)],
                         'first_diff': diff,
                         'exp': exp[max(0, diff):diff + 8].hex().upper(),
                         'got': sig[max(0, diff):diff + 8].hex().upper()}
    return {'passed': ok, 'total': n, 'first_fail': first}


def run_sigver(path, name='ML-DSA-44', limit=None, pure_only=True):
    import json
    from papercrane.unified.mldsa import verify_internal
    d = json.load(open(path, encoding='utf-8'))
    n = ok = 0
    first = None
    for g in d['testGroups']:
        if g.get('parameterSet') != name:
            continue
        if pure_only and g.get('preHash') != 'pure':
            continue
        for t in g.get('tests', []):
            if limit and n >= limit:
                break
            n += 1
            pk = bytes.fromhex(t['pk'])
            msg = bytes.fromhex(t['message'])
            ctx = bytes.fromhex(t['context'])
            mprime = b'\x00' + bytes([len(ctx)]) + ctx + msg
            got = verify_internal(pk, mprime, bytes.fromhex(t['signature']),
                                  name)
            if bool(got) == bool(t['testPassed']):
                ok += 1
            elif first is None:
                first = {'tcId': t['tcId'], 'expected': t['testPassed'],
                         'got': bool(got), 'reason': t.get('reason')}
    return {'passed': ok, 'total': n, 'first_fail': first}


# FIPS 204 Table 2: the pre-hash OIDs. The ACVP hashAlg field carries the
# NAME ('SHA2-256', 'SHAKE-128', ...) - reading it as a number was how the
# first cut of this harness mis-mapped every pre-hash group.
_OID_PREFIX = '06096086480165030402'
HASH_OID = {
    'SHA2-224': ('sha224', _OID_PREFIX + '04'),
    'SHA2-256': ('sha256', _OID_PREFIX + '01'),
    'SHA2-384': ('sha384', _OID_PREFIX + '02'),
    'SHA2-512': ('sha512', _OID_PREFIX + '03'),
    'SHA2-512/224': ('sha512_224', _OID_PREFIX + '05'),
    'SHA2-512/256': ('sha512_256', _OID_PREFIX + '06'),
    'SHA3-224': ('sha3_224', _OID_PREFIX + '07'),
    'SHA3-256': ('sha3_256', _OID_PREFIX + '08'),
    'SHA3-384': ('sha3_384', _OID_PREFIX + '09'),
    'SHA3-512': ('sha3_512', _OID_PREFIX + '0A'),
    'SHAKE-128': ('shake_128:32', _OID_PREFIX + '0B'),
    'SHAKE-256': ('shake_256:64', _OID_PREFIX + '0C'),
}


def _digest(name, data):
    if name.startswith('shake_'):
        fn, n = name.split(':')
        return hashlib.new(fn, data).digest(int(n))
    return hashlib.new(name, data).digest()


def prehash_digest(alg_name, data):
    name, oid = HASH_OID[alg_name]
    return bytes.fromhex(oid) + _digest(name, data)


def _prehash_msg(message, context, algo):
    return (b'\x01' + bytes([len(context)]) + context +
            prehash_digest(algo, message))


def _message_for(group, t, algo):
    """Build mu / M' exactly as FIPS 204 Algorithm 2/3 prescribes."""
    ctx = bytes.fromhex(t.get('context') or '')
    if group.get('externalMu'):
        return None, bytes.fromhex(t['mu'])
    msg = bytes.fromhex(t['message'])
    if group.get('signatureInterface') == 'internal':
        return msg, None
    if group.get('preHash') == 'preHash':
        return _prehash_msg(msg, ctx, t.get('hashAlg') or algo), None
    return b'\x00' + bytes([len(ctx)]) + ctx + msg, None


def run_siggen_all(path, name='ML-DSA-44', algo='sha3-256', limit=None):
    """Every sigGen group type: pure/preHash, internal/external, externalMu,
    deterministic and hedged (the vectors carry rnd)."""
    import json
    from papercrane.unified.mldsa import sign_internal
    d = json.load(open(path, encoding='utf-8'))
    per = {}
    for g in d['testGroups']:
        if g.get('parameterSet') != name:
            continue
        key = '%s/%s/extMu=%s/det=%s' % (g.get('signatureInterface'),
                                         g.get('preHash'),
                                         g.get('externalMu'),
                                         g.get('deterministic'))
        n = ok = 0
        first = None
        for t in g.get('tests', []):
            if limit and n >= limit:
                break
            n += 1
            msg, mu = _message_for(g, t, algo)
            rnd = bytes.fromhex(t['rnd']) if t.get('rnd') else None
            sig = sign_internal(bytes.fromhex(t['sk']), msg, name, rnd=rnd,
                                mu=mu)
            if sig.hex().upper() == t['signature'].upper():
                ok += 1
            elif first is None:
                exp = bytes.fromhex(t['signature'])
                first = {'tcId': t['tcId'],
                         'first_diff': next((i for i in range(min(len(sig),
                                        len(exp))) if sig[i] != exp[i]), -1)}
        per[key] = {'passed': ok, 'total': n, 'first_fail': first}
    return per


def run_sigver_all(path, name='ML-DSA-44', limit=None):
    """Every sigVer group type: pure/preHash, internal/external, externalMu."""
    import json
    from papercrane.unified.mldsa import verify_internal
    d = json.load(open(path, encoding='utf-8'))
    per = {}
    for g in d['testGroups']:
        if g.get('parameterSet') != name:
            continue
        key = '%s/%s/extMu=%s' % (g.get('signatureInterface'),
                                  g.get('preHash'), g.get('externalMu'))
        n = ok = 0
        first = None
        for t in g.get('tests', []):
            if limit and n >= limit:
                break
            n += 1
            msg, mu = _message_for(g, t, t.get('hashAlg'))
            got = verify_internal(bytes.fromhex(t['pk']), msg,
                                  bytes.fromhex(t['signature']), name, mu=mu)
            if bool(got) == bool(t['testPassed']):
                ok += 1
            elif first is None:
                first = {'tcId': t['tcId'], 'expected': t['testPassed'],
                         'got': bool(got), 'reason': t.get('reason')}
        per[key] = {'passed': ok, 'total': n, 'first_fail': first}
    return per


# ---------------------------------------------- Rust constant-time ML-DSA
def _rust_dir():
    here = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(os.path.dirname(os.path.dirname(here)), 'rust',
                        'pc_mldsa')


def rust_binary():
    d = _rust_dir()
    for name in ('pc_mldsa.exe', 'pc_mldsa'):
        p = os.path.join(d, 'target', 'release', name)
        if os.path.isfile(p):
            return p
    return None


def write_rust_vectors(out_path):
    """The crate's line format, built from the vendored ACVP vectors with the
    message already formatted (pure/preHash/internal/externalMu) so the Rust
    side needs no context or pre-hash logic of its own."""
    import json
    here = os.path.dirname(os.path.abspath(__file__))
    vdir = os.path.join(here, 'vectors', 'acvp')
    lines = []
    kg = json.load(open(os.path.join(vdir, 'ML-DSA-keyGen-FIPS204.json'),
                        encoding='utf-8'))
    for g in kg['testGroups']:
        k = K_OF_SET_MLDSA[g['parameterSet']]
        for t in g['tests']:
            lines.append('KEYGEN %d %s %s %s' % (k, t['seed'], t['pk'],
                                                 t['sk']))
    for name, n in (('ML-DSA-sigGen-FIPS204', 2),
                    ('ML-DSA-sigVer-FIPS204', 2)):
        d = json.load(open(os.path.join(vdir, name + '.json'),
                           encoding='utf-8'))
        for g in d['testGroups']:
            k = K_OF_SET_MLDSA[g['parameterSet']]
            ext_mu = bool(g.get('externalMu'))
            for t in g.get('tests', [])[:n]:
                msg, mu = _message_for(g, t, t.get('hashAlg'))
                payload = mu if mu is not None else msg
                rnd = t.get('rnd') or '-'
                if name.endswith('sigGen-FIPS204'):
                    tag = 'SIGNMU' if ext_mu else 'SIGN'
                    lines.append('%s %d %s %s %s %s' %
                                 (tag, k, t['sk'], payload.hex(), rnd,
                                  t['signature']))
                else:
                    tag = 'VERIFYMU' if ext_mu else 'VERIFY'
                    lines.append('%s %d %s %s %s %d' %
                                 (tag, k, t['pk'], payload.hex(),
                                  t['signature'], 1 if t['testPassed'] else 0))
    with open(out_path, 'w', encoding='utf-8', newline='') as f:
        f.write('\n'.join(lines) + '\n')
    return len(lines)


def run_rust(vectors_path, timeout=900):
    exe = rust_binary()
    if exe is None:
        return {'available': False, 'ok': False,
                'reason': 'rust artifact not built in this environment'}
    sel = subprocess.run([exe, '--selftest'], capture_output=True, text=True,
                         timeout=timeout)
    vec = subprocess.run([exe, '--vectors', vectors_path],
                         capture_output=True, text=True, timeout=timeout)
    out = {'available': True, 'selftest_output': sel.stdout.strip(),
           'sha3_kat': 'true' in (sel.stdout.splitlines() or [''])[0],
           'round_trip_all_sets': sel.stdout.count('verify=true') == 3 and
           sel.stdout.count('tamper_rejected=true') == 3}
    for line in vec.stdout.splitlines():
        if line.startswith('RESULT'):
            out['passed'], out['total'] = [int(x) for x in
                                           line.split()[1].split('/')]
            out['first_mismatch'] = line.split('first_mismatch=')[1]
    out['ok'] = bool(out.get('total') and out['passed'] == out['total'] and
                     out['sha3_kat'] and out['round_trip_all_sets'])
    return out


def rust_timing(samples=20, timeout=1200):
    exe = rust_binary()
    if exe is None:
        return {'available': False}
    r = subprocess.run([exe, '--dudect', str(int(samples))],
                       capture_output=True, text=True, timeout=timeout)
    line = (r.stdout.strip().splitlines() or [''])[-1]
    out = {'available': True, 'raw': line}
    for part in line.split():
        if part.startswith('|t|='):
            out['t'] = float(part[4:])
    return out


K_OF_SET_MLDSA = {'ML-DSA-44': 4, 'ML-DSA-65': 6, 'ML-DSA-87': 8}
