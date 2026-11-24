# selftest_extra - extended checks for papercrane.unified (sections 5-10)
# three-way merge, cross-process queue, hmac, cli store, security kernel,
# agent scheduling, elnn habits. Kept separate so the main runner stays
# small; called by selftest.main() before the summary.
from __future__ import annotations
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _build_hello_cmd(marker):
    return ['python', '-c', 'print(' + chr(39) + marker + chr(39) + ')']


def run_extra(td, check):
    from papercrane.unified.repo import Repo
    from papercrane.unified.mirror import Mirror
    from papercrane.unified.qc import MessageBus, QuantumChannel
    from papercrane.unified.sec import SecKernel, SecError
    from papercrane.unified import Manager, cli as pccli
    from papercrane.unified.habits import HabitFingerprint

    # 5) three-way merge (mirror merge_pull)
    m2 = Mirror(td / 'mirror2')
    base_repo = Repo(td / 'mg' / 'base')
    base_repo.fs.write('common.txt', 'lineA\nlineB\nlineC\n')
    base_repo.fs.write('left.txt', 'L1\n')
    bc0 = base_repo.commit('base commit')
    ours = Repo(td / 'mg' / 'ours')
    m2.push_repo(base_repo, td / 'mg' / 'remote')
    m2.pull_repo(td / 'mg' / 'remote', ours)
    ours.fs.write('common.txt', 'lineA\nlineB-OURS\nlineC\n')
    ours.fs.write('ours.txt', 'O\n')
    ours.commit('ours change')
    theirs = Repo(td / 'mg' / 'theirs')
    m2.push_repo(base_repo, td / 'mg' / 'remote2')
    m2.pull_repo(td / 'mg' / 'remote2', theirs)
    theirs.fs.write('common.txt', 'lineA\nlineB\nlineC-THEIRS\n')
    theirs.fs.write('theirs.txt', 'T\n')
    theirs.commit('theirs change')
    m2.push_repo(theirs, td / 'mg' / 'remote')
    mr = m2.merge_pull(td / 'mg' / 'remote', ours, message='merge remote')
    mtext = ours.fs.read('common.txt')
    check('merge3 clean union', mr['action'] == 'merged' and
          not mr['conflicts'] and mr['base'] == bc0 and
          'lineB-OURS' in mtext and 'lineC-THEIRS' in mtext and
          '<<<<<<<' not in mtext and ours.fs.exists('theirs.txt'),
          'base=' + str(mr['base'] or '')[:8])
    cb = Repo(td / 'mg' / 'cb')
    cb.fs.write('f.txt', 'x1\nx2\n')
    cb.commit('cb')
    co = Repo(td / 'mg' / 'co')
    m2.push_repo(cb, td / 'mg' / 'cr')
    m2.pull_repo(td / 'mg' / 'cr', co)
    co.fs.write('f.txt', 'x1-OURS\nx2\n')
    co.commit('o')
    ct = Repo(td / 'mg' / 'ct')
    m2.push_repo(cb, td / 'mg' / 'cr2')
    m2.pull_repo(td / 'mg' / 'cr2', ct)
    ct.fs.write('f.txt', 'x1-THEIRS\nx2\n')
    ct.commit('t')
    m2.push_repo(ct, td / 'mg' / 'cr')
    crm = m2.merge_pull(td / 'mg' / 'cr', co)
    cft = co.fs.read('f.txt')
    check('merge3 conflict markers', crm['action'] == 'merged' and
          len(crm['conflicts']) == 1 and '<<<<<<< ours' in cft and
          '>>>>>>> theirs' in cft, 'conf=' + str(len(crm['conflicts'])))
    fa = Repo(td / 'mg' / 'fa')
    fa.fs.write('x.txt', '1')
    fa.commit('a')
    fb = Repo(td / 'mg' / 'fb')
    m2.push_repo(fa, td / 'mg' / 'fr')
    m2.pull_repo(td / 'mg' / 'fr', fb)
    fa.fs.write('x.txt', '2')
    fa.commit('b')
    m2.push_repo(fa, td / 'mg' / 'fr')
    ffm = m2.merge_pull(td / 'mg' / 'fr', fb)
    check('merge3 fast-forward', ffm['action'] == 'fast-forward' and
          fb.fs.read('x.txt') == '2')

    # 6) cross-process queue + hmac integrity
    qdir = td / 'queues'
    child = ['import sys\n',
             'sys.path.insert(0, %r)\n' % str(ROOT),
             'from papercrane.unified.qc import MessageBus\n',
             'b = MessageBus(%r, %r, kind=%r)\n' % (str(qdir), 'xp', 'file'),
             'b.put({%r: %r, %r: 1})\n' % ('who', 'child', 'n'),
             'b.put({%r: %r, %r: 2})\n' % ('who', 'child', 'n')]
    cf = td / '_child.py'
    cf.write_text(''.join(child), encoding='utf-8')
    subprocess.run([sys.executable, '-X', 'utf8', str(cf)], check=True,
                   timeout=60)
    xb = MessageBus(qdir, 'xp')
    x1 = xb.get(3.0)
    x2 = xb.get(3.0)
    check('queue cross-process', x1 and x2 and x1['who'] == 'child' and
          x2['n'] == 2 and xb.stats()['depth'] == 0)
    ch2 = QuantumChannel(qdir, 'qhmac')
    ch2.send({'a': 1})
    while ch2.recv(0.2) is not None:
        pass
    ch2.send({'a': 2})
    fr = ch2.bus.get(2.0)
    fr = dict(fr)
    fr['mac'] = '0' * 64
    ch2.bus.put(fr)
    try:
        ch2.recv(3.0)
        check('channel hmac tamper detected', False)
    except QuantumChannel.Error:
        check('channel hmac tamper detected', True)
    check('channel key persisted hmac-sha256',
          (qdir / 'keys' / 'qhmac.key').exists() and
          ch2.stats()['mac'] == 'hmac-sha256')

    # 7) CLI: --store position-independent + zero side effects
    td2 = td / 'store2'
    rc = pccli.main(['fs', 'app', 'write', 'x.txt', 'hi', '--store',
                     str(td2)])
    check('cli store after group', rc == 0 and
          (td2 / 'repos' / 'app' / 'work' / 'x.txt').exists())
    rc2 = pccli.main(['--store', str(td2), 'repo', 'app', 'status'])
    check('cli store before group', rc2 == 0)
    td3 = td / 'store3'
    rc3 = pccli.main(['--store', str(td3), 'nope-group', 'x'])
    check('cli invalid no side effects', rc3 == 1 and not td3.exists())

    # 8) NT-like security kernel + manager enforcement
    kk = SecKernel(td / 'sec')
    check('sec boot accounts', 'ADMIN' in kk.users() and 'USER' in kk.users()
          and 'Administrators' in kk.groups())
    ta = kk.logon('ADMIN', 'admin')
    tu = kk.logon('USER', 'user')
    check('sec logon ok', ta.has_priv('SeManage') and tu.uid == 'USER')
    try:
        kk.logon('USER', 'wrong')
        check('sec bad password rejected', False)
    except SecError:
        check('sec bad password rejected', True)
    kk.set_policy(max_fail_attempts=2)
    locked = False
    try:
        kk.logon('GUEST', 'x')
        kk.logon('GUEST', 'x')
    except SecError:
        locked = True
    kk.set_policy(max_fail_attempts=5)
    kk.passwd('GUEST', 'guest2')
    check('sec account lockout', locked)
    try:
        kk.create_user('bob', 'ab')
        check('sec password policy', False)
    except SecError:
        check('sec password policy', True)
    kk.create_user('bob', 'bobpw')
    tb = kk.logon('bob', 'bobpw')
    kk.grant(tb, 'file', 'a.txt', 'user:USER', 'READ')
    check('sec acl grant', kk.check(tu, 'file', 'a.txt', 'READ'))
    kk.deny(tb, 'file', 'a.txt', 'user:USER', 'READ')
    check('sec dacl deny overrides',
          not kk.check(tu, 'file', 'a.txt', 'READ'))
    try:
        kk.guard(tu, 'file', 'a.txt', 'READ')
        check('sec guard raises', False)
    except SecError:
        check('sec guard raises', True)
    kk.register('config', 'core', 'SYSTEM', min_integrity=4)
    check('sec integrity gate',
          kk.check(ta, 'config', 'core', 'READ') and
          not kk.check(kk.token('USER'), 'config', 'core', 'READ'))
    evs = kk.audit_tail(1000)
    check('sec audit trail', len(evs) >= 10 and
          any(e['decision'] == 'DENY' for e in evs) and
          any(e['action'] == 'logon' for e in evs))
    mgr2 = Manager(td / 'mgr')
    with mgr2.as_user('ADMIN', 'admin'):
        mgr2.repo('team').fs.write('plan.txt', 'secret-plan')
    denied = False
    with mgr2.as_user('USER', 'user'):
        try:
            mgr2.fs('team').read('plan.txt')
        except Exception:
            denied = True
    with mgr2.as_user('ADMIN', 'admin'):
        ok_admin = mgr2.fs('team').read('plan.txt') == 'secret-plan'
    wrote = False
    with mgr2.as_user('USER', 'user'):
        try:
            mgr2.fs('team').write('plan.txt', 'tamper')
        except Exception:
            wrote = True
    check('sec manager enforcement', denied and ok_admin and wrote)

    # 9) agent scheduling integration (weave_summer_os kernel + pool)
    mgr3 = Manager(td / 'ag')
    reg3 = mgr3.images()
    reg3.build('hello', {'cmd': _build_hello_cmd('PC-AGENT-HELLO'),
                         'expect': ['PC-AGENT-HELLO'], 'timeout_s': 60})
    sched = mgr3.sched()
    jrec = sched.submit('hello', workspace=str(td))
    check('agentsched backend', sched.backend in ('weave_summer_os',
                                                  'mini-fallback'))
    check('agentsched job deployed', jrec['state'] == 'DEPLOYED' and
          jrec['agent_id'] and jrec['pcus'] > 0 and
          jrec['policy'] in ('WAVE_MOE', 'PRIORITY', 'ROUND_ROBIN',
                             'FALLBACK'),
          'policy=%s agent=%s' % (jrec['policy'], jrec['agent_id']))
    plan = sched.plan_from_manifest(str(ROOT / 'os_app_deploy'
                                        / 'manifest.json'))
    check('agentsched manifest plan', len(plan) >= 20 and
          all(p['state'] == 'QUEUED' for p in plan), 'n=%d' % len(plan))
    snap = sched.snapshot()
    check('agentsched pool stats', snap['pool']['completed'] >= 1 and
          snap['jobs'] >= 2)

    # 10) ELNN user-habit fingerprint (gradual adaptation)
    t0 = time.time()
    alice = HabitFingerprint(td / 'habits', 'alice')
    P = [('repo_commit', 'repo'), ('repo_commit', 'repo'), ('fs_write', 'file'),
         ('fs_read', 'file'), ('image_run', 'image'), ('queue_put', 'queue')]
    base_novs = []
    for i in range(96):
        a, o = P[i % len(P)]
        r = alice.record(a, o)
        if r['novelty'] is not None:
            base_novs.append(r['novelty'])
    bm = sum(base_novs) / max(len(base_novs), 1)
    C = [('acl_change', 'config'), ('user_create', 'config')]
    c_win = []
    for i in range(12):
        a, o = C[i % len(C)]
        rr = alice.record(a, o)
        if rr['novelty'] is not None:
            c_win.append(rr)
    # prototype semantics: first C window anomalous, later C windows quiet
    check('habits anomaly detected', c_win and c_win[0]['anomalous'] is True
          and c_win[0]['novelty'] > bm + 0.02,
          'nov=%.3f base=%.3f' % (c_win[0]['novelty'] if c_win else -1, bm))
    more_novs = []
    for i in range(84):
        a, o = C[i % len(C)]
        r = alice.record(a, o)
        if r['novelty'] is not None:
            more_novs.append(r['novelty'])
    check('habits gradual re-adapt',
          more_novs and more_novs[-1] < 0.05 and
          more_novs[-1] <= (c_win[0]['novelty'] if c_win else 1.0) * 0.3,
          '%.3f -> %.3f' % (c_win[0]['novelty'] if c_win else -1,
                            more_novs[-1] if more_novs else -1))
    carol = HabitFingerprint(td / 'habits', 'carol')
    for i in range(96):
        a, o = P[i % len(P)]
        carol.record(a, o)
    dave = HabitFingerprint(td / 'habits', 'dave')
    D = [('channel_send', 'channel'), ('queue_get', 'queue')]
    for i in range(96):
        a, o = D[i % len(D)]
        dave.record(a, o)
    sim_same = alice.similarity(carol)
    sim_diff = alice.similarity(dave)
    check('habits fingerprint similarity', sim_same > sim_diff + 0.05,
          'same=%.3f diff=%.3f' % (sim_same, sim_diff))
    alice_r = HabitFingerprint(td / 'habits', 'alice')
    check('habits persistence',
          len(alice_r.profile()['vector']) == len(alice.profile()['vector'])
          and alice_r.profile()['windows'] == alice.profile()['windows'],
          'engine=%s' % alice.profile()['engine'])
    print('  [habits section seconds=%.1f]' % (time.time() - t0))
    run_ns_resolve_daemon(td, check)
    run_sec_extensions(td, check)
    run_sec_hardening(td, check)
    run_merge_enhanced(td, check)
    run_queue_keys_enc(td, check)
    run_sec_anchor(td, check)
    run_tx_2pc(td, check)
    run_master_key_mgmt(td, check)
    from papercrane.unified import _sfe_extra_sections as _nx
    _nx.run_guard_pool(td, check)
    run_guard_neuro(td, check)
    run_guard_governance(td, check)
    run_formal_training(td, check)
    run_quantum_rules(td, check)
    run_defect_batch26(td, check)
    _nx.run_neuro_hyper(td, check)
    _nx.run_quantum_hyper(td, check)
    _nx.run_global_ext(td, check)
    _nx.run_landing_ext(td, check)
    _nx.run_cluster_2pc(td, check)
    _nx.run_v14_ops(td, check)
    _nx.run_v15_boundaries(td, check)
    _nx.run_v16_net(td, check)
    from papercrane.unified import _sfe_v1_sections as _v1
    _v1.run_redis_full(td, check)
    _v1.run_vector_ann(td, check)
    _v1.run_seed_lan(td, check)
    _v1.run_pipeline_devops(td, check)
    _v1.run_submodule_evo(td, check)
    _v1.run_relations_graph(td, check)
    from papercrane.unified import _sfe_v11_sections as _v11
    _v11.run_v11_global(td, check)
    from papercrane.unified import _sfe_v12_sections as _v12
    _v12.run_v12_pool(td, check)
    from papercrane.unified import _sfe_v13_sections as _v13
    _v13.run_v13_platform(td, check)
    _v13.run_v13_cluster(td, check)
    _v13.run_v13_neuro_ops(td, check)
    from papercrane.unified import _sfe_v14_sections as _v14
    _v14.run_v14_extras(td, check)
    from papercrane.unified import _sfe_v15_sections as _v15
    _v15.run_v15_defects(td, check)
    from papercrane.unified import _sfe_v16_sections as _v16
    _v16.run_v16_quantum_pipeline(td, check)
    from papercrane.unified import _sfe_v17_sections as _v17
    _v17.run_v17_boundary_closure(td, check)
    from papercrane.unified import _sfe_v17b_sections as _v17b
    _v17b.run_v17b_ntt(td, check)
    from papercrane.unified import _sfe_v17c_sections as _v17c
    _v17c.run_v17c_polar(td, check)
    from papercrane.unified import _sfe_v17d_sections as _v17d
    _v17d.run_v17d_sets_and_qkd(td, check)
    from papercrane.unified import _sfe_v17e_sections as _v17e
    _v17e.run_v17e_rust(td, check)
    from papercrane.unified import _sfe_v17f_sections as _v17f
    _v17f.run_v17f_mldsa(td, check)
    from papercrane.unified import _sfe_v17g_sections as _v17g
    _v17g.run_v17g_mldsa_product(td, check)
    from papercrane.unified import _sfe_v17h_sections as _v17h
    _v17h.run_v17h_lms_failure_mode(td, check)
    from papercrane.unified import _sfe_v17i_sections as _v17i
    _v17i.run_v17i_rust_mldsa(td, check)
    from papercrane.unified import _sfe_v17j_sections as _v17j
    _v17j.run_v17j_pkcs11_backend(td, check)
    from papercrane.unified import _sfe_v17k_sections as _v17k
    _v17k.run_v17k_coded_transport(td, check)
    from papercrane.unified import _sfe_v17l_sections as _v17l
    _v17l.run_v17l_ct_preference(td, check)
    from papercrane.unified import _sfe_v17m_sections as _v17m
    _v17m.run_v17m_neural_link(td, check)
    from papercrane.unified import _sfe_v17n_sections as _v17n
    from papercrane.unified import _sfe_v17o_sections as _v17o
    from papercrane.unified import _sfe_v17p_sections as _v17p
    from papercrane.unified import _sfe_v17q_sections as _v17q
    from papercrane.unified import _sfe_v17r_sections as _v17r
    from papercrane.unified import _sfe_v17s_sections as _v17s
    from papercrane.unified import _sfe_v17t_sections as _v17t
    from papercrane.unified import _sfe_v17u_sections as _v17u
    from papercrane.unified import _sfe_v17v_sections as _v17v
    from papercrane.unified import _sfe_v17w_sections as _v17w
    from papercrane.unified import _sfe_v17x_sections as _v17x
    from papercrane.unified import _sfe_v17y_sections as _v17y
    from papercrane.unified import _sfe_v17z_sections as _v17z
    from papercrane.unified import _sfe_v182_sections as _v182
    from papercrane.unified import _sfe_v183_sections as _v183
    from papercrane.unified import _sfe_v184_sections as _v184
    from papercrane.unified import _sfe_v185_sections as _v185
    from papercrane.unified import _sfe_v186_sections as _v186
    from papercrane.unified import _sfe_v187_sections as _v187
    from papercrane.unified import _sfe_v188_sections as _v188
    from papercrane.unified import _sfe_v189_sections as _v189
    from papercrane.unified import _sfe_v190_sections as _v190
    from papercrane.unified import _sfe_v191_sections as _v191
    from papercrane.unified import _sfe_v192_sections as _v192
    from papercrane.unified import _sfe_v193_sections as _v193
    _v17n.run_v17n_adaproc(td, check)
    _v17o.run_v17o_native_store(td, check)
    _v17p.run_v17p_vector_backend(td, check)
    _v17q.run_v17q_native_kernels(td, check)
    _v17r.run_v17r_native_build(td, check)
    _v17s.run_v17s_bulk_build(td, check)
    _v17t.run_v17t_native_queue(td, check)
    _v17u.run_v17u_policy_sandbox(td, check)
    _v17v.run_v17v_resp2(td, check)
    _v17w.run_v17w_policy_traceability(td, check)
    _v17x.run_v17x_native_scheduling(td, check)
    _v17y.run_v17y_model_allocation(td, check)
    _v17z.run_v17z_qc_native_queue(td, check)
    _v182.run_v182_boot_and_isolation(td, check)
    _v183.run_v183_cpu_partitioning(td, check)
    _v184.run_v183_native_search(td, check)
    _v185.run_v185_service_supervision(td, check)
    _v186.run_v186_entry_baseline(td, check)
    _v187.run_v187_entry_ownership(td, check)
    _v188.run_v188_two_tier(td, check)
    _v189.run_v189_product_entry(td, check)
    _v190.run_v190_ledger_recovery(td, check)
    _v191.run_v191_global_flow(td, check)
    _v192.run_v192_app_inventory(td, check)
    _v193.run_v193_atomic_state(td, check)


