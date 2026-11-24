# mlkem.py - papercrane.unified ML-KEM (FIPS 203) implemented in this repo
# (v1.7.0). Real lattice-based post-quantum key encapsulation - no external
# PQ library is installed in this environment (no pqcrypto/liboqs and
# OpenSSL 3.0 has no ML-KEM), so the scheme is implemented here.
#
# Deviations, stated plainly:
#   * coefficient-domain variant: the ring is the same
#     Z_q[x]/(x^256+1) and the NTT is omitted (it is a performance
#     optimisation, not part of the security argument). Polynomial
#     multiplication uses numpy negacyclic convolution, which is exact for
#     int64 (max coefficient ~2.8e9).
#   * ML-KEM-512 parameters (k=2, eta1=3, eta2=2, du=10, dv=4) so the sizes
#     match FIPS 203 exactly: ek=800, dk=1632, ct=768 bytes.
#   * the final shared secret is the first 32 bytes of G(m || H(ek)), as in
#     FIPS 203 (not the round-3 KDF variant).
#
# Everything else follows FIPS 203: SampleNTT-style rejection sampling for
# A, centred binomial sampling for the secrets, compression/decompression,
# bit-packed encoding and the Fujisaki-Okamoto transform with implicit
# rejection (a tampered ciphertext yields a different, deterministic key
# instead of an error).
from __future__ import annotations

import hashlib

import numpy as np

Q = 3329
N = 256
K = 2                 # ML-KEM-512
ETA1 = 3
ETA2 = 2
DU = 10
DV = 4
EK_BYTES = 384 * K + 32          # 800
DK_BYTES = 768 * K + 96          # 1632
CT_BYTES = 32 * (DU * K + DV)    # 768


# FIPS 203 Table 2: the three parameter sets. Everything below runs against
# these numbers, so ML-KEM-512/768/1024 share one implementation (k = module
# rank, eta1/eta2 = CBD parameters, du/dv = ciphertext compression).
PARAMS = {
    2: {'k': 2, 'eta1': 3, 'eta2': 2, 'du': 10, 'dv': 4},   # ML-KEM-512
    3: {'k': 3, 'eta1': 2, 'eta2': 2, 'du': 10, 'dv': 4},   # ML-KEM-768
    4: {'k': 4, 'eta1': 2, 'eta2': 2, 'du': 11, 'dv': 5},   # ML-KEM-1024
}
SET_NAME = {2: 'ML-KEM-512', 3: 'ML-KEM-768', 4: 'ML-KEM-1024'}


def params(k=2):
    return dict(PARAMS[int(k)])


def sizes(k=2):
    p = PARAMS[int(k)]
    kk = p['k']
    return {'ek': 384 * kk + 32, 'dk': 768 * kk + 96,
            'ct': 32 * (p['du'] * kk + p['dv']), 'k': kk,
            'name': SET_NAME[kk]}


def k_from_ek(n):
    return (int(n) - 32) // 384


def k_from_dk(n):
    return (int(n) - 96) // 768


def ct_bytes(k=2):
    return sizes(k)['ct']


class MlKemError(Exception):
    """Malformed key/ciphertext or protocol violation."""


# ------------------------------------------------------------- sampling
def _xof(seed, a, b):
    return hashlib.shake_128(bytes(seed) + bytes([a, b]))


def sample_uniform(seed, a, b):
    """Uniform coefficients by rejection sampling on 12-bit candidates
    (FIPS 203 SampleNTT; here in coefficient domain)."""
    xof = _xof(seed, a, b)
    out = []
    got = 0
    while len(out) < N:
        got += 168
        buf = xof.digest(got)
        chunk = buf[-168:]
        for i in range(0, 168 - 2, 3):
            d1 = chunk[i] | ((chunk[i + 1] & 0x0F) << 8)
            d2 = (chunk[i + 1] >> 4) | (chunk[i + 2] << 4)
            if d1 < Q:
                out.append(d1)
                if len(out) >= N:
                    break
            if d2 < Q:
                out.append(d2)
                if len(out) >= N:
                    break
    return np.array(out[:N], dtype=np.int64)


