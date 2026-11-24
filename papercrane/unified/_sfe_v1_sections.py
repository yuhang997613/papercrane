# _sfe_v1_sections.py - papercrane.unified v1.0.0 selftest sections
# (final landing: full redis, HNSW vectors, LAN seeds, CI/CD + DevOps,
#  submodule self-check/evolution, global relation graph).


def run_redis_full(td, check):
    """Section 35: full self-built redis (all data types + ops)."""
    import socket as _sk
    import time as _t
    import redis as _rpy
    from papercrane.unified.redis_full import (FullRedisServer,
                                               FullRedisClient)
    from papercrane.unified.redis_full import _encode_cmd
    aof = td / 'full.aof'
    srv = FullRedisServer(aof=aof).start()
    rc = _rpy.Redis.from_url(srv.url, socket_connect_timeout=2.0)
    rc.set('s1', 'v1')
    rc.set('n', 41)
    rc.incr('n')
    rc.hset('h', mapping={'a': '1', 'b': '2'})
    rc.sadd('st', 'x', 'y')
    rc.zadd('z', {'m1': 1.0, 'm2': 2.0})
    rc.lpush('l', 'p', 'q')
    check('redis full official client',
          rc.get('s1') == b'v1' and int(rc.get('n')) == 42 and
          rc.hgetall('h')[b'a'] == b'1' and
          sorted(rc.smembers('st')) == [b'x', b'y'] and
          [m for m in rc.zrange('z', 0, -1)] == [b'm1', b'm2'] and
          rc.llen('l') == 2)
    check('redis full keyspace ops',
          rc.type('s1') == b'string' and rc.exists('h') == 1 and
          rc.dbsize() >= 6 and b's1' in rc.keys('s*') and
          rc.delete('n') == 1 and rc.exists('n') == 0)
    mc = FullRedisClient(host=srv.host, port=srv.port)
    mc.execute('SELECT', 3)
    mc.set('indb3', 'yes')
    mc.execute('SELECT', 0)
    check('redis full multi-db + self client',
          mc.execute('SELECT', 3) == b'OK' and
          mc.get('indb3') == b'yes' and
          mc.execute('SELECT', 0) == b'OK' and mc.get('indb3') is None and
          mc.ping() is True)
    mc.execute('MULTI')
    mc.execute('SET', 'txkey', 'txval')
    q = mc.execute('GET', 'txkey')
    ex = mc.execute('EXEC')
    check('redis full multi/exec',
          q == b'QUEUED' and isinstance(ex, list) and
          mc.get('txkey') == b'txval')
    raw = _sk.create_connection((srv.host, srv.port), timeout=3)
    raw.sendall(_encode_cmd(['SUBSCRIBE', 'news']))
    sub_ack = raw.recv(200)
    n = mc.publish('news', 'hello')
    msg = raw.recv(200)
    check('redis full pub/sub',
          b'subscribe' in sub_ack and n == 1 and b'hello' in msg)
    raw.close()
    mc.set('temp', 'x', ex=1)
    ttl_ok = 0 <= mc.ttl('temp') <= 1
    _t.sleep(1.3)
    srv.sweep()
    check('redis full expiry', ttl_ok and mc.get('temp') is None)
    srv.stop()
    srv2 = FullRedisServer(aof=aof).start()
    mc2 = FullRedisClient(host=srv2.host, port=srv2.port)
    check('redis full aof persistence',
          mc2.get('txkey') == b'txval' and
          srv2._db(3).get('indb3') is not None)
    srv2.stop()


def run_vector_ann(td, check):
    """Section 36: local HNSW vector database."""
    import numpy as _np
    from papercrane.unified import Manager
    from papercrane.unified.vector import VectorStore
    rng = _np.random.default_rng(11)
    centers = rng.normal(size=(6, 16))
    X = _np.vstack([c + 0.3 * rng.normal(size=(250, 16)) for c in centers])
    m = Manager(td / 'vm')
    vs = m.vectors()
    vs.create('emb', 16)
    vs.add_many('emb', [('v%d' % i, v) for i, v in enumerate(X)])
    ix = vs.get('emb')
    q = X[rng.choice(len(X), 20, replace=False)]
    rc = ix.recall(q, k=5)
    check('vector hnsw recall', rc['recall'] >= 0.9,
          'recall=%.3f' % rc['recall'])
    st = vs.stats()
    check('vector collection stats',
          st['collections'] == 1 and st['vectors'] == len(X))
    vs2 = VectorStore(td / 'vm' / 'vectors')
    r1 = vs2.search('emb', X[7], k=3)
    check('vector persistence roundtrip',
          bool(r1) and r1[0]['key'] == 'v7')
    vs.delete('emb', 'v7')
    vs3 = VectorStore(td / 'vm' / 'vectors')     # reload after delete
    r2 = vs3.search('emb', X[7], k=3)
    check('vector delete honoured',
          all(r['key'] != 'v7' for r in r2) and
          not vs3.get('emb').contains('v7'))
    m.ledger().append('file', 'unit', 'poll', status='drift',
                      changed=True)
    idx = vs.index_ledger(m, 'ledger')
    sr = vs.search('ledger', [0.05] * 8, k=2)
    check('vector ledger indexing',
          idx['indexed'] >= 1 and isinstance(sr, list))


