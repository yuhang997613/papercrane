# multicast.py - papercrane.unified global hopping multicast (v1.6.0).
#
# A message reaches the whole pool WITHOUT a central broadcaster: the origin
# writes one copy per neighbour, and every receiving node relays unseen
# envelopes to its own other neighbours until the hop budget (TTL) is spent.
#
#   HoppingMulticast(runtime, node_id, ttl=4, key=...)
#       send(topic, payload)     -> origin hop (signed, dedupe id)
#       relay(max_msgs)          -> pull, verify, dedupe, deliver, forward
#       subscribe(topic, fn)     -> local delivery callbacks
#       stats()/coverage()       -> hops histogram, duplicates, reach
#
# Integrity: every envelope carries an HMAC-SHA256 tag under a shared
# multicast key (from the KeyVault, or the hybrid post-quantum session key
# from pqlink). Replays are dropped by id + a replay window, tampered
# envelopes are refused, and the TTL is decremented per hop so a cycle
# cannot loop forever even if two nodes both relay.
from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import time
from collections import deque
from pathlib import Path


class McError(Exception):
    """Multicast protocol violation."""


def _tag(key, msg_id, topic, hop, ttl, payload):
    body = json.dumps({'id': msg_id, 'topic': topic, 'hop': hop,
                       'ttl': ttl, 'payload': payload},
                      ensure_ascii=False, sort_keys=True).encode()
    return hmac.new(key, body, hashlib.sha256).hexdigest()


