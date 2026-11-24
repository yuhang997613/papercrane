# pqlink.py - papercrane.unified post-quantum + quantum-base link (v1.6.0).
#
# What is real here, and what is not:
#
#   * LMS (below) is a genuine HASH-BASED POST-QUANTUM SIGNATURE - the
#     Leighton-Micali family (RFC 8554, NIST SP 800-208): Winternitz
#     one-time signatures chained into a Merkle tree. Security rests only
#     on SHA-256, so it is not broken by Shor's algorithm. Parameter sets
#     here are small (small tree height) for speed; raise h/w for
#     production and keep the one-time-key discipline (stateful).
#   * HybridKem mixes X25519 (real, classical) with a BB84 QKD key from the
#     in-repo quantum_base simulator (a real protocol simulation) and, when
#     a ML-KEM implementation is importable (pqcrypto/liboqs/OpenSSL 3.5+),
#     with ML-KEM as well. In THIS environment no ML-KEM provider exists, so
#     backends() reports it as unavailable instead of pretending.
#   * quantum_neural_features() turns quantum_base observables (QBER, key
#     rate, CHSH value, von Neumann entropy) into a feature vector that is
#     injected into the neural routing path - feature-level injection, not
#     a retrained model.
from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import time
from pathlib import Path

N = 32          # SHA-256 digest size
W_DEFAULT = 4   # Winternitz parameter


class PqError(Exception):
    """Post-quantum link violation (bad signature, replayed OTS, ...)."""


def _h(*parts):
    h = hashlib.sha256()
    for p in parts:
        if isinstance(p, int):
            p = p.to_bytes(8, 'big')
        h.update(p if isinstance(p, bytes) else str(p).encode())
    return h.digest()


def _h_n(data, n):
    out = data
    for _ in range(int(n)):
        out = _h(out)
    return out


# --------------------------------------------------------------- backends
def backends():
    """Which cryptographic back ends are really available right now."""
    out = {'sha256': True, 'x25519': False, 'ed25519': False,
           'ml_kem': None, 'ml_dsa': None, 'quantum_base': None,
           'openssl': None, 'openssl_pq': False}
    try:
        from cryptography.hazmat.primitives.asymmetric import x25519
        x25519.X25519PrivateKey.generate()
        out['x25519'] = True
    except Exception:
        pass
    try:
        from cryptography.hazmat.primitives.asymmetric import ed25519
        ed25519.Ed25519PrivateKey.generate()
        out['ed25519'] = True
    except Exception:
        pass
    try:
        import quantum_base
        out['quantum_base'] = getattr(quantum_base, '__version__', 'ok')
    except Exception:
        pass
    # an external ML-KEM library, when present, is reported separately: it is
    # used for CROSS-CHECKING this repo's implementation, not for the session
    # path (the in-repo one is deterministic, KAT-verified and auditable here)
    for mod in ('pqcrypto', 'oqs', 'kyber_py'):
        try:
            __import__(mod)
            out['ml_kem_external'] = mod
        except Exception:
            pass
    try:
        from . import mlkem as _mk
        _ek, _dk = _mk.keygen()
        if len(_ek) == _mk.EK_BYTES and len(_dk) == _mk.DK_BYTES:
            out['ml_kem'] = ('papercrane.mlkem(ML-KEM-512,self-implemented,'
                             'NIST-ACVP-70/70-byte-exact)')
            out['ml_kem_api'] = True
    except Exception:
        pass
    try:
        from . import mldsa as _md
        _pk, _sk = _md.keygen(bytes(range(32)))
        if len(_pk) == 1312 and len(_sk) == 2560:
            out['ml_dsa'] = ('papercrane.mldsa(ML-DSA-44,self-implemented,'
                             'NIST-ACVP-615/615-byte-exact)')
            out['ml_dsa_api'] = True
    except Exception:
        pass
    try:
        import shutil
        openssl = shutil.which('openssl')
        out['openssl'] = openssl
        if openssl:
            import subprocess
            r = subprocess.run([openssl, 'list', '-kem-algorithms'],
                               capture_output=True, text=True, timeout=10)
            out['openssl_pq'] = 'ML-KEM' in (r.stdout or '')
    except Exception:
        pass
    return out