def run_seed_lan(td, check):
    """Section 37: LAN seed discovery + remote execution between nodes."""
    from papercrane.unified import Manager
    from papercrane.unified import cluster_seed as CS
    from papercrane.unified.remote import NodeRpcClient
    reg = CS.SeedRegistry(td / 'seed').start()
    ma = Manager(td / 'na')
    mb = Manager(td / 'nb')
    for mm in (ma, mb):
        mm.images().build('hello', {'cmd': ['python', '-c', 'print(1)'],
                                    'expect': [], 'timeout_s': 30})
    na = CS.SeedNode(ma, reg.local_url, node_id='node-a',
                     tags=['seed-test'],
                     workspace=str(td)).start()
    nb = CS.SeedNode(mb, reg.local_url, node_id='node-b',
                     tags=['seed-test'],
                     workspace=str(td)).start()
    try:
        peers = na.announce()
        ids = [p['node_id'] for p in peers]
        check('seed lan registry discovery',
              'node-a' in ids and 'node-b' in ids and
              CS.SeedClient(reg.local_url).health().get('ok') is True)
        ob = [p for p in na.other_peers() if p['node_id'] == 'node-b']
        lan_url = ob[0]['url'] if ob else ''
        urls = ob[0].get('urls') or [] if ob else []
        check('seed lan peer url advertised',
              bool(ob) and lan_url.startswith('http://') and
              any('127.0.0.1' in u for u in urls))
        rec = None
        for u in urls or [lan_url]:
            try:
                rec = NodeRpcClient(u, timeout=20.0).submit_remote('hello')
                if rec.get('state') == 'DEPLOYED':
                    break
            except Exception:
                rec = None
        check('seed lan remote execution',
              bool(rec) and rec.get('state') == 'DEPLOYED')
        reg.drop('node-b')
        check('seed lan node drop',
              'node-b' not in [p['node_id'] for p in reg.peers()])
    finally:
        nb.stop()
        na.stop()
        reg.stop()


def run_pipeline_devops(td, check):
    """Section 38: one-stop CI/CD pipeline + DevOps surface."""
    import json as _json
    from papercrane.unified import pipeline as P
    root = td / 'ci'
    calls = []

    def s1(r):
        calls.append('s1')
        return {'ok': True, 'detail': {'n': 1}}

    def s2(r):
        calls.append('s2')
        return {'ok': False, 'detail': 'boom'}

    def s3(r):
        calls.append('s3')
        return {'ok': True}
    pl = P.Pipeline(root, stages=[{'name': 'a', 'fn': s1},
                                  {'name': 'b', 'fn': s2},
                                  {'name': 'c', 'fn': s3}])
    rep = pl.run()
    check('pipeline fail-fast report',
          rep['ok'] is False and rep['passed'] == 1 and
          rep['failed'] == 1 and 'c' not in calls and
          (root / 'reports' / 'ci' / 'LATEST.json').is_file())
    last = pl.last()
    check('pipeline durable record',
          isinstance(last, dict) and last.get('ran') == 2)
    pl2 = P.Pipeline(root, stages=[{'name': 'x', 'fn': s1}])
    rep2 = pl2.run()
    check('pipeline all-green run',
          rep2['ok'] is True and rep2['passed'] == 1)
    h = P.health(root)
    check('devops health probe',
          h['status'] in ('ok', 'degraded') and
          isinstance(h['checks'], list) and len(h['checks']) >= 5)
    txt = P.metrics(root)
    mj = P.metrics(root, fmt='json')
    check('devops prometheus metrics',
          'pc_unified_up' in txt and 'pc_queue_depth' in txt and
          'pc_submodule_score' in txt and
          'values' in mj)
    v1 = P.publish_release(root, '0.9.0', 'abc123', 'PC-UNIFIED-OK')
    v2 = P.publish_release(root, '1.0.0', 'def456', 'PC-UNIFIED-OK')
    active = P.active_release(root)
    rb = P.rollback(root)
    check('devops release + rollback',
          active['version'] == '1.0.0' and rb['ok'] is True and
          rb['to'] == '0.9.0' and
          P.active_release(root)['version'] == '0.9.0')
    yml = P.export_ci(td / 'ci.yml')
    text = yml.read_text(encoding='utf-8')
    check('devops ci export',
          'papercrane-unified' in text and 'selftest' in text and
          'upload-artifact' in text)


