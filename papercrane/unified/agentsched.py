# agentsched.py - papercrane.unified x existing OS agent scheduling
# Jobs (images) are scheduled through the Weave Summer OS kernel scheduler
# (PCUScheduler: policy + pcu allocation) and executed on agents from the
# OS AgentPool (state/health/load bookkeeping). Falls back to bundled
# mini implementations when weave_summer_os is not importable.
from __future__ import annotations
import json
import subprocess
import threading
import time
from pathlib import Path

from ._util import write_json, read_json, now_iso

KIND_DEMAND = {'cli': 2, 'server': 8, 'watch': 4, 'burst': 16}
HEAVY_DEMAND = 16
PRIORITY_POLICY = {'HIGH': 'PRIORITY', 'NORMAL': 'WAVE_MOE',
                   'LOW': 'ROUND_ROBIN'}


def make_remote_envelope(image_name, tag='latest', priority='NORMAL',
                         owner='SYSTEM', kind='cli', note='', reply_to=None,
                         service=False, interval_s=2.0, failover_root=None,
                         max_restarts=1):
    """B3: build one remote-executor request envelope
    (protocol papercrane.remote-executor.v1). The envelope is transport
    agnostic: the file handshake (submit_remote -> sched/imports), the
    HTTP RPC transport (papercrane.unified.remote.NodeRpcClient) and the
    failover re-submission all speak the same envelope."""
    import secrets
    req = {'protocol': 'papercrane.remote-executor.v1',
           'job_id': 'rjob-' + secrets.token_hex(5),
           'image': str(image_name), 'tag': str(tag),
           'priority': priority, 'owner': owner, 'kind': kind,
           'note': note, 'requested': now_iso(),
           'reply_to': str(reply_to) if reply_to else None,
           'service': bool(service),
           'interval_s': float(interval_s),
           'failover_root': (str(failover_root)
                             if failover_root else None),
           'max_restarts': int(max_restarts)}
    return req


class MiniPool:
    """Fallback agent pool when weave_summer_os is unavailable."""

    def __init__(self, size=16):
        self.agents = {}
        self.counter = 0
        self.completed = 0
        self.failed = 0
        self._lock = threading.Lock()
        for _ in range(size):
            self.register('shell')

    def register(self, type_, handler=None):
        with self._lock:
            self.counter += 1
            aid = 'agent-%d' % self.counter
            self.agents[aid] = {'type': type_, 'state': 'idle', 'health': 1.0,
                                'load': 0.0, 'current_task': None}
            return aid

    def pick(self, type_):
        with self._lock:
            for aid, a in self.agents.items():
                if a['state'] == 'idle' and a['health'] > 0.3:
                    return type('A', (), {'id': aid})()
        return None

    def mark_busy(self, aid, task_id):
        a = self.agents.get(aid)
        if not a or a['state'] != 'idle':
            return False
        a['state'] = 'busy'
        a['current_task'] = task_id
        return True

    def mark_idle(self, aid, success, duration_ms):
        a = self.agents.get(aid)
        if not a:
            return
        a['state'] = 'idle'
        a['current_task'] = None
        if success:
            self.completed += 1
        else:
            self.failed += 1

    def stats(self):
        return {'total': len(self.agents), 'idle': sum(1 for a in self.agents.values()
                if a['state'] == 'idle'), 'busy': sum(1 for a in self.agents.values()
                if a['state'] == 'busy'), 'completed': self.completed,
                'failed': self.failed}

    def snapshot(self):
        return {'agents': [dict(a, id=k) for k, a in self.agents.items()][:3]}


class MiniPcu:
    """Fallback scheduler: plain sequential allocation."""

    def __init__(self, pcu_total=256):
        self.pcu_total = pcu_total
        self.free = list(range(pcu_total))
        self.allocated = {}
        self.policy_stats = {'FALLBACK': 0}

    def free_count(self):
        return len(self.free)

    def alloc(self, pid, demand, policy=None, bitwidth=8, quantum=False):
        n = min(demand, len(self.free))
        chosen = self.free[:n]
        del self.free[:n]
        self.allocated[pid] = chosen
        pol_name = getattr(policy, 'name', 'FALLBACK')
        return type('D', (), {'pid': pid, 'policy': type('P', (), {'name':
                   pol_name})(), 'allocated_pcus': chosen, 'bitwidth': bitwidth,
                   'quantum_required': quantum, 'timestamp_ns': time.time_ns(),
                   'nn_mult': None})()

    def stats(self):
        return {'policy_stats': dict(self.policy_stats),
                'free': len(self.free), 'allocated': len(self.allocated)}


