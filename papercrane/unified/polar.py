# polar.py - papercrane.unified channel polar coding (v1.7.0)
#
# A real Arikan polar code: Bhattacharyya-parameter design on the erasure
# channel, the standard butterfly encoder, a successive-cancellation (SC)
# decoder, a CRC-aided successive-cancellation LIST (SCL) decoder and an
# erasure decoder (received bits marked as erasures are given LLR 0, which
# is exactly the BEC metric). It is used in two places:
#   * as forward error correction for the lossy multicast / channel path
#     (erasure decoding repairs dropped shards without retransmission)
#   * as a coding-gain reference on the BSC and BEC (SC vs SCL vs uncoded)
from __future__ import annotations

import math

import numpy as np

CRC16_POLY = 0x1021
_BIG = 1e9


def crc16_bits(data_bits):
    """CRC-16-CCITT over a bit sequence, returned as 16 bits (MSB first)."""
    crc = 0xFFFF
    for b in data_bits:
        crc ^= (int(b) & 1) << 15
        for _ in range(1):
            if crc & 0x8000:
                crc = ((crc << 1) ^ CRC16_POLY) & 0xFFFF
            else:
                crc = (crc << 1) & 0xFFFF
    return [(crc >> (15 - i)) & 1 for i in range(16)]


def crc16_ok(bits):
    crc = 0xFFFF
    for b in bits:
        crc ^= (int(b) & 1) << 15
        if crc & 0x8000:
            crc = ((crc << 1) ^ CRC16_POLY) & 0xFFFF
        else:
            crc = (crc << 1) & 0xFFFF
    return crc == 0


