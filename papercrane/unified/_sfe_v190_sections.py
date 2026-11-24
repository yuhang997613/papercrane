# _sfe_v190_sections.py - section 85: the tier ledger survives the process.
#
# Section 83 proved the migration mechanism; what it left open was that the
# ledger - which row lives in which slot, how often it was touched, and the
# cumulative cost counters - existed only in memory, so a container was
# single-use and a used one had to be refused outright.
#
# The ledger now reaches disk, and these criteria are about the two halves of
# that: a clean close must resume EXACTLY, and anything less than a clean close
# must be refused with the failing check named in the answer. The second half
# is the one that matters - a recovery path that guesses is worse than no
# recovery path, because it turns a missing answer into a wrong one.
#
# The pair of containers is identified by a session id carried in both headers,
# so the identity travels with the files instead of with the path they sit on.

DIM = 32
ROWS = 1024
HOT_CAP = 1024
COLD_CAP = 2048
TOUCHED = 512
DEMOTED = 256
EXTRA = 10
CRASH_ROWS = 128

CRASH_HELPER = '''
import os
import sys

sys.path.insert(0, sys.argv[1])
from papercrane.unified import tierstore as ts

mode = sys.argv[4]
store = ts.TierStore(sys.argv[2], sys.argv[3], %d, %d, %d)
if mode == "move":
    # a move grows the cold container watermark, so the ledger stops matching
    done = store.demote(list(range(%d)))
    want = %d
else:
    # a touch changes ONLY the access counts, which the watermarks cannot see:
    # this is the case the dirty word exists for
    done = store.touch(list(range(%d)))
    want = %d
if done != want:
    os._exit(3)
# no close, no flush: this is a process death, and Drop never runs, so nothing
# rewrites the ledger - exactly the state a recovery path has to handle
os._exit(0)
''' % (DIM, HOT_CAP, COLD_CAP, CRASH_ROWS, CRASH_ROWS, CRASH_ROWS, CRASH_ROWS)


def _copy_pair(src_dir, dst_dir, names):
    import shutil
    from pathlib import Path

    dst = Path(dst_dir)
    dst.mkdir(parents=True, exist_ok=True)
    for name in names:
        shutil.copyfile(str(Path(src_dir) / name), str(dst / name))
    return dst