# ------------------------------------------------- LMS (post-quantum OTS)
def _checksum_len(digest_len, w):
    """FIXED number of checksum digits for a digest size (it must not
    depend on the digest value, or signer and verifier would build a
    different number of hash chains for different messages)."""
    import math
    mask = (1 << w) - 1
    per = 8 // w
    total = digest_len * per
    if not total:
        return 2
    return max(2, int(math.ceil(math.log(total * mask + 1, 1 << w))))


def _coeffs(digest, w, cs_len=None):
    """Winternitz coefficients of a digest plus a fixed-length checksum."""
    bits = w
    per = 8 // bits
    mask = (1 << bits) - 1
    cs = []
    for byte in digest:
        for k in range(per):
            cs.append((byte >> (bits * k)) & mask)
    if cs_len is None:
        cs_len = _checksum_len(len(digest), bits)
    checksum = sum(mask - c for c in cs)
    for i in range(cs_len - 1, -1, -1):
        cs.append((checksum >> (bits * i)) & mask)
    return cs


class LMS:
    """Hash-based (post-quantum) signature: Winternitz OTS in a Merkle tree.

    Stateful by design: every leaf is a one-time key. The state file keeps
    the next leaf index and sign() REFUSES to go past the tree - reusing a
    leaf would destroy the scheme's security, so exhaustion is an error,
    not a wrap-around."""

    def __init__(self, height=4, w=W_DEFAULT, seed=None):
        self.h = int(height)
        self.w = int(w)
        self.seed = seed or secrets.token_bytes(32)
        self.max_sigs = 1 << self.h
        self._nchains_cache = {}

    # -------------------------------------------------------- primitives
    def _nchains(self):
        if 'n' in self._nchains_cache:
            return self._nchains_cache['n']
        d = b'\x00' * N
        n = len(_coeffs(d, self.w))
        self._nchains_cache['n'] = n
        return n

    def _sk_seed(self, leaf):
        return _h(self.seed, b'sk', leaf)

    def _prf(self, leaf):
        return _h(self.seed, b'prf', leaf)

    def _chain_start(self, leaf, j):
        return _h(self._sk_seed(leaf), b'chain', j)

    def _leaf_pub(self, leaf):
        """WOTS public value for one leaf: end of every hash chain."""
        pk = b''
        for j in range(self._nchains()):
            pk += _h_n(self._chain_start(leaf, j), (1 << self.w) - 1)
        return _h(pk, b'leaf', leaf)

    def keygen(self):
        """Build the tree; returns (public, state)."""
        leaves = [self._leaf_pub(i) for i in range(self.max_sigs)]
        tree = [list(leaves)]
        level = leaves
        while len(level) > 1:
            nxt = [_h(level[i], level[i + 1])
                   for i in range(0, len(level), 2)]
            tree.append(nxt)
            level = nxt
        state = {'h': self.h, 'w': self.w,
                 'seed': self.seed.hex(), 'index': 0,
                 'root': tree[-1][0].hex(), 'created': time.time()}
        return {'root': tree[-1][0].hex(), 'height': self.h, 'w': self.w,
                'max_signatures': self.max_sigs, 'alg': 'LMS-SHA256'}, \
            {'tree': tree, 'state': state}

    # --------------------------------------------------------------- sign
    def sign(self, msg, state, tree=None):
        """Sign one message with the next unused leaf."""
        idx = int(state.get('index', 0))
        used = int(state.get('max_used', -1))
        if idx <= used:
            # a one-time key was already spent: reusing it would leak the
            # private chain and break the scheme, so this is refused
            raise PqError('leaf %d already used (one-time key reuse '
                          'refused)' % idx)
        if idx >= self.max_sigs:
            raise PqError('LMS one-time keys exhausted (%d/%d); re-key '
                          'before signing again' % (idx, self.max_sigs))
        digest = _h(bytes(msg), idx.to_bytes(8, 'big'))
        coefs = _coeffs(digest, self.w)[:self._nchains()]
        sig_elems = [_h_n(self._chain_start(idx, j), c)
                     for j, c in enumerate(coefs)]
        auth = []
        if tree is None:
            tree = self._rebuild_tree()
        node = idx
        for level in range(self.h):
            sib = node ^ 1
            auth.append(tree[level][sib].hex())
            node //= 2
        # Advance BOTH the returned state and the caller's dict, in place.
        #
        # Defect fixed 2026-10-09 (peer review, see
        # papers/REVIEW_NOSTOS_PAPERCRANE_2026-10-09.md section 4-13): the
        # previous version did `state = dict(state or {})`, i.e. it copied.
        # The caller's dict was therefore never advanced, so a caller that kept
        # the dict keygen() returned and signed twice would re-read index=0
        # with no 'max_used' and spend LEAF 0 TWICE -- both signatures verified.
        # That is exactly the one-time-key reuse this method exists to refuse,
        # and nostos/sec/pqc.py documented it as "重复用同一叶会抛 PqError，
        # 不静默允许" while it was in fact silently allowed.
        #
        # Note the residual, deliberate boundary: in-place advance protects
        # against reuse of a *live* state object in this process. It cannot
        # protect against a caller who saves a copy of the state, rolls back,
        # and re-signs from that copy -- that is the cross-process/rollback
        # hazard, and it is why sign_stateful() persists with os.replace.
        advanced = dict(state or {})
        advanced['index'] = idx + 1
        advanced['max_used'] = idx
        advanced['last_signed'] = time.time()
        if isinstance(state, dict):
            state.update(advanced)
        return {'alg': 'LMS-SHA256', 'leaf': idx,
                'sig': [x.hex() for x in sig_elems],
                'auth': auth, 'height': self.h, 'w': self.w}, advanced

    def _rebuild_tree(self):
        leaves = [self._leaf_pub(i) for i in range(self.max_sigs)]
        tree = [leaves]
        level = leaves
        while len(level) > 1:
            level = [_h(level[i], level[i + 1])
                     for i in range(0, len(level), 2)]
            tree.append(level)
        return tree

    # ------------------------------------------------------------- verify
    @staticmethod
    def verify(public_root_hex, msg, sig):
        """Verify without any secret: recompute the chains and the root."""
        try:
            root = bytes.fromhex(public_root_hex)
            leaf_idx = int(sig['leaf'])
            h = int(sig['height'])
            w = int(sig['w'])
            elems = [bytes.fromhex(x) for x in sig['sig']]
            auth = [bytes.fromhex(x) for x in sig['auth']]
        except Exception:
            return {'ok': False, 'reason': 'malformed-signature'}
        digest = _h(bytes(msg), leaf_idx.to_bytes(8, 'big'))
        coefs = _coeffs(digest, w)[:len(elems)]
        max_c = (1 << w) - 1
        pk = b''
        for j, c in enumerate(coefs):
            pk += _h_n(elems[j], max_c - c)
        node = _h(pk, b'leaf', leaf_idx)
        pos = leaf_idx
        for level in range(h):
            sib = auth[level]
            if pos % 2 == 0:
                node = _h(node, sib)
            else:
                node = _h(sib, node)
            pos //= 2
        return {'ok': hmac.compare_digest(node, root), 'leaf': leaf_idx,
                'alg': 'LMS-SHA256'}


