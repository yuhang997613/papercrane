# rustkat.py - papercrane.unified harness for the Rust constant-time ML-KEM
# (v1.7.0). The crate in rust/pc_mlkem is dependency-free and carries its own
# Keccak; this module rebuilds the ACVP vector file from the vendored NIST
# JSON, runs the crate against it and reports the byte-exact totals, plus an
# optional dudect-style timing check.
from __future__ import annotations

import json
import os
import subprocess


def crate_dir(root=None):
    here = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(os.path.dirname(os.path.dirname(here)), 'rust',
                        'pc_mlkem')


def binary_path(root=None):
    d = crate_dir(root)
    for name in ('pc_mlkem.exe', 'pc_mlkem'):
        p = os.path.join(d, 'target', 'release', name)
        if os.path.isfile(p):
            return p
    return None


K_OF_SET = {'ML-KEM-512': 2, 'ML-KEM-768': 3, 'ML-KEM-1024': 4}


def write_vectors(out_path):
    """Turn the vendored ACVP JSON into the crate's line format."""
    here = os.path.dirname(os.path.abspath(__file__))
    vdir = os.path.join(here, 'vectors', 'acvp')
    kg = json.load(open(os.path.join(
        vdir, 'ML-KEM-keyGen-FIPS203.internalProjection.json'),
        encoding='utf-8'))
    ed = json.load(open(os.path.join(
        vdir, 'ML-KEM-encapDecap-FIPS203-tr1.internalProjection.json'),
        encoding='utf-8'))
    lines = []
    for g in kg['testGroups']:
        k = K_OF_SET[g['parameterSet']]
        for t in g['tests']:
            lines.append('KEYGEN %d %s %s %s %s' %
                         (k, t['d'], t['z'], t['ek'], t['dk']))
    for g in ed['testGroups']:
        fn = g.get('function')
        k = K_OF_SET[g['parameterSet']]
        for t in g.get('tests', []):
            if fn == 'encapsulation':
                lines.append('ENCAPS %d %s %s %s %s' %
                             (k, t['ek'], t['m'], t['c'], t['k']))
            elif fn == 'decapsulation':
                lines.append('DECAPS %d %s %s %s' % (k, t['dk'], t['c'],
                                                     t['k']))
    with open(out_path, 'w', encoding='utf-8', newline='') as f:
        f.write('\n'.join(lines) + '\n')
    return len(lines)


def run(vectors_path, timeout=600):
    """Run the built binary against the vectors (no cargo invocation)."""
    exe = binary_path()
    if exe is None:
        return {'available': False, 'ok': False,
                'reason': 'rust artifact not built in this environment'}
    sel = subprocess.run([exe, '--selftest'], capture_output=True, text=True,
                         timeout=timeout)
    vec = subprocess.run([exe, '--vectors', vectors_path],
                         capture_output=True, text=True, timeout=timeout)
    out = {'available': True, 'selftest_output': sel.stdout.strip(),
           'vectors_output': vec.stdout.strip(),
           'sha3_kat': 'true' in sel.stdout.splitlines()[0] if
           sel.stdout.strip() else False}
    for line in vec.stdout.splitlines():
        if line.startswith('RESULT'):
            parts = line.split()
            out['passed'], out['total'] = parts[1].split('/')
            out['passed'] = int(out['passed'])
            out['total'] = int(out['total'])
            out['first_mismatch'] = line.split('first_mismatch=')[1]
    out['round_trip_all_sets'] = sel.stdout.count('round_trip=true') == 3 and \
        sel.stdout.count('implicit_rejection=true') == 3
    out['ok'] = bool(out.get('total') == 210 and
                     out.get('passed') == 210 and out['sha3_kat'] and
                     out['round_trip_all_sets'])
    return out


def timing_check(samples=4000, timeout=1200):
    """dudect-style timing test: valid vs modified ciphertext. The statistic
    is reported as measured; a small |t| is evidence, not proof."""
    exe = binary_path()
    if exe is None:
        return {'available': False}
    r = subprocess.run([exe, '--dudect', str(int(samples))],
                       capture_output=True, text=True, timeout=timeout)
    line = r.stdout.strip().splitlines()[-1] if r.stdout.strip() else ''
    out = {'available': True, 'raw': line}
    for part in line.split():
        if part.startswith('|t|='):
            out['t'] = float(part[4:])
        if part.startswith('n='):
            out['n'] = int(part[2:])
    return out