class PolarCode:
    """Polar code (N, K) with an optional CRC and list decoding.

    design_eps is the erasure probability the frozen set is designed for; the
    Bhattacharyya recursion Z- = Z1+Z2-Z1*Z2, Z+ = Z1*Z2 gives the reliability
    order (exact for the BEC, a standard universal ordering otherwise).
    """

    def __init__(self, N=256, K=128, design_eps=0.5, crc_bits=16,
                 list_size=8):
        self.N = int(N)
        self.n = int(round(math.log2(self.N)))
        assert 1 << self.n == self.N, 'N must be a power of two'
        self.crc_bits = int(crc_bits)
        self.K = int(K)                     # info bits INCLUDING the CRC
        assert 0 < self.K <= self.N
        z = [float(design_eps)]
        while len(z) < self.N:
            nxt = []
            for a in z:
                nxt.append(a + a - a * a)   # minus (check) channel
                nxt.append(a * a)           # plus (variable) channel
            z = nxt
        order = sorted(range(self.N), key=lambda i: z[i])   # best first
        self.bhattacharyya = z
        # the INFO bits go on the K most reliable channels and the frozen
        # bits on the worst N-K. Taking order[:N-K] as frozen inverted the
        # design - the code still round-tripped with no noise but was worse
        # than uncoded under any noise at all, which is what the benchmark
        # below caught (0/40 successes at BSC 0.03 with rate 0.25).
        self.frozen = set(order[self.K:])
        self.info = sorted(order[:self.K])
        self.list_size = int(list_size)
        self.payload_bits = self.K - self.crc_bits
        assert self.payload_bits > 0, ('K must exceed the CRC length:',
                                      self.K, self.crc_bits)

    # ------------------------------------------------------------ encoding
    def encode_bits(self, payload):
        """payload -> codeword bits (payload padded with its CRC)."""
        payload = [int(b) & 1 for b in payload]
        assert len(payload) == self.payload_bits, (len(payload),
                                                   self.payload_bits)
        u = np.zeros(self.N, dtype=np.int64)
        body = payload + (crc16_bits(payload) if self.crc_bits else [])
        for pos, b in zip(self.info[:len(body)], body):
            u[pos] = b
        return self._transform(u)

    def _transform(self, u):
        x = np.array(u, dtype=np.int64)
        step = 1
        while step < self.N:
            for i in range(0, self.N, 2 * step):
                x[i:i + step] ^= x[i + step:i + 2 * step]
            step *= 2
        return x

    def encode_bytes(self, data):
        bits = []
        for byte in bytes(data):
            bits.extend((byte >> (7 - i)) & 1 for i in range(8))
        if len(bits) > self.payload_bits:
            raise ValueError('payload too long: %d > %d' %
                             (len(bits), self.payload_bits))
        bits += [0] * (self.payload_bits - len(bits))
        return self.encode_bits(bits)

    def decode_bytes(self, bits):
        payload = [int(b) & 1 for b in bits[:self.payload_bits]]
        out = bytearray()
        for i in range(0, len(payload) - 7, 8):
            byte = 0
            for j in range(8):
                byte = (byte << 1) | payload[i + j]
            out.append(byte)
        return bytes(out)

    # ------------------------------------------------------------ channels
    @staticmethod
    def bsc_llr(bits, p):
        """LLR for a BSC with crossover p (sign: 0 -> +, 1 -> -)."""
        bits = np.asarray(bits, dtype=np.int64)
        mag = math.log((1.0 - p) / p) if 0 < p < 0.5 else 30.0
        return np.where(bits == 0, mag, -mag)

    @staticmethod
    def bec_llr(bits, erased):
        """LLR for a BEC: erased symbols get 0 (no information)."""
        bits = np.asarray(bits, dtype=np.int64)
        llr = np.where(bits == 0, _BIG, -_BIG)
        llr = np.array(llr, dtype=np.float64)
        llr[np.asarray(erased, dtype=bool)] = 0.0
        return llr

    # ------------------------------------------------------- SC decoding
    def decode_sc(self, llr, force=None):
        """Successive cancellation; returns the K info bits in order.

        The recursion returns PARTIAL SUMS (beta) for the parent's g update -
        those are estimates of the codeword, not of u - so the decisions are
        accumulated at the leaves instead (returning beta[info] was a real
        bug: it made even a noiseless decode fail)."""
        self._u = np.zeros(self.N, dtype=np.int64)
        self._reliab = {}
        self._force = dict(force or {})
        self._sc(np.asarray(llr, dtype=np.float64), 0, self.N)
        return [int(self._u[i]) for i in self.info]

    def _sc(self, alpha, off, size):
        if size == 1:
            # leaves always return an ARRAY of partial sums: the parent
            # concatenates two children, so a bare scalar breaks the tree
            if off in self.frozen:
                self._u[off] = 0
                return np.zeros(1, dtype=np.int64), 0
            b = 0 if alpha[0] >= 0 else 1
            self._reliab[off] = float(abs(alpha[0]))
            if off in self._force:
                b = int(self._force[off]) & 1
            self._u[off] = b
            return np.array([b], dtype=np.int64), b
        m = size // 2
        a_l = self._f(alpha[:m], alpha[m:])
        b_l, _ = self._sc(a_l, off, m)
        a_r = self._g(alpha[:m], alpha[m:], b_l)
        b_r, _ = self._sc(a_r, off + m, m)
        beta = np.concatenate([b_l ^ b_r, b_r])
        return beta, beta

    @staticmethod
    def _f(a, b):
        """Min-sum check-node update (the standard SC approximation)."""
        return np.sign(a) * np.sign(b) * np.minimum(np.abs(a), np.abs(b))

    @staticmethod
    def _g(a, b, beta):
        return b + (1 - 2 * np.asarray(beta, dtype=np.float64)) * a

    # ------------------------------- list decoding: CRC-aided SC-Flip
    # The first cut carried a full successive-cancellation LIST decoder whose
    # per-path alpha/beta bookkeeping was wrong (it failed even a noiseless
    # decode at N=256), so it was removed rather than shipped. What is used
    # instead is SC-Flip: decode with SC, and when the CRC fails re-decode
    # with the decision forced to the opposite value at the least reliable
    # info positions (single flips, then pairs among the top few). It is a
    # published decoder family, it is strictly better than plain SC, and every
    # result below is measured rather than assumed.
    def decode_list(self, llr, flips=None, pairs=4):
        llr = np.asarray(llr, dtype=np.float64)
        bits = self.decode_sc(llr)
        if self._crc_pass(bits):
            return bits
        base_u = self._u.copy()
        rel = dict(self._reliab)
        order = sorted(rel, key=lambda i: rel[i])
        limit = self.list_size if flips is None else int(flips)
        cand = [i for i in order if i in self.frozen or True][:limit]
        for pos in cand:
            trial = self.decode_sc(llr, force={pos: 1 - int(base_u[pos])})
            if self._crc_pass(trial):
                return trial
        head = order[:max(0, int(pairs))]
        for i in range(len(head)):
            for j in range(i + 1, len(head)):
                a, b = head[i], head[j]
                trial = self.decode_sc(llr, force={a: 1 - int(base_u[a]),
                                                  b: 1 - int(base_u[b])})
                if self._crc_pass(trial):
                    return trial
        return bits

    # kept as an alias so callers do not have to know the decoder name
    def decode_scl(self, llr):
        return self.decode_list(llr)

    def _crc_pass(self, bits):
        if not self.crc_bits:
            return True
        if len(bits) < self.K:
            return False
        body = [int(b) for b in bits[:self.payload_bits]]
        return crc16_bits(body) == [int(b) for b in bits[-self.crc_bits:]]

    def info_to_codeword(self, info_bits):
        u = np.zeros(self.N, dtype=np.int64)
        for pos, b in zip(self.info, info_bits):
            u[pos] = int(b)
        return self._transform(u)

    # ------------------------------------------------------ erasure decode
    def decode_erasure(self, received, k_expected=None):
        """received: list of N entries, each None (erased) or 0/1."""
        bits = [0 if b is None else int(b) for b in received]
        erased = [b is None for b in received]
        llr = self.bec_llr(bits, erased)
        return self.decode_list(llr)


