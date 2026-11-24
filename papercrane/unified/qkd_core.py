# qkd_core.py - papercrane.unified quantum key distribution core (v1.7.0)
#
# Replaces the reliance on quantum_base's bit-level BB84 simulation with a
# simulation that carries ACTUAL photon states: four polarisation states are
# prepared dynamically as complex vectors, transmitted through a channel with
# per-photon loss and depolarising noise, optionally intercepted and
# re-prepared by an eavesdropper, and measured by Bob with the Born rule.
#
# Three things this fixes over the previous arrangement:
#   1. the eavesdropper now behaves correctly: she measures in HER randomly
#      chosen basis and re-prepares the photon in the basis she measured, so
#      the sifted-key QBER comes out at the textbook 0.25 (the earlier model
#      re-prepared in the original basis, which hid the intrusion)
#   2. one threshold constant, shared with pqlink and the rest of the kernel
#   3. real post-processing: a Cascade reconciliation pass and Toeplitz
#      privacy amplification, so "amplification_implemented" is True because
#      it is implemented and measured, not asserted
from __future__ import annotations

import hashlib
import math

import numpy as np

# BB84 security threshold: above this QBER the key is not used at all. This
# module is the single source of truth for the value; pqlink and the rest of
# the kernel import it instead of keeping private copies.
QBER_THRESHOLD = 0.11

# polarisation states: rectilinear {0: 0 deg, 1: 90 deg}, diagonal {0: 45,
# 1: 135}; each is prepared as a two-dimensional complex vector in the
# rectilinear basis
_STATES = {
    ('R', 0): np.array([1.0, 0.0], dtype=complex),
    ('R', 1): np.array([0.0, 1.0], dtype=complex),
    ('D', 0): np.array([1.0, 1.0], dtype=complex) / math.sqrt(2),
    ('D', 1): np.array([1.0, -1.0], dtype=complex) / math.sqrt(2),
}


def prepare(bit, basis):
    """Dynamically prepare one photon state (no lookup of a precomputed
    measurement result: the state vector is built here)."""
    return _STATES[(basis, int(bit))].copy()


def measure(state, basis, rng):
    """Born-rule measurement in the given basis -> (bit, state_after)."""
    proj = _STATES[(basis, 0)]
    amp = np.vdot(proj, state)
    p0 = float((amp.conjugate() * amp).real)
    bit = 0 if rng.random() < p0 else 1
    return bit, _STATES[(basis, bit)].copy()


class Channel:
    """Fibre-like channel: per-photon transmission probability and
    depolarising noise."""

    def __init__(self, loss=0.0, depol=0.0, seed=0):
        self.loss = float(loss)
        self.depol = float(depol)
        self.rng = np.random.default_rng(int(seed))
        self.lost = 0
        self.depolarised = 0

    def transmit(self, state):
        if self.rng.random() < self.loss:
            self.lost += 1
            return None
        if self.depol > 0 and self.rng.random() < self.depol:
            # with probability p/2 swap to the orthogonal state of a random
            # basis: an X or Z flip
            self.depolarised += 1
            op = self.rng.integers(0, 2)
            s = state.copy()
            if op == 0:
                s = s[::-1]
            else:
                s[1] = -s[1]
            return s
        return state


class InterceptResend:
    """Eve: measures in a randomly chosen basis and RE-PREPARES the photon
    in that basis. That resend semantics is what makes her detectable - the
    sifted key then carries a 25% error rate."""

    def __init__(self, seed=0):
        self.rng = np.random.default_rng(int(seed))
        self.intercepted = 0
        self.basis_flips = 0

    def intercept(self, state):
        basis = 'R' if self.rng.random() < 0.5 else 'D'
        bit, restate = measure(state, basis, self.rng)
        self.intercepted += 1
        return restate