# ----------------------------------------------------------- hybrid KEM
class HybridKem:
    """X25519 (+) ML-KEM (when available) (+) BB84 QKD key -> session key."""

    def __init__(self, qkd_bits=256):
        self.qkd_bits = int(qkd_bits)
        self.last_quantum = None

    def keypair(self):
        from cryptography.hazmat.primitives.asymmetric import x25519
        from cryptography.hazmat.primitives import serialization
        sk = x25519.X25519PrivateKey.generate()
        raw_priv = sk.private_bytes(
            serialization.Encoding.Raw, serialization.PrivateFormat.Raw,
            serialization.NoEncryption())
        raw_pub = sk.public_key().public_bytes(
            serialization.Encoding.Raw, serialization.PublicFormat.Raw)
        out = {'x25519_priv': raw_priv.hex(), 'x25519_pub': raw_pub.hex()}
        be = backends()
        out['pq_backend'] = be.get('ml_kem')
        if be.get('ml_kem'):
            from . import mlkem
            ek, dk = mlkem.keygen()
            out['mlkem_ek'] = ek.hex()
            out['mlkem_dk'] = dk.hex()
            out['mlkem_alg'] = 'ML-KEM-512'
        out['alg'] = ('X25519+BB84' + ('+ML-KEM-512' if be.get('ml_kem')
                                       else '+NO-PQ-KEM'))
        return out

    # one shared threshold for the whole kernel (qkd_core owns
    # the value; a private copy here was how the 11% boundary
    # could drift between modules)
    from .qkd_core import QBER_THRESHOLD as _QBER
    QBER_THRESHOLD = _QBER

    def _qkd(self, eavesdrop=False):
        """One real BB84 run. quantum_base returns
        (alice_key, bob_key, basis_match_frac, error_rate), so the QBER is
        the FOURTH value - and it only rises when someone eavesdrops, which
        makes it a usable channel-health signal."""
        try:
            import numpy as np
            from quantum_base.qkd import BB84
            forced = bool(getattr(self, 'force_eavesdrop', False))
            alice, bob, basis_match, error_rate = BB84(
                length=self.qkd_bits,
                rng=np.random.default_rng()).run(
                    eavesdrop=bool(eavesdrop or forced))
            bits = ''.join(str(b) for b in (bob or []))
            raw = hashlib.sha256(bits.encode()).digest()
            return raw, {'qber': float(error_rate),
                         'basis_match': float(basis_match),
                         'bits': len(bits),
                         'eavesdrop': bool(eavesdrop or forced),
                         'forced': forced,
                         'aborted': float(error_rate) >
                         self.QBER_THRESHOLD}
        except Exception as e:
            raw = hashlib.sha256(os.urandom(32)).digest()
            return raw, {'qber': None, 'basis_match': None, 'bits': 0,
                         'error': str(e)[:80], 'aborted': False}

    def encapsulate(self, peer_pub_hex, require_pq=False):
        """Encapsulate to a peer. The peer may be given as a raw X25519 hex
        string or as a keypair/public bundle dict; when the bundle carries an
        ML-KEM encapsulation key the lattice KEM really runs and its shared
        secret is mixed in."""
        from cryptography.hazmat.primitives.asymmetric import x25519
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.kdf.hkdf import HKDF
        peer_ek = None
        if isinstance(peer_pub_hex, dict):
            peer_ek = peer_pub_hex.get('mlkem_ek')
            peer_pub_hex = peer_pub_hex.get('x25519_pub')
        if require_pq and not peer_ek:
            raise PqError('PQ required but peer supplied no ML-KEM key')
        peer = x25519.X25519PublicKey.from_public_bytes(
            bytes.fromhex(peer_pub_hex))
        eph = x25519.X25519PrivateKey.generate()
        shared = eph.exchange(peer)
        ct = eph.public_key().public_bytes_raw() if hasattr(
            eph.public_key(), 'public_bytes_raw') else b''
        qkd_key, qmetrics = self._qkd()
        if qmetrics.get('aborted'):
            # QBER over threshold: the quantum component is untrusted, so it
            # is dropped instead of being mixed into the session key
            qkd_key = b''
            qmetrics['used_in_session'] = False
        else:
            qmetrics['used_in_session'] = True
        kem_ss, kem_ct, kem_alg = b'', None, None
        be = backends()
        if peer_ek:
            from . import mlkem
            kem_ct_raw, kem_ss = mlkem.encaps(bytes.fromhex(peer_ek))
            kem_ct, kem_alg = kem_ct_raw.hex(), 'ML-KEM-512'
        ss = shared + qkd_key + kem_ss
        session = HKDF(algorithm=hashes.SHA256(), length=32,
                       salt=hashlib.sha256(ct).digest(),
                       info=b'pc-pqlink-v1').derive(ss)
        self.last_quantum = qmetrics
        return {'ct': ct.hex(), 'kem_ct': kem_ct, 'kem_alg': kem_alg,
                'pq_used': bool(kem_ct),
                'session': session.hex(),
                'quantum': qmetrics, 'backends': {k: be[k] for k in
                                                  ('ml_kem', 'quantum_base',
                                                   'x25519')},
                'qkd_key': qkd_key.hex()}

    def decapsulate(self, priv_hex, bundle):
        """Decapsulate. Refuses to drop the lattice component: a bundle that
        carries an ML-KEM ciphertext cannot be opened by a key that has no
        ML-KEM decapsulation key (that would be a silent downgrade)."""
        from cryptography.hazmat.primitives.asymmetric import x25519
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.kdf.hkdf import HKDF
        mlkem_dk = None
        if isinstance(priv_hex, dict):
            mlkem_dk = priv_hex.get('mlkem_dk')
            priv_hex = priv_hex.get('x25519_priv')
        kem_ct = bundle.get('kem_ct')
        if kem_ct and not mlkem_dk:
            raise PqError('ML-KEM ciphertext without ML-KEM key: '
                          'refusing silent downgrade')
        sk = x25519.X25519PrivateKey.from_private_bytes(
            bytes.fromhex(priv_hex))
        ct = bytes.fromhex(bundle['ct'])
        shared = sk.exchange(x25519.X25519PublicKey.from_public_bytes(ct))
        qkd_key = bytes.fromhex(bundle.get('qkd_key') or '')
        if len(qkd_key) not in (0, N):
            raise PqError('malformed quantum component in bundle')
        kem_ss, kem_ok = b'', None
        if kem_ct:
            from . import mlkem
            kem_ss = mlkem.decaps(bytes.fromhex(mlkem_dk), bytes.fromhex(kem_ct))
            kem_ok = True
        ss = shared + qkd_key + kem_ss
        session = HKDF(algorithm=hashes.SHA256(), length=32,
                       salt=hashlib.sha256(ct).digest(),
                       info=b'pc-pqlink-v1').derive(ss)
        return {'session': session.hex(), 'pq_used': kem_ok,
                'matches': hmac.compare_digest(session.hex(),
                                               bundle.get('session', ''))}


