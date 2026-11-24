# papercrane.unified CLI - unified console
# groups: repo | fs | image | mirror | queue | qc | kern | sched | habits | selftest
# layout: repo/fs/queue/qc -> NAME SUB ... ; image/mirror/kern/sched/habits -> SUB ...
# --store <dir> may appear anywhere; invalid commands fail before any store
# directory is created.
from __future__ import annotations
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

GROUPS = ('repo', 'fs', 'image', 'mirror', 'queue', 'qc', 'ns', 'guard',
          'resolve',
          'kern', 'sched', 'habits',
          'vectors', 'graph', 'submodule', 'devops', 'seed', 'pool',
          'ha', 'deploy', 'kms', 'models', 'distill', 'tui', 'drill',
          'evidence')
NAMED = ('repo', 'fs', 'queue', 'qc', 'resolve')
SUBS = {
    'repo': {'status', 'log', 'commit', 'checkout', 'branch'},
    'fs': {'ls', 'tree', 'write', 'touch', 'mkdir', 'cat', 'rm', 'mv', 'cp'},
    'image': {'list', 'build', 'from-manifest', 'inspect', 'run', 'ps',
              'logs', 'rm'},
    'mirror': {'push', 'pull', 'merge', 'images'},
    'queue': {'put', 'get', 'stats', 'clear'},
    'qc': {'send', 'recv', 'stats', 'key', 'rotate'},
    'kern': {'users', 'groups', 'login', 'useradd', 'passwd', 'policy',
             'grant', 'deny', 'acl', 'audit', 'stats', 'aswho', 'report',
             'expire', 'totp', 'integrity', 'lockdown', 'force-change'},
    'resolve': {'list', 'show', 'set', 'finish', 'open'},
    'sched': {'submit', 'ps', 'plan', 'jobs', 'demand', 'daemon-register',
             'daemon-start', 'daemon-stop', 'daemon-status', 'daemon-unregister'},
    'ns': {'ls', 'tree', 'cat', 'tail', 'stat', 'mounts', 'set'},
    'guard': {'attach', 'detach', 'poll', 'status', 'history', 'list',
             'rebind', 'autopoll', 'neuro', 'snapshots', 'export', 'kpi',
             'corpus', 'predict', 'train', 'expert', 'ledger', 'rule',
             'hyper'},
    'habits': {'learn', 'profile', 'sim', 'check', 'note'},
    'vectors': {'create', 'add', 'search', 'list', 'drop', 'index-ledger',
                'stats', 'recall'},
    'graph': {'build', 'stats', 'agent', 'query', 'radius', 'path',
              'save'},
    'submodule': {'check', 'evolve', 'status', 'history'},
    'devops': {'run', 'last', 'health', 'metrics', 'release', 'rollback',
               'export-ci', 'seed', 'perf-gate', 'coverage', 'matrix',
               'observability'},
    'seed': {'announce', 'peers', 'health', 'node'},
    'pool': {'status', 'metrics', 'gate', 'dispatch', 'rebalance',
             'allocate', 'release', 'view', 'consensus', 'hotspots'},
    'ha': {'status', 'election', 'fence', 'step-down', 'validate'},
    'deploy': {'emit', 'verify'},
    'kms': {'backend', 'generate', 'wrap', 'unwrap', 'rotate'},
    'models': {'list', 'active', 'rollback'},
    'distill': {'run'},
    'tui': {'show'},
    'drill': {'run', 'status'},
    'evidence': {'append', 'verify', 'sign'},
}
DEFAULT_SUB = {'repo': 'status', 'queue': 'stats', 'qc': 'stats',
               'image': 'list'}


def _extract_store(argv):
    """Remove every '--store <dir>' pair; return (argv, store)."""
    store = None
    out = []
    i = 0
    while i < len(argv):
        if argv[i] == '--store' and i + 1 < len(argv):
            store = argv[i + 1]
            i += 2
            continue
        out.append(argv[i])
        i += 1
    return out, (Path(store) if store else Path.cwd() / '.papercrane')


def _extract_auth(argv):
    """Remove --as USER [--pass PW]; returns (argv, user, pw)."""
    user, pw = None, None
    out = []
    i = 0
    while i < len(argv):
        if argv[i] == '--as' and i + 1 < len(argv):
            user = argv[i + 1]
            i += 2
            continue
        if argv[i] == '--pass' and i + 1 < len(argv):
            pw = argv[i + 1]
            i += 2
            continue
        out.append(argv[i])
        i += 1
    if user is not None and pw is None:
        pw = user.lower()
    return out, user, pw


def usage():
    print('papercrane.unified CLI - unified console (repo/fs/image/mirror/')
    print('queue/qc/kern/sched/habits); usage: python -m papercrane.unified.cli')
    print('<group> ... [--store DIR] [--as USER --pass PW]')
    print('groups: ' + ' | '.join(GROUPS))
    return 1


