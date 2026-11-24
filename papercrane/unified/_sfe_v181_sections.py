# _sfe_v181_sections.py - papercrane.unified section 76: the native execution service.
# Python keeps hosting and supervising, the application and kernel APIs are untouched,
# and the work runs in the binary against the kernel own virtual memory and thread pool.

ROWS = 1200
DIM = 512
PASSES = 64


def run_v181_native_service(td, check):
    import time
    from pathlib import Path

    import numpy as np
    from papercrane.unified.native_service import NativeExecutionService

    td = Path(td)
    rng = np.random.default_rng(77)
    X = np.ascontiguousarray(rng.normal(size=(ROWS, DIM)))

    path = td / 'svc.bin'
    svc = NativeExecutionService(path, DIM, ROWS * 2, workers=1, passes=1)
    ptr0 = svc.data_ptr()
    start = svc.submit(X[: ROWS // 2])
    svc.submit(X[ROWS // 2:])
    ok = svc.wait(120000)
    ptr1 = svc.data_ptr()
    identical = bool(np.array_equal(svc.rows_view(), X))
    detail = ('data pointer %#x stable across %d submitted rows; the native view over kernel memory equals the input byte for byte = %s' % (ptr0, ROWS, identical))
    check('v181 the working set is kernel virtual memory, not a Python object',
          ok and start == 0 and ptr0 == ptr1 and identical, detail)

    got = svc.results()
    ref = (X ** 2).sum(axis=1)
    rel = float(np.max(np.abs(got - ref) / np.maximum(np.abs(ref), 1e-12)))
    check('v181 the results agree with an independent numpy computation',
          rel < 1e-12,
          'max relative difference %.3e over %d rows' % (rel, ROWS))
    svc.close()

    serial = NativeExecutionService(td / 'svc_s1.bin', DIM, ROWS * 2, workers=1, passes=PASSES)
    t0 = time.perf_counter()
    serial.submit(X)
    serial.wait(120000)
    t_serial = time.perf_counter() - t0
    serial.close()

    pool_path = td / 'svc_s4.bin'
    pool = NativeExecutionService(pool_path, DIM, ROWS * 2, workers=4, passes=PASSES)
    t0 = time.perf_counter()
    pool.submit(X)
    pool.wait(120000)
    t_pool = time.perf_counter() - t0
    st_pool = pool.stats()
    ref_heavy = (X ** 2).sum(axis=1) * PASSES
    rel_heavy = float(np.max(np.abs(pool.results() - ref_heavy) / np.maximum(np.abs(ref_heavy), 1e-12)))
    speedup = t_serial / max(t_pool, 1e-9)
    detail2 = ('peak workers %d, %d items x %d passes: %.3f s pooled vs %.3f s single-worker, speedup %.2fx, results still correct (%.1e)' % (st_pool['peak_workers'], ROWS, PASSES, t_pool, t_serial, speedup, rel_heavy))
    # N4: the pool growing is structural evidence; the speedup ratio depends on
    # how many cores the host actually gives us and is reported, not asserted.
    check('v181 the work runs on the kernel thread pool, not one thread',
          st_pool['completed'] == ROWS and st_pool['peak_workers'] > 1
          and rel_heavy < 1e-12, detail2)
    pool.flush()
    pool.close()

    python_rows = 50
    t0 = time.perf_counter()
    for row in X[:python_rows]:
        acc = 0.0
        for _ in range(PASSES):
            for v in row:
                acc += v * v
    t_python = time.perf_counter() - t0
    per_row_python = t_python / python_rows
    per_row_native = t_serial / ROWS
    check('v181 Python submits and observes rather than performing',
          per_row_native * 10.0 < per_row_python,
          'per row: %.1f us in the kernel, %.1f us in a Python loop -> %.0fx'
          % (per_row_native * 1e6, per_row_python * 1e6, per_row_python / max(per_row_native, 1e-12)))

    again = NativeExecutionService(pool_path, DIM, ROWS * 2, workers=1, passes=PASSES)
    st = again.stats()
    preserved = bool(np.array_equal(again.rows_view()[:ROWS], X))
    check('v181 what the service wrote is still there after reopening',
          st['rows'] == ROWS and preserved,
          'reopened with %d rows and the payload identical = %s' % (st['rows'], preserved))
    again.close()


def _standalone():
    import tempfile
    from pathlib import Path

    td = Path(tempfile.mkdtemp(prefix='pc_v181_'))
    checks = []

    def check(name, cond, detail):
        checks.append(bool(cond))
        print(('OK   ' if cond else 'FAIL ') + name + ' -- ' + str(detail))

    run_v181_native_service(td, check)
    ok = sum(1 for c in checks if c)
    print('section 76 checks: %d/%d OK' % (ok, len(checks)))
    print('V181-OK' if ok == len(checks) else 'V181-FAIL')
    return 0 if ok == len(checks) else 1


if __name__ == '__main__':
    raise SystemExit(_standalone())