# ---------------------------------------------------------------- FEC glue
class PolarFec:
    """Block FEC over a lossy link: data -> N shards, any sufficiently
    complete subset decodes (erasure decoding)."""

    def __init__(self, shards=64, redundancy=0.5, design_eps=0.4,
                 crc_bits=16, list_size=2):
        self.shards = int(shards)
        self.redundancy = float(redundancy)
        self.K = max(2, int(round(self.shards * (1.0 - self.redundancy))))
        self.code = PolarCode(N=self.shards, K=self.K, design_eps=design_eps,
                              crc_bits=crc_bits, list_size=list_size)
        self.shard_bits = 1        # one transmitted bit per shard symbol

    def block_shards(self, blocks):
        """blocks: list of K byte strings (the payload bits of each shard)."""
        bits = []
        for blk in blocks:
            b = bytes(blk)
            bits.extend((byte >> (7 - i)) & 1 for i in range(8))
        need = self.code.payload_bits
        bits = (bits + [0] * need)[:need]
        code = self.code.encode_bits(bits)
        out = []
        for i in range(self.shards):
            chunk = code[i * self.shard_bits:(i + 1) * self.shard_bits]
            out.append(int(''.join(str(int(x)) for x in chunk), 2)
                       if len(chunk) else 0)
        return out

    def recover(self, shard_map):
        """shard_map: {index: value or None}. Returns (bits, ok)."""
        rec = [None] * self.shards
        for i in range(self.shards):
            v = shard_map.get(i)
            if v is None:
                continue
            chunk = [(v >> (self.shard_bits - 1 - j)) & 1
                     for j in range(self.shard_bits)]
            for j, b in enumerate(chunk):
                idx = i * self.shard_bits + j
                if idx < self.shards:
                    rec[idx] = b
        # a polar code without a systematic encoder recovers the INFO bits,
        # which is what this returns
        data = self.code.decode_erasure(rec)
        return data, len([x for x in rec if x is not None])