def _valid(argv):
    """Group + sub validation with zero side effects."""
    if not argv:
        return False
    g = argv[0]
    if g == 'selftest':
        return len(argv) == 1
    if g not in GROUPS:
        return False
    subs = SUBS[g]
    if g in NAMED:
        if len(argv) <= 2:
            return g in DEFAULT_SUB  # NAME [default sub]
        return argv[2] in subs  # NAME SUB ...
    if len(argv) == 1:
        return g in DEFAULT_SUB
    return argv[1] in subs  # SUB ...


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    argv, store = _extract_store(argv)
    if not argv or argv[0] in ('-h', '--help', 'help'):
        return usage()
    if not _valid(argv):
        print('invalid command: ' + ' '.join(argv[:2]))
        return usage()
    argv, user, pw = _extract_auth(argv)
    group = argv.pop(0)

    if group == 'selftest':
        from . import selftest
        return selftest.main()

    from . import Manager
    mgr = Manager(store, with_sec=True)
    if user is not None:
        try:
            mgr.login(user, pw)
        except Exception as e:
            print('logon failed: ' + str(e))
            return 1

    if group in NAMED:
        name = argv.pop(0) if argv else 'app'
        sub = argv.pop(0) if argv else DEFAULT_SUB.get(group)
        if group == 'repo':
            return _cmd_repo(mgr, name, sub, argv)
        if group == 'fs':
            return _cmd_fs(mgr, name, sub, argv)
        if group == 'queue':
            return _cmd_queue(mgr, name, sub, argv)
        if group == 'qc':
            return _cmd_qc(mgr, name, sub, argv)
        return _cmd_resolve(mgr, name, sub, argv)
    sub = argv.pop(0) if argv else DEFAULT_SUB.get(group)
    if sub is None:
        return usage()
    if group == 'image':
        return _cmd_image(mgr, sub, argv)
    if group == 'ns':
        return _cmd_ns(mgr, sub, argv)
    if group == 'guard':
        return _cmd_guard(mgr, sub, argv)
    if group == 'mirror':
        return _cmd_mirror(mgr, sub, argv)
    if group == 'kern':
        return _cmd_kern(mgr, sub, argv)
    if group == 'sched':
        return _cmd_sched(mgr, sub, argv)
    if group == 'habits':
        return _cmd_habits(mgr, sub, argv)
    if group == 'vectors':
        return _cmd_vectors(mgr, sub, argv)
    if group == 'graph':
        return _cmd_graph(mgr, sub, argv)
    if group == 'submodule':
        return _cmd_submodule(mgr, sub, argv)
    if group == 'devops':
        return _cmd_devops(mgr, sub, argv)
    if group == 'seed':
        return _cmd_seed(mgr, sub, argv)
    if group == 'pool':
        return _cmd_pool(mgr, sub, argv)
    if group == 'ha':
        return _cmd_ha(mgr, sub, argv)
    if group == 'deploy':
        return _cmd_deploy(mgr, sub, argv)
    if group == 'kms':
        return _cmd_kms(mgr, sub, argv)
    if group == 'models':
        return _cmd_models(mgr, sub, argv)
    if group == 'distill':
        return _cmd_distill(mgr, sub, argv)
    if group == 'tui':
        return _cmd_tui(mgr, sub, argv)
    if group == 'drill':
        return _cmd_drill(mgr, sub, argv)
    if group == 'evidence':
        return _cmd_evidence(mgr, sub, argv)
    return usage()


def _cmd_ha(mgr, sub, argv):
    from .ha import Election
    el = Election(mgr.redis(), argv[0] if argv and sub == 'validate'
                  else 'CLI')
    if sub in ('status', 'election'):
        print(json.dumps(el.status(), ensure_ascii=False, indent=1))
    elif sub == 'fence':
        el.campaign()
        print(json.dumps({'node': el.node_id, 'token': el.fence(),
                          'leader': el.leader()}, ensure_ascii=False))
    elif sub == 'step-down':
        print(json.dumps({'released': el.step_down()}, ensure_ascii=False))
    elif sub == 'validate':
        tok = int(argv[1]) if len(argv) > 1 else 0
        print(json.dumps(el.validate(tok, el.leader()), ensure_ascii=False))
    return 0


def _cmd_deploy(mgr, sub, argv):
    from .deploy import Manifests
    mf = Manifests(mgr.root)
    if sub == 'verify':
        res = {'files': []}
        for rel, text in (('Dockerfile', mf.dockerfile()),
                          ('docker-compose.yml', mf.compose()),
                          ('k8s/papercrane-unified.yaml', mf.k8s()),
                          ('systemd/papercrane-unified.service',
                           mf.systemd())):
            res['files'].append({'rel': rel, 'ok': mf.verify(rel, text)})
        res['ok'] = all(f['ok'] for f in res['files'])
        print(json.dumps(res, ensure_ascii=False, indent=1))
    else:
        print(json.dumps(mf.emit(), ensure_ascii=False, indent=1))
    return 0


def _cmd_kms(mgr, sub, argv):
    from . import kms as K
    if sub == 'backend':
        print(json.dumps(K.open_backend(root=mgr.root / 'kms').stats(),
                         ensure_ascii=False, indent=1))
        return 0
    be = K.open_backend(root=mgr.root / 'kms')
    if sub == 'generate':
        print(json.dumps({'key_id': be.generate()}, ensure_ascii=False))
    elif sub == 'wrap':
        import base64
        blob = be.wrap(argv[0].encode() if argv else b'x' * 32)
        print(json.dumps({'blob': blob.decode() if isinstance(blob, bytes)
                          else blob}, ensure_ascii=False))
    elif sub == 'unwrap':
        print(be.unwrap(argv[0]))
    elif sub == 'rotate':
        print(json.dumps({'key_id': be.rotate()}, ensure_ascii=False))
    return 0


def _cmd_models(mgr, sub, argv):
    from .neuro_ops import ModelRegistry
    reg = ModelRegistry(mgr.root / 'models')
    if sub == 'list':
        print(json.dumps(reg.history(), ensure_ascii=False, indent=1))
    elif sub == 'active':
        print(json.dumps(reg.active(argv[0] if argv else 'guard-adapter'),
                         ensure_ascii=False, indent=1))
    elif sub == 'rollback':
        print(json.dumps(reg.rollback(argv[0] if argv else 'guard-adapter'),
                         ensure_ascii=False))
    return 0


def _cmd_distill(mgr, sub, argv):
    from .neuro_ops import distill_student
    n = int(argv[0]) if argv else 8
    print(json.dumps(distill_student(mgr, n=n), ensure_ascii=False,
                     indent=1))
    return 0


