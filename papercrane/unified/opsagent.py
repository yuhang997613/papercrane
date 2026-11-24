# opsagent.py - papercrane.unified agent-facing DevOps surface (v1.1.0).
#
# Agents (the scheduler's agents, guard agents, or external operators)
# drive the release pipeline and the DevOps controls directly instead of
# through a human CLI:
#
#   OpsAgent(manager, principal='AGENT', allow=None)
#       ask(action, requester=..., **args)   synchronous, audited
#       submit(action, requester=..., **args)  durable request on the bus
#       serve(only=None, max_commands=...)     collaborative worker:
#           executes the requests THIS agent owns and leaves the others on
#           the queue for their owner (multi-agent collaboration)
#       collaboration(stages, agents)          stage -> agent plan
#
# Actions: health metrics pipeline release rollback submodule evolve
#          relations redis seed
#
# Governance: every call is authorised (privileged actions - pipeline/
# release/rollback - require ADMIN/SYSTEM or an existing account when the
# security kernel is present; unknown requesters are denied) and every
# call is audited into the quantum ledger (kind='ops'), results are
# published on the results queue so other agents can consume them.
from __future__ import annotations

import json
import time
from pathlib import Path

ACTIONS = ('health', 'metrics', 'pipeline', 'release', 'rollback',
           'submodule', 'evolve', 'relations', 'redis', 'seed')
PRIVILEGED = ('pipeline', 'release', 'rollback')


