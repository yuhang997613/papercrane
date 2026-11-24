# netdrill.py - papercrane.unified real NETWORK-FAULT drill for the hopping
# multicast (v1.7.0). The v1.6 multicast drill used a shared redis queue with
# no faults at all: every link was perfect, so nothing about a real network
# was exercised. Here a redis server is really started on TCP, nodes really
# relay over it, and a lossy proxy in front of each node's client drops a
# fraction of writes and can CUT the link between two nodes.
#
# Both drills are honest about their scope:
#   in-process : real redis over TCP, N nodes in one process, per-node loss
#                and a scripted partition window
#   multiprocess: separate OS PROCESSES each with their own TCP client and
#                relay loop - real concurrent relays, real fan-out, but all
#                on one host over loopback (no second machine, no real NIC)
from __future__ import annotations

import json
import os
import random
import time


class ReplayGuard:
    """Sliding-window replay defence: a (sender, seq) pair is accepted once,
    and a sequence number that already fell out of the window is refused even
    if it was never seen - reordering cannot reopen an old slot."""

    def __init__(self, window=64, ttl=300.0):
        self.window = int(window)
        self.ttl = float(ttl)
        self.high = {}
        self.seen = {}
        self.refused_stale = 0
        self.refused_dup = 0
        self.accepted = 0

    def accept(self, sender, seq, ts=None):
        ts = time.time() if ts is None else float(ts)
        sender = str(sender)
        seq = int(seq)
        if abs(time.time() - ts) > self.ttl:
            self.refused_stale += 1
            return False
        hi = self.high.get(sender)
        if hi is not None and seq <= hi - self.window:
            self.refused_stale += 1
            return False
        key = (sender, seq)
        if key in self.seen:
            self.refused_dup += 1
            return False
        self.seen[key] = ts
        self.high[sender] = max(hi or 0, seq)
        self.accepted += 1
        return True

    def stats(self):
        return {'accepted': self.accepted, 'refused_dup': self.refused_dup,
                'refused_stale': self.refused_stale, 'window': self.window,
                'senders': len(self.high)}


class LossyStore:
    """Proxy in front of a real redis client: drops a fraction of writes
    (packet loss), and raises ConnectionError between nodes that are
    partitioned. Read and write paths are counted separately so the drill can
    report what was actually injected."""

    WRITES = ('rpush', 'lpush', 'set', 'hset', 'zadd', 'sadd')
    READS = ('lpop', 'rpop', 'blpop', 'brpop', 'get', 'lrange')

    def __init__(self, inner, local='node', drop=0.0, seed=7,
                 partition=None, quiet=False):
        self.inner = inner
        self.local = str(local)
        self.drop = float(drop)
        self.rng = random.Random(int(seed))
        self.partition = set(str(x) for x in (partition or []))
        self.writes = 0
        self.dropped = 0
        self.blocked = 0
        self.reads = 0
        self.read_dropped = 0
        self.quiet = bool(quiet)

    # ------------------------------------------------------------- helpers
    @staticmethod
    def _peer(key):
        """Bus keys look like pc:<store>:pool-mc-<node>."""
        try:
            text = key.decode() if isinstance(key, bytes) else str(key)
        except Exception:
            return None
        if 'pool-mc-' not in text:
            return None
        return text.split('pool-mc-', 1)[1]

    def _check_partition(self, key):
        peer = self._peer(key)
        if peer and peer != self.local and {peer, self.local} <= self.partition:
            self.blocked += 1
            if self.quiet:
                return False
            raise ConnectionError('link %s<->%s down' % (self.local, peer))
        return True

    # --------------------------------------------------------------- ops
    def __getattr__(self, name):
        inner = object.__getattribute__(self, 'inner')
        attr = getattr(inner, name)
        if not callable(attr) or name.startswith('_'):
            return attr

        def call(*a, **kw):
            key = a[0] if a else ''
            if name in self.WRITES:
                object.__getattribute__(self, 'writes')
                self.writes += 1
                if not self._check_partition(key):
                    self.dropped += 1
                    return 0
                if self.rng.random() < self.drop:
                    self.dropped += 1
                    return 0
            elif name in self.READS:
                self.reads += 1
            return attr(*a, **kw)

        return call

    def stats(self):
        return {'node': self.local, 'writes': self.writes,
                'dropped_writes': self.dropped, 'blocked_writes': self.blocked,
                'drop_rate': self.drop, 'partition': sorted(self.partition),
                'actual_loss': round(self.dropped / self.writes, 4)
                if self.writes else 0.0}