def _cmd_tui(mgr, sub, argv):
    from .tui import render
    print(render(mgr, mgr.root))
    return 0


def _cmd_drill(mgr, sub, argv):
    from .drill import ClusterDrill
    if sub == 'status':
        print(json.dumps({'redis': mgr.redis().url,
                          'namespace': mgr.redis().prefix},
                         ensure_ascii=False, indent=1))
        return 0
    nodes = int(argv[0]) if argv else 2
    d = ClusterDrill(mgr.root / 'drill', nodes=nodes)
    try:
        d.start()
        ready = d.wait_ready()
        rep = {'ready': ready, 'status': d.status(),
               'election': d.election()}
        if argv and '--failover' in argv:
            rep['kill'] = d.kill_leader()
            rep['failover'] = d.failover()
        rep['tx'] = d.tx_drill()
        print(json.dumps(rep, ensure_ascii=False, indent=1))
    finally:
        d.stop()
    return 0


def _cmd_evidence(mgr, sub, argv):
    from . import ci as C
    if sub == 'append':
        print(json.dumps(C.append_evidence(
            mgr.root, {'note': argv[0] if argv else 'manual'}),
            ensure_ascii=False))
    elif sub == 'verify':
        print(json.dumps(C.verify_evidence_chain(mgr.root),
                         ensure_ascii=False, indent=1))
    elif sub == 'sign':
        from .govern import sign_chain
        print(json.dumps(sign_chain(mgr.root / 'evidence-chain.jsonl',
                                    key=argv[0] if argv else 'pc'),
                         ensure_ascii=False))
    return 0


def _cmd_pool(mgr, sub, argv):
    p = mgr.pool()
    if sub == 'status':
        print(json.dumps(p.stats(), ensure_ascii=False, indent=1))
    elif sub == 'metrics':
        print(json.dumps(p.metrics(), ensure_ascii=False, indent=1))
    elif sub == 'hotspots':
        print(json.dumps(p.hotspots(), ensure_ascii=False, indent=1))
    elif sub == 'gate':
        k = int(argv[1]) if len(argv) > 1 else 2
        print(json.dumps(p.gate(argv[0] if argv else 'task', k=k),
                         ensure_ascii=False, indent=1))
    elif sub == 'dispatch':
        task = argv[0] if argv else 'task'
        demand = float(argv[1]) if len(argv) > 1 else 8.0
        p.gate(task, k=2)
        print(json.dumps(p.allocate({'pcu': demand}, owner='CLI'),
                         ensure_ascii=False, indent=1))
    elif sub == 'rebalance':
        print(json.dumps(p.rebalance(), ensure_ascii=False, indent=1))
    elif sub == 'allocate':
        req = {}
        for a in argv:
            if '=' in a:
                k, v = a.split('=', 1)
                req[k] = float(v)
        print(json.dumps(p.allocate(req, owner='CLI'), ensure_ascii=False,
                         indent=1))
    elif sub == 'release':
        print(json.dumps(p.release(argv[0]), ensure_ascii=False))
    elif sub == 'view':
        print(json.dumps(p.view(), ensure_ascii=False, indent=1))
    elif sub == 'consensus':
        p.publish_view()
        print(json.dumps(p.pull_views(), ensure_ascii=False, indent=1))
        print(json.dumps(p.consensus_state(), ensure_ascii=False, indent=1))
    return 0


def _cmd_vectors(mgr, sub, argv):
    vs = mgr.vectors()
    if sub == 'create':
        print(json.dumps(vs.create(argv[0], int(argv[1])),
                         ensure_ascii=False, indent=1))
    elif sub == 'add':
        vec = [float(x) for x in argv[2].split(',')]
        print(vs.add(argv[0], argv[1], vec))
    elif sub == 'search':
        vec = [float(x) for x in argv[1].split(',')]
        k = int(argv[2]) if len(argv) > 2 else 5
        print(json.dumps(vs.search(argv[0], vec, k=k), ensure_ascii=False,
                         indent=1))
    elif sub == 'list' or sub == 'stats':
        print(json.dumps(vs.stats(), ensure_ascii=False, indent=1))
    elif sub == 'drop':
        print(vs.drop(argv[0]))
    elif sub == 'index-ledger':
        print(json.dumps(vs.index_ledger(mgr, argv[0] if argv
                                         else 'ledger'),
                         ensure_ascii=False))
    elif sub == 'recall':
        import numpy as _np
        ix = vs.get(argv[0])
        rng = _np.random.default_rng(1)
        q = [ix.vectors[i] for i in
             rng.choice(len(ix.vectors), min(10, len(ix.vectors)),
                        replace=False)] if ix.vectors else []
        print(json.dumps(ix.recall(q, k=int(argv[1]) if len(argv) > 1
                                   else 5), ensure_ascii=False))
    return 0


def _cmd_graph(mgr, sub, argv):
    g = mgr.relations()
    if sub == 'build' or sub == 'stats':
        print(json.dumps(g.stats(), ensure_ascii=False, indent=1))
    elif sub == 'agent':
        print(json.dumps(g.agent_lineage(argv[0]), ensure_ascii=False,
                         indent=1))
    elif sub == 'query':
        print(json.dumps(g.neighbors(argv[0],
                                     rel=argv[1] if len(argv) > 1 else None),
                         ensure_ascii=False, indent=1))
    elif sub == 'radius':
        print(json.dumps(g.blast_radius(argv[0]), ensure_ascii=False,
                         indent=1))
    elif sub == 'path':
        print(json.dumps(g.path(argv[0], argv[1]), ensure_ascii=False))
    elif sub == 'save':
        print(str(g.save()))
    return 0


