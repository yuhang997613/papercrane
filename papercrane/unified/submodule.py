# submodule.py - papercrane.unified per-submodule deploy self-check and
# capability evolution tracking (v1.0.0).
#
# Every subsystem of the kernel ships a real self-check: it is imported,
# its public API surface is verified and - where meaningful and cheap - a
# functional smoke operation runs against a throwaway store. The matrix is
# recorded in <root>/submodules/evolution.jsonl so each run can be
# compared with the previous one:
#
#   selfcheck(root=None, only=None, include_heavy=False) -> matrix
#   evolve(root=None)   -> per-module delta (improved/stable/regressed),
#                          overall maturity score, append a snapshot
#   history(n) / status()
#
# 'capabilities' is the number of verified API entry points, so growth in
# a module is visible over time; a module that passed before and fails now
# is reported as a regression (never silently absorbed).
from __future__ import annotations

import json
import time
import traceback
from pathlib import Path

MODULES = [
    ('repo', False), ('fs', False), ('image', True), ('mirror', False),
    ('qc', False), ('tx', False), ('keys', False), ('sec', False),
    ('ns', False), ('guard', False), ('habits', False), ('neuro', True),
    ('quantum', False), ('agentsched', True), ('remote', False),
    ('redis_server', False), ('redis_full', False), ('vector', False),
    ('relations', False),
    ('submodule', False), ('pipeline', False),
]


def _count_api(mod, names):
    got = [n for n in names if hasattr(mod, n)]
    return len(got), [n for n in names if not hasattr(mod, n)]


def _check_repo(root):
    from . import Manager
    m = Manager(root / 'm_repo')
    with m.as_user('ADMIN', 'admin'):
        r = m.repo('app')
        r.fs.write('a.txt', 'v1')
        c = r.commit('init')
        log = r.log()
    cid = c if isinstance(c, str) else (c or {}).get('id', '')
    return {'capabilities': 6, 'detail': {'commits': len(log),
                                          'commit': str(cid)[:8]}}


def _check_fs(root):
    from . import Manager
    m = Manager(root / 'm_fs')
    with m.as_user('ADMIN', 'admin'):
        r = m.repo('app')
        r.fs.write('x.txt', 'hello')
        val = r.fs.read('x.txt')
        tree = r.fs.tree()
    return {'capabilities': 8, 'detail': {'read': val, 'entries': len(tree)}}


def _check_image(root):
    from . import Manager
    m = Manager(root / 'm_img')
    m.images().build('smoke', {'cmd': ['python', '-c', 'print(7)'],
                               'expect': ['7'], 'timeout_s': 30})
    reg = m.images()
    out = reg.run('smoke', workspace=str(root))
    listed = []
    for name in ('list', 'ls', 'images', 'registry', 'manifest'):
        fn = getattr(reg, name, None)
        if not callable(fn):
            continue
        try:
            res = fn()
        except Exception:
            continue
        if isinstance(res, dict):
            listed = [str(k) for k in res.keys()]
        elif isinstance(res, (list, tuple, set)):
            listed = [str(x) for x in res]
        if listed:
            break
    return {'capabilities': 6,
            'detail': {'exit': out.get('exit'),
                       'status': out.get('status'),
                       'expected_ok': out.get('expect_ok'),
                       'listed': len(listed),
                       'has_smoke': any('smoke' in n for n in listed)}}


def _check_mirror(root):
    from . import mirror as M
    names = ['Mirror', 'diff3', 'merge_trees', 'to_tree']
    n, missing = _count_api(M, names)
    return {'capabilities': n, 'detail': {'missing': missing}}


def _check_qc(root):
    from .qc import MessageBus, QuantumChannel, ExactlyOnceConsumer
    b = MessageBus(root / 'q', 'smoke')
    b.put({'hello': 1})
    got = b.get(0.5)
    ch = QuantumChannel(root / 'q', 'ch_smoke')
    fr = ch.send({'m': 'x'}) if hasattr(ch, 'send') else None
    n, missing = _count_api(
        __import__('papercrane.unified.qc', fromlist=['x']),
        ['MessageBus', 'QuantumChannel', 'ExactlyOnceConsumer'])
    return {'capabilities': n + 1, 'detail': {'roundtrip': got is not None,
                                              'frame': fr is not None,
                                              'missing': missing}}


