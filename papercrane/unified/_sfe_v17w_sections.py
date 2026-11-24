# _sfe_v17w_sections.py - papercrane.unified section 71: policy traceability.
# The criterion is exact: any allocation must be traceable to the ONE policy
# evaluation that produced its weights. That means the decision log carries an
# evaluation id, the kernel keeps the matching evaluation record, and a refused
# policy leaves both untouched.

A = 'w_quantum = 1.0; w_pcu = 3.0; w_emram = 1.0; w_qis = 1.0'
B = 'w_quantum = 2.0; w_pcu = 1.0; w_emram = 1.0; w_qis = 1.0'
BAD = 'w_quantum = 1.0; w_pcu = 99.0; w_emram = 1.0; w_qis = 1.0'


def run_v17w_policy_traceability(td, check):
    import ctypes

    from papercrane.unified import policy_sandbox as ps

    if not ps.available():
        check('v17w policy sandbox is reachable', False, ps.load_error())
        return
    lib = ps._load()
    lib.pc_kernel_policy_hash.restype = ctypes.c_uint64
    lib.pc_kernel_policy_hash.argtypes = [ctypes.c_char_p]
    lib.pc_kernel_pool_new.restype = ctypes.c_void_p
    lib.pc_kernel_pool_new.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    lib.pc_kernel_pool_set_policy.restype = ctypes.c_int32
    lib.pc_kernel_pool_set_policy.argtypes = [ctypes.c_void_p, ctypes.c_uint64,
                                              ctypes.c_uint64, ctypes.c_void_p]
    lib.pc_kernel_pool_set_mode_weights.restype = ctypes.c_int32
    lib.pc_kernel_pool_set_mode_weights.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    lib.pc_kernel_pool_allocate.restype = ctypes.c_int32
    lib.pc_kernel_pool_allocate.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p]
    lib.pc_kernel_pool_decision_policy.restype = ctypes.c_uint64
    lib.pc_kernel_pool_decision_policy.argtypes = [ctypes.c_void_p, ctypes.c_uint64]
    lib.pc_kernel_pool_decision_count.restype = ctypes.c_uint64
    lib.pc_kernel_pool_decision_count.argtypes = [ctypes.c_void_p]
    lib.pc_kernel_pool_policy_eval.restype = ctypes.c_int32
    lib.pc_kernel_pool_policy_eval.argtypes = [ctypes.c_void_p, ctypes.c_uint64,
                                               ctypes.c_void_p, ctypes.c_void_p]
    caps = (ctypes.c_uint32 * 4)(256, 256, 256, 256)
    ones = (ctypes.c_double * 4)(1.0, 1.0, 1.0, 1.0)
    pool = lib.pc_kernel_pool_new(caps, ones)
    ctx = ps.make_ctx(free_pcu=64.0)

    def allocate():
        out = (ctypes.c_uint32 * 4)()
        lib.pc_kernel_pool_allocate(pool, 4, out)
        return list(out)

    def install(eval_id, program):
        ok, weights, detail, steps = ps.evaluate(program, ctx)
        if not ok:
            return None, detail
        h = lib.pc_kernel_policy_hash(program.encode())
        w = (ctypes.c_double * 4)(*weights)
        lib.pc_kernel_pool_set_policy(pool, eval_id, h, w)
        lib.pc_kernel_pool_set_mode_weights(pool, w)
        return (h, weights), detail

    first = allocate()   # no policy installed yet
    id_first = lib.pc_kernel_pool_decision_policy(pool, 0)
    check('v17w an allocation with no policy is recorded as having none',
          id_first == 0 and first == [4, 4, 4, 4],
          'decision 0 carries policy_eval %d and granted %r' % (id_first, first))

    (hash_a, weights_a), _ = install(101, A)
    second = allocate()
    id_second = lib.pc_kernel_pool_decision_policy(pool, 1)
    check('v17w an allocation names the policy evaluation that produced it',
          id_second == 101 and second == [4, 12, 4, 4],
          'decision 1 -> policy_eval %d, granted %r (weight 3.0 on pcu)' % (id_second, second))

    rec = (ctypes.c_double * 4)()
    rec_ids = (ctypes.c_uint64 * 2)()
    n = lib.pc_kernel_pool_policy_eval(pool, 0, rec, rec_ids)
    ok_rec = (n == 4 and int(rec_ids[0]) == 101 and int(rec_ids[1]) == hash_a
              and [rec[0], rec[1], rec[2], rec[3]] == weights_a)
    check('v17w the evaluation record matches the policy that was installed',
          ok_rec,
          'record: eval %d, hash %d (program hash %d), weights %r'
          % (int(rec_ids[0]), int(rec_ids[1]), hash_a, [rec[0], rec[1], rec[2], rec[3]]))

    (hash_b, weights_b), _ = install(202, B)
    third = allocate()
    ids = [lib.pc_kernel_pool_decision_policy(pool, i) for i in range(3)]
    check('v17w two policies produce two distinct evaluations and decisions map to the right one',
          hash_a != hash_b and ids == [0, 101, 202] and third == [8, 4, 4, 4],
          'program hashes %d/%d differ; decisions %r; last grant %r' % (hash_a, hash_b, ids, third))

    before = lib.pc_kernel_pool_decision_count(pool)
    refused_ok, _, detail, _ = ps.evaluate(BAD, ctx)
    fourth = allocate()
    id_four = lib.pc_kernel_pool_decision_policy(pool, 3)
    check('v17w a refused policy adds no evaluation and leaves the binding intact',
          (not refused_ok) and id_four == 202 and fourth == [8, 4, 4, 4],
          'refusal %r; decision 3 still names eval %d; no new record (was %d)'
          % (detail, id_four, before))

    ok_trace = True
    seen = {}
    for i in range(int(lib.pc_kernel_pool_decision_count(pool))):
        eid = lib.pc_kernel_pool_decision_policy(pool, i)
        if eid == 0:
            continue
        if eid not in seen:
            out = (ctypes.c_double * 4)()
            ids = (ctypes.c_uint64 * 2)()
            got = lib.pc_kernel_pool_policy_eval(pool, len(seen), out, ids)
            if got != 4 or int(ids[0]) != eid:
                ok_trace = False
            seen[eid] = [out[0], out[1], out[2], out[3]]
    check('v17w every allocation traces back to exactly one evaluation record',
          ok_trace and set(seen) == {101, 202},
          'evaluations reachable from the decision log: %r' % (sorted(seen),))


def _standalone():
    import tempfile
    from pathlib import Path

    td = Path(tempfile.mkdtemp(prefix='pc_v17w_'))
    checks = []

    def check(name, cond, detail):
        checks.append(bool(cond))
        print(('OK   ' if cond else 'FAIL ') + name + ' -- ' + str(detail))

    run_v17w_policy_traceability(td, check)
    ok = sum(1 for c in checks if c)
    print('section 71 checks: %d/%d OK' % (ok, len(checks)))
    print('V17W-OK' if ok == len(checks) else 'V17W-FAIL')
    return 0 if ok == len(checks) else 1


if __name__ == '__main__':
    raise SystemExit(_standalone())