def _cmd_submodule(mgr, sub, argv):
    from . import submodule as S
    if sub == 'check':
        only = set(argv) if argv else None
        print(json.dumps(S.selfcheck(mgr.root, only=only,
                                     include_heavy=True),
                         ensure_ascii=False, indent=1))
    elif sub == 'evolve':
        print(json.dumps(S.evolve(mgr.root, include_heavy=True,
                                  note='cli'), ensure_ascii=False,
                         indent=1))
    elif sub == 'status':
        print(json.dumps(S.status(mgr.root), ensure_ascii=False,
                         indent=1))
    elif sub == 'history':
        print(json.dumps(S.history(mgr.root, n=int(argv[0])
                                   if argv else 10),
                         ensure_ascii=False, indent=1))
    return 0


def _cmd_devops(mgr, sub, argv):
    from . import pipeline as P
    if sub == 'run':
        only = set(argv) if argv else None
        rep = P.Pipeline(mgr.root).run(only=only,
                                       include_heavy='--no-heavy' not in argv)
        print(json.dumps({k: rep[k] for k in ('ok', 'passed', 'failed',
                                              'seconds', 'report')},
                         ensure_ascii=False))
    elif sub == 'last':
        print(json.dumps(P.Pipeline(mgr.root).last() or {},
                         ensure_ascii=False, indent=1))
    elif sub == 'health':
        print(json.dumps(P.health(mgr.root), ensure_ascii=False, indent=1))
    elif sub == 'metrics':
        print(P.metrics(mgr.root, fmt='json' if '--json' in argv
                        else 'prometheus'))
    elif sub == 'release':
        if len(argv) > 2 and argv[0] == 'rollback':
            print(json.dumps(P.rollback(mgr.root, argv[1]),
                             ensure_ascii=False))
        elif argv:
            print(json.dumps(P.publish_release(mgr.root, argv[0],
                                               argv[1] if len(argv) > 1
                                               else ''),
                             ensure_ascii=False))
        else:
            print(json.dumps(P.releases(mgr.root), ensure_ascii=False,
                             indent=1))
    elif sub == 'rollback':
        print(json.dumps(P.rollback(mgr.root), ensure_ascii=False))
    elif sub == 'export-ci':
        print(str(P.export_ci()))
    elif sub == 'perf-gate':
        from .vecperf import benchmark_ivf
        base_p = mgr.root / 'perf-baseline.json'
        cur = benchmark_ivf(n=6000, dim=32, nlist=64, nprobe=16, queries=20,
                            k=10, iters=6)
        if not base_p.is_file():
            P.save_baseline(base_p, cur, note='auto baseline')
            print(json.dumps({'baseline_created': str(base_p),
                              'metrics': {k: cur.get(k) for k in
                                          ('build_per_s', 'query_ms_p95',
                                           'recall_at_k')}},
                             ensure_ascii=False))
        else:
            gate = P.perf_gate(base_p, cur,
                               tolerance=float(argv[0]) if argv else 0.25)
            print(json.dumps(gate, ensure_ascii=False, indent=1))
            return 0 if gate['ok'] else 1
    elif sub == 'coverage':
        from . import ci as _ci

        def _run():
            from .vecperf import benchmark_ivf as _b
            _b(n=2000, dim=16, nlist=32, nprobe=8, queries=6, k=5, iters=3)
        rep = _ci.dynamic_coverage(
            _run, include=('papercrane/unified',),
            min_pct=float(argv[0]) if argv else 10.0,
            report_path=mgr.root / 'reports' / 'coverage.json')
        print(json.dumps({k: rep[k] for k in
                          ('engine', 'pct', 'min_pct', 'ok',
                           'files_discovered', 'seconds', 'report')},
                         ensure_ascii=False, indent=1))
        return 0 if rep['ok'] else 1
    elif sub in ('matrix', 'observability'):
        from . import ci as _ci2
        if sub == 'matrix':
            print(str(_ci2.export_ci_matrix()))
        else:
            print(json.dumps(_ci2.export_observability(
                mgr.root / 'observability'), ensure_ascii=False, indent=1))
    elif sub == 'seed':
        from . import cluster_seed as CS
        reg = CS.SeedRegistry(mgr.root / 'seed').start()
        try:
            print(json.dumps({'url': reg.url,
                              'peers': reg.peers()},
                             ensure_ascii=False, indent=1))
        finally:
            reg.stop()
    return 0


def _cmd_seed(mgr, sub, argv):
    from . import cluster_seed as CS
    if sub == 'health':
        print(json.dumps(CS.SeedClient(argv[0]).health(),
                         ensure_ascii=False))
    elif sub == 'peers':
        print(json.dumps(CS.SeedClient(argv[0]).peers(),
                         ensure_ascii=False, indent=1))
    elif sub == 'announce':
        cli = CS.SeedClient(argv[0])
        print(json.dumps(cli.announce(argv[1], argv[2],
                                      tags=argv[3:]),
                         ensure_ascii=False, indent=1))
    elif sub == 'node':
        reg = CS.SeedRegistry(mgr.root / 'seed').start()
        try:
            node = CS.SeedNode(mgr, reg.url, tags=argv).start()
            print(json.dumps({'node': node.node_id, 'url': node.url,
                              'peers': node.peers},
                             ensure_ascii=False, indent=1))
        finally:
            node.stop()
            reg.stop()
    return 0


