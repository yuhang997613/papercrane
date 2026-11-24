# kuramoto_cont.py - papercrane.unified CONTINUOUS Kuramoto scheduling
# (v1.6.0): replaces discrete phase->policy flips with a smooth, integrated
# control signal that can be applied to the pool and the agent scheduler.
from __future__ import annotations

import math
import time

import numpy as np


class ContinuousKuramoto:
    """Continuous-time Kuramoto bank with RK4 integration.

    dtheta_i/dt = omega_i + (K/N) * sum_j sin(theta_j - theta_i)

    Natural frequencies can be pulled by the observed load of each zone, so
    a loaded zone drifts away from the pack and the coupling pulls it back -
    the order parameter r(t) is then a real synchronisation measurement, and
    weights(t) a smooth control signal (no policy flip-flopping).
    """

    def __init__(self, n=8, k_coupling=2.0, omega=None, dt=0.05,
                 seed=11, load_pull=0.5):
        self.n = int(n)
        self.k = float(k_coupling)
        self.dt = float(dt)
        self.load_pull = float(load_pull)
        rng = np.random.default_rng(int(seed))
        self.omega = (np.asarray(omega, dtype=np.float64) if omega is not None
                      else rng.normal(0.0, 0.3, size=self.n))
        self.theta = rng.uniform(0, 2 * math.pi, size=self.n)
        self.t = 0.0
        self.steps = 0
        self.history = []

    # ------------------------------------------------------------ dynamics
    def _deriv(self, theta, omega):
        diff = theta[None, :] - theta[:, None]
        return omega + (self.k / self.n) * np.sin(diff).sum(axis=1)

    def step(self, loads=None):
        """One RK4 step; loads (0..1 per zone) pull the natural frequency."""
        omega = self.omega.copy()
        if loads is not None:
            loads = np.asarray(loads, dtype=np.float64)[:self.n]
            if len(loads) == self.n:
                omega = omega + self.load_pull * (loads - loads.mean())
        h = self.dt
        th = self.theta
        k1 = self._deriv(th, omega)
        k2 = self._deriv(th + 0.5 * h * k1, omega)
        k3 = self._deriv(th + 0.5 * h * k2, omega)
        k4 = self._deriv(th + h * k3, omega)
        self.theta = (th + (h / 6.0) * (k1 + 2 * k2 + 2 * k3 + k4))
        self.t += h
        self.steps += 1
        r = self.order_parameter()
        self.history.append({'t': round(self.t, 4),
                             'r': round(float(r), 5),
                             'weights': self.control()['weights']})
        return r

    def run(self, steps=200, loads=None, load_fn=None):
        for i in range(int(steps)):
            self.step(loads=load_fn(i) if callable(load_fn) else loads)
        return self.order_parameter()

    # ----------------------------------------------------------- observables
    def order_parameter(self):
        z = np.exp(1j * self.theta).mean()
        return float(abs(z))

    def mean_phase(self):
        z = np.exp(1j * self.theta).mean()
        return float(math.atan2(z.imag, z.real))

    def phase_spread(self):
        """Circular standard deviation of the phases (0 = perfectly in
        phase)."""
        return float(math.sqrt(-2.0 * math.log(max(1e-12,
                                                  self.order_parameter()))))

    def control(self):
        """Smooth control signal: per-zone weights that follow how far each
        oscillator is ahead/behind the pack (cosine coupling), normalised to
        mean 1 - usable as a multiplier, never as a binary switch."""
        psi = self.mean_phase()
        raw = np.cos(self.theta - psi) + 1.0
        w = raw / max(1e-9, raw.mean())
        return {'weights': [round(float(x), 5) for x in w],
                'r': round(self.order_parameter(), 5),
                'mean_phase': round(psi, 5),
                't': round(self.t, 4), 'steps': self.steps,
                'smoothed': True}

    def smoothness(self):
        """Largest per-step jump of the CONTROL WEIGHTS - this is what a
        discrete policy flip would blow up, and what a continuous
        controller keeps small."""
        if len(self.history) < 2:
            return 0.0
        worst = 0.0
        for i in range(1, len(self.history)):
            a = self.history[i - 1]['weights']
            b = self.history[i]['weights']
            worst = max(worst, max(abs(x - y) for x, y in zip(a, b)))
        return round(worst, 6)

    def smoothness_ratio(self, window=0):
        """Per-step control jump as a FRACTION of the control range.

        window=0 measures the whole run (including the pull-in transient,
        where a synchronous pack legitimately moves fast); window=N measures
        only the last N steps, i.e. the steady state - which is the property
        that matters when comparing a continuous controller with discrete
        policy flips (a flip is a jump of the full range)."""
        hist = self.history[-int(window):] if window else self.history
        if len(hist) < 2:
            return 0.0
        allw = [w for h in hist for w in h['weights']]
        span = max(allw) - min(allw) if allw else 0.0
        worst = 0.0
        for i in range(1, len(hist)):
            a, b = hist[i - 1]['weights'], hist[i]['weights']
            worst = max(worst, max(abs(x - y) for x, y in zip(a, b)))
        if not span:
            return 0.0
        return round(worst / span, 6)

    def r_jump(self):
        """Largest per-step change of the order parameter (how fast the
        pool is pulling itself into sync)."""
        if len(self.history) < 2:
            return 0.0
        return round(max(abs(self.history[i]['r'] - self.history[i - 1]['r'])
                         for i in range(1, len(self.history))), 6)

    def sync_time(self, target=0.9, max_steps=4000):
        """Steps needed to reach an order parameter target."""
        for i in range(int(max_steps)):
            self.step()
            if self.order_parameter() >= float(target):
                return {'steps': i + 1, 'r': round(self.order_parameter(),
                                                   5),
                        'seconds': round(i * self.dt, 3)}
        return {'steps': None, 'r': round(self.order_parameter(), 5),
                'reached': False}

    # ------------------------------------------------------------- wiring
    def zone_loads(self, pool=None, manager=None):
        """Observed load per zone: pool PCU clusters when available, else
        the scheduler PCU utilisation split evenly."""
        try:
            if pool is not None:
                units = [u for u in pool.units.values()
                         if u.domain == 'pcu']
                units.sort(key=lambda u: u.uid)
                return [u.utilization for u in units][:self.n]
        except Exception:
            pass
        try:
            if manager is not None:
                st = manager.sched().snapshot()
                util = (st.get('pool', {}).get('busy', 0) /
                        max(1, st.get('pool', {}).get('total', 1)))
                return [float(util)] * self.n
        except Exception:
            pass
        return None

    def apply_to_pool(self, pool, loads=None):
        """Continuous control applied to the pool: per-cluster expert scores
        are scaled by the Kuramoto weight (smooth, reversible)."""
        ctl = self.control()
        applied = []
        pcu = sorted([u.uid for u in pool.units.values()
                      if u.domain == 'pcu'])
        for i, uid in enumerate(pcu):
            w = ctl['weights'][i % len(ctl['weights'])]
            pool.units[uid].kuramoto_weight = w
            applied.append({'unit': uid, 'weight': w})
        return {'control': ctl, 'applied': applied}

    def to_scheduler_demand(self, base_demand, zones=None):
        """Scale a base PCU demand per zone by the continuous weights."""
        ctl = self.control()
        w = ctl['weights']
        if zones is None:
            zones = len(w)
        return [round(float(base_demand) * w[i % len(w)], 3)
                for i in range(int(zones))]
