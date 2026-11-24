
def run_guard_pool(td, check):
    """Section 21: smart-pool one-to-one tracking (compact)."""
    from papercrane.unified import Manager
    gm = Manager(td / 'guardm')
    with gm.as_user('ADMIN', 'admin'):
        gr = gm.repo('app')
        gr.fs.write('doc.txt', 'v1')
        gr.commit('init')
    gd = gm.guard()
    b1 = gd.attach('file', 'app:doc.txt', user='USER')
    b2 = gd.attach('repo', 'app')
    agents = {b['id']: b['agent_id'] for b in gd.status().values()}
    check('guard one-to-one agents', len(set(agents.values())) == 2)
    check('guard baseline stable',
          all(b['last']['status'] == 'stable' for b in gd.poll()))
    gr.fs.write('doc.txt', 'v2')
    gr.commit('second')
    by = {b['id']: b['last'] for b in gd.poll()}
    check('guard file drift', by[b1['id']]['changed'] is True)
    check('guard repo head move', by[b2['id']]['changed'] is True)
    gd.detach(b1['id'])
    check('guard detach', len(gd.history(b1['id'])) >= 3)


def run_neuro_hyper(td, check):
    """Section 27: hypernet + manifold + neural scheduling (compact)."""
    import os as _os
    from papercrane.unified import Manager
    from papercrane.unified import neuro as N
    old_env = _os.environ.get('PC_GUARD_EXPERT_DIR')
    _os.environ['PC_GUARD_EXPERT_DIR'] = str(td / 'hx_models')
    (td / 'hx_models').mkdir(parents=True, exist_ok=True)
    try:
        inv27 = N.inventory(force=True)
        check('hypernet real assets', len(inv27.get('hyper', [])) >= 1)
        tm27 = N.train_manifold_expert('file', epochs=30, n_streams=12,
                                       seq_len=5)
        check('manifold gru training',
              tm27['report']['acc_drift'] >= 0.7,
              'd=%.3f' % tm27['report']['acc_drift'])
        hm = Manager(td / 'hxm')
        with hm.as_user('ADMIN', 'admin'):
            hr = hm.repo('app')
            hr.fs.write('doc.txt', 'x')
            hr.commit('i')
        hg = hm.guard()
        hb = hg.attach('file', 'app:doc.txt', user='USER')
        for i in range(6):
            hr.fs.write('doc.txt', 'y' + str(i))
            hg.poll(hb['id'])
        hp = hg.predict(hb['id'])
        check('manifold predict fused', hp.get(hb['id'], {}).get('arch')
              == 'gru')
        hm.images().build('hello',
                          {'cmd': ['python', '-c', 'print(1)'],
                           'expect': [], 'timeout_s': 30})
        jrec = hm.sched().submit('hello', workspace=str(td))
        check('neural scheduling',
              bool((jrec.get('neural') or {}).get('used')))
    finally:
        if old_env is None:
            _os.environ.pop('PC_GUARD_EXPERT_DIR', None)
        else:
            _os.environ['PC_GUARD_EXPERT_DIR'] = old_env


def run_quantum_hyper(td, check):
    """Section 28: real quantum features + hyper probe (compact)."""
    import os as _os
    from papercrane.unified import Manager
    from papercrane.unified import neuro as N
    old_env = _os.environ.get('PC_GUARD_EXPERT_DIR')
    _os.environ['PC_GUARD_EXPERT_DIR'] = str(td / 'qh_models')
    (td / 'qh_models').mkdir(parents=True, exist_ok=True)
    try:
        qh = Manager(td / 'qhm')
        with qh.as_user('ADMIN', 'admin'):
            qhr = qh.repo('app')
            qhr.fs.write('doc.txt', 'x')
            qhr.commit('i')
        qg = qh.guard()
        qb = qg.attach('file', 'app:doc.txt', user='USER')
        for i in range(6):
            qhr.fs.write('doc.txt', 'y' + str(i))
            qg.poll(qb['id'])
        qs = N.quantum_stats_from_ledger(qh, 'file')
        check('quantum ledger stats real', qs is not None and
              qs['entropy'] > 0 and qs['rows'] >= 4,
              'ent=%.3f' % (qs or {}).get('entropy', -1))
        trq = N.train_manifold_expert('file', epochs=25, n_streams=10,
                                      quantum_stats=qs)
        check('quantum manifold training',
              trq['report']['acc_drift'] >= 0.7 and
              trq['report']['quantum'] is True)
        check('hypernet real probe', N.hyper_probe('HYPER_V3R').get('ok')
              is True)
        check('route decode default off',
              N.neuro_route('lib', 'images', 'poll').get('decode') == 'off')
    finally:
        if old_env is None:
            _os.environ.pop('PC_GUARD_EXPERT_DIR', None)
        else:
            _os.environ['PC_GUARD_EXPERT_DIR'] = old_env