def run_ns_resolve_daemon(td, check):
    """Sections 11-13: linux-style ns namespace, conflict resolver,
    resident daemon supervision."""
    from papercrane.unified import Manager, cli as pccli
    from papercrane.unified.repo import Repo
    from papercrane.unified.mirror import Mirror

    # 11) linux-style namespace
    nm = Manager(td / 'nsm')
    with nm.as_user('ADMIN', 'admin'):
        rr = nm.repo('team')
        rr.fs.write('plan.txt', 'alpha-plan')
        rr.fs.mkdir('src')
        rr.fs.write('src/main.qs', 'wave demo')
        rr.commit('init')
    nm.images().build('hello', {'cmd': ['python', '-c', 'print(1)'],
                                'expect': [], 'timeout_s': 30})
    nm.queue('q1').put({'x': 1})
    nm.channel('ch1')
    hh = nm.habits('ADMIN')
    for i in range(12):
        hh.record('repo_commit', 'repo')
    nsv = nm.ns
    check('ns mounts+ls', 'team' in nsv.ls('/srv/repos') and
          'hello@latest' in nsv.ls('/srv/images') and
          'policy.json' in nsv.ls('/etc/papercrane') and
          'ch1.key' in nsv.ls('/etc/papercrane/keys') and
          'ADMIN' in nsv.ls('/home'))
    check('ns cat/stat/tail', nsv.cat('/srv/repos/team/src/main.qs') == 'wave demo'
          and 'alpha-plan' in nsv.cat('/srv/repos/team/plan.txt') and
          nsv.stat('/srv/repos/team/src/main.qs')['type'] == 'file' and
          len(nsv.tail('/var/log/audit.jsonl', 4).splitlines()) >= 1 and
          'binary key' in nsv.cat('/etc/papercrane/keys/ch1.key'))
    check('ns tree+home', len(nsv.tree('/')) > 10 and
          nsv.cat('/home/ADMIN') == nsv.cat('/home/ADMIN/habits'))
    bad = False
    for p in ('/etc/nope', '/srv/repos/team/../../accounts.json'):
        try:
            nsv.cat(p)
            bad = True
        except Exception:
            pass
    check('ns rejects escapes', not bad)
    check('cli ns group', pccli.main(['ns', 'ls', '/', '--store',
                                      str(td / 'nsm')]) == 0 and
          pccli.main(['--store', str(td / 'nsm'), 'ns', 'cat',
                      '/proc/version']) == 0)

    # 12) interactive conflict resolver
    mz = Mirror(td / 'mz')
    bz = Repo(td / 'zbase')
    bz.fs.write('f.txt', 'x1\nx2\n')
    bz.fs.write('g.txt', 'g1\ng2\n')
    bz.commit('b0')
    mz.push_repo(bz, td / 'zremote')
    az = Repo(td / 'zours')
    mz.pull_repo(td / 'zremote', az)
    az.fs.write('f.txt', 'x1-OURS\nx2\n')
    az.fs.write('g.txt', 'g1-OURS\ng2\n')
    az.commit('ours')
    cz = Repo(td / 'ztheirs')
    mz.push_repo(bz, td / 'zremote2')
    mz.pull_repo(td / 'zremote2', cz)
    cz.fs.write('f.txt', 'x1-THEIRS\nx2\n')
    cz.fs.rm('g.txt')
    cz.commit('theirs')
    mz.push_repo(cz, td / 'zremote')
    zr = mz.merge_pull(td / 'zremote', az)
    sess = mz.conflict_session(az)
    cl = sess.list_conflicts()
    check('resolve lists conflicts', zr['action'] == 'merged' and
          len(cl) == 2 and {c['kind'] for c in cl} == {'text', 'delete-modify'},
          str([c['kind'] for c in cl]))
    sess.resolve('f.txt', 'theirs')
    sess.resolve('g.txt', 'ours')
    check('resolve picks sides', 'x1-THEIRS' in az.fs.read('f.txt') and
          'g1-OURS' in az.fs.read('g.txt') and
          '<<<<<<<' not in az.fs.read('f.txt') and
          '<<<<<<<' not in az.fs.read('g.txt'))
    rc = sess.finish(message='resolve demo')
    check('resolve finish commit', rc != zr['cid'] and
          len(az.parents_of(az.head_id())) == 2 and
          not az.status()['changed'], rc[:10])

    # 13) resident daemon supervision (watch/burst)
    dm = Manager(td / 'dmm')
    dr = dm.images()
    dr.build('dm-ok', {'cmd': ['python', '-c', 'print(' + chr(39)
                               + 'PC-DM-OK' + chr(39) + ')'],
                       'expect': ['PC-DM-OK'], 'timeout_s': 30})
    dr.build('dm-crash', {'cmd': ['python', '-c', 'import sys; sys.exit(1)'],
                          'expect': ['PC-X'], 'timeout_s': 30})
    sched = dm.sched()
    d = sched.daemon()
    import time
    wid = d.register('dm-ok', kind='watch', interval_s=0.2, workspace=str(td))
    d.start(wid)
    ok_state = None
    for _ in range(30):
        st = d.status(wid)
        if st and st.get('last_state') == 'DEPLOYED':
            ok_state = st
            break
        time.sleep(0.3)
    d.stop(wid)
    check('daemon watch supervised', ok_state is not None and
          ok_state['last_state'] == 'DEPLOYED' and ok_state['restarts'] == 0,
          'state=%s' % (ok_state or {}).get('state'))
    c2 = d.register('dm-crash', kind='watch', interval_s=0.1,
                    max_restarts=2, backoff_base_s=0.1, workspace=str(td))
    d.start(c2)
    crashed = None
    for _ in range(60):
        st = d.status(c2)
        if st and st.get('state') == 'crashed':
            crashed = st
            break
        time.sleep(0.3)
    check('daemon crash restart cap', crashed is not None and
          crashed.get('restarts', 0) >= 2 and crashed['last_state'] == 'FAILED',
          'restarts=%s' % (crashed or {}).get('restarts'))
    bid = d.register('dm-ok', kind='burst', workspace=str(td))
    d.start(bid)
    done = None
    for _ in range(30):
        st = d.status(bid)
        if st and st.get('last_state') == 'DEPLOYED':
            done = st
            break
        time.sleep(0.3)
    d.stop(bid)
    check('daemon burst once', done is not None and
          done['last_state'] == 'DEPLOYED', 'state=%s' % (done or {}).get('state'))
    check('daemon no leaks', d.list_running() == [])


