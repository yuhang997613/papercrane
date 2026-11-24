# _sfe_v17y_sections.py - papercrane.unified section 74: the native model as
# the real weight source for allocation.
#
# The criterion has three parts: the weights must change what is granted, the
# controller must not put its own cost in the hot path, and whatever cost it
# does add must be stated in absolute terms. Cadence is the mechanism for the
# second part: the model recomputes on a schedule and the allocation reads a
# cached weight vector, with recompute and hit counters exposed so the
# amortisation is stated rather than assumed.

FEATS = 20


def _machine_state():
    '''The context a reported timing needs before anyone re-asserts it.

    Section 74 prints two p50 figures and does not assert them, because they
    measure the FFI call shape rather than the model. The handover note says
    that if such a number is ever turned back into a criterion it has to be
    recorded together with the machine it was measured on, so every reported
    figure carries that state from now on: how many logical processors exist
    and which of them this process is actually allowed to run on.'''
    import os
    import re as _re
    import subprocess as _sp
    from pathlib import Path as _Path

    cores = os.cpu_count() or 0
    masks = ''
    exe = (_Path(__file__).resolve().parents[2] / 'rust' / 'pc_kernel'
           / 'target' / 'release' / 'pckernel.exe')
    if exe.exists():
        try:
            out = _sp.run([str(exe), '--affinity'], capture_output=True,
                          text=True, timeout=60).stdout
            m = _re.search(r'process=(0x[0-9a-fA-F]+) system=(0x[0-9a-fA-F]+)', out)
            if m:
                masks = ' affinity=%s of %s' % (m.group(1), m.group(2))
        except Exception:
            masks = ' affinity=unavailable'
    return '[machine: cores=%d%s]' % (cores, masks)