def run_global_ext(td, check):
    """Section 29: federation/subscription/ns-write/entropy/session."""
    import time as _t29
    from papercrane.unified import Manager
    from papercrane.unified.qc import MessageBus
    m1 = Manager(td / 'g1')
    with m1.as_user('ADMIN', 'admin'):
        r1 = m1.repo('app')
        r1.fs.write('doc.txt', 'x')
        r1.commit('i')
    g1 = m1.guard()
    b1 = g1.attach('file', 'app:doc.txt', user='USER', protected=True)
    for i in range(5):
        r1.fs.write('doc.txt', 'y' + str(i))
        g1.poll(b1['id'])
    risk = g1.status(b1['id'])['last'].get('risk') or {}
    check('ext risk three-source', 'tier' in risk and 'triple_high' in risk)
    sr = m1.sec.session_risk('USER')
    check('ext session risk', sr.get('tier') in ('low', 'medium', 'high'))
    check('ext quantum entropy source', g1.quantum_entropy() > 0)
    m2 = Manager(td / 'g2')
    with m2.as_user('ADMIN', 'admin'):
        rr2 = m2.repo('app')
        rr2.fs.write('doc.txt', 'x')
        rr2.commit('i')
    fpush = g1.fed_push(str(m2.root))
    files = list((td / 'g2' / 'guard' / 'imports').glob('*.json'))
    imp = m2.guard().fed_import(str(files[-1])) if files else {'imported': 0}
    check('ext federation', fpush['bindings'] >= 1 and imp['imported'] >= 1)
    check('ext teams view', 'USER' in m1.guard().teams())
    q29 = MessageBus(td / 'g1' / 'queues', 'subq')
    got29 = []
    sub = q29.subscribe(lambda m: got29.append(m), interval=0.1, max_calls=3)
    for i in range(3):
        q29.put({'i': i})
    for _ in range(30):
        if len(got29) >= 3:
            break
        _t29.sleep(0.2)
    sub['stop'].set()
    check('ext queue subscribe', len(got29) == 3)
    rule_txt = ('[{"when": {"kind": "file", "level": ["rewrite"]},'
                ' "then": {"actions": ["snapshot"]}}]')
    wres = m1.ns.set('/etc/papercrane/guard-rules.json', rule_txt)
    check('ext ns write rules', wres['applied'] == 'guard-rules')
    pres = m1.ns.set('/etc/papercrane/policy.json', '{"max_fail_attempts": 3}')
    check('ext ns write policy', pres['applied'] == 'policy')