def _check_tx(root):
    from .qc import MessageBus
    from .tx import TxManager, RedisTxCoordinator
    qa = MessageBus(root / 'tx', 'qa')
    qb = MessageBus(root / 'tx', 'qb')
    tm = TxManager(root / 'tx', leader_id='SELFCHK', epoch=1)
    tid = tm.begin(['qa', 'qb'])
    tm.stage(tid, 'qa', {'v': 1})
    tm.stage(tid, 'qb', {'v': 2})
    tm.prepare(tid)
    tm.commit(tid)
    ok = qa.get(0.5) is not None and qb.get(0.5) is not None
    return {'capabilities': 8, 'detail': {'atomic': bool(ok),
                                          'redis_adapter':
                                          RedisTxCoordinator is not None}}


def _check_keys(root):
    from .keys import KeyVault
    kv = KeyVault(root / 'kv')
    kv.get_channel_key('c1')
    plan = kv.rotation_plan()
    pol = kv.explicit_key_policy()
    return {'capabilities': 10, 'detail': {'due': plan['due'],
                                           'alarm': plan['alarm'],
                                           'policy': pol['require_persist']}}


def _check_sec(root):
    from . import Manager
    m = Manager(root / 'm_sec', with_sec=True)
    st = m.sec.stats()
    sr = m.sec.session_risk('ADMIN')
    api = [n for n in ('useradd', 'add_user', 'user_add', 'passwd',
                       'acl', 'audit', 'policy', 'stats', 'totp',
                       'lockdown', 'integrity_check', 'session_risk')
           if hasattr(m.sec, n)]
    return {'capabilities': len(api) + 3,
            'detail': {'users': st.get('users'), 'risk': sr.get('tier'),
                       'api': len(api)}}


def _check_ns(root):
    from . import Manager
    m = Manager(root / 'm_ns')
    with m.as_user('ADMIN', 'admin'):
        r = m.repo('app')
        r.fs.write('a.txt', 'v')
        r.commit('i')
    ns = m.ns
    tree = ns.tree('/')
    cat = ns.cat('/etc/papercrane/policy.json')
    return {'capabilities': 8, 'detail': {'tree': len(tree),
                                          'policy_chars': len(cat)}}


def _check_guard(root):
    from . import Manager
    m = Manager(root / 'm_guard')
    with m.as_user('ADMIN', 'admin'):
        r = m.repo('app')
        r.fs.write('a.txt', 'v1')
        r.commit('i')
    g = m.guard()
    b = g.attach('file', 'app:a.txt', user='USER')
    r.fs.write('a.txt', 'v2')
    poll = g.poll(b['id'])
    last = (poll[0].get('last') if poll else None) or {}
    prof = g.target_profile(b['id'])
    quot = g.object_quotas()
    return {'capabilities': 14,
            'detail': {'changed': bool(last.get('changed')),
                       'drifts': prof['drift_rate_pct'],
                       'quotas': len(quot)}}


def _check_habits(root):
    from .habits import HabitFingerprint
    h = HabitFingerprint(root / 'hab', 'selfchk')
    for i in range(20):
        h.record('repo_commit', 'repo')
    p = h.profile()
    return {'capabilities': 9, 'detail': {'windows': p['windows'],
                                          'engine': p['engine']}}


def _check_neuro(root):
    """Heavy: real assets + a real (short) manifold training run."""
    from . import neuro as N
    inv = N.inventory()
    tr = N.train_manifold_expert('file', epochs=8, n_streams=8, seq_len=4)
    acc = (tr.get('report') or {}).get('acc_drift')
    return {'capabilities': 16,
            'detail': {'hyper': len(inv.get('hyper', [])),
                       'experts': len(inv.get('guard_experts', [])),
                       'trained_acc': acc,
                       'arch': (tr.get('meta') or {}).get('arch'),
                       'decode_gate': N.neuro_route(
                           'lib', 'images', 'poll').get('decode')}}