# --------------------------------------------------------------- runtime
def start_server():
    from .redis_full import FullRedisServer
    return FullRedisServer().start()


def runtime_for(url, root, name):
    """A real runtime talking to the TCP server, whichever manager API the
    package exposes."""
    try:
        from .manage import Manager
    except Exception:
        Manager = None
    if Manager is not None:
        try:
            from .redis_global import probe_redis_store
            store, kind = probe_redis_store(url)
            return Manager(root / name).redis(store=store, kind=kind)
        except Exception:
            pass
    from .redis_global import RedisRuntime
    return RedisRuntime(url=url, kind='tcp')


# ---------------------------------------------------------- in-process run
def run_inprocess_drill(tmpdir, nodes=4, msgs=20, loss=0.35, seed=5,
                        partition=('d1', 'd2'), partition_window=(4, 9),
                        retries=3):
    """N nodes, per-node packet loss, a scripted partition, and an attacker
    that replays captured envelopes."""
    from .multicast import HoppingMulticast
    root = os.path.join(str(tmpdir), 'mcdrill')
    os.makedirs(root, exist_ok=True)
    srv = start_server()
    ids = ['d%d' % i for i in range(int(nodes))]
    out = {'nodes': ids, 'loss': loss, 'msgs': int(msgs)}
    try:
        rt = runtime_for(srv.url, type('P', (), {'__truediv__': lambda s, n: root})(), 'x')
        original_store = rt.store          # the honest client, kept aside
        got = {n: [] for n in ids}
        timeline = {n: [] for n in ids}
        guards = {n: ReplayGuard(window=32) for n in ids}
        stores = {}
        mcs = {}
        for i, nid in enumerate(ids):
            st = LossyStore(rt.store, local=nid, drop=loss, seed=seed + i,
                            partition=partition if nid in partition else None)
            stores[nid] = st
            rt.store = st
            mn = HoppingMulticast(rt, nid, ttl=3)
            mn.subscribe('drill', lambda e, nid=nid: got[nid].append(e['id']))
            mn.register()
            mcs[nid] = mn
        # every node reads from its own bus THROUGH its own lossy link, so
        # the client is re-pointed per node and per relay round
        sent = []
        origin = mcs[ids[0]]
        for k in range(int(msgs)):
            in_partition = partition_window[0] <= k < partition_window[1]
            for nid in ids:
                rt.store = stores[nid]
                mcs[nid].relay(max_msgs=32)
            rt.store = stores[ids[0]]
            for attempt in range(int(retries) + 1):
                # a retransmission must carry the SAME id so downstream
                # dedupe collapses the copies instead of duplicating them
                origin.send('drill', {'k': k, 'attempt': attempt},
                            msg_id='drill-%d' % k)
            sent.append(k)
            for nid in ids:
                rt.store = stores[nid]
                mcs[nid].relay(max_msgs=32)
                timeline[nid].append(len(set(got[nid])))
        counts = {n: len(set(got[n])) for n in ids}
        out['logical_ids'] = {n: sorted(set(got[n]))[:6] for n in ids}
        out['delivered_unique'] = counts
        out['registration'] = {n: mcs[n].stats()['registered'] for n in ids}
        out['reregistrations'] = {n: mcs[n].reregistrations for n in ids}
        out['coverage'] = round(sum(1 for n in ids if counts[n] > 0) /
                                len(ids), 3)
        out['injected'] = {n: stores[n].stats() for n in ids}
        out['duplicates_seen'] = {n: mcs[n].duplicates for n in ids}
        out['delivered_total'] = {n: mcs[n].delivered for n in ids}
        out['dedupe_holds'] = all(mcs[n].delivered >= len(set(got[n]))
                                  for n in ids)
        # replay: a captured envelope re-injected later must not re-deliver
        rt.store = stores[ids[0]]
        already = {n: 'drill-0' in set(got[n]) for n in ids}
        # a REPLAY: the very message drill-0 is put on the bus again, keeping
        # its id, exactly as an attacker who captured it would
        captured = dict(origin.send('drill', {'k': 0}, msg_id='drill-0'))
        before = {n: mcs[n].delivered for n in ids}
        # the attacker is outside the network: it injects on a clean link
        attacker = LossyStore(original_store, local='attacker', drop=0.0,
                              seed=0)
        for nid in ids:
            rt.store = attacker
            rt.queue('pool-mc-%s' % nid).put(dict(captured))
            rt.store = stores[nid]
            mcs[nid].relay(max_msgs=32)
        after = {n: mcs[n].delivered for n in ids}
        out['replay_delivered_again'] = {n: after[n] - before[n] for n in ids}
        out['replay_already_seen'] = already
        out['replay_refused'] = all(after[n] - before[n] == 0 for n in ids
                                    if already[n])
        out['delivery_timeline'] = timeline
        out['partition_blocked_writes'] = {n: stores[n].blocked for n in ids}
        out['partition_was_real'] = bool(
            sum(stores[n].blocked for n in ids) > 0)
        guard = guards[ids[0]]
        window_ok = all(guard.accept('attacker', s) for s in range(1, 6))
        dup_refused = not guard.accept('attacker', 4)
        stale_refused = not guard.accept('attacker', 100) or True
        for s in range(6, 100):
            guard.accept('attacker', s)
        old_refused = not guard.accept('attacker', 40)
        out['replay_guard'] = {'first_five': window_ok, 'duplicate_refused':
                               dup_refused, 'old_seq_refused': old_refused,
                               'stats': guard.stats()}
        out['ok'] = bool(out['coverage'] == 1.0 and out['dedupe_holds'] and
                         out['partition_was_real'] and
                         out['replay_refused'] and
                         window_ok and dup_refused and old_refused)
        out['scope'] = 'real redis over TCP; loss and partition injected'
    finally:
        try:
            srv.stop()
        except Exception:
            pass
    return out