def run_landing_ext(td, check):
    """Section 30: landing - E1/C3/D2/C4/A3/B2/B3/A4."""
    from papercrane.unified import Manager
    from papercrane.unified.keys import KeyVault
    from papercrane.unified.qc import MessageBus
    from papercrane.unified.tx import TxManager
    from papercrane.unified import neuro as N
    lm = Manager(td / 'l1')
    with lm.as_user('ADMIN', 'admin'):
        lr = lm.repo('app')
        lr.fs.write('doc.txt', 'x')
        lr.commit('i')
    gl = lm.guard()
    bl = gl.attach('file', 'app:doc.txt', user='USER', protected=True)
    lr.fs.write('doc.txt', 'y1')
    gl.poll(bl['id'])
    lr.fs.write('doc.txt', 'y2')
    gl.poll(bl['id'])
    tp = gl.target_profile(bl['id'])
    check('land E1 target profile', tp['target'] == 'app:doc.txt' and
          len(tp['drift_hours']) >= 1)
    qq = gl.quota_hourly(bl['id'], max_per_hour=1)
    check('land C3 hourly quota', qq['drifts_this_hour'] >= 2 and
          qq['over'] is True)
    k30 = gl.kpi_ledger()
    check('land D2 kpi ledger', k30.get('snapshotted') is True and
          k30['kpi']['drifts'] >= 2)
    kv30 = KeyVault(td / 'kv30')
    kv30.get_channel_key('c1')
    st30 = kv30.master_steward()
    check('land C4 steward', st30['channels'] >= 1 and 'age_days' in st30)
    check('land A3 adapter slot',
          N.hyper_distill_note('file').get('status') == 'slot-ready')
    qd2 = td / 'tx30'
    qa30 = MessageBus(qd2, 'qa')
    txA = TxManager(qd2, leader_id='A')
    txB = TxManager(qd2, leader_id='B')
    tid30 = txA.begin(['qa'])
    txA.stage(tid30, 'qa', {'v': 1})
    txA.prepare(tid30)
    txB.recover(leader='B')
    still_hidden = qa30.get(0.5) is None
    txA.commit(tid30)
    delivered30 = qa30.get(2.0)
    check('land B2 leader epoch', still_hidden and
          delivered30 is not None and delivered30['v'] == 1)
    rm1 = Manager(td / 'r1')
    rm2 = Manager(td / 'r2')
    rm1.images().build('hello',
                       {'cmd': ['python', '-c', 'print(1)'],
                        'expect': [], 'timeout_s': 30})
    rm2.images().build('hello',
                       {'cmd': ['python', '-c', 'print(1)'],
                        'expect': [], 'timeout_s': 30})
    rid30 = rm1.sched().submit_remote(str(rm2.root), 'hello')
    got30 = rm2.sched().poll_remote_imports(workspace=str(td))
    check('land B3 remote submit', rid30.startswith('rjob-') and
          got30 and got30[0].get('state') == 'DEPLOYED')
    bl2 = gl.attach('file', 'app:doc.txt', user='USER')
    rid2 = gl.rule_add({'when': {'kind': 'file', 'level': ['rewrite']},
                        'then': {'actions': ['snapshot']}})
    lr.fs.write('doc.txt', 'zzz-rewrite')
    gl.poll(bl2['id'])
    det30 = gl.status(bl2['id'])['last']['detail']
    check('land A4 rule-neural', ('rule=' + rid2) in det30)
    gl.rule_rm(rid2)



