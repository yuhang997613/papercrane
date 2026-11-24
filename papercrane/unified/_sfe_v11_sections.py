# _sfe_v11_sections.py - papercrane.unified v1.1.0 selftest sections
# (global redis, agent-operable DevOps, HNSW performance, heavy modules).


def run_v11_global(td, check):
    """Section 41: global redis + agent DevOps + HNSW perf + heavy modules."""
    import json as _json
    import sys as _sys
    from pathlib import Path as _P
    from papercrane.unified import Manager
    from papercrane.unified.redis_full import FullRedisServer
    from papercrane.unified.qc import probe_redis_store
    from papercrane.unified.vector import benchmark
    from papercrane.unified import submodule as _S
    # ---------------- global redis (one server, per-store namespaces)
    srv = FullRedisServer().start()
    try:
        store, kind = probe_redis_store(srv.url)
        ma = Manager(td / 'gA')
        mb = Manager(td / 'gB')
        ra = ma.redis(store=store, kind=kind)
        rb = mb.redis(store=store, kind=kind)
        check('global redis namespaced',
              ra.prefix != rb.prefix and ra.prefix.startswith('pc:') and
              'gA' in ra.prefix)
        qa = ra.queue('jobs')
        qb = rb.queue('jobs')
        qa.put({'for': 'A'})
        check('global redis queue isolation',
              qb.get(0.3) is None and (qa.get(0.5) or {}).get('for') == 'A')
        crd = ra.coordinator(coordinator_id='gtest')
        t1 = ra.queue('tx1')
        t2 = ra.queue('tx2')
        crd.add_bus(t1).add_bus(t2)
        tid = crd.begin(['tx1', 'tx2'])
        crd.stage(tid, 'tx1', {'n': 1})
        crd.stage(tid, 'tx2', {'n': 2})
        crd.prepare(tid)
        crd.commit(tid)
        g1 = t1.get(0.5)
        g2 = t2.get(0.5)
        check('global redis 2pc',
              g1 is not None and g1['n'] == 1 and
              g2 is not None and g2['n'] == 2)
        gl = ra.globals()
        check('global redis census',
              gl['keys'] >= 3 and 'jobs' in gl['queues'] and
              gl['tx_keys'] >= 1, 'keys=%d' % gl['keys'])
        before_b = len(rb.keyspace())
        rb.queue('keep').put({'b': 1})
        ra.flush_scope()
        check('global redis flush scope',
              len(ra.keyspace()) == 0 and
              len(rb.keyspace()) == before_b + 1)
        # ---------------- agent-operable DevOps (collaboration + audit)
        m = Manager(td / 'ops')
        a = m.ops('AGENT-A', allow={'health'})
        b = m.ops('AGENT-B', allow={'metrics'})
        c = m.ops('AGENT-C')
        a.submit('health', requester='ADMIN')
        b.submit('metrics', requester='ADMIN')
        r1 = a.serve()
        check('ops agent collaboration handoff',
              r1['ok'] and r1['handled'][0]['action'] == 'health' and
              r1['requeued'] == 1)
        r2 = b.serve()
        check('ops agent second worker picks up',
              r2['ok'] and r2['handled'][0]['action'] == 'metrics')
        res = b.results()
        check('ops agent results published',
              len(res) >= 2 and all('ok' in r for r in res))
        den = c.ask('rollback', requester='USER')
        own = a.ask('metrics', requester='ADMIN')
        check('ops agent authorization',
              den['ok'] is False and
              den['reason'] == 'privileged-requires-ADMIN' and
              own['ok'] is False and
              own['reason'] == 'not-owned-by-this-agent')
        audit = [r for r in c.audit(60)
                 if isinstance(r, dict) and r.get('status') in
                 ('OK', 'DENIED')]
        check('ops agent audit trail',
              len(audit) >= 3 and any(r['status'] == 'DENIED'
                                      for r in audit))
        # ---------------- HNSW performance
        bm = benchmark(n=1500, dim=32, clusters=6, M=16,
                       ef_construction=100, ef_search=64, queries=25, k=10)
        check('hnsw build throughput',
              bm['build_per_s'] and bm['build_per_s'] >= 200,
              '%.0f vec/s' % (bm['build_per_s'] or 0))
        check('hnsw recall under load', bm['recall_at_k'] >= 0.9,
              'recall=%.3f' % bm['recall_at_k'])
        check('hnsw query latency',
              bm['query_ms_p95'] <= 10.0,
              'p50=%.2fms p95=%.2fms' % (bm['query_ms_p50'],
                                         bm['query_ms_p95']))
        check('hnsw benchmark report complete',
              all(k in bm for k in ('build_s', 'speedup_vs_brute',
                                    'brute_ms_mean', 'levels', 'links')))
    finally:
        srv.stop()
    # ---------------- heavy modules (release gate matrix)
    hroot = td / 'heavy'
    sc = _S.selfcheck(hroot, include_heavy=True)
    check('heavy module matrix',
          sc['ran'] == len(_S.MODULES) and sc['failed'] == 0 and
          sc['ok'] is True,
          'ran=%d caps=%d %.1fs' % (sc['ran'], sc['capabilities'],
                                    sc['seconds']))
    det = {m['module']: m for m in sc['modules']}
    img = det['image'].get('detail') or {}
    neu = det['neuro'].get('detail') or {}
    sch = det['agentsched'].get('detail') or {}
    check('heavy image build+run',
          img.get('exit') == 0 and img.get('status') == 'DEPLOYED' and
          (img.get('listed', 0) == 0 or img.get('has_smoke') is True))
    check('heavy neuro real training',
          neu.get('hyper', 0) >= 1 and neu.get('trained_acc') is not None)
    check('heavy scheduler + daemon',
          sch.get('jobs', 0) >= 1 and
          sch.get('daemon_last') == 'DEPLOYED')
    ev = _S.evolve(hroot, include_heavy=True, note='v1.1 heavy gate')
    check('heavy evolution snapshot',
          ev['ok'] is True and ev['maturity_score'] == 100.0 and
          _S.status(hroot)['snapshots'] >= 1)
