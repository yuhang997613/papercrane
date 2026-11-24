# _sfe_v17v_sections.py - papercrane.unified section 70: the RESP2 front end.
# The two decided criteria: the same command set must produce the same replies
# as an independently written implementation, and after the server dies the log
# must replay to the same queue state. Both are checked over real TCP, because
# a protocol that only works inside a buffer is not a wire.

N = 200


def _stream(n):
    from papercrane.unified import resp2_client as rc
    reqs = [rc.request('PING')]
    for i in range(n):
        reqs.append(rc.request('LPUSH', 'wsq', 'v%03d' % i))
    for _ in range(n // 2):
        reqs.append(rc.request('LPOP', 'wsq'))
    reqs.append(rc.request('LLEN', 'wsq'))
    reqs.append(rc.request('ECHO', 'hello'))
    reqs.append(rc.request('EXISTS', 'wsq'))
    reqs.append(rc.request('EXISTS', 'other'))
    reqs.append(rc.request('DBSIZE'))
    reqs.append(rc.request('CLIENT', 'SETINFO', 'lib-name', 'pc'))
    return reqs


def _connect(port):
    import socket
    return socket.create_connection(('127.0.0.1', port), timeout=5.0)


def run_v17v_resp2(td, check):
    import subprocess
    import time
    from pathlib import Path

    from papercrane.unified import qlog_native as qn
    from papercrane.unified import resp2_client as rc

    if not qn.available():
        check('v17v native queue log is reachable', False, qn.load_error())
        return
    td = Path(td)
    stream = _stream(N)
    reference_replies, reference_state = rc.reference_run(stream)

    log = td / 'resp.log'
    q = qn.NativeQueue(log)
    native = [rc.native_exec(q._h, req) for req in stream]
    q.flush()
    n_left = len(q)
    q.close()
    mismatched = [i for i, (a, b) in enumerate(zip(native, reference_replies)) if a != b]
    check('v17v the protocol layer matches an independent implementation byte for byte',
          not mismatched and len(native) == len(reference_replies),
          '%d commands, %d differing replies, %d items left (reference expects %d)'
          % (len(stream), len(mismatched), n_left, len(reference_state)))

    exe = Path(__file__).resolve().parents[2] / 'rust' / 'pc_kernel' / 'target' / 'release' / 'pckernel.exe'
    if not exe.exists():
        check('v17v the server binary exists for the wire test', False, str(exe))
        return
    wire_log = td / 'wire.log'
    proc = subprocess.Popen([str(exe), '--serve', '127.0.0.1:0', str(wire_log)],
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    port = 0
    try:
        import re
        port = rc.free_port()
        line = proc.stdout.readline().decode('utf-8', 'replace')
        found = re.search(r'listening on 127\.0\.0\.1:(\d+)', line)
        if found:
            port = int(found.group(1))
        else:
            print('   (server line not parsed, falling back to a chosen port: %r)' % line[:120])
        sock = None
        for _ in range(100):
            try:
                sock = _connect(port)
                break
            except OSError:
                time.sleep(0.05)
        if sock is None:
            check('v17v the server accepts a TCP connection', False, 'no listener on port %d' % port)
            return
        check('v17v the server accepts a TCP connection', True,
              'pckernel --serve on 127.0.0.1:%d, one queue log behind a wire' % port)
        t0 = time.perf_counter()
        replies = []
        for req in stream:
            sock.sendall(req)
            replies.append(rc.read_reply(sock))
        dt = time.perf_counter() - t0
        unmatched = [i for i, (a, b) in enumerate(zip(replies, reference_replies)) if a != b]
        check('v17v the wire replies match the reference over real TCP',
              not unmatched and len(replies) == len(reference_replies),
              '%d round trips in %.3f s (%.0f ops/s), %d differing replies'
              % (len(replies), dt, len(replies) / max(dt, 1e-9), len(unmatched)))
        sock.sendall(rc.request('SET', 'k', 'v'))
        unknown = rc.read_reply(sock)
        sock.sendall(rc.request('LLEN', 'other'))
        foreign = rc.read_reply(sock)
        check('v17v unknown commands and foreign keys are refused explicitly',
              unknown.startswith(b'-ERR unknown command') and b'owns the queue' in foreign,
              'SET -> %r, LLEN other -> %r' % (unknown, foreign))
        sock.close()
    finally:
        proc.kill()
        proc.wait(timeout=10)

    q2 = qn.NativeQueue(wire_log)
    survived = [q2.pop() for _ in range(len(q2))]
    st = q2.stats()
    q2.close()
    check('v17v the log replays to the reference state after the server is killed',
          survived == reference_state and st['corrupt'] is False,
          '%d items survived the kill, identical to the reference = %s (%d records replayed)'
          % (len(survived), survived == reference_state, st['records_replayed']))


def _standalone():
    import tempfile
    from pathlib import Path

    td = Path(tempfile.mkdtemp(prefix='pc_v17v_'))
    checks = []

    def check(name, cond, detail):
        checks.append(bool(cond))
        print(('OK   ' if cond else 'FAIL ') + name + ' -- ' + str(detail))

    run_v17v_resp2(td, check)
    ok = sum(1 for c in checks if c)
    print('section 70 checks: %d/%d OK' % (ok, len(checks)))
    print('V17V-OK' if ok == len(checks) else 'V17V-FAIL')
    return 0 if ok == len(checks) else 1


if __name__ == '__main__':
    raise SystemExit(_standalone())