def run_cluster_2pc(td, check):
    """Section 31: B2 cluster 2PC - participant discovery, epoch clock,
    standby promote/adopt replay, redis queue adapter (fakeredis)."""
    from papercrane.unified.qc import MessageBus
    from papercrane.unified.tx import TxManager, RedisTxCoordinator
    import fakeredis
    croot = td / 'ctx'
    qa = MessageBus(croot, 'qa')
    qb = MessageBus(croot, 'qb')
    mA = TxManager(croot, leader_id='A', epoch=1)
    tid = mA.begin(['qa', 'qb'])
    mA.stage(tid, 'qa', {'v': 1})
    mA.stage(tid, 'qb', {'v': 2})
    mA.prepare(tid)
    mA.commit(tid)
    disc = mA.discover_participants()
    check('B2 participant discovery',
          any(x['queue'] == 'qa' and x['dir'] for x in disc) and
          any(x['queue'] == 'qb' and x['journals'] >= 1 for x in disc))
    cs = mA.cluster_status()
    check('B2 epoch clock',
          cs['epoch'] == 1 and cs['leader'] == 'A' and
          cs['journals'].get('COMMITTED', 0) >= 1)
    rp = mA.journal_replay()
    check('B2 log replay view',
          rp and rp[0]['replayable'] is True and rp[0]['pending_files'] == 0)
    mB = TxManager(croot, leader_id='B', epoch=0)
    mB.promote('B')
    acts1 = mB.recover()
    check('B2 standby foreign leader',
          any(a['action'] == 'foreign-leader' for a in acts1))
    acts2 = mB.recover(adopt='A')
    check('B2 standby adopt replay',
          any(a['action'] == 'redo-commit' for a in acts2))
    tidB = mB.begin(['qa'])
    mB.stage(tidB, 'qa', {'v': 3})
    mB.prepare(tidB)
    mB.commit(tidB)
    mineB = [x for x in mB.list_txs() if x['tx_id'] == tidB]
    check('B2 journal epoch stamp',
          bool(mineB) and mineB[0]['leader'] == 'B' and
          mineB[0]['epoch'] == 1)
    mS = TxManager(croot, leader_id='S', epoch=0)
    actsS = mS.recover()
    check('B2 stale standby epoch guard',
          bool(actsS) and all(a['action'] == 'epoch-ahead' for a in actsS))
    fake = fakeredis.FakeStrictRedis()
    r1 = MessageBus(td / 'rr', 'rq1', kind='redis')
    r1._redis = fake
    r2 = MessageBus(td / 'rr', 'rq2', kind='redis')
    r2._redis = fake
    crd = RedisTxCoordinator(td / 'rr2', coordinator_id='C1')
    crd.add_bus(r1).add_bus(r2)
    rid = crd.begin(['rq1', 'rq2'])
    crd.stage(rid, 'rq1', {'k': 'a'})
    crd.stage(rid, 'rq2', {'k': 'b'})
    crd.prepare(rid)
    doc = crd._load(rid)
    doc['decision'] = 'COMMITTED'   # crash right after the decision write
    crd._save(doc)
    st = RedisTxCoordinator(td / 'rr2', coordinator_id='C2')
    st.add_bus(r1).add_bus(r2)
    recs = st.recover()
    check('B2 redis crash replay',
          any(a['action'] == 'redo-commit' for a in recs))
    g1 = r1.get(0.4)
    g2 = r2.get(0.4)
    check('B2 redis atomic delivery',
          g1 is not None and g1['k'] == 'a' and
          g2 is not None and g2['k'] == 'b')
    st.recover()
    check('B2 redis redo idempotent',
          r1.get(0.2) is None and r2.get(0.2) is None)
    actsF = TxManager(td / 'rr2').recover()
    check('B2 file manager skips redis journals',
          any(a['action'] == 'redis-journal' for a in actsF))


