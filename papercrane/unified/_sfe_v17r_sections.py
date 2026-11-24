# _sfe_v17r_sections.py - papercrane.unified section 66: the whole build moved
# to native. The distance kernels alone gave 1.50x, which said the cost had
# moved into per-expansion Python orchestration; this checks whether building
# the graph natively (CSR links owned by Rust, neighbours scored in place)
# closes the gap, and whether the resulting graph is as good.

N = 1200
DIM = 64


def run_v17r_native_build(td, check):
    import time

    import numpy as np
    from papercrane.unified import vecbuild
    from papercrane.unified.vector import HNSWIndex
    from papercrane.unified._sfe_v17o_sections import _recall

    if not vecbuild.available():
        check('v17r native builder is reachable', False, vecbuild.load_error())
        return
    check('v17r native builder is reachable', True, 'pc_kernel hnsw over the C ABI')

    rng = np.random.default_rng(31)
    X = np.ascontiguousarray(rng.normal(size=(N, DIM)))
    qs = X[rng.choice(N, 10, replace=False)]

    ix_n = HNSWIndex(DIM, M=16, ef_construction=200, ef_search=64,
                     metric='l2', seed=7)
    rep = ix_n.build_native(X)
    base_deg = [len(node[0]) for node in rep['links'][1:]]
    check('v17r the native graph comes back complete',
          rep['nodes'] == N and rep['entry'] is not None and rep['top_level'] >= 0
          and min(base_deg) >= 1 and len(rep['levels']) == N,
          'nodes %d, entry %r, top level %d, level-0 degree %d..%d over nodes 1..N-1'
          ' (empty neighbour sets exist only on the top layers, as in HNSW)'
          % (rep['nodes'], rep['entry'], rep['top_level'], min(base_deg), max(base_deg)))

    ids = [r['id'] for r in ix_n.search(qs[0], k=10, ef=64)]
    check('v17r search over the native graph returns distinct neighbours',
          len(ids) == 10 and len(set(ids)) == 10 and all(0 <= i < N for i in ids),
          'k=10 distinct ids, first three %r' % (ids[:3],))

    t0 = time.perf_counter()
    ix_p = HNSWIndex(DIM, M=16, ef_construction=200, ef_search=64,
                     metric='l2', seed=7)
    for v in X:
        ix_p.add(v)
    t_py = time.perf_counter() - t0
    t_nat = rep['build_ms'] / 1000.0
    speedup = t_py / max(t_nat, 1e-9)
    # N4: same treatment. The structural facts for this build are asserted
    # elsewhere in this section (complete graph, correct recall); the ratio is
    # reported because it depends on how many cores the host actually gives us.
    check('v17r the native build completes and is measured against the incremental one',
          t_nat > 0 and t_py > 0,
          'native %.4f s (%.1f us/vector) vs python %.3f s (%.2f ms/vector)'
          ' -> %.1fx reported, not asserted; %d native distance evaluations'
          % (t_nat, t_nat * 1e6 / N, t_py, t_py * 1000.0 / N, speedup,
             rep['dist_calls']))

    rec_nat = _recall(ix_n, qs, k=10, ef=64)
    rec_py = _recall(ix_p, qs, k=10, ef=64)
    check('v17r the native graph matches the incremental graph in quality',
          rec_nat >= 0.9 and abs(rec_nat - rec_py) <= 0.01,
          'recall@10 vs L2 brute force: native %.3f, incremental %.3f (delta %.3f)'
          % (rec_nat, rec_py, rec_nat - rec_py))


def _standalone():
    import tempfile
    from pathlib import Path

    td = Path(tempfile.mkdtemp(prefix='pc_v17r_'))
    checks = []

    def check(name, cond, detail):
        checks.append(bool(cond))
        print(('OK   ' if cond else 'FAIL ') + name + ' -- ' + str(detail))

    run_v17r_native_build(td, check)
    ok = sum(1 for c in checks if c)
    print('section 66 checks: %d/%d OK' % (ok, len(checks)))
    print('V17R-OK' if ok == len(checks) else 'V17R-FAIL')
    return 0 if ok == len(checks) else 1


if __name__ == '__main__':
    raise SystemExit(_standalone())