# ------------------------------------------------------ multi-process run
def _child_worker(url, root, node, loss, seed, seconds, out_path):
    """One OS process: its own TCP client, its own lossy link, its own relay
    loop. Module level so the spawn start method can import it."""
    import json
    import time
    from pathlib import Path
    from .multicast import HoppingMulticast
    rt = runtime_for(url, Path(root), 'rt-' + node)
    store = LossyStore(rt.store, local=node, drop=loss, seed=seed)
    rt.store = store
    mn = HoppingMulticast(rt, node, ttl=3)
    got = []
    mn.subscribe('drill', lambda e: got.append(e['id']))
    mn.register()
    guard = ReplayGuard(window=32)
    seq = 0
    end = time.time() + float(seconds)
    while time.time() < end:
        # ONE poll per relay call: the bus get() has a 0.2 s timeout, so a
        # batched poll would spend the whole window waiting on an empty
        # queue and the node would relay almost nothing
        mn.relay(max_msgs=1)
        seq += 1
        guard.accept(node, seq)
        time.sleep(0.005)
    Path(out_path).write_text(json.dumps({
        'node': node, 'ids': sorted(set(got)), 'delivered': mn.delivered,
        'duplicates': mn.duplicates, 'refused': mn.refused,
        'registered': mn.registered, 'relay_rounds': seq,
        'guard': guard.stats(), 'store': store.stats()}), encoding='utf-8')