def _cmd_repo(mgr, name, sub, argv):
    r = mgr.repo(name)
    try:
        if sub == 'status':
            print(json.dumps(r.status(), ensure_ascii=False, indent=1))
        elif sub == 'log':
            print(json.dumps(r.log(), ensure_ascii=False, indent=1))
        elif sub == 'commit':
            msg = argv[0] if argv else 'update'
            r.add('.')
            print('commit: ' + str(r.commit(msg)))
        elif sub == 'checkout':
            print('checked: ' + str(r.checkout(argv[0] if argv else '')))
        elif sub == 'branch':
            print(r.branch(argv[0] if argv else None))
    except Exception as e:
        print('error: ' + str(e))
        return 1
    return 0


def _cmd_fs(mgr, name, sub, argv):
    fs = mgr.fs(name)
    try:
        if sub == 'ls':
            print(chr(10).join(fs.ls(argv[0] if argv else '.')))
        elif sub == 'tree':
            print(chr(10).join(fs.tree(argv[0] if argv else '.')))
        elif sub == 'write':
            fs.write(argv[0], argv[1] if len(argv) > 1 else '')
        elif sub == 'touch':
            fs.touch(argv[0])
        elif sub == 'mkdir':
            fs.mkdir(argv[0])
        elif sub == 'cat':
            print(fs.read(argv[0]))
        elif sub == 'rm':
            fs.rm(argv[0], recursive=True)
        elif sub == 'mv':
            fs.mv(argv[0], argv[1])
        elif sub == 'cp':
            fs.cp(argv[0], argv[1])
    except Exception as e:
        print('error: ' + str(e))
        return 1
    return 0


def _cmd_image(mgr, sub, argv):
    reg = mgr.images()
    try:
        if sub == 'list':
            for rec in reg.list_images():
                print('%s:%s  %s  %s' % (rec['name'], rec['tag'],
                                         rec['image_id'][:12],
                                         rec['spec'].get('kind')))
        elif sub == 'build':
            name = argv[0] if argv else 'app'
            spec = {'name': name, 'kind': 'cli', 'cmd': '', 'expect': [],
                    'timeout_s': 60}
            img = reg.build(name, spec)
            print('built: ' + img.ref() + ' ' + img.image_id)
        elif sub == 'from-manifest':
            mp = argv[0] if argv else str(ROOT / 'os_app_deploy' / 'manifest.json')
            print('mirrored apps: ' + str(reg.register_from_os_manifest(mp)))
        elif sub == 'inspect':
            print(json.dumps(reg.inspect(argv[0]), ensure_ascii=False, indent=1))
        elif sub == 'run':
            rec = reg.run(argv[0], workspace=str(ROOT))
            print(json.dumps(rec, ensure_ascii=False, indent=1))
        elif sub == 'ps':
            print(json.dumps(reg.ps(), ensure_ascii=False, indent=1))
        elif sub == 'logs':
            print(chr(10).join(reg.logs(argv[0])))
        elif sub == 'rm':
            print('removed: ' + str(reg.remove(argv[0])))
    except Exception as e:
        print('error: ' + str(e))
        return 1
    return 0


def _cmd_mirror(mgr, sub, argv):
    m = mgr.mirror()
    try:
        if sub == 'push':
            r = mgr.repo(argv[0] if argv else 'app')
            remote = argv[1] if len(argv) > 1 else str(mgr.root / 'remote')
            print('pushed head: ' + str(m.push_repo(r, remote)))
        elif sub == 'pull':
            remote = argv[0] if argv else str(mgr.root / 'remote')
            r = mgr.repo(argv[1] if len(argv) > 1 else 'app')
            print('pulled head: ' + str(m.pull_repo(remote, r)))
        elif sub == 'merge':
            remote = argv[0] if argv else str(mgr.root / 'remote')
            r = mgr.repo(argv[1] if len(argv) > 1 else 'app')
            print(json.dumps(m.merge_pull(remote, r), ensure_ascii=False,
                             indent=1))
        elif sub == 'images':
            from .images import ImageRegistry
            print('synced: ' + str(m.sync_images(ImageRegistry(argv[0]),
                                                 ImageRegistry(argv[1]))))
    except Exception as e:
        print('error: ' + str(e))
        return 1
    return 0


def _cmd_queue(mgr, name, sub, argv):
    q = mgr.queue(name)
    try:
        if sub == 'put':
            print('mid: ' + str(q.put({'msg': argv[0] if argv else ''})))
        elif sub == 'get':
            print(q.get(1.0))
        elif sub == 'stats':
            print(q.stats())
        elif sub == 'clear':
            print('cleared: ' + str(q.clear()))
    except Exception as e:
        print('error: ' + str(e))
        return 1
    return 0


def _cmd_qc(mgr, name, sub, argv):
    ch = mgr.channel(name)
    try:
        if sub == 'send':
            print('mid: ' + str(ch.send({'msg': argv[0] if argv else ''})))
        elif sub == 'recv':
            print(ch.recv(2.0))
        elif sub == 'stats':
            print(ch.stats())
        elif sub == 'key':
            print('key file: ' + str(ch._key_path))
        elif sub == 'rotate':
            print(json.dumps(ch.rotate_key(), ensure_ascii=False, indent=1))
    except Exception as e:
        print('error: ' + str(e))
        return 1
    return 0


def _admin(mgr):
    """Kernel administration token (demo bootstrap account)."""
    try:
        return mgr.sec.logon('ADMIN', 'admin')
    except Exception:
        return mgr.sec.token('SYSTEM')