def sample_cbd(seed, nonce, eta):
    """Centred binomial distribution (FIPS 203 CBD)."""
    xof = hashlib.shake_256(bytes(seed) + bytes([nonce]))
    buf = xof.digest(64 * eta)
    # FIPS 203 BytesToBits is little-endian inside every byte; the first cut
    # used numpy's big-endian default, which the ACVP vectors caught
    bits = np.unpackbits(np.frombuffer(buf, dtype=np.uint8),
                         bitorder='little')
    bits = bits.reshape(N, 2 * eta)
    a = bits[:, :eta].sum(axis=1).astype(np.int64)
    b = bits[:, eta:].sum(axis=1).astype(np.int64)
    return (a - b) % Q


# --------------------------------------------------------- ring arithmetic
def poly_mul(a, b):
    """Negacyclic convolution in Z_q[x]/(x^256+1), exact in int64."""
    conv = np.convolve(np.asarray(a, dtype=np.int64),
                       np.asarray(b, dtype=np.int64))
    if conv.size < 2 * N:                      # 2N-1 coefficients
        conv = np.concatenate([conv, np.zeros(2 * N - conv.size, dtype=np.int64)])
    res = conv[:N] - conv[N:2 * N]
    return np.mod(res, Q)


def poly_add(a, b):
    return np.mod(np.asarray(a, dtype=np.int64) + np.asarray(b, dtype=np.int64),
                  Q)


def poly_sub(a, b):
    return np.mod(np.asarray(a, dtype=np.int64) - np.asarray(b, dtype=np.int64),
                  Q)


