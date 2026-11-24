# _sfe_v17s_sections.py - papercrane.unified section 67: the bulk build becomes
# the default route through the public store API. Section 66 proved the native
# builder is 38x faster and equally good on one index; this checks that the
# same result reaches the collection API, survives a save/load round trip, and
# can be switched back with one environment variable.

N = 1200
DIM = 64


def _items(rng, n, dim):
    import numpy as np
    X = np.ascontiguousarray(rng.normal(size=(n, dim)))
    return [('k%d' % i, X[i], {'i': i}) for i in range(n)], X


def run_v17s_bulk_build(td, check):
    import os
    from pathlib import Path

    import numpy as np
    from papercrane.unified.vector import VectorStore
    from papercrane.unified._sfe_v17o_sections import _recall

    td = Path(td)
    rng = np.random.default_rng(41)
    items, X = _items(rng, N, DIM)
    qs = X[rng.choice(N, 10, replace=False)]

    os.environ.pop('PC_VECTOR_BUILD', None)
    store = VectorStore(td)
    rep = store.build('bulk', items, M=16, ef_construction=200,
                      ef_search=64, metric='l2')
    ix = store.get('bulk')
    keys_ok = all(ix.contains('k%d' % i) for i in (0, 7, N - 1))
    check('v17s the collection API builds in bulk by default',
          rep['route'] == 'native' and rep['vectors'] == N and keys_ok
          and len(ix.vectors) == N,
          'route %r, %d vectors, %.3f s, keys mapped %s'
          % (rep['route'], rep['vectors'], rep['elapsed_s'], keys_ok))

    os.environ['PC_VECTOR_BUILD'] = 'incremental'
    try:
        rep2 = store.build('incr', items, M=16, ef_construction=200,
                           ef_search=64, metric='l2')
    finally:
        os.environ.pop('PC_VECTOR_BUILD', None)
    ix2 = store.get('incr')
    t_bulk = rep['elapsed_s']
    t_incr = rep2['elapsed_s']
    check('v17s the bulk route is faster than the incremental route',
          rep2['route'] == 'incremental' and t_bulk <= t_incr * 1.05,
          'bulk %.3f s (%s) vs incremental %.3f s (%s) -> %.1fx'
          % (t_bulk, rep['route'], t_incr, rep2['route'], t_incr / max(t_bulk, 1e-9)))

    rec_bulk = _recall(ix, qs, k=10, ef=64)
    rec_incr = _recall(ix2, qs, k=10, ef=64)
    check('v17s the two routes agree in quality',
          rec_bulk >= 0.9 and abs(rec_bulk - rec_incr) <= 0.01,
          'recall@10 vs L2 brute force: bulk %.3f, incremental %.3f (delta %.3f)'
          % (rec_bulk, rec_incr, rec_bulk - rec_incr))

    fresh = VectorStore(td)
    ix3 = fresh.get('bulk')
    same = True
    for q in qs[:5]:
        a = [r['id'] for r in ix.search(q, k=10, ef=64)]
        b = [r['id'] for r in ix3.search(q, k=10, ef=64)]
        if a != b:
            same = False
    check('v17s a reloaded collection returns identical neighbours',
          same and len(ix3.vectors) == N,
          'reloaded %d vectors from disk; 5 queries returned identical id lists = %s'
          % (len(ix3.vectors), same))

    check('v17s the route can be pinned back to incremental',
          rep2['route'] == 'incremental' and len(ix2.vectors) == N
          and all(ix2.contains('k%d' % i) for i in (0, N - 1)),
          'PC_VECTOR_BUILD=incremental -> route %r with %d vectors and keys mapped'
          % (rep2['route'], len(ix2.vectors)))


def _standalone():
    import tempfile
    from pathlib import Path

    td = Path(tempfile.mkdtemp(prefix='pc_v17s_'))
    checks = []

    def check(name, cond, detail):
        checks.append(bool(cond))
        print(('OK   ' if cond else 'FAIL ') + name + ' -- ' + str(detail))

    run_v17s_bulk_build(td, check)
    ok = sum(1 for c in checks if c)
    print('section 67 checks: %d/%d OK' % (ok, len(checks)))
    print('V17S-OK' if ok == len(checks) else 'V17S-FAIL')
    return 0 if ok == len(checks) else 1


if __name__ == '__main__':
    raise SystemExit(_standalone())
