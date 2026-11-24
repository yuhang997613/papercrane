# _sfe_v17o_sections.py - papercrane.unified section 63: the native vector
# store (pc_kernel vstore) driving a real HNSW index.
#
# Deliberately short so it can be verified in seconds. The decisive check is a
# differential one: the SAME graph is served twice, once from the Python memmap
# store and once from native memory, and the results must be identical - so any
# difference could only come from where the bytes live.

N_ROWS = 800
DIM = 16
CAP = N_ROWS + 400


def _dataset():
    import numpy as np
    return np.random.default_rng(11).normal(size=(N_ROWS, DIM)).astype(np.float64)


def _ids(rows):
    out = []
    for r in rows:
        if isinstance(r, dict):
            out.append(r.get('id'))
        elif isinstance(r, (tuple, list)) and len(r) > 1:
            out.append(r[1])
        else:
            out.append(r)
    return out


def _scores(rows):
    out = []
    for r in rows:
        if isinstance(r, dict):
            out.append(r.get('score'))
        elif isinstance(r, (tuple, list)):
            out.append(r[0])
        else:
            out.append(r)
    return out


def _recall(idx, queries, k=10, ef=64):
    hit = 0
    for q in queries:
        hit += len(set(_ids(idx.search(q, k=k, ef=ef))) & set(_ids(idx.brute_force(q, k=k))))
    return hit / float(len(queries) * k)


def _attach_python_memmap(idx, mat, path, n, dim):
    """Give an index the store the project used until now: a numpy memmap whose
    length is the row count, which is exactly why it must be rebuilt to grow."""
    import numpy as np
    mm = np.lib.format.open_memmap(str(path), mode='w+', dtype=np.float64, shape=(n, dim))
    mm[:] = mat
    idx._mmap_path = str(path)
    idx._mmap = mm
    idx.vectors = [mm[i] for i in range(n)]
    idx._mat = None
    return mm


def _clone_with_storage(source, vectors, mmap_view):
    """Same index, same graph, different storage. The graph is shared on
    purpose: then a result difference can only come from the bytes."""
    from papercrane.unified.vector import HNSWIndex
    idx = HNSWIndex(source.dim, M=source.M, ef_construction=source.ef_construction,
                    ef_search=source.ef_search, metric=source.metric, seed=7)
    idx.vectors = vectors
    idx.keys = list(source.keys)
    idx.metas = list(source.metas)
    idx.levels = list(source.levels)
    idx.links = source.links
    idx.entry = source.entry
    idx.top_level = source.top_level
    idx._key2id = dict(source._key2id)
    idx._mmap = mmap_view
    idx._mat = None
    return idx


def run_v17o_native_store(td, check):
    import time
    from pathlib import Path
    import numpy as np
    from papercrane.unified import vecnative
    from papercrane.unified.vector import HNSWIndex

    td = Path(td)
    if not vecnative.available():
        check('v17o native vector store is reachable over the C ABI', False, vecnative.load_error())
        return
    check('v17o native vector store is reachable over the C ABI', True,
          'pc_kernel vstore loaded from the built crate (file-backed, header-prefixed)')

    mat = _dataset()
    path = str(td / 'native_vectors.bin')
    blk = vecnative.NativeVectorBlock(path, DIM, CAP)
    base0 = blk.base_ptr()
    starts = [blk.append_many(mat[:300]), blk.append_many(mat[300:600]), blk.append_many(mat[600:])]
    check('v17o native store commits rows at stable indices',
          starts == [0, 300, 600] and blk.rows == N_ROWS,
          'chunk starts %r, rows %d of capacity %d' % (starts, blk.rows, CAP))

    events = blk.map_events()
    stable = blk.base_ptr() == base0
    check('v17o native growth remaps zero times and never moves the data pointer',
          events == 1 and stable,
          'map events %d across %d appended rows, data pointer stable = %s' % (events, N_ROWS, stable))

    gidx = HNSWIndex(DIM, M=8, ef_construction=80, ef_search=64, metric='l2', seed=7)
    _attach_python_memmap(gidx, mat, td / 'grow_python.npy', N_ROWS, DIM)
    grow_ms = []
    for _ in range(3):
        t0 = time.perf_counter()
        gidx._grow_mmap()
        grow_ms.append((time.perf_counter() - t0) * 1000.0)
    check('v17o the replaced mechanism is measured, not assumed',
          sum(grow_ms) > 0.0 and events == 1,
          'python _grow_mmap %.2f / %.2f / %.2f ms per event at %d rows; native map events for the same %d rows = %d'
          % (grow_ms[0], grow_ms[1], grow_ms[2], N_ROWS, N_ROWS, events))
    del gidx

    hash_native = blk.hash_native()
    hash_python = vecnative.fnv1a64(mat.astype('<f8').tobytes())
    blk.flush()
    blk.close()
    blk2 = vecnative.NativeVectorBlock(path, DIM, CAP)
    check('v17o committed rows survive reopen and both implementations hash the same bytes',
          blk2.rows == N_ROWS and hash_native == hash_python == blk2.hash_native(),
          'reopened rows %d of capacity %d (the count comes from the file header, not the file size), native %#x == python %#x'
          % (blk2.rows, CAP, hash_native, hash_python))

    idx = HNSWIndex(DIM, M=8, ef_construction=80, ef_search=64, metric='l2', seed=7)
    for v in mat:
        idx.add(v)
    _attach_python_memmap(idx, mat, td / 'vectors_python.npy', N_ROWS, DIM)
    idx_nat = _clone_with_storage(idx, [blk2.row(i) for i in range(N_ROWS)], blk2.matrix())

    qs = np.random.default_rng(101).normal(size=(20, DIM))
    differing = 0
    slots = 0
    for q in qs:
        a = idx.search(q, k=10, ef=64)
        b = idx_nat.search(q, k=10, ef=64)
        slots += len(_ids(a))
        same_ids = _ids(a) == _ids(b)
        same_scores = [repr(x) for x in _scores(a)] == [repr(x) for x in _scores(b)]
        if not (same_ids and same_scores):
            differing += 1
    check('v17o search results are identical over native and Python storage',
          differing == 0 and slots == 200,
          '%d queries x k=10 = %d result slots, %d queries differed in ids or scores' % (len(qs), slots, differing))

    r_py = _recall(idx, qs, k=10, ef=64)
    r_nat = _recall(idx_nat, qs, k=10, ef=64)
    check('v17o recall against brute force is unchanged by the storage swap',
          r_nat == r_py,
          'recall@10 vs brute force: python storage %.3f, native storage %.3f' % (r_py, r_nat))

    refused = False
    try:
        blk2.append_many(mat[:CAP - N_ROWS + 1])
    except BufferError:
        refused = True
    check('v17o the native store refuses past its reservation instead of migrating',
          refused and blk2.rows == N_ROWS and blk2.map_events() == 1,
          'oversized append raised BufferError, rows still %d, map events %d' % (blk2.rows, blk2.map_events()))
    blk2.close()


def _standalone():
    import tempfile
    from pathlib import Path

    td = Path(tempfile.mkdtemp(prefix='pc_v17o_'))
    checks = []

    def check(name, cond, detail):
        checks.append(bool(cond))
        print(('OK   ' if cond else 'FAIL ') + name + ' -- ' + str(detail))

    run_v17o_native_store(td, check)
    ok = sum(1 for c in checks if c)
    print('section 63 checks: %d/%d OK' % (ok, len(checks)))
    print('V17O-OK' if ok == len(checks) else 'V17O-FAIL')
    return 0 if ok == len(checks) else 1


if __name__ == '__main__':
    raise SystemExit(_standalone())