def _cmd_kern(mgr, sub, argv):
    k = mgr.sec
    try:
        if sub == 'users':
            print(k.users())
        elif sub == 'groups':
            print(json.dumps(k.groups(), ensure_ascii=False, indent=1))
        elif sub == 'login':
            tok = k.logon(argv[0], argv[1] if len(argv) > 1 else argv[0].lower())
            print(json.dumps(tok.to_dict(), ensure_ascii=False, indent=1))
        elif sub == 'useradd':
            print('created: ' + str(k.create_user(argv[0], argv[1],
                                                  groups=argv[2:] or None)))
        elif sub == 'passwd':
            print('changed: ' + str(k.passwd(argv[0], argv[1])))
        elif sub == 'policy':
            if len(argv) > 1 and '=' in argv[1]:
                kw = dict(a.split('=', 1) for a in argv[1:])
                print(k.set_policy(**{a: int(b) if b.isdigit() else b
                                      for a, b in kw.items()}))
            else:
                print(json.dumps(k.policy(), ensure_ascii=False, indent=1))
        elif sub == 'grant':
            k.grant(_admin(mgr), argv[0], argv[1], argv[2], argv[3])
            print('granted')
        elif sub == 'deny':
            k.deny(_admin(mgr), argv[0], argv[1], argv[2], argv[3])
            print('denied')
        elif sub == 'acl':
            print(json.dumps(k.acl(argv[0], argv[1]), ensure_ascii=False,
                             indent=1))
        elif sub == 'audit':
            n = int(argv[0]) if argv else 20
            for e in k.audit_tail(n):
                print(json.dumps(e, ensure_ascii=False))
        elif sub == 'stats':
            print(json.dumps(k.stats(), ensure_ascii=False, indent=1))
        elif sub == 'aswho':
            print(json.dumps(mgr.subject.to_dict(), ensure_ascii=False))
        elif sub in ('report', 'expire', 'totp'):
            return _cmd_kern_extra(k, mgr, sub, argv)
        elif sub == 'integrity':
            print(json.dumps(k.verify_integrity(), ensure_ascii=False,
                             indent=1))
        elif sub == 'lockdown':
            print(json.dumps(k.lockdown(_admin(mgr)), ensure_ascii=False,
                             indent=1))
        elif sub == 'force-change':
            on = 'off' not in argv and '--off' not in argv
            name = argv[0] if argv and not argv[0].startswith('--') else 'USER'
            print('must_change set:',
                  k.force_change(_admin(mgr), name, on=on))
    except Exception as e:
        print('error: ' + str(e))
        return 1
    return 0


def _cmd_sched(mgr, sub, argv):
    s = mgr.sched()
    try:
        if sub == 'demand':
            print(s.demand_for(argv[0] if argv else 'cli',
                               heavy='--heavy' in argv))
        elif sub == 'submit':
            rec = s.submit(argv[0] if argv else 'app',
                           priority=argv[1] if len(argv) > 1 else 'NORMAL',
                           workspace=str(mgr.root))
            print(json.dumps(rec, ensure_ascii=False, indent=1))
        elif sub == 'ps':
            print(json.dumps(s.snapshot(), ensure_ascii=False, indent=1))
        elif sub == 'plan':
            plan = s.plan_from_manifest(str(ROOT / 'os_app_deploy'
                                            / 'manifest.json'))
            print('planned: ' + str(len(plan)))
        elif sub == 'jobs':
            for j in s.jobs()[-int(argv[0]) if argv else -20:]:
                print(json.dumps(j, ensure_ascii=False))
        elif sub.startswith('daemon-'):
            return _cmd_sched_daemon(s, sub, argv)
    except Exception as e:
        print('error: ' + str(e))
        return 1
    return 0


def _cmd_habits(mgr, sub, argv):
    try:
        if sub == 'note':
            h = mgr.habits(argv[0])
            print(h.record(argv[1] if len(argv) > 1 else 'other',
                           otype=argv[2] if len(argv) > 2 else '-'))
        elif sub == 'learn':
            h = mgr.habits(argv[0])
            print('learned: ' + str(h.ingest_audit(mgr.sec)) + ' windows: '
                  + str(h.profile()['windows']))
        elif sub == 'profile':
            p = mgr.habits(argv[0]).profile()
            print(json.dumps(p, ensure_ascii=False, indent=1))
        elif sub == 'sim':
            print('similarity: ' + str(mgr.habits(argv[0]).similarity(
                                      mgr.habits(argv[1]))))
        elif sub == 'check':
            nov, anom = mgr.habits(argv[0]).novelty_of(
                argv[1], argv[2] if len(argv) > 2 else '-')
            print('novelty: ' + str(round(nov, 4)) + ' anomalous: '
                  + str(anom))
    except Exception as e:
        print('error: ' + str(e))
        return 1
    return 0




def _cmd_ns(mgr, sub, argv):
    ns = mgr.ns
    try:
        if sub == 'ls':
            print(chr(10).join(ns.ls(argv[0] if argv else '/')))
        elif sub == 'tree':
            print(chr(10).join(ns.tree(argv[0] if argv else '/')))
        elif sub == 'cat':
            print(ns.cat(argv[0]))
        elif sub == 'tail':
            n = int(argv[1]) if len(argv) > 1 else 30
            print(ns.tail(argv[0], n))
        elif sub == 'stat':
            import json as _json
            print(_json.dumps(ns.stat(argv[0]), ensure_ascii=False, indent=1))
        elif sub == 'mounts':
            for k, v in ns.mounts.items():
                print('%-20s %s' % (k, v))
        elif sub == 'set':
            print(json.dumps(ns.set(argv[0], argv[1] if len(argv) > 1 else '{}'),
                             ensure_ascii=False))
    except Exception as e:
        print('error: ' + str(e))
        return 1
    return 0




def _cmd_qc_rotate(ch):
    return ch.rotate_key()


def _cmd_kern_extra(k, mgr, sub, argv):
    tok = _admin(mgr)
    try:
        if sub == 'report':
            print(json.dumps(k.accounts_report(), ensure_ascii=False, indent=1))
        elif sub == 'expire':
            name = argv[0]
            val = argv[1] if len(argv) > 1 else None
            if val in ('none', 'clear', '-'):
                val = None
            print('expiry set:', k.set_expiry(name, val))
        elif sub == 'totp':
            name = argv[0]
            print('totp enrolled:', k.enable_totp(tok, name))
    except Exception as e:
        print('error: ' + str(e))
        return 1
    return 0