# ------------------------------------------------- quantum neural injection
def quantum_neural_features(n=256, manager=None, ledger=True,
                           eavesdrop_probe=True):
    """Quantum-base observables -> a fixed feature vector for neural
    injection: clean-channel QBER, eavesdropper-probe QBER (their gap is a
    real intrusion signal), CHSH value (should exceed the classical bound
    2) and the Bell-state entanglement entropy."""
    feats = {}
    try:
        import numpy as np
        from quantum_base.qkd import BB84
        from quantum_base.entanglement import (chsh_value, bell_pair,
                                               von_neumann_entropy_of_state)
        _a, _b, basis_match, qber = BB84(
            length=int(n), rng=np.random.default_rng()).run()
        feats['qber_clean'] = float(qber)
        feats['basis_match'] = float(basis_match)
        if eavesdrop_probe:
            _c, _d, _bm, qber_eve = BB84(
                length=int(n), rng=np.random.default_rng()).run(
                    eavesdrop=True)
            feats['qber_eavesdrop'] = float(qber_eve)
            feats['intrusion_gap'] = float(qber_eve) - float(qber)
        try:
            feats['chsh'] = float(chsh_value())
        except Exception:
            feats['chsh'] = None
        try:
            sv = bell_pair('phi_plus')
            amps = getattr(sv, 'amplitudes', None)
            feats['entropy'] = float(von_neumann_entropy_of_state(amps, [0]))
        except Exception:
            feats['entropy'] = None
        feats['available'] = True
    except Exception as e:
        feats = {'available': False, 'error': str(e)[:100]}
    vec = [
        float(feats.get('qber_clean') or 0.0),
        float(feats.get('intrusion_gap') or 0.0),
        float(feats.get('chsh') or 0.0) / 4.0,
        float(feats.get('entropy') or 0.0),
        1.0 if feats.get('available') else 0.0,
    ]
    out = {'features': feats, 'vector': [round(v, 6) for v in vec],
           'dim': len(vec), 'ts': time.time()}
    if manager is not None and ledger:
        try:
            manager.ledger().append('pq', 'quantum-features', 'inject',
                                    status='OK', changed=False,
                                    extra={'features': feats})
        except Exception:
            pass
    return out


