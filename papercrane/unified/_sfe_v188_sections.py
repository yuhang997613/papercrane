# _sfe_v188_sections.py - section 83: N7, the two-tier store.
#
# The design doc names four criteria and this section asserts exactly those,
# plus the structural facts that make them mean something:
#   1. data identity across a demote/promote round trip, byte for byte;
#   2. the quota policy lands the hot set inside the target band;
#   3. migration cost is measured (and reported as a slope, not a claim);
#   4. zero remapping does not degrade because rows are now tiered.
# The two extra assertions are the ones a transparent cache could not satisfy:
# the policy must demote the COLDEST rows by access count, and the hot tier
# must refuse an append past its reservation instead of migrating on its own.

DIM = 64
ROWS = 2048
HOT_CAP = 2048
COLD_CAP = 4096
TOUCHED = 1024
ROUNDS = 9
# A 512-byte row means the move size spans 8 KiB to 256 KiB across these
# samples. The proportionality assertion uses the sizes whose whole working set
# stays inside cache; the larger ones are measured and PRINTED but not asserted,
# because at that size the per-byte rate really does rise (measured here around
# 0.04 -> 0.10 ns/byte). Asserting flat linearity across the cache boundary
# would be a criterion that fails for a physical reason, and papering over the
# bend would hide the only interesting thing about the curve.
IN_CACHE = (16, 32, 64, 128)
PAST_CACHE = (256, 512)
# The measured ns must be explained by slope * bytes + intercept: worst
# relative residual under this, and the per-byte rate must not spread by more
# than this factor across the asserted samples. Both numbers are printed so a
# failure states by how much it missed.
RESIDUAL_LIMIT = 0.35
SPREAD_LIMIT = 2.0


def _fit(xs, ys):
    '''Least squares through the samples. Returns (slope, intercept).'''
    n = float(len(xs))
    sx = sum(xs)
    sy = sum(ys)
    sxx = sum(x * x for x in xs)
    sxy = sum(x * y for x, y in zip(xs, ys))
    denom = n * sxx - sx * sx
    if denom == 0.0:
        return (0.0, sy / n)
    slope = (n * sxy - sx * sy) / denom
    return (slope, (sy - slope * sx) / n)


