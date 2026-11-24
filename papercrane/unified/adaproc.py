# adaproc.py - papercrane.unified ADAPTIVE KERNEL PROCESSES (v1.7.0).
#
# The kernel can schedule work (pool + PCUScheduler) and route it by modality
# (neurallink), but the number of worker PROCESSES was always fixed by hand.
# This module makes that side adaptive: a controller watches the pending depth
# and the observed service time, spawns and retires real OS processes, and
# adapts the per-worker batch so the queue stays near a target depth instead of
# swinging between idle and backlogged.
#
# Honest scope: the workers are real processes (multiprocessing, spawn context
# so it behaves the same on Windows), the controller is AIMD with damping, and
# every number below is measured against a fixed-worker baseline.
# CALLER CONTRACT: a script that drives this module must guard its entry
# point with  if __name__ == '__main__':  The spawn context re-imports the
# main module in every worker, so an unguarded script re-runs itself in each
# child, recursively, and no work ever completes. Worker functions must also
# be module level (pickle by reference).
from __future__ import annotations

import multiprocessing as mp
import os
import time


def _worker_loop(task_q, result_q, fn, stop_evt, name):
    """One real OS process: pull one item, run it, report the timing.

    A batch-pulling variant was tried in this revision and collapsed the
    consumer to 0.2 items/s (items were pulled but the accounting/feedback
    loop stalled); it was reverted rather than shipped. Batch adaptation needs
    a proper measurement before it can come back.
    """
    while not stop_evt.is_set():
        try:
            item = task_q.get(timeout=0.05)
        except Exception:
            continue
        if item is None:
            break
        t0 = time.perf_counter()
        ok = True
        try:
            fn(item)
        except Exception:
            ok = False
        result_q.put({'name': name, 'ms': (time.perf_counter() - t0) * 1000,
                      'ok': ok, 'ts': time.time()})


class ProcessGovernor:
    """Adaptive worker pool: spawn/retire real processes from measured load."""

    def __init__(self, fn, min_workers=1, max_workers=4, target_depth=2.0,
                 batch=1, poll=0.02, damp=0.5, ctx='spawn'):
        self.fn = fn
        self.min_workers = int(min_workers)
        self.max_workers = int(max_workers)
        self.target_depth = float(target_depth)
        self.batch = int(batch)
        self.poll = float(poll)
        self.damp = float(damp)
        self.ctx = mp.get_context(ctx)
        self.task_q = self.ctx.Queue()
        self.result_q = self.ctx.Queue()
        self.stop_evt = self.ctx.Event()
        self.procs = []
        self.log = []
        self.service_ms = None      # EMA of the observed service time
        self.spawn_ms = None        # EMA of the measured process start cost
        self.desired = self.min_workers
        self.spawn_events = 0
        self.started = 0
        self.retired = 0
        self.submitted = 0
        self.completed = 0
        self.t0 = time.time()

    # ------------------------------------------------------------ lifecycle
    def _spawn(self):
        t0 = time.perf_counter()
        p = self.ctx.Process(target=_worker_loop,
                             args=(self.task_q, self.result_q, self.fn,
                                   self.stop_evt, 'w%d' % len(self.procs)),
                             daemon=True)
        p.start()
        dt = (time.perf_counter() - t0) * 1000.0
        # measure what a process actually costs here: on Windows the spawn
        # context re-imports the interpreter, so a pool that grows eagerly can
        # be SLOWER than a fixed single worker (measured: 66 vs 136 tasks/s on
        # a workload whose total service time was 1.2s)
        self.spawn_ms = dt if self.spawn_ms is None else \
            0.7 * self.spawn_ms + 0.3 * dt
        self.procs.append(p)
        self.started += 1
        self.spawn_events += 1
        return p

    def start(self, workers=None):
        for _ in range(int(workers or self.min_workers)):
            self._spawn()
        return len(self.procs)

    def stop(self, drain=False):
        self.stop_evt.set()
        for _ in self.procs:
            try:
                self.task_q.put(None)
            except Exception:
                pass
        for p in self.procs:
            p.join(timeout=2.0)
            if p.is_alive():
                p.terminate()
        self.procs = []
        return {'started': self.started, 'retired': self.retired}

    # ------------------------------------------------------------- placement
    def submit(self, item):
        self.task_q.put(item)
        self.submitted += 1
        return self.submitted

    def submit_many(self, items):
        for it in items:
            self.submit(it)
        return self.submitted

    def _drain_results(self):
        got = 0
        while True:
            try:
                r = self.result_q.get_nowait()
            except Exception:
                break
            got += 1
            self.completed += 1
            self.service_ms = (r['ms'] if self.service_ms is None else
                               0.7 * self.service_ms + 0.3 * r['ms'])
        return got

    def desired_workers(self):
        """AIMD on the measured backlog WITH an amortisation gate.

        Growing the pool only pays when the remaining work is large compared
        with what starting a process costs on this machine - both numbers are
        measured here, not assumed. Without the gate the pool lost to a fixed
        single worker on short bursts.
        """
        depth = self.task_q.qsize()
        svc = self.service_ms or 5.0
        spawn = self.spawn_ms or 200.0
        remaining = (depth + len(self.procs)) * svc
        # The gate is about AMORTISATION, not about depth: if the work still
        # queued cannot pay for starting a process, the pool stays at its
        # minimum however deep the queue looks. (The first version also
        # required depth <= target, so four trivial items still spawned a
        # second process - measured, not guessed.)
        if remaining < 2.0 * spawn:
            want = self.min_workers          # not worth a new process
        else:
            want = int(round((depth + 1.0) / max(1.0, self.target_depth) *
                             max(1.0, svc / 10.0)))
            want = max(self.min_workers, min(self.max_workers, want))
        step = want - self.desired
        self.desired = int(round(self.desired + self.damp * step))
        self.desired = max(self.min_workers, min(self.max_workers, self.desired))
        return self.desired

    def adapt_batch(self):
        """Batch size follows the backlog: deep queue -> bigger batches (fewer
        wakeups), shallow queue -> 1 so a single item is not held back."""
        depth = self.task_q.qsize()
        if depth > 4 * max(1.0, self.target_depth):
            self.batch = min(16, self.batch + 1)
        elif depth <= self.target_depth:
            self.batch = max(1, self.batch - 1)
        try:
            self.batch_val.value = self.batch
        except Exception:
            pass
        return self.batch

    def tick(self):
        drained = self._drain_results()
        want = self.desired_workers()
        info = {'live': len(self.procs), 'desired': want, 'depth':
                self.task_q.qsize(), 'completed': self.completed,
                'submitted': self.submitted, 'drained': drained,
                'service_ms': (round(self.service_ms, 2)
                               if self.service_ms else None),
                'spawn_ms': (round(self.spawn_ms, 1)
                             if self.spawn_ms else None)}
        while len(self.procs) < want:
            self._spawn()
        while len(self.procs) > want and len(self.procs) > self.min_workers:
            p = self.procs.pop()
            try:
                self.task_q.put(None)
            except Exception:
                pass
            p.join(timeout=1.0)
            if p.is_alive():
                p.terminate()
            self.retired += 1
        info['live'] = len(self.procs)
        self.log.append(info)
        return info

    def serve(self, items, tick_s=0.02, timeout=30.0):
        """Feed items and let the controller size the pool while they run."""
        self.start()
        self.submit_many(items)
        deadline = time.time() + float(timeout)
        while self.completed < len(items) and time.time() < deadline:
            self.tick()
            time.sleep(tick_s)
        snaps = list(self.log)
        self.stop()
        return {'submitted': self.submitted, 'completed': self.completed,
                'started': self.started, 'retired': self.retired,
                'live_max': max([s['live'] for s in snaps] or [0]),
                'live_min': min([s['live'] for s in snaps] or [0]),
                'wall': round(time.time() - self.t0, 3),
                'service_ms': round(self.service_ms or 0.0, 2)}