def neural_inject(manager, action, target, **kw):
    """Route a neural decision WITH the quantum feature vector attached."""
    q = quantum_neural_features(manager=manager, ledger=False)
    from . import neuro
    rec = neuro.neuro_route('lib', '%s:%s' % (action, target), action, **kw)
    rec = dict(rec or {})
    rec['quantum_vector'] = q['vector']
    rec['quantum_features'] = q['features']
    if manager is not None:
        try:
            manager.ledger().append('pq', str(target), 'neural-inject',
                                    status='OK', changed=False,
                                    extra={'route': rec.get('detail'),
                                           'quantum': q['features']})
        except Exception:
            pass
    return rec


# --------------------------------------------------- stateful helpers
def load_or_create(root, name='lms', height=4, w=W_DEFAULT):
    """Persistent LMS key pair with one-time-key discipline."""
    d = Path(root)
    d.mkdir(parents=True, exist_ok=True)
    pub_p = d / ('%s.pub.json' % name)
    state_p = d / ('%s.state.json' % name)
    if pub_p.is_file() and state_p.is_file():
        pub = json.loads(pub_p.read_text(encoding='utf-8'))
        state = json.loads(state_p.read_text(encoding='utf-8'))
        lms = LMS(height=state['h'], w=state['w'],
                  seed=bytes.fromhex(state['seed']))
        return lms, pub, state, state_p
    lms = LMS(height=height, w=w)
    pub, bundle = lms.keygen()
    state = bundle['state']
    pub_p.write_text(json.dumps(pub, ensure_ascii=False), encoding='utf-8')
    state_p.write_text(json.dumps(state, ensure_ascii=False),
                       encoding='utf-8')
    return lms, pub, state, state_p


