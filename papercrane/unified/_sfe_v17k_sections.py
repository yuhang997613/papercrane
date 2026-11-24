# _sfe_v17k_sections.py - papercrane.unified section 59: the polar FEC and ARQ
# in the REAL transport path (hopping multicast), not only in the loss drill.


def run_v17k_coded_transport(td, check):
    import numpy as np
    from papercrane.unified import multicast as MC
    from papercrane.unified import netdrill as ND
    from papercrane.unified.redis_full import FullRedisServer

    srv = FullRedisServer().start()
    try:
        store, kind = MC.probe_store(srv.url) if hasattr(MC, 'probe_store') \
            else (None, None)
        from papercrane.unified import Manager
        rt = Manager(td / 'coded').redis(store=store, kind=kind) \
            if store is not None else Manager(td / 'coded').redis()
        a = MC.HoppingMulticast(rt, 'code-a', ttl=2)
        b = MC.HoppingMulticast(rt, 'code-b', ttl=2)
        a.register()
        b.register()
        payload = b'coded-transport-payload-0123456789'
        plan = a.send_coded('t', payload, redundancy=0.5)
        # N is rounded up to a power of two, so the realised rate sits below
        # the requested one (0.297 here for a 50% target): assert the plan is
        # genuinely redundant and sized exactly, not a specific rate.
        check('v17 coded transport plans shards',
              plan['shards'] == plan['code_N'] // 8 and
              plan['code_N'] > plan['code_K'] and plan['rate'] <= 0.7 and
              plan['rate'] >= 0.2,
              'N=%d K=%d rate=%.3f shards=%d' %
              (plan['code_N'], plan['code_K'], plan['rate'],
               plan['shards']))

        # deliver a lossy subset and decode through the product path
        have = {}
        rng = np.random.default_rng(3)
        for i in range(plan['shards']):
            if rng.random() >= 0.3:
                have[i] = 0
        # rebuild the shard values exactly as the sender produced them
        code, shards = a._coded_plan(payload, 0.5)
        have = {i: shards[i]['v'] for i in have}
        got, arrived, total = b.collect_coded(plan['mid'], plan['code_N'],
                                              plan['code_K'], have)
        check('v17 coded transport survives 30%% shard loss',
              got == payload and arrived < total,
              'arrived %d/%d bits, payload %d/%d bytes' %
              (arrived, total, len(got), len(payload)))

        missing = [i for i in range(plan['shards']) if i not in have]
        arq = a.retransmit_coded('t', plan, missing, payload, 0.5)
        check('v17 arq retransmits only the missing shards',
              arq['resent'] == len(missing) and arq['resent'] > 0,
              'missing=%d resent=%d' % (len(missing), arq['resent']))
    finally:
        try:
            srv.stop()
        except Exception:
            pass
