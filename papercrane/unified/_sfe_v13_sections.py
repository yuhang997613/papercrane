# _sfe_v13_sections.py - papercrane.unified v1.3.0 selftest sections
# (performance/scale, security/multi-tenant, HA/deploy, CI hardening).


def run_v13_platform(td, check):
    """Section 43: scale + security + HA + CI building blocks."""
    import json as _j
    import numpy as _np
    from papercrane.unified import Manager
    from papercrane.unified import ci as C
    from papercrane.unified import govern as G
    from papercrane.unified import kms as K
    from papercrane.unified.deploy import Manifests
    from papercrane.unified.ha import Election
    from papercrane.unified.qc import probe_redis_store
    from papercrane.unified.redis_full import FullRedisServer, FullRedisClient
    from papercrane.unified.vecperf import (IVFIndex, MmapVectors,
                                            ProductQuantizer, kernels,
                                            benchmark_ivf)
    srv = FullRedisServer().start()
    try:
        store, kind = probe_redis_store(srv.url)
        c = FullRedisClient(host=srv.host, port=srv.port)
        m = Manager(td / 'v13')
        rt = m.redis(store=store, kind=kind)
        # ---------------- HA: election, fencing, split brain
        a = Election(rt, 'node-A', ttl_s=2)
        b = Election(rt, 'node-B', ttl_s=2)
        first = a.campaign()
        blocked = b.campaign()
        t_a = a.fence()
        ok_fence = b.validate(t_a, 'node-A')['ok']
        a.step_down()
        second = b.campaign()
        stale = b.validate(t_a, 'node-A')
        check('ha lease election + fencing',
              first is True and blocked is False and ok_fence is True and
              second is True and b.fence() > t_a and
              stale['ok'] is False and
              stale['reason'] == 'not-current-leader',
              'fence %d -> %d' % (t_a, b.fence()))
        # ---------------- deploy manifests
        mf = Manifests(td, version='1.3.0').emit()
        check('deploy manifests generated',
              mf['ok'] and len(mf['files']) == 6 and
              all(f['bytes'] > 20 and f['ok'] for f in mf['files']),
              'files=%d' % len(mf['files']))
        # ---------------- governance: chain, rbac, quota, envelope
        G.append_chained(m, 'gov', 'unit', 'a', extra={'n': 1})
        G.append_chained(m, 'gov', 'unit', 'b', extra={'n': 2})
        chain = m.root / 'audit-chain.jsonl'
        v = G.verify_chain(chain)
        sig = G.sign_chain(chain, key='k1')
        ok_sig = G.verify_chain_signature(chain, 'k1')['ok']
        tampered = list(chain.read_text(encoding='utf-8').splitlines())
        tampered[0] = tampered[0].replace('"n": 1', '"n": 9')
        bad = td / 'tampered.jsonl'
        bad.write_text(chr(10).join(tampered) + chr(10), encoding='utf-8')
        broken = G.verify_chain(bad)
        check('audit hash chain + signature',
              v['ok'] and v['links'] == 2 and sig['ok'] and ok_sig and
              broken['ok'] is False and
              broken.get('reason') in ('hash-mismatch', 'broken-prev'))
        rbac = [G.check_permission('USER', 'rollback')['ok'],
                G.check_permission('ADMIN', 'rollback', role='admin')['ok'],
                G.check_permission('OP', 'pipeline', role='operator')['ok']]
        check('rbac permission points',
              rbac == [False, True, True])
        qg = G.QuotaGuard(rt, max_keys=3, max_ops_per_s=1000)
        rt.queue('q1').put({'x': 1})
        adm = qg.admit()
        check('namespace quota guard',
              adm['ok'] is True and 'max_keys' in qg.stats())
        env = G.envelope_v2(b'z' * 32, 'kid-9', aad=b'storeA')
        parsed = G.parse_envelope(env)
        check('versioned key envelope',
              parsed['version'] == 2 and parsed['payload'] == b'z' * 32 and
              parsed['key_id'] == 'kid-9' and
              G.parse_envelope(b'PCFER:abc')['version'] == 1)
        # ---------------- KMS back ends
        lk = K.LocalKms(td / 'kms')
        lk.generate()
        blob = lk.wrap(b'm' * 32)
        srvk = K.serve_kms(td / 'kms-http')
        try:
            hk = K.HttpKms(srvk.url)
            hk.generate()
            blob2 = hk.wrap(b'h' * 32)
            ok_http = hk.unwrap(blob2) == b'h' * 32
        finally:
            srvk.stop()
        hsm = K.HsmKms(soft_root=td / 'hsm13', pin='Pin-13-Strong')
        hst = hsm.stats()
        # v1.4.0: the HSM path is always usable (software back end when no
        # PKCS#11 device is present) and says which back end is live
        check('kms back ends (local/http/hsm)',
              lk.unwrap(blob) == b'm' * 32 and ok_http and
              hst['available'] is True and
              hst['backend'] in ('software-hsm', 'hardware-hsm') and
              hst['hardware'] is False and
              K.open_backend('', root=td / 'kb').kind == 'local')
        # ---------------- redis perf surface + ACL
        for i in range(40):
            c.set('perf:%d' % i, i)
        keys = list(c.scan_iter(match='perf:*', count=7))
        pipe = c.pipeline([['SET', 'p1', 'a'], ['GET', 'p1'],
                           ['INCR', 'ctr']])
        exp = c.expire_scope(match='perf:*', ttl_s=60, count=10)
        smp = c.sampled_stats(n=5)
        check('redis scan/pipeline/ttl/sampling',
              len(keys) == 40 and pipe[1] == b'a' and
              exp['keys'] == 40 and exp['expired'] == 40 and
              smp['dbsize'] >= 40 and smp['types'])
        c.execute('ACL', 'SETUSER', 'alice', '>pw', 'ON', '+get', '+set',
                  '+acl', '~perf:*')
        u = FullRedisClient(host=srv.host, port=srv.port)
        u.execute('AUTH', 'alice', 'pw')
        allowed = u.get('perf:1')
        denied_del = False
        try:
            u.execute('DEL', 'perf:1')
        except Exception as e:
            denied_del = 'NOPERM' in str(e)
        denied_key = False
        try:
            u.execute('SET', 'other:k', 'v')
        except Exception as e:
            denied_key = 'NOPERM' in str(e)
        check('redis ACL enforcement',
              allowed == b'1' and denied_del and denied_key and
              u.execute('ACL', 'WHOAMI') == b'alice')
        # ---------------- vector filter / sq8 / mmap / pq
        rng = _np.random.default_rng(9)
        X = _np.vstack([c0 + 0.25 * rng.normal(size=(120, 16))
                        for c0 in rng.normal(size=(4, 16))])
        from papercrane.unified.vector import HNSWIndex
        ix = HNSWIndex(16, M=12, ef_construction=80)
        ix.add_batch([v for v in X],
                     keys=['q%d' % i for i in range(len(X))],
                     metas=[{'grp': 'g%d' % (i % 3)} for i in range(len(X))])
        f = ix.search(X[5], k=3, where={'grp': 'g%d' % (5 % 3)})
        q8 = ix.quantize_codes()
        rq = ix.recall_quantized([X[i] for i in range(8)], k=5)
        check('vector metadata filter + sq8',
              bool(f) and all(r['meta']['grp'] == 'g%d' % (5 % 3)
                              for r in f) and q8['ratio'] < 0.5 and
              rq['recall'] >= 0.5,
              'sq8 ratio=%.3f quant recall=%.2f' % (q8['ratio'],
                                                    rq['recall']))
        mv = MmapVectors(td / 'mmap' / 'v.npy', 16)
        for v in X[:200]:
            mv.append(v)
        mv.flush()
        mst = mv.stats()
        check('vector mmap storage',
              mst['n'] == 200 and mst['bytes_on_disk'] > 0 and
              mv.view().shape == (200, 16))
        pq = ProductQuantizer(16, m=4, k=64, iters=6)
        pq.train(X)
        codes = pq.encode(X)
        rec = pq.decode(codes)
        check('pq compression',
              codes.shape == (len(X), 4) and rec.shape == X.shape and
              pq.stats(len(X))['compression_vs_f64'] > 4)
        ks = kernels()
        check('optional accelerators probed',
              'numba' in ks and 'numexpr' in ks and ks['numpy'] is True)
        # ---------------- scale targets
        bm = benchmark_ivf(n=4000, dim=32, nlist=64, nprobe=16, queries=25,
                           k=10, iters=6)
        check('scale target: build < 10s',
              bm['target_build_10k_under_10s'] is True,
              'build=%.3fs (%.0f vec/s)' % (bm['build_s'],
                                            bm['build_per_s']))
        check('scale target: query p95 < 20ms',
              bm['target_query_p95_under_20ms'] is True,
              'p50=%.3fms p95=%.3fms recall=%.3f' % (
                  bm['query_ms_p50'], bm['query_ms_p95'],
                  bm['recall_at_k']))
        # ---------------- CI hardening
        bench = {'build_per_s': 600.0, 'query_ms_p50': 1.0,
                 'query_ms_p95': 2.0, 'recall_at_k': 0.95}
        C.save_baseline(td / 'perf.json', bench)
        gate_ok = C.perf_gate(td / 'perf.json', bench)
        gate_bad = C.perf_gate(td / 'perf.json',
                               dict(bench, build_per_s=100.0))
        check('ci performance gate',
              gate_ok['ok'] and gate_bad['ok'] is False and
              gate_bad['regressions'])
        art = C.sign_artifact(td / 'perf.json', key='s')
        check('ci artifact signing',
              C.verify_artifact(td / 'perf.json', key='s')['ok'] and
              art['sha256'])
        yml = C.export_ci_matrix(td / 'matrix.yml').read_text(
            encoding='utf-8')
        check('ci matrix workflow',
              'os: [ubuntu-latest' in yml and '3.12' in yml and
              'matrix.os' in yml)
        obs = C.export_observability(td / 'obs')
        vals = C.collect_metrics(m, m.root)
        check('observability export + metrics',
              obs['panels'] >= 6 and obs['rules'] >= 4 and
              'pc_guard_bindings' in vals and
              'pc_vector_vectors' in vals)
        tr = C.Tracer(td / 'traces.jsonl')
        with tr.span('unit-span', phase='test'):
            pass
        check('tracing spans',
              len(tr.spans) == 1 and tr.spans[0]['ms'] >= 0.0 and
              (td / 'traces.jsonl').is_file())
        ev = C.append_evidence(m.root, {'version': '1.3.0', 'ok': True})
        evv = C.verify_evidence_chain(m.root)
        check('evidence hash chain',
              ev['hash'] and evv['ok'] and evv['links'] == 1)
    finally:
        srv.stop()