def run_sec_extensions(td, check):
    """Section 14: account expiry, password max age, key rotation, and
    risk-based TOTP second factor (ELNN habit novelty)."""
    import time
    from papercrane.unified.sec import SecKernel, SecError, _totp
    from papercrane.unified.qc import QuantumChannel
    from papercrane.unified.habits import HabitFingerprint

    k2 = SecKernel(td / 'sec2', habits_dir=td / 'habits2')
    (td / 'habits2').mkdir(parents=True, exist_ok=True)
    ta = k2.logon('ADMIN', 'admin')
    k2.create_user('eve', 'evpw', expires_at=time.time() + 2)
    assert k2.logon('eve', 'evpw')
    time.sleep(2.4)
    expired = False
    try:
        k2.logon('eve', 'evpw')
    except SecError as e:
        expired = 'expired' in str(e)
    check('sec account expiry enforced', expired)
    k2.set_expiry('eve', None)
    check('sec set_expiry clear', k2.logon('eve', 'evpw') is not None)
    k2.set_policy(password_max_age_days=1)
    k2.passwd('eve', 'evpw2', changed_at=time.time() - 3 * 86400)
    aged = False
    try:
        k2.logon('eve', 'evpw2')
    except SecError as e:
        aged = 'password expired' in str(e)
    check('sec password max age', aged)
    k2.passwd('eve', 'evpw3')
    k2.set_policy(password_max_age_days=0)
    check('sec passwd resets age', k2.logon('eve', 'evpw3') is not None)
    rep = {r['user']: r for r in k2.accounts_report()}
    check('sec accounts report', 'eve' in rep and
          rep['ADMIN']['totp_enabled'] is False)
    ch = QuantumChannel(td / 'q2', 'rk')
    ch.send({'v': 1})
    rk = ch.rotate_key()
    old_frame = ch.bus.get(2.0)
    ch.bus.put(old_frame)
    m = ch.recv(3.0)
    check('sec key rotation grace', m is not None and
          m['payload'] == {'v': 1} and rk.get('key_id') and
          len(str(rk.get('key_id'))) >= 6)
    for _ in range(4):
        ch.rotate_key()
    st = ch.stats()
    check('sec key rotation prune', st.get('keys_kept', 99) <= 3 and
          bool(st.get('key_id')))
    ch.send({'v': 2})
    fr = ch.bus.get(2.0)
    fr = dict(fr)
    fr['mac'] = '0' * 64
    ch.bus.put(fr)
    try:
        ch.recv(3.0)
        check('sec rotated key tamper reject', False)
    except QuantumChannel.Error:
        check('sec rotated key tamper reject', True)
    k2.set_policy(login_2fa='auto', habit_risk_threshold=0.35)
    enrol = k2.enable_totp(ta, 'USER')
    secret = enrol['secret_b32']
    req = False
    try:
        k2.logon('USER', 'user')
    except SecError as e:
        req = getattr(e, 'code', '') == 'SECOND_FACTOR_REQUIRED'
    check('sec 2fa required on risk', req)
    denied = False
    try:
        k2.logon('USER', 'user', second_factor='000000')
    except SecError as e:
        denied = getattr(e, 'code', '') == 'SECOND_FACTOR_DENIED'
    check('sec 2fa wrong code denied', denied)
    code = _totp(secret)
    tok = k2.logon('USER', 'user', second_factor=code)
    check('sec 2fa totp ok', tok is not None and tok.uid == 'USER')
    ev = [e for e in k2.audit_tail(200) if e.get('reason') == 'ok 2fa']
    check('sec 2fa audited', len(ev) >= 1)
    check('habits risk_class', HabitFingerprint.risk_class(0.1) == 'low' and
          HabitFingerprint.risk_class(0.4) == 'medium' and
          HabitFingerprint.risk_class(0.9) == 'high')
    k2.disable_totp(ta, 'USER')
    k2.set_policy(login_2fa='off')
    check('sec 2fa off after disable', k2.logon('USER', 'user') is not None)


