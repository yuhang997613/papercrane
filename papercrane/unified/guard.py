# guard.py - agent one-to-one fixed-point tracking, library management and
# fingerprint management unified on the smart agent pool (weave_summer_os
# AgentPool reused; bundled mini fallback when unavailable).
# Every binding owns exactly one pool agent; each poll runs the agent,
# compares against the baseline (fixed point), records a timeline, and
# feeds the user habit fingerprint store.
from __future__ import annotations
import json
import threading
import time
from pathlib import Path

from ._util import write_json, read_json, now_iso

KINDS = ('file', 'repo', 'image', 'lib')


class GuardError(Exception):
    pass


class AgentGuard:
    """Bind one smart-pool agent per tracked target."""

    def __init__(self, manager, root=None, pool_size=12):
        self.mgr = manager
        self.root = Path(root) if root else manager.root / 'guard'
        (self.root / 'bindings').mkdir(parents=True, exist_ok=True)
        self._bfile = self.root / 'bindings.json'
        self._hist = self.root / 'history.jsonl'
        self._lock = threading.RLock()
        self.pool = None
        self.AgentType = None
        self.backend = 'mini-fallback'
        self._habit_cache = {}
        self._init_pool(pool_size)

    def _init_pool(self, size):
        try:
            from weave_summer_os.agent.agent_pool import AgentPool, AgentType
            self.pool = AgentPool(size=size)
            self.AgentType = AgentType
            self.backend = 'weave_summer_os'
        except Exception:
            from .agentsched import MiniPool
            self.pool = MiniPool(size=size)
            self.AgentType = None
            self.backend = 'mini-fallback'

    def _agent_type(self):
        if self.AgentType is not None:
            return self.AgentType.FS
        return 'fs'

    def _load(self):
        return read_json(self._bfile, {}) or {}

    def _save(self, bindings):
        write_json(self._bfile, bindings)

    def _log_history(self, rec):
        with self._lock:
            with open(str(self._hist), 'a', encoding='utf-8') as f:
                f.write(json.dumps(rec, ensure_ascii=False) + chr(10))

    def history(self, binding_id=None, n=20):
        rows = []
        if self._hist.exists():
            rows = [json.loads(x) for x in
                    open(str(self._hist), encoding='utf-8') if x.strip()]
        if binding_id is not None:
            rows = [x for x in rows if x.get('id') == binding_id]
        return rows[-n:]

    def _resolve_file(self, target):
        if ':' not in target:
            raise GuardError('file target must be REPO:rel')
        repo, rel = target.split(':', 1)
        r = self.mgr.repo(repo, create=False)
        f = (r.work / rel).resolve()
        if not str(f).startswith(str(r.work.resolve())):
            raise GuardError('escape denied: ' + rel)
        import hashlib
        out = {'kind': 'file', 'repo': repo, 'rel': rel, 'exists': False,
               'hash': None, 'size': None, 'preview': ''}
        if f.is_file():
            data = f.read_bytes()
            out['exists'] = True
            out['hash'] = hashlib.sha256(data).hexdigest()
            out['size'] = len(data)
            out['preview'] = data.decode('utf-8', 'replace')[:4000]
        return out

    def _resolve_repo(self, target):
        r = self.mgr.repo(target, create=False)
        if not (r.pc / 'HEAD').exists():
            raise GuardError('no repo: ' + target)
        st = r.status()
        out = {'kind': 'repo', 'repo': target, 'head': st.get('head'),
               'branch': st.get('branch')}
        out['changed'] = len(st.get('changed', []) or [])
        return out

    def _resolve_image(self, target):
        if '@' not in target:
            target = target + '@latest'
        name, tag = target.split('@', 1)
        rec = self.mgr.images().get(name, tag)
        if rec is None:
            raise GuardError('no image: ' + target)
        return {'kind': 'image', 'image': target, 'image_id': rec.image_id}

    def _resolve_lib(self, target):
        if target not in ('repos', 'images'):
            raise GuardError('lib scope must be repos|images')
        entries = []
        if target == 'repos':
            entries = sorted(p.name for p in self.mgr.repos_root.iterdir()
                             if p.is_dir())
        else:
            entries = sorted(p.stem for p in
                             (self.mgr.images_root / 'images').glob('*.json'))
        return {'kind': 'lib', 'scope': target, 'entries': entries}

    def _baseline(self, kind, target):
        if kind == 'file':
            return self._resolve_file(target)
        if kind == 'repo':
            return self._resolve_repo(target)
        if kind == 'image':
            return self._resolve_image(target)
        return self._resolve_lib(target)

    def attach(self, kind, target, user='ADMIN', note=''):
        """Create one binding owning one pool agent (agent one-to-one)."""
        import secrets
        if kind not in KINDS:
            raise GuardError('kind must be one of ' + str(KINDS))
        bl = self._baseline(kind, target)
        bindings = self._load()
        bid = 'gb-' + secrets.token_hex(5)
        agent_id = self.pool.register(self._agent_type())
        binding = {'id': bid, 'kind': kind, 'target': target, 'user': user,
                   'agent_id': agent_id, 'baseline': bl, 'note': note,
                   'created': now_iso(), 'last': None}
        bindings[bid] = binding
        self._save(bindings)
        hist = {'id': bid, 'kind': kind, 'target': target, 'ts': now_iso(),
                'event': 'attach', 'ok': True, 'changed': False,
                'detail': 'attached', 'agent': agent_id}
        self._log_history(hist)
        return binding


    def attach(self, kind, target, user='ADMIN', note='', protected=False,
               on_drift='log', neural=True):
        """Attach with policy: on_drift log|alert, protected, neural."""
        import secrets
        if kind not in KINDS:
            raise GuardError('kind must be one of ' + str(KINDS))
        if on_drift not in ('log', 'alert'):
            raise GuardError('on_drift must be log|alert')
        bl = self._baseline(kind, target)
        bindings = self._load()
        bid = 'gb-' + secrets.token_hex(5)
        agent_id = self.pool.register(self._agent_type())
        binding = {'id': bid, 'kind': kind, 'target': target, 'user': user,
                   'agent_id': agent_id, 'baseline': bl, 'note': note,
                   'created': now_iso(), 'last': None, 'protected': protected,
                   'on_drift': on_drift, 'neural': bool(neural),
                   'counters': {'polls': 0, 'drifts': 0, 'alerts': 0}}
        bindings[bid] = binding
        self._save(bindings)
        hist = {'id': bid, 'kind': kind, 'target': target, 'ts': now_iso(),
                'event': 'attach', 'ok': True, 'changed': False,
                'detail': 'attached', 'agent': agent_id,
                'protected': protected, 'on_drift': on_drift}
        self._log_history(hist)
        return binding


    def attach(self, kind, target, user='ADMIN', note='', protected=False,
               on_drift='log', neural=True, slo_pct=None, telemetry=False,
               actions=None):
        """Attach with policy: on_drift log|alert, actions snapshot etc."""
        import secrets
        if kind not in KINDS:
            raise GuardError('kind must be one of ' + str(KINDS))
        if on_drift not in ('log', 'alert'):
            raise GuardError('on_drift must be log|alert')
        bl = self._baseline(kind, target)
        bindings = self._load()
        bid = 'gb-' + secrets.token_hex(5)
        agent_id = self.pool.register(self._agent_type())
        binding = {'id': bid, 'kind': kind, 'target': target, 'user': user,
                   'agent_id': agent_id, 'baseline': bl, 'note': note,
                   'created': now_iso(), 'last': None, 'protected': protected,
                   'on_drift': on_drift, 'neural': bool(neural),
                   'slo_pct': slo_pct, 'telemetry': bool(telemetry),
                   'actions': list(actions or []),
                   'slo_breach': False, 'profile': {'drift_hours': []},
                   'counters': {'polls': 0, 'drifts': 0, 'alerts': 0,
                                'snapshots': 0}}
        bindings[bid] = binding
        self._save(bindings)
        hist = {'id': bid, 'kind': kind, 'target': target, 'ts': now_iso(),
                'event': 'attach', 'ok': True, 'changed': False,
                'detail': 'attached', 'agent': agent_id,
                'protected': protected, 'on_drift': on_drift,
                'slo_pct': slo_pct}
        self._log_history(hist)
        return binding

    def snapshots(self, binding_id=None):
        """List snapshot artifacts taken by the snapshot action."""
        sd = self.root / 'snapshots'
        out = []
        if sd.is_dir():
            for f in sorted(sd.glob('*.json')):
                try:
                    rec = json.loads(f.read_text(encoding='utf-8'))
                except Exception:
                    rec = {'file': f.name}
                if binding_id is None or rec.get('id') == binding_id:
                    out.append(rec)
        return out

    def _snapshot(self, binding, status, detail):
        """Persist current state before re-anchor (rollback point)."""
        try:
            sd = self.root / 'snapshots'
            sd.mkdir(parents=True, exist_ok=True)
            import time as _t
            name = '%s-%d.json' % (binding['id'], _t.time_ns())
            rec = {'id': binding['id'], 'kind': binding['kind'],
                   'target': binding['target'], 'ts': now_iso(),
                   'status': status, 'detail': detail[:200],
                   'state': binding.get('baseline', {})}
            (sd / name).write_text(json.dumps(rec, ensure_ascii=False),
                                   encoding='utf-8')
            return name
        except Exception:
            return None

    def _telemetry(self, binding, status, changed, neural):
        """Push poll summary to the guard-telemetry queue."""
        try:
            q = self.mgr.queue('guard-telemetry')
            q.put({'binding': binding['id'], 'kind': binding['kind'],
                   'target': binding['target'], 'status': status[:40],
                   'changed': bool(changed), 'ts': now_iso(),
                   'neural': (neural or {}).get('used')})
            return True
        except Exception:
            return False

    def _audit_drift(self, binding, status, detail):
        """Protected drift reaches the security kernel audit trail."""
        try:
            if self.mgr.sec is not None and binding.get('protected'):
                tok = self.mgr.subject or self.mgr.sec.token('SYSTEM')
                self.mgr.sec.note(tok, 'guard.drift',
                                  otype='file:' + str(binding['kind']),
                                  name=str(binding['target'])[:80],
                                  extra={'status': status[:40],
                                         'detail': detail[:120]})
        except Exception:
            pass

    def _time_profile(self, binding, changed):
        """Off-schedule detection from the per-target drift-hour profile."""
        try:
            if not changed or binding['kind'] != 'file':
                return ''
            import time as _t
            hour = _t.localtime().tm_hour
            prof = binding.setdefault('profile', {'drift_hours': []})
            hist = prof.setdefault('drift_hours', [])
            if len(hist) >= 3:
                lo = min(hist[-3:])
                hi = max(hist[-3:])
                span = min((hi - lo) % 24, (lo - hi) % 24)
                if lo <= hi:
                    inside = lo <= hour <= hi
                else:
                    inside = hour >= lo or hour <= hi
                if span >= 6 and not inside:
                    prof['last_off_schedule'] = now_iso()
                    return ' off-schedule'
            hist.append(hour)
            hist[:] = hist[-8:]
            return ''
        except Exception:
            return ''
    def rebind(self, binding_id):
        """Migrate a binding to a fresh pool agent (health routing)."""
        bindings = self._load()
        b = bindings.get(binding_id)
        if b is None:
            raise GuardError('no binding: ' + binding_id)
        old = b.get('agent_id')
        b['agent_id'] = self.pool.register(self._agent_type())
        self._save(bindings)
        try:
            self.pool.unregister(old)
        except Exception:
            pass
        hist = {'id': binding_id, 'ts': now_iso(), 'event': 'rebind',
                'ok': True, 'changed': False, 'detail': 'agent migrated',
                'agent': b['agent_id'], 'old_agent': old}
        self._log_history(hist)
        return b


    def autopoll_worker(self, interval_s=1.0, binding_id=None):
        """Resident subprocess worker via cli guard autopoll --wait."""
        import os as _os
        import subprocess
        import sys
        repo_root = Path(__file__).resolve().parents[2]
        env = dict(_os.environ)
        env['PYTHONPATH'] = str(repo_root) + _os.pathsep + env.get(
            'PYTHONPATH', '')
        argv = [sys.executable, '-X', 'utf8', '-m',
                'papercrane.unified.cli', 'guard', 'autopoll', '--wait',
                '--interval', str(interval_s)]
        if binding_id:
            argv += ['--binding', binding_id]
        argv += ['--store', str(self.mgr.root)]
        proc = subprocess.Popen(argv, env=env, cwd=str(repo_root))
        wrec = {'pid': proc.pid, 'interval_s': interval_s,
                'binding_id': binding_id, 'started': now_iso()}
        write_json(self.root / 'worker.json', wrec)
        return {'pid': proc.pid, 'running': True}

    def autopoll_worker_stop(self):
        """Signal worker stop (marker) and terminate the process."""
        import os as _os
        rec = read_json(self.root / 'worker.json', {}) or {}
        pid = rec.get('pid')
        try:
            (self.root / 'autopoll.stop').write_text('1', encoding='utf-8')
        except OSError:
            pass
        stopped = False
        if pid:
            try:
                _os.kill(int(pid), 9)
                stopped = True
            except OSError:
                stopped = False
        try:
            (self.root / 'worker.json').unlink()
        except OSError:
            pass
        self.autopoll_stop()
        return stopped
    # ------------------------------------------------------- drift grading
    def _drift_level(self, binding, cur):
        """File drift grading: minor/major/rewrite by preview similarity."""
        try:
            import difflib
            old_txt = binding.get('baseline', {}).get('preview', '')
            new_txt = cur.get('preview', '')
            if not old_txt or not new_txt:
                return 'changed'
            ratio = difflib.SequenceMatcher(None, old_txt, new_txt).ratio()
            if ratio >= 0.85:
                return 'minor'
            if ratio >= 0.5:
                return 'major'
            return 'rewrite'
        except Exception:
            return 'changed'

    def _causal(self, binding):
        """Best-effort cause annotation for library drift."""
        try:
            if binding['kind'] == 'repo':
                r = self.mgr.repo(binding['target'], create=False)
                lg = r.log()
                if lg:
                    return 'msg=' + str(lg[0].get('message', ''))[:48]
            if binding['kind'] == 'image':
                reg = self.mgr.images()
                ps = reg.ps() or []
                if ps:
                    last = ps[-1]
                    return 'last_run=' + str(last.get('status', ''))
        except Exception:
            pass
        return ''

    def _neural_note(self, binding, status, detail):
        """Padmakali/LOTO neural-chain annotation + trained expert score."""
        try:
            if not binding.get('neural'):
                return None
            from .neuro import neuro_route, expert_score
            cnt = binding.get('counters', {})
            polls = max(cnt.get('polls', 0), 1)
            rate = 1.0 * cnt.get('drifts', 0) / polls
            out = neuro_route(binding['kind'], binding['target'],
                              status or 'poll', detail[:60])
            try:
                stxt = str(status)
                if 'rewrite' in stxt:
                    delta = 0.95
                elif 'major' in stxt:
                    delta = 0.65
                elif 'minor' in stxt:
                    delta = 0.35
                else:
                    delta = 0.0 if 'drift' not in stxt else 0.6
                sc = expert_score(binding['kind'], rate=rate,
                                  protected=bool(binding.get('protected')),
                                  idx=min(1.0, polls / 100.0), delta=delta)
                if sc.get('ok'):
                    out['expert'] = sc
            except Exception:
                pass
            return out
        except Exception:
            return None

    def _alert(self, binding, status, detail):
        """Publish drift to the guard-alerts queue (event bus unification)."""
        try:
            if binding.get('on_drift') == 'alert' and binding.get('last', {}).get(
                    'changed'):
                q = self.mgr.queue('guard-alerts')
                qh = None
                try:
                    qh = self.mgr.ledger().last_state_hash()
                except Exception:
                    pass
                q.put({'binding': binding['id'], 'kind': binding['kind'],
                       'target': binding['target'], 'status': status,
                       'detail': detail[:200], 'ts': now_iso(),
                       'quantum_anchor': qh})
                return True
        except Exception:
            pass
        return False
    def _check(self, binding):
        """Compare current state with the fixed-point baseline."""
        kind = binding['kind']
        target = binding['target']
        cur = self._baseline(kind, target)
        base = binding.get('baseline', {})
        if kind == 'file':
            if not cur.get('exists'):
                return cur, True, 'file missing', 'gone'
            if not base.get('exists'):
                return cur, True, 'file appeared', 'created'
            if cur.get('hash') != base.get('hash'):
                d = (str(base.get('hash'))[:8] + '->' + str(cur['hash'])[:8])
                return cur, True, 'content drift', d
            return cur, False, 'stable', ''
        if kind == 'repo':
            if cur.get('head') != base.get('head'):
                d = (str(base.get('head'))[:10] + '->' + str(cur['head'])[:10])
                return cur, True, 'head moved', d
            if cur.get('changed') != base.get('changed'):
                d = '%s->%s' % (base.get('changed'), cur.get('changed'))
                return cur, True, 'worktree changed', d
            return cur, False, 'stable', ''
        if kind == 'image':
            if cur.get('image_id') != base.get('image_id'):
                d = (str(base.get('image_id'))[:8] + '->'
                     + str(cur.get('image_id'))[:8])
                return cur, True, 'image changed or removed', d
            return cur, False, 'stable', ''
        base_e = base.get('entries', [])
        cur_e = cur.get('entries', [])
        if cur_e != base_e:
            added = sorted(set(cur_e) - set(base_e))
            removed = sorted(set(base_e) - set(cur_e))
            d = '+%s -%s' % (','.join(added[:5]), ','.join(removed[:5]))
            return cur, True, 'inventory drift', d
        return cur, False, 'stable', ''


    def poll(self, binding_id=None):
        """Run bound agents; each agent polls its own fixed point.
        Enriched: drift grading, cause annotation, protected marker,
        neural-chain note, alert publishing, per-binding counters."""
        bindings = self._load()
        targets = [binding_id] if binding_id else list(bindings.keys())
        out = []
        for bid in targets:
            binding = bindings.get(bid)
            if binding is None:
                raise GuardError('no binding: ' + bid)
            agent = binding.get('agent_id')
            t0 = time.time()
            try:
                self.pool.mark_busy(agent, bid)
            except Exception:
                pass
            ok = True
            changed = False
            status = 'stable'
            detail = ''
            cur = None
            try:
                cur, changed, status, detail = self._check(binding)
                if (ok and changed and binding['kind'] == 'file'
                        and status == 'content drift'):
                    level = self._drift_level(binding, cur)
                    status = 'content drift:' + level
                    detail = detail + ' level=' + level
                if changed:
                    cause = self._causal(binding)
                    if cause:
                        detail = detail + ' cause=' + cause
                    if binding.get('protected'):
                        detail = '[PROTECTED] ' + detail
            except Exception as e:
                ok = False
                changed = True
                status = 'error'
                detail = str(e)[:200]
            dur = (time.time() - t0) * 1000.0
            try:
                self.pool.mark_idle(agent, ok and not changed, dur)
            except Exception:
                pass
            counters = binding.setdefault('counters',
                                          {'polls': 0, 'drifts': 0,
                                           'alerts': 0, 'snapshots': 0})
            counters['polls'] = counters.get('polls', 0) + 1
            if changed:
                counters['drifts'] = counters.get('drifts', 0) + 1
                import time as _tq
                hq = _tq.localtime().tm_hour
                prof_q = binding.setdefault('profile', {'drift_hours': []})
                prof_q.setdefault('hour_counts', {})
                prof_q['hour_counts'][str(hq)] = prof_q['hour_counts'].get(
                    str(hq), 0) + 1
                off = self._time_profile(binding, True)
                if off:
                    detail = detail + off
                if self.mgr.sec is not None and binding.get('protected'):
                    self._audit_drift(binding, status, detail)
                if 'snapshot' in (binding.get('actions') or []):
                    name = self._snapshot(binding, status, detail)
                    if name:
                        counters['snapshots'] = counters.get('snapshots', 0) + 1
                        detail = detail + ' snap=' + name[:26]
            if binding.get('slo_pct') is not None and counters.get('polls'):
                rate = 100.0 * counters.get('drifts', 0) / counters['polls']
                if rate > float(binding['slo_pct']):
                    binding['slo_breach'] = True
                    status = status + ' slo-breach(%.0f%%)' % rate
            if ok and changed and cur:
                binding['baseline'] = cur
            neural = None
            if ok:
                neural = self._neural_note(binding, status, detail)
            risk = self._risk(binding, status, changed)
            if changed and 'rule=' in detail and risk.get('expert') is not None:
                if risk['expert'] < 0.3:
                    detail = detail + ' conflict=rule-vs-neural'
                    risk['conflict'] = True
            if risk.get('triple_high') and binding.get('protected'):
                if self.mgr.sec is not None:
                    self._audit_drift(binding, 'TRIPLE-HIGH', detail)
                if binding.get('on_drift') == 'log':
                    binding['on_drift'] = 'alert'
            binding['last'] = {'ts': now_iso(), 'ok': ok, 'changed': changed,
                               'status': status, 'detail': detail,
                               'neural': neural, 'risk': risk}
            self._save(bindings)
            hist = {'id': bid, 'kind': binding['kind'],
                    'target': binding['target'], 'ts': now_iso(),
                    'event': 'poll', 'ok': ok, 'changed': changed,
                    'status': status, 'detail': detail, 'agent': agent,
                    'neural': neural, 'polls': counters.get('polls')}
            self._log_history(hist)
            if self._alert(binding, status, detail):
                counters['alerts'] = counters.get('alerts', 0) + 1
                self._save(bindings)
            if binding.get('telemetry'):
                self._telemetry(binding, status, changed, neural)
            suffix = self._apply_rules(binding, status, detail)
            if suffix:
                detail = detail + (' ' + suffix if detail else suffix)
                binding['last']['detail'] = detail
                self._save(bindings)
            self._ledger_note(binding, status, changed, neural)
            self._note_habit(binding, changed)
            out.append(binding)
        return out


    def export(self, binding_id=None, path=None):
        """Forensic evidence bundle: bindings + history + snapshots +
        neural inventory + audit tail (protected)."""
        import zipfile
        bundle = {'tool': 'papercrane.unified.guard', 'exported': now_iso(),
                  'bindings': self.status(binding_id),
                  'history': self.history(binding_id, n=500),
                  'snapshots': self.snapshots(binding_id)}
        try:
            from .neuro import inventory
            bundle['neural_inventory'] = inventory()
        except Exception:
            bundle['neural_inventory'] = {'ok': False}
        if self.mgr.sec is not None:
            try:
                bundle['audit_tail'] = self.mgr.sec.audit_tail(200)
            except Exception:
                pass
        blob = json.dumps(bundle, ensure_ascii=False, indent=1).encode('utf-8')
        if path is None:
            path = self.root / ('guard_export_' + now_iso().replace(':', '-')
                                + '.json')
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        if str(path).endswith('.zip'):
            with zipfile.ZipFile(str(path), 'w',
                                 zipfile.ZIP_DEFLATED) as zf:
                zf.writestr('guard_export.json', blob.decode('utf-8'))
        else:
            path.write_bytes(blob)
        return {'path': str(path), 'bytes': len(blob),
                'bindings': len(bundle.get('bindings', {}) or {})}

    def kpi(self):
        """Daily governance KPI from current bindings."""
        b = self._load()
        polls = sum(x.get('counters', {}).get('polls', 0) for x in b.values())
        drifts = sum(x.get('counters', {}).get('drifts', 0) for x in b.values())
        alerts = sum(x.get('counters', {}).get('alerts', 0) for x in b.values())
        snaps = sum(x.get('counters', {}).get('snapshots', 0)
                    for x in b.values())
        breach = sum(1 for x in b.values() if x.get('slo_breach'))
        prot = sum(1 for x in b.values() if x.get('protected'))
        neuro = {}
        for x in b.values():
            n = (x.get('last') or {}).get('neural') or {}
            used = n.get('used', 'none')
            neuro[used] = neuro.get(used, 0) + 1
        return {'bindings': len(b), 'polls': polls, 'drifts': drifts,
                'drift_rate_pct': round(100.0 * drifts / max(polls, 1), 2),
                'alerts': alerts, 'snapshots': snaps, 'slo_breaches': breach,
                'protected': prot, 'neural_used': neuro}

    def kpi_ledger(self):
        """D2: snapshot KPI into the quantum ledger + return recent rows."""
        try:
            led = self.mgr.ledger()
            k = self.kpi()
            led.append('kpi', 'guard', 'snapshot', status='kpi',
                       changed=False, extra={str(x): k[x] for x in
                                             ('polls', 'drifts', 'alerts')})
            return {'snapshotted': True, 'kpi': k,
                    'ledger_rows': len(led.read(2))}
        except Exception as e:
            return {'snapshotted': False, 'error': str(e)[:100]}

    def corpus(self, path=None):
        """Guard event corpus (LOTO-style training feedstock)."""
        rows = self.history(None, n=2000)
        lines = []
        for x in rows:
            lines.append('%s|%s|%s|%s|%s' % (x.get('kind', '-'),
                                             str(x.get('target', ''))[:60],
                                             x.get('event', 'poll'),
                                             x.get('status', 'poll'),
                                             x.get('changed', False)))
        try:  # A2: merge quantum ledger rows into the corpus
            lrows = self.mgr.ledger().read(500)
            for x in lrows:
                if isinstance(x, dict):
                    lines.append('%s|%s|%s|%s|%s|ent=%s' % (
                        x.get('kind', '-'),
                        str(x.get('target', ''))[:60], 'ledger',
                        x.get('status', 'poll'), x.get('changed', False),
                        x.get('_entropy', '')))
        except Exception:
            pass
        if path is None:
            cd = self.root / 'corpus'
            cd.mkdir(parents=True, exist_ok=True)
            path = cd / 'guard_events.jsonl'
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(chr(10).join(lines) + chr(10), encoding='utf-8')
        return {'path': str(path), 'rows': len(lines)}

    def predict(self, binding_id=None, horizon=1):
        """Drift predictor: GRU manifold expert first, logistic fallback."""
        try:
            from .neuro import manifold_predict
            from collections import defaultdict
            rows_all = self.history(None, n=500)
            per = defaultdict(list)
            for x in rows_all:
                per[x.get('id', '?')].append(x)
            ids = [binding_id] if binding_id else sorted(per.keys())
            outm = {}
            used = False
            for bid in ids:
                hs = per.get(bid, [])
                if not hs:
                    continue
                kind = (self.status(bid) or {}).get('kind', 'file')
                try:
                    from .neuro import quantum_stats_from_ledger
                    qs = quantum_stats_from_ledger(self.mgr, kind)
                except Exception:
                    qs = None
                mp = manifold_predict(kind, hs, quantum_stats=qs)
                if mp.get('ok'):
                    used = True
                    outm[bid] = {'ok': True, 'prob': mp['drift_prob'],
                                 'samples': mp['samples'], 'arch': 'gru',
                                 'horizon': horizon}
            if used:
                return outm
        except Exception:
            pass
        import numpy as _np
        rows = self.history(None, n=500)
        from collections import defaultdict
        per = defaultdict(list)
        for x in rows:
            per[x.get('id', '?')].append(x)
        ids = [binding_id] if binding_id else sorted(per.keys())
        out = {}
        for bid in ids:
            hs = per.get(bid, [])
            if len(hs) < 4:
                out[bid] = {'ok': False, 'note': 'insufficient history',
                            'prob': None}
                continue
            feats = []
            labels = []
            import time as _t
            for i, h in enumerate(hs):
                feats.append([i, 0.0, 0.0])
                labels.append(1.0 if h.get('changed') else 0.0)
            X = _np.asarray(feats, dtype=float)
            y = _np.asarray(labels, dtype=float)
            X[:, 1] = y.cumsum() / _np.arange(1, len(y) + 1)
            hour = _t.localtime().tm_hour
            X[:, 2] = float(hour) / 24.0
            w = _np.zeros(3)
            for _ in range(40):
                p = 1.0 / (1.0 + _np.exp(-X.dot(w).clip(-30, 30)))
                grad = X.T.dot(p - y)
                w -= 0.05 * grad
            nxt = _np.array([float(len(hs)), float(y.mean()),
                             float(hour) / 24.0])
            prob = 1.0 / (1.0 + _np.exp(-nxt.dot(w).clip(-30, 30)))
            out[bid] = {'ok': True, 'prob': round(float(prob), 4),
                        'samples': len(hs), 'horizon': horizon}
        return out


    # ------------------------------------------- risk/federation/teams
    def _risk(self, binding, status, changed):
        """Fuse drift level x neural expert prob x habit/session novelty."""
        try:
            level = 0
            st = str(status)
            if 'minor' in st:
                level = 1
            if 'major' in st:
                level = 2
            if 'rewrite' in st:
                level = 3
            neural = (binding.get('last') or {}).get('neural') or {}
            exp = float((neural.get('expert') or {}).get(
                        'drift_prob', 0.0))
            nov = 0.0
            sess = 0.0
            try:
                hf = self._habit(binding.get('user', 'ADMIN'))
                nv, _an = hf.novelty_of('guard_poll',
                                        otype=binding['kind'])
                nov = float(nv)
            except Exception:
                pass
            try:
                if self.mgr.sec is not None:
                    sess = float(self.mgr.sec.session_risk(
                        binding.get('user', 'ADMIN'))['novelty'])
            except Exception:
                pass
            off = 0
            det = str(binding.get('last', {}).get('detail', ''))
            if 'off-schedule' in det:
                off = 1
            score = (0.30 * min(level / 3.0, 1.0) + 0.30 * exp
                     + 0.25 * max(nov, sess) + 0.15 * off)
            tier = 'low'
            if score >= 0.66:
                tier = 'high'
            elif score >= 0.4:
                tier = 'medium'
            triple = bool(level >= 2 and exp >= 0.5
                          and max(nov, sess) >= 0.5)
            return {'score': round(score, 3), 'tier': tier,
                    'level': level, 'expert': round(exp, 3),
                    'novelty': round(nov, 3), 'session': round(sess, 3),
                    'off_schedule': bool(off), 'triple_high': triple}
        except Exception:
            return {'tier': 'unknown'}

    def fed_push(self, dest_store):
        """Export bindings + rules to another store (imports dir)."""
        import time as _t
        dest = Path(dest_store) / 'guard' / 'imports'
        dest.mkdir(parents=True, exist_ok=True)
        bb = self._load()
        bundle = {'ts': now_iso(), 'rules': self.rules(),
                  'bindings': [{'kind': x['kind'], 'target': x['target'],
                                'user': x.get('user', 'ADMIN'),
                                'protected': x.get('protected', False),
                                'on_drift': x.get('on_drift', 'log')}
                               for x in bb.values()]}
        f = dest / ('fed_%d.json' % _t.time_ns())
        f.write_text(json.dumps(bundle, ensure_ascii=False),
                     encoding='utf-8')
        return {'file': str(f), 'bindings': len(bundle['bindings']),
                'rules': len(bundle['rules'])}

    def fed_import(self, path, poll_after=True):
        """Import federation bundle; attach targets on this manager."""
        f = Path(path)
        bundle = json.loads(f.read_text(encoding='utf-8'))
        created = 0
        skipped = []
        for b in bundle.get('bindings', []):
            try:
                self.attach(b['kind'], b['target'],
                            user=b.get('user', 'ADMIN'),
                            protected=b.get('protected', False),
                            on_drift=b.get('on_drift', 'log'))
                created += 1
            except Exception as e:
                skipped.append({'target': b.get('target'),
                                'error': str(e)[:80]})
        for rule in bundle.get('rules', []):
            try:
                self.rule_add(rule)
            except Exception:
                pass
        if poll_after and created:
            self.poll()
        return {'imported': created, 'skipped': skipped,
                'rules': len(bundle.get('rules', []))}


    def target_profile(self, binding_id):
        """E1: per-target habit profile summary."""
        b = self.status(binding_id)
        if b is None:
            raise GuardError('no binding: ' + binding_id)
        prof = b.get('profile', {})
        hours = prof.get('drift_hours', [])
        cnt = b.get('counters', {})
        return {'id': binding_id, 'kind': b.get('kind'),
                'target': b.get('target'), 'user': b.get('user'),
                'drift_hours': list(hours),
                'drift_rate_pct': round(100.0 * cnt.get('drifts', 0)
                                        / max(cnt.get('polls', 1), 1), 1),
                'protected': b.get('protected', False),
                'off_schedule': bool(prof.get('last_off_schedule'))}

    def quota_hourly(self, binding_id, max_per_hour=2):
        """C3: hourly drift quota gate."""
        import time as _t
        b = self.status(binding_id)
        if b is None:
            raise GuardError('no binding: ' + binding_id)
        hour = _t.localtime().tm_hour
        prof = b.setdefault('profile', {'drift_hours': []})
        prof.setdefault('hour_counts', {})
        cnt = prof['hour_counts'].get(str(hour), 0)
        return {'hour': hour, 'drifts_this_hour': cnt,
                'max_per_hour': max_per_hour, 'over': bool(cnt >= max_per_hour)}

    # --------------------------- C3 object-level flow control (v0.14)
    def _quota_file(self):
        return self.root / 'quotas.json'

    def object_quota_register(self, kind, target, max_per_hour=3,
                              allowed_hours=None, user=None, note='',
                              cold_start='audit'):
        """C3: register an object-level write quota. Objects are critical
        targets addressed by (kind, target): protected files (file) and
        authority repos (repo). Quota counts drift rows of that object in
        the current hour (ledger = fact store), so it applies per OBJECT
        independently of any binding.

        cold_start decides how writes are treated while the user's ELNN
        habit image has not formed yet (habit_crosscheck available=False):
          'audit'  -> every cold-start judgement is recorded to the ledger
                      (status ALLOW-cold / BLOCK-cold), weight unchanged;
          'strict' -> cold-start writes count double (suspect=True), the
                      same head-room a high-risk habit match gets.
        """
        if kind not in ('file', 'repo', 'image', 'lib'):
            raise GuardError('quota kind must be file/repo/image/lib')
        if cold_start not in ('audit', 'strict'):
            raise GuardError("cold_start must be 'audit' or 'strict'")
        key = '%s|%s' % (kind, str(target))
        q = self._load_quotas()
        pol = {'kind': kind, 'target': str(target),
               'max_per_hour': int(max_per_hour),
               'allowed_hours': sorted(int(h) for h in (allowed_hours or [])),
               'user': user, 'note': str(note),
               'cold_start': str(cold_start),
               'registered': now_iso()}
        q[key] = pol
        self._save_quotas(q)
        return pol

    def object_quota_remove(self, kind, target):
        q = self._load_quotas()
        key = '%s|%s' % (kind, str(target))
        if key not in q:
            raise GuardError('no object quota for ' + key)
        q.pop(key)
        self._save_quotas(q)
        return True

    def object_quotas(self):
        q = self._load_quotas()
        return [q[k] for k in sorted(q)]

    def _load_quotas(self):
        return read_json(self._quota_file(), {}) or {}

    def _save_quotas(self, q):
        write_json(self._quota_file(), q)

    def habit_crosscheck(self, user='ADMIN'):
        """C3: ELNN habits time-of-day image cross-check for a write.
        available=False until the user's habit fingerprint has formed
        prototypes; then novelty/risk grade how far the write strays from
        the user's learned behaviour (the feature vector embeds hour of
        day, so the check is genuinely time-aware)."""
        try:
            hf = self._habit(user or 'ADMIN')
            if not hf.protos:
                return {'available': False, 'reason': 'no-habit-image'}
            nov, anom = hf.novelty_of('guard_drift', otype='-')
            return {'available': True, 'novelty': round(nov, 4),
                    'anomalous': bool(anom),
                    'risk': hf.risk_class(nov)}
        except Exception as e:
            return {'available': False, 'error': str(e)[:80]}

    def _ledger_drift_count(self, kind, target, hour, n=6000):
        """Count drift rows (changed=True) of one object in the current
        ledger hour - the object-level write frequency evidence."""
        try:
            rows = self.mgr.ledger().read(n)
        except Exception:
            rows = []
        hit = 0
        for r in rows:
            if not isinstance(r, dict):
                continue
            if r.get('kind') != kind or r.get('target') != target:
                continue
            if not r.get('changed'):
                continue
            ts_s = str(r.get('ts') or '')
            try:
                rh = int(ts_s.split('T')[1][:2])
            except Exception:
                continue
            if rh == hour:
                hit += 1
        return hit

    def enforce_object_quota(self, kind, target, user='ADMIN',
                             max_per_hour=None, allowed_hours=None,
                             hour=None, strict=False):
        """C3: evaluate the object-level flow control for one write.

        Frequency: drift rows of (kind, target) in the current hour must
        stay below max_per_hour (from the registered quota policy or the
        explicit argument). Window: when allowed_hours is set, the current
        hour must be inside it. Habits cross-check: when the user's ELNN
        image exists and grades the write high-risk, the weighted count is
        bumped (suspect traffic needs a tighter head-room). strict=True
        records a BLOCK/ALLOW row in the ledger and reports it.

        Returns a full decision record."""
        q = self._load_quotas().get('%s|%s' % (kind, str(target)))
        eff_max = (max_per_hour if max_per_hour is not None
                   else (q.get('max_per_hour') if q else None))
        eff_hours = (allowed_hours if allowed_hours is not None
                     else (q.get('allowed_hours') if q else None))
        cold_pol = (q or {}).get('cold_start', 'audit')
        hour_n = hour if hour is not None else time.localtime().tm_hour
        count = self._ledger_drift_count(kind, str(target), hour_n)
        cross = self.habit_crosscheck(user)
        cold = not cross.get('available')
        w = count
        suspect = False
        if cross.get('available') and cross.get('risk') == 'high':
            w += 1
            suspect = True
        if cold and cold_pol == 'strict':
            # v0.15: cold-start writes are treated like high-risk ones
            w += 1
            suspect = True
        in_window = (not eff_hours) or (hour_n in list(eff_hours))
        over = False
        reasons = []
        if eff_max is not None and w >= eff_max:
            over = True
            reasons.append('rate')
        if eff_hours and not in_window:
            over = True
            reasons.append('window')
        if cold:
            reasons.append('cold-start')
        recorded = None
        if strict or (cold and cold_pol == 'audit'):
            # v0.15: cold-start judgements are ALWAYS audited (ALLOW-cold /
            # BLOCK-cold rows) so the graceful degradation is visible
            try:
                recorded = self.mgr.ledger().append(
                    'quota', '%s|%s' % (kind, str(target)), 'enforce',
                    status=('BLOCK-cold' if (over and cold) else
                            ('BLOCK' if over else
                             ('ALLOW-cold' if cold else 'ALLOW'))),
                    changed=False,
                    extra={'hour': hour_n, 'weighted': w,
                           'reason': ','.join(reasons) or 'ok',
                           'habit': cross.get('risk'),
                           'cold': cold,
                           'cold_start_policy': cold_pol})
            except Exception:
                recorded = None
        return {'kind': kind, 'target': str(target), 'hour': hour_n,
                'count': count, 'weighted': w, 'suspect': suspect,
                'max_per_hour': eff_max, 'allowed_hours': eff_hours,
                'in_window': in_window, 'allowed': not over, 'over': over,
                'reasons': reasons, 'habit': cross, 'policy': bool(q),
                'cold': cold, 'cold_start_policy': cold_pol,
                'recorded': bool(recorded)}

    def teams(self):
        """Per-user aggregate counters (team view)."""
        out = {}
        for b in self._load().values():
            u = b.get('user', '?')
            t = out.setdefault(u, {'bindings': 0, 'polls': 0, 'drifts': 0,
                                   'alerts': 0})
            c = b.get('counters', {})
            t['bindings'] += 1
            t['polls'] += c.get('polls', 0)
            t['drifts'] += c.get('drifts', 0)
            t['alerts'] += c.get('alerts', 0)
        return out

    def quantum_entropy(self):
        """Real quantum entropy from the ledger (F1 entropy source)."""
        try:
            return float(self.mgr.ledger().entropy_mean())
        except Exception:
            return 0.0
    def _ledger_note(self, binding, status, changed, neural):
        """Append each poll to the manager quantum ledger (silent fail)."""
        try:
            led = self.mgr.ledger()
            led.append(binding['kind'], binding['target'], 'poll',
                       status=status[:60], changed=changed,
                       extra={'agent': binding.get('agent_id'),
                              'neural': (neural or {}).get('used'),
                              'user': binding.get('user')})
        except Exception:
            pass

    def _rules_file(self):
        return self.root / 'rules.json'

    def rules(self):
        f = self._rules_file()
        if not f.exists():
            return []
        try:
            return json.loads(f.read_text(encoding='utf-8'))
        except Exception:
            return []

    def rule_add(self, spec):
        """Add a rule: {when:{kind,level,protected}, then:{actions}}."""
        import secrets
        if not isinstance(spec, dict):
            raise GuardError('rule must be a dict')
        if 'when' not in spec or 'then' not in spec:
            raise GuardError('rule needs when and then')
        rules = self.rules()
        rid = 'rl-' + secrets.token_hex(4)
        spec = dict(spec)
        spec['id'] = rid
        rules.append(spec)
        write_json(self._rules_file(), rules)
        return rid

    def rule_rm(self, rid):
        rules = [x for x in self.rules() if x.get('id') != rid]
        write_json(self._rules_file(), rules)
        return True

    def _rule_match(self, rule, binding, status):
        w = rule.get('when', {})
        if w.get('kind') and w['kind'] != binding['kind']:
            return False
        if w.get('protected') is not None:
            if bool(w['protected']) != bool(binding.get('protected')):
                return False
        lv = w.get('level', [])
        if lv and not any(x in str(status) for x in lv):
            return False
        return True

    def _apply_rules(self, binding, status, detail):
        """Run matching rules; execute then-actions; returns suffix."""
        suffix = []
        for rule in self.rules():
            if not self._rule_match(rule, binding, status):
                continue
            acts = (rule.get('then') or {}).get('actions', [])
            for a in acts:
                if a == 'snapshot':
                    name = self._snapshot(binding, status, detail)
                    cnt = binding.setdefault('counters', {})
                    cnt['snapshots'] = cnt.get('snapshots', 0) + 1
                    if name:
                        suffix.append('snap=' + name[:18])
            suffix.append('rule=' + str(rule.get('id')))
        return ' '.join(suffix)
    # ----------------------------------------------------------- autopoll
    def autopoll(self, interval_s=2.0, binding_id=None, run_once=False):
        """Periodic polling loop in a daemon thread (watch-style)."""
        import threading as _th
        stop = threading.Event()

        def _loop():
            while not stop.is_set():
                try:
                    self.poll(binding_id)
                except Exception:
                    pass
                if run_once:
                    break
                stop.wait(interval_s)

        t = _th.Thread(target=_loop, daemon=True)
        t.start()
        self._autopoll = {'thread': t, 'stop': stop, 'interval_s': interval_s,
                          'binding_id': binding_id, 'started': now_iso()}
        return self._autopoll

    def autopoll_stop(self):
        ap = getattr(self, '_autopoll', None)
        if ap is None:
            return False
        ap['stop'].set()
        ap['thread'].join(5)
        return True

    def autopoll_status(self):
        ap = getattr(self, '_autopoll', None)
        if ap is None:
            return {'running': False}
        return {'running': ap['thread'].is_alive(),
                'interval_s': ap['interval_s'],
                'binding_id': ap['binding_id'], 'started': ap['started']}

    def _habit(self, user):
        """Cache one HabitFingerprint per user so poll buffers accumulate
        across polls (persisted to the store on window formation)."""
        user = user or 'ADMIN'
        h = self._habit_cache.get(user)
        if h is None:
            h = self.mgr.habits(user)
            self._habit_cache[user] = h
        return h

    def _note_habit(self, binding, changed):
        """Unified fingerprint management: every poll feeds the user ELNN
        habit store with guard events."""
        try:
            h = self._habit(binding.get('user', 'ADMIN'))
            action = 'guard_drift' if changed else 'guard_poll'
            otype = 'file'
            if binding['kind'] == 'repo':
                otype = 'repo'
            elif binding['kind'] == 'image':
                otype = 'image'
            elif binding['kind'] == 'lib':
                scope = binding.get('baseline', {}).get('scope')
                otype = 'repo' if scope == 'repos' else 'image'
            h.record(action, otype=otype, name=binding['target'])
        except Exception:
            pass

    def status(self, binding_id=None):
        bindings = self._load()
        if binding_id is not None:
            return bindings.get(binding_id)
        return bindings

    def list_bindings(self):
        return sorted(self._load().keys())

    def detach(self, binding_id):
        bindings = self._load()
        b = bindings.pop(binding_id, None)
        if b is None:
            raise GuardError('no binding: ' + binding_id)
        try:
            self.pool.unregister(b.get('agent_id'))
        except Exception:
            pass
        self._save(bindings)
        hist = {'id': binding_id, 'ts': now_iso(), 'event': 'detach',
                'ok': True, 'changed': False, 'detail': 'detached'}
        self._log_history(hist)
        return True

    def snapshot(self):
        bindings = self._load()
        bad = [b['id'] for b in bindings.values()
               if b.get('last') and not b['last'].get('ok')]
        drift = [b['id'] for b in bindings.values()
                 if b.get('last') and b['last'].get('changed')]
        pool = self.pool.stats()
        if 'total_completed' in pool:
            pool['completed'] = pool['total_completed']
            pool['failed'] = pool['total_failed']
        return {'backend': self.backend, 'bindings': len(bindings),
                'last_errors': bad, 'last_drifts': drift, 'agents': pool}