def run_bb84(n=256, loss=0.0, depol=0.0, eve=False, seed=1):
    """One BB84 run with real state preparation, transmission and
    measurement."""
    rng = np.random.default_rng(int(seed))
    ch = Channel(loss=loss, depol=depol, seed=int(seed) + 1)
    ev = InterceptResend(seed=int(seed) + 2) if eve else None
    a_bits = rng.integers(0, 2, int(n))
    a_bases = np.where(rng.random(int(n)) < 0.5, 'R', 'D')
    b_bases = np.where(rng.random(int(n)) < 0.5, 'R', 'D')
    sifted_a, sifted_b, sifted_bases = [], [], []
    for i in range(int(n)):
        st = prepare(int(a_bits[i]), str(a_bases[i]))
        st = ch.transmit(st)
        if st is None:
            continue
        if ev is not None:
            st = ev.intercept(st)
        bit, _ = measure(st, str(b_bases[i]), rng)
        if a_bases[i] == b_bases[i]:
            sifted_a.append(int(a_bits[i]))
            sifted_b.append(int(bit))
            sifted_bases.append(str(a_bases[i]))
    a = np.array(sifted_a, dtype=np.int64)
    b = np.array(sifted_b, dtype=np.int64)
    qber = float((a != b).mean()) if len(a) else 0.0
    return {'alice': a, 'bob': b, 'bases': sifted_bases,
            'sent': int(n), 'sifted': int(len(a)),
            'basis_match': round(len(a) / max(1, int(n)), 4),
            'qber': round(qber, 4), 'lost': ch.lost,
            'eavesdrop': bool(eve), 'intercepted': (ev.intercepted if ev
                                                    else 0),
            'aborted': bool(qber > QBER_THRESHOLD)}


def cascade(alice, bob, block=8, passes=4, seed=7):
    """Minimal Cascade: parity exchange per block, binary search inside a
    disagreeing block, then shuffled re-passes. Returns the corrected key and
    the number of leaked parity bits (which is what privacy amplification has
    to remove)."""
    a = np.array(alice, dtype=np.int64)
    b = np.array(bob, dtype=np.int64)
    rng = np.random.default_rng(int(seed))
    errors_before = int((a != b).sum())
    leaked = 0
    size = int(block)
    total_rounds = 0
    n = len(a)
    for p in range(int(passes)):
        order = rng.permutation(n) if p else np.arange(n)
        perm_a, perm_b = a[order], b[order]
        for start in range(0, n, size):
            end = min(n, start + size)
            seg_a = perm_a[start:end]
            seg_b = perm_b[start:end]
            leaked += 1
            total_rounds += 1
            if int(seg_a.sum() % 2) == int(seg_b.sum() % 2):
                continue
            lo, hi = start, end
            while hi - lo > 1:
                mid = (lo + hi) // 2
                leaked += 1
                total_rounds += 1
                if int(perm_a[lo:mid].sum() % 2) == \
                        int(perm_b[lo:mid].sum() % 2):
                    lo = mid
                else:
                    hi = mid
            perm_b[lo] ^= 1
        b[order] = perm_b
        size *= 2
    errors_after = int((a != b).sum())
    return {'corrected': b, 'errors_before': errors_before,
            'errors_after': errors_after, 'leaked_bits': int(leaked),
            'rounds': total_rounds, 'ok': errors_after == 0}