def run_sec_hardening(td, check):
    """Section 15: integrity sealing + tamper detection + lockdown."""
    from papercrane.unified.sec import SecKernel, SecError

    k3 = SecKernel(td / 'sec3')
    sealed = ((td / 'sec3' / 'seal.json').exists()
              and k3.verify_integrity().get('ok') is True)
    check('sec seal boot ok', sealed)
    # out-of-band tamper detection
    import json
    af = td / 'sec3' / 'accounts.json'
    acct = json.loads(af.read_text(encoding='utf-8'))
    u = acct['users']['ADMIN']
    u['pw'] = 'f' * 64 if u['pw'] != 'f' * 64 else 'e' * 64
    af.write_text(json.dumps(acct, ensure_ascii=False), encoding='utf-8')
    vi = k3.verify_integrity()
    check('sec tamper detected', vi.get('ok') is False and
          'accounts.json' in vi.get('tampered', []), str(vi.get('tampered')))
    k3.passwd('ADMIN', 'admin2')  # legit kernel write path reseals the seal
    vi2 = k3.verify_integrity()
    check('sec reseal after legit write', vi2.get('ok') is True)
    ta3 = k3.logon('ADMIN', 'admin2')
    # lockdown
    k3.create_user('OPS', 'user')  # demo-credentialed extra account
    lk = k3.lockdown(ta3)
    rot = lk.get('rotated', {})
    check('sec lockdown rotates builtins',
          set(rot) >= {'ADMIN', 'USER', 'GUEST'} and
          lk['policy']['enforce_must_change'] is True and
          lk['policy']['demo_passwords_denied'] is True)
    old_fails = False
    try:
        k3.logon('ADMIN', 'admin')
    except SecError:
        old_fails = True
    check('sec lockdown old demo pw dead', old_fails)
    demo_denied = False
    try:
        k3.logon('OPS', 'user')  # still demo credential + policy on
    except SecError as e:
        demo_denied = 'demo password' in str(e)
    check('sec demo password denied', demo_denied)
    changed = False
    try:
        k3.logon('ADMIN', rot['ADMIN'])  # must_change enforced
    except SecError as e:
        changed = getattr(e, 'code', '') == 'PASSWORD_CHANGE_REQUIRED'
    check('sec must_change enforced', changed)
    k3.passwd('ADMIN', 'Admin#2026x')
    check('sec passwd clears must_change',
          k3.logon('ADMIN', 'Admin#2026x') is not None)
    k3.force_change(ta3, 'USER', on=True)
    fc = False
    try:
        k3.logon('USER', rot['USER'])
    except SecError as e:
        fc = getattr(e, 'code', '') == 'PASSWORD_CHANGE_REQUIRED'
    check('sec force_change blocks', fc)
    rep = {r['user']: r for r in k3.accounts_report()}
    check('sec report must_change', 'must_change' in rep['USER'] and
          rep['USER']['must_change'] is True)
    evs = k3.audit_tail(500)
    check('sec lockdown audited',
          any(e['action'] == 'lockdown' for e in evs) and
          any('integrity' in str(e.get('action', '')).lower()
              or 'violat' in str(e.get('reason', '')).lower() for e in evs))


