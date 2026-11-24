# _sfe_v183_sections.py overrides nothing; this is section 79: N5, the search
# control loop in the kernel. The criterion is equivalence on a shared graph:
# the kernel path and the Python path are run over the SAME graph (the builder
# is deterministic, same seed) and their answers are compared, then both are
# judged against brute force under metric-consistent ground truth.

N = 1200
DIM = 64
NPASS = 4


def _dataset(seed=13):
    import numpy as np
    return np.ascontiguousarray(np.random.default_rng(seed).normal(size=(N, DIM)))


def run_v183_native_search(td, check):
    import time

    import numpy as np
    from papercrane.unified import vecbuild
    from papercrane.unified.vector import HNSWIndex
    from papercrane.unified._sfe_v17o_sections import _recall

    if not vecbuild.available():
        check('v183 native graph is reachable', False, vecbuild.load_error())
        return
    X = _dataset()
    graph = vecbuild.NativeGraph(X, M=16, ef_construction=200, metric='l2', seed=7)
    check('v183 the kernel builds and holds a queryable graph',
          graph.dim == DIM and graph.build_ms > 0,
          'dim %d, %d rows, built in %.1f ms, queried through the kernel handle'
          % (graph.dim, len(X), graph.build_ms))

    ix = HNSWIndex(DIM, M=16, ef_construction=200, ef_search=64, metric='l2', seed=7)
    ix.build_native(X)
    qs = X[:20] + 0.01 * np.random.default_rng(99).normal(size=(20, DIM))
    same_ids = 0
    worst = 0.0
    for q in qs:
        ids_n, dists_n = graph.search(q, k=10, ef=64)
        py = ix.search(q, k=10, ef=64)
        ids_p = [r['id'] for r in py]
        scores_p = [r['score'] for r in py]
        if ids_n == ids_p:
            same_ids += 1
        if len(dists_n) == len(scores_p):
            worst = max(worst, float(np.max(np.abs(np.asarray(dists_n) - np.asarray(scores_p)))))
    # 1e-6, not 1e-9: the Python path reports its score rounded to six decimals,
    # so a difference at the rounding boundary is expected and is not a
    # disagreement. The ids are the answer and they must match exactly.
    check('v183 the kernel query path agrees with the Python one on the same graph',
          same_ids == len(qs) and worst < 1e-6,
          '%d/%d queries returned identical id lists; worst distance difference %.2e'
          ' (the Python path rounds its score to six decimals)'
          % (same_ids, len(qs), worst))

    rec_n = 0.0
    rec_p = 0.0
    for q in qs[:10]:
        want = {r['id'] for r in ix.brute_force(q, k=10)}
        ids_n, _ = graph.search(q, k=10, ef=64)
        ids_p = [r['id'] for r in ix.search(q, k=10, ef=64)]
        rec_n += len(want & set(ids_n)) / 10.0
        rec_p += len(want & set(ids_p)) / 10.0
    rec_n /= 10.0
    rec_p /= 10.0
    check('v183 recall against metric-consistent ground truth matches the Python path',
          rec_n >= 0.9 and abs(rec_n - rec_p) <= 0.01,
          'recall@10 vs L2 brute force: kernel path %.3f, Python path %.3f (delta %.3f)'
          % (rec_n, rec_p, rec_n - rec_p))

    def p50(fn):
        took = []
        for i in range(200):
            q = qs[i % len(qs)]
            t0 = time.perf_counter()
            fn(q)
            took.append((time.perf_counter() - t0) * 1000.0)
        took.sort()
        return took[len(took) // 2]

    seed_ms = p50(lambda q: graph.search(q, k=10, ef=64))
    py_ms = p50(lambda q: ix.search(q, k=10, ef=64))
    check('v183 the kernel query latency is measured and reported',
          seed_ms > 0 and py_ms > 0,
          'p50 %.3f ms in the kernel vs %.3f ms through the Python control loop'
          ' (%.1fx) - reported, not asserted: the comparison is not like for like'
          % (seed_ms, py_ms, py_ms / max(seed_ms, 1e-9)))

    small = vecbuild.NativeGraph(X[:3], M=4, ef_construction=8, metric='l2', seed=7)
    ids_small, _ = small.search(X[0], k=10, ef=32)
    check('v183 asking for more neighbours than exist returns what exists',
          0 < len(ids_small) <= 3,
          'a 3-row graph answered a k=10 query with %d results' % len(ids_small))
    small.close()
    graph.close()


def _standalone():
    import tempfile
    from pathlib import Path

    td = Path(tempfile.mkdtemp(prefix='pc_v183s_'))
    checks = []

    def check(name, cond, detail):
        checks.append(bool(cond))
        print(('OK   ' if cond else 'FAIL ') + name + ' -- ' + str(detail))

    run_v183_native_search(td, check)
    ok = sum(1 for c in checks if c)
    print('section 79 checks: %d/%d OK' % (ok, len(checks)))
    print('V183S-OK' if ok == len(checks) else 'V183S-FAIL')
    return 0 if ok == len(checks) else 1


if __name__ == '__main__':
    raise SystemExit(_standalone())