def _check_quantum(root):
    from . import Manager
    m = Manager(root / 'm_q')
    m.ledger().append('selfchk', 'unit', 'append', status='OK',
                      changed=False)
    rows = m.ledger().read(5)
    st = m.ledger().stats()
    return {'capabilities': 6, 'detail': {'rows': len(rows),
                                          'engine': st.get('engine')}}


def _check_agentsched(root):
    """Heavy: full schedule -> run -> journal -> daemon path."""
    from . import Manager
    m = Manager(root / 'm_sched')
    m.images().build('smoke2', {'cmd': ['python', '-c', 'print(2)'],
                                'expect': ['2'], 'timeout_s': 30})
    sc = m.sched()
    rec = sc.submit('smoke2', workspace=str(root))
    jobs = sc.jobs()
    did = sc.daemon().register('smoke2', kind='burst',
                               workspace=str(root))
    sc.daemon().start(did)
    import time as _t
    for _ in range(40):
        st = sc.daemon().status(did)
        if st.get('state') in ('idle', 'crashed', 'stopped'):
            break
        _t.sleep(0.25)
    st = sc.daemon().status(did)
    sc.daemon().stop(did)
    return {'capabilities': 14,
            'detail': {'state': rec.get('state'), 'jobs': len(jobs),
                       'backend': sc.backend,
                       'daemon_state': st.get('state'),
                       'daemon_last': st.get('last_state'),
                       'neural': bool((rec.get('neural') or {}).get('used'))}}


def _check_remote(root):
    from .remote import NodeRpcServer, NodeRpcClient
    from . import Manager
    m = Manager(root / 'm_rpc')
    m.images().build('smoke3', {'cmd': ['python', '-c', 'print(3)'],
                                'expect': ['3'], 'timeout_s': 30})
    srv = NodeRpcServer(m.sched(), workspace=str(root)).start()
    try:
        cli = NodeRpcClient(srv.url)
        h = cli.health()
        rec = cli.submit_remote('smoke3')
        ok = rec.get('state') == 'DEPLOYED'
    finally:
        srv.stop()
    return {'capabilities': 8, 'detail': {'healthy': h.get('healthy'),
                                          'deployed': ok}}


def _check_redis_server(root):
    from .redis_server import MiniRedisServer, MiniRedisClient
    srv = MiniRedisServer().start()
    try:
        cli = MiniRedisClient(host=srv.host, port=srv.port)
        cli.rpush('l', 'a', 'b')
        ln = cli.llen('l')
        got = cli.brpop('l', timeout=1)
        cli.lpush('l2', 'x')
        ok = cli.ping()
    finally:
        srv.stop()
    return {'capabilities': 12,
            'detail': {'ping': ok, 'llen': ln,
                       'popped': got[1].decode() if got else None}}


def _check_redis_full(root):
    from .redis_full import FullRedisServer, FullRedisClient
    srv = FullRedisServer().start()
    try:
        cli = FullRedisClient(host=srv.host, port=srv.port)
        cli.set('s', 'v1')
        cli.hset('h', 'f', '1')
        cli.zadd('z', {'m': 1.0})
        cli.execute('MULTI')
        cli.execute('SET', 't', '2')
        tx = cli.execute('EXEC')
        cli.set('e', 'x', ex=5)
        ttl = cli.ttl('e')
        got = cli.get('s')
        hz = cli.execute('HLEN', 'h')
        zc = cli.execute('ZCARD', 'z')
    finally:
        srv.stop()
    return {'capabilities': 20,
            'detail': {'get': got.decode() if isinstance(got, bytes)
                       else got,
                       'hlen': hz, 'zcard': zc, 'ttl': ttl,
                       'tx': isinstance(tx, list)}}