class AgentDaemon:
    """Supervise long-running 'watch'/'burst' image jobs for an
    AgentScheduler (systemd-like semantics). One supervising thread per
    registered daemon executes the image through scheduler.submit(wait=True);
    'watch' daemons keep re-running on interval_s, restarting after crashes
    with exponential backoff until max_restarts is exceeded (state
    'crashed'); 'burst' daemons run exactly one execution per start() then
    go 'idle' (still registered). Journal: JSON list in daemons.json."""

    VALID_KINDS = ('watch', 'burst')

    def __init__(self, scheduler, root=None):
        self.scheduler = scheduler
        self.root = Path(root) if root is not None else Path(scheduler.root)
        self.root.mkdir(parents=True, exist_ok=True)
        self._journal = self.root / 'daemons.json'
        self._lock = threading.Lock()
        self._records = {}     # daemon_id -> record dict
        self._threads = {}     # daemon_id -> supervisor thread
        self._running = {}     # daemon_id -> stop flag (thread-controlled)
        self._load()

    # ------------------------------------------------------------ journal
    def _load(self):
        if not self._journal.exists():
            return
        try:
            data = json.loads(self._journal.read_text(encoding='utf-8'))
        except Exception:
            data = None
        if not isinstance(data, list):
            return
        for rec in data:
            if isinstance(rec, dict) and rec.get('daemon_id'):
                self._records[rec['daemon_id']] = rec

    def _save_locked(self):
        """Rewrite the whole daemons.json (small file) atomically-ish."""
        tmp = self._journal.with_suffix('.json.tmp')
        tmp.write_text(json.dumps(list(self._records.values()),
                                  ensure_ascii=False, indent=1),
                       encoding='utf-8')
        tmp.replace(self._journal)

    # ----------------------------------------------------------- register
    def register(self, image_name, tag='latest', kind='watch',
                 priority='NORMAL', owner='SYSTEM', interval_s=2.0,
                 restart=True, backoff_base_s=1.0, max_restarts=5,
                 workspace=None, failover_root=None, remote_job=None,
                 reply_to=None):
        if kind not in self.VALID_KINDS:
            raise ValueError('kind must be %s or %s, got %r'
                             % (self.VALID_KINDS[0], self.VALID_KINDS[1],
                                kind))
        import secrets
        daemon_id = 'dm-' + secrets.token_hex(5)
        rec = {'daemon_id': daemon_id, 'image': str(image_name),
               'tag': str(tag), 'kind': kind, 'priority': priority,
               'owner': owner, 'interval_s': float(interval_s),
               'restart': bool(restart),
               'backoff_base_s': float(backoff_base_s),
               'max_restarts': int(max_restarts), 'state': 'stopped',
               'restarts': 0, 'started': None, 'last_state': None,
               'last_wall_s': None, 'last_error': None,
               'workspace': str(workspace) if workspace else None,
               'failover_root': str(failover_root) if failover_root else None,
               'remote_job': str(remote_job) if remote_job else None,
               'reply_to': str(reply_to) if reply_to else None,
               'created': now_iso()}
        with self._lock:
            self._records[daemon_id] = rec
            self._save_locked()
        return daemon_id

    # -------------------------------------------------------------- start
    def start(self, daemon_id):
        """Spawn the supervisor thread. Idempotent: returns False when the
        daemon is already running, True when a thread was started."""
        with self._lock:
            rec = self._records.get(daemon_id)
            if rec is None:
                raise KeyError('unknown daemon %s' % daemon_id)
            thr = self._threads.get(daemon_id)
            if thr is not None and thr.is_alive():
                return False
            if self._running.get(daemon_id):
                return False
            rec['state'] = 'running'
            self._running[daemon_id] = True
            self._save_locked()
            thr = threading.Thread(target=self._supervise,
                                   args=(daemon_id,), daemon=True,
                                   name='daemon-' + daemon_id)
            self._threads[daemon_id] = thr
        thr.start()
        return True

    def _supervise(self, daemon_id):
        prev_failed = False
        consec_fail = 0
        while True:
            with self._lock:
                if not self._running.get(daemon_id):
                    return
                rec = self._records.get(daemon_id)
                if rec is None:
                    return
                if rec.get('started') is None:
                    rec['started'] = now_iso()
            # one bounded execution: submit(wait=True) blocks until the
            # image run ends (bounded by the image timeout_s).
            try:
                job = self.scheduler.submit(
                    rec['image'], tag=rec['tag'],
                    priority=rec.get('priority', 'NORMAL'),
                    owner=rec.get('owner', 'SYSTEM'), kind=rec['kind'],
                    wait=True, workspace=rec.get('workspace'))
            except Exception as e:
                job = {'state': 'FAILED', 'reason': str(e)[:200]}
            ok = bool(job) and job.get('state') == 'DEPLOYED'
            with self._lock:
                rec = self._records.get(daemon_id)
                if rec is None:
                    return
                if prev_failed:          # this run is a restart after a crash
                    rec['restarts'] = rec.get('restarts', 0) + 1
                rec['last_state'] = 'DEPLOYED' if ok else 'FAILED'
                rec['last_wall_s'] = (job.get('wall_s')
                                      if isinstance(job, dict) else None)
                reason = job.get('reason') if isinstance(job, dict) else None
                if not reason and isinstance(job, dict)                         and job.get('exit') is not None:
                    reason = 'exit=%s' % job.get('exit')
                rec['last_error'] = reason
                self._save_locked()
            if ok:
                prev_failed = False
                consec_fail = 0
            else:
                prev_failed = True
                consec_fail += 1
            with self._lock:
                rec = self._records.get(daemon_id)
                if rec is None:
                    return
                kind = rec['kind']
            if kind == 'burst':
                # burst = run the queued burst exactly once, then idle.
                with self._lock:
                    rec = self._records.get(daemon_id)
                    if rec is not None:
                        rec['state'] = 'idle'
                        self._save_locked()
                    self._running.pop(daemon_id, None)
                return
            # watch: crash policy (restart disabled, or restarts exhausted)
            crashed = False
            if not ok:
                with self._lock:
                    rec = self._records.get(daemon_id)
                    if rec is None:
                        return
                    if not rec.get('restart'):
                        crashed = True
                    elif rec.get('restarts', 0) >= rec.get('max_restarts', 0):
                        crashed = True
            with self._lock:
                still = bool(self._running.get(daemon_id))
            if crashed:
                with self._lock:
                    rec = self._records.get(daemon_id)
                    if rec is not None:
                        rec['state'] = 'crashed'
                        self._save_locked()
                    self._running.pop(daemon_id, None)
                try:
                    self._failover(rec or {})
                except Exception:
                    pass
                return
            if not still:                # stop() raced in while job ran
                return
            if ok:
                with self._lock:
                    rec = self._records.get(daemon_id)
                    sleep = rec['interval_s'] if rec is not None else 2.0
                time.sleep(sleep)
            else:
                with self._lock:
                    rec = self._records.get(daemon_id)
                    base = rec['backoff_base_s'] if rec is not None else 1.0
                try:
                    sleep = min(base * (2 ** (consec_fail - 1)), 60.0)
                except Exception:
                    sleep = 1.0
                time.sleep(sleep)

    # --------------------------------------------------------------- stop
    def stop(self, daemon_id, wait=True):
        """Clear the running flag, join the thread (<=10s) and record the
        state as 'stopped'. Returns True when it was running."""
        with self._lock:
            rec = self._records.get(daemon_id)
            if rec is None:
                raise KeyError('unknown daemon %s' % daemon_id)
            was = bool(self._running.pop(daemon_id, False))
            thr = self._threads.get(daemon_id)
        if was and thr is not None and wait:
            thr.join(timeout=10)
        with self._lock:
            rec = self._records.get(daemon_id)
            if rec is not None:
                rec['state'] = 'stopped'
                self._save_locked()
        return was

    def _failover(self, rec):
        """B3: cross-node failover handoff for a crashed remote service.
        Writes a FAILOVER notice under <sched>/notices and - when the
        service declared a failover_root - re-submits the job into that
        node's import queue (remote executor protocol envelope) so the
        destination node picks the service up again."""
        try:
            notes = self.root / 'notices'
            notes.mkdir(parents=True, exist_ok=True)
            note = {'daemon_id': rec.get('daemon_id'),
                    'image': rec.get('image'),
                    'tag': rec.get('tag', 'latest'),
                    'kind': 'FAILOVER',
                    'remote_job': rec.get('remote_job'),
                    'failover_root': rec.get('failover_root'),
                    'at': now_iso(),
                    'last_error': rec.get('last_error')}
            (notes / ('%s-failover.json'
                      % rec.get('daemon_id', 'x'))).write_text(
                json.dumps(note, ensure_ascii=False), encoding='utf-8')
            fr = rec.get('failover_root')
            if fr:
                self.scheduler.submit_remote(
                    fr, rec.get('image'), tag=rec.get('tag', 'latest'),
                    kind='cli',
                    note='failover-of:%s' % (rec.get('remote_job')
                                             or rec.get('daemon_id')),
                    reply_to=rec.get('reply_to'))
        except Exception:
            pass

    # ------------------------------------------------------------- status
    def status(self, daemon_id=None):
        """Return one record copy, or the list of all record copies."""
        with self._lock:
            if daemon_id is None:
                return [dict(r) for r in self._records.values()]
            rec = self._records.get(daemon_id)
        if rec is None:
            raise KeyError('unknown daemon %s' % daemon_id)
        return dict(rec)

    def list_running(self):
        with self._lock:
            return [did for did, thr in self._threads.items()
                    if thr is not None and thr.is_alive()]

    # ---------------------------------------------------------- unregister
    def unregister(self, daemon_id):
        """Stop (if needed) and remove the daemon record and its thread."""
        with self._lock:
            if daemon_id not in self._records:
                raise KeyError('unknown daemon %s' % daemon_id)
            was = bool(self._running.pop(daemon_id, False))
            thr = self._threads.pop(daemon_id, None)
        if was and thr is not None:
            thr.join(timeout=10)
        with self._lock:
            self._records.pop(daemon_id, None)
            self._save_locked()
        return True


