# _sfe_v12_sections.py - papercrane.unified v1.2.0 selftest sections
# (global compute pooling: no-central consensus, tunnel balancing,
#  MoE sparse activation, dual-domain allocation).


def run_v12_pool(td, check):
    """Section 42: 5.1-5.4 global pool / tunnel / QIS scheduling."""
    import json as _json
    from papercrane.unified import Manager
    from papercrane.unified.pool import GlobalPool, PoolError
    from papercrane.unified.redis_full import FullRedisServer
    from papercrane.unified.qc import probe_redis_store
    srv = FullRedisServer().start()
    try:
        store, kind = probe_redis_store(srv.url)
        m = Manager(td / 'poolA')
        rt = m.redis(store=store, kind=kind)
        p = GlobalPool(m, node_id='node-A', pcu_total=32, pcu_cluster=8,
                       qubits=8, emram_gb=32, qis_channels=4)
        st = p.stats()
        check('pool four-domain wiring',
              len(st['domains']) == 4 and st['units'] == 18 and
              st['scheduler'] == 'PCUScheduler' and st['kuramoto'] is True,
              'units=%d sched=%s' % (st['units'], st['scheduler']))
        check('pool qis rtl inventory',
              st['qis_rtl']['present'] and st['qis_rtl']['channels'] >= 1,
              'present=%d ch=%d' % (len(st['qis_rtl']['present']),
                                    st['qis_rtl']['channels']))
        check('pool fabric links',
              st['fabric']['migration_links'] >= 1 and
              st['fabric']['expert_links'] >= 1)
        asleep = [u for u in p.units.values() if not u.active]
        check('pool telemetry + sleeping barriers',
              bool(asleep) and all(u.tunnel_current_ua == 0.0 and
                                   u.barrier_loss == 1.0 and
                                   u.barrier_on is False for u in asleep))
        g = p.gate('wave-task', k=2)
        act = p.activation_stats()
        check('moe sparse activation',
              len(g['experts']) == 2 and g['sleeping'] > 0 and
              g['static_saved_w'] > 0 and act['active'] < act['units'],
              'awake=%d asleep=%d saved=%.2fW' % (len(g['experts']),
                                                  g['sleeping'],
                                                  g['static_saved_w']))
        check('moe gate deterministic',
              [e['expert'] for e in p.gate('wave-task', k=2)['experts']] ==
              [e['expert'] for e in g['experts']])
        alloc = p.allocate({'pcu': 12, 'quantum': 2, 'emram': 16,
                            'qis': 20}, owner='AGENT-X')
        loaded = [u for u in p.units.values() if u.load > 0]
        check('dual-domain allocate',
              alloc['taken'] and alloc['taken'][0]['pcus'] == 12 and
              all(u.active for u in loaded))
        denied = False
        try:
            p.allocate({'pcu': 9999}, owner='GREEDY')
        except PoolError as e:
            denied = 'insufficient capacity' in str(e)
        check('pool capacity denial', denied)
        rel = p.release(alloc['alloc'])
        check('pool release', rel['released'] == alloc['alloc'] and
              round(sum(u.load for u in p.units_of('pcu')), 3) == 0.0)
        hot = p.units['pcu-c0']
        hot.load = round(hot.capacity * 0.95, 3)
        p.sample_telemetry()
        before = len(p.hotspots(load_ratio=0.7))
        rb = p.rebalance(load_ratio=0.7)
        caps_ok = all(u.crosstalk <= p.crosstalk_cap and
                      u.temp_c <= p.temp_cap for u in p.units.values())
        check('tunnel rebalance moves load',
              before >= 1 and rb['moves'] and rb['moved'] > 0 and
              rb['hotspots_after'] < before,
              'moves=%d moved=%.2f before=%d after=%d' % (
                  len(rb['moves']), rb['moved'], before,
                  rb['hotspots_after']))
        check('rebalance honours caps + wakes cold expert',
              caps_ok and rb['woke'] >= 1)
        pb = GlobalPool(Manager(td / 'poolB'), node_id='node-B',
                        pcu_total=16)
        pb.mgr._redis_rt = rt
        p.sync(2)
        pb.sync(2)
        sa = p.sync(2)
        sb = pb.sync(2)
        csa = p.consensus_state()
        csb = pb.consensus_state()
        check('no-central gossip converges',
              'node-B' in csa['peers'] and 'node-A' in csb['peers'] and
              csa['central'] is False and csb['central'] is False,
              'peers A=%s B=%s' % (csa['peers'], csb['peers']))
        aggs = [h.get('agreement') for h in
                (sa['history'] + sb['history'])]
        check('consensus metrics',
              0.0 <= csa['order_parameter'] <= 1.0 and
              any(a is not None for a in aggs),
              'agreements=%s' % [a for a in aggs if a is not None])
        check('decentralised dispatch plan',
              GlobalPool.collaboration(['n1', 'n2'])['central'] is False)
        rows = [r for r in m.ledger().read(100)
                if isinstance(r, dict) and r.get('kind') == 'pool']
        check('pool audit trail', len(rows) >= 5,
              'rows=%d' % len(rows))
        met = p.metrics()
        check('pool metrics export',
              all(k in met for k in ('pool_activation_ratio',
                                     'pool_static_saved_w',
                                     'pool_coherence',
                                     'pool_order_parameter')))
    finally:
        srv.stop()