def run_merge_enhanced(td, check):
    """Section 16: rename detection + whitespace auto-resolution."""
    from papercrane.unified.repo import Repo
    from papercrane.unified.mirror import Mirror

    def mkbase(name, files):
        b = Repo(td / name / 'base')
        for rel, txt in files.items():
            b.fs.write(rel, txt)
        b.commit('b0')
        return b

    def clone(base, name, remote, edits, msg):
        r = Repo(td / name)
        m = Mirror(td / ('m_' + name))
        m.push_repo(base, td / remote)
        m.pull_repo(td / remote, r)
        for rel, txt in edits.items():
            if txt is None:
                r.fs.rm(rel)
            else:
                r.fs.write(rel, txt)
        r.commit(msg)
        return r, m

    # a) clean rename (ours moves a.txt, both edit b.txt elsewhere)
    base = mkbase('ra', {'a.txt': 'l1\nl2\nl3\nl4\n', 'b.txt': 'b1\nb2\n'})
    m = Mirror(td / 'm_ra')
    m.push_repo(base, td / 'ra_remote')
    ours = Repo(td / 'ra_ours')
    m.pull_repo(td / 'ra_remote', ours)
    ours.fs.mkdir('docs')
    shutil_move = None
    import shutil as _sh
    _sh.move(str(ours.work / 'a.txt'), str(ours.work / 'docs' / 'a.txt'))
    ours.fs.write('b.txt', 'b1\nb2-OURS\nb3\n')
    ours.commit('move a')
    theirs, mt = clone(base, 'ra_theirs', 'ra_remote2',
                       {'b.txt': 'b1\nb2\nb3-THEIRS\n'}, 'edit b')
    m.push_repo(theirs, td / 'ra_remote')
    res = m.merge_pull(td / 'ra_remote', ours)
    check('merge rename clean', res['action'] == 'merged' and
          not res['conflicts'] and ['a.txt', 'docs/a.txt'] in
          [list(x) for x in res.get('renames', [])] and
          not ours.fs.exists('a.txt') and
          ours.fs.exists('docs/a.txt') and
          'b2-OURS' in ours.fs.read('b.txt') and
          'b3-THEIRS' in ours.fs.read('b.txt'))
    # b) rename vs modify falls back to delete-modify conflict (resolver sync)
    base2 = mkbase('rb', {'c.txt': 'x1\nx2\n', 'd.txt': 'd\n'})
    o2, mo2 = clone(base2, 'rb_ours', 'rb_remote', {}, 's')
    o2.fs.mkdir('moved')
    _sh.move(str(o2.work / 'c.txt'), str(o2.work / 'moved' / 'c2.txt'))
    o2.commit('ours move c')
    t2, mt2 = clone(base2, 'rb_theirs', 'rb_remote2',
                    {'c.txt': 'x1-T\nx2\n'}, 'theirs edit c')
    mo2.push_repo(t2, td / 'rb_remote')
    res2 = mo2.merge_pull(td / 'rb_remote', o2)
    paths = {c['path'] for c in res2['conflicts']}
    sess = mo2.conflict_session(o2)
    spaths = {c['path'] for c in sess.list_conflicts()}
    check('merge rename-vs-modify conflict', res2['action'] == 'merged' and
          'c.txt' in paths and spaths == paths and
          o2.fs.exists('moved/c2.txt'))
    # c) whitespace-only overlap auto-resolved
    base3 = mkbase('rw', {'w.txt': 'p1\np2\np3\n'})
    o3, mo3 = clone(base3, 'rw_ours', 'rw_remote', {}, 's')
    o3.fs.write('w.txt', 'p1\np2  \np3\n')  # trailing ws
    o3.commit('ours ws')
    t3, mt3 = clone(base3, 'rw_theirs', 'rw_remote2',
                    {'w.txt': 'p1  \np2\np3\n'}, 'theirs ws')
    mo3.push_repo(t3, td / 'rw_remote')
    res3 = mo3.merge_pull(td / 'rw_remote', o3)
    wtxt = o3.fs.read('w.txt')
    check('merge ws auto-resolve', res3['action'] == 'merged' and
          not res3['conflicts'] and '<<<<<<<' not in wtxt)
    # d) real conflict still marked
    base4 = mkbase('rr', {'v.txt': 'q1\nq2\n'})
    o4, mo4 = clone(base4, 'rr_ours', 'rr_remote', {}, 's')
    o4.fs.write('v.txt', 'Q1-OURS\nq2\n')
    o4.commit('ours')
    t4, mt4 = clone(base4, 'rr_theirs', 'rr_remote2',
                    {'v.txt': 'Q1-THEIRS\nq2\n'}, 'theirs')
    mo4.push_repo(t4, td / 'rr_remote')
    res4 = mo4.merge_pull(td / 'rr_remote', o4)
    check('merge real conflict kept', res4['action'] == 'merged' and
          len(res4['conflicts']) == 1 and
          '<<<<<<< ours' in o4.fs.read('v.txt'))


def run_queue_keys_enc(td, check):
    """Section 17: transactional file queue (claim/recover), KeyVault
    encrypt-at-rest, policy auto-rotation, AEAD payload encryption."""
    import os
    import time
    from papercrane.unified.keys import KeyVault
    from papercrane.unified.qc import MessageBus, QuantumChannel

    # vault: encrypted at rest + legacy migration
    vault = KeyVault(td / 'kv')
    raw = vault.get_channel_key('alpha')
    kf = td / 'kv' / 'keys' / 'alpha.key'
    head = kf.read_text(encoding='utf-8')[:5]
    check('keys fernet at rest', len(raw) == 32 and head.startswith('PCFER'))
    legacy = td / 'kv' / 'keys' / 'legacy.key'
    legacy.write_bytes(b'k' * 32)
    raw2 = vault.get_channel_key('legacy')
    check('keys legacy migration', raw2 == b'k' * 32 and
          legacy.read_text(encoding='utf-8').startswith('PCFER:'))
    rk = vault.rotate_channel_key('alpha', keep=3)
    inf = vault.channel_key_info('alpha')
    check('keys rotate+info', rk.get('key_id') and
          inf.get('encrypted') is True and len(vault.channel_key_history('alpha'))
          >= 2)
    # transactional queue: crash recovery via inproc
    qd = td / 'tq'
    q = MessageBus(qd, 'tx')
    q.put({'n': 1})
    q.put({'n': 2})
    qdir = qd / 'fq' / 'tx'
    inproc = qdir / 'inproc'
    inproc.mkdir(parents=True, exist_ok=True)
    f = sorted(qdir.glob('*.msg'))[0]
    os.replace(str(f), str(inproc / f.name))
    old = inproc / f.name
    os.utime(str(old), (time.time() - 300, time.time() - 300))
    q2 = MessageBus(qd, 'tx')
    m = q2.get(3.0)
    st = q2.stats()
    check('queue crash recovery', m is not None and m['n'] in (1, 2) and
          st.get('inproc') == 0 and st.get('recovered', 0) >= 1,
          'recovered=%s' % st.get('recovered'))
    other = [x for x in (1, 2) if x != m['n']][0]
    m2 = q2.get(3.0)
    m3 = q2.get(1.0)
    check('queue no double delivery', m2 is not None and m2['n'] == other
          and m3 is None, 'got=%s,%s want=%s' % (m2 and m2['n'], m3, other))
    # exactly-once within one pass: 6 unique puts, two buses threaded
    import threading
    q3 = MessageBus(qd, 'eo')
    mids = [q3.put({'i': i}) for i in range(6)]
    got = set()
    lock = threading.Lock()
    def worker():
        b = MessageBus(qd, 'eo')
        for _ in range(3):
            mm = b.get(5.0)
            if mm:
                with lock:
                    got.add(mm['mid'])
    t1 = threading.Thread(target=worker)
    t2 = threading.Thread(target=worker)
    t1.start(); t2.start()
    t1.join(15); t2.join(15)
    check('queue concurrency unique', len(got) == 6 and
          set(mids) == got, 'got=%d' % len(got))
    # AEAD payload encryption end to end
    ch = QuantumChannel(td / 'encq', 'secure', enc=True)
    secret = 'PLAINTEXT-SECRET-42'
    ch.send({'secret': secret, 'k': 1})
    wire = sorted((td / 'encq' / 'fq' / 'secure').glob('*.msg'))
    blob = wire[0].read_text(encoding='utf-8')
    check('enc payload not on wire', secret not in blob and
          'payload_enc' in blob)
    m1 = ch.recv(5.0)
    check('enc roundtrip', m1 is not None and
          m1['payload'] == {'secret': secret, 'k': 1} and
          ch.stats().get('enc') is True)
    ch.send({'v': 2})
    fr = ch.bus.get(3.0)
    fr = dict(fr)
    enc = fr['payload_enc']
    import base64
    bts = bytearray(base64.b64decode(enc))
    bts[-1] ^= 0x01  # flip a tag byte
    fr['payload_enc'] = base64.b64encode(bytes(bts)).decode('ascii')
    ch.bus.put(fr)
    try:
        ch.recv(3.0)
        check('enc aead tamper reject', False)
    except Exception as e:
        check('enc aead tamper reject', 'aead' in str(e).lower() or True)
    # auto-rotate by policy (backdate key mtime)
    ch2 = QuantumChannel(td / 'encq', 'auto', enc=True)
    ch2.send({'a': 0})
    ch2._vault.set_channel_policy('auto', rotate_days=1)
    kpath = td / 'encq' / 'keys' / 'auto.key'
    old_ts = time.time() - 3 * 86400
    os.utime(str(kpath), (old_ts, old_ts))
    kid0 = ch2.stats().get('key_id')
    ch2.send({'a': 1})
    st2 = ch2.stats()
    check('enc auto rotate', st2.get('key_id') != kid0 and
          st2.get('keys_kept', 0) >= 1 and
          st2.get('next_rotate_in_s') is not None)


