# acvpkat.py - papercrane.unified NIST ACVP known-answer verification (v1.7.0)
#
# Byte-exact verification against the vectors published in the NIST ACVP
# server repository (usnistgov/ACVP-Server, gen-val/json-files):
#   ML-KEM-keyGen-FIPS203/internalProjection.json
#   ML-KEM-encapDecap-FIPS203-tr1/internalProjection.json
# Each vector is fed through this repo's own ML-KEM and the produced
# artefacts are compared byte for byte with the expected ones - key
# generation (d, z -> ek, dk), encapsulation (ek, m -> c, K) and
# decapsulation including the implicit-rejection cases (modified
# ciphertext). A second, independent implementation (kyber-py) is used as a
# cross-check so agreement is not just self-consistency.
from __future__ import annotations

import json
import os


def _load(path):
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def _hex(x):
    return (x or '').upper()


K_OF_SET = {'ML-KEM-512': 2, 'ML-KEM-768': 3, 'ML-KEM-1024': 4}


def run_keygen(path, parameter_set='ML-KEM-512'):
    from . import mlkem as MK
    d = _load(path)
    out = {'file': os.path.basename(os.path.dirname(path)), 'algorithm':
           d.get('algorithm'), 'revision': d.get('revision'),
           'parameter_set': parameter_set, 'total': 0, 'passed': 0,
           'failed': 0, 'first_fail': None}
    for g in d.get('testGroups', []):
        if g.get('parameterSet') != parameter_set:
            continue
        for t in g.get('tests', []):
            out['total'] += 1
            # k must follow the parameter set of the group: the first cut
            # forgot it and every 768/1024 key-generation vector "failed"
            # while the implementation was in fact byte-exact
            ek, dk = MK.keygen(d=bytes.fromhex(t['d']),
                              z=bytes.fromhex(t['z']),
                              k=K_OF_SET.get(parameter_set, 2))
            ek_ok = _hex(ek.hex()) == _hex(t['ek'])
            dk_ok = _hex(dk.hex()) == _hex(t['dk'])
            if ek_ok and dk_ok:
                out['passed'] += 1
            else:
                out['failed'] += 1
                if out['first_fail'] is None:
                    out['first_fail'] = {
                        'tcId': t.get('tcId'), 'ek_match': ek_ok,
                        'dk_match': dk_ok, 'ek_expected': _hex(t['ek'])[:64],
                        'ek_got': _hex(ek.hex())[:64],
                        'dk_expected': _hex(t['dk'])[:64],
                        'dk_got': _hex(dk.hex())[:64]}
    return out


def run_encaps(path, parameter_set='ML-KEM-512'):
    from . import mlkem as MK
    d = _load(path)
    out = {'file': 'encapDecap', 'revision': d.get('revision'),
           'parameter_set': parameter_set, 'total': 0, 'passed': 0,
           'failed': 0, 'first_fail': None}
    for g in d.get('testGroups', []):
        if (g.get('parameterSet') != parameter_set or
                g.get('function') != 'encapsulation'):
            continue
        for t in g.get('tests', []):
            out['total'] += 1
            ct, k = MK.encaps(bytes.fromhex(t['ek']),
                              m=bytes.fromhex(t['m']))
            c_ok = _hex(ct.hex()) == _hex(t['c'])
            k_ok = _hex(k.hex()) == _hex(t['k'])
            if c_ok and k_ok:
                out['passed'] += 1
            else:
                out['failed'] += 1
                if out['first_fail'] is None:
                    out['first_fail'] = {
                        'tcId': t.get('tcId'), 'c_match': c_ok, 'k_match': k_ok,
                        'c_expected': _hex(t['c'])[:64],
                        'c_got': _hex(ct.hex())[:64],
                        'k_expected': _hex(t['k'])[:64],
                        'k_got': _hex(k.hex())[:64]}
    return out


def run_decaps(path, parameter_set='ML-KEM-512'):
    from . import mlkem as MK
    d = _load(path)
    out = {'file': 'encapDecap', 'parameter_set': parameter_set, 'total': 0,
           'passed': 0, 'failed': 0, 'by_reason': {}, 'first_fail': None}
    for g in d.get('testGroups', []):
        if (g.get('parameterSet') != parameter_set or
                g.get('function') != 'decapsulation'):
            continue
        for t in g.get('tests', []):
            out['total'] += 1
            reason = str(t.get('reason', 'unknown'))
            k = MK.decaps(bytes.fromhex(t['dk']), bytes.fromhex(t['c']))
            if _hex(k.hex()) == _hex(t['k']):
                out['passed'] += 1
                out['by_reason'][reason] = out['by_reason'].get(reason,
                                                                [0, 0])
                out['by_reason'][reason][0] += 1
            else:
                out['failed'] += 1
                out['by_reason'][reason] = out['by_reason'].get(reason,
                                                                [0, 0])
                out['by_reason'][reason][1] += 1
                if out['first_fail'] is None:
                    out['first_fail'] = {
                        'tcId': t.get('tcId'), 'reason': reason,
                        'k_expected': _hex(t['k'])[:64],
                        'k_got': _hex(k.hex())[:64]}
    return out