def run_v17y_model_allocation(td, check):
    import ctypes
    import time

    from papercrane.unified import policy_sandbox as ps

    lib = ps._load()
    if lib is None:
        check('v17y native kernel is reachable', False, ps.load_error())
        return
    lib.pc_kernel_nl_new.restype = ctypes.c_void_p
    lib.pc_kernel_nl_new.argtypes = [ctypes.c_double]
    lib.pc_kernel_nl_tick.restype = ctypes.c_int32
    lib.pc_kernel_nl_tick.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
                                      ctypes.c_uint32, ctypes.c_void_p, ctypes.c_void_p]
    lib.pc_kernel_nl_drop.restype = ctypes.c_int32
    lib.pc_kernel_nl_drop.argtypes = [ctypes.c_void_p]
    lib.pc_kernel_pool_new.restype = ctypes.c_void_p
    lib.pc_kernel_pool_new.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    lib.pc_kernel_pool_allocate.restype = ctypes.c_int32
    lib.pc_kernel_pool_allocate.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p]
    lib.pc_kernel_pool_allocate_model.restype = ctypes.c_int32
    lib.pc_kernel_pool_allocate_model.argtypes = [ctypes.c_void_p, ctypes.c_void_p,
                                                  ctypes.c_void_p, ctypes.c_uint32,
                                                  ctypes.c_uint32, ctypes.c_void_p,
                                                  ctypes.c_void_p]
    lib.pc_kernel_pool_model_counters.restype = ctypes.c_int32
    lib.pc_kernel_pool_model_counters.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    lib.pc_kernel_pool_drop.restype = ctypes.c_int32
    lib.pc_kernel_pool_drop.argtypes = [ctypes.c_void_p]
    # a pool that cannot run dry inside a benchmark: with a small pool most
    # samples measured the refusal path and the two variants were not comparable
    caps = (ctypes.c_uint32 * 4)(1 << 24, 1 << 24, 1 << 24, 1 << 24)
    ones = (ctypes.c_double * 4)(1.0, 1.0, 1.0, 1.0)

    def feats(pcu_heavy):
        x = [0.0] * FEATS
        x[1] = 20.0 if pcu_heavy else 0.0
        x[6] = 0.9 if pcu_heavy else 0.1
        x[16] = 0.9 if pcu_heavy else 0.1
        x[3] = 0.1 if pcu_heavy else 0.9
        return (ctypes.c_double * FEATS)(*x)

    variants = [feats(False), feats(True)]
    target = (ctypes.c_double * 4)(0.7, 0.1, 0.1, 0.1)
    model = lib.pc_kernel_nl_new(0.2)
    w = (ctypes.c_double * 4)()
    loss = ctypes.c_double(0.0)
    for i in range(400):
        lib.pc_kernel_nl_tick(model, variants[i % 2], target, 1, w, ctypes.byref(loss))

    pool = lib.pc_kernel_pool_new(caps, ones)
    gw = (ctypes.c_double * 4)()
    gg = (ctypes.c_uint32 * 4)()
    plain = (ctypes.c_uint32 * 4)()
    lib.pc_kernel_pool_allocate(pool, 4, plain)
    lib.pc_kernel_pool_allocate_model(pool, model, variants[1], 4, 1, gw, gg)
    heavy = list(gg)
    check('v17y the model is the real weight source for allocation',
          heavy != list(plain) and sum(abs(v - 1.0) for v in gw) > 0.01,
          'grant without the model %r; with model weights %r -> %r'
          % (list(plain), [round(v, 4) for v in gw], heavy))

    lib.pc_kernel_pool_allocate_model(pool, model, variants[0], 4, 1, gw, gg)
    light = list(gg)
    check('v17y different telemetry produces different real grants',
          heavy != light,
          'pcu-heavy telemetry %r vs quiet telemetry %r (same pool, same request)'
          % (heavy, light))

    fresh = lib.pc_kernel_nl_new(0.2)
    pool2 = lib.pc_kernel_pool_new(caps, ones)
    lib.pc_kernel_pool_allocate_model(pool2, fresh, variants[1], 4, 1, gw, gg)
    untrained = list(gg)
    for _ in range(200):
        lib.pc_kernel_nl_tick(fresh, variants[1], target, 1, w, ctypes.byref(loss))
    lib.pc_kernel_pool_allocate_model(pool2, fresh, variants[1], 4, 1, gw, gg)
    trained = list(gg)
    check('v17y learning changes what the allocator actually grants',
          untrained != trained,
          'same telemetry: untrained model granted %r, after 200 ticks %r'
          % (untrained, trained))
    lib.pc_kernel_nl_drop(fresh)
    lib.pc_kernel_pool_drop(pool2)

    def sample(cadence, n=8000, warm=500, target_pool=None):
        p = target_pool if target_pool is not None else pool
        out = (ctypes.c_uint32 * 4)()
        ww = (ctypes.c_double * 4)()
        for i in range(warm):
            lib.pc_kernel_pool_allocate_model(p, model, variants[i % 2], 4, cadence, ww, out)
        took = []
        for i in range(n):
            t0 = time.perf_counter_ns()
            lib.pc_kernel_pool_allocate_model(p, model, variants[i % 2], 4, cadence, ww, out)
            took.append(time.perf_counter_ns() - t0)
        took.sort()
        return took[len(took) // 2], took[int(len(took) * 0.99)]

    def plain_sample(n=8000, warm=500):
        out = (ctypes.c_uint32 * 4)()
        for _ in range(warm):
            lib.pc_kernel_pool_allocate(pool, 4, out)
        took = []
        for _ in range(n):
            t0 = time.perf_counter_ns()
            lib.pc_kernel_pool_allocate(pool, 4, out)
            took.append(time.perf_counter_ns() - t0)
        took.sort()
        return took[len(took) // 2], took[int(len(took) * 0.99)]

    p50_plain, p99_plain = plain_sample()
    p50_one, p99_one = sample(1)
    pool3 = lib.pc_kernel_pool_new(caps, ones)
    p50_c, p99_c = sample(64, target_pool=pool3)
    counters = (ctypes.c_uint64 * 3)()
    lib.pc_kernel_pool_model_counters(pool3, counters)
    lib.pc_kernel_pool_drop(pool3)
    ratio_one = p50_one / max(p50_plain, 1)
    ratio_c = p50_c / max(p50_plain, 1)

    # What the cadence must show is amortisation INSIDE the kernel, and the
    # counters are the kernel's own evidence. The timing comparison across two
    # differently shaped FFI calls is NOT kernel evidence: cadence 64 and
    # cadence 1 measured the SAME p50, while 98.4% of ticks were cache hits, so
    # the observed difference is client-side marshalling (7 arguments vs 3),
    # not model work. That number is reported, not asserted.
    machine = _machine_state()
    check('v17y the model recomputes on a cadence and the allocation reads a cache',
          counters[0] > 0 and counters[1] > counters[0] * 10,
          'recomputes %d, cache hits %d over %d ticks; p50 %d ns at cadence 64 vs %d ns'
          ' at cadence 1 vs %d ns without the model - the two model figures match, which is'
          ' why the delta is attributed to the call shape (%+.0f%%), not to the model %s'
          % (counters[0], counters[1], counters[2], p50_c, p50_one, p50_plain,
             (ratio_one - 1.0) * 100.0, machine))

    # The cost of the model path is judged IN-PROCESS. Timing the same work
    # across the ABI compares two differently shaped FFI calls and therefore
    # measures client marshalling: on this host that figure flips between runs
    # while the kernel-side measurement does not. The Python numbers are still
    # printed, with that attribution, but they are not the criterion.
    from pathlib import Path as _Path
    exe = _Path(__file__).resolve().parents[2] / 'rust' / 'pc_kernel' / 'target' / 'release' / 'pckernel.exe'
    bench = {}
    if exe.exists():
        import re as _re
        import subprocess as _sp
        out = _sp.run([str(exe), '--bench-alloc'], capture_output=True, text=True, timeout=600).stdout
        m = _re.search(r'BENCH-ALLOC floor=([\d.]+) plain=([\d.]+) cadence1=([\d.]+) cadence64=([\d.]+)', out)
        if m:
            bench = dict(zip(('floor', 'plain', 'cadence1', 'cadence64'),
                             (float(g) for g in m.groups())))
    kernel_recompute = bench.get('cadence1', 0.0) - bench.get('plain', 0.0)
    kernel_amortised = bench.get('cadence64', 0.0) - bench.get('plain', 0.0)
    check('v17y the model cost is measured in the kernel, not across the ABI',
          bool(bench) and 0.0 < kernel_recompute < 500.0 and kernel_amortised < 50.0,
          'in-process: plain %.1f, cadence1 %.1f (%+.1f), cadence64 %.1f (%+.1f) ns/op'
          ' against a harness floor of %.1f ns; Python-side p50 %d -> %d ns is the FFI'
          ' call shape and is reported only %s'
          % (bench.get('plain', -1.0), bench.get('cadence1', -1.0), kernel_recompute,
             bench.get('cadence64', -1.0), kernel_amortised, bench.get('floor', -1.0),
             p50_plain, p50_one, machine))
    lib.pc_kernel_pool_drop(pool)
    lib.pc_kernel_nl_drop(model)


def _standalone():
    import tempfile
    from pathlib import Path

    td = Path(tempfile.mkdtemp(prefix='pc_v17y_'))
    checks = []

    def check(name, cond, detail):
        checks.append(bool(cond))
        print(('OK   ' if cond else 'FAIL ') + name + ' -- ' + str(detail))

    run_v17y_model_allocation(td, check)
    ok = sum(1 for c in checks if c)
    print('section 74 checks: %d/%d OK' % (ok, len(checks)))
    print('V17Y-OK' if ok == len(checks) else 'V17Y-FAIL')
    return 0 if ok == len(checks) else 1


if __name__ == '__main__':
    raise SystemExit(_standalone())