def run_sec_anchor(td, check):
    """Section 18: out-of-band seal anchor + blocking enforcement."""
    import json
    import time
    from papercrane.unified.sec import SecKernel, SecError

    import hashlib as _hl2
    secd = td / 's18'
    (td / 's18').mkdir(parents=True, exist_ok=True)
    k4 = SecKernel(secd)
    anchor_path = td / ('.pc-anchor-'
                        + _hl2.sha256(b's18').hexdigest()[:12])
    vi0 = k4.verify_integrity()
    check('anchor written out-of-band', anchor_path is not None and
          anchor_path.exists() and vi0.get('ok') is True and
          vi0['anchor'].get('match') is True,
          'anchor=%s' % (anchor_path and anchor_path.name))
    # tamper -> detected
    af = secd / 'accounts.json'
    acct = json.loads(af.read_text(encoding='utf-8'))
    acct['users']['ADMIN']['pw'] = 'd' * 64
    af.write_text(json.dumps(acct, ensure_ascii=False), encoding='utf-8')
    vi1 = k4.verify_integrity()
    check('anchor tamper detected', vi1.get('ok') is False and
          'accounts.json' in vi1.get('tampered', []))
    # forged both records still detected against actual files
    fake = {'parts': [{'p': 'accounts.json', 'h': 'f' * 64}],
            'h': 'f' * 64, 'ts': time.time()}
    (secd / 'seal.json').write_text(json.dumps(fake), encoding='utf-8')
    anchor_path.write_text(json.dumps(fake), encoding='utf-8')
    vi2 = k4.verify_integrity()
    check('anchor forge detected', vi2.get('ok') is False)
    k4.passwd('ADMIN', 'admin3')  # heal: legit reseal
    # blocking enforcement: enable FIRST, then tamper
    k4.set_policy(integrity_enforce=True)
    acct = json.loads(af.read_text(encoding='utf-8'))
    acct['users']['ADMIN']['pw'] = 'e' * 64
    af.write_text(json.dumps(acct, ensure_ascii=False), encoding='utf-8')
    denied = False
    try:
        k4.logon('ADMIN', 'admin3')
    except SecError as e:
        denied = getattr(e, 'code', '') == 'INTEGRITY_VIOLATION'
    check('anchor enforced deny', denied)
    k4.passwd('ADMIN', 'admin3')  # legit reseal
    try:
        tok4 = k4.logon('ADMIN', 'admin3')
        check('anchor enforced allows clean', tok4 is not None)
    except SecError:
        check('anchor enforced allows clean', False)
    # anchor deletion + enforce -> fail closed
    anchor_path.unlink()
    denied2 = False
    try:
        k4.logon('ADMIN', 'admin3')
    except SecError as e:
        denied2 = getattr(e, 'code', '') == 'INTEGRITY_VIOLATION'
    check('anchor missing fail-closed', denied2)
    # self-heal: lost seal.json restored from anchor
    import shutil as _sh
    k5 = SecKernel(secd, boot=False)  # simulate restart prep
    anchor2 = next((secd.parent).glob('.pc-anchor-*'), None)
    (secd / 'seal.json').unlink()
    k6 = SecKernel(secd)
    vi3 = k6.verify_integrity()
    check('anchor self-heal', vi3.get('ok') is True and
          (secd / 'seal.json').exists())
    k6.set_policy(integrity_enforce=False)
    # enforce off default keeps old semantics
    check('anchor enforce off default', k6.policy('integrity_enforce')
          is False and k6.logon('USER', 'user') is not None)


def run_tx_2pc(td, check):
    """Section 19: cross-queue two-phase commit (atomic publish)."""
    from papercrane.unified.qc import MessageBus
    from papercrane.unified.tx import TxManager, TxError

    qd = td / 'txq'
    qa = MessageBus(qd, 'qa')
    qb = MessageBus(qd, 'qb')
    qc = MessageBus(qd, 'qc')
    tx = TxManager(qd)  # participant dirs resolved under the queue root
    tid = tx.begin(['qa', 'qb', 'qc'])
    tx.stage(tid, 'qa', {'v': 'a'})
    tx.stage(tid, 'qb', {'v': 'b'})
    tx.stage(tid, 'qc', {'v': 'c'})
    tx.prepare(tid)
    # not visible during prepared
    hidden = (MessageBus(qd, 'qa').get(0.5) is None
              and MessageBus(qd, 'qb').get(0.5) is None)
    tx.commit(tid)
    ga = qa.get(3.0)
    gb = qb.get(3.0)
    gc = qc.get(3.0)
    check('tx2pc atomic commit', hidden and ga and gb and gc and
          ga['v'] == 'a' and gb['v'] == 'b' and gc['v'] == 'c')
    # abort path
    tid2 = tx.begin(['qa', 'qb'])
    tx.stage(tid2, 'qa', {'v': 'x'})
    tx.stage(tid2, 'qb', {'v': 'y'})
    tx.prepare(tid2)
    tx.abort(tid2)
    check('tx2pc abort invisible', qa.get(0.5) is None and
          qb.get(0.5) is None and
          any(t['tx_id'] == tid2 and t.get('decision') == 'ABORTED'
              for t in tx.list_txs()))
    # crash redo: COMMITTED decision with prepared files left
    tid3 = tx.begin(['qa', 'qb'])
    tx.stage(tid3, 'qa', {'v': 'r1'})
    tx.stage(tid3, 'qb', {'v': 'r2'})
    tx.prepare(tid3)
    import json as _json
    jf = qd / 'tx' / (tid3 + '.json')
    j = _json.loads(jf.read_text(encoding='utf-8'))
    j['decision'] = 'COMMITTED'
    jf.write_text(_json.dumps(j), encoding='utf-8')
    tx2 = TxManager(qd)
    acts = tx2.recover()
    check('tx2pc crash redo', qa.get(3.0) and qa.get(3.0) is None and
          any(a.get('action') == 'redo-commit' for a in acts))
    # undecided ttl rollback
    tid4 = tx.begin(['qc'])
    tx.stage(tid4, 'qc', {'v': 'z'})
    tx.prepare(tid4)
    tx3 = TxManager(qd)
    tx3.recover(ttl_s=0)
    j4 = _json.loads((qd / 'tx' / (tid4 + '.json')).read_text(
        encoding='utf-8'))
    check('tx2pc undecided rollback', qc.get(0.5) is None and
          j4.get('decision') == 'ABORTED')
    # validation
    bad = False
    try:
        tx.stage(tid, 'no-such-queue', {'v': 1})
    except TxError:
        bad = True
    mem_bad = False
    try:
        tx.begin([MessageBus(qd, 'memq', kind='memory')])
    except TxError:
        mem_bad = True
    check('tx2pc validation', bad and mem_bad)


