# neurallink.py - papercrane.unified MULTI-MODAL NEURAL LINK for the virtual
# PCU pool (v1.7.0).
#
# The pool could already be steered by a continuous Kuramoto controller, but
# that controller is driven by ONE number per zone (its load). This module adds
# a small numpy network that fuses THREE heterogeneous modalities and learns
# online from what actually happened to the allocations it influenced:
#
#   numeric telemetry : per-domain free/capacity, load, saturation
#   quantum           : QBER / intrusion gap / CHSH / entropy from pqlink
#   discrete events   : allocations, denials, shortfalls, retries per domain
#
# The fusion head emits one routing weight per pool domain; those weights are
# written into the pool (pool.set_mode_weights) so they really scale the demand
# that reaches PCUScheduler.alloc - the same discipline used for the Kuramoto
# governor: a controller that only prints numbers is not a controller.
from __future__ import annotations

import math
import time

import numpy as np

DOMAINS_DEFAULT = ('pcu', 'cpu', 'emram', 'qis', 'quantum')


def quantum_modality(n=128):
    """The quantum block, honestly reported when it is unavailable."""
    try:
        from .pqlink import quantum_neural_features
        f = quantum_neural_features(n=n, manager=None, ledger=False)
        if not f.get('features', {}).get('available'):
            return np.zeros(5), False, {'reason': 'quantum features unavailable'}
        return np.asarray(f['vector'], dtype=np.float64), True, f['features']
    except Exception as e:
        return np.zeros(5), False, {'reason': str(e)[:80]}


