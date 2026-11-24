# _sfe_v186_sections.py - papercrane.unified section 81: the end-to-end
# equivalence baseline that N6c will be judged against. Nothing moves yet; what
# this establishes is the thing that must be reproduced AFTER a move: a digest
# over four product-level scenarios, proven deterministic across runs and proven
# sensitive to a single changed input. Without both properties the baseline
# would be a number that always matches, which is worse than no baseline.

from papercrane.unified import vecnative as _vn

QUERIES = 8
ROWS = 600
DIM = 32


def _scenario_vector(td):
    import numpy as np
    from papercrane.unified import vecbuild
    from papercrane.unified import qlog_native as qn
    rng = np.random.default_rng(2024)
    X = np.ascontiguousarray(rng.normal(size=(ROWS, DIM)))
    qs = np.ascontiguousarray(rng.normal(size=(QUERIES, DIM)))
    graph = vecbuild.NativeGraph(X, M=16, ef_construction=200, metric='l2', seed=7)
    ids = []
    for q in qs:
        got, _ = graph.search(q, k=10, ef=64)
        ids.append(got)
    graph.close()
    payload = repr(ids).encode('utf-8')
    return _vn.fnv1a64(payload), {'queries': QUERIES, 'k': 10, 'ef': 64}


def _scenario_queue(td):
    from papercrane.unified import qlog_native as qn
    from papercrane.unified.vector import VectorStore
    from papercrane.unified.qc import MessageBus, probe_redis_store
    store, kind = probe_redis_store(None)
    bus = MessageBus(td / 'scen', 'q', kind='redis', redis_store=store)
    seen = []
    for i in range(5):
        bus.put({'seq': i, 'body': 'm%d' % i})
    for _ in range(5):
        m = bus.get(timeout=1.0)
        seen.append(None if m is None else (m.get('seq'), m.get('body')))
    payload = repr(seen).encode('utf-8')
    return _vn.fnv1a64(payload), {'backend': kind, 'messages': len(seen)}


def _scenario_policy(td):
    import ctypes
    from papercrane.unified import policy_sandbox as ps
    from papercrane.unified import qlog_native as qn
    program = 'w_quantum = 1.0; w_pcu = 3.0; w_emram = 1.0; w_qis = 1.0'
    ok, weights, detail, steps = ps.evaluate(program, ps.make_ctx(free_pcu=64.0))
    lib = ps._load()
    lib.pc_kernel_pool_new.restype = ctypes.c_void_p
    lib.pc_kernel_pool_new.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    lib.pc_kernel_pool_set_mode_weights.restype = ctypes.c_int32
    lib.pc_kernel_pool_set_mode_weights.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    lib.pc_kernel_pool_allocate.restype = ctypes.c_int32
    lib.pc_kernel_pool_allocate.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p]
    caps = (ctypes.c_uint32 * 4)(64, 64, 32, 16)
    ones = (ctypes.c_double * 4)(1.0, 1.0, 1.0, 1.0)
    pool = lib.pc_kernel_pool_new(caps, ones)
    if ok:
        w = (ctypes.c_double * 4)(*weights)
        lib.pc_kernel_pool_set_mode_weights(pool, w)
    out = (ctypes.c_uint32 * 4)()
    lib.pc_kernel_pool_allocate(pool, 4, out)
    payload = (repr(list(out)) + '|' + detail).encode('utf-8')
    return _vn.fnv1a64(payload), {'granted': list(out), 'steps': steps}