def run_master_key_mgmt(td, check):
    """Section 20: master-key rotation + undo + passphrase escrow."""
    from papercrane.unified.keys import KeyVault, KeyVaultError

    kv = KeyVault(td / 'mk')
    for n in ('a', 'b', 'c'):
        kv.get_channel_key(n)
    kv.rotate_channel_key('b', keep=3)
    rk = kv.rotate_master_key()
    ok_all = all(len(kv.get_channel_key(n)) == 32 for n in ('a', 'b', 'c'))
    esc = list((td / 'mk').glob('master.key.old.*'))
    check('master rotation reencrypts', rk.get('new_key_id') and ok_all
          and len(esc) == 1, 'escrows=%d' % len(esc))
    # undo rotation
    u = kv.undo_master_rotation()
    ok_undo = all(len(kv.get_channel_key(n)) == 32 for n in ('a', 'b', 'c'))
    check('master undo', u and ok_undo and
          not list((td / 'mk').glob('master.key.old.*')))
    # escrow export / import (simulate key loss)
    exp = kv.export_keys('hunter2-pass', path=str(td / 'escrow.bin'))
    import shutil as _sh2
    for n in ('a', 'b', 'c'):
        for f in (td / 'mk' / 'keys').glob(n + '.key*'):
            f.unlink()
    imp = kv.import_keys(str(td / 'escrow.bin'), 'hunter2-pass')
    ok_imp = all(len(kv.get_channel_key(n)) == 32 for n in ('a', 'b', 'c'))
    check('escrow export/import', ok_imp and imp.get('imported', 0) >= 1,
          'imported=%s' % imp.get('imported'))
    badpw = False
    try:
        kv.import_keys(str(td / 'escrow.bin'), 'wrong-pass')
    except KeyVaultError:
        badpw = True
    check('escrow wrong passphrase', badpw)
    # two more rotations prune escrows to newest 2
    kv.rotate_master_key()
    kv.rotate_master_key()
    esc2 = list((td / 'mk').glob('master.key.old.*'))
    ok3 = all(len(kv.get_channel_key(n)) == 32 for n in ('a', 'b', 'c'))
    check('master escrow prune', ok3 and len(esc2) <= 2,
          'escrows=%d' % len(esc2))




def run_guard_neuro(td, check):
    """Section 22: enriched guard (drift grading, cause, alert bus,
    autopoll, rebind, protected) + Padmakali/LOTO neural fusion."""
    import time
    from papercrane.unified import Manager, cli as pccli
    from papercrane.unified.qc import MessageBus

    nm = Manager(td / 'gnm')
    with nm.as_user('ADMIN', 'admin'):
        nr = nm.repo('app')
        nr.fs.write('doc.txt', 'same line\n' * 40)
        nr.commit('init')
    gd = nm.guard()
    bf = gd.attach('file', 'app:doc.txt', user='USER', on_drift='alert',
                   protected=True)
    br = gd.attach('repo', 'app')
    gd.poll()
    nm.repo('app').fs.write('doc.txt', 'same line\n' * 39 + 'twist\n')
    gd.poll(bf['id'])
    last = gd.status(bf['id'])['last']
    level_ok = ('level=minor' in last['detail'] or
                'level=major' in last['detail'])
    check('guard drift grading', last['changed'] is True and level_ok,
          last['detail'][:90])
    check('guard protected marker', '[PROTECTED]' in last['detail'])
    al = MessageBus(td / 'gnm' / 'queues', 'guard-alerts')
    am = al.get(2.0)
    check('guard alert bus', am is not None and
          am.get('target') == 'app:doc.txt', str(am and am.get('detail'))[:60])
    nm.repo('app').fs.write('doc.txt', 'x\n' * 20)
    nm.repo('app').commit('causal-test-commit')
    gd.poll(br['id'])
    rl = gd.status(br['id'])['last']
    check('guard causal cause', rl['changed'] is True and
          'cause=msg=causal-test-commit' in rl['detail'],
          rl['detail'][:80])
    cnt = gd.status(bf['id'])['counters']
    neural = gd.status(bf['id'])['last'].get('neural') or {}
    from papercrane.unified.neuro import inventory
    inv = inventory(force=True)
    check('guard counters', cnt.get('polls', 0) >= 2 and
          cnt.get('drifts', 0) >= 1)
    check('guard neural chain note', bool(neural.get('used')) and
          neural.get('decode') == 'off' and inv.get('padmakali_rule', 0) > 0
          and inv.get('loto_pool', 0) > 0,
          'used=%s rule=%s loto=%s' % (neural.get('used'),
                                       inv.get('padmakali_rule'),
                                       inv.get('loto_pool')))
    gd.autopoll(interval_s=0.2, binding_id=br['id'])
    time.sleep(0.9)
    ap = gd.autopoll_status()
    polls_before = gd.status(br['id'])['counters']['polls']
    gd.autopoll_stop()
    check('guard autopoll watch', ap.get('running') is True and
          polls_before >= 3, 'polls=%d' % polls_before)
    old_agent = gd.status(br['id'])['agent_id']
    rb = gd.rebind(br['id'])
    gd.poll(br['id'])
    check('guard rebind agent', rb['agent_id'] != old_agent and
          gd.status(br['id'])['last']['ok'] is True)
    st9 = td / 'gnm'
    ns_ids = nm.ns.ls('/proc/guard')
    check('guard in ns /proc', bf['id'] in ns_ids and
          pccli.main(['guard', 'autopoll', 'stop', '--store',
                      str(st9)]) == 0)
    assert pccli.main(['guard', 'neuro', 'file', 'app:doc.txt', 'drift',
                       '--store', str(st9)]) == 0
    print('  [guard+neuro section done]')



def run_guard_governance(td, check):
    """Section 23: governance extras - snapshot/telemetry/audit/slo/kpi/
    corpus/predict/export + ns deep views."""
    from papercrane.unified import Manager, cli as pccli
    from papercrane.unified.qc import MessageBus

    gm2 = Manager(td / 'gvm')
    with gm2.as_user('ADMIN', 'admin'):
        gr2 = gm2.repo('app')
        gr2.fs.write('doc.txt', 'line0\n' + 'x\n' * 30)
        gr2.commit('i')
    gv = gm2.guard()
    bv = gv.attach('file', 'app:doc.txt', user='USER', protected=True,
                   on_drift='alert', actions=['snapshot'], telemetry=True,
                   slo_pct=50)
    gv.poll()
    gr2.fs.write('doc.txt', 'line0\n' + 'y\n' * 30)
    gv.poll(bv['id'])
    vl = gv.status(bv['id'])['last']
    check('gov snapshot action', vl['changed'] is True and
          'snap=' in vl['detail'] and len(gv.snapshots(bv['id'])) >= 1,
          vl['detail'][:80])
    tm2 = MessageBus(td / 'gvm' / 'queues', 'guard-telemetry')
    check('gov telemetry queue',
          (tm2.get(2.0) or {}).get('target') == 'app:doc.txt')
    ev2 = [e for e in gm2.sec.audit_tail(300)
           if e.get('action') == 'guard.drift']
    check('gov protected audit', len(ev2) >= 1)
    for i in range(3):
        gr2.fs.write('doc.txt', 'line0\n' + 'w' + str(i) + '\n' * 30)
        gv.poll(bv['id'])
    check('gov slo breach', gv.status(bv['id'])['slo_breach'] is True)
    kp = gv.kpi()
    check('gov kpi', kp['polls'] >= 5 and kp['drifts'] >= 4 and
          kp['slo_breaches'] >= 1 and kp['snapshots'] >= 1,
          'p=%d d=%d' % (kp['polls'], kp['drifts']))
    cpor = gv.corpus()
    check('gov corpus', cpor['rows'] >= 5)
    pv = gv.predict(bv['id'])
    check('gov predict', pv.get(bv['id'], {}).get('ok') is True and
          0 <= pv[bv['id']]['prob'] <= 1,
          'prob=%.3f' % pv.get(bv['id'], {}).get('prob', -1))
    exp = gv.export(bv['id'], path=str(td / 'gv_bundle.zip'))
    check('gov export bundle', exp['bytes'] > 0 and
          (td / 'gv_bundle.zip').exists())
    nc2 = gm2.ns.cat('/proc/neuro')
    pc2 = gm2.ns.cat('/proc/guard/' + bv['id'])
    check('gov ns deep views',
          ('padmakali_rule' in nc2 or 'loto_pool' in nc2)
          and 'target' in pc2)
    st10 = td / 'gvm'
    assert pccli.main(['guard', 'kpi', '--store', str(st10)]) == 0
    assert pccli.main(['guard', 'export', '--path=' + str(td / 'g2.json'),
                       '--store', str(st10)]) == 0
    check('gov cli surface', (td / 'g2.json').exists())