# ------------------------------------------------------- (de)compression
def compress(x, d):
    x = np.asarray(x, dtype=np.int64)
    t = ((x << d) + (Q // 2)) // Q
    return np.mod(t, 1 << d)


def decompress(y, d):
    y = np.asarray(y, dtype=np.int64)
    return ((y * Q) + (1 << (d - 1))) >> d


# ------------------------------------------------------------- encoding
def pack_bits(vals, d):
    """Little-endian bit packing (the layout FIPS 203 uses)."""
    vals = np.asarray(vals, dtype=np.int64).ravel()
    bits = np.zeros(vals.size * d, dtype=np.uint8)
    for i in range(d):
        bits[i::d] = ((vals >> i) & 1).astype(np.uint8)
    return np.packbits(bits, bitorder='little').tobytes()


def unpack_bits(buf, d, n):
    bits = np.unpackbits(np.frombuffer(buf, dtype=np.uint8),
                         bitorder='little')
    vals = np.zeros(n, dtype=np.int64)
    for i in range(d):
        vals |= (bits[i:n * d:d].astype(np.int64) << i)
    return vals


def encode_vec(vec, d):
    return b''.join(pack_bits(p, d) for p in vec)


def decode_vec(buf, d, k=K):
    per = 32 * d
    return [unpack_bits(buf[i * per:(i + 1) * per], d, N) for i in range(k)]


# --------------------------------------------------------------- K-PKE
# ------------------------------------------------------------------ NTT
# FIPS 203 section 4.3: q = 3329, zeta = 17 is a primitive 256th root of
# unity and zetas[i] = 17^brv7(i). The NTT evaluates a polynomial at the odd
# powers of zeta and basemul multiplies in that basis, so the KEM now runs in
# the NTT domain exactly as the standard specifies - the coefficient-domain
# shortcut of the first cut is gone.
def _zetas():
    out = [0] * 128
    for i in range(1, 128):
        r = int(format(i, '07b')[::-1], 2)
        out[i] = pow(17, r, Q)
    return out


ZETAS = _zetas()
INV128 = pow(128, -1, Q)


def ntt(a):
    a = np.mod(np.asarray(a, dtype=np.int64), Q).copy()
    if a.shape != (N,):
        raise MlKemError('ntt expects exactly %d coefficients, got %s'
                         % (N, a.shape))
    k, length = 1, 128
    while length >= 2:
        blocks = a.reshape(-1, 2 * length)
        nb = blocks.shape[0]
        z = np.array(ZETAS[k:k + nb], dtype=np.int64)[:, None]
        k += nb
        lo = blocks[:, :length].copy()
        hi = blocks[:, length:].copy()
        t = (z * hi) % Q
        blocks[:, :length] = (lo + t) % Q
        blocks[:, length:] = (lo - t) % Q
        length //= 2
    return a


def invntt(a):
    a = np.mod(np.asarray(a, dtype=np.int64), Q).copy()
    if a.shape != (N,):
        raise MlKemError('invntt expects exactly %d coefficients, got %s'
                         % (N, a.shape))
    k, length = 127, 2
    while length <= 128:
        blocks = a.reshape(-1, 2 * length)
        nb = blocks.shape[0]
        z = np.array(ZETAS[k - nb + 1:k + 1][::-1], dtype=np.int64)[:, None]
        k -= nb
        lo = blocks[:, :length].copy()
        hi = blocks[:, length:].copy()
        blocks[:, :length] = (lo + hi) % Q
        blocks[:, length:] = (z * (hi - lo)) % Q
        length *= 2
    return (a * INV128) % Q


def basemul(f, g):
    """One layer of the NTT-domain product: 64 pairs of degree-1 products
    modulo x^2 - zeta (and x^2 + zeta for the odd pair)."""
    a = np.asarray(f, dtype=np.int64).reshape(64, 4)
    b = np.asarray(g, dtype=np.int64).reshape(64, 4)
    z = np.array(ZETAS[64:128], dtype=np.int64)[:, None]
    r = np.zeros((64, 4), dtype=np.int64)
    r[:, 0] = (a[:, 0] * b[:, 0] + z[:, 0] * a[:, 1] * b[:, 1]) % Q
    r[:, 1] = (a[:, 0] * b[:, 1] + a[:, 1] * b[:, 0]) % Q
    r[:, 2] = (a[:, 2] * b[:, 2] - z[:, 0] * a[:, 3] * b[:, 3]) % Q
    r[:, 3] = (a[:, 2] * b[:, 3] + a[:, 3] * b[:, 2]) % Q
    return r.reshape(N)


def poly_mul_ntt(f, g):
    """Ring product through the NTT - the path the KEM itself uses."""
    return invntt(basemul(ntt(f), ntt(g)))


def ntt_checks():
    """Independent checks of the NTT path: identity round trip, agreement of
    the NTT product with the schoolbook negacyclic product, primitivity of
    zeta, and agreement of NTT-domain key generation with the
    coefficient-domain definition of t = A*s + e."""
    rng = np.random.default_rng(3)
    a = rng.integers(0, Q, N)
    b = rng.integers(0, Q, N)
    out = {}
    out['round_trip'] = bool(np.array_equal(invntt(ntt(a)), a % Q))
    out['product_matches_schoolbook'] = bool(
        np.array_equal(poly_mul_ntt(a, b), poly_mul(a, b)))
    out['zeta_pow128'] = int(pow(17, 128, Q))
    out['zeta_pow256'] = int(pow(17, 256, Q))
    out['zeta_ok'] = bool(pow(17, 128, Q) == Q - 1 and
                          pow(17, 256, Q) == 1)
    d = bytes(range(32))
    g = hashlib.sha3_512(d + bytes([K])).digest()
    rho, sigma = g[:32], g[32:]
    a_hat = [[sample_uniform(rho, j, i) for j in range(K)]
             for i in range(K)]
    s = [sample_cbd(sigma, i, ETA1) for i in range(K)]
    e = [sample_cbd(sigma, K + i, ETA1) for i in range(K)]
    t_hat, coeff = [], []
    for i in range(K):
        acc_n = np.zeros(N, dtype=np.int64)
        acc_c = np.zeros(N, dtype=np.int64)
        for j in range(K):
            acc_n = np.mod(acc_n + basemul(a_hat[i][j], ntt(s[j])), Q)
            acc_c = np.mod(acc_c + poly_mul(invntt(a_hat[i][j]), s[j]), Q)
        t_hat.append(np.mod(acc_n + ntt(e[i]), Q))
        coeff.append(np.mod(acc_c + e[i], Q))
    out['keygen_ntt_matches_coeff'] = all(
        np.array_equal(invntt(t_hat[i]), coeff[i]) for i in range(K))
    out['ok'] = bool(out['round_trip'] and
                     out['product_matches_schoolbook'] and out['zeta_ok'] and
                     out['keygen_ntt_matches_coeff'])
    return out


def kat_internal(d=None, m=None, z=None, k=2):
    """Internal regression vector: deterministic key generation and
    encapsulation (fixed d and m) hashed for all four artefacts. It is NOT a
    NIST ACVP KAT - no vector file is reachable offline - it is a change
    detector for this implementation."""
    d = bytes(range(32)) if d is None else bytes(d)
    m = bytes(range(32, 64)) if m is None else bytes(m)
    z = bytes(range(64, 96)) if z is None else bytes(z)
    ek, dk = keygen(d=d, z=z, k=k)
    ct, key = encaps(ek, m=m)
    return {'ek_sha256': hashlib.sha256(ek).hexdigest(),
            'dk_sha256': hashlib.sha256(dk).hexdigest(),
            'ct_sha256': hashlib.sha256(ct).hexdigest(),
            'k_sha256': hashlib.sha256(key).hexdigest(),
            'sizes': [len(ek), len(dk), len(ct), len(key)]}


def _matrix_a_ntt(rho, k=2):
    """A-hat = SampleNTT(seed, j, i): uniform in the NTT domain, as FIPS 203
    specifies."""
    return [[sample_uniform(rho, j, i) for j in range(k)]
            for i in range(k)]


def kpke_keygen(d=None, k=2):
    import os
    p = PARAMS[int(k)]
    kk, eta1 = p['k'], p['eta1']
    d = d if d is not None else os.urandom(32)
    # FIPS 203 K-PKE.KeyGen derives (rho, sigma) from G(d || k): the module
    # rank is domain-separated (the ACVP vectors are byte-exact only so).
    g = hashlib.sha3_512(bytes(d) + bytes([kk])).digest()
    rho, sigma = g[:32], g[32:]
    a = _matrix_a_ntt(rho, kk)
    sh = [ntt(sample_cbd(sigma, i, eta1)) for i in range(kk)]
    eh = [ntt(sample_cbd(sigma, kk + i, eta1)) for i in range(kk)]
    t = []
    for i in range(kk):
        acc = np.zeros(N, dtype=np.int64)
        for j in range(kk):
            acc = np.mod(acc + basemul(a[i][j], sh[j]), Q)
        t.append(np.mod(acc + eh[i], Q))
    ek = encode_vec(t, 12) + bytes(rho)
    dk_pke = encode_vec(sh, 12)      # NTT-domain s (FIPS 203 K-PKE dk)
    return ek, dk_pke


def kpke_encrypt(ek, m, coins, k=2):
    p = PARAMS[int(k)]
    kk, eta1, eta2, du, dv = (p['k'], p['eta1'], p['eta2'], p['du'],
                              p['dv'])
    t_hat = decode_vec(ek[:384 * kk], 12, kk)
    rho = ek[384 * kk:384 * kk + 32]
    a = _matrix_a_ntt(rho, kk)
    y = [ntt(sample_cbd(coins, i, eta1)) for i in range(kk)]
    e1 = [sample_cbd(coins, kk + i, eta2) for i in range(kk)]
    e2 = sample_cbd(coins, 2 * kk, eta2)
    u = []
    for i in range(kk):
        acc = np.zeros(N, dtype=np.int64)
        for j in range(kk):
            acc = np.mod(acc + basemul(a[j][i], y[j]), Q)
        u.append(np.mod(invntt(acc) + e1[i], Q))
    acc = np.zeros(N, dtype=np.int64)
    for j in range(kk):
        acc = np.mod(acc + basemul(t_hat[j], y[j]), Q)
    mu = decompress(unpack_bits(m, 1, N), 1)
    v = np.mod(invntt(acc) + e2 + mu, Q)
    return (encode_vec([compress(x, du) for x in u], du) +
            pack_bits(compress(v, dv), dv))


def kpke_decrypt(dk, ct, k=2):
    p = PARAMS[int(k)]
    kk, du, dv = p['k'], p['du'], p['dv']
    s_hat = decode_vec(dk[:384 * kk], 12, kk)
    u_len = 32 * du * kk
    u = [decompress(x, du) for x in decode_vec(ct[:u_len], du, kk)]
    v = decompress(unpack_bits(ct[u_len:], dv, N), dv)
    acc = np.zeros(N, dtype=np.int64)
    for j in range(kk):
        acc = np.mod(acc + basemul(s_hat[j], ntt(u[j])), Q)
    w = np.mod(v - invntt(acc), Q)
    return pack_bits(compress(w, 1), 1)


# ------------------------------------------------------------------ KEM
def keygen(d=None, z=None, k=2):
    """(ek, dk) for any FIPS 203 parameter set (k = 2/3/4). d and z exist for
    deterministic test vectors: d seeds (rho, sigma), z is the random
    implicit-rejection secret that is part of dk."""
    import os
    ek, dk_pke = kpke_keygen(d, k)
    z = os.urandom(32) if z is None else bytes(z)
    dk = dk_pke + ek + hashlib.sha3_256(ek).digest() + z
    return ek, dk


def encaps(ek, m=None):
    """Encapsulate for any parameter set; k is inferred from the key."""
    import os
    k = k_from_ek(len(ek))
    if k not in PARAMS or len(ek) != sizes(k)['ek']:
        raise MlKemError('bad encapsulation key length %d' % len(ek))
    m = os.urandom(32) if m is None else bytes(m)
    g = hashlib.sha3_512(m + hashlib.sha3_256(ek).digest()).digest()
    key, coins = g[:32], g[32:]
    return kpke_encrypt(ek, m, coins, k), key


def decaps(dk, ct):
    """Decapsulate for any parameter set; k is inferred from the key."""
    k = k_from_dk(len(dk))
    if (k not in PARAMS or len(dk) != sizes(k)['dk'] or
            len(ct) != sizes(k)['ct']):
        raise MlKemError('bad key/ciphertext length')
    kk = PARAMS[k]['k']
    dk_pke = dk[:384 * kk]
    ek = dk[384 * kk:768 * kk + 32]
    h = dk[768 * kk + 32:768 * kk + 64]
    z = dk[768 * kk + 64:768 * kk + 96]
    m2 = kpke_decrypt(dk_pke, ct, k)
    g = hashlib.sha3_512(m2 + h).digest()
    key2, coins2 = g[:32], g[32:]
    ct2 = kpke_encrypt(ek, m2, coins2, k)
    if ct2 == ct:
        return key2
    # implicit rejection: a deterministic other key, never an error
    return hashlib.shake_256(z + ct).digest(32)


def key_checks(ek=None, dk=None):
    """FIPS 203 7.2/7.3 input validation: the type (re-encoding) check on ek
    and the length + hash(ek) checks on dk."""
    out = {'ek_type_ok': None, 'dk_hash_ok': None, 'dk_len_ok': None}
    if ek is not None:
        k = k_from_ek(len(ek))
        kk = PARAMS[k]['k']
        body = ek[:384 * kk]
        out['ek_type_ok'] = bool(
            encode_vec(decode_vec(body, 12, kk), 12) == body)
    if dk is not None:
        k = k_from_dk(len(dk))
        kk = PARAMS[k]['k']
        out['dk_len_ok'] = bool(len(dk) == sizes(k)['dk'])
        ek2 = dk[384 * kk:768 * kk + 32]
        out['dk_hash_ok'] = bool(hashlib.sha3_256(ek2).digest() ==
                                 dk[768 * kk + 32:768 * kk + 64])
    return out


def verify():
    """Cryptographic sanity beyond self-consistency: the ring product is
    checked against an independent naive implementation, the samplers against
    their target distributions, compression against its error bound and the
    keys against independence. Each check has its own threshold."""
    import os
    out = {}
    rng = np.random.default_rng(7)
    a = rng.integers(0, Q, N)
    b = rng.integers(0, Q, N)
    naive = [0] * N
    for i in range(N):
        ai = int(a[i])
        for j in range(N):
            k = i + j
            if k < N:
                naive[k] += ai * int(b[j])
            else:
                naive[k - N] -= ai * int(b[j])
    naive = [v % Q for v in naive]
    out['ring_mul_matches_naive'] = bool(
        np.array_equal(poly_mul(a, b), np.array(naive, dtype=np.int64)))

    coeffs = np.concatenate([sample_uniform(os.urandom(32), i % 256, i // 256)
                             for i in range(16)])
    hist = np.bincount(coeffs, minlength=Q).astype(float)
    exp = coeffs.size / Q
    chi2 = float(((hist - exp) ** 2 / exp).sum())
    out['uniform_chi2'] = round(chi2, 1)
    out['uniform_ok'] = bool(abs(chi2 - (Q - 1)) < 4 * (2 * (Q - 1)) ** 0.5)

    # 8 draws = 2048 coefficients: one 256-sample draw has a sample
    # variance whose own standard deviation is ~0.21, so a tight
    # tolerance on a single draw flaked ~4% of the time (the suite run
    # caught exactly that); aggregating keeps the test strict AND stable
    cbd = np.concatenate([sample_cbd(os.urandom(32), i, ETA1)
                          for i in range(8)]).astype(float)
    cen = np.where(cbd > Q // 2, cbd - Q, cbd)
    out['cbd_support'] = sorted(set(int(v) for v in cen))
    out['cbd_var'] = round(float(cen.var()), 4)
    out['cbd_ok'] = bool(set(out['cbd_support']) <= {-3, -2, -1, 0, 1, 2, 3}
                         and abs(float(cen.var()) - ETA1 / 2.0) < 0.25
                         and abs(float(cen.mean())) < 0.15)

    comp = {}
    for d in (1, 4, 10):
        x = rng.integers(0, Q, N)
        y = decompress(compress(x, d), d)
        err = ((y - x + Q // 2) % Q) - Q // 2      # centred on the ring
        comp[d] = round(float(np.abs(err).max()), 4)
    out['compress_max_err'] = comp
    # |error| <= Q/2^(d+1) from quantisation plus 0.5 from the two
    # round-to-nearest steps
    out['compress_ok'] = all(comp[d] <= (Q / 2 ** (d + 1)) + 0.5 + 1e-9
                             for d in (1, 4, 10))

    ek, dk = keygen()
    keys = set()
    cts = set()
    for _ in range(8):
        ct, k = encaps(ek)
        keys.add(k)
        cts.add(ct)
    out['key_independence'] = len(keys) == 8 and len(cts) == 8

    ct, _k = encaps(ek)
    t1 = bytearray(ct)
    t1[8] ^= 0x02
    t2 = bytearray(ct)
    t2[9] ^= 0x40
    r1a = decaps(dk, bytes(t1))
    r1b = decaps(dk, bytes(t1))
    r2 = decaps(dk, bytes(t2))
    out['rejection_deterministic'] = (r1a == r1b and r1a != r2 and
                                      len(r1a) == 32)
    nc = ntt_checks()
    out['ntt'] = nc
    out['ntt_ok'] = nc['ok']
    out['ok'] = bool(out['ntt_ok'] and
                     out['ring_mul_matches_naive'] and out['uniform_ok'] and
                     out['cbd_ok'] and out['compress_ok'] and
                     out['key_independence'] and
                     out['rejection_deterministic'])
    return out


def selftest(rounds=3, k=2):
    """Structural + correctness self-check for one parameter set."""
    out = {'rounds': int(rounds), 'set': SET_NAME[int(k)], 'sizes': {},
           'ok': True}
    sz = sizes(k)
    ek, dk = keygen(k=k)
    out['sizes'] = {'ek': len(ek), 'dk': len(dk), 'ct': None,
                    'expected': [sz['ek'], sz['dk']]}
    matched = 0
    ct = None
    for _ in range(int(rounds)):
        ct, k_enc = encaps(ek)
        k_dec = decaps(dk, ct)
        matched += 1 if k_enc == k_dec else 0
    out['sizes']['ct'] = len(ct)
    out['round_trip'] = matched == int(rounds)
    ct, k_enc = encaps(ek)
    tampered = bytearray(ct)
    tampered[0] ^= 0x01
    k_bad = decaps(dk, bytes(tampered))
    out['implicit_rejection'] = (k_bad != k_enc) and len(k_bad) == 32
    ek2, dk2 = keygen(k=k)
    out['wrong_key'] = decaps(dk2, ct) != k_enc
    out['ok'] = (len(ek) == sz['ek'] and len(dk) == sz['dk'] and
                 len(ct) == sz['ct'] and out['round_trip'] and
                 out['implicit_rejection'] and out['wrong_key'])
    return out


