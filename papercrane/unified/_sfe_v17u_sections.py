# _sfe_v17u_sections.py - papercrane.unified section 69: the sandboxed policy
# evaluator. The decided criteria for this feature were three: an illegal
# policy is refused WITHOUT harming the kernel, a legal policy changes REAL
# allocation, and the loop is auditable. This section checks all three, and
# records the design defect the criteria exposed: a step budget larger than
# what the program length limit permits can never bind.

LEGAL = 'w_quantum = 1.0; w_pcu = 3.0; w_emram = 1.0; w_qis = 1.0'
CTX_DRIVEN = 'w_pcu = clamp(free_pcu / 16.0, 0.1, 10.0); w_quantum = 1.0; w_emram = 1.0; w_qis = 1.0'

ILLEGAL = [
    ('import os', 2),
    ('w_quantum = 1.0; w_pcu = 99.0; w_emram = 1.0; w_qis = 1.0', 9),
    ('w_quantum = 1.0 / 0.0; w_pcu = 1.0; w_emram = 1.0; w_qis = 1.0', 10),
    ('w_quantum = 1.0; w_pcu = boom(2.0); w_emram = 1.0; w_qis = 1.0', 3),
    ('w_quantum = 1.0; w_pcu = 1.0; w_emram = 1.0', 12),
    ('w_quantum = 1.0; w_pcu = 1.0; w_emram = 1.0; w_qis = 1.0; os.system(1)', 1),
]


def run_v17u_policy_sandbox(td, check):
    import ctypes

    from papercrane.unified import policy_sandbox as ps

    if not ps.available():
        check('v17u policy sandbox is reachable', False, ps.load_error())
        return
    check('v17u policy sandbox is reachable', True,
          'pc_kernel policy: %d context fields, %d step budget, no host calls'
          % (ps.ctx_len(), ps.budget()))

    lib = ps._load()
    lib.pc_kernel_pool_new.restype = ctypes.c_void_p
    lib.pc_kernel_pool_new.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    lib.pc_kernel_pool_set_mode_weights.restype = ctypes.c_int32
    lib.pc_kernel_pool_set_mode_weights.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    lib.pc_kernel_pool_allocate.restype = ctypes.c_int32
    lib.pc_kernel_pool_allocate.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p]
    lib.pc_kernel_pool_drop.restype = ctypes.c_int32
    lib.pc_kernel_pool_drop.argtypes = [ctypes.c_void_p]
    caps = (ctypes.c_uint32 * 4)(64, 64, 32, 16)
    ones = (ctypes.c_double * 4)(1.0, 1.0, 1.0, 1.0)

    def fresh_pool():
        return lib.pc_kernel_pool_new(caps, ones)

    def allocate(pool):
        out = (ctypes.c_uint32 * 4)()
        lib.pc_kernel_pool_allocate(pool, 4, out)
        return list(out)

    def apply(pool, weights):
        w = (ctypes.c_double * 4)(*weights)
        return lib.pc_kernel_pool_set_mode_weights(pool, w)

    ctx = ps.make_ctx(free_pcu=64.0, depth=8.0)
    ok, weights, detail, steps = ps.evaluate(LEGAL, ctx)
    pool = fresh_pool()
    if ok:
        apply(pool, weights)
    granted = allocate(pool)
    check('v17u a legal policy changes real allocation',
          ok and weights[1] == 3.0 and granted == [4, 12, 4, 4],
          'policy %r -> weights %r applied to the native pool; request 4 granted %r'
          % (LEGAL, weights, granted))
    lib.pc_kernel_pool_drop(pool)

    pool = fresh_pool()
    before = allocate(pool)
    refused = []
    for prog, want_code in ILLEGAL:
        ok2, w2, detail2, _ = ps.evaluate(prog, ctx)
        refused.append((ok2, w2, detail2))
        if ok2:
            apply(pool, w2)
    after = allocate(pool)
    codes_ok = all(not ok for ok, _, _ in refused)
    check('v17u every illegal policy is refused and none of them touch the kernel',
          codes_ok and before == after == [4, 4, 4, 4],
          '%d illegal policies refused; pool granted %r before and %r after'
          % (len(ILLEGAL), before, after))
    lib.pc_kernel_pool_drop(pool)

    check('v17u refusals are specific, not a blanket failure',
          len(set(d.split(':')[0] for _, _, d in refused)) >= 4,
          'distinct refusal kinds: %r' % (sorted(set(d.split(':')[0] for _, _, d in refused)),))

    long_prog = 'w_quantum = ' + '-' * 600 + '1.0'
    ok3, w3, detail3, _ = ps.evaluate(long_prog, ctx)
    check('v17u the step budget actually binds',
          (not ok3) and detail3.startswith('step budget exceeded') and w3 is None,
          'a %d-byte program was refused with %r (budget %d; a larger budget would be decorative'
          % (len(long_prog), detail3, ps.budget()))

    a = ps.evaluate(CTX_DRIVEN, ps.make_ctx(free_pcu=64.0))
    b = ps.evaluate(CTX_DRIVEN, ps.make_ctx(free_pcu=16.0))
    check('v17u policies read the context instead of returning constants',
          a[0] and b[0] and a[1][1] == 4.0 and b[1][1] == 1.0,
          'free_pcu 64 -> w_pcu %r, free_pcu 16 -> w_pcu %r' % (a[1][1], b[1][1]))

    c = ps.evaluate(CTX_DRIVEN, ps.make_ctx(free_pcu=64.0))
    check('v17u evaluation is deterministic',
          c[0] and c[1] == a[1] and c[3] == a[3],
          'same program and context replayed to identical weights %r in %d steps' % (c[1], c[3]))


def _standalone():
    import tempfile
    from pathlib import Path

    td = Path(tempfile.mkdtemp(prefix='pc_v17u_'))
    checks = []

    def check(name, cond, detail):
        checks.append(bool(cond))
        print(('OK   ' if cond else 'FAIL ') + name + ' -- ' + str(detail))

    run_v17u_policy_sandbox(td, check)
    ok = sum(1 for c in checks if c)
    print('section 69 checks: %d/%d OK' % (ok, len(checks)))
    print('V17U-OK' if ok == len(checks) else 'V17U-FAIL')
    return 0 if ok == len(checks) else 1


if __name__ == '__main__':
    raise SystemExit(_standalone())
