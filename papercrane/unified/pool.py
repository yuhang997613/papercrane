# pool.py - papercrane.unified global compute pooling + tunnel/QIS
# coordinated scheduling (v1.2.0).
#
# Sections 5.1-5.4 of the architecture note land here:
#
#   5.1 no-central-scheduler: every node keeps a local resource view,
#       gossips it over the durable bus (global redis) and merges peers by
#       logical clock; Kuramoto phase coordination gives an order
#       parameter for how synchronised the pool is. No master node: any
#       node may merge any view (last-writer-wins per unit).
#   5.2 tunnel load balancing: per-PCU telemetry (tunnel current, barrier
#       loss, latency, crosstalk, temperature, load) drives hotspot
#       detection and a migration plan that moves load through the
#       quietest tunnel links while honouring crosstalk/temperature caps.
#   5.3 MoE sparse activation: experts = PCU clusters x QIS tunnel
#       channels; a Wave-MoE gate activates only the top-k experts a task
#       needs, every other unit has its tunnel barrier switched OFF
#       (static power eliminated) and is reported as sleeping.
#   5.4 dual-domain pooling: quantum coherence, classic PCU, eMRAM
#       storage-compute and QIS interconnect bandwidth live in ONE pool
#       with a single all-or-nothing allocate()/release().
#
# Honesty note: telemetry comes from an injectable provider. The built-in
# ParametricTelemetry is a parameterised model (simulation / tests /
# what-if planning); real hardware values plug in by passing
# telemetry=<object with sample(unit)->dict>. The quantum domain takes its
# coherence signal from the real quantum ledger entropy, the classic
# domain allocates through the real weave_summer_os PCUScheduler, and the
# QIS domain reads the real qis_rtl artifacts when present.
from __future__ import annotations

import json
import math
import time
from pathlib import Path

DOMAINS = ('quantum', 'pcu', 'emram', 'qis')


class PoolError(Exception):
    """Allocation or pool protocol violation."""


class ParametricTelemetry:
    """Parameterised telemetry model (injectable; NOT hardware truth)."""

    def __init__(self, seed=7):
        self._bias = {}
        self.seed = int(seed)

    def _b(self, uid):
        if uid not in self._bias:
            h = abs(hash((self.seed, uid))) % 10000
            self._bias[uid] = h / 10000.0
        return self._bias[uid]

    def sample(self, unit):
        b = self._b(unit.uid)
        load = max(0.0, min(1.0, float(unit.load) /
                             max(1e-9, unit.capacity)))
        return {'tunnel_current_ua': round(12.0 + 40.0 * load + 6.0 * b, 3),
                'barrier_loss': round(0.10 + 0.55 * load + 0.12 * b, 4),
                'latency_us': round(0.06 + 0.9 * load + 0.10 * b, 4),
                'crosstalk': round(0.02 + 0.30 * load * (0.6 + 0.8 * b), 4),
                'temp_c': round(31.0 + 26.0 * load + 3.0 * b, 2)}


class ComputeUnit:
    def __init__(self, uid, domain, capacity, cluster=None,
                 idle_power_w=0.4, active=False):
        self.uid = str(uid)
        self.domain = str(domain)
        self.capacity = float(capacity)
        self.cluster = cluster
        self.idle_power_w = float(idle_power_w)
        self.load = 0.0
        self.active = bool(active)
        self.barrier_on = bool(active)
        self.tunnel_current_ua = 0.0
        self.barrier_loss = 0.0
        self.latency_us = 0.0
        self.crosstalk = 0.0
        self.temp_c = 30.0
        self.epoch = 0
        self.owner = None
        self.power_w = 0.0

    @property
    def free(self):
        return max(0.0, self.capacity - self.load)

    @property
    def utilization(self):
        return self.load / self.capacity if self.capacity else 0.0

    def to_dict(self):
        return {'uid': self.uid, 'domain': self.domain,
                'capacity': self.capacity, 'load': round(self.load, 3),
                'cluster': self.cluster, 'active': self.active,
                'barrier_on': self.barrier_on,
                'tunnel_current_ua': self.tunnel_current_ua,
                'barrier_loss': self.barrier_loss,
                'latency_us': self.latency_us,
                'crosstalk': self.crosstalk, 'temp_c': self.temp_c,
                'epoch': self.epoch, 'owner': self.owner,
                'power_w': self.power_w}

    def merge(self, other):
        if int(other.get('epoch') or 0) >= self.epoch:
            for k in ('load', 'tunnel_current_ua', 'barrier_loss',
                      'latency_us', 'crosstalk', 'temp_c', 'active',
                      'barrier_on', 'owner'):
                if k in other:
                    setattr(self, k, other[k])
            self.epoch = int(other.get('epoch') or 0)
            return True
        return False