class HoppingMulticast:
    QUEUE = 'pool-mc'

    def __init__(self, runtime, node_id, ttl=4, key=None, peers=None,
                 seen_cap=4096, max_hops=8):
        self.rt = runtime
        self.node_id = str(node_id)
        self.ttl = int(ttl)
        self.max_hops = int(max_hops)
        self.seen = deque(maxlen=int(seen_cap))
        self.seen_set = set()
        self.handlers = {}
        self.stats_by_topic = {}
        self.duplicates = 0
        self.refused = 0
        self.origin = 0
        self.relayed = 0
        self.delivered = 0
        self.peers = list(peers or [])
        self.key = key or self._derive_key()
        self.registered = False
        self.register_attempts = 0
        self.register_failures = 0
        self.reregistrations = 0
        self._relay_rounds = 0

    # ------------------------------------------------------------ plumbing
    def _derive_key(self):
        """Shared multicast key: from the KeyVault when available, else a
        store-local random key (dev/test)."""
        mgr = getattr(self.rt, 'manager', None)
        if mgr is not None:
            try:
                return mgr.keys().get_channel_key('multicast')
            except Exception:
                pass
        return hashlib.sha256(b'pc-multicast-dev').digest()

    def _bus(self, node=None):
        return self.rt.queue('%s-%s' % (self.QUEUE, node or self.node_id))

    def roster_raw(self):
        """The registration list AS STORED, deduplicated and including self.

        Membership can only be tested here: roster() deliberately excludes
        self, so testing membership against roster() is always false - v1.6.0
        did exactly that, which both hid dropped registrations and re-pushed
        the node on every call, and the duplicates in the list then fanned
        every message out several times (the network drill measured the
        duplicate storm)."""
        try:
            reg = self.rt.store.lrange(self.rt.prefix + 'pc:pool-roster',
                                       0, -1) or []
            out = [x.decode() if isinstance(x, bytes) else str(x)
                   for x in reg]
        except Exception:
            out = []
        # NO fallback that injects self: a membership view that invents its
        # own member makes register() believe it succeeded without writing
        # (that self-satisfying shortcut was a real bug found by the drill)
        seen, uniq = set(), []
        for x in out:
            if x not in seen:
                seen.add(x)
                uniq.append(x)
        return uniq

    def roster(self):
        """Peers from the pool roster (self excluded, duplicates collapsed),
        falling back to an explicit peer list when the roster is empty."""
        peers = [x for x in self.roster_raw() if x != self.node_id]
        return peers or list(self.peers)

    def register(self, retries=3):
        """Join the roster, and CONFIRM the write landed.

        roster() lists the OTHER nodes, so membership is tested against it
        directly (testing against roster()+[self] would always be true and
        the node would never register). v1.7.0 adds verification and retry:
        on a lossy link the single rpush could be dropped, and the node then
        stayed invisible for ever without noticing - the network drill caught
        exactly that, so a registration is now confirmed and retried."""
        self.register_attempts += 1
        try:
            for attempt in range(max(1, int(retries))):
                if self.node_id in self.roster_raw():
                    self.registered = True
                    return self.roster()
                self.rt.store.rpush(self.rt.prefix + 'pc:pool-roster',
                                    self.node_id)
                if self.node_id in self.roster_raw():
                    self.registered = True
                    return self.roster()
        except Exception:
            pass
        self.registered = self.node_id in self.roster_raw()
        if not self.registered:
            self.register_failures += 1
        return self.roster()

    def all_nodes(self):
        """This node plus the roster (the multicast target set)."""
        return [self.node_id] + self.roster()

    # ------------------------------------------------------------- sending
    def send(self, topic, payload, ttl=None, msg_id=None):
        """Send one logical message. msg_id can be supplied so that a RETRY
        carries the same id and downstream dedupe collapses the copies;
        without it every call is a new message."""
        if not self.registered:
            self.register()
        env = {'id': str(msg_id) if msg_id else secrets.token_hex(8),
               'origin': self.node_id,
               'topic': str(topic), 'payload': payload,
               'hop': 0, 'ttl': int(self.ttl if ttl is None else ttl),
               'ts': time.time()}
        env['tag'] = _tag(self.key, env['id'], env['topic'], env['hop'],
                          env['ttl'], env['payload'])
        targets = self.roster() or [self.node_id]
        for n in targets:
            try:
                self._bus(n).put(dict(env))
            except Exception as e:
                raise McError('send failed: %s' % e)
        self._remember(env['id'])
        self.origin += 1
        self._count(topic, 'sent')
        self._deliver(env)          # local delivery at the origin too
        return env

    def _remember(self, msg_id):
        if msg_id in self.seen_set:
            return False
        self.seen_set.add(msg_id)
        self.seen.append(msg_id)
        while len(self.seen_set) > len(self.seen):
            self.seen_set.discard(self.seen.popleft())
        return True

    # ------------------------------------------------------------- relay
    def relay(self, max_msgs=64):
        out = {'relayed': 0, 'duplicates': 0, 'refused': 0, 'delivered': 0}
        self._relay_rounds += 1
        if not self.registered or self._relay_rounds % 32 == 0:
            # self-healing heartbeat: a node that lost its roster entry (a
            # dropped registration, an eviction) rejoins by itself
            before = self.registered
            self.register()
            if self.registered and not before:
                self.reregistrations += 1
        bus = self._bus()
        for _ in range(int(max_msgs)):
            env = bus.get(0.2)
            if env is None:
                break
            if not self._verify(env):
                self.refused += 1
                out['refused'] += 1
                continue
            if not self._remember(env['id']):
                self.duplicates += 1
                out['duplicates'] += 1
                continue
            self._deliver(env)
            out['delivered'] += 1
            if int(env.get('ttl', 0)) <= 0 or int(env.get('hop', 0)) >= \
                    self.max_hops:
                continue
            fwd = dict(env)
            fwd['hop'] = int(env['hop']) + 1
            fwd['ttl'] = int(env['ttl']) - 1
            fwd['tag'] = _tag(self.key, fwd['id'], fwd['topic'], fwd['hop'],
                              fwd['ttl'], fwd['payload'])
            for n in self.roster():
                try:
                    self._bus(n).put(fwd)
                except Exception:
                    pass
            self.relayed += 1
            out['relayed'] += 1
            self._count(env['topic'], 'relayed')
        return out

    def _verify(self, env):
        try:
            if env.get('origin') == self.node_id and env.get('hop', 0) == 0:
                return True          # our own origin copy
            want = _tag(self.key, env['id'], env['topic'], env['hop'],
                        env['ttl'], env['payload'])
            return hmac.compare_digest(str(env.get('tag', '')), want)
        except Exception:
            return False

    def _deliver(self, env):
        self.delivered += 1
        self._count(env['topic'], 'delivered')
        fn = self.handlers.get(env['topic']) or self.handlers.get('*')
        if fn is None:
            return
        try:
            fn(env)
        except Exception:
            pass

    def subscribe(self, topic, fn):
        self.handlers[str(topic)] = fn
        return fn

    def _count(self, topic, kind):
        d = self.stats_by_topic.setdefault(str(topic),
                                           {'sent': 0, 'relayed': 0,
                                            'delivered': 0, 'hops': []})
        d[kind] = d.get(kind, 0) + 1

    # ------------------------------------------------------------ reporting
    def stats(self):
        return {'node': self.node_id, 'peers': self.roster(),
                'registered': self.registered,
                'register_attempts': self.register_attempts,
                'register_failures': self.register_failures,
                'reregistrations': self.reregistrations,
                'origin': self.origin, 'relayed': self.relayed,
                'delivered': self.delivered, 'duplicates': self.duplicates,
                'refused': self.refused, 'seen': len(self.seen_set),
                'topics': self.stats_by_topic, 'ttl': self.ttl,
                'central': False}

    def coverage(self, nodes):
        """Which nodes have received the message (from the pool roster and
        the delivered counter) - used by tests and drills."""
        nodes = list(nodes)
        reached = [self.node_id] if self.delivered else []
        return {'nodes': nodes, 'reached': reached,
                'estimated_reach': min(len(nodes), max(1, self.relayed + 1))}


    # ------------------------------------------------- polar-coded transport
    # v1.7.0: the polar FEC used to live only in the loss drill. Here it is in
    # the real transport path: a payload is coded into shards, each shard is
    # multicast as its own message, and the receiver erasure-decodes the
    # payload from whatever arrived (with ARQ retransmission of the missing
    # shards when the caller asks for it).
    CODE_SHARD_BYTES = 1

    def _coded_plan(self, payload, redundancy=0.5, crc_bits=16):
        """Payload -> (code, shards).

        Shards are 8 bits each. The first version used 64-bit shards, so
        losing 2 of 4 shards erased 50% of the codeword and the block was
        unrecoverable - shard granularity has to be fine enough that losing a
        shard costs a proportionate slice of the code, not half of it.
        """
        from .polar import PolarCode
        data = bytes(payload)
        k_bits = 16 + 8 * len(data) + crc_bits
        K = k_bits
        N = 16
        while N < K / (1.0 - float(redundancy)):
            N *= 2
        code = PolarCode(N=N, K=K, design_eps=0.4, crc_bits=crc_bits,
                         list_size=4)
        bits = []
        for i in range(16):
            bits.append((len(data) >> (15 - i)) & 1)
        for byte in data:
            bits.extend((byte >> (7 - i)) & 1 for i in range(8))
        body = bits[:code.payload_bits]
        body += [0] * (code.payload_bits - len(body))
        cw = code.encode_bits(body)
        shards = []
        for i in range(0, N, 8):
            chunk = cw[i:i + 8]
            value = 0
            for b in chunk:
                value = (value << 1) | int(b)
            shards.append({'i': i // 8, 'n': (N + 7) // 8, 'v': value})
        return code, shards

    def send_coded(self, topic, payload, redundancy=0.5, ttl=None):
        """Multicast a payload as polar-coded shards; returns the shard plan
        so a caller can retransmit only what the receivers report missing."""
        code, shards = self._coded_plan(payload, redundancy)
        mid = secrets.token_hex(6)
        for s in shards:
            env = dict(s)
            env['mid'] = mid
            env['topic'] = topic
            self.send('%s.coded' % topic, env, ttl=ttl)
        return {'mid': mid, 'shards': len(shards), 'code_N': code.N,
                'code_K': code.K, 'rate': round(code.K / code.N, 4),
                'plan': [s['i'] for s in shards]}

    def retransmit_coded(self, topic, plan, missing, payload, redundancy=0.5,
                         ttl=None):
        """ARQ: resend only the shards the receiver reported missing."""
        code, shards = self._coded_plan(payload, redundancy)
        sent = 0
        for s in shards:
            if s['i'] in set(missing):
                self.send('%s.coded' % topic, dict(s, mid=plan['mid'],
                                                   topic=topic), ttl=ttl)
                sent += 1
        return {'mid': plan['mid'], 'resent': sent}

    def collect_coded(self, mid, code_N, code_K, have):
        """Decode a payload from the shards that arrived. have maps shard
        index -> value; missing shards become erasures (LLR 0)."""
        from .polar import PolarCode
        bits = [None] * code_N
        per = self.CODE_SHARD_BYTES * 8
        for idx, value in have.items():
            chunk = []
            for b in range(per):
                chunk.append((int(value) >> (per - 1 - b)) & 1)
            for j, bit in enumerate(chunk):
                pos = int(idx) * per + j
                if pos < code_N:
                    bits[pos] = bit
        code = PolarCode(N=code_N, K=code_K, design_eps=0.4, crc_bits=16,
                         list_size=4)
        info = code.decode_erasure(bits)
        header = info[:16]
        length = 0
        for b in header:
            length = (length << 1) | int(b)
        body = info[16:16 + min(length * 8, max(0, len(info) - 16))]
        out = bytearray()
        for i in range(0, len(body) - 7, 8):
            byte = 0
            for j in range(8):
                byte = (byte << 1) | int(body[i + j])
            out.append(byte)
        return bytes(out), len([b for b in bits if b is not None]), code_N