def run_v13_cluster(td, check):
    """Section 44: real multi-process cluster drill (seed/heartbeat/HA/
    failover/2PC takeover) plus the evidence chain."""
    from papercrane.unified import ci as C
    from papercrane.unified.drill import ClusterDrill
    d = ClusterDrill(td / 'cluster', nodes=2, base_port=8960, ttl_s=3.0)
    try:
        d.start()
        ready = d.wait_ready(timeout=150)
        check('cluster drill: nodes up',
              ready['ok'] is True and len(ready['ready']) == 2,
              'ready=%s in %.1fs' % (ready['ready'], ready['seconds']))
        el0 = d.election()
        check('cluster drill: leader elected',
              bool(el0.get('leader')) and int(el0.get('fence') or 0) >= 1,
              'leader=%s fence=%s' % (el0.get('leader'), el0.get('fence')))
        st = d.status()
        check('cluster drill: live leader state',
              len(st['alive']) == 2 and st['leader'] in st['alive'])
        res = d.service_drill()
        check('cluster drill: envelope over network',
              bool(res.get('job_id') or res.get('state')),
              str(res.get('job_id') or res.get('state'))[:40])
        killed = d.kill_leader()
        check('cluster drill: leader killed',
              killed.get('ok') is True and killed.get('killed'))
        fo = d.failover(timeout=60)
        check('cluster drill: automatic failover',
              fo.get('ok') is True and fo.get('to') != fo.get('from') and
              int(fo.get('fence_after') or 0) > int(fo.get('fence_before')
                                                    or 0),
              '%s -> %s fence %s->%s' % (fo.get('from'), fo.get('to'),
                                         fo.get('fence_before'),
                                         fo.get('fence_after')))
        st2 = d.status()
        check('cluster drill: dead node not leader',
              st2['leader'] in st2['alive'] and
              len(st2['alive']) == 1)
        tx = d.tx_drill()
        check('cluster drill: 2PC takeover + adopt',
              tx.get('committed') is True and
              all(tx.get('delivered')) and
              any(a == 'redo-commit' for a in tx.get('recovered') or []),
              'recovered=%s' % (tx.get('recovered')))
        C.append_evidence(d.root, {'drill': 'cluster', 'ok': True})
        C.append_evidence(d.root, {'drill': 'cluster', 'ok': True,
                                   'fence': fo.get('fence_after')})
        v = C.verify_evidence_chain(d.root)
        check('cluster drill: evidence chain', v['ok'] and v['links'] == 2)
    finally:
        d.stop()