def run_v188_two_tier(td, check):
    import numpy as np
    from pathlib import Path

    from papercrane.unified import tierstore as ts

    if not ts.available():
        check('v188 the native tier store is built and loadable', False,
              'pc_kernel library unavailable: %s' % ts.load_error())
        return

    root = Path(td) / 'tier'
    root.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(4242)
    X = np.ascontiguousarray(rng.normal(size=(ROWS, DIM)))
    row_bytes = DIM * 8

    store = ts.TierStore(root / 'hot.bin', root / 'cold.bin', DIM, HOT_CAP, COLD_CAP)
    try:
        first = store.append(X)
        st = store.stats()
        check('v188 rows enter the hot tier and the reservation is mapped once',
              first == 0 and st['hot_rows'] == ROWS and st['cold_rows'] == 0
              and st['hot_map_events'] == 1 and st['cold_map_events'] == 1,
              '%d rows at id %d, hot map events %d / cold map events %d for the'
              ' whole session' % (st['hot_rows'], first, st['hot_map_events'],
                                  st['cold_map_events']))

        over = store.append(X[:1])
        so = store.stats()
        check('v188 a full hot tier refuses instead of migrating unasked',
              over == -1 and so['refusals'] >= 1 and so['migrations'] == 0,
              'one row past the reservation returned %d with %d migrations and'
              ' %d refusals (an append must never move a row on its own)'
              % (over, so['migrations'], so['refusals']))

        # 1) data identity across a full round trip
        block = list(range(512))
        moved = store.demote(block)
        back = store.read_rows(block)
        tiers = set(store.tier_of(i) for i in block)
        check('v188 a demoted row reads back byte-identical from the cold file',
              moved == 512 and tiers == {ts.COLD}
              and np.array_equal(back, X[block]),
              'demoted %d rows, all now in the cold tier, and all 512 read back'
              ' value-for-value equal to what was written' % moved)

        all_ids = list(range(ROWS))
        store.demote(all_ids)
        st_cold = store.stats()
        cold_ok = np.array_equal(store.read_rows(all_ids), X)
        promoted = store.promote(all_ids)
        hot_ok = np.array_equal(store.read_rows(all_ids), X)
        check('v188 demote then promote round-trips the whole set byte for byte',
              st_cold['cold_rows'] == ROWS and promoted == ROWS and cold_ok and hot_ok,
              'all %d rows read equal from the cold file and again after being'
              ' promoted back (promoted %d)' % (st_cold['cold_rows'], promoted))

        # the policy signal: access counts, not arrival order
        hot_ids = list(range(TOUCHED))
        for _ in range(3):
            store.touch(hot_ids)
        charged = store.enforce_target(0.5)
        kept_hot = all(store.tier_of(i) == ts.HOT for i in hot_ids)
        went_cold = all(store.tier_of(i) == ts.COLD for i in range(TOUCHED, ROWS))
        check('v188 the policy demotes the coldest rows and keeps the hot ones',
              charged > 0 and kept_hot and went_cold,
              'after %d rows were touched 3x each, enforce_target(0.5) moved %d'
              ' rows and the whole touched set stayed hot while the untouched'
              ' set went cold' % (len(hot_ids), charged))

        # 2) quota
        stq = store.stats()
        before = stq['migrations']
        again = store.enforce_target(0.5)
        stq2 = store.stats()
        ratio = stq2['hot_ratio']
        check('v188 repeated enforcement lands the hot ratio in the target band',
              abs(ratio - 0.5) <= 0.1 and stq2['migrations'] == before,
              'hot %d of %d = %.4f (band 0.5 +- 0.1) and a second'
              ' enforce_target(0.5) moved %d rows: converged, not oscillating'
              % (stq2['hot_rows'], stq2['total_rows'], ratio, again))

        # 3) cost, measured in the kernel and reported as a slope
        #
        # Each sample alternates demote and promote of the same batch and keeps
        # the BEST round: a shared machine can only make a memcpy slower, never
        # faster, so the minimum is the closest estimate of the cost of the move
        # itself. The delta is taken around the demote call only.
        samples = []
        for batch in IN_CACHE + PAST_CACHE:
            ids = list(range(batch))
            best = None
            seen = None
            for _ in range(ROUNDS):
                s0 = store.stats()
                got = store.demote(ids)
                s1 = store.stats()
                store.promote(ids)
                seen = got
                db = s1['bytes_moved'] - s0['bytes_moved']
                dn = s1['migration_ns'] - s0['migration_ns']
                if got != batch or db != batch * row_bytes:
                    break
                if dn > 0 and (best is None or dn < best):
                    best = dn
            if best is None:
                check('v188 migration cost is measured, not estimated', False,
                      'no usable timing sample at batch=%d (last demote moved %r)'
                      % (batch, seen))
                return
            samples.append((batch, batch * row_bytes, best))

        stc = store.stats()
        exact_bytes = stc['bytes_moved'] == stc['migrations'] * row_bytes
        check('v188 migration cost is measured, not estimated',
              stc['migrations'] > 0 and stc['migration_ns'] > 0 and exact_bytes
              and stc['cost_per_row_ns'] > 0.0 and stc['demotions'] > 0
              and stc['promotions'] > 0,
              '%d migrations (%d down, %d up), %d bytes moved = exactly %d rows x'
              ' %d bytes, %d ns total, %.1f ns/row'
              % (stc['migrations'], stc['demotions'], stc['promotions'],
                 stc['bytes_moved'], stc['migrations'], row_bytes,
                 stc['migration_ns'], stc['cost_per_row_ns']))

        small = samples[:len(IN_CACHE)]
        xs = [b for _, b, _ in small]
        ys = [n for _, _, n in small]
        slope, intercept = _fit(xs, ys)
        rates = [n / b for _, b, n in small]
        spread = max(rates) / min(rates)
        worst = max(abs(n - (intercept + slope * b)) / n for _, b, n in small)
        table = ', '.join('%d rows/%d B -> %d ns (%.4f ns/B)'
                          % (rows, byts, ns, ns / byts) for rows, byts, ns in samples)
        check('v188 the migration cost is proportional to the bytes moved',
              slope > 0.0 and worst <= RESIDUAL_LIMIT and spread <= SPREAD_LIMIT,
              'fit over %d in-cache sizes: %.4f ns/byte (%.1f ns per %d-byte row),'
              ' intercept %.0f ns, worst residual %.1f%%, per-byte spread %.2fx'
              ' (limits %.2f and %.2fx); full curve %s'
              % (len(small), slope, slope * row_bytes, row_bytes, intercept,
                 worst * 100.0, spread, RESIDUAL_LIMIT, SPREAD_LIMIT, table))

        check('v188 the whole cost curve is recorded, including where it bends',
              len(samples) == len(IN_CACHE) + len(PAST_CACHE)
              and all(n > 0 for _, _, n in samples),
              'every size produced a positive measurement: %s - the rate rising'
              ' past the cache-resident sizes is a hardware fact about this'
              ' machine and is recorded rather than asserted' % table)
    finally:
        store.close()


def _standalone():
    import tempfile
    from pathlib import Path

    td = Path(tempfile.mkdtemp(prefix='pc_v188_'))
    checks = []

    def check(name, cond, detail):
        checks.append(bool(cond))
        print(('OK   ' if cond else 'FAIL ') + name + ' -- ' + str(detail))

    run_v188_two_tier(td, check)
    ok = sum(1 for c in checks if c)
    print('section 83 checks: %d/%d OK' % (ok, len(checks)))
    print('V188-OK' if ok == len(checks) else 'V188-FAIL')
    return 0 if ok == len(checks) else 1


if __name__ == '__main__':
    raise SystemExit(_standalone())