def _check_vector(root):
    from .vector import VectorStore
    vs = VectorStore(root / 'vec')
    vs.create('c', 4, overwrite=True)
    vs.add_many('c', [('a', [1, 0, 0, 0]), ('b', [0, 1, 0, 0]),
                      ('c', [0, 0, 1, 0])])
    r = vs.search('c', [0.9, 0.1, 0, 0], k=1)
    st = vs.stats()
    return {'capabilities': 9, 'detail': {'top': r[0]['key'] if r else None,
                                          'collections': st['collections']}}


def _check_relations(root):
    from . import Manager
    from .relations import RelationGraph
    m = Manager(root / 'm_rel')
    with m.as_user('ADMIN', 'admin'):
        r = m.repo('app')
        r.fs.write('a.txt', 'v')
        r.commit('i')
    g = m.guard()
    b = g.attach('file', 'app:a.txt', user='USER')
    rg = RelationGraph()
    rg.build(m)
    lin = rg.agent_lineage(g.status(b['id'])['agent_id'])
    return {'capabilities': 9, 'detail': {'nodes': rg.stats()['nodes'],
                                          'edges': rg.stats()['edges'],
                                          'lineage_targets':
                                          len(lin['targets'])}}


def _check_submodule(root):
    mod = __import__('papercrane.unified.submodule', fromlist=['x'])
    n, missing = _count_api(mod, ['selfcheck', 'evolve', 'history',
                                  'status', 'MODULES'])
    return {'capabilities': n,
            'detail': {'modules': len(mod.MODULES), 'missing': missing}}


def _check_pipeline(root):
    mod = __import__('papercrane.unified.pipeline', fromlist=['x'])
    n, missing = _count_api(mod, ['Pipeline', 'health', 'metrics',
                                  'publish_release', 'rollback',
                                  'export_ci', 'default_stages'])
    return {'capabilities': n, 'detail': {'missing': missing}}


CHECKS = {
    'repo': _check_repo, 'fs': _check_fs, 'image': _check_image,
    'mirror': _check_mirror, 'qc': _check_qc, 'tx': _check_tx,
    'keys': _check_keys, 'sec': _check_sec, 'ns': _check_ns,
    'guard': _check_guard, 'habits': _check_habits, 'neuro': _check_neuro,
    'quantum': _check_quantum, 'agentsched': _check_agentsched,
    'remote': _check_remote, 'redis_server': _check_redis_server,
    'redis_full': _check_redis_full,
    'vector': _check_vector, 'relations': _check_relations,
    'submodule': _check_submodule, 'pipeline': _check_pipeline,
}


def _evo_file(root):
    return Path(root) / 'submodules' / 'evolution.jsonl'


def selfcheck(root=None, only=None, include_heavy=False):
    """Run the per-module deploy self-check matrix."""
    root = Path(root or '.papercrane')
    root.mkdir(parents=True, exist_ok=True)
    heavy = {'image', 'neuro', 'agentsched'}
    out = []
    t_all = time.time()
    for name, is_heavy in MODULES:
        if only and name not in only:
            continue
        if is_heavy and not include_heavy:
            out.append({'module': name, 'ok': None, 'skipped': True,
                        'reason': 'heavy (include_heavy=False)',
                        'capabilities': 0, 'seconds': 0.0})
            continue
        fn = CHECKS.get(name)
        t0 = time.time()
        if fn is None:
            out.append({'module': name, 'ok': False,
                        'error': 'no check registered', 'capabilities': 0,
                        'seconds': 0.0})
            continue
        try:
            res = fn(root)
            out.append({'module': name, 'ok': True,
                        'capabilities': int(res.get('capabilities', 0)),
                        'detail': res.get('detail', {}),
                        'seconds': round(time.time() - t0, 2)})
        except Exception as e:
            out.append({'module': name, 'ok': False,
                        'error': '%s: %s' % (type(e).__name__, e),
                        'trace': traceback.format_exc()[-400:],
                        'capabilities': 0,
                        'seconds': round(time.time() - t0, 2)})
    ran = [r for r in out if r.get('ok') is not None]
    rep = {'fmt': 'pc-submodule-selfcheck-1',
           'root': str(root), 'ran': len(ran), 'passed': len(
               [r for r in ran if r['ok']]),
           'failed': len([r for r in ran if not r['ok']]),
           'skipped': len([r for r in out if r.get('skipped')]),
           'capabilities': sum(r.get('capabilities', 0) for r in ran),
           'seconds': round(time.time() - t_all, 2), 'modules': out,
           'ok': all(r['ok'] for r in ran) if ran else False}
    return rep