# --------------------------------------------------------- governor (v1.7.0)
class KuramotoGovernor:
    """Closed loop that TAKES OVER the allocation path.

    Before v1.7.0 the continuous controller only produced a control signal
    and a demand scaling that nothing consumed. This governor measures the
    live pool, integrates the oscillator bank with RK4, converts the phases
    into per-zone PCU demand multipliers, writes them into the pool
    (pool.set_zone_weights) and the pool then scales the demand it passes to
    PCUScheduler.alloc(). An allocation made after a tick is therefore
    physically different from one made before it - which is what the drill
    measures, instead of asserting on a report field.

    Joint tuning: a PI loop on the synchronisation error drives both the
    oscillator coupling K and the per-zone correction, so the controller
    trades responsiveness against smoothness as r approaches its target.
    """

    def __init__(self, pool, zones=None, k_coupling=2.0, dt=0.05, kp=0.6,
                 ki=0.02, target_r=0.9, gain_min=0.25, gain_max=4.0,
                 k_min=0.5, k_max=12.0, seed=11):
        self.pool = pool
        self.zones = list(zones) if zones else self._default_zones(pool)
        self.osc = ContinuousKuramoto(n=len(self.zones),
                                      k_coupling=k_coupling, dt=dt, seed=seed)
        self.kp, self.ki = float(kp), float(ki)
        self.target_r = float(target_r)
        self.gain_min, self.gain_max = float(gain_min), float(gain_max)
        self.k_min, self.k_max = float(k_min), float(k_max)
        self.integral = {z: 0.0 for z in self.zones}
        self.history = []
        self.weights = {z: 1.0 for z in self.zones}
        self.influenced = 0          # allocations made while governing
        self.authoritative = False   # true once weights reached the pool

    @staticmethod
    def _default_zones(pool):
        us = sorted(u.uid for u in getattr(pool, 'units', {}).values()
                    if getattr(u, 'domain', None) == 'pcu')
        return us or ['zone-0']

    def measure(self):
        """Per-zone load from the live pool, 0..1 (1 = saturated)."""
        loads = []
        for z in self.zones:
            u = (getattr(self.pool, 'units', {}).get(z)
                 if hasattr(self.pool, 'units') else None)
            if u is None:
                loads.append(0.0)
                continue
            cap = float(getattr(u, 'capacity', 0) or 0)
            load = float(getattr(u, 'load', 0.0) or 0.0)
            loads.append(0.0 if cap <= 0 else min(1.0, load / cap))
        return loads

    def tick(self, loads=None, apply=True):
        loads = self.measure() if loads is None else [float(x) for x in loads]
        self.osc.step(loads=loads)
        ctl = self.osc.control()
        r = float(ctl['r'])
        err = self.target_r - r
        # joint tuning: the coupling is the responsiveness knob, the PI term
        # the steady-state one; both move every tick
        self.osc.k = max(self.k_min, min(self.k_max,
                                         self.osc.k * (1.0 + 0.25 * err)))
        weights = {}
        base = ctl['weights']
        for i, z in enumerate(self.zones):
            self.integral[z] += err
            corr = 1.0 + self.kp * err + self.ki * self.integral[z]
            w = float(base[i % len(base)]) * max(0.05, corr)
            weights[z] = round(min(self.gain_max, max(self.gain_min, w)), 4)
        info = {'step': self.osc.steps, 'r': round(r, 5),
                'error': round(err, 5), 'coupling': round(self.osc.k, 4),
                'weights': dict(weights),
                'loads': [round(x, 4) for x in loads]}
        self.weights = weights
        if apply:
            res = self.pool.set_zone_weights(weights, source='kuramoto')
            self.authoritative = True
            info['applied'] = {'source': res['source'], 'zones': len(weights),
                               'writes': res['applied']}
        self.history.append(info)
        return info

    def allocate(self, request, owner='GOVERNOR', zone=None):
        """Allocate through the governed path and count the influence."""
        zone = zone or self.zones[0]
        rec = self.pool.allocate(request, owner=owner, zone=zone)
        self.influenced += 1
        return rec

    def run(self, steps=60, demand=3.0, per_zone=1, release=True,
            owner='GOVERNOR'):
        """Closed loop: measure -> integrate -> reweight -> allocate, with the
        allocations released again so the drill can keep cycling."""
        self.influenced = 0
        seen = []
        for s in range(int(steps)):
            info = self.tick()
            made = []
            for i in range(int(per_zone)):
                z = self.zones[(s + i) % len(self.zones)]
                try:
                    rec = self.allocate({'pcu': demand}, owner=owner, zone=z)
                    pcu = (rec.get('taken') or [{}])[0]
                    made.append({'zone': z, 'pcus': pcu.get('pcus'),
                                 'requested': pcu.get('requested_pcus'),
                                 'weight': pcu.get('weight'),
                                 'source': pcu.get('weight_source')})
                    if release:
                        self.pool.release(rec['alloc'])
                except Exception as e:
                    made.append({'zone': z, 'error': str(e)[:60]})
            info['allocs'] = made
            seen.append(info)
        rs = [h['r'] for h in seen]
        return {'steps': len(seen), 'r_start': rs[0], 'r_end': rs[-1],
                'r_min': min(rs), 'r_max': max(rs), 'target_r': self.target_r,
                'coupling_end': seen[-1]['coupling'],
                'allocations': self.influenced,
                'authoritative': self.authoritative,
                'smoothness': self.osc.smoothness(),
                'smoothness_ratio': self.osc.smoothness_ratio(window=20)}

    def stats(self):
        return {'zones': list(self.zones), 'weights': dict(self.weights),
                'r': round(self.osc.order_parameter(), 5),
                'coupling': round(self.osc.k, 4),
                'authoritative': self.authoritative,
                'influenced_allocations': self.influenced,
                'ticks': len(self.history),
                'pool': self.pool.zone_weight_state()}