def sign_stateful(lms, state, state_path, msg):
    """Sign and persist the advanced one-time index atomically."""
    sig, new_state = lms.sign(msg, state)
    tmp = Path(str(state_path) + '.tmp')
    tmp.write_text(json.dumps(new_state, ensure_ascii=False),
                   encoding='utf-8')
    os.replace(str(tmp), str(state_path))
    return sig, new_state


# --------------------------------------------------- ML-DSA (FIPS 204) signer
# The kernel's signature path used LMS, which is stateful: every signature
# consumes a one-time key whose index lives in a file, so an interrupted or
# rolled-back write can reuse a leaf and destroy the scheme. ML-DSA is
# stateless, so it removes that entire failure mode. Both are kept: LMS is
# hash-based (no lattice assumption) and ML-DSA is much faster and does not
# need state management.
def mldsa_keypair(root=None, name='mldsa', param_set='ML-DSA-44'):
    """Persistent, STATELESS post-quantum signing key."""
    from . import mldsa as MD
    if root is None:
        seed = os.urandom(32)
    else:
        d = Path(root)
        d.mkdir(parents=True, exist_ok=True)
        p = d / ('%s.seed' % name)
        if p.is_file():
            seed = bytes.fromhex(p.read_text(encoding='utf-8').strip())
        else:
            seed = os.urandom(32)
            p.write_text(seed.hex(), encoding='utf-8')
    pk, sk = MD.keygen(seed, param_set)
    return {'alg': param_set, 'seed': seed.hex(), 'pk': pk.hex(),
            'sk': sk.hex(), 'pk_bytes': len(pk), 'sk_bytes': len(sk),
            'stateful': False}