class AgentScheduler:
    """Schedule image jobs on the OS kernel scheduler + agent pool."""

    def __init__(self, root, manager=None, pcu_total=256, pool_size=16):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.manager = manager
        self._lock = threading.Lock()
        self._journal = self.root / 'jobs.jsonl'
        self._weave = None
        self.pool = None
        self.pcu = None
        self.backend = 'mini-fallback'
        self._init_weave(pcu_total, pool_size)

    def _init_weave(self, pcu_total, pool_size):
        try:
            from weave_summer_os.agent.agent_pool import (AgentPool,
                                                          AgentType)
            from weave_summer_os.kernel.scheduler import (PCUScheduler,
                                                          SchedulePolicy)
            self.pool = AgentPool(size=pool_size)
            self.pcu = PCUScheduler(pcu_total=pcu_total)
            self.SchedulePolicy = SchedulePolicy
            self.AgentType = AgentType
            self.backend = 'weave_summer_os'
        except Exception:
            self.pool = MiniPool(size=pool_size)
            self.pcu = MiniPcu(pcu_total=pcu_total)
            self.SchedulePolicy = None
            self.AgentType = None
            self.backend = 'mini-fallback'

    # ------------------------------------------------------------------ jobs
    def _log_job(self, rec):
        with self._lock:
            with open(str(self._journal), 'a', encoding='utf-8') as f:
                f.write(json.dumps(rec, ensure_ascii=False) + chr(10))

    def jobs(self):
        if not self._journal.exists():
            return []
        return [json.loads(x) for x in
                open(str(self._journal), encoding='utf-8') if x.strip()]

    def demand_for(self, kind, heavy=False):
        return KIND_DEMAND.get(kind, 4) + (HEAVY_DEMAND if heavy else 0)

    def submit(self, image_name, tag='latest', priority='NORMAL',
               owner='SYSTEM', kind='cli', heavy=False, workspace=None,
               wait=True, note='', enqueue=False):
        """Schedule one image job: pcu decision + agent pick + run."""
        import secrets
        job_id = 'job-' + secrets.token_hex(5)
        demand = self.demand_for(kind, heavy)
        pid = int(time.time_ns() % (2 ** 31))
        pol_name = PRIORITY_POLICY.get(priority, 'WAVE_MOE')
        pol = (getattr(self.SchedulePolicy, pol_name, None)
               if self.SchedulePolicy is not None else None)
        if pol is not None:
            decision = self.pcu.alloc(pid, demand, policy=pol, bitwidth=8,
                                      quantum=False)
        else:
            decision = self.pcu.alloc(pid, demand, policy=None)
        agent = self.pool.pick('shell' if self.AgentType is None
                               else self.AgentType.SHELL)
        neural = None
        try:
            if self.manager is not None:
                from .neuro import neuro_route
                jfam = {'cli': 'repo', 'server': 'image', 'watch': 'file',
                        'burst': 'image'}.get(kind, 'lib')
                neural = neuro_route(jfam, '%s:%s' % (image_name, tag),
                                     'submit')
        except Exception:
            neural = None
        rec = {'job_id': job_id, 'image': '%s:%s' % (image_name, tag),
               'priority': priority, 'owner': owner, 'kind': kind,
               'demand': demand, 'pid': pid, 'neural': neural,
               'policy': getattr(decision.policy, 'name', 'FALLBACK'),
               'pcus': len(decision.allocated_pcus),
               'agent_id': getattr(agent, 'id', None) if agent else None,
               'state': 'PENDING', 'started': now_iso(), 'note': note,
               'backend': self.backend}
        self._log_job(rec)
        if enqueue:
            rec['state'] = 'QUEUED'
            self._log_job(rec)
            return rec
        if agent is None:
            rec['state'] = 'FAILED'
            rec['reason'] = 'no idle agent'
            self._log_job(rec)
            return rec
        aid = agent.id
        if not self.pool.mark_busy(aid, job_id):
            rec['state'] = 'FAILED'
            rec['reason'] = 'agent busy'
            self._log_job(rec)
            return rec
        if wait:
            self._execute(rec, aid, tag, workspace)
        else:
            threading.Thread(target=self._execute, args=(rec, aid, tag,
                                                         workspace),
                             daemon=True).start()
        return rec

    def _execute(self, rec, aid, tag, workspace):
        t0 = time.time()
        try:
            reg = self.manager.images() if self.manager else None
            if reg is None:
                from .images import ImageRegistry
                reg = ImageRegistry(self.root / 'registry')
            out = reg.run(rec['image'].split(':')[0], tag=tag,
                          workspace=workspace or str(Path.cwd()))
            ok = out.get('status') == 'DEPLOYED'
            rec.update({'state': 'DEPLOYED' if ok else 'FAILED',
                        'exit': out.get('exit'),
                        'finished': now_iso(),
                        'wall_s': round(time.time() - t0, 2),
                        'run_id': out.get('run_id')})
        except Exception as e:
            ok = False
            rec.update({'state': 'FAILED', 'reason': str(e)[:200],
                        'finished': now_iso()})
        self.pool.mark_idle(aid, ok, (time.time() - t0) * 1000.0)
        self._log_job(rec)


    # ------------------------------------------- B3 multi-machine (v0.14)
    def register_node(self, node_id, meta=None):
        """B3: register this scheduler as a cluster node (per-root node
        registry with heartbeat timestamps)."""
        nd = self.root / 'nodes'
        nd.mkdir(parents=True, exist_ok=True)
        rec = {'node_id': str(node_id), 'meta': dict(meta or {}),
               'heartbeat_ts': time.time(),
               'heartbeat': now_iso(), 'registered': now_iso()}
        (nd / ('%s.json' % str(node_id))).write_text(
            json.dumps(rec, ensure_ascii=False), encoding='utf-8')
        return rec

    def heartbeat(self, node_id, meta=None):
        """B3: refresh a node heartbeat (a live node proves it polls)."""
        nd = self.root / 'nodes'
        nd.mkdir(parents=True, exist_ok=True)
        p = nd / ('%s.json' % str(node_id))
        try:
            rec = json.loads(p.read_text(encoding='utf-8'))
        except Exception:
            rec = {'node_id': str(node_id), 'meta': {}}
        rec.update({'node_id': str(node_id),
                    'meta': dict(meta or rec.get('meta') or {}),
                    'heartbeat_ts': time.time(),
                    'heartbeat': now_iso()})
        p.write_text(json.dumps(rec, ensure_ascii=False), encoding='utf-8')
        return rec

    def nodes(self):
        """B3: list registered cluster nodes of this scheduler."""
        nd = self.root / 'nodes'
        out = []
        if nd.is_dir():
            for f in sorted(nd.glob('*.json')):
                try:
                    out.append(json.loads(f.read_text(encoding='utf-8')))
                except Exception:
                    continue
        return out

    def node_health(self, node_id, stale_s=30.0):
        """B3: node health probe - heartbeat must be fresher than stale_s."""
        p = self.root / 'nodes' / ('%s.json' % str(node_id))
        if not p.is_file():
            return {'node_id': str(node_id), 'healthy': False,
                    'reason': 'unknown-node'}
        try:
            rec = json.loads(p.read_text(encoding='utf-8'))
        except Exception:
            return {'node_id': str(node_id), 'healthy': False,
                    'reason': 'unreadable'}
        age = time.time() - float(rec.get('heartbeat_ts') or 0.0)
        return {'node_id': str(node_id),
                'healthy': bool(age <= float(stale_s)),
                'age_s': round(age, 2),
                'heartbeat': rec.get('heartbeat')}

    def submit_remote(self, dest_root, image_name, tag='latest',
                      priority='NORMAL', owner='SYSTEM', kind='cli',
                      note='', reply_to=None, service=False,
                      interval_s=2.0, failover_root=None,
                      max_restarts=1):
        """B3: cross-machine job submission via the remote-executor
        protocol (papercrane.remote-executor.v1). Writes one request
        envelope into <dest_root>/sched/imports; the destination node
        executes it in poll_remote_imports and (when reply_to is set)
        writes a result ack back to <reply_to>/sched/results.
        service=True additionally declares a long-running service for the
        destination AgentDaemon (watch supervision + remote failover)."""
        req = make_remote_envelope(
            image_name, tag=tag, priority=priority, owner=owner,
            kind=kind, note=note, reply_to=reply_to, service=service,
            interval_s=interval_s, failover_root=failover_root,
            max_restarts=max_restarts)
        imp = Path(dest_root) / 'sched' / 'imports'
        imp.mkdir(parents=True, exist_ok=True)
        (imp / ('%d-%s.json' % (time.time_ns(), req['job_id']))).write_text(
            json.dumps(req, ensure_ascii=False), encoding='utf-8')
        return req['job_id']

    def _ack_remote(self, reply_to, req, state, extra=None):
        """Write a result ack for one remote-executor request back to the
        source store (<reply_to>/sched/results/<job_id>.json)."""
        try:
            if not reply_to:
                return None
            rd = Path(reply_to) / 'sched' / 'results'
            rd.mkdir(parents=True, exist_ok=True)
            ack = {'protocol': 'papercrane.remote-executor.v1',
                   'job_id': req.get('job_id'), 'state': state,
                   'finished': now_iso()}
            if extra:
                ack.update(extra)
            (rd / ('%s.json' % req.get('job_id'))).write_text(
                json.dumps(ack, ensure_ascii=False), encoding='utf-8')
            return ack
        except Exception:
            return None

    def execute_remote_envelope(self, req, workspace=None, write_ack=True):
        """B3: execute ONE remote-executor envelope on this node. Plain
        jobs run on the local pool; service envelopes register a watch
        daemon (supervision + failover). write_ack=True writes the result
        ack back to the envelope reply_to store. Shared by the file
        handshake (poll_remote_imports) and the HTTP RPC transport
        (papercrane.unified.remote.NodeRpcServer) - same semantics,
        different transport."""
        if req.get('service'):
            did = self.daemon().register(
                req.get('image'), tag=req.get('tag', 'latest'),
                kind='watch',
                interval_s=req.get('interval_s', 2.0),
                restart=True,
                max_restarts=req.get('max_restarts', 1),
                backoff_base_s=0.2, workspace=workspace,
                failover_root=req.get('failover_root'),
                remote_job=req.get('job_id'),
                reply_to=req.get('reply_to'))
            self.daemon().start(did)
            rec = {'state': 'SERVICE-REGISTERED',
                   'daemon': did, 'job_id': req.get('job_id')}
            ack_state = rec['state']
            ack_extra = {'daemon': did}
        else:
            rec = self.submit(
                req.get('image'), tag=req.get('tag', 'latest'),
                priority=req.get('priority', 'NORMAL'),
                owner=req.get('owner', 'SYSTEM'),
                kind=req.get('kind', 'cli'),
                workspace=workspace,
                note='remote:' + req.get('job_id', ''))
            ack_state = rec.get('state')
            ack_extra = {'exit': rec.get('exit'),
                         'wall_s': rec.get('wall_s')}
        if write_ack:
            self._ack_remote(req.get('reply_to'), req, ack_state,
                             ack_extra)
        return rec

    def poll_remote_imports(self, workspace=None, clear=True, node_id=None):
        """B3: execute queued remote requests on this node (file
        handshake transport). Plain jobs run on the local pool; service
        requests are registered into the local AgentDaemon. Each v1
        request with reply_to gets a result ack written into the source
        store."""
        if node_id:
            try:
                self.heartbeat(node_id)
            except Exception:
                pass
        imp = self.root / 'imports'
        out = []
        if imp.is_dir():
            for f in sorted(imp.glob('*.json')):
                try:
                    req = json.loads(f.read_text(encoding='utf-8'))
                except Exception as e:
                    out.append({'error': str(e)[:120], 'file': f.name})
                    if clear:
                        try:
                            f.unlink()
                        except Exception:
                            pass
                    continue
                try:
                    out.append(self.execute_remote_envelope(
                        req, workspace=workspace, write_ack=True))
                except Exception as e:
                    out.append({'error': str(e)[:120], 'file': f.name})
                if clear:
                    try:
                        f.unlink()
                    except Exception:
                        pass
        return out

    def collect_remote_results(self, clear=True):
        """B3: collect result acks written back by remote executor nodes."""
        rd = self.root / 'results'
        out = []
        if rd.is_dir():
            for f in sorted(rd.glob('*.json')):
                try:
                    out.append(json.loads(f.read_text(encoding='utf-8')))
                except Exception:
                    continue
                if clear:
                    try:
                        f.unlink()
                    except Exception:
                        pass
        return out
    def snapshot(self):
        jobs = self.jobs()
        by_state = {}
        for j in jobs:
            by_state[j['state']] = by_state.get(j['state'], 0) + 1
        pool = self.pool.stats()
        if 'total_completed' in pool:  # weave_summer_os naming
            pool['completed'] = pool['total_completed']
            pool['failed'] = pool['total_failed']
        return {'backend': self.backend, 'jobs': len(jobs),
                'by_state': by_state, 'pool': pool,
                'pcu_free': self.pcu.free_count()}

    def plan_from_manifest(self, manifest_path, owner='SYSTEM', execute=False,
                           workspace=None):
        """Turn os_app_deploy apps into scheduled jobs (enqueue only)."""
        mp = Path(manifest_path)
        data = json.loads(mp.read_text(encoding='utf-8'))
        plan = []
        for app in data.get('apps', []):
            rec = self.submit(app.get('id'), tag='os',
                              priority='HIGH' if app.get('heavy') else 'NORMAL',
                              owner=owner, kind=app.get('kind', 'cli'),
                              heavy=bool(app.get('heavy')), enqueue=True,
                              workspace=workspace,
                              note=app.get('note', ''))
            plan.append(rec)
        return plan

    # ------------------------------------------------------------ daemons
    def daemon(self, root=None):
        """Return the (cached) AgentDaemon supervising this scheduler's
        long-running watch/burst image jobs."""
        with self._lock:
            d = getattr(self, '_daemon', None)
            if d is None:
                d = AgentDaemon(self, root=root)
                self._daemon = d
            return d