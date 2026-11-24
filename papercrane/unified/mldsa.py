# mldsa.py - papercrane.unified ML-DSA (FIPS 204) primitives (v1.7.0)
#
# STEP 1 of the ML-DSA plan, deliberately scoped to the primitives and their
# unit-level verification against INDEPENDENT computations (naive O(n^2)
# polynomial product, direct range/round-trip properties, hint consistency).
# No key generation or signing is claimed by this module yet: the point of
# this file is that every building block is proven before anything is built on
# top of it - the ML-KEM experience showed that a self-consistent but wrong
# primitive passes round trips and only the vectors expose it.
from __future__ import annotations

import hashlib
import math

import numpy as np

Q = 8380417
N = 256
ZETA = 1753          # primitive 512th root of unity mod q
D = 13               # dropped bits in Power2Round

# parameter sets (FIPS 204 Table 1)
SETS = {
    'ML-DSA-44': {'k': 4, 'l': 4, 'eta': 2, 'tau': 39, 'beta': 78,
                  'gamma1': 1 << 17, 'gamma2': (Q - 1) // 88, 'omega': 80},
    'ML-DSA-65': {'k': 6, 'l': 5, 'eta': 4, 'tau': 49, 'beta': 196,
                  'gamma1': 1 << 19, 'gamma2': (Q - 1) // 32, 'omega': 55},
    'ML-DSA-87': {'k': 8, 'l': 7, 'eta': 2, 'tau': 60, 'beta': 120,
                  'gamma1': 1 << 19, 'gamma2': (Q - 1) // 32, 'omega': 75},
}

# length of c~ in bytes = lambda/4 (FIPS 204 Table 1)
LAMBDA = {'ML-DSA-44': 32, 'ML-DSA-65': 48, 'ML-DSA-87': 64}


def _zetas():
    out = [0] * 256
    for i in range(256):
        r = int(format(i, '08b')[::-1], 2)
        out[i] = pow(ZETA, r, Q)
    return out


ZETAS = _zetas()
INV256 = pow(256, -1, Q)


def modq(x):
    return np.mod(np.asarray(x, dtype=np.int64), Q)


# ------------------------------------------------------------------- NTT
# NTT implementation note (v1.7.0). Structure (a) is what ships: the C
# reference nesting (length 128 -> 1, one precomputed zeta per block,
# zetas[i] = zeta^Brv8(i)). It reproduces the ring product and the inverse
# round trip exactly, and its sampled matrix A[0,0] matches an independent
# implementation coefficient for coefficient.
#
# CORRECTION (2026-10-09, measured): an earlier revision of this note also
# claimed that (a) leaves "the resulting t1" NOT matching the ACVP keyGen
# vectors, and that finding the right NTT-domain basis was a remaining task.
# That is no longer true and the claim is withdrawn. Re-measured against the
# vendored NIST vectors, ML-DSA keyGen is byte-exact for all three parameter
# sets -- ML-DSA-44/65/87 25/25 each, 75/75 total, pk and sk both compared,
# first_fail=None (see mldsakat.run_keygen, and PAPERCRANE_UNIFIED.md 16.14,
# which already recorded 75/75 on 2026-09-25 -- thirteen days before this note
# was corrected). The gap was closed by the keyGen fixes listed there, in
# particular the inverse-NTT zeta order, the ExpandA nonce byte order
# rho||j||i, and the c~ length being lambda/4 rather than k-indexed.
#
# Structure (b) -- a direct transcription of the standard pseudo-code
# (Algorithm 41/42, m ascending with zeta^Brv(m+j-i)) -- was attempted and
# FAILED ITS OWN round-trip check. It stays reverted and must not be shipped:
# an unverified transform is worse than a verified one. This note records the
# failure so nobody re-introduces it blind.
#
# Lesson worth keeping: this comment under-claimed a working capability for
# ~4 weeks. A stale honest caveat is still a false statement -- see
# papers/REVIEW_NOSTOS_PAPERCRANE_2026-10-09.md section 4-1.
def ntt(a):
    """(a) C-reference nesting: 8 layers, one zeta per block."""
    w = modq(a).copy()
    k = 1
    length = 128
    while length >= 1:
        blocks = w.reshape(-1, 2 * length)
        nb = blocks.shape[0]
        z = np.array(ZETAS[k:k + nb], dtype=np.int64)[:, None]
        k += nb
        lo = blocks[:, :length].copy()
        hi = blocks[:, length:].copy()
        t = (z * hi) % Q
        blocks[:, :length] = (lo + t) % Q
        blocks[:, length:] = (lo - t) % Q
        length >>= 1
    return w


def invntt(a):
    w = modq(a).copy()
    k = 256
    length = 1
    while length < 256:
        blocks = w.reshape(-1, 2 * length)
        nb = blocks.shape[0]
        z = np.array([(-ZETAS[i]) % Q for i in range(k - 1, k - nb - 1, -1)],
                     dtype=np.int64)[:, None]
        k -= nb
        lo = blocks[:, :length].copy()
        hi = blocks[:, length:].copy()
        blocks[:, :length] = (lo + hi) % Q
        blocks[:, length:] = (z * (lo - hi)) % Q
        length <<= 1
    return (w * INV256) % Q


def pointwise(a, b):
    return (modq(a) * modq(b)) % Q


def poly_mul_naive(a, b):
    """Independent reference: schoolbook product in Z_q[x]/(x^256+1)."""
    a = np.asarray(a, dtype=np.int64)
    b = np.asarray(b, dtype=np.int64)
    conv = np.convolve(a, b)
    if conv.size < 2 * N:
        conv = np.concatenate([conv, np.zeros(2 * N - conv.size,
                                              dtype=np.int64)])
    return np.mod(conv[:N] - conv[N:2 * N], Q)


# -------------------------------------------------------------- rounding
def _modpm(x, alpha):
    """Symmetric remainder: representative in (-alpha/2, alpha/2]."""
    r = int(x) % int(alpha)
    if r > int(alpha) // 2:
        r -= int(alpha)
    return r


def _modpm_arr(x, alpha):
    """Vectorised symmetric remainder: (-alpha/2, alpha/2]."""
    x = np.asarray(x, dtype=np.int64)
    r = x % int(alpha)
    return np.where(r > int(alpha) // 2, r - int(alpha), r)


def power2round(a):
    """a = a1 * 2^D + a0 with a0 in (-2^(D-1), 2^(D-1)]."""
    a = np.asarray(a, dtype=np.int64)
    alpha = 1 << D
    a0 = _modpm_arr(a, alpha)
    a1 = (a - a0) >> D
    return a1, a0


def decompose(a, gamma2):
    """FIPS 204 Decompose: a = a1 * alpha + a0, alpha = 2 * gamma2."""
    alpha = 2 * int(gamma2)
    a = np.asarray(a, dtype=np.int64)
    # vectorised: the per-coefficient Python loop here ran on every w1/r0
    # computation, i.e. hundreds of times per signing attempt
    a0 = _modpm_arr(a, alpha)
    special = (a - a0) == (Q - 1)
    a1 = np.where(special, 0, (a - a0) // alpha)
    a0 = np.where(special, a0 - 1, a0)
    return a1, a0


def high_bits(a, gamma2):
    return decompose(a, gamma2)[0]


def low_bits(a, gamma2):
    return decompose(a, gamma2)[1]


def make_hint(z, r, gamma2):
    """FIPS 204 MakeHint: 1 exactly when HighBits(r + z) differs from
    HighBits(r)."""
    z = np.asarray(z, dtype=np.int64)
    r = np.asarray(r, dtype=np.int64)
    hb_r = high_bits(r, gamma2)
    hb_rz = high_bits((r + z) % Q, gamma2)
    return (hb_r != hb_rz).astype(np.int64)


def use_hint(h, r, gamma2):
    """FIPS 204 UseHint."""
    m = (Q - 1) // (2 * int(gamma2))
    r1 = high_bits(r, gamma2)
    r0 = low_bits(r, gamma2)
    up = (r1 + 1) % m
    down = (r1 - 1) % m
    chosen = np.where(r0 > 0, up, down)
    return np.where(np.asarray(h, dtype=np.int64) == 1, chosen, r1)


# -------------------------------------------------------------- sampling
def _xof_bytes(seed, a=None, b=None, n=840, shake=128):
    """SHAKE-based XOF with a byte stream that grows on demand."""
    tail = b''
    if a is not None:
        tail += bytes([int(a) & 0xFF])
    if b is not None:
        tail += bytes([int(b) & 0xFF])
    xof = (hashlib.shake_128 if shake == 128 else hashlib.shake_256)(
        bytes(seed) + tail)
    return xof, tail


def rej_ntt_poly(rho, i, j):
    """ExpandA / RejNTTPoly: 23-bit candidates from SHAKE128(rho || i || j),
    rejecting anything >= q.

    The stream must be consumed SEQUENTIALLY: the first cut re-read the XOF in
    168-byte windows and took the last window each time, which dropped one
    candidate at every window boundary - the sampled matrix then diverged from
    the standard from coefficient 55 on, and every t1 with it. The reference
    implementations read a single long buffer for exactly this reason.
    """
    xof = hashlib.shake_128(bytes(rho) + bytes([i & 0xFF, j & 0xFF]))
    buf = xof.digest(840)
    out = []
    for t in range(0, len(buf) - 2, 3):
        z = (buf[t] | (buf[t + 1] << 8) | (buf[t + 2] << 16)) & 0x7FFFFF
        if z < Q:
            out.append(z)
            if len(out) == N:
                break
    return np.array(out[:N], dtype=np.int64)


def sample_in_ball(rho, tau=39):
    """FIPS 204 SampleInBall: a weight-tau polynomial with coefficients in
    {-1, 1}."""
    xof = hashlib.shake_256(bytes(rho))
    stream = list(xof.digest(8))
    pos = 0
    c = np.zeros(N, dtype=np.int64)
    signs = []
    sign_bytes = stream[:8]
    for i in range(8):
        for b in range(8):
            signs.append((sign_bytes[i] >> b) & 1)
    need = 8
    total = 8
    for i in range(N - int(tau), N):
        while True:
            if pos >= total - 8:
                total += 136
                stream = list(xof.digest(total))
            j = stream[8 + pos]
            pos += 1
            if j <= i:
                break
        c[i] = c[j]
        c[j] = 1 - 2 * signs[i - (N - int(tau))]
    return c


def sample_eta(seed, nonce, eta):
    """ExpandS / SampleInPolyEta from 4-bit nibbles (bounds 15 and 9)."""
    xof = hashlib.shake_256(bytes(seed) + bytes([int(nonce) & 0xFF,
                                                 (int(nonce) >> 8) & 0xFF]))
    buf = xof.digest(136 * 4)
    bits = np.unpackbits(np.frombuffer(buf, dtype=np.uint8),
                         bitorder='little')
    nib = bits[:bits.size // 4 * 4].reshape(-1, 4).astype(np.int64) @         np.array([1, 2, 4, 8], dtype=np.int64)
    bound = 15 if int(eta) == 2 else 9
    mod = 5 if int(eta) == 2 else 9
    sel = nib[nib < bound]
    vals = int(eta) - (sel % mod)
    return vals[:N].astype(np.int64)


def sample_gamma1(rho, nonce, gamma1):
    """ExpandMask / SamplePolyGamma1 (vectorised bit unpacking)."""
    bits = 18 if int(gamma1) == (1 << 17) else 20
    need = N * bits
    xof = hashlib.shake_256(bytes(rho) + bytes([nonce & 0xFF,
                                               (nonce >> 8) & 0xFF]))
    buf = xof.digest((need + 7) // 8)
    arr = np.unpackbits(np.frombuffer(buf, dtype=np.uint8),
                        bitorder='little')[:need].reshape(N, bits)
    powers = (np.int64(1) << np.arange(bits, dtype=np.int64))
    v = (arr.astype(np.int64) * powers).sum(axis=1)
    return int(gamma1) - v


def sample_eta(seed, nonce, eta):
    """ExpandS / SampleInPolyEta: uniform coefficients in [-eta, eta]."""
    xof = hashlib.shake_256(bytes(seed) + bytes([int(nonce) & 0xFF,
                                                 (int(nonce) >> 8) & 0xFF]))
    out = []
    if eta == 2:
        got = 0
        while len(out) < N:
            got += 136
            buf = xof.digest(got)[-136:]
            for byte in buf:
                for nib in (byte & 0x0F, byte >> 4):
                    if nib < 15:
                        out.append(2 - (nib % 5))
                        if len(out) >= N:
                            break
                if len(out) >= N:
                    break
    else:
        # FIPS 204 samples BOTH eta values from 4-bit nibbles (bounds 15 and
        # 9); the byte-wise variant is a C optimisation that samples a
        # different sequence, which is why ML-DSA-65 was the only parameter
        # set still failing once the stream bug was fixed
        got = 0
        while len(out) < N:
            got += 136
            buf = xof.digest(got)[-136:]
            for byte in buf:
                for nib in (byte & 0x0F, byte >> 4):
                    if nib < 9:
                        out.append(4 - (nib % 9))
                        if len(out) >= N:
                            break
                if len(out) >= N:
                    break
    return np.array(out[:N], dtype=np.int64)


def sample_gamma1(rho, nonce, gamma1):
    """ExpandMask / SamplePolyGamma1: coefficients in (-gamma1, gamma1].

    The values are BIT-PACKED little-endian (18 bits for gamma1 = 2^17, 20 for
    2^19), not aligned to 3/5-byte groups: for 18-bit coefficients, 3 bytes
    carry only 24 bits, so a byte-aligned reader still consumes the wrong bits
    from the second coefficient on. That was the last defect in signing - y
    diverged at coefficient 1 and every c~ with it.
    """
    bits = 18 if int(gamma1) == (1 << 17) else 20
    need = N * bits
    xof = hashlib.shake_256(bytes(rho) + bytes([nonce & 0xFF,
                                               (nonce >> 8) & 0xFF]))
    buf = xof.digest((need + 7) // 8)
    bitarr = np.unpackbits(np.frombuffer(buf, dtype=np.uint8),
                           bitorder='little')
    out = []
    for i in range(N):
        v = 0
        for k in range(bits):
            v |= int(bitarr[i * bits + k]) << k
        out.append(int(gamma1) - v)
    return np.array(out[:N], dtype=np.int64)


# ------------------------------------------------------------ unit checks
def unit_checks():
    """Every primitive against an independent computation or a property that
    a wrong implementation cannot satisfy."""
    rng = np.random.default_rng(4)
    out = {}
    a = rng.integers(0, Q, N)
    b = rng.integers(0, Q, N)
    out['ntt_round_trip'] = bool(np.array_equal(invntt(ntt(a)), a % Q))
    out['ntt_product_matches_naive'] = bool(
        np.array_equal(invntt(pointwise(ntt(a), ntt(b))), poly_mul_naive(a, b)))
    out['zeta_pow256'] = int(pow(ZETA, 256, Q))
    out['zeta_ok'] = bool(pow(ZETA, 256, Q) == Q - 1 and
                          pow(ZETA, 512, Q) == 1)

    vals = np.array([0, 1, 4095, 4096, 8191, 8192, Q - 1, Q - 4096], dtype=np.int64)
    a1, a0 = power2round(vals)
    out['power2round_exact'] = bool(
        np.array_equal((a1 << D) + a0, vals % Q) and
        np.all(a0 > -(1 << (D - 1))) and np.all(a0 <= (1 << (D - 1))))

    g2 = SETS['ML-DSA-44']['gamma2']
    alpha = 2 * g2
    d1, d0 = decompose(vals, g2)
    out['decompose_exact'] = bool(
        np.all(((d1 * alpha + d0) % Q) == (vals % Q)) and
        np.all(np.abs(d0) <= g2))
    r = rng.integers(0, Q, 512)
    z = rng.integers(-g2, g2 + 1, 512)
    h = make_hint(z, r, g2)
    out['hint_usehint_consistent'] = bool(np.array_equal(
        use_hint(h, r, g2), high_bits((r + z) % Q, g2)))
    out['hint_not_always_zero'] = bool(h.sum() > 0)

    rho = bytes(range(32))
    c = sample_in_ball(rho, SETS['ML-DSA-44']['tau'])
    out['sample_in_ball_weight'] = int(np.count_nonzero(c))
    out['sample_in_ball_ok'] = bool(
        np.count_nonzero(c) == SETS['ML-DSA-44']['tau'] and
        set(np.unique(c).tolist()) <= {-1, 0, 1})
    out['sample_in_ball_deterministic'] = bool(
        np.array_equal(c, sample_in_ball(rho, SETS['ML-DSA-44']['tau'])))
    e2 = sample_eta(bytes(range(32)), 0, 2)
    e4 = sample_eta(bytes(range(32)), 0, 4)
    out['eta_range_ok'] = bool(np.all(np.abs(e2) <= 2) and
                               np.all(np.abs(e4) <= 4))
    out['eta_mean_near_zero'] = bool(abs(float(e2.mean())) < 0.25 and
                                     abs(float(e4.mean())) < 0.6)
    g17 = sample_gamma1(bytes(range(48)), 0, 1 << 17)
    g19 = sample_gamma1(bytes(range(48)), 0, 1 << 19)
    out['gamma1_range_ok'] = bool(
        np.all(g17 > -(1 << 17)) and np.all(g17 <= (1 << 17)) and
        np.all(g19 > -(1 << 19)) and np.all(g19 <= (1 << 19)))
    a00 = rej_ntt_poly(rho, 0, 0)
    a01 = rej_ntt_poly(rho, 0, 1)
    out['expand_a_range_ok'] = bool(np.all(a00 < Q) and np.all(a00 >= 0))
    out['expand_a_order_matters'] = bool(not np.array_equal(a00, a01))
    out['ok'] = bool(all(out[k] for k in out if k != 'zeta_pow256' and
                         k != 'sample_in_ball_weight'))
    return out


# --------------------------------------------------------------- packing
def pack_bits(vals, d):
    """LSB-first bit packing: the layout FIPS 204 uses for t1 (10), t0 (13),
    eta (3/4), z (18/20) and w1 (6/4)."""
    vals = [int(v) & ((1 << d) - 1) for v in vals]
    nbits = len(vals) * d
    bits = np.zeros(nbits, dtype=np.uint8)
    for i in range(d):
        bits[i::d] = np.array([(v >> i) & 1 for v in vals], dtype=np.uint8)
    return np.packbits(bits, bitorder='little').tobytes()


def unpack_bits(buf, d, n):
    bits = np.unpackbits(np.frombuffer(bytes(buf), dtype=np.uint8),
                         bitorder='little')
    return [sum(int(bits[i * d + j]) << j for j in range(d)) for i in range(n)]


def pack_t1(t1):
    return pack_bits(list(t1), 10)


def pack_t0(t0):
    return pack_bits([(1 << (D - 1)) - int(v) for v in t0], 13)


def pack_eta(s, eta):
    return pack_bits([eta - int(v) for v in s], 3 if eta == 2 else 4)


def pack_z(z, gamma1):
    """FIPS 204 sigEncode packs gamma1 - (z mod+- (gamma1-1)): the CENTRED
    representative of z, not the value reduced into [0, q). Packing the
    mod-q value wrapped every negative coefficient into a huge number, which
    is why the signature differed from byte 43 (the start of the z section)
    while c~ already matched."""
    vals = []
    for v in z:
        c = int(v) % Q
        if c > Q // 2:
            c -= Q
        vals.append(int(gamma1) - c)
    return pack_bits(vals, 18 if gamma1 == (1 << 17) else 20)


def pack_w1(w1, gamma2):
    return pack_bits(list(w1), 6 if gamma2 == (Q - 1) // 88 else 4)


def unpack_eta(buf, eta, n=N):
    d = 3 if eta == 2 else 4
    return [eta - v for v in unpack_bits(buf, d, n)]


def unpack_t0(buf, n=N):
    return [(1 << (D - 1)) - v for v in unpack_bits(buf, 13, n)]


def unpack_t1(buf, n=N):
    return unpack_bits(buf, 10, n)


def unpack_z(buf, gamma1, n=N):
    g = int(gamma1)
    return [g - v for v in unpack_bits(buf, 18 if g == (1 << 17) else 20, n)]


# --------------------------------------------------------------- keygen
def keygen(seed, name='ML-DSA-44'):
    """FIPS 204 Algorithm 6 (ML-DSA.KeyGen)."""
    p = SETS[name]
    k, l, eta = p['k'], p['l'], p['eta']
    # the module dimensions are domain-separated into the seed expansion
    h = hashlib.shake_256(bytes(seed) + bytes([k]) + bytes([l])).digest(128)
    rho, rho_p, K = h[:32], h[32:96], h[96:128]
    # ExpandA feeds the XOF the little-endian nonce i*256+j, i.e. the byte order is rho||j||i; passing (i,j) transposed the matrix and made every t1 wrong
    A = [[rej_ntt_poly(rho, j, i) for j in range(l)] for i in range(k)]
    s1 = [sample_eta(rho_p, i, eta) for i in range(l)]
    s2 = [sample_eta(rho_p, l + i, eta) for i in range(k)]
    s1h = [ntt(x) for x in s1]
    t = []
    for i in range(k):
        acc = np.zeros(N, dtype=np.int64)
        for j in range(l):
            acc = (acc + pointwise(A[i][j], s1h[j])) % Q
        t.append((invntt(acc) + s2[i]) % Q)
    t1, t0 = [], []
    for x in t:
        a1, a0 = power2round(x)
        t1.append(a1)
        t0.append(a0)
    pk = bytes(rho) + b''.join(pack_t1(x) for x in t1)
    tr = hashlib.shake_256(pk).digest(64)
    sk = (bytes(rho) + bytes(K) + tr +
          b''.join(pack_eta(x, eta) for x in s1) +
          b''.join(pack_eta(x, eta) for x in s2) +
          b''.join(pack_t0(x) for x in t0))
    return pk, sk


def sk_decode(sk, name='ML-DSA-44'):
    """(rho, K, tr, s1, s2, t0) from an encoded secret key."""
    p = SETS[name]
    k, l, eta = p['k'], p['l'], p['eta']
    eta_b = 96 if eta == 2 else 128
    off = 32 + 32 + 64
    rho, K, tr = sk[:32], sk[32:64], sk[64:128]
    s1 = [np.array(unpack_eta(sk[off + i * eta_b:off + (i + 1) * eta_b],
                              eta), dtype=np.int64) for i in range(l)]
    off += l * eta_b
    s2 = [np.array(unpack_eta(sk[off + i * eta_b:off + (i + 1) * eta_b],
                              eta), dtype=np.int64) for i in range(k)]
    off += k * eta_b
    t0 = [np.array(unpack_t0(sk[off + i * 416:off + (i + 1) * 416]),
                   dtype=np.int64) for i in range(k)]
    return {'rho': rho, 'K': K, 'tr': tr, 's1': s1, 's2': s2, 't0': t0}


def pk_decode(pk, name='ML-DSA-44'):
    p = SETS[name]
    k = p['k']
    rho = pk[:32]
    t1 = [np.array(unpack_t1(pk[32 + i * 320:32 + (i + 1) * 320]),
                   dtype=np.int64) for i in range(k)]
    return {'rho': rho, 't1': t1}


# ------------------------------------------------------- signing helpers
def pack_w1_vec(w1, gamma2):
    return b''.join(pack_w1(x, gamma2) for x in w1)


def sig_encode(ctilde, z, h, name='ML-DSA-44'):
    """FIPS 204 Algorithm 26 (sigEncode): c~ || z || h."""
    p = SETS[name]
    out = bytes(ctilde)
    for i in range(p['l']):
        out += pack_z(z[i], p['gamma1'])
    # FIPS 204 hint encoding: the omega-byte position table (all k lists
    # concatenated, zero padded) followed by k cumulative OFFSET bytes. The
    # first cut wrote one zero TERMINATOR per polynomial instead, which has
    # the same total length and a completely different layout - that is why
    # every signature differed and valid signatures were rejected.
    positions = []
    offsets = []
    for i in range(p['k']):
        idx = [j for j in range(N) if int(h[i][j]) == 1]
        positions.extend(idx)
        offsets.append(len(positions))
    if len(positions) > p['omega']:
        raise ValueError('too many hints: %d > %d' % (len(positions),
                                                     p['omega']))
    hpart = bytes(positions + [0] * (p['omega'] - len(positions)) + offsets)
    return out + hpart


def sig_decode(sig, name='ML-DSA-44'):
    """(ctilde, z, h) with the strict index checks of FIPS 204."""
    p = SETS[name]
    lam = LAMBDA[name]
    ctilde = sig[:lam]
    zbytes = 576 if p['gamma1'] == (1 << 17) else 640
    z = [np.array(unpack_z(sig[lam + i * zbytes:lam + (i + 1) * zbytes],
                           p['gamma1']), dtype=np.int64) for i in range(p['l'])]
    hpart = sig[lam + p['l'] * zbytes:]
    if len(hpart) != p['omega'] + p['k']:
        raise ValueError('bad hint section length')
    positions = hpart[:p['omega']]
    offsets = [0] + list(hpart[p['omega']:])
    if any(offsets[i] > offsets[i + 1] for i in range(len(offsets) - 1)):
        raise ValueError('hint offsets not increasing')
    if offsets[-1] > p['omega']:
        raise ValueError('hint offsets exceed omega')
    if any(b != 0 for b in positions[offsets[-1]:]):
        raise ValueError('non-zero padding in hints')
    h = []
    for i in range(p['k']):
        row = np.zeros(N, dtype=np.int64)
        prev = -1
        for j in positions[offsets[i]:offsets[i + 1]]:
            if j <= prev:
                raise ValueError('hint positions not increasing')
            prev = j
            row[j] = 1
        h.append(row)
    return ctilde, z, h


def expand_mask_vector(rho, kappa, count, gamma1):
    return [sample_gamma1(rho, kappa + i, gamma1) for i in range(count)]


def _mu(tr, mprime):
    return hashlib.shake_256(bytes(tr) + bytes(mprime)).digest(64)


def sign_internal(sk, message=None, name='ML-DSA-44', rnd=None, mu=None):
    """FIPS 204 Algorithm 7 (ML-DSA.Sign_internal)."""
    p = SETS[name]
    k, l, eta = p['k'], p['l'], p['eta']
    g1, g2, beta, omega = (p['gamma1'], p['gamma2'], p['beta'], p['omega'])
    lam = LAMBDA[name]
    sd = sk_decode(sk, name)
    rho, K, tr = sd['rho'], sd['K'], sd['tr']
    s1, s2, t0 = sd['s1'], sd['s2'], sd['t0']
    A = [[rej_ntt_poly(rho, j, i) for j in range(l)] for i in range(k)]
    s1h = [ntt(x) for x in s1]
    s2h = [ntt(x) for x in s2]
    t0h = [ntt(x) for x in t0]
    # mu can be supplied directly (ACVP external-mu vectors) or derived
    # from the formatted message; externalMu=True groups hand it over.
    mu = bytes(mu) if mu is not None else _mu(tr, message)
    rnd = (b'\x00' * 32) if rnd is None else bytes(rnd)
    rho_pp = hashlib.shake_256(bytes(K) + rnd + mu).digest(64)
    kappa = 0
    attempts = 0
    while True:
        attempts += 1
        if attempts > 200:
            raise RuntimeError('ML-DSA signing did not converge')
        y = expand_mask_vector(rho_pp, kappa, l, g1)
        kappa += l
        yh = [ntt(v) for v in y]
        w = []
        for i in range(k):
            acc = np.zeros(N, dtype=np.int64)
            for j in range(l):
                acc = (acc + pointwise(A[i][j], yh[j])) % Q
            w.append(invntt(acc))
        w1 = [decompose(v, g2)[0] for v in w]
        w0 = [decompose(v, g2)[1] for v in w]
        ctilde = hashlib.shake_256(mu + pack_w1_vec(w1, g2)).digest(lam)
        c = sample_in_ball(ctilde, p['tau'])
        ch = ntt(c)
        z, r0, c_s1, c_s2 = [], [], [], []
        for i in range(l):
            cs = invntt(pointwise(ch, s1h[i]))
            c_s1.append(cs)
            z.append((y[i] + cs) % Q)
        for i in range(k):
            cs = invntt(pointwise(ch, s2h[i]))
            c_s2.append(cs)
            # FIPS 204 Algorithm 7 line 14: r0 is the LOW BITS of w - c*s2,
            # not the raw difference. The raw value has infinity norm about
            # 4.2 million against a bound of gamma2 = 95232, so the rejection
            # test fired on every attempt and signing never returned.
            r0.append(decompose((w[i] - cs) % Q, g2)[1])
        # the infinity norm is the MAXIMUM of the centred magnitudes; the
        # first cut took the minimum inside each polynomial, so the bound
        # checks almost never fired and iteration 0 was always accepted
        z_inf = max(int(np.max(np.minimum(v, Q - v))) for v in z)
        r0_inf = max(int(np.max(np.abs(np.where(v > Q // 2, v - Q, v))))
                     for v in r0)
        # FIPS 204 Algorithm 7 rejects on ||r0||inf >= gamma2 - BETA (not
        # gamma2): at kappa=16 the value is 95225, which sits between the
        # two bounds, so the weaker test accepted an iteration the standard
        # rejects and every signature was built on the wrong iteration.
        if z_inf >= g1 - beta or r0_inf >= g2 - beta:
            continue
        ct0 = [invntt(pointwise(ch, t0h[i])) for i in range(k)]
        ct0_inf = max(int(np.max(np.minimum(v, Q - v))) for v in ct0)
        h = [make_hint(((-ct0[i]) % Q), (w[i] - c_s2[i] + ct0[i]) % Q, g2)
             for i in range(k)]
        if ct0_inf >= g2 or sum(int(v.sum()) for v in h) > omega:
            continue
        return sig_encode(ctilde, z, h, name)


def verify_internal(pk, message=None, sig=b'', name='ML-DSA-44', mu=None):
    """FIPS 204 Algorithm 8 (ML-DSA.Verify_internal)."""
    p = SETS[name]
    k, l = p['k'], p['l']
    g1, g2, beta, omega = (p['gamma1'], p['gamma2'], p['beta'], p['omega'])
    lam = LAMBDA[name]
    pd = pk_decode(pk, name)
    rho, t1 = pd['rho'], pd['t1']
    try:
        ctilde, z, h = sig_decode(sig, name)
    except Exception:
        return False
    if sum(int(v.sum()) for v in h) > omega:
        return False
    z_inf = max(int(np.max(np.minimum(v, Q - v))) for v in z)
    if z_inf >= g1 - beta:
        return False
    A = [[rej_ntt_poly(rho, j, i) for j in range(l)] for i in range(k)]
    tr = hashlib.shake_256(bytes(pk)).digest(64)
    mu = bytes(mu) if mu is not None else _mu(tr, message)
    c = sample_in_ball(ctilde, p['tau'])
    ch = ntt(c)
    zh = [ntt(v) for v in z]
    t1h = [ntt((v << D) % Q) for v in t1]
    w1 = []
    for i in range(k):
        acc = np.zeros(N, dtype=np.int64)
        for j in range(l):
            acc = (acc + pointwise(A[i][j], zh[j])) % Q
        acc = (acc - pointwise(ch, t1h[i])) % Q
        wp = invntt(acc)
        w1.append(use_hint(h[i], wp, g2))
    c2 = hashlib.shake_256(mu + pack_w1_vec(w1, g2)).digest(lam)
    return bytes(c2) == bytes(ctilde)