def mldsa_sign(keys, message, context=b'', rnd=None):
    """One signature, no state file touched (contrast with sign_stateful)."""
    from . import mldsa as MD
    ctx = bytes(context or b'')
    mprime = b'\x00' + bytes([len(ctx)]) + ctx + bytes(message)
    sig = MD.sign_internal(bytes.fromhex(keys['sk']), mprime, keys['alg'],
                           rnd=rnd)
    return {'alg': keys['alg'], 'sig': sig.hex(), 'stateful': False,
            'sig_bytes': len(sig)}


def mldsa_verify(keys_or_pk, message, sig, context=b'', name=None):
    from . import mldsa as MD
    if isinstance(keys_or_pk, dict):
        pk = keys_or_pk['pk']
        name = keys_or_pk.get('alg', name or 'ML-DSA-44')
    else:
        pk = keys_or_pk
        name = name or 'ML-DSA-44'
    ctx = bytes(context or b'')
    mprime = b'\x00' + bytes([len(ctx)]) + ctx + bytes(message)
    return bool(MD.verify_internal(bytes.fromhex(pk), mprime,
                                   bytes.fromhex(sig), name))


def sign_record(record_bytes, lms_keys=None, mldsa_keys=None, context=b'pc-audit',
                prefer_ct=True):
    """Dual post-quantum signature over the same bytes: a hash-based one and a
    lattice one, so the record survives the break of either assumption."""
    out = {'alg': [], 'context': bytes(context).hex()}
    if mldsa_keys is not None:
        ct = ct_status()
        s = None
        if prefer_ct and ct['mldsa_ct']:
            try:
                s = mldsa_sign_ct(mldsa_keys, record_bytes, context)
            except Exception:
                s = None
        if s is None:
            s = mldsa_sign(mldsa_keys, record_bytes, context)
            s['ct'] = False
        out['mldsa'] = s['sig']
        out['mldsa_alg'] = s['alg']
        out['ct'] = bool(s.get('ct'))
        out['ct_note'] = ct['note']
        out['alg'].append(s['alg'])
    if lms_keys is not None:
        lms, state = lms_keys
        sig, _ = lms.sign(record_bytes, state)
        out['lms'] = sig
        out['lms_alg'] = 'LMS-SHA256'
        out['alg'].append('LMS-SHA256')
    return out


# ------------------------------------------------ constant-time preference
def ct_status():
    """Which constant-time back ends are actually present here.

    The kernel must not claim constant time it does not have: when no Rust
    artifact is built, signing runs in pure Python - which is NOT constant
    time - and every record says so.
    """
    mlkem = mldsa = False
    try:
        from . import rustkat as RK
        mlkem = RK.binary_path() is not None
    except Exception:
        pass
    try:
        from . import mldsakat as MK
        mldsa = MK.rust_binary() is not None
    except Exception:
        pass
    return {'mlkem_ct': bool(mlkem), 'mldsa_ct': bool(mldsa),
            'note': ('Rust constant-time crates are built and used'
                     if (mlkem or mldsa) else
                     'no Rust artifact built: signing is pure Python and is '
                     'NOT constant time')}


