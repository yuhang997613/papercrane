# _sfe_recent_runner.py - run the recently added sections together.
#
# The full suite is a long chain, so this runs only the sections added by the
# native-kernel work, through the same check contract and the same shared
# temporary directory the suite uses. It answers two questions cheaply: are the
# hooks wired, and do the sections coexist (no hidden state between them)?
from __future__ import annotations

SECTIONS = [
    ('_sfe_v17o_sections', 'run_v17o_native_store'),
    ('_sfe_v17p_sections', 'run_v17p_vector_backend'),
    ('_sfe_v17q_sections', 'run_v17q_native_kernels'),
    ('_sfe_v17r_sections', 'run_v17r_native_build'),
    ('_sfe_v17s_sections', 'run_v17s_bulk_build'),
    ('_sfe_v17t_sections', 'run_v17t_native_queue'),
    ('_sfe_v17u_sections', 'run_v17u_policy_sandbox'),
    ('_sfe_v17v_sections', 'run_v17v_resp2'),
    ('_sfe_v17w_sections', 'run_v17w_policy_traceability'),
    ('_sfe_v17x_sections', 'run_v17x_native_scheduling'),
    ('_sfe_v17y_sections', 'run_v17y_model_allocation'),
    ('_sfe_v17z_sections', 'run_v17z_qc_native_queue'),
    ('_sfe_v180_sections', 'run_v180_python_free'),
    ('_sfe_v181_sections', 'run_v181_native_service'),
    ('_sfe_v182_sections', 'run_v182_boot_and_isolation'),
    ('_sfe_v183_sections', 'run_v183_cpu_partitioning'),
    ('_sfe_v184_sections', 'run_v183_native_search'),
    ('_sfe_v185_sections', 'run_v185_service_supervision'),
    ('_sfe_v186_sections', 'run_v186_entry_baseline'),
    ('_sfe_v187_sections', 'run_v187_entry_ownership'),
    ('_sfe_v188_sections', 'run_v188_two_tier'),
    ('_sfe_v189_sections', 'run_v189_product_entry'),
    ('_sfe_v190_sections', 'run_v190_ledger_recovery'),
    ('_sfe_v191_sections', 'run_v191_global_flow'),
    ('_sfe_v192_sections', 'run_v192_app_inventory'),
    ('_sfe_v193_sections', 'run_v193_atomic_state'),
]


def main():
    import importlib
    import inspect
    import tempfile
    import time
    from pathlib import Path

    td = Path(tempfile.mkdtemp(prefix='pc_recent_'))
    results = []
    total = 0
    passed = 0
    t_all = time.perf_counter()
    for mod_name, fn_name in SECTIONS:
        mod = importlib.import_module('papercrane.unified.' + mod_name)
        fn = getattr(mod, fn_name, None)
        if fn is None:
            print('MISSING %s.%s' % (mod_name, fn_name))
            results.append((mod_name, 0, 0))
            continue
        arity = len([p for p in inspect.signature(fn).parameters.values()
                     if p.kind in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD)])
        local = []
        fails = []

        def check(name, cond, detail, _local=local, _fails=fails):
            _local.append(bool(cond))
            # a count without the failing check name and its detail is how a
            # real failure stayed invisible in this runner for a whole round
            if not cond:
                _fails.append((name, detail))

        t0 = time.perf_counter()
        try:
            fn(td, check)
        except Exception as exc:
            print('ERROR %s: %s: %s' % (mod_name, type(exc).__name__, str(exc)[:120]))
        dt = time.perf_counter() - t0
        ok = sum(1 for c in local if c)
        total += len(local)
        passed += ok
        results.append((mod_name, ok, len(local)))
        print('%-22s %2d/%-2d in %5.1fs  arity=%d' % (mod_name, ok, len(local), dt, arity))
        for fname, fdetail in fails:
            print('   FAIL %s\n        %s' % (fname, str(fdetail)[:400]))
    print('total: %d/%d checks over %d sections in %.1fs'
          % (passed, total, len(SECTIONS), time.perf_counter() - t_all))
    print('RECENT-OK' if passed == total and total > 0 else 'RECENT-FAIL')
    return 0 if passed == total and total > 0 else 1


if __name__ == '__main__':
    raise SystemExit(main())