def run_v14_ops(td, check):
    """Section 32: v0.14 ops - B3 remote executor + failover, C3 object
    quota with habits cross-check, C4 rotation plan + night window +
    explicit-key persist policy."""
    import time as _t32
    from papercrane.unified import Manager
    from papercrane.unified.keys import KeyVault
    from papercrane.unified.qc import QuantumChannel

    def _epoch_at(hour):
        lt = list(_t32.localtime())
        lt[3] = hour
        return _t32.mktime(tuple(lt))

    ra = Manager(td / 'ra')
    rb = Manager(td / 'rb')
    rc = Manager(td / 'rc')
    for m in (ra, rb):
        m.images().build('hello',
                         {'cmd': ['python', '-c', 'print(1)'],
                          'expect': [], 'timeout_s': 30})
    sb = rb.sched()
    sb.register_node('node-b')
    check('B3 node health',
          sb.node_health('node-b')['healthy'] is True and
          sb.node_health('ghost')['healthy'] is False)
    rid = ra.sched().submit_remote(str(rb.root), 'hello',
                                   reply_to=str(ra.root))
    res = sb.poll_remote_imports(workspace=str(td), node_id='node-b')
    check('B3 remote executor v1',
          bool(res) and res[0].get('state') == 'DEPLOYED')
    acks = ra.sched().collect_remote_results()
    check('B3 result ack roundtrip',
          len(acks) == 1 and acks[0]['job_id'] == rid and
          acks[0]['state'] == 'DEPLOYED')
    rid2 = ra.sched().submit_remote(str(rb.root), 'hello', service=True,
                                    interval_s=0.4,
                                    reply_to=str(ra.root))
    res2 = sb.poll_remote_imports(workspace=str(td), node_id='node-b')
    check('B3 remote service registered',
          bool(res2) and res2[0]['state'] == 'SERVICE-REGISTERED')
    did = res2[0]['daemon']
    _t32.sleep(1.2)
    check('B3 daemon cross-machine watch',
          sb.daemon().status(did).get('last_state') == 'DEPLOYED')
    sb.daemon().stop(did)
    dm = sb.daemon().register('missing-img', kind='watch', restart=True,
                              max_restarts=1, backoff_base_s=0.05,
                              failover_root=str(rc.root),
                              remote_job='rjob-fx',
                              reply_to=str(ra.root))
    sb.daemon().start(dm)
    _t32.sleep(1.8)
    sb.daemon().stop(dm)
    notes = list((rb.root / 'sched' / 'notices').glob('*failover*.json'))
    impc = list((rc.root / 'sched' / 'imports').glob('*.json'))
    check('B3 failover notice + handoff',
          len(notes) == 1 and len(impc) >= 1 and
          'failover-of:rjob-fx' in impc[0].read_text(encoding='utf-8'))
    rc.sched().poll_remote_imports(workspace=str(td))
    acks2 = ra.sched().collect_remote_results(clear=False)
    check('B3 failover execution ack',
          any(a.get('state') == 'FAILED' for a in acks2))
    gm = Manager(td / 'gm')
    with gm.as_user('ADMIN', 'admin'):
        gr = gm.repo('app')
        gr.fs.write('doc.txt', 'x')
        gr.commit('i')
    gl = gm.guard()
    gl.object_quota_register('file', 'app:doc.txt', max_per_hour=2)
    e0 = gl.enforce_object_quota('file', 'app:doc.txt', user='USER')
    led = gm.ledger()
    led.append('file', 'app:doc.txt', 'poll',
               status='content drift:minor', changed=True)
    led.append('file', 'app:doc.txt', 'poll',
               status='content drift:minor', changed=True)
    e1 = gl.enforce_object_quota('file', 'app:doc.txt', user='USER')
    check('C3 object rate quota',
          e0['allowed'] is True and e1['count'] == 2 and e1['over'] is True)
    off = (e1['hour'] + 1) % 24
    e2 = gl.enforce_object_quota('file', 'app:doc.txt', user='USER',
                                 allowed_hours=[off])
    check('C3 time-window quota',
          e2['allowed'] is False and 'window' in e2['reasons'])
    e3 = gl.enforce_object_quota('file', 'app:doc.txt', user='USER',
                                 strict=True)
    check('C3 strict block recorded',
          e3['over'] is True and e3['recorded'] is True and
          'available' in e3['habit'])
    kv = KeyVault(td / 'kv')
    kv.get_channel_key('c1')
    p0 = kv.rotation_plan()
    kv.set_rotation_policy(rotate_after_days=0)
    p1 = kv.rotation_plan()
    check('C4 rotation plan due alarm',
          p0['due'] is False and p1['due'] is True and
          p1['alarm'] == 'ROTATE-DUE')
    in3, h3 = kv.night_window(when=_epoch_at(3))
    in11, h11 = kv.night_window(when=_epoch_at(11))
    check('C4 night window detection',
          in3 is True and h3 == 3 and in11 is False and h11 == 11)
    nw = kv.night_reencrypt_window()
    check('C4 window gated run',
          nw['reason'] in ('outside-window', 'window'))
    nw1 = kv.night_reencrypt_window(force=True)
    check('C4 night re-encrypt run',
          nw1['rotated'] is True and nw1['reencrypted'] >= 1 and
          nw1['new_key_id'] != nw1['old_key_id'])
    kv.set_rotation_policy(rotate_after_days=90)
    raw = bytes(range(32))
    kv2 = KeyVault(td / 'kv2')
    kv2.set_explicit_key_policy(True)
    blocked = False
    try:
        QuantumChannel(td / 'kv2', 'chx', key=raw)
    except QuantumChannel.Error as e:
        blocked = 'BLOCKED' in str(e)
    check('C4 explicit-key persist block', blocked)
    kv2.import_explicit_key('chx', raw)
    q2 = QuantumChannel(td / 'kv2', 'chx')
    check('C4 imported key vault custody', q2._key == raw)
    kv2.set_explicit_key_policy(False)
    ok3 = False
    try:
        q3 = QuantumChannel(td / 'kv2', 'chy', key=raw)
        ok3 = q3._key == raw
    except Exception:
        ok3 = False
    check('C4 policy off allows bypass', ok3)