class TunnelLink:
    def __init__(self, src, dst, bandwidth, crosstalk=0.0, loss_db=0.0):
        self.src, self.dst = str(src), str(dst)
        self.bandwidth = float(bandwidth)
        self.crosstalk = float(crosstalk)
        self.loss_db = float(loss_db)
        self.active = True
        self.used = 0.0

    @property
    def free(self):
        return max(0.0, self.bandwidth - self.used)

    def to_dict(self):
        return {'src': self.src, 'dst': self.dst,
                'bandwidth': self.bandwidth, 'used': round(self.used, 3),
                'crosstalk': self.crosstalk, 'loss_db': self.loss_db,
                'active': self.active}


class QisRtlProfile:
    """Inventory derived from the real qis_rtl artifacts."""

    FILES = ('qis_barrier.v', 'qis_hybrid_top.v', 'qis_pcu.v',
             'qis_alu.v', 'rtl_prog.mem')

    def __init__(self, root=None):
        self.root = Path(root) if root else (
            Path(__file__).resolve().parents[2] / 'qis_rtl')
        self.present = []
        self.channels = 0
        self.barrier_levels = 0
        self.program_lines = 0
        for name in self.FILES:
            p = self.root / name
            if not p.is_file():
                continue
            self.present.append(name)
            try:
                txt = p.read_text(encoding='utf-8', errors='replace')
            except Exception:
                continue
            if name == 'rtl_prog.mem':
                self.program_lines = len([x for x in txt.splitlines()
                                          if x.strip()])
            if name == 'qis_barrier.v':
                import re
                m = re.findall(r'BARRIER_[A-Za-z0-9_]+', txt)
                self.barrier_levels = max(self.barrier_levels, len(set(m)))
        self.channels = max(1, min(64, self.program_lines or 8))

    def to_dict(self):
        return {'root': str(self.root), 'present': self.present,
                'channels': self.channels,
                'barrier_levels': self.barrier_levels,
                'program_lines': self.program_lines}