def _cmd_resolve(mgr, name, sub, argv):
    try:
        m = mgr.mirror()
        r = mgr.repo(name)
        cid = argv[-1] if argv and len(argv[-1]) == 64 else None
        args = argv[:-1] if cid else argv
        sess = m.conflict_session(r, cid)
        if sub == 'list':
            for c in sess.list_conflicts():
                print('%s  kind=%s  markers=%s' % (c['path'], c['kind'],
                                                   c.get('n_markers', 0)))
        elif sub == 'open':
            print('session open, unresolved:', len(sess.unresolved()))
        elif sub == 'show' and args:
            import json as _json
            print(_json.dumps(sess.show(args[0]), ensure_ascii=False, indent=1))
        elif sub == 'set' and len(args) >= 2:
            path = args[0]
            choice = args[1]
            text = args[2] if choice == 'manual' and len(args) > 2 else None
            print(json.dumps(sess.resolve(path, choice, text=text),
                             ensure_ascii=False))
        elif sub == 'finish':
            msg = args[0] if args else 'resolve merge conflicts'
            print('resolution commit:', sess.finish(message=msg))
        else:
            return 1
    except Exception as e:
        print('error: ' + str(e))
        return 1
    return 0




def _cmd_sched_daemon(s, sub, argv):
    d = s.daemon()
    import json as _json
    try:
        if sub == 'daemon-register':
            img = argv[0] if argv else 'app'
            kind = 'watch'
            interval = 2.0
            maxr = 5
            i = 1
            while i < len(argv):
                if argv[i] == '--kind' and i + 1 < len(argv):
                    kind = argv[i + 1]
                    i += 2
                elif argv[i] == '--interval' and i + 1 < len(argv):
                    interval = float(argv[i + 1])
                    i += 2
                elif argv[i] == '--max' and i + 1 < len(argv):
                    maxr = int(argv[i + 1])
                    i += 2
                else:
                    i += 1
            print('daemon: ' + str(d.register(img, kind=kind,
                                              interval_s=interval,
                                              max_restarts=maxr,
                                              workspace=str(s.root.parent))))
        elif sub == 'daemon-start':
            print('started:', d.start(argv[0]))
        elif sub == 'daemon-stop':
            print('stopped:', d.stop(argv[0]))
        elif sub == 'daemon-status':
            print(_json.dumps(d.status(argv[0] if argv else None),
                              ensure_ascii=False, indent=1))
        elif sub == 'daemon-unregister':
            print('unregistered:', d.unregister(argv[0]))
    except Exception as e:
        print('error: ' + str(e))
        return 1
    return 0




def _cmd_guard(mgr, sub, argv):
    gd = mgr.guard()
    try:
        if sub == 'attach':
            kind = argv[0]
            target = argv[1] if len(argv) > 1 else ''
            user = 'ADMIN'
            note = ''
            protected = False
            on_drift = 'log'
            neural = True
            actions = []
            slo_pct = None
            telemetry = False
            i = 2
            while i < len(argv):
                if argv[i] == '--user' and i + 1 < len(argv):
                    user = argv[i + 1]
                    i += 2
                elif argv[i] == '--note' and i + 1 < len(argv):
                    note = argv[i + 1]
                    i += 2
                elif argv[i] == '--protected':
                    protected = True
                    i += 1
                elif argv[i] == '--alert':
                    on_drift = 'alert'
                    i += 1
                elif argv[i] == '--no-neural':
                    neural = False
                    i += 1
                elif argv[i] == '--snapshot':
                    actions.append('snapshot')
                    i += 1
                elif argv[i] == '--telemetry':
                    telemetry = True
                    i += 1
                elif argv[i] == '--slo' and i + 1 < len(argv):
                    slo_pct = float(argv[i + 1])
                    i += 2
                else:
                    i += 1
            b = gd.attach(kind, target, user=user, note=note,
                          protected=protected, on_drift=on_drift,
                          neural=neural, slo_pct=slo_pct,
                          telemetry=telemetry, actions=actions)
            print(json.dumps(b, ensure_ascii=False, indent=1))
        elif sub == 'poll':
            bid = argv[0] if argv and not argv[0].startswith('--') else None
            res = gd.poll(bid)
            for b in res:
                print('%s %s %s %s' % (b['id'], b['kind'], b['target'],
                                       b.get('last', {}).get('status')))
        elif sub == 'status':
            bid = argv[0] if argv else None
            if bid is None:
                print(json.dumps(gd.snapshot(), ensure_ascii=False, indent=1))
            else:
                print(json.dumps(gd.status(bid), ensure_ascii=False, indent=1))
        elif sub == 'history':
            bid = argv[0] if argv else None
            n = int(argv[1]) if len(argv) > 1 else 20
            for h in gd.history(bid, n):
                print(json.dumps(h, ensure_ascii=False))
        elif sub == 'list':
            print(gd.list_bindings())
        elif sub == 'detach':
            print('detached:', gd.detach(argv[0]))
        elif sub in ('rebind', 'autopoll', 'neuro'):
            return _cmd_guard_extra(gd, mgr, sub, argv)
        elif sub in ('snapshots', 'export', 'kpi', 'corpus', 'predict'):
            return _cmd_guard_gov(gd, mgr, sub, argv)
        elif sub in ('train', 'expert'):
            return _cmd_guard_train(gd, mgr, sub, argv)
    except Exception as e:
        print('error: ' + str(e))
        return 1
    return 0




