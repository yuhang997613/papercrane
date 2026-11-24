# guardpipeline.py - papercrane.unified staged agent-guard pipeline (v1.6.0).
#
# The guard used to do everything inside one poll() call. Here the same work
# is an explicit, steppable pipeline so each stage can be observed, tested,
# short-circuited and audited:
#
#   collect  -> features -> neural -> policy -> decision -> enforce -> audit
#
# Characteristics:
#   * every stage returns a structured artefact and its own timing (a failed
#     stage short-circuits the rest and the record says where);
#   * the neural stage injects the quantum-base feature vector (pqlink) into
#     the routing decision;
#   * the enforce stage can publish a cross-node alert over the hopping
#     multicast, so the pool learns about the drift without a central bus;
#   * the audit stage writes a hash-chained row (govern) and, when a
#     post-quantum signer is supplied, signs the decision digest (LMS).
from __future__ import annotations

import hashlib
import json
import time

STAGES = ('collect', 'features', 'neural', 'policy', 'decision', 'enforce',
          'audit')


class GuardPipelineError(Exception):
    """Pipeline wiring error."""


class GuardPipeline:
    def __init__(self, manager, stages=None, multicast=None, signer=None,
                 sign_state=None, quantum=True):
        self.mgr = manager
        self.stages = list(stages or STAGES)
        self.multicast = multicast
        self.signer = signer
        self.sign_state = sign_state
        self.quantum = bool(quantum)
        self.runs = []

    # ------------------------------------------------------------- helpers
    def _stage(self, rec, name, fn, *a, **kw):
        t0 = time.perf_counter()
        try:
            out = fn(*a, **kw) or {}
        except Exception as e:
            rec['stages'].append({'stage': name, 'ok': False,
                                  'error': '%s: %s' % (type(e).__name__,
                                                       str(e)[:120]),
                                  'ms': round((time.perf_counter() - t0)
                                              * 1000, 3)})
            rec['ok'] = False
            rec['failed_stage'] = name
            return None
        rec['stages'].append({'stage': name, 'ok': True, 'out': out,
                              'ms': round((time.perf_counter() - t0) * 1000,
                                          3)})
        return out

    # -------------------------------------------------------------- stages
    def _collect(self, binding_id):
        g = self.mgr.guard()
        polls = g.poll(binding_id)
        b = g.status(binding_id)
        if b is None:
            raise GuardPipelineError('no binding %s' % binding_id)
        return {'status': b['last'].get('status'),
                'detail': b['last'].get('detail'),
                'changed': bool(b['last'].get('changed')),
                'counters': dict(b.get('counters') or {}),
                'polls': len(polls or [])}

    def _features(self, binding_id, collected):
        g = self.mgr.guard()
        prof = g.target_profile(binding_id)
        b = g.status(binding_id)
        return {'drift_rate_pct': prof.get('drift_rate_pct'),
                'drift_hours': prof.get('drift_hours'),
                'protected': prof.get('protected'),
                'user': b.get('user'), 'kind': b.get('kind'),
                'target': b.get('target'),
                'risk': (b['last'].get('risk') or {}),
                'off_schedule': prof.get('off_schedule')}

    def _neural(self, binding_id, feats):
        from . import neuro
        rec = neuro.neuro_route('lib', '%s:%s' % (feats.get('kind'),
                                                  feats.get('target')),
                                'guard')
        out = {'route': rec, 'quantum': None}
        if self.quantum:
            try:
                from . import pqlink
                q = pqlink.quantum_neural_features(manager=None, n=128,
                                                   ledger=False)
                out['quantum'] = q
            except Exception as e:
                out['quantum'] = {'error': str(e)[:80]}
        return out

    def _policy(self, binding_id, feats):
        g = self.mgr.guard()
        rules = g.rules() if hasattr(g, 'rules') else []
        matched = []
        level = None
        try:
            level = (feats.get('risk') or {}).get('tier')
        except Exception:
            level = None
        for r in rules:
            when = (r or {}).get('when') or {}
            if when.get('kind') and when['kind'] != feats.get('kind'):
                continue
            if when.get('level') and level not in when['level']:
                continue
            matched.append(r.get('id'))
        quota = None
        try:
            q = g.enforce_object_quota(feats.get('kind'), feats.get('target'),
                                       user=feats.get('user') or 'ADMIN')
            quota = {'allowed': q.get('allowed'), 'over': q.get('over'),
                     'count': q.get('count'),
                     'reasons': q.get('reasons')}
        except Exception as e:
            quota = {'error': str(e)[:80]}
        return {'rules_total': len(rules), 'rules_matched': matched,
                'risk_tier': level, 'quota': quota}

    def _decision(self, binding_id, feats, neural, policy):
        reasons = []
        tier = (feats.get('risk') or {}).get('tier')
        if policy.get('rules_matched'):
            reasons.append('rule:%s' % ','.join(policy['rules_matched']))
        if tier == 'high':
            reasons.append('risk:high')
        if policy.get('quota', {}).get('over'):
            reasons.append('quota:%s' % ','.join(
                policy['quota'].get('reasons') or ['over']))
        qf = (neural.get('quantum') or {}).get('features') or {}
        if (qf.get('intrusion_gap') or 0) > 0.2:
            reasons.append('quantum:intrusion-gap')
        if policy.get('quota', {}).get('over') or tier == 'high':
            decision = 'block'
        elif reasons:
            decision = 'alert'
        else:
            decision = 'observe'
        return {'decision': decision, 'reasons': reasons,
                'expert': (neural.get('route') or {}).get('model_tag'),
                'neural_used': bool((neural.get('route') or {}).get('used'))}

    def _enforce(self, binding_id, decided, dry_run):
        if dry_run:
            return {'applied': False, 'dry_run': True}
        out = {'applied': True, 'ledger': False, 'multicast': None}
        try:
            self.mgr.ledger().append(
                'guard-pipeline', str(binding_id), 'decision',
                status=decided['decision'].upper(), changed=False,
                extra={'reasons': decided['reasons'],
                       'expert': decided.get('expert')})
            out['ledger'] = True
        except Exception:
            pass
        if self.multicast is not None and decided['decision'] in (
                'alert', 'block'):
            try:
                env = self.multicast.send('guard-alert',
                                          {'binding': str(binding_id),
                                           'decision': decided['decision'],
                                           'reasons': decided['reasons']})
                out['multicast'] = env.get('id')
            except Exception as e:
                out['multicast'] = 'error:%s' % str(e)[:60]
        return out

    def _audit(self, binding_id, decided, enforced, dry_run):
        if dry_run:
            return {'chained': False, 'dry_run': True}
        from . import govern
        digest = hashlib.sha256(json.dumps(
            {'binding': str(binding_id), 'decision': decided['decision'],
             'reasons': decided['reasons'], 'ts': time.time()},
            sort_keys=True).encode()).hexdigest()
        link = govern.append_chained(self.mgr, 'guard-pipeline',
                                     str(binding_id), 'audit',
                                     status=decided['decision'].upper(),
                                     extra={'digest': digest[:32]})
        out = {'chained': True, 'digest': digest[:32],
               'hash': link.get('hash')}
        if self.signer is not None and self.sign_state is not None:
            try:
                sig, new_state = self.signer.sign(digest.encode(),
                                                  self.sign_state)
                self.sign_state = new_state
                out['pq_signature'] = {'alg': sig['alg'],
                                       'leaf': sig['leaf']}
            except Exception as e:
                out['pq_signature'] = 'error:%s' % str(e)[:60]
        return out

    # ---------------------------------------------------------------- run
    def run(self, binding_id, dry_run=False):
        t0 = time.perf_counter()
        rec = {'binding': str(binding_id), 'stages': [], 'ok': True,
               'dry_run': bool(dry_run), 'ts': time.time()}
        collected = self._stage(rec, 'collect', self._collect, binding_id)
        if collected is None:
            return self._finish(rec, t0)
        feats = self._stage(rec, 'features', self._features, binding_id,
                            collected)
        if feats is None:
            return self._finish(rec, t0)
        neural = self._stage(rec, 'neural', self._neural, binding_id, feats)
        if neural is None:
            return self._finish(rec, t0)
        policy = self._stage(rec, 'policy', self._policy, binding_id, feats)
        if policy is None:
            return self._finish(rec, t0)
        decided = self._stage(rec, 'decision', self._decision, binding_id,
                              feats, neural, policy)
        if decided is None:
            return self._finish(rec, t0)
        rec['decision'] = decided['decision']
        rec['reasons'] = decided['reasons']
        enforced = self._stage(rec, 'enforce', self._enforce, binding_id,
                               decided, dry_run)
        if enforced is None:
            return self._finish(rec, t0)
        audited = self._stage(rec, 'audit', self._audit, binding_id, decided,
                              enforced, dry_run)
        rec['audit'] = audited
        return self._finish(rec, t0)

    def _finish(self, rec, t0):
        rec['ms'] = round((time.perf_counter() - t0) * 1000, 3)
        rec['stage_order'] = [s['stage'] for s in rec['stages']]
        self.runs.append(rec)
        return rec

    def explain(self, rec):
        lines = ['pipeline for %s: %s (%.1fms)' % (rec['binding'],
                                                   rec.get('decision'),
                                                   rec.get('ms', 0))]
        for s in rec['stages']:
            lines.append('  %-9s %s %.2fms' % (
                s['stage'], 'ok' if s.get('ok') else 'FAILED', s.get('ms', 0)))
            if s.get('error'):
                lines.append('      error: %s' % s['error'])
        if rec.get('reasons'):
            lines.append('  reasons: %s' % ','.join(rec['reasons']))
        return chr(10).join(lines)

    def stats(self):
        n = len(self.runs)
        per = {}
        for r in self.runs:
            for s in r['stages']:
                d = per.setdefault(s['stage'], {'runs': 0, 'ms': 0.0,
                                                'failures': 0})
                d['runs'] += 1
                d['ms'] += s.get('ms', 0.0)
                d['failures'] += 0 if s.get('ok') else 1
        for k, d in per.items():
            d['mean_ms'] = round(d['ms'] / max(1, d['runs']), 3)
        return {'runs': n, 'stages': per,
                'decisions': {d: sum(1 for r in self.runs
                                     if r.get('decision') == d)
                              for d in ('observe', 'alert', 'block')}}