class MultiModalNeuralLink:
    """Fuse telemetry + quantum + event modalities into pool routing weights.

    Kept deliberately small (no torch dependency): one linear encoder per
    modality, a tanh fusion layer and a linear head, trained online by SGD on a
    prediction target - the observed allocation success of the previous tick -
    with the routing weights produced by softmax over the head output.
    """

    def __init__(self, domains=None, hidden=16, lr=0.05, seed=11,
                 temp=1.0):
        self.domains = list(domains or DOMAINS_DEFAULT)
        self.n_modes = len(self.domains)
        rng = np.random.default_rng(int(seed))
        self.dims = (self.n_modes * 3, 5, self.n_modes * 3)
        # fourth modality: process pressure from adaproc (pending depth,
        # service time, spawn cost, worker ratio). The kernel's process count
        # and its domain routing then share one closed loop instead of two
        # independent controllers.
        self.Wn = rng.normal(0, 0.1, (self.dims[0], hidden))
        self.Wq = rng.normal(0, 0.1, (self.dims[1], hidden))
        self.We = rng.normal(0, 0.1, (self.dims[2], hidden))
        self.Wp = rng.normal(0, 0.1, (4, hidden))
        self.Wf = rng.normal(0, 0.1, (hidden, self.n_modes))
        self.bf = np.zeros(hidden)
        self.bo = np.zeros(self.n_modes)
        self.lr = float(lr)
        self.temp = float(temp)
        self.ema_events = np.zeros(self.dims[2])
        self.losses = []
        self.ticks = 0
        self.last_weights = {d: 1.0 for d in self.domains}
        self.last_reward = None
        self.quantum_available = None

    # ------------------------------------------------------------ features
    def numeric_modality(self, pool):
        rows = []
        cap = pool.capacity()
        for d in self.domains:
            c = cap.get(d, {})
            capacity = float(c.get('capacity') or 0.0)
            free = float(c.get('free') or 0.0)
            used = max(0.0, capacity - free)
            rows.extend([free / (capacity + 1e-9),
                         1.0 - free / (capacity + 1e-9),
                         math.tanh(used / (capacity + 1e-9))])
        return np.asarray(rows, dtype=np.float64)

    def event_modality(self, record=None):
        row = np.zeros(self.dims[2])
        if record:
            row[0::3] = 1.0 if record.get('denied') else 0.0
            row[1::3] = float(record.get('shortfall', 0)) / 8.0
            row[2::3] = 1.0 if record.get('ok') else 0.0
        # exponential moving average so a single tick cannot dominate
        self.ema_events = 0.7 * self.ema_events + 0.3 * row
        return self.ema_events

    # ------------------------------------------------------------- forward
    def pressure_modality(self, governor=None):
        """adaproc's pressure as numbers: pending vs target, service time,
        spawn cost and how much of the pool is currently in use."""
        if governor is None:
            return np.zeros(4)
        depth = float(getattr(governor.task_q, 'qsize', lambda: 0)())
        target = float(getattr(governor, 'target_depth', 1.0) or 1.0)
        svc = float(getattr(governor, 'service_ms', None) or 0.0)
        spawn = float(getattr(governor, 'spawn_ms', None) or 0.0)
        live = len(getattr(governor, 'procs', []) or [])
        mx = float(getattr(governor, 'max_workers', 1) or 1)
        return np.asarray([math.tanh(depth / max(1.0, target * 4)),
                           math.tanh(svc / 50.0),
                           math.tanh(spawn / 500.0),
                           live / max(1.0, mx)], dtype=np.float64)

    def forward(self, x_num, x_quant, x_evt, x_press=None):
        hp = np.tanh((x_press if x_press is not None else
                      np.zeros(4)) @ self.Wp)
        hn = np.tanh(x_num @ self.Wn)
        hq = np.tanh(x_quant @ self.Wq)
        he = np.tanh(x_evt @ self.We)
        h = np.tanh(hn + hq + he + hp + self.bf)
        self._last_press = (x_press if x_press is not None else np.zeros(4))
        y = h @ self.Wf + self.bo
        z = y / max(1e-6, self.temp)
        z = z - z.max()
        w = np.exp(z)
        w = w / w.sum() * self.n_modes
        return w, y, (hn, hq, he, h, hp)

    def weights(self):
        return {d: float(w) for d, w in zip(self.domains,
                                            self.last_weights_vector)}

    # ---------------------------------------------------------------- tick
    def tick(self, pool, record=None, learn=True, apply=True, target=None,
             governor=None):
        """One control step: measure, fuse, emit weights, and (optionally)
        apply them to the pool so the next allocation is really scaled."""
        x_num = self.numeric_modality(pool)
        x_quant, q_ok, q_detail = quantum_modality()
        x_evt = self.event_modality(record)
        x_press = self.pressure_modality(governor)
        self.quantum_available = q_ok
        self.last_pressure = [round(float(v), 4) for v in x_press]
        w, y, hidden = self.forward(x_num, x_quant, x_evt, x_press)
        self.last_weights_vector = w
        self.last_weights = {d: round(float(v), 4) for d, v in
                             zip(self.domains, w)}
        info = {'tick': self.ticks, 'weights': dict(self.last_weights),
                'quantum_used': bool(q_ok), 'quantum': q_detail,
                'pressure': list(self.last_pressure),
                'reward': None, 'loss': None}
        # online SGD: predict the reward of the tick that just completed
        if learn and target is not None:
            # MSE on the mean head output, back-propagated through the tanh
            # fusion and the three encoders. The first version multiplied by
            # the hidden TUPLE instead of the fused activation and never used
            # the result - the link could not learn at all.
            hn, hq, he, h, hp = hidden
            err = float(target) - float(y.mean())
            dy = 2.0 * err / self.n_modes * np.ones(self.n_modes)
            self.Wf += self.lr * np.outer(h, dy)
            self.bo += self.lr * dy
            dh = (1.0 - h * h) * (self.Wf @ dy)
            self.Wn += self.lr * np.outer(x_num, dh)
            self.Wq += self.lr * np.outer(x_quant, dh)
            self.We += self.lr * np.outer(x_evt, dh)
            self.Wp += self.lr * np.outer(x_press, dh)
            self.losses.append(err * err)
            info['loss'] = round(err * err, 6)
            info['reward'] = target
            self.last_reward = target
        if apply:
            # only domains that the pool actually exposes are applied; the
            # link may model more modalities than a given pool implements
            known = set(getattr(pool, 'units', {}) and
                        [u.domain for u in pool.units.values()] or []) or \
                set(self.domains)
            applied = {k: v for k, v in self.last_weights.items()
                       if k in known}
            res = pool.set_mode_weights(applied or self.last_weights,
                                       source='neural-link')
            info['applied'] = res.get('source')
            info['applied_domains'] = sorted(applied)
        self.ticks += 1
        return info

    def stats(self):
        return {'domains': list(self.domains), 'ticks': self.ticks,
                'weights': dict(self.last_weights),
                'quantum_available': self.quantum_available,
                'last_reward': self.last_reward,
                'loss_ema': (round(float(np.mean(self.losses[-20:])), 6)
                             if self.losses else None),
                'modalities': ['numeric', 'quantum', 'events'],
                'params': int(self.Wn.size + self.Wq.size + self.We.size +
                              self.Wf.size)}