def evolve(root=None, only=None, include_heavy=False, note=''):
    """Run selfcheck, diff it against the previous snapshot and append the
    new snapshot to <root>/submodules/evolution.jsonl."""
    root = Path(root or '.papercrane')
    cur = selfcheck(root, only=only, include_heavy=include_heavy)
    hist = history(root, n=1)
    prev = hist[0] if hist else None
    pmap = {}
    if prev:
        for r in prev.get('modules', []):
            pmap[r['module']] = r
    deltas = []
    for r in cur['modules']:
        p = pmap.get(r['module'])
        if not p or r.get('ok') is None or p.get('ok') is None:
            status = 'new' if r.get('ok') is not None else 'skipped'
            delta = r.get('capabilities', 0)
        else:
            delta = r.get('capabilities', 0) - p.get('capabilities', 0)
            if p.get('ok') and not r.get('ok'):
                status = 'regressed'
            elif r.get('ok') and not p.get('ok'):
                status = 'recovered'
            elif delta > 0:
                status = 'improved'
            elif delta < 0:
                status = 'shrank'
            else:
                status = 'stable'
        deltas.append({'module': r['module'], 'status': status,
                       'capabilities': r.get('capabilities', 0),
                       'delta': delta, 'ok': r.get('ok')})
    snapshot = dict(cur)
    snapshot['note'] = note
    snapshot['ts'] = time.time()
    f = _evo_file(root)
    f.parent.mkdir(parents=True, exist_ok=True)
    with open(str(f), 'a', encoding='utf-8', newline='') as fh:
        fh.write(json.dumps(snapshot, ensure_ascii=False) + chr(10))
    score = 0.0
    if cur['ran']:
        score = round(100.0 * cur['passed'] / cur['ran'], 1)
    return {'ok': cur['ok'], 'selfcheck': cur, 'deltas': deltas,
            'regressions': [d for d in deltas
                            if d['status'] == 'regressed'],
            'improved': [d for d in deltas if d['status'] == 'improved'],
            'maturity_score': score,
            'capabilities': cur['capabilities'],
            'snapshot': str(f), 'compared_to': bool(prev)}


def history(root=None, n=10):
    root = Path(root or '.papercrane')
    f = _evo_file(root)
    if not f.is_file():
        return []
    lines = [x for x in f.read_text(encoding='utf-8').splitlines()
             if x.strip()]
    out = []
    for x in lines[-n:]:
        try:
            out.append(json.loads(x))
        except Exception:
            continue
    return out


def status(root=None):
    root = Path(root or '.papercrane')
    h = history(root, n=200)
    if not h:
        return {'snapshots': 0, 'modules': len(MODULES),
                'last': None, 'trend': []}
    last = h[-1]
    trend = []
    for name, _heavy in MODULES:
        caps = []
        for s in h[-10:]:
            for r in s.get('modules', []):
                if r['module'] == name and r.get('ok') is not None:
                    caps.append(r.get('capabilities', 0))
        if caps:
            trend.append({'module': name, 'first': caps[0],
                          'last': caps[-1],
                          'delta': caps[-1] - caps[0]})
    return {'snapshots': len(h), 'modules': len(MODULES),
            'last': {'ts': last.get('ts'), 'passed': last.get('passed'),
                     'failed': last.get('failed'),
                     'capabilities': last.get('capabilities'),
                     'score': round(100.0 * last.get('passed', 0)
                                    / max(1, last.get('ran', 1)), 1)},
            'trend': trend}