class GlobalPool:
    """One pool over quantum + PCU + eMRAM + QIS resources."""

    VIEW_QUEUE = 'pool-views'

    def __init__(self, manager=None, node_id=None, pcu_total=64,
                 pcu_cluster=8, qubits=16, emram_gb=64.0, qis_channels=8,
                 telemetry=None, seed=7, crosstalk_cap=0.45,
                 temp_cap=78.0, rtl_root=None):
        self.mgr = manager
        self.node_id = str(node_id or ('pool-' + str(
            int(time.time() * 1000) % 100000)))
        self.clock = 0
        self.units = {}
        self.links = {}
        self.peers = {}
        self.crosstalk_cap = float(crosstalk_cap)
        self.temp_cap = float(temp_cap)
        self.telemetry = telemetry or ParametricTelemetry(seed=seed)
        self.migrations = []
        self._last_pull = {'agree': 0, 'total': 0}
        self.ledger_rows = 0
        self.allocations = {}
        self._alloc_seq = 0
        self.qis = QisRtlProfile(rtl_root)
        qis_channels = int(qis_channels or self.qis.channels)
        self.sched = None
        try:
            from weave_summer_os.kernel.scheduler import PCUScheduler
            self.sched = PCUScheduler(pcu_total=int(pcu_total))
        except Exception:
            from .agentsched import MiniPcu
            self.sched = MiniPcu(pcu_total=int(pcu_total))
        self.kuramoto = None
        try:
            from weave_summer_os.kernel.scheduler import (
                KuramotoMetaScheduler)
            self.kuramoto = KuramotoMetaScheduler(
                num_zones=max(2, int(pcu_total) // max(1, int(pcu_cluster))))
        except Exception:
            self.kuramoto = None
        clusters = max(1, int(pcu_total) // max(1, int(pcu_cluster)))
        for c in range(clusters):
            uid = 'pcu-c%d' % c
            self.units[uid] = ComputeUnit(uid, 'pcu', float(pcu_cluster),
                                          cluster='C%d' % c,
                                          idle_power_w=0.5)
        for q in range(int(qubits)):
            uid = 'q-%d' % q
            self.units[uid] = ComputeUnit(uid, 'quantum', 1.0,
                                          cluster='QD', idle_power_w=0.15)
        for b in range(max(1, int(emram_gb) // 16)):
            uid = 'e-%d' % b
            self.units[uid] = ComputeUnit(uid, 'emram', 16.0,
                                          cluster='EB', idle_power_w=0.08)
        for ch in range(qis_channels):
            uid = 't-%d' % ch
            self.units[uid] = ComputeUnit(uid, 'qis', 12.5,
                                          cluster='TCH', idle_power_w=0.03)
        for c in range(clusters):
            for ch in range(qis_channels):
                link = TunnelLink('pcu-c%d' % c, 't-%d' % ch, 12.5,
                                  crosstalk=round(
                                      0.03 + 0.01 * ((c + ch) % 4), 4),
                                  loss_db=round(
                                      0.2 + 0.05 * ((c * ch) % 5), 3))
                self.links[(link.src, link.dst)] = link
        # inter-cluster migration fabric: a hot cluster shifts load to a
        # cold one over the quietest PCU<->PCU tunnel
        for i in range(clusters):
            for j in range(clusters):
                if i >= j:
                    continue
                link = TunnelLink('pcu-c%d' % i, 'pcu-c%d' % j, 8.0,
                                  crosstalk=round(
                                      0.05 + 0.02 * ((i + j) % 3), 4),
                                  loss_db=round(
                                      0.3 + 0.1 * ((i * j) % 3), 3))
                self.links[(link.src, link.dst)] = link
        self.sample_telemetry()

    def _bump(self):
        self.clock += 1
        return self.clock

    def units_of(self, domain):
        return [u for u in self.units.values() if u.domain == domain]

    def experts(self):
        out = []
        for c in sorted(u.uid for u in self.units_of('pcu')):
            for ch in sorted(u.uid for u in self.units_of('qis')):
                out.append({'expert': '%s|%s' % (c, ch), 'pcu': c,
                            'qis': ch})
        return out

    def sample_telemetry(self):
        for u in self.units.values():
            if not u.active:
                u.tunnel_current_ua = 0.0
                u.barrier_loss = 1.0
                u.latency_us = 0.0
                u.crosstalk = 0.0
                u.temp_c = round(28.0 + 0.5 * u.utilization, 2)
                u.power_w = 0.0
                continue
            s = self.telemetry.sample(u)
            u.tunnel_current_ua = s.get('tunnel_current_ua', 0.0)
            u.barrier_loss = s.get('barrier_loss', 0.0)
            u.latency_us = s.get('latency_us', 0.0)
            u.crosstalk = s.get('crosstalk', 0.0)
            u.temp_c = s.get('temp_c', 30.0)
            u.power_w = round(u.idle_power_w + 0.9 * u.utilization, 3)
        return {u.uid: u.to_dict() for u in self.units.values()}

    # ------------------------------------------------- 5.1 view/consensus
    def view(self):
        return {'node_id': self.node_id, 'clock': self.clock,
                'ts': time.time(),
                'units': {u.uid: u.to_dict() for u in self.units.values()},
                'links': {('%s->%s' % k): v.to_dict()
                          for k, v in self.links.items()}}

    def _roster_key(self):
        return self.mgr.redis().prefix + 'pc:pool-roster'

    def roster(self):
        """Registered pool nodes (shared roster in the global redis)."""
        try:
            raw = self.mgr.redis().store.lrange(self._roster_key(), 0, -1)
        except Exception:
            return []
        out = set()
        for x in raw or []:
            out.add(x.decode('utf-8') if isinstance(x, bytes) else str(x))
        return sorted(out)

    def register(self):
        """Join the pool roster (idempotent, no master)."""
        if self.mgr is None:
            return []
        try:
            if self.node_id not in self.roster():
                self.mgr.redis().store.rpush(self._roster_key(),
                                             self.node_id)
        except Exception:
            pass
        return self.roster()

    def publish_view(self, bus=None):
        """Fan the local view out to every registered peer queue. Only
        when nobody else is registered yet does the view go to the shared
        discovery queue (late joiners), where a node never consumes its
        own copy (it relays it instead). No master: any node publishes."""
        self._bump()
        payload = self.view()
        sent = 0
        try:
            if bus is not None:
                bus.put(payload)
                sent = 1
            else:
                peers = [x for x in self.register() if x != self.node_id]
                for peer in peers:
                    self._peer_bus(peer).put(payload)
                    sent += 1
                if not peers:
                    self._bus().put(payload)
                    sent = 1
            self.ledger('publish_view', detail={'units':
                                                len(payload['units']),
                                                'sent': sent})
            return payload
        except Exception as e:
            self.ledger('publish_view', status='ERROR',
                        detail={'error': str(e)[:80]})
            return None

    def _peer_bus(self, peer):
        return self.mgr.redis().queue('%s-%s' % (self.VIEW_QUEUE, peer))

    def pull_views(self, bus=None, timeout=0.5, max_messages=16):
        """Merge every view available to this node: its own fan-out queue
        first, then the discovery queue."""
        merged = 0
        seen = 0
        agree = 0
        total = 0
        if bus is not None:
            buses = [bus]
        else:
            buses = [self._peer_bus(self.node_id), self._bus()]
        for b in buses:
            for _ in range(int(max_messages)):
                try:
                    msg = b.get(timeout if b is buses[0] else 0.05)
                except Exception:
                    msg = None
                if msg is None:
                    break
                seen += 1
                node = str(msg.get('node_id'))
                if node == self.node_id:
                    # never swallow our own view from the shared discovery
                    # queue: relay it once so late joiners still see it
                    if not msg.get('_relay') and bus is None:
                        msg = dict(msg)
                        msg['_relay'] = True
                        try:
                            b.put(msg)
                        except Exception:
                            pass
                    continue
                self.peers[node] = {'clock': msg.get('clock'),
                                    'ts': msg.get('ts'),
                                    'units': len(msg.get('units') or {})}
                for uid, rec in (msg.get('units') or {}).items():
                    u = self.units.get(uid)
                    if u is None:
                        u = ComputeUnit(uid, rec.get('domain', 'pcu'),
                                        rec.get('capacity', 1.0),
                                        cluster=rec.get('cluster'))
                        self.units[uid] = u
                        merged += 1
                    total += 1
                    if int(rec.get('epoch') or 0) == u.epoch:
                        agree += 1
                    if u.merge(rec):
                        merged += 1
        self._last_pull = {'agree': agree, 'total': total}
        return {'merged': merged, 'peers': len(self.peers), 'seen': seen,
                'agreement': (round(agree / total, 4) if total else None),
                'divergence': self.divergence()}

    def divergence(self):
        """1 - agreement between this node's records and the newest peer
        records it has merged (0.0 when nothing has been merged yet)."""
        total = int(self._last_pull.get('total') or 0)
        if total <= 0:
            return 0.0
        agree = int(self._last_pull.get('agree') or 0)
        return round(max(0.0, 1.0 - agree / total), 4)

    def order_parameter(self):
        if self.kuramoto is not None:
            fn = getattr(self.kuramoto, '_order_parameter', None)
            if callable(fn):
                try:
                    r, _psi = fn()
                    return round(float(r), 4)
                except Exception:
                    pass
        active = [u for u in self.units.values() if u.active]
        if not active:
            return 0.0
        sx = sum(math.cos(2 * math.pi * u.utilization) for u in active)
        sy = sum(math.sin(2 * math.pi * u.utilization) for u in active)
        return round(math.hypot(sx, sy) / len(active), 4)

    def sync(self, rounds=2, timeout=0.3):
        """Gossip convergence helper: publish + pull for N rounds. A node
        that just learned a peer fans the view out to it on the next
        round, so two nodes converge in two rounds (no master involved)."""
        hist = []
        for _ in range(max(1, int(rounds))):
            self.publish_view()
            hist.append(self.pull_views(timeout=timeout))
        return {'rounds': len(hist), 'history': hist,
                'peers': sorted(self.peers), 'peer_count': len(self.peers),
                'divergence': self.divergence(),
                'agreement': (round(1.0 - self.divergence(), 4)
                              if self._last_pull.get('total') else None)}

    def consensus_state(self):
        return {'node': self.node_id, 'clock': self.clock,
                'peers': sorted(self.peers), 'peer_count': len(self.peers),
                'divergence': self.divergence(),
                'order_parameter': self.order_parameter(),
                'central': False}

    # ------------------------------------------------ 5.3 MoE activation
    def score_expert(self, pcu_uid, qis_uid, task=None):
        p = self.units[pcu_uid]
        t = self.units[qis_uid]
        link = self.links.get((pcu_uid, qis_uid))
        cap = p.free / max(1e-9, p.capacity)
        head = max(0.0, (self.temp_cap - t.temp_c) / self.temp_cap)
        quiet = max(0.0, 1.0 - (t.crosstalk + (link.crosstalk if link
                                               else 0.0))
                               / max(1e-9, self.crosstalk_cap))
        loss = max(0.0, 1.0 - (t.barrier_loss if t.active else 0.0))
        base = 0.40 * cap + 0.25 * quiet + 0.20 * head + 0.15 * loss
        hint = 0.0
        if task is not None:
            try:
                from .neuro import neuro_route
                r = neuro_route('lib', 'pool:%s' % task, 'dispatch')
                hint = 0.05 if r.get('used') else 0.0
            except Exception:
                hint = 0.0
        return round(base + hint, 4)

    def gate(self, task, k=2):
        scored = [(self.score_expert(e['pcu'], e['qis'], task), e)
                  for e in self.experts()]
        scored.sort(key=lambda x: (-x[0], x[1]['expert']))
        k = max(1, min(int(k), len(scored)))
        awake = [dict(e, score=s) for s, e in scored[:k]]
        asleep = [dict(e, score=s) for s, e in scored[k:]]
        awakened, slept = [], []
        for e in awake:
            for uid in (e['pcu'], e['qis']):
                u = self.units[uid]
                if not u.active:
                    u.active = True
                    u.barrier_on = True
                    u.epoch = self._bump()
                    awakened.append(uid)
        for e in asleep:
            for uid in (e['pcu'], e['qis']):
                u = self.units[uid]
                if u.active and u.load <= 0.0:
                    u.active = False
                    u.barrier_on = False
                    u.epoch = self._bump()
                    slept.append(uid)
        self.sample_telemetry()
        static_saved = round(sum(self.units[uid].idle_power_w
                                 for uid in slept), 3)
        self.ledger('gate', detail={'task': str(task), 'k': k,
                                    'awake': len(awake),
                                    'asleep': len(asleep),
                                    'static_saved_w': static_saved})
        return {'task': str(task), 'k': k, 'experts': awake,
                'sleeping': len(asleep), 'awakened': awakened,
                'slept': slept, 'static_saved_w': static_saved,
                'activation_ratio': round(len(awake) /
                                          max(1, len(scored)), 4)}

    def activation_stats(self):
        tot = len(self.units)
        act = sum(1 for u in self.units.values() if u.active)
        pwr = round(sum(u.power_w for u in self.units.values()), 3)
        idle_all = round(sum(u.idle_power_w for u in self.units.values()),
                         3)
        return {'units': tot, 'active': act, 'sleeping': tot - act,
                'activation_ratio': round(act / tot, 4) if tot else 0.0,
                'power_w': pwr, 'all_active_power_w': idle_all,
                'static_saved_w': round(idle_all - pwr, 3)}

    # --------------------------------------------- 5.2 tunnel balancing
    def hotspots(self, load_ratio=0.8, crosstalk=None, temp=None):
        xt = self.crosstalk_cap if crosstalk is None else float(crosstalk)
        tc = self.temp_cap if temp is None else float(temp)
        out = []
        for u in self.units.values():
            if not u.active:
                continue
            if (u.utilization >= load_ratio or u.crosstalk >= xt or
                    u.temp_c >= tc):
                out.append({'uid': u.uid, 'domain': u.domain,
                            'utilization': round(u.utilization, 3),
                            'crosstalk': u.crosstalk, 'temp_c': u.temp_c,
                            'load': round(u.load, 3)})
        return sorted(out, key=lambda x: -x['utilization'])

    def _best_tunnel(self, a_uid, b_uid):
        cands = [l for l in (self.links.get((a_uid, b_uid)),
                             self.links.get((b_uid, a_uid)))
                 if l is not None and l.active]
        if not cands:
            return None
        return min(cands, key=lambda l: (l.crosstalk, l.loss_db))

    def rebalance(self, load_ratio=0.8, max_moves=8, apply=True):
        self.sample_telemetry()
        before = len(self.hotspots(load_ratio=load_ratio))
        plan = []
        moved = 0.0
        for hot in self.hotspots(load_ratio=load_ratio):
            if len(plan) >= max_moves:
                break
            src = self.units[hot['uid']]
            if src.domain != 'pcu' or src.load <= 0:
                continue
            # aim clearly BELOW the threshold (5% margin) so the source
            # is really no longer a hotspot after the migration
            target = max(0.0, (float(load_ratio) - 0.05)) * src.capacity
            amount = max(0.0, src.load - target)
            if amount <= 0:
                amount = src.load * 0.25
            targets = []
            for t in self.units_of('pcu'):
                if t.uid == src.uid:
                    continue
                # sleeping units are valid targets: waking a cold expert is
                # exactly what sparse activation + balancing are for
                if t.utilization >= load_ratio or t.temp_c >= self.temp_cap:
                    continue
                link = self._best_tunnel(src.uid, t.uid)
                if link is None or link.crosstalk >= self.crosstalk_cap:
                    continue
                targets.append((t.free, -link.crosstalk, t, link))
            if not targets:
                continue
            targets.sort(key=lambda x: (-x[0], x[1]))
            free, _n, dst, link = targets[0]
            mv = round(min(amount, free), 3)
            if mv <= 0:
                continue
            woke = not dst.active
            plan.append({'from': src.uid, 'to': dst.uid, 'amount': mv,
                         'tunnel': '%s->%s' % (link.src, link.dst),
                         'link_crosstalk': link.crosstalk,
                         'woke_target': woke,
                         'reason': ('crosstalk'
                                    if hot['crosstalk'] >= self.crosstalk_cap
                                    else 'load')})
            if apply:
                if woke:
                    dst.active = True
                    dst.barrier_on = True
                src.load = round(max(0.0, src.load - mv), 3)
                dst.load = round(dst.load + mv, 3)
                link.used = round(min(link.bandwidth, link.used + mv), 3)
                src.epoch = dst.epoch = self._bump()
                moved += mv
        if apply:
            self.sample_telemetry()
            self.migrations.append({'ts': time.time(), 'moves': plan,
                                    'moved': round(moved, 3)})
            self.ledger('rebalance', detail={'moves': len(plan),
                                             'moved': round(moved, 3)})
        return {'moves': plan, 'moved': round(moved, 3),
                'woke': sum(1 for m in plan if m.get('woke_target')),
                'hotspots_before': before,
                'hotspots_after': len(self.hotspots(load_ratio=load_ratio))}

    # ----------------------------------------- 5.4 dual-domain pooling
    def coherence(self):
        if self.mgr is None:
            return 1.0
        try:
            return round(float(self.mgr.ledger().entropy_mean()), 4)
        except Exception:
            return 1.0

    def capacity(self):
        out = {}
        for d in DOMAINS:
            us = self.units_of(d)
            out[d] = {'units': len(us),
                      'capacity': round(sum(u.capacity for u in us), 3),
                      'free': round(sum(u.free for u in us), 3),
                      'active': sum(1 for u in us if u.active)}
        return out

    def fabric(self):
        """Tunnel fabric census (links are routing, not QIS units)."""
        return {'links': len(self.links),
                'bandwidth': round(sum(l.bandwidth
                                       for l in self.links.values()), 3),
                'used': round(sum(l.used for l in self.links.values()), 3),
                'migration_links': sum(
                    1 for l in self.links.values()
                    if l.src.startswith('pcu') and l.dst.startswith('pcu')),
                'expert_links': sum(
                    1 for l in self.links.values()
                    if l.dst.startswith('t-'))}

    def set_zone_weights(self, weights, source='external'):
        """Per-zone PCU demand multipliers. These are not advisory: allocate()
        scales the PCU demand it hands to PCUScheduler.alloc() with them, so a
        controller that writes here really changes the allocation path."""
        self.zone_weights = {str(k): float(v) for k, v in dict(weights).items()}
        self.zone_weight_source = str(source)
        hist = getattr(self, 'zone_weight_history', None)
        if hist is None:
            hist = self.zone_weight_history = []
        hist.append({'ts': time.time(), 'source': str(source),
                     'weights': dict(self.zone_weights)})
        return {'weights': dict(self.zone_weights), 'source': self.zone_weight_source,
                'applied': len(hist)}

    def set_mode_weights(self, weights, source='external'):
        """Per-DOMAIN demand multipliers written by the neural link.

        set_zone_weights scales the PCU demand of ONE zone; the neural link
        speaks about MODALITIES, so it needs one weight per pool domain
        (pcu/cpu/emram/qis/quantum). These are not advisory: allocate() scales
        the demand it takes from each domain's units with them, so a learned
        routing decision changes the allocation, not just a report.
        """
        self.mode_weights = {str(k): float(v) for k, v in dict(weights).items()}
        self.mode_weight_source = str(source)
        hist = getattr(self, 'mode_weight_history', None)
        if hist is None:
            hist = self.mode_weight_history = []
        hist.append({'ts': time.time(), 'source': str(source),
                     'weights': dict(self.mode_weights)})
        return {'weights': dict(self.mode_weights),
                'source': self.mode_weight_source, 'applied': len(hist)}

    def mode_weight_state(self):
        return {'weights': dict(getattr(self, 'mode_weights', {})),
                'source': getattr(self, 'mode_weight_source', None),
                'history': len(getattr(self, 'mode_weight_history', []) or [])}

    def zone_weight_state(self):
        return {'weights': dict(getattr(self, 'zone_weights', {})),
                'source': getattr(self, 'zone_weight_source', None),
                'history': len(getattr(self, 'zone_weight_history', []) or [])}

    def allocate(self, request, owner='SYSTEM', quantum=False, zone=None):
        need = {d: float(request.get(d, 0) or 0) for d in DOMAINS}
        mw = getattr(self, 'mode_weights', None) or {}
        # a domain weight of 1.0 (the default when no controller is attached)
        # leaves every existing behaviour byte-identical
        need_eff = {d: (need[d] * float(mw.get(d, 1.0)) if need[d] > 0 else 0.0)
                    for d in DOMAINS}
        cap = self.capacity()
        missing = {d: round(n - cap[d]['free'], 3)
                   for d, n in need_eff.items()
                   if n > cap[d]['free'] + 1e-9}
        if missing:
            self.ledger('allocate', status='DENIED',
                        detail={'owner': owner, 'missing': missing})
            raise PoolError('insufficient capacity: %s' % missing)
        self._alloc_seq += 1
        aid = 'alloc-%d' % self._alloc_seq
        taken = []
        zw = getattr(self, 'zone_weights', None) or {}
        zone_key = str(zone) if zone is not None else None
        weight = float(zw.get(zone_key, 1.0)) if zone_key else 1.0
        pcu_asked = (int(math.ceil(need_eff['pcu'] * weight))
                     if need_eff['pcu'] > 0 else 0)
        if need['pcu'] > 0 and self.sched is not None:
            try:
                dec = self.sched.alloc(int(time.time_ns() % 2 ** 31),
                                       pcu_asked,
                                       quantum=bool(quantum))
                got = len(getattr(dec, 'allocated_pcus', []) or [])
                taken.append({'domain': 'pcu', 'pcus': got,
                              'requested_pcus': pcu_asked,
                              'base_pcus': int(math.ceil(need['pcu'])),
                              'mode_weight': round(float(mw.get('pcu', 1.0)), 4),
                              'mode_source': getattr(self, 'mode_weight_source',
                                                     None),
                              'zone': zone_key, 'weight': round(weight, 4),
                              'weight_source': getattr(self, 'zone_weight_source',
                                                       None),
                              'shortfall': max(0, pcu_asked - got)})
            except Exception as e:
                raise PoolError('pcu allocation failed: %s' % e)
        if need['quantum'] > 0:
            coh = self.coherence()
            if coh < 0.05:
                raise PoolError('quantum coherence too low (%.3f)' % coh)
        for d in DOMAINS:
            left = need_eff[d]
            if left <= 0:
                continue
            for u in sorted(self.units_of(d), key=lambda x: -x.free):
                if left <= 0:
                    break
                if not u.active:
                    u.active = True
                    u.barrier_on = True
                    u.epoch = self._bump()
                take = min(left, u.free)
                u.load = round(u.load + take, 3)
                u.owner = owner
                u.epoch = self._bump()
                left = round(left - take, 3)
            if d == 'qis':
                for l in sorted(self.links.values(), key=lambda x: -x.free):
                    if left <= 0:
                        break
                    take = min(left, l.free)
                    l.used = round(l.used + take, 3)
                    left = round(left - take, 3)
        self.sample_telemetry()
        rec = {'alloc': aid, 'owner': owner, 'request': need,
               'effective': {d: round(v, 3) for d, v in need_eff.items()},
               'mode_weights': {d: round(float(mw.get(d, 1.0)), 4)
                                for d in DOMAINS},
               'mode_source': getattr(self, 'mode_weight_source', None),
               'taken': taken, 'ts': time.time()}
        self.allocations[aid] = rec
        self.ledger('allocate', detail={'owner': owner, 'request': need})
        return rec

    def release(self, alloc_id):
        rec = self.allocations.pop(alloc_id, None)
        if rec is None:
            raise PoolError('unknown allocation %s' % alloc_id)
        need = rec['request']
        for d in DOMAINS:
            left = need[d]
            if left <= 0:
                continue
            for u in sorted(self.units_of(d), key=lambda x: -x.load):
                if left <= 0:
                    break
                give = min(left, u.load)
                u.load = round(u.load - give, 3)
                if u.load <= 0:
                    u.owner = None
                left = round(left - give, 3)
            if d == 'qis':
                for l in sorted(self.links.values(), key=lambda x: -x.used):
                    if left <= 0:
                        break
                    give = min(left, l.used)
                    l.used = round(l.used - give, 3)
                    left = round(left - give, 3)
        self.sample_telemetry()
        self.ledger('release', detail={'alloc': alloc_id})
        return {'released': alloc_id, 'request': need}

    # ------------------------------------------------------------ reports
    def _bus(self):
        if self.mgr is None:
            raise PoolError('pool has no manager: cannot gossip')
        return self.mgr.redis().queue(self.VIEW_QUEUE)

    def ledger(self, action, status='OK', detail=None):
        if self.mgr is None:
            return None
        try:
            row = self.mgr.ledger().append(
                'pool', str(self.node_id), str(action), status=status,
                changed=False,
                extra={'detail': detail or {}, 'clock': self.clock})
            self.ledger_rows += 1
            return row
        except Exception:
            return None

    def stats(self):
        return {'node': self.node_id, 'clock': self.clock,
                'units': len(self.units), 'links': len(self.links),
                'domains': self.capacity(), 'fabric': self.fabric(),
                'activation': self.activation_stats(),
                'coherence': self.coherence(),
                'order_parameter': self.order_parameter(),
                'hotspots': len(self.hotspots()),
                'migrations': len(self.migrations),
                'allocations': len(self.allocations),
                'qis_rtl': self.qis.to_dict(),
                'scheduler': type(self.sched).__name__,
                'kuramoto': self.kuramoto is not None}

    def metrics(self):
        s = self.stats()
        a = s['activation']
        return {'pool_units': s['units'], 'pool_active': a['active'],
                'pool_sleeping': a['sleeping'],
                'pool_activation_ratio': a['activation_ratio'],
                'pool_power_w': a['power_w'],
                'pool_static_saved_w': a['static_saved_w'],
                'pool_coherence': s['coherence'],
                'pool_order_parameter': s['order_parameter'],
                'pool_hotspots': s['hotspots'],
                'pool_allocations': s['allocations'],
                'pool_migrations': s['migrations']}

    @staticmethod
    def collaboration(nodes):
        """Decentralised dispatch plan (no master): every node may accept
        work; the pool records the candidate set."""
        return {'nodes': list(nodes), 'central': False,
                'policy': 'tunnel-moe-round-robin'}


def global_pool(manager=None, **kw):
    """Convenience factory bound to a Manager's store."""
    return GlobalPool(manager=manager, **kw)
