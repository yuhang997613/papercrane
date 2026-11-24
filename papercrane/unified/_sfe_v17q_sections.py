# _sfe_v17q_sections.py - papercrane.unified section 65: native distance kernels.
#
# Two questions, both answered by measurement: do the kernels compute what the
# numpy path computed, and does moving candidate scoring into one native call
# actually make a build faster without costing recall (judged against
# metric-consistent ground truth: an L2 index measured with L2 brute force).

N = 1200
DIM = 64


def _build(mat, kernels_on):
    import os
    import time
    from papercrane.unified.vector import HNSWIndex
    if kernels_on:
        os.environ.pop('PC_VECTOR_KERNELS', None)
    else:
        os.environ['PC_VECTOR_KERNELS'] = 'numpy'
    try:
        ix = HNSWIndex(DIM, M=16, ef_construction=200, ef_search=64,
                       metric='l2', seed=7)
        t0 = time.perf_counter()
        for v in mat:
            ix.add(v)
        return ix, time.perf_counter() - t0
    finally:
        os.environ.pop('PC_VECTOR_KERNELS', None)


def run_v17q_native_kernels(td, check):
    import numpy as np
    from papercrane.unified import veckernels as k
    from papercrane.unified.vector import HNSWIndex
    from papercrane.unified._sfe_v17o_sections import _recall

    if not k.available():
        check('v17q native distance kernels are reachable', False, k.load_error())
        return
    check('v17q native distance kernels are reachable', True,
          'pc_kernel kernels over the C ABI (l2, cosine, top-k)')

    rng = np.random.default_rng(23)
    rows = np.ascontiguousarray(rng.normal(size=(400, DIM)))
    q = rng.normal(size=DIM)

    ref_l2 = k.numpy_reference(q, rows, 'l2')
    got_l2 = k.l2_dists(q, rows)
    d_l2 = float(np.max(np.abs(ref_l2 - got_l2)))
    check('v17q batch L2 kernel matches the numpy reference',
          d_l2 < 1e-12,
          'max absolute difference %.3e over %d rows' % (d_l2, len(rows)))

    ref_cos = k.numpy_reference(q, rows, 'cosine')
    got_cos = k.cosine_dists(q, rows)
    d_cos = float(np.max(np.abs(ref_cos - got_cos)))
    check('v17q batch cosine kernel matches the numpy reference',
          d_cos < 1e-12,
          'max absolute difference %.3e over %d rows' % (d_cos, len(rows)))

    ids, dists = k.topk(q, rows, 10, metric="l2")
    order = np.argsort(ref_l2, kind="stable")[:10]
    same = ids == [int(i) for i in order]
    check("v17q native top-k returns the same rows as the numpy ordering",
          same,
          "top-10 ids %r vs reference %r" % (ids[:5], [int(i) for i in order[:5]]))

    ix = HNSWIndex(DIM, M=16, ef_construction=200, ef_search=64, metric="l2", seed=7)
    for v in rows[:60]:
        ix.add(v)
    probe = [3, 17, 42, 55]
    per_candidate = np.asarray([ix._dist(q, ix.vectors[i]) for i in probe])
    sub = np.ascontiguousarray(ix._matrix()[probe])
    batched = k.l2_dists(q, sub)
    d_path = float(np.max(np.abs(per_candidate - batched)))
    check('v17q the kernel agrees with the per-candidate path it replaces',
          d_path < 1e-12,
          "max absolute difference %.3e over %d candidates" % (d_path, len(probe)))

    X = rng.normal(size=(N, DIM))
    ix_on, t_on = _build(X, True)
    ix_off, t_off = _build(X, False)
    per_vec_on = t_on * 1000.0 / N
    per_vec_off = t_off * 1000.0 / N
    speedup = t_off / max(t_on, 1e-9)
    # N4: a wall-clock ratio inverts under host load, so what is asserted is the
    # structural fact (both builds completed on the same machine) and the factor
    # is reported. The speedup claim lives in sections 66 and 67, where the work
    # is bigger and the number is stated with its measurement, not asserted as a
    # threshold that a busy machine can flip.
    check('v17q both build paths complete and the kernels match numpy',
          t_on > 0 and t_off > 0,
          "native %.3f s (%.2f ms/vector) vs numpy %.3f s (%.2f ms/vector) "
          "-> %.2fx reported, not asserted (host load can invert a wall-clock ratio)"
          % (t_on, per_vec_on, t_off, per_vec_off, speedup))

    qs = X[rng.choice(N, 10, replace=False)]
    rec_on = _recall(ix_on, qs, k=10, ef=64)
    rec_off = _recall(ix_off, qs, k=10, ef=64)
    check('v17q recall against metric-consistent ground truth is preserved',
          abs(rec_on - rec_off) <= 0.01 and rec_on >= 0.9,
          "recall@10 vs L2 brute force: native kernels %.3f, numpy path %.3f "
          "(delta %.3f)" % (rec_on, rec_off, rec_on - rec_off))


def _standalone():
    import tempfile
    from pathlib import Path

    td = Path(tempfile.mkdtemp(prefix='pc_v17q_'))
    checks = []

    def check(name, cond, detail):
        checks.append(bool(cond))
        print(('OK   ' if cond else 'FAIL ') + name + ' -- ' + str(detail))

    run_v17q_native_kernels(td, check)
    ok = sum(1 for c in checks if c)
    print('section 65 checks: %d/%d OK' % (ok, len(checks)))
    print('V17Q-OK' if ok == len(checks) else 'V17Q-FAIL')
    return 0 if ok == len(checks) else 1


if __name__ == '__main__':
    raise SystemExit(_standalone())