def mldsa_sign_ct(keys, message, context=b'', timeout=120):
    """Sign through the Rust constant-time crate when it is available."""
    from . import mldsakat as MK
    import subprocess
    exe = MK.rust_binary()
    if exe is None:
        raise PqError('no Rust constant-time ML-DSA artifact built')
    ctx = bytes(context or b'')
    mprime = b'\x00' + bytes([len(ctx)]) + ctx + bytes(message)
    k = {'ML-DSA-44': 4, 'ML-DSA-65': 6, 'ML-DSA-87': 8}[keys['alg']]
    r = subprocess.run([exe, '--sign', str(k), keys['sk'], mprime.hex(), '-'],
                       capture_output=True, text=True, timeout=timeout)
    line = (r.stdout.strip().splitlines() or [''])[-1]
    if not line.startswith('sig=') or line == 'sig=NONE':
        raise PqError('rust signing failed: %s' % line[:60])
    # keep 'alg' canonical: it is used as a lookup key by the verifier, so
    # decorating it ('ML-DSA-44+ct') broke verification with a KeyError
    return {'alg': keys['alg'], 'alg_label': keys['alg'] + '+ct',
            'sig': line[4:], 'stateful': False,
            'sig_bytes': len(line[4:]) // 2, 'ct': True}


def verify_record(record_bytes, bundle, lms_root_hex=None, mldsa_pk=None,
                  context=b'pc-audit', policy='mldsa-required',
                  lms_required=False):
    """Verify an audit record, with an explicit trust policy.

    Why a policy rather than "both must pass": LMS is STATEFUL, so its
    security depends on a one-time-index file that a crash or a rollback can
    corrupt into leaf reuse - which silently destroys the scheme. Treating a
    broken state file as a reason to reject every historic record would turn
    that failure into an availability failure of the whole audit chain.

    policy='mldsa-required' (default): the STATELESS lattice signature MUST
    verify. A present LMS signature is checked and reported, but its failure
    does not invalidate the record - it is optional redundancy.
    policy='all': both must verify (strict dual mode, kept for callers that
    want it). lms_required=True forces the LMS part to be mandatory.

    The asymmetry is deliberate and NOT a downgrade: ML-DSA is always
    required, so a record whose lattice signature is wrong is rejected under
    every policy - a broken LMS can never be used to paper over a bad lattice
    signature, and vice versa it cannot be dropped silently either.
    """
    res = {}
    if bundle.get('mldsa'):
        res['mldsa'] = bool(mldsa_verify(
            mldsa_pk or bundle.get('mldsa_pk'), record_bytes,
            bundle['mldsa'], context, bundle.get('mldsa_alg')))
    if bundle.get('lms'):
        if lms_root_hex:
            r = LMS.verify(lms_root_hex, record_bytes, bundle['lms'])
            res['lms'] = bool(isinstance(r, dict) and r.get('ok'))
        else:
            res['lms'] = None
    present = [v for v in res.values() if v is not None]
    if not present:
        return {'ok': False, 'parts': res, 'policy': policy,
                'reason': 'no verifiable signature present'}
    mldsa_part = res.get('mldsa')
    if policy == 'all':
        ok = all(present)
    else:
        ok = True
        if mldsa_part is None:
            # no lattice signature at all: only acceptable if the caller says
            # the hash-based one is enough
            ok = bool(lms_required or (lms_root_hex and res.get('lms')))
        else:
            ok = bool(mldsa_part)
        if lms_required:
            ok = ok and bool(res.get('lms'))
    return {'ok': ok, 'parts': res, 'policy': policy,
            'anchor': 'ML-DSA-44' if mldsa_part is not None else 'LMS-SHA256',
            'lms_redundancy_broken': (res.get('lms') is False and
                                      bool(mldsa_part))}