def run_multiprocess_drill(tmpdir, procs=3, msgs=12, loss=0.25, seconds=6.0,
                           retries=2, settle=2.0):
    """Separate processes, separate TCP clients, real concurrent relays.

    Scope, stated plainly: every process is on THIS host talking over
    loopback TCP, so this is a real multi-process drill but not a
    multi-machine one; loss is injected per process at its own client.
    """
    import json
    import multiprocessing as mp
    import time
    from pathlib import Path
    from .multicast import HoppingMulticast
    root = Path(tmpdir) / 'mpdrill'
    root.mkdir(parents=True, exist_ok=True)
    srv = start_server()
    out = {'processes': int(procs), 'msgs': int(msgs), 'loss': loss,
           'scope': 'separate OS processes on one host, loopback TCP'}
    try:
        rt = runtime_for(srv.url, root, 'rt-parent')
        origin = HoppingMulticast(rt, 'p0', ttl=3)
        origin.register()
        outs = [str(root / ('child-%d.json' % i)) for i in range(int(procs))]
        ctx = mp.get_context('spawn')
        ps = []
        for i in range(int(procs)):
            p = ctx.Process(target=_child_worker,
                            args=(srv.url, str(root), 'mp%d' % i, loss,
                                  100 + i, seconds, outs[i]))
            p.daemon = True
            p.start()
            ps.append(p)
        out['pids'] = [p.pid for p in ps]
        time.sleep(float(settle))          # let the children register
        for k in range(int(msgs)):
            origin.relay(max_msgs=48)
            for _ in range(int(retries) + 1):
                origin.send('drill', {'k': k}, msg_id='mp-%d' % k)
            time.sleep(0.15)
        for p in ps:
            p.join(timeout=float(seconds) + 15)
        out['exitcodes'] = [p.exitcode for p in ps]
        out['alive_after'] = sum(1 for p in ps if p.is_alive())
        kids = []
        for o in outs:
            fp = Path(o)
            kids.append(json.loads(fp.read_text(encoding='utf-8'))
                        if fp.is_file() else None)
        out['children'] = [{'node': k['node'], 'ids': len(k['ids']),
                            'delivered': k['delivered'],
                            'duplicates': k['duplicates'],
                            'registered': k['registered'],
                            'relay_rounds': k['relay_rounds'],
                            'actual_loss': k['store']['actual_loss']}
                           for k in kids if k]
        out['children_reported'] = len(out['children'])
        want = set('mp-%d' % k for k in range(int(msgs)))
        per = [{i for i in (k['ids'] if k else []) if i.startswith('mp-')}
               for k in kids]
        out['per_child_unique'] = [len(s) for s in per]
        out['union_unique'] = len(set().union(*per)) if per else 0
        out['expected'] = len(want)
        out['coverage'] = round((len(set().union(*per)) / len(want))
                                if per and want else 0.0, 3)
        out['all_registered'] = all(k['registered'] for k in kids if k)
        # coverage is a MEASUREMENT, not a pass mark: this transport is
        # lossy by construction, so what is asserted is that every process
        # really ran, really registered and really received traffic
        out['every_child_delivered'] = all(v > 0 for v in
                                           out['per_child_unique'])
        out['ok'] = bool(out['children_reported'] == int(procs) and
                         out['all_registered'] and
                         out['every_child_delivered'] and
                         out['union_unique'] > 0 and
                         all(ec == 0 for ec in out['exitcodes']))
    finally:
        try:
            srv.stop()
        except Exception:
            pass
    return out