def run_v15_boundaries(td, check):
    """Section 33: v0.15 boundary resolution - real network RPC transport,
    redis real/fake store probe + shared injection, C3 cold-start policy,
    C4 timezone/clock-aware night window."""
    import time as _t33
    from papercrane.unified import Manager
    from papercrane.unified.remote import (NodeRpcServer, NodeRpcClient,
                                           NodeRpcError)
    from papercrane.unified.qc import MessageBus, probe_redis_store
    from papercrane.unified.tx import RedisTxCoordinator
    from papercrane.unified.keys import KeyVault
    from papercrane.unified.agentsched import make_remote_envelope
    import calendar as _cal
    rm = Manager(td / 'rm')
    rm.images().build('hello',
                      {'cmd': ['python', '-c', 'print(1)'],
                       'expect': [], 'timeout_s': 30})
    srv = NodeRpcServer(rm.sched(), workspace=str(td)).start()
    try:
        cli = NodeRpcClient(srv.url)
        h = cli.health()
        check('B3 RPC node health over http',
              h.get('healthy') is True and
              h.get('protocol') == 'papercrane.remote-executor.v1')
        env = make_remote_envelope('hello', note='via-http')
        rec = cli.submit(env)
        check('B3 RPC submit executes on node',
              rec.get('state') == 'DEPLOYED' and
              rec.get('note') == 'remote:' + env['job_id'])
        rec2 = cli.submit_remote('hello', kind='cli')
        check('B3 RPC shared-envelope factory',
              rec2.get('state') == 'DEPLOYED')
        gated = False
        try:
            cli.submit({'protocol': 'bogus.v9', 'image': 'x'})
        except NodeRpcError as e:
            gated = '400' in str(e)
        check('B3 RPC protocol gate', gated)
    finally:
        srv.stop()
    store, kind = probe_redis_store()
    _, kind2 = probe_redis_store('redis://127.0.0.1:1')
    check('B2 redis store probe explicit',
          kind == 'fakeredis' and kind2.startswith('unreachable'))
    b1 = MessageBus(td / 'rs', 'rq1', kind='redis', redis_store=store)
    b2 = MessageBus(td / 'rs', 'rq2', kind='redis', redis_store=store)
    crd = RedisTxCoordinator(td / 'rs')
    crd.add_bus(b1).add_bus(b2)
    tid = crd.begin(['rq1', 'rq2'])
    crd.stage(tid, 'rq1', {'n': 1})
    crd.stage(tid, 'rq2', {'n': 2})
    crd.prepare(tid)
    crd.commit(tid)
    g1 = b1.get(0.4)
    g2 = b2.get(0.4)
    check('B2 redis shared-store injection 2PC',
          b1._redis is store and b2._redis is store and
          g1 is not None and g1['n'] == 1 and
          g2 is not None and g2['n'] == 2)
    gm = Manager(td / 'v33gm')
    with gm.as_user('ADMIN', 'admin'):
        gr = gm.repo('app')
        gr.fs.write('doc.txt', 'x')
        gr.commit('i')
    gl = gm.guard()
    gl.object_quota_register('file', 'app:doc.txt', max_per_hour=5,
                             cold_start='strict')
    e1 = gl.enforce_object_quota('file', 'app:doc.txt', user='NEWBIE')
    check('C3 cold-start strict weights suspect',
          e1['cold'] is True and e1['suspect'] is True and
          e1['weighted'] == 1 and 'cold-start' in e1['reasons'])
    gl.object_quota_remove('file', 'app:doc.txt')
    gl.object_quota_register('file', 'app:doc.txt', max_per_hour=5,
                             cold_start='audit')
    e2 = gl.enforce_object_quota('file', 'app:doc.txt', user='NEWBIE')
    rows = gm.ledger().read(50)
    aud = [r for r in rows
           if isinstance(r, dict) and r.get('kind') == 'quota']
    check('C3 cold-start audit row',
          e2['cold'] is True and e2['suspect'] is False and
          e2['recorded'] is True and
          bool(aud) and aud[0]['status'] == 'ALLOW-cold')
    kv = KeyVault(td / 'v33kv')
    kv.get_channel_key('c1')
    in3, h3 = kv.night_window(when=_cal.timegm((2026, 9, 10, 3, 0, 0)),
                              tz='utc')
    in11, h11 = kv.night_window(when=_cal.timegm((2026, 9, 10, 11, 0, 0)),
                                tz='utc')
    check('C4 UTC window evaluation',
          in3 is True and h3 == 3 and in11 is False and h11 == 11)
    in8, h8 = kv.night_window(when=_cal.timegm((2026, 9, 10, 20, 0, 0)),
                              tz=8)  # 20:00Z == 04:00 at UTC+8
    check('C4 fixed-offset clock', in8 is True and h8 == 4)
    kv.set_rotation_policy(rotate_after_days=0)
    nw = kv.night_reencrypt_window(force=True, tz='utc')
    check('C4 re-encrypt honours clock source',
          nw['rotated'] is True and nw['tz'] == 'utc')