class OpsAgent:
    """One DevOps worker with an identity, a queue and an audit trail."""

    def __init__(self, manager, principal='AGENT', queue='ops-requests',
                 results='ops-results', allow=None, runtime=None):
        self.mgr = manager
        self.principal = str(principal)
        self.queue_name = str(queue)
        self.results_name = str(results)
        self.allow = set(allow) if allow else set(ACTIONS)
        self.runtime = runtime
        self.served = []

    # ------------------------------------------------------------ plumbing
    def _bus(self, name):
        try:
            rt = self.runtime or self.mgr.redis()
            return rt.queue(name)
        except Exception:
            return self.mgr.queue(name)

    def _audit(self, action, requester, status, detail=None):
        try:
            self.mgr.ledger().append(
                'ops', str(action), 'invoke', status=status, changed=False,
                extra={'requester': requester, 'agent': self.principal,
                       'detail': (detail or {})})
        except Exception:
            pass

    def _known(self, requester):
        """Is the requester a known principal of this store?"""
        if requester in ('ADMIN', 'SYSTEM', 'ROOT'):
            return True
        sec = getattr(self.mgr, 'sec', None)
        if sec is None:
            return True
        for name in ('user_exists', 'has_user', 'get_user', 'accounts',
                     'users', 'list_users'):
            fn = getattr(sec, name, None)
            if fn is None:
                continue
            try:
                res = fn() if name in ('accounts', 'users', 'list_users') \
                    else fn(requester)
            except Exception:
                continue
            if isinstance(res, dict):
                return requester in res
            if isinstance(res, (list, tuple, set)):
                return requester in res
            if isinstance(res, bool):
                return res
        return False          # kernel present but principal unverifiable

    def authorize(self, action, requester):
        if action not in ACTIONS:
            return False, 'unknown-action'
        if action not in self.allow:
            return False, 'not-owned-by-this-agent'
        if action in PRIVILEGED:
            if requester in ('ADMIN', 'SYSTEM', 'ROOT'):
                return True, 'privileged-ok'
            return False, 'privileged-requires-ADMIN'
        if self._known(requester):
            return True, 'ok'
        return False, 'unknown-principal'

    # ------------------------------------------------------------- actions
    def _do(self, action, args):
        m = self.mgr
        if action == 'health':
            from .pipeline import health
            return health(m.root)
        if action == 'metrics':
            from .pipeline import metrics
            return metrics(m.root, fmt=args.get('fmt', 'json'))
        if action == 'pipeline':
            from .pipeline import Pipeline
            only = args.get('stages')
            return Pipeline(m.root, fail_fast=args.get('fail_fast', True)) \
                .run(only=set(only) if only else None,
                     include_heavy=args.get('include_heavy', False))
        if action == 'release':
            from .pipeline import publish_release
            return publish_release(m.root, args.get('version', '0.0.0'),
                                   args.get('commit', ''),
                                   args.get('marker', 'PC-UNIFIED-OK'))
        if action == 'rollback':
            from .pipeline import rollback
            return rollback(m.root, args.get('to_version'))
        if action == 'submodule':
            from . import submodule as S
            return S.selfcheck(m.root, only=args.get('only'),
                               include_heavy=args.get('include_heavy',
                                                      False))
        if action == 'evolve':
            from . import submodule as S
            return S.evolve(m.root, only=args.get('only'),
                            include_heavy=args.get('include_heavy', False),
                            note=args.get('note', 'ops-agent'))
        if action == 'relations':
            g = m.relations()
            node = args.get('node')
            if node:
                return g.blast_radius(node)
            return g.stats()
        if action == 'redis':
            rt = self.runtime or m.redis()
            return rt.globals() if args.get('globals') else rt.keyspace()
        if action == 'seed':
            from . import cluster_seed as CS
            reg = CS.SeedRegistry(m.root / 'seed').start()
            try:
                return {'url': reg.url, 'local_url': reg.local_url,
                        'peers': reg.peers()}
            finally:
                reg.stop()
        raise ValueError('unhandled action %s' % action)

    def handle(self, req):
        """Execute one request dict; always returns an audited result."""
        t0 = time.time()
        action = str(req.get('action') or '')
        requester = str(req.get('requester') or 'ANON')
        args = req.get('args') or {}
        ok, reason = self.authorize(action, requester)
        if not ok:
            self._audit(action, requester, 'DENIED', {'reason': reason})
            return {'ok': False, 'action': action, 'requester': requester,
                    'reason': reason, 'agent': self.principal,
                    'seconds': round(time.time() - t0, 3)}
        try:
            res = self._do(action, args)
            self._audit(action, requester, 'OK')
            out = {'ok': True, 'action': action, 'requester': requester,
                   'agent': self.principal,
                   'seconds': round(time.time() - t0, 3),
                   'result': res}
        except Exception as e:
            self._audit(action, requester, 'ERROR', {'error': str(e)[:120]})
            out = {'ok': False, 'action': action, 'requester': requester,
                   'agent': self.principal, 'reason': str(e)[:200],
                   'seconds': round(time.time() - t0, 3)}
        try:
            self._bus(self.results_name).put(out)
        except Exception:
            pass
        return out

    def ask(self, action, requester='ADMIN', **args):
        return self.handle({'action': action, 'requester': requester,
                            'args': args})

    def submit(self, action, requester='ADMIN', **args):
        """Durable request for the collaborating agent pool."""
        req = {'action': action, 'requester': requester, 'args': args,
               'submitted': time.time()}
        self._bus(self.queue_name).put(req)
        return req

    # ----------------------------------------------------- collaboration
    def serve(self, only=None, max_commands=10, scan_limit=50):
        """Consume requests this agent owns; OTHER agents' requests stay
        on the queue (re-queued once) so the pool can collaborate."""
        bus = self._bus(self.queue_name)
        handled = []
        skipped = []
        for _ in range(max(1, scan_limit)):
            if len(handled) >= max_commands:
                break
            msg = bus.get(0.2)
            if msg is None:
                break
            action = str(msg.get('action') or '')
            owned = action in self.allow and (only is None or
                                              action in only)
            if not owned:
                # another agent owns this action: leave it on the queue
                skipped.append(msg)
                continue
            handled.append(self.handle(msg))
        for msg in skipped:      # leave other agents' work in place
            try:
                bus.put(msg)
            except Exception:
                pass
        self.served.extend(handled)
        return {'handled': handled, 'requeued': len(skipped),
                'agent': self.principal,
                'ok': bool(handled) and all(h['ok'] for h in handled)}

    @staticmethod
    def collaboration(stages, agents):
        """Stage -> agent assignment plan (round robin, explicit names)."""
        agents = list(agents)
        if not agents:
            return {}
        return {st: agents[i % len(agents)]
                for i, st in enumerate(stages)}

    def results(self, drain=True):
        bus = self._bus(self.results_name)
        out = []
        while True:
            msg = bus.get(0.2 if out else 0.5)
            if msg is None:
                break
            out.append(msg)
            if not drain:
                break
        return out

    def audit(self, n=20):
        try:
            rows = self.mgr.ledger().read(n)
        except Exception:
            return []
        return [r for r in rows
                if isinstance(r, dict) and r.get('kind') == 'ops']