def run_v190_ledger_recovery(td, check):
    import subprocess
    import sys
    from pathlib import Path

    import numpy as np

    from papercrane.unified import tierstore as ts
    from papercrane.unified import vecnative

    if not ts.available():
        check('v190 the native tier store is built and loadable', False,
              'pc_kernel library unavailable: %s' % ts.load_error())
        return

    base = Path(__file__).resolve().parents[2]
    td = Path(td)
    names = ('hot.bin', 'cold.bin', 'hot.bin.ledger')

    # ---- the container every later check is about --------------------------
    live = td / 'live'
    live.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(707)
    X = np.ascontiguousarray(rng.normal(size=(ROWS, DIM)))
    store = ts.TierStore(live / 'hot.bin', live / 'cold.bin', DIM, HOT_CAP, COLD_CAP)
    first = store.append(X)
    store.touch(list(range(TOUCHED)))
    store.demote(list(range(TOUCHED, TOUCHED + DEMOTED)))
    rows_before = store.read_rows(list(range(ROWS)))
    tiers_before = [store.tier_of(i) for i in range(ROWS)]
    access_before = [store.access_of(i) for i in range(ROWS)]
    stats_before = store.stats()
    clean = store.flush()
    dirty_after_flush = store.dirty()
    store.close()

    # ---- 1. a clean close resumes exactly ---------------------------------
    again = ts.TierStore(live / 'hot.bin', live / 'cold.bin', DIM, HOT_CAP, COLD_CAP)
    rows_after = again.read_rows(list(range(ROWS)))
    tiers_after = [again.tier_of(i) for i in range(ROWS)]
    access_after = [again.access_of(i) for i in range(ROWS)]
    stats_after = again.stats()
    counters = ('migrations', 'demotions', 'promotions', 'bytes_moved',
                'migration_ns', 'refusals', 'demand_migrations',
                'hot_rows', 'cold_rows')
    differing = [c for c in counters if stats_before[c] != stats_after[c]]
    rows_same = np.array_equal(rows_after, rows_before) and np.array_equal(rows_before, X)
    tiers_same = tiers_after == tiers_before
    access_same = access_after == access_before
    check('v190 a clean close resumes the same rows, tiers, counters and ids',
          first == 0 and clean and dirty_after_flush == 0 and rows_same
          and tiers_same and access_same and not differing,
          'wrote %d rows, touched %d, demoted %d; flush cleared dirty (%d);'
          ' reopened: rows equal=%s, %d tier placements equal=%s, access counts'
          ' equal=%s, counters differing in %s (migrations %d, bytes %d)'
          % (ROWS, TOUCHED, DEMOTED, dirty_after_flush, rows_same,
             len(tiers_before), tiers_same, access_same, differing or 'nothing',
             stats_after['migrations'], stats_after['bytes_moved']))

    extra = np.ascontiguousarray(rng.normal(size=(EXTRA, DIM)))
    continued = again.append(extra)
    again.flush()
    again.close()
    check('v190 the allocator resumes, so a reopened container keeps growing',
          continued == ROWS,
          'the append after recovery landed at id %d, exactly where the closed'
          ' session had stopped (%d rows)' % (continued, ROWS))

    # ---- 2. a torn ledger is refused, and names which check failed --------
    torn = _copy_pair(live, td / 'torn', names)
    whole = (live / 'hot.bin.ledger').read_bytes()
    (torn / 'hot.bin.ledger').write_bytes(whole[:len(whole) // 2])
    half_store, half_reason = ts.TierStore.open_reported(torn / 'hot.bin', torn / 'cold.bin',
                                                         DIM, HOT_CAP, COLD_CAP)
    (torn / 'hot.bin.ledger').write_bytes(whole[:60])
    short_store, short_reason = ts.TierStore.open_reported(torn / 'hot.bin', torn / 'cold.bin',
                                                           DIM, HOT_CAP, COLD_CAP)
    check('v190 a torn ledger is refused, and the refusal names the check',
          half_store is None and short_store is None
          and 'checksum' in half_reason
          and ('shorter' in short_reason or 'truncated' in short_reason)
          and half_reason != short_reason,
          'truncated to half (%d bytes): %s | truncated to 60 bytes: %s'
          % (len(whole) // 2, half_reason[:120], short_reason[:120]))

    # ---- 3. a process death without a flush is refused, not guessed at ----
    helper = td / 'crash_helper.py'
    helper.write_text(CRASH_HELPER, encoding='utf-8')

    def crash(dir_path, mode):
        return subprocess.run([sys.executable, str(helper), str(base),
                               str(dir_path / 'hot.bin'), str(dir_path / 'cold.bin'), mode],
                              capture_output=True, text=True, timeout=120)

    def digest(dir_path):
        import hashlib
        out = {}
        for name in names:
            f = dir_path / name
            out[name] = hashlib.sha256(f.read_bytes()).hexdigest() if f.is_file() else None
        return out

    crash_move = crash(live, 'move')
    # hashed after the death and before the refusal: the two are only
    # distinguishable if the snapshot is taken between them
    before_refusal_live = digest(live)
    move_store, move_reason = ts.TierStore.open_reported(live / 'hot.bin', live / 'cold.bin',
                                                         DIM, HOT_CAP, COLD_CAP)
    check('v190 a death after a move is refused because the ledger no longer matches',
          crash_move.returncode == 0 and move_store is None
          and 'belongs to another session' in move_reason,
          'the helper moved %d rows and exited without a flush (rc=%d); a move'
          ' grows the cold watermark, so the ledger is caught by the watermark'
          ' check rather than by the dirty word: %s'
          % (CRASH_ROWS, crash_move.returncode, move_reason[:150]))

    # a second, clean container for the case the watermarks cannot see
    live2 = td / 'live2'
    live2.mkdir(parents=True, exist_ok=True)
    s2 = ts.TierStore(live2 / 'hot.bin', live2 / 'cold.bin', DIM, HOT_CAP, COLD_CAP)
    s2.append(X[:256])
    s2.flush()
    s2.close()
    crash_touch = crash(live2, 'touch')
    before_refusal_live2 = digest(live2)
    dirty_store, dirty_reason = ts.TierStore.open_reported(live2 / 'hot.bin', live2 / 'cold.bin',
                                                           DIM, HOT_CAP, COLD_CAP)
    check('v190 a death after a touch is refused by the dirty word alone',
          crash_touch.returncode == 0 and dirty_store is None
          and 'mutated after the last ledger write' in dirty_reason,
          'the helper touched %d rows - no move, so both watermarks still match -'
          ' and exited without a flush; only the dirty word reveals that the'
          ' access counts in the ledger are stale: %s'
          % (CRASH_ROWS, dirty_reason[:150]))

    # ---- 4. a refusal leaves the containers exactly as they were ----------
    after_live = digest(live)
    after_live2 = digest(live2)
    unchanged = {name: after_live2[name] == before_refusal_live2[name] for name in names}
    ledger_kept = after_live['hot.bin.ledger'] == before_refusal_live['hot.bin.ledger']
    raw = vecnative.NativeVectorBlock(live2 / 'hot.bin', DIM, HOT_CAP, read_only=True)
    try:
        committed = raw.rows
        first_row_ok = bool(np.array_equal(raw.row(0), X[0]))
    finally:
        raw.close()
    check('v190 a refusal leaves the containers exactly as they were',
          all(unchanged.values()) and ledger_kept and first_row_ok,
          'between the snapshots the only events were two refused opens; every'
          ' file of the refused container hashes as before (%s), the other'
          ' container ledger is untouched (%s), and the container still reads'
          ' through a read-only map: %d committed rows, row 0 intact=%s'
          % (unchanged, ledger_kept, committed, first_row_ok))

    # ---- 5. the pair is identified by identity, not by path ---------------
    pair = td / 'pair'
    pair.mkdir(parents=True, exist_ok=True)
    p = ts.TierStore(pair / 'hot.bin', pair / 'cold.bin', DIM, HOT_CAP, COLD_CAP)
    p.append(X[:64])
    p.demote(list(range(16)))
    p.flush()
    p.close()
    moved_dir = _copy_pair(pair, td / 'moved', names)
    relocated, reloc_reason = ts.TierStore.open_reported(moved_dir / 'hot.bin',
                                                         moved_dir / 'cold.bin',
                                                         DIM, HOT_CAP, COLD_CAP)
    if relocated:
        relocated_rows = relocated.read_rows(list(range(64)))
        relocated.close()
    else:
        relocated_rows = None
    check('v190 a container pair can be moved and still resumes',
          relocated is not None and np.array_equal(relocated_rows, X[:64]),
          'the pair was copied to another directory and reopened there (%s);'
          ' the ledger describes the pair by the session id in both headers, so'
          ' the path it sits on is not part of its identity%s'
          % (relocated is not None,
             '' if relocated is not None else ' - refused with: ' + reloc_reason[:120]))

    # ---- 6. containers from two different pairs cannot be joined ----------
    pair2 = td / 'pair2'
    pair2.mkdir(parents=True, exist_ok=True)
    q = ts.TierStore(pair2 / 'hot.bin', pair2 / 'cold.bin', DIM, HOT_CAP, COLD_CAP)
    q.append(X[:64])
    q.flush()
    q.close()
    mixed_hot, mixed_reason = ts.TierStore.open_reported(pair / 'hot.bin', pair2 / 'cold.bin',
                                                         DIM, HOT_CAP, COLD_CAP)
    geom_hot, geom_reason = ts.TierStore.open_reported(pair / 'hot.bin', pair / 'cold.bin',
                                                       DIM, HOT_CAP, COLD_CAP * 2)
    check('v190 containers from two different pairs cannot be joined',
          mixed_hot is None and 'different pair' in mixed_reason
          and geom_hot is None and 'asks for' in geom_reason
          and mixed_reason != geom_reason,
          'one pair hot container against another pair cold container: %s |'
          ' the same pair opened with twice the cold capacity: %s'
          % (mixed_reason[:110], geom_reason[:110]))


def _standalone():
    import tempfile
    from pathlib import Path

    td = Path(tempfile.mkdtemp(prefix='pc_v190_'))
    checks = []

    def check(name, cond, detail):
        checks.append(bool(cond))
        print(('OK   ' if cond else 'FAIL ') + name + ' -- ' + str(detail))

    run_v190_ledger_recovery(td, check)
    ok = sum(1 for c in checks if c)
    print('section 85 checks: %d/%d OK' % (ok, len(checks)))
    print('V190-OK' if ok == len(checks) else 'V190-FAIL')
    return 0 if ok == len(checks) else 1


if __name__ == '__main__':
    raise SystemExit(_standalone())