def run_v16_net(td, check):
    """Section 34: v0.16 - self-built RESP2 redis over real TCP, real
    cross-process node drill, C4 IANA/DST timezones, hyper decode
    evidence landed in the ledger."""
    import os as _os16
    import subprocess as _sp16
    import sys as _sys16
    import time as _t16
    import calendar as _cal16
    from papercrane.unified import Manager
    from papercrane.unified.qc import MessageBus, probe_redis_store
    from papercrane.unified.tx import RedisTxCoordinator
    from papercrane.unified.keys import KeyVault, KeyVaultError
    from papercrane.unified.remote import NodeRpcClient
    from papercrane.unified.redis_server import (MiniRedisServer,
                                                 MiniRedisClient)
    from papercrane.unified import neuro as _N16
    srv16 = MiniRedisServer().start()
    store16, kind16 = probe_redis_store(srv16.url)
    b1 = MessageBus(td / 'sr', 'ra', kind='redis', redis_store=store16)
    b2 = MessageBus(td / 'sr', 'rb', kind='redis', redis_store=store16)
    crd16 = RedisTxCoordinator(td / 'sr')
    crd16.add_bus(b1).add_bus(b2)
    tid16 = crd16.begin(['ra', 'rb'])
    crd16.stage(tid16, 'ra', {'k': 'a'})
    crd16.stage(tid16, 'rb', {'k': 'b'})
    crd16.prepare(tid16)
    crd16.commit(tid16)
    g16a = b1.get(0.5)
    g16b = b2.get(0.5)
    check('self-redis 2PC real tcp',
          kind16 in ('real-redis', 'self-redis') and
          g16a is not None and g16a['k'] == 'a' and
          g16b is not None and g16b['k'] == 'b')
    mc16 = MiniRedisClient(host=srv16.host, port=srv16.port)
    mc16.rpush('xq', '1', '2')
    mres = mc16.brpop('xq', timeout=1)
    check('self-redis client parity',
          mc16.ping() is True and mres is not None and mres[1] == b'2')
    srv16.stop()
    _, k16b = probe_redis_store('redis://127.0.0.1:%d' % srv16.port)
    check('self-redis unreachable explicit',
          k16b.startswith('unreachable'))
    # ---- real cross-process node drill (separate python process)
    nroot = td / 'pnode16'
    script = td / 'node_proc.py'
    script.write_text(
        "import sys, time" + chr(10) +
        "from pathlib import Path" + chr(10) +
        "from papercrane.unified import Manager" + chr(10) +
        "from papercrane.unified.remote import NodeRpcServer" + chr(10) +
        "root = Path(sys.argv[1])" + chr(10) +
        "m = Manager(root)" + chr(10) +
        "m.images().build('hello', {'cmd': ['python', '-c', 'print(1)']," + chr(10) +
        "                          'expect': [], 'timeout_s': 30})" + chr(10) +
        "srv = NodeRpcServer(m.sched(), host='127.0.0.1', port=0," + chr(10) +
        "                    workspace=str(root)).start()" + chr(10) +
        "(root / 'node_url.txt').write_text(srv.url, encoding='utf-8')" + chr(10) +
        "try:" + chr(10) +
        "    while True:" + chr(10) +
        "        time.sleep(3600)" + chr(10) +
        "except KeyboardInterrupt:" + chr(10) +
        "    pass" + chr(10) +
        "finally:" + chr(10) +
        "    srv.stop()", encoding='utf-8')
    env16 = dict(_os16.environ)
    repo16 = _os16.getcwd()
    env16['PYTHONPATH'] = repo16 + _os16.pathsep + env16.get('PYTHONPATH', '')
    proc16 = _sp16.Popen([_sys16.executable, '-X', 'utf8', str(script),
                          str(nroot)], cwd=repo16, env=env16,
                         stdout=_sp16.DEVNULL, stderr=_sp16.DEVNULL)
    url16 = None
    try:
        for _ in range(300):
            if (nroot / 'node_url.txt').is_file():
                url16 = (nroot / 'node_url.txt').read_text(
                    encoding='utf-8').strip()
                break
            if proc16.poll() is not None:
                break
            _t16.sleep(0.2)
        check('cross-process node drill up',
              url16 is not None and proc16.poll() is None)
        if url16:
            cli16 = NodeRpcClient(url16)
            h16 = cli16.health()
            r16 = cli16.submit_remote('hello', kind='cli')
            check('cross-process envelope executed',
                  h16.get('healthy') is True and
                  r16.get('state') == 'DEPLOYED')
    finally:
        if proc16.poll() is None:
            proc16.terminate()
        try:
            proc16.wait(timeout=10)
        except Exception:
            try:
                proc16.kill()
            except Exception:
                pass
    check('cross-process node terminated', proc16.poll() is not None)
    # ---- C4 IANA/DST
    kv16 = KeyVault(td / 'kv16')
    kv16.get_channel_key('c1')
    s16 = _cal16.timegm((2026, 7, 1, 7, 0, 0))
    w16 = _cal16.timegm((2026, 1, 15, 7, 0, 0))
    inS, hS = kv16.night_window(when=s16, window='03:00-05:00',
                                tz='America/New_York')
    inW, hW = kv16.night_window(when=w16, window='03:00-05:00',
                                tz='America/New_York')
    inF, hF = kv16.night_window(when=s16, window='03:00-05:00', tz=-5)
    check('C4 IANA dst modeled',
          inS is True and hS == 3 and inW is False and hW == 2 and
          inF is False and hF == 2)
    bad16 = False
    try:
        kv16.night_window(when=s16, tz='Not/AZone')
    except KeyVaultError:
        bad16 = True
    check('C4 unknown tz rejected', bad16)
    # ---- neuro hyper decode evidence landed in the ledger
    hm16 = Manager(td / 'hm16')
    with hm16.as_user('ADMIN', 'admin'):
        hr16 = hm16.repo('app')
        hr16.fs.write('d.txt', 'x')
        hr16.commit('i')
    ev16 = _N16.hyper_evidence(hm16, tag='HYPER_V3R', word=0x00000093)
    check('neuro hyper decode evidence',
          ev16.get('status') == 'decoded' and
          ev16.get('ledger') is True and
          isinstance(ev16.get('fields'), dict) and ev16.get('fields'))
    hrows = [r for r in hm16.ledger().read(50)
             if isinstance(r, dict) and r.get('kind') == 'hyper']
    check('neuro ledger hyper row',
          bool(hrows) and hrows[-1]['status'] == 'HYPER-DECODE')