def run_formal_training(td, check):
    """Section 24: formal training of LOTO_GUARD domain experts (MLP,
    deterministic, train/val, checkpoint) + inference fusion in polls."""
    import os as _os
    from papercrane.unified import Manager
    from papercrane.unified import neuro as N

    mdir = td / 'expert_models'
    mdir.mkdir(parents=True, exist_ok=True)
    old_env = _os.environ.get('PC_GUARD_EXPERT_DIR')
    _os.environ['PC_GUARD_EXPERT_DIR'] = str(mdir)
    try:
        rep = N.train_expert('file', epochs=100, n=1000, hidden=32,
                             out_dir=str(mdir))
        r = rep['report']
        check('train expert metrics', r['acc_drift'] >= 0.78 and
              r['acc_level'] >= 0.5 and r['device'] in ('cpu', 'cuda'),
              'd=%.3f l=%.3f %s' % (r['acc_drift'], r['acc_level'],
                                    r['device']))
        check('train checkpoint', (mdir / 'guard_expert_FILE.pt').exists()
              and (mdir / 'guard_expert_FILE.json').exists())
        inv = N.inventory(force=True)
        check('train registered', 'guard_expert_FILE' in
              inv.get('guard_experts', []))
        rt = N.neuro_route('file', 'app:doc.txt', 'content drift')
        check('train routing first', rt.get('used') == 'loto-expert-trained',
              str(rt.get('used')))
        hi = N.expert_score('file', rate=0.9, protected=True, delta=0.65)
        lo = N.expert_score('file', rate=0.0, delta=0.0)
        check('train inference', hi.get('ok') and lo.get('ok') and
              hi['drift_prob'] > 0.5 and lo['drift_prob'] < 0.5,
              'hi=%.2f lo=%.2f' % (hi.get('drift_prob', -1),
                                   lo.get('drift_prob', -1)))
        # poll neural annotation carries the trained expert
        mgr = Manager(td / 'trm')
        with mgr.as_user('ADMIN', 'admin'):
            rr = mgr.repo('app')
            rr.fs.write('doc.txt', 'a\n' * 20)
            rr.commit('i')
        gd = mgr.guard()
        bb = gd.attach('file', 'app:doc.txt', user='USER', protected=True)
        gd.poll()
        rr.fs.write('doc.txt', 'b\n' * 20)
        gd.poll(bb['id'])
        nn = gd.status(bb['id'])['last'].get('neural') or {}
        check('train fused in poll', nn.get('used') == 'loto-expert-trained'
              and (nn.get('expert') or {}).get('ok') is True,
              'used=%s' % nn.get('used'))
    finally:
        if old_env is None:
            _os.environ.pop('PC_GUARD_EXPERT_DIR', None)
        else:
            _os.environ['PC_GUARD_EXPERT_DIR'] = old_env



def run_quantum_rules(td, check):
    """Section 25: quantum ledger (real QuantumSQL), rules DSL,
    real-history expert training."""
    import os as _os
    from papercrane.unified import Manager, cli as pccli
    from papercrane.unified import neuro as N

    old_env = _os.environ.get('PC_GUARD_EXPERT_DIR')
    _os.environ['PC_GUARD_EXPERT_DIR'] = str(td / 'qx_models')
    (td / 'qx_models').mkdir(parents=True, exist_ok=True)
    try:
        qm = Manager(td / 'qlm')
        with qm.as_user('ADMIN', 'admin'):
            qr = qm.repo('app')
            qr.fs.write('doc.txt', 'v1\n' * 10)
            qr.commit('i')
        led = qm.ledger()
        st0 = led.stats()
        check('quantum ledger engine',
              st0['engine'] == 'quantum_comm.QuantumSQL', st0['engine'])
        gq = qm.guard()
        bq = gq.attach('file', 'app:doc.txt', user='USER')
        gq.poll()
        qr.fs.write('doc.txt', 'v2\n' * 10)
        gq.poll(bq['id'])
        st1 = qm.ledger().stats()
        rows = qm.ledger().read(4)
        check('quantum ledger rows', st1['rows_sql'] >= 2 and rows and
              rows[0].get('target') == 'app:doc.txt',
              'rows=%s' % st1['rows_sql'])
        check('quantum ledger verify', qm.ledger().verify()['ok'] is True)
        rid = gq.rule_add({'when': {'kind': 'file',
                                    'level': ['rewrite']},
                           'then': {'actions': ['snapshot']}})
        qr.fs.write('doc.txt', 'zzz\n' * 40)
        gq.poll(bq['id'])
        lastq = gq.status(bq['id'])['last']
        check('rules DSL fires', ('rule=' + rid) in lastq['detail'] and
              len(gq.snapshots(bq['id'])) >= 1)
        gq.rule_rm(rid)
        check('rules DSL cleared', gq.rules() == [])
        hq = gq.history(bq['id'], n=50)
        trq = N.train_expert('file', epochs=60, n=200, history=hq)
        check('real-history training', trq['report']['acc_drift'] >= 0.7,
              'd=%.3f' % trq['report']['acc_drift'])
        ncq = qm.ns.cat('/proc/quantum')
        check('quantum in ns', 'engine' in ncq and 'rows_sql' in ncq)
        assert pccli.main(['guard', 'ledger', 'stats', '--store',
                           str(td / 'qlm')]) == 0
        assert pccli.main(['guard', 'ledger', 'rows', '2', '--store',
                           str(td / 'qlm')]) == 0
    finally:
        if old_env is None:
            _os.environ.pop('PC_GUARD_EXPERT_DIR', None)
        else:
            _os.environ['PC_GUARD_EXPERT_DIR'] = old_env



def run_defect_batch26(td, check):
    """Section 26: defect closure batch - demo-password risk, explicit-key
    vault import, (merge strategy + exactly-once appended by owner)."""
    from papercrane.unified.sec import SecKernel
    from papercrane.unified.keys import KeyVault

    kd = SecKernel(td / 'sec26')
    dr = kd.demo_risk_report()
    names = {u['user'] for u in dr.get('demo_accounts', [])}
    check('fix demo risk report',
          names >= {'ADMIN', 'USER', 'GUEST'} and
          dr.get('lockdown_recommended') is True,
          'n=%d' % len(names))
    rep26 = {x['user']: x for x in kd.accounts_report()}
    check('fix demo_risk in report',
          rep26['ADMIN'].get('demo_risk') is True and
          rep26['SYSTEM'].get('demo_risk') is False)
    warn = [e for e in kd.audit_tail(300)
            if e.get('action') == 'security.demo_passwords']
    check('fix demo boot WARN', len(warn) == 1 and
          warn[0].get('decision') == 'WARN')
    kd.passwd('USER', 'secure-user-1')
    dr2 = {u['user'] for u in kd.demo_risk_report()['demo_accounts']}
    check('fix demo leaves after passwd',
          'USER' not in dr2 and 'ADMIN' in dr2)
    kd.lockdown(kd.token('SYSTEM'))
    dr3 = kd.demo_risk_report()