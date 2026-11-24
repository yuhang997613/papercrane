# _sfe_v17p_sections.py - papercrane.unified section 64: the production vector
# backend switch. Section 63 proved the native store is equivalent; this proves
# the index actually uses it by default, that appends inside the reservation
# never remap, that crossing the reservation is ONE explicit counted migration
# that preserves every byte, and that the Python store is still a rollback.

N0 = 400
NADD = 300
DIM = 16


def run_v17p_vector_backend(td, check):
    import json
    import os
    from pathlib import Path

    import numpy as np
    from papercrane.unified import vector as vecmod
    from papercrane.unified.vector import HNSWIndex
    from papercrane.unified._sfe_v17o_sections import _recall

    td = Path(td)
    rng = np.random.default_rng(5)
    X = rng.normal(size=(N0 + NADD, DIM))

    os.environ.pop('PC_VECTOR_STORE', None)
    default_backend = vecmod._store_backend()
    os.environ['PC_VECTOR_STORE'] = 'native'
    backend = vecmod._store_backend()
    check('v17p the native backend is the default and is honoured',
          backend == 'native' and default_backend == 'native',
          'unset -> %r, explicitly set -> %r (the earlier regression was the missing'
          ' read-only mode in the native store, now a real read-only mapping)'
          % (default_backend, backend))

    ix = HNSWIndex(DIM, M=8, ef_construction=80, ef_search=64, metric='l2', seed=7)
    for v in X[:N0]:
        ix.add(v)
    d = td / 'col_native'
    ix.save(d, mmap=True)
    graph = json.loads((d / 'graph.json').read_text(encoding='utf-8'))
    cap0 = int(graph.get('capacity_rows') or 0)
    check('v17p an mmap index is persisted as a native store',
          (d / 'vectors.bin').is_file() and not (d / 'vectors.npy').exists()
          and graph.get('storage') == 'native' and cap0 > N0,
          'vectors.bin present, vectors.npy absent, storage=%r, reserved %d rows for %d rows'
          % (graph.get('storage'), cap0, N0))

    ix2 = HNSWIndex.load(d, writable=True)
    check('v17p loading a native store reattaches the native block',
          ix2._native is not None and ix2.writable() and len(ix2.vectors) == N0,
          'native block rows %d, writable=%s, vectors=%d'
          % (ix2._native.rows if ix2._native else -1, ix2.writable(), len(ix2.vectors)))

    base0 = ix2._native.base_ptr()
    inside = min(200, cap0 - N0)
    for v in X[N0:N0 + inside]:
        ix2.append(v)
    check('v17p appends inside the reservation never remap and never copy',
          ix2._native.rows == N0 + inside and ix2._migrations == 0
          and ix2._native.map_events() == 1 and ix2._native.base_ptr() == base0,
          '%d appends inside a %d-row reservation: migrations %d, map events %d, '
          'data pointer stable=%s' % (inside, cap0, ix2._migrations,
                                      ix2._native.map_events(), ix2._native.base_ptr() == base0))

    for v in X[N0 + inside:]:
        ix2.append(v)
    rows = ix2._native.rows
    expect = N0 + NADD
    intact = bool(np.array_equal(ix2._native.matrix(), X[:expect]))
    check('v17p crossing the reservation is one explicit migration that preserves every byte',
          rows == expect and ix2._migrations == 1 and intact,
          'rows %d after crossing, migrations %d (the numpy path remapped silently and '
          'uncounted here), every row byte-identical = %s' % (rows, ix2._migrations, intact))

    graph2 = json.loads((d / 'graph.json').read_text(encoding='utf-8'))
    check('v17p the storage descriptor survives appends',
          graph2.get('storage') == 'native' and int(graph2.get('capacity_rows') or 0) >= rows,
          'graph.json after %d appends: storage=%r capacity_rows=%r (the numpy path '
          'rewrote it as array here)' % (NADD, graph2.get('storage'), graph2.get('capacity_rows')))

    ix3 = ix2.reload()
    check('v17p reload reopens the store from disk with every row',
          ix3._native is not None and ix3._native.rows == expect
          and bool(np.array_equal(ix3._native.matrix(), X[:expect])),
          'reloaded %d rows from vectors.bin, bytes identical'
          % (ix3._native.rows if ix3._native else -1))

    qs = rng.normal(size=(10, DIM))
    rec = _recall(ix3, qs, k=10, ef=64)
    check('v17p recall survives the backend switch', rec >= 0.9,
          'recall@10 vs brute force %.3f over %d rows on the native backend' % (rec, expect))

    os.environ['PC_VECTOR_STORE'] = 'python'
    try:
        rolled = vecmod._store_backend()
        d2 = td / 'col_python'
        ix4 = HNSWIndex(DIM, M=8, ef_construction=80, ef_search=64, metric='l2', seed=7)
        for v in X[:N0]:
            ix4.add(v)
        ix4.save(d2, mmap=True)
        g4 = json.loads((d2 / 'graph.json').read_text(encoding='utf-8'))
        ix5 = HNSWIndex.load(d2, writable=True)
        for v in X[N0:]:
            ix5.append(v)
        g5 = json.loads((d2 / 'graph.json').read_text(encoding='utf-8'))
        check('v17p the Python store remains a working rollback',
              rolled == 'python' and g4.get('storage') == 'mmap'
              and (d2 / 'vectors.npy').exists() and ix5._native is None
              and len(ix5.vectors) == expect and g5.get('storage') == 'mmap',
              'PC_VECTOR_STORE=python -> %r, storage %r -> %r, vectors.npy present, '
              '%d rows after %d appends on the numpy memmap path'
              % (rolled, g4.get('storage'), g5.get('storage'), len(ix5.vectors), NADD))
    finally:
        os.environ.pop('PC_VECTOR_STORE', None)


def _standalone():
    import tempfile
    from pathlib import Path

    td = Path(tempfile.mkdtemp(prefix='pc_v17p_'))
    checks = []

    def check(name, cond, detail):
        checks.append(bool(cond))
        print(('OK   ' if cond else 'FAIL ') + name + ' -- ' + str(detail))

    run_v17p_vector_backend(td, check)
    ok = sum(1 for c in checks if c)
    print('section 64 checks: %d/%d OK' % (ok, len(checks)))
    print('V17P-OK' if ok == len(checks) else 'V17P-FAIL')
    return 0 if ok == len(checks) else 1


if __name__ == '__main__':
    raise SystemExit(_standalone())