def run_submodule_evo(td, check):
    """Section 39: per-submodule deploy self-check + evolution."""
    from papercrane.unified import submodule as S
    root = td / 'smod'
    only = {'repo', 'fs', 'qc', 'tx', 'keys', 'ns', 'habits', 'quantum',
            'vector', 'relations', 'submodule', 'pipeline'}
    sc = S.selfcheck(root, only=only)
    check('submodule selfcheck matrix',
          sc['ran'] >= 10 and sc['failed'] == 0 and sc['ok'] is True and
          sc['capabilities'] >= 50,
          'ran=%d caps=%d' % (sc['ran'], sc['capabilities']))
    ev1 = S.evolve(root, only=only, note='first')
    check('submodule evolve snapshot',
          ev1['ok'] is True and ev1['maturity_score'] == 100.0 and
          len(ev1['deltas']) >= 10 and ev1['compared_to'] is False)
    ev2 = S.evolve(root, only=only, note='second')
    check('submodule evolution delta',
          ev2['compared_to'] is True and
          all(d['status'] in ('stable', 'improved', 'new', 'shrank')
              for d in ev2['deltas']) and not ev2['regressions'])
    orig = S.CHECKS['fs']

    def broken(root_):
        raise RuntimeError('injected deploy failure')
    S.CHECKS['fs'] = broken
    try:
        ev3 = S.evolve(root, only=only, note='regression-probe')
        regs = [d['module'] for d in ev3['regressions']]
    finally:
        S.CHECKS['fs'] = orig
    check('submodule regression detected',
          ev3['ok'] is False and 'fs' in regs)
    ev4 = S.evolve(root, only=only, note='recovered')
    check('submodule recovery tracked',
          any(d['module'] == 'fs' and d['status'] == 'recovered'
              for d in ev4['deltas']) and
          S.status(root)['snapshots'] >= 4)


def run_relations_graph(td, check):
    """Section 40: global relation graph across every subsystem."""
    from papercrane.unified import Manager
    m = Manager(td / 'rel')
    with m.as_user('ADMIN', 'admin'):
        r = m.repo('app')
        r.fs.write('a.txt', 'v1')
        r.commit('i')
    m.images().build('hello', {'cmd': ['python', '-c', 'print(1)'],
                               'expect': [], 'timeout_s': 30})
    g = m.guard()
    b = g.attach('file', 'app:a.txt', user='USER')
    agent = g.status(b['id'])['agent_id']
    r.fs.write('a.txt', 'v2')
    g.poll(b['id'])
    m.sched().submit('hello', workspace=str(td))
    m.sched().register_node('node-rel')
    m.ledger().append('file', 'app:a.txt', 'poll', status='drift',
                      changed=True)
    rg = m.relations()
    st = rg.stats()
    check('relations graph built',
          st['nodes'] >= 8 and st['edges'] >= 6 and
          st['by_type'].get('binding', 0) >= 1 and
          st['by_type'].get('agent', 0) >= 1 and
          st['by_type'].get('job', 0) >= 1)
    lin = rg.agent_lineage(agent)
    check('relations agent lineage',
          lin['bindings'] and lin['targets'] and
          any('app:a.txt' in t for t in lin['targets']))
    br = rg.blast_radius('agent:' + str(agent))
    check('relations blast radius',
          br['reachable'] >= 2 and br['by_type'].get('binding', 0) >= 1)
    bnode = 'binding:' + str(b['id'])
    p = rg.path(bnode, 'target:file:app:a.txt')
    check('relations path query', p == [bnode, 'target:file:app:a.txt'])
    saved = rg.save()
    rg2 = m.relations()
    rg2.load(saved)
    check('relations graph persistence',
          rg2.stats()['nodes'] == st['nodes'] and
          rg2.stats()['edges'] == st['edges'])