def toeplitz_pa(bits, out_len, seed=0):
    """Toeplitz-hash privacy amplification over GF(2): a random Toeplitz
    matrix (built from a seeded keystream) maps n input bits to out_len
    bits."""
    x = np.array(bits, dtype=np.uint8)
    n = len(x)
    out_len = int(out_len)
    if out_len <= 0 or out_len > n:
        raise ValueError('out_len must be in (0, n]')
    need = n + out_len - 1
    stream = hashlib.shake_256(bytes([seed & 0xFF]) + b'pc-toeplitz').digest(
        (need + 7) // 8)
    r = np.unpackbits(np.frombuffer(stream, dtype=np.uint8),
                      bitorder='little')[:need].astype(np.uint8)
    # row i of the Toeplitz matrix is r[i : i + n] reversed; the vector of
    # parities is the convolution of x with r
    conv = np.convolve(x[::-1], r).astype(np.int64)
    return (conv[n - 1:n - 1 + out_len] % 2).astype(np.uint8)


def post_process(run, safety=32, cascade_block=8, passes=4):
    """Cascade + Toeplitz privacy amplification on a BB84 run."""
    a, b = run['alice'], run['bob']
    rec = cascade(a, b, block=cascade_block, passes=passes)
    n = len(a)
    room = n - rec['leaked_bits'] - int(safety)
    out = {'sifted': int(n), 'qber': run['qber'],
           'errors_before': rec['errors_before'],
           'errors_after': rec['errors_after'],
           'leaked_bits': rec['leaked_bits'], 'rounds': rec['rounds'],
           'reconciled': bool(rec['errors_after'] == 0)}
    if not out['reconciled'] or room < 16:
        out['amplified_bits'] = 0
        out['ok'] = False
        return out
    key_a = toeplitz_pa(a, room, seed=1)
    key_b = toeplitz_pa(rec['corrected'], room, seed=1)
    out['amplified_bits'] = int(room)
    out['keys_match'] = bool(np.array_equal(key_a, key_b))
    out['key_sha256'] = hashlib.sha256(key_a.tobytes()).hexdigest()[:16]
    out['amplification_implemented'] = True
    out['ok'] = bool(out['keys_match'] and out['amplified_bits'] > 0)
    return out


def verify_qkd(runs=6, length=256, seed=11):
    """Multi-level QKD verification on the state-level simulation."""
    levels = {}
    clean = [run_bb84(n=length, seed=seed + i) for i in range(int(runs))]
    qbers = [r['qber'] for r in clean]
    l1 = {'runs': len(clean), 'mean_sifted': round(
        float(np.mean([r['sifted'] for r in clean])), 1),
        'basis_match': round(float(np.mean([r['basis_match']
                                            for r in clean])), 4)}
    l1['ok'] = bool(l1['basis_match'] > 0.3 and l1['mean_sifted'] > 0)
    levels['state_preparation'] = l1

    l2 = {'clean_qber_max': round(max(qbers), 4),
          'clean_qber_mean': round(float(np.mean(qbers)), 4),
          'eve_qber_mean': None, 'threshold': QBER_THRESHOLD}
    eves = [run_bb84(n=length, eve=True, seed=500 + i)
            for i in range(int(runs))]
    l2['eve_qber_mean'] = round(float(np.mean([r['qber'] for r in eves])), 4)
    l2['eve_qber_min'] = round(min(r['qber'] for r in eves), 4)
    l2['clean_quiet'] = bool(l2['clean_qber_max'] <= 0.02)
    l2['eve_detected'] = bool(l2['eve_qber_min'] > QBER_THRESHOLD)
    l2['eve_near_quarter'] = bool(abs(l2['eve_qber_mean'] - 0.25) < 0.06)
    l2['aborted'] = int(sum(1 for r in eves if r['aborted']))
    l2['ok'] = bool(l2['clean_quiet'] and l2['eve_detected'] and
                    l2['eve_near_quarter'])
    levels['intercept_resend_detection'] = l2

    noisy = run_bb84(n=length, depol=0.06, seed=31)
    pp = post_process(noisy)
    l3 = {'qber': noisy['qber'], 'errors_before': pp['errors_before'],
          'errors_after': pp['errors_after'],
          'leaked_bits': pp['leaked_bits'], 'sifted': pp['sifted'],
          'amplified_bits': pp['amplified_bits'],
          'keys_match': pp.get('keys_match'),
          'amplification_implemented': pp['amplification_implemented']}
    l3['ok'] = bool(pp['reconciled'] and pp.get('keys_match') and
                    pp['amplification_implemented'] and
                    pp['amplified_bits'] > 0)
    levels['cascade_and_toeplitz'] = l3

    prints = set()
    for i in range(8):
        r = run_bb84(n=128, seed=900 + i)
        prints.add(hashlib.sha256(r['bob'].tobytes()).hexdigest())
    levels['key_hygiene'] = {'runs': 8, 'distinct': len(prints),
                             'ok': bool(len(prints) == 8)}

    try:
        from . import pqlink as P
        kem = P.HybridKem(qkd_bits=length)
        kp = kem.keypair()
        good = kem.encapsulate(kp)
        kem.force_eavesdrop = True
        bad = kem.encapsulate(kp)
        kem.force_eavesdrop = False
        levels['kem_integration'] = {
            'clean_used': bool(good['quantum'].get('used_in_session')),
            'loud_used': bool(bad['quantum'].get('used_in_session')),
            'loud_aborted': bool(bad['quantum'].get('aborted')),
            'session_matches': bool(kem.decapsulate(kp, bad)['matches']),
            'ok': bool(good['quantum'].get('used_in_session') and
                       not bad['quantum'].get('used_in_session') and
                       bad['quantum'].get('aborted'))}
    except Exception as e:
        levels['kem_integration'] = {'ok': False, 'error': str(e)[:80]}
    ok = all(v.get('ok') for v in levels.values())
    return {'levels': levels, 'levels_ok': sum(1 for v in levels.values()
                                               if v.get('ok')),
            'levels_total': len(levels), 'ok': ok, 'hardware': False,
            'source': 'state-level BB84 simulation (photon states prepared '
                      'dynamically; still no fibre, no detectors)'}