def run_v13_neuro_ops(td, check):
    """Section 45: neural decision-level landing + productisation."""
    import json as _j
    from papercrane.unified import Manager
    from papercrane.unified import ci as C
    from papercrane.unified import cli as CLI
    from papercrane.unified import neuro_ops as NO
    from papercrane.unified.tui import render
    m = Manager(td / 'v13n')
    with m.as_user('ADMIN', 'admin'):
        r = m.repo('app')
        r.fs.write('a.txt', 'v1')
        r.commit('i')
    g = m.guard()
    b = g.attach('file', 'app:a.txt', user='USER')
    r.fs.write('a.txt', 'v2')
    g.poll(b['id'])
    # ---- sampling distillation from real hyper decode
    dis = NO.distill_student(m, n=6, epochs=80)
    ok_dis = (dis.get('status') == 'distilled' and
              dis.get('labels', 0) >= 4 and dis.get('val', {}).get('mae')
              is not None) or dis.get('status') == 'unavailable'
    check('neuro sampling distillation',
          bool(ok_dis), 'status=%s labels=%s' % (dis.get('status'),
                                                 dis.get('labels')))
    if dis.get('status') == 'distilled':
        reg = NO.ModelRegistry(m.root / 'models')
        h1 = reg.history('guard-adapter')
        check('model registry + active pointer',
              len(h1) >= 1 and reg.active('guard-adapter') is not None)
        NO.distill_student(m, n=4, epochs=40)
        rb = reg.rollback('guard-adapter')
        check('model registry rollback',
              rb.get('ok') is True and bool(rb.get('to')))
    else:
        reg = NO.ModelRegistry(m.root / 'models')
        reg.register('guard-adapter', td / 'fake.npz', metrics={'mae': 0.1})
        reg.register('guard-adapter', td / 'fake2.npz', metrics={'mae': 0.2})
        rb = reg.rollback('guard-adapter')
        check('model registry + active pointer',
              reg.active('guard-adapter') is not None)
        check('model registry rollback', rb.get('ok') is True)
    # ---- neural decision in the loop
    dec_hi = NO.confidence_to_quota(0.9, 4)
    dec_lo = NO.confidence_to_quota(0.1, 4)
    mod = NO.modulate_quota(m, kind='file', target='app:a.txt',
                            base_max_per_hour=3, expert_conf=0.8)
    rows = [x for x in m.ledger().read(80)
            if isinstance(x, dict) and x.get('kind') == 'neuro']
    check('neural quota modulation (closed loop)',
          dec_hi['alert_level'] == 'high' and
          dec_hi['max_per_hour'] < dec_lo['max_per_hour'] and
          dec_hi['action'] == 'tighten' and
          mod['action'] in ('tighten', 'hold', 'relax') and bool(rows),
          'hi=%s lo=%s action=%s' % (dec_hi['max_per_hour'],
                                     dec_lo['max_per_hour'],
                                     mod['action']))
    # ---- vector context augmentation
    vs = m.vectors()
    vs.index_ledger(m, 'ledger', n=50)
    ctx = NO.vector_context(m, [0.05] * 8, k=3)
    check('vector context retrieval',
          ctx.get('available') is True and 'context' in ctx)
    # ---- TUI dashboard
    text = render(m, m.root)
    check('tui dashboard renders',
          'papercrane.unified dashboard' in text and
          'health' in text and 'evidence' in text and
          len(text.splitlines()) >= 8)
    # ---- CLI coverage of every group
    missing = [gp for gp in CLI.GROUPS if gp not in CLI.SUBS]
    subs_ok = all(bool(CLI.SUBS.get(gp)) for gp in CLI.SUBS)
    check('cli group coverage',
          not missing and subs_ok, 'groups=%d' % len(CLI.GROUPS))
    # ---- extended metrics
    vals = C.collect_metrics(m, m.root)
    check('extended metrics (redis/vector/guard)',
          all(k in vals for k in ('pc_redis_keys', 'pc_vector_vectors',
                                  'pc_guard_bindings', 'pc_guard_alerts')))