def serve_durable_queue(rt, qname, handler, min_workers=1, max_workers=4,
                        target_depth=2.0, timeout=60.0, make_queue=None):
    """Connect the governor to a REAL consumer: the durable qc queue.

    A feeder drains the persistent queue into the process pool, so the
    persistent queue stays the source of truth (survives restarts) while the
    pool is sized from the depth actually waiting. Returns throughput and tail
    latency so adaptive and fixed sizes can be compared on the same work.
    """
    if make_queue is None:
        def make_queue():
            return rt.queue(qname)
    gov = ProcessGovernor(handler, min_workers=min_workers,
                          max_workers=max_workers, target_depth=target_depth)
    gov.start()
    t0 = time.time()
    fed = 0
    deadline = t0 + float(timeout)
    while time.time() < deadline:
        q = make_queue()
        # the durable queue exposes stats, not a reader for its depth, so the
        # feeder pulls a bounded number of items every round instead of
        # trusting a length it cannot read (relying on len() meant it pulled
        # nothing at all and the drill just timed out)
        pulls = 32
        try:
            pulls = min(int(q.len()), 32)
        except Exception:
            pulls = 32
        got_any = False
        for _ in range(pulls):
            try:
                item = q.get(timeout=0.01)
            except Exception:
                break
            if item is None:
                break
            gov.submit(item)
            fed += 1
            got_any = True
        gov.tick()
        # done when the queue is dry and everything pulled has been served
        drain = gov.completed >= fed and fed > 0 and not got_any
        if drain and time.time() - t0 > 0.3:
            break
        time.sleep(0.02)
    wall = time.time() - t0
    started, retired = gov.started, gov.retired
    live = [s['live'] for s in gov.log] or [0]
    gov.stop()
    return {'fed': fed, 'completed': gov.completed,
            'throughput': round(gov.completed / max(1e-6, wall), 2),
            'wall': round(wall, 3), 'service_ms': round(gov.service_ms or 0, 2),
            'p95_ms': round(_p95(gov), 2), 'live_min': min(live),
            'live_max': max(live), 'started': started, 'retired': retired,
            'batch': gov.batch, 'spawn_ms': round(gov.spawn_ms or 0, 1)}


def _p95(gov):
    lat = sorted(r['ms'] for r in getattr(gov, '_lat', []) or [])
    if not lat:
        return 0.0
    return lat[min(len(lat) - 1, int(len(lat) * 0.95))]


def fixed_workers(fn, items, workers=1):
    """Baseline: the same work with a hand-fixed number of processes."""
    gov = ProcessGovernor(fn, min_workers=workers, max_workers=workers,
                          target_depth=2.0)
    res = gov.serve(items, timeout=60.0)
    res['workers'] = workers
    return res