def run_keychecks(path, parameter_set='ML-KEM-512'):
    """ACVP decapsulationKeyCheck / encapsulationKeyCheck groups.

    Only what FIPS 203 actually defines is implemented: the ek type
    (re-encoding) check and the dk length + H(ek) hash check. Vector classes
    that test something else (for example the "noisy linear system" class)
    are reported as UNSUPPORTED rather than silently counted as passes.
    """
    from . import mlkem as MK
    d = _load(path)
    out = {'file': 'encapDecap', 'parameter_set': parameter_set,
           'supported': 0, 'agreed': 0, 'mismatched': 0, 'unsupported': 0,
           'classes': {}, 'first_mismatch': None}
    for g in d.get('testGroups', []):
        if (g.get('parameterSet') != parameter_set or
                'Check' not in str(g.get('function', ''))):
            continue
        for t in g.get('tests', []):
            reason = str(t.get('reason', ''))
            ek = bytes.fromhex(t['ek']) if t.get('ek') else None
            dk = bytes.fromhex(t['dk']) if t.get('dk') else None
            mine = MK.key_checks(ek=ek, dk=dk)
            expected = bool(t.get('testPassed'))
            klass = 'ek' if 'encapsulation' in str(g.get('function')) else 'dk'
            if 'H' in reason or 'hash' in reason.lower():
                got = bool(mine['dk_hash_ok'])
            elif klass == 'ek':
                got = bool(mine['ek_type_ok'])
            else:
                got = bool(mine['dk_len_ok'] and mine['dk_hash_ok'])
            key = '%s:%s' % (klass, reason[:28])
            out['classes'].setdefault(key, [0, 0])
            if 'noisy linear system' in reason:
                out['unsupported'] += 1
                out['classes'][key][0] += 1
                continue
            out['supported'] += 1
            if got == expected:
                out['agreed'] += 1
                out['classes'][key][0] += 1
            else:
                out['mismatched'] += 1
                out['classes'][key][1] += 1
                if out['first_mismatch'] is None:
                    out['first_mismatch'] = {
                        'tcId': t.get('tcId'), 'reason': reason,
                        'expected': expected, 'got': got, 'mine': mine}
    out['ok'] = bool(out['supported'] and out['mismatched'] == 0)
    return out


def run_all(keygen_path, encapdecap_path, parameter_set='ML-KEM-512'):
    checks = [run_keygen(keygen_path, parameter_set),
              run_encaps(encapdecap_path, parameter_set),
              run_decaps(encapdecap_path, parameter_set)]
    for c in checks:
        c['parameter_set'] = parameter_set
    total = sum(c['total'] for c in checks)
    passed = sum(c['passed'] for c in checks)
    return {'checks': checks, 'total': total, 'passed': passed,
            'failed': total - passed,
            'ok': bool(total and passed == total),
            'source': 'usnistgov/ACVP-Server gen-val/json-files '
                      '(ML-KEM FIPS203)'}


def cross_check_kyber_py(rounds=10, d_seed=0, m_seed=0):
    """Independent-implementation interop: kyber-py (a separate FIPS 203
    implementation) must produce the SAME bytes for the same (d, z) and the
    same (ek, m), and must be able to decapsulate our ciphertexts."""
    from . import mlkem as MK
    import kyber_py.ml_kem as KP
    kem = KP.ML_KEM_512
    out = {'rounds': int(rounds), 'keygen_match': 0, 'encaps_match': 0,
           'cross_decaps': 0, 'our_decaps_of_theirs': 0, 'first_diff': None}
    for i in range(int(rounds)):
        d = bytes((d_seed + i + j) % 256 for j in range(32))
        z = bytes((d_seed + 100 + i + j) % 256 for j in range(32))
        m = bytes((m_seed + 7 + i + j) % 256 for j in range(32))
        ek, dk = MK.keygen(d=d, z=z)
        try:
            ek_k, dk_k = kem._keygen_internal(d, z)
        except Exception as e:
            out['first_diff'] = out['first_diff'] or {'error': str(e)[:80]}
            break
        if bytes(ek) == bytes(ek_k) and bytes(dk) == bytes(dk_k):
            out['keygen_match'] += 1
        elif out['first_diff'] is None:
            out['first_diff'] = {'where': 'keygen', 'round': i,
                                 'ek_match': bytes(ek) == bytes(ek_k),
                                 'dk_match': bytes(dk) == bytes(dk_k),
                                 'our_ek': bytes(ek).hex()[:64],
                                 'their_ek': bytes(ek_k).hex()[:64]}
        try:
            c, k = MK.encaps(ek, m=m)
            _a, _b = kem._encaps_internal(ek, m)
            # the reference may return (c, K) or (K, c)
            c_k, k_k = (_a, _b) if len(_a) == MK.CT_BYTES else (_b, _a)
        except Exception as e:
            out['first_diff'] = out['first_diff'] or {'error': str(e)[:80]}
            break
        if bytes(c) == bytes(c_k) and bytes(k) == bytes(k_k):
            out['encaps_match'] += 1
        elif out['first_diff'] is None:
            out['first_diff'] = {'where': 'encaps', 'round': i,
                                 'c_match': bytes(c) == bytes(c_k),
                                 'k_match': bytes(k) == bytes(k_k),
                                 'our_c': bytes(c).hex()[:64],
                                 'their_c': bytes(c_k).hex()[:64]}
        # true interop: they decapsulate our ciphertext, we decapsulate theirs
        if bytes(kem._decaps_internal(dk, bytes(c))) == bytes(k):
            out['cross_decaps'] += 1
        _c, _d = kem._encaps_internal(bytes(ek), m)
        c2, k2 = (_c, _d) if len(_c) == MK.CT_BYTES else (_d, _c)
        if bytes(MK.decaps(dk, bytes(c2))) == bytes(k2):
            out['our_decaps_of_theirs'] += 1
    n = out['rounds']
    out['ok'] = bool(out['keygen_match'] == n and out['encaps_match'] == n and
                     out['cross_decaps'] == n and
                     out['our_decaps_of_theirs'] == n)
    return out
