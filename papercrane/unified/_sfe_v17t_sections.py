# _sfe_v17t_sections.py - papercrane.unified section 68: the native durable
# queue log. The claim under test is the one that matters for a queue: after a
# crash the log replays to a defined state - not 'usually', but with the three
# failure modes distinguished (intact, torn tail, corrupted record).

N = 1000
NPOP = 400


def _payload(i):
    return ('item-%05d' % i).encode()


def run_v17t_native_queue(td, check):
    import time
    from pathlib import Path

    from papercrane.unified import qlog_native as qn

    if not qn.available():
        check('v17t native queue log is reachable', False, qn.load_error())
        return
    check('v17t native queue log is reachable', True,
          'pc_kernel qlog over the C ABI (CRC-checked records, replay on open)')

    td = Path(td)
    path = td / 'queue.log'
    q = qn.NativeQueue(path)
    for i in range(N):
        q.push(_payload(i))
    popped = [q.pop() for _ in range(NPOP)]
    order_ok = popped == [_payload(i) for i in range(NPOP)]
    check('v17t FIFO order survives push and pop',
          order_ok and len(q) == N - NPOP,
          '%d pushed, %d popped in order = %s, %d left' % (N, NPOP, order_ok, len(q)))
    q.flush()
    st = q.stats()
    q.close()

    q2 = qn.NativeQueue(path)
    st2 = q2.stats()
    check('v17t reopening replays the exact queue state',
          len(q2) == N - NPOP and q2.peek() == _payload(NPOP)
          and st2['records_replayed'] == N + NPOP and st2['truncated_bytes'] == 0
          and not st2['corrupt'],
          '%d records replayed (file %d bytes), len %d, head %r, truncated %d, corrupt %s'
          % (st2['records_replayed'], st2['file_bytes'], len(q2), q2.peek(),
             st2['truncated_bytes'], st2['corrupt']))

    before = (len(q2), q2.peek())
    q2.replay()
    check('v17t replaying twice is idempotent',
          (len(q2), q2.peek()) == before,
          'second replay left len %d and head %r unchanged' % (len(q2), q2.peek()))
    q2.close()

    torn = td / 'torn.log'
    raw = path.read_bytes()
    torn.write_bytes(raw[:-7])
    q3 = qn.NativeQueue(torn)
    st3 = q3.stats()
    check('v17t a torn tail is dropped and reported, not guessed',
          st3['truncated_bytes'] > 0 and not st3['corrupt']
          and len(q3) == N - NPOP + 1 and q3.peek() == _payload(NPOP - 1),
          '%d trailing bytes dropped, %d records replayed, len %d, head %r'
          % (st3['truncated_bytes'], st3['records_replayed'], len(q3), q3.peek()))
    q3.close()

    bad = td / 'corrupt.log'
    damaged = bytearray(raw)
    damaged[80] ^= 0xFF
    bad.write_bytes(bytes(damaged))
    q4 = qn.NativeQueue(bad)
    st4 = q4.stats()
    check('v17t a corrupted record stops replay instead of returning wrong data',
          st4['corrupt'] and st4['records_replayed'] < N + NPOP
          and len(q4) < N - NPOP,
          'corrupt flagged %s after %d records, len %d (a silent full replay would be the bug)'
          % (st4['corrupt'], st4['records_replayed'], len(q4)))
    q4.close()

    perf = td / 'perf.log'
    q5 = qn.NativeQueue(perf)
    m = 20000
    t0 = time.perf_counter()
    for i in range(m):
        q5.push(b'x' * 16)
    for _ in range(m):
        q5.pop()
    dt = time.perf_counter() - t0
    q5.flush()
    ops = (2 * m) / max(dt, 1e-9)
    check('v17t push and pop sustain a measurable rate',
          ops > 10000.0 and len(q5) == 0,
          '%d operations in %.3f s = %.0f ops/s (file %d bytes)'
          % (2 * m, dt, ops, q5.stats()['file_bytes']))
    q5.close()


def _standalone():
    import tempfile
    from pathlib import Path

    td = Path(tempfile.mkdtemp(prefix='pc_v17t_'))
    checks = []

    def check(name, cond, detail):
        checks.append(bool(cond))
        print(('OK   ' if cond else 'FAIL ') + name + ' -- ' + str(detail))

    run_v17t_native_queue(td, check)
    ok = sum(1 for c in checks if c)
    print('section 68 checks: %d/%d OK' % (ok, len(checks)))
    print('V17T-OK' if ok == len(checks) else 'V17T-FAIL')
    return 0 if ok == len(checks) else 1


if __name__ == '__main__':
    raise SystemExit(_standalone())