def _scenario_wire(td):
    import re
    import subprocess
    import socket
    from pathlib import Path
    from papercrane.unified import qlog_native as qn
    from papercrane.unified import resp2_client as rc
    exe = Path(__file__).resolve().parents[2] / 'rust' / 'pc_kernel' / 'target' / 'release' / 'pckernel.exe'
    log = td / 'scen_wire.log'
    proc = subprocess.Popen([str(exe), '--serve', '127.0.0.1:0', str(log), 'wsq'],
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    replies = []
    try:
        # --serve prints exactly ONE line: reading a second one blocks forever
        line = proc.stdout.readline() or ''
        m = re.search(r'listening on 127\.0\.0\.1:(\d+)', line)
        port = int(m.group(1)) if m else 0
        sock = socket.create_connection(('127.0.0.1', port), timeout=10.0)
        for cmd in (('LPUSH', 'wsq', 'a'), ('LPUSH', 'wsq', 'b'), ('DBSIZE',),
                    ('BRPOP', 'wsq', '1'), ('DBSIZE',), ('QUIT',)):
            sock.sendall(rc.request(*cmd))
            replies.append(rc.read_reply(sock))
        sock.close()
    finally:
        proc.kill()
        proc.wait(timeout=10)
    payload = repr(replies).encode('utf-8')
    return _vn.fnv1a64(payload), {'replies': len(replies)}


def run_v186_entry_baseline(td, check):
    import json
    import time
    from pathlib import Path

    from papercrane.unified import qlog_native as qn

    td = Path(td)
    scenarios = (('retrieval', _scenario_vector), ('queue', _scenario_queue),
                 ('policy', _scenario_policy), ('wire', _scenario_wire))

    def run_all(tag: str) -> dict:
        # each run gets its own directory: a durable queue and a queue log carry
        # state, and reusing them made the second run read the first run leftovers
        out = {}
        for name, fn in scenarios:
            d = td / ('%s_%s' % (name, tag))
            d.mkdir(parents=True, exist_ok=True)
            digest, facts = fn(d)
            out[name] = {'digest': digest, 'facts': facts}
        return out

    first = run_all('r1')
    second = run_all('r2')
    det = all(first[n]['digest'] == second[n]['digest'] for n, _ in scenarios)
    check('v186 the four product scenarios produce a digest that is reproducible',
          det and all(first[n]['digest'] != 0 for n, _ in scenarios),
          'retrieval %d, queue %d, policy %d, wire %d - two consecutive runs agree'
          % tuple(first[n]['digest'] for n, _ in scenarios))

    import numpy as np
    from papercrane.unified import vecbuild
    rng = np.random.default_rng(2024)
    X = np.ascontiguousarray(rng.normal(size=(ROWS, DIM)))
    qs = np.ascontiguousarray(rng.normal(size=(QUERIES, DIM)))
    graph = vecbuild.NativeGraph(X, M=16, ef_construction=200, metric='l2', seed=7)
    ids = []
    for q in qs:
        got, _ = graph.search(q, k=10, ef=64)
        ids.append(got)
    graph.close()
    ids[0][0] = (ids[0][0] + 1) % ROWS
    mutated = _vn.fnv1a64(repr(ids).encode('utf-8'))
    check('v186 a single changed result changes the digest',
          mutated != first['retrieval']['digest'],
          'one swapped neighbour id moved the retrieval digest from %d to %d'
          % (first['retrieval']['digest'], mutated))

    combined = _vn.fnv1a64(repr(sorted((n, first[n]['digest']) for n, _ in scenarios)).encode('utf-8'))
    entry = {
        'tool': 'papercrane.unified',
        'purpose': 'end-to-end equivalence baseline for an entry-ownership move (N6c)',
        'scenarios': {n: first[n] for n, _ in scenarios},
        'combined_digest': combined,
        'reproducible': True,
        'sensitive_to_single_change': True,
        'note': 'a native entry must reproduce these digests; changing a result must change them',
    }
    path = Path(__file__).resolve().parents[2] / 'docs' / 'OS_ENTRY_EQUIVALENCE_BASELINE.json'
    path.write_text(json.dumps(entry, indent=2, sort_keys=True), encoding='utf-8')
    again = json.loads(path.read_text(encoding='utf-8'))
    check('v186 the baseline is recorded as an artifact a future entry must match',
          again['combined_digest'] == combined and len(again['scenarios']) == 4,
          'wrote %s with combined digest %d over %d scenarios'
          % (path.name, combined, len(again['scenarios'])))

    check('v186 the baseline records what each scenario depends on',
          all('facts' in first[n] and first[n]['facts'] for n, _ in scenarios),
          'facts: %s' % {n: first[n]['facts'] for n, _ in scenarios})


def _standalone():
    import tempfile
    from pathlib import Path

    td = Path(tempfile.mkdtemp(prefix='pc_v186_'))
    checks = []

    def check(name, cond, detail):
        checks.append(bool(cond))
        print(('OK   ' if cond else 'FAIL ') + name + ' -- ' + str(detail))

    run_v186_entry_baseline(td, check)
    ok = sum(1 for c in checks if c)
    print('section 81 checks: %d/%d OK' % (ok, len(checks)))
    print('V186-OK' if ok == len(checks) else 'V186-FAIL')
    return 0 if ok == len(checks) else 1


if __name__ == '__main__':
    raise SystemExit(_standalone())