def _cmd_guard_extra(gd, mgr, sub, argv):
    try:
        if sub == 'rebind':
            b = gd.rebind(argv[0])
            out = {'id': b['id'], 'agent_id': b['agent_id']}
            print(json.dumps(out, ensure_ascii=False))
        elif sub == 'autopoll':
            if argv and argv[0] == 'stop':
                print('autopoll stopped:', gd.autopoll_stop())
            elif '--wait' in argv:
                import time as _tw
                gd.autopoll(interval_s=2.0)
                stop_f = gd.root / 'autopoll.stop'
                while not stop_f.exists():
                    _tw.sleep(1.0)
                try:
                    stop_f.unlink()
                except OSError:
                    pass
                print('autopoll worker exiting')
            else:
                interval = 2.0
                bid = None
                for a in argv:
                    if a == '--interval' or a.startswith('--interval='):
                        if a.startswith('--interval='):
                            interval = float(a.split('=', 1)[1])
                        else:
                            idx = argv.index(a)
                            if idx + 1 < len(argv):
                                interval = float(argv[idx + 1])
                    elif a.startswith('--binding='):
                        bid = a.split('=', 1)[1]
                gd.autopoll(interval_s=interval, binding_id=bid)
                print(json.dumps(gd.autopoll_status(), ensure_ascii=False))
        elif sub == 'neuro':
            kind = argv[0] if argv else 'file'
            target = argv[1] if len(argv) > 1 else 'app:README.md'
            action = argv[2] if len(argv) > 2 else 'poll'
            probe = {'kind': kind, 'target': target, 'neural': True}
            print(json.dumps(gd._neural_note(probe, action, ''),
                             ensure_ascii=False, indent=1))
    except Exception as e:
        print('error: ' + str(e))
        return 1
    return 0




def _cmd_guard_gov(gd, mgr, sub, argv):
    try:
        if sub == 'snapshots':
            bid = argv[0] if argv else None
            for s in gd.snapshots(bid):
                print(json.dumps(s, ensure_ascii=False)[:160])
        elif sub == 'export':
            bid = argv[0] if argv and not argv[0].startswith('--') else None
            path = None
            for a in argv:
                if a.startswith('--path='):
                    path = a.split('=', 1)[1]
            print(json.dumps(gd.export(bid, path=path),
                             ensure_ascii=False))
        elif sub == 'kpi':
            print(json.dumps(gd.kpi(), ensure_ascii=False, indent=1))
        elif sub == 'corpus':
            print(json.dumps(gd.corpus(), ensure_ascii=False))
        elif sub == 'predict':
            bid = argv[0] if argv else None
            print(json.dumps(gd.predict(bid), ensure_ascii=False, indent=1))
        elif sub == 'ledger':
            led = mgr.ledger()
            op = argv[0] if argv else 'stats'
            if op == 'rows':
                n = int(argv[1]) if len(argv) > 1 else 10
                for row in led.read(n):
                    print(json.dumps(row, ensure_ascii=False))
            elif op == 'verify':
                print(json.dumps(led.verify(), ensure_ascii=False, indent=1))
            else:
                print(json.dumps(led.stats(), ensure_ascii=False, indent=1))
        elif sub == 'rule':
            op = argv[0] if argv else 'list'
            if op == 'list':
                print(json.dumps(gd.rules(), ensure_ascii=False, indent=1))
            elif op == 'add':
                import json as _j2
                spec = _j2.loads(argv[1])
                print('rule id:', gd.rule_add(spec))
            elif op == 'rm':
                print('removed:', gd.rule_rm(argv[1]))
    except Exception as e:
        print('error: ' + str(e))
        return 1
    return 0




def _cmd_guard_train(gd, mgr, sub, argv):
    try:
        nl = mgr.neuro()
        if sub == 'train':
            kind = argv[0] if argv else 'file'
            epochs = 150
            device = 'auto'
            real = False
            quantum = False
            i = 1
            while i < len(argv):
                if argv[i] == '--epochs' and i + 1 < len(argv):
                    epochs = int(argv[i + 1])
                    i += 2
                elif argv[i] == '--device' and i + 1 < len(argv):
                    device = argv[i + 1]
                    i += 2
                elif argv[i] == '--real':
                    real = True
                    i += 1
                elif argv[i] == '--quantum':
                    quantum = True
                    i += 1
                else:
                    i += 1
            history = None
            if real:
                history = [x for x in gd.history(None, n=400)
                           if x.get('kind') == kind]
            qs = None
            if quantum:
                qs = nl.quantum(kind)
            out = nl.train(kind=kind, epochs=epochs, device=device,
                           history=history, quantum_stats=qs,
                           arch='gru' if quantum else 'mlp')
            print(json.dumps(out, ensure_ascii=False, indent=1))
        elif sub == 'hyper':
            op = argv[0] if argv else 'probe'
            tag = argv[1] if len(argv) > 1 else 'HYPER_V3R'
            nl2 = mgr.neuro()
            if op == 'decode':
                w = argv[2] if len(argv) > 2 else 'a1b2c3d4'
                print(json.dumps(nl2.hyper(tag, w), ensure_ascii=False,
                                 indent=1))
            else:
                print(json.dumps(nl2.hyper(tag), ensure_ascii=False,
                                 indent=1))
        elif sub == 'expert':
            kind = argv[0] if argv else 'file'
            rate = 0.2
            i = 1
            while i < len(argv):
                if argv[i] == '--rate' and i + 1 < len(argv):
                    rate = float(argv[i + 1])
                    i += 2
                else:
                    i += 1
            print(json.dumps(nl.score(kind, rate=rate),
                             ensure_ascii=False, indent=1))
    except Exception as e:
        print('error: ' + str(e))
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())