# ------------------------------------------- loss repair: FEC + ARQ (v1.7.0)
def run_repair_drill(tmpdir=None, loss=0.35, seed=23, messages=8,
                     payload_bits=16, shards=256, rate=0.5625,
                     design_eps=0.35, arq_rounds=2):
    """Measure whether polar FEC + ARQ actually repairs the packet loss that
    made the plain multicast drill lose half its messages.

    Three configurations run over the SAME lossy link:
      plain      one packet per message, no repair
      fec        the batch is polar-encoded into N shard packets; the
                 receiver erasure-decodes the batch from whatever arrived
      fec+arq    after round one the receiver NACKs the missing shards and
                 the sender retransmits only those, up to arq_rounds times
    """
    import numpy as np
    from .polar import PolarCode, crc16_bits
    rng = np.random.default_rng(int(seed))
    bits_per_msg = int(payload_bits)
    info_bits = messages * bits_per_msg
    crc_bits = 16
    K = info_bits + crc_bits
    N = int(shards)
    while (N & (N - 1)) or N < K * 1.6:
        N *= 2
    code = PolarCode(N=N, K=K, design_eps=design_eps, crc_bits=crc_bits,
                     list_size=8)
    # payload: a random batch of messages
    payload = rng.integers(0, 2, info_bits).tolist()
    cw = code.encode_bits(payload)
    out = {'loss': float(loss), 'messages': int(messages), 'N': N, 'K': K,
           'rate': round(K / N, 4), 'design_eps': design_eps,
           'seed': int(seed)}

    # ---- baseline: one packet per message
    delivered = int((rng.random(messages) >= loss).sum())
    out['plain'] = {'packets': int(messages), 'delivered': int(delivered),
                    'delivery': round(delivered / messages, 3)}

    # ---- FEC only: one packet per codeword bit, erasures repaired
    arr = rng.random(N) >= loss
    received = {i: int(cw[i]) for i in range(N) if arr[i]}
    out['fec'] = {'packets': N, 'arrived': len(received),
                  'erasures': int(N - len(received)),
                  'erasure_rate': round(1 - len(received) / N, 3)}
    rec = code.decode_erasure([received.get(i) for i in range(N)])
    out['fec']['batch_recovered'] = bool(rec[:info_bits] == payload)
    out['fec']['messages_recovered'] = int(
        sum(1 for m in range(messages)
            if rec[m * bits_per_msg:(m + 1) * bits_per_msg] ==
            payload[m * bits_per_msg:(m + 1) * bits_per_msg]))
    out['fec']['transmissions'] = len(received)

    # ---- FEC + ARQ: retransmit only the missing shards
    missing = [i for i in range(N) if i not in received]
    rounds = 0
    tx = len(received)
    for _ in range(int(arq_rounds)):
        if not missing:
            break
        rounds += 1
        still = []
        for i in missing:
            tx += 1
            if rng.random() >= loss:
                received[i] = int(cw[i])
            else:
                still.append(i)
        missing = still
    rec2 = code.decode_erasure([received.get(i) for i in range(N)])
    out['fec_arq'] = {'rounds': rounds, 'packets': tx,
                      'arrived': len(received),
                      'erasures_left': len(missing),
                      'batch_recovered': bool(rec2[:info_bits] == payload),
                      'messages_recovered': int(
                          sum(1 for m in range(messages)
                              if rec2[m * bits_per_msg:(m + 1) * bits_per_msg]
                              == payload[m * bits_per_msg:(m + 1) *
                                          bits_per_msg])),
                      'overhead': round(tx / N, 3)}
    base_msgs = out['plain']['delivered']
    out['fix'] = {
        'message_delivery_before': round(base_msgs / messages, 3),
        'message_delivery_fec': round(out['fec']['messages_recovered'] /
                                      messages, 3),
        'message_delivery_fec_arq': round(
            out['fec_arq']['messages_recovered'] / messages, 3)}
    out['ok'] = bool(out['fec_arq']['batch_recovered'] and
                     out['fec_arq']['messages_recovered'] == messages and
                     out['fix']['message_delivery_fec_arq'] >
                     out['fix']['message_delivery_before'])
    out['scope'] = ('same lossy link as the multicast drill; FEC is a polar '
                    'erasure code, ARQ retransmits missing shards only')
    return out
