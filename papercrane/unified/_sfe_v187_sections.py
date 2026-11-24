# _sfe_v186_sections.py is the baseline; this is section 82: N6c, the entry
# owned by the kernel. The binary boots, declares owner=native, supervises the
# host-language worker as a CHILD and keeps serving whatever happens to that
# child. The criterion is the recorded baseline: the native scenario must still
# reduce to the same digest it had before the entry moved.


def run_v187_entry_ownership(td, check):
    import json
    import re
    import socket
    import subprocess
    import sys
    import time
    from pathlib import Path

    from papercrane.unified import qlog_native as qn
    from papercrane.unified import resp2_client as rc
    from papercrane.unified import vecnative as _vn

    base = Path(__file__).resolve().parents[2]
    exe = base / 'rust' / 'pc_kernel' / 'target' / 'release' / 'pckernel.exe'
    td = Path(td)
    root = td / 'entry'
    root.mkdir(parents=True, exist_ok=True)
    worker = root / 'worker.py'
    # the worker exits at once: a child that lingers makes each restart take as
    # long as it lives, and five restarts then overrun any sane deadline (that
    # is exactly how the previous assertion failed while the supervisor worked)
    worker.write_text('pass\n', encoding='utf-8')
    spec = '%s %s' % (sys.executable, worker)
    proc = subprocess.Popen([str(exe), '--entry', str(root), '127.0.0.1:0', spec],
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    port = 0
    try:
        line1 = proc.stdout.readline() or ''
        line2 = proc.stdout.readline() or ''
        line3 = proc.stdout.readline() or ''
        m = re.search(r'listening on 127\.0\.0\.1:(\d+)', line3)
        port = int(m.group(1)) if m else 0
        state = json.loads((root / 'state.json').read_text(encoding='utf-8'))
        check('v187 the kernel owns the entry and says what it supervises',
              port > 0 and state.get('owner') == 'native'
              and 'owner=native' in line2 and 'supervised=' in line2
              and str(state.get('supervised', '')).startswith(sys.executable),
              'entry banner declares %r and the state file names the supervised worker'
              % (line2.strip()[:80],))

        def call(*argv):
            out = subprocess.run([str(exe), '--client', '127.0.0.1:%d' % port] + list(argv),
                                 capture_output=True, text=True, timeout=30).stdout.strip()
            return out

        first = call('LPUSH', 'wsq', 'owned')
        depth = call('DBSIZE')
        check('v187 the native service answers while the host worker runs',
              ':1' in first and ':1' in depth,
              'LPUSH %r, DBSIZE %r with the worker alive' % (first, depth))

        watch = root / 'supervised.json'
        restarts = 0
        failed_at = None
        parse_error = None
        deadline = time.time() + 25.0
        while time.time() < deadline:
            time.sleep(0.4)
            if watch.is_file():
                try:
                    seen = json.loads(watch.read_text(encoding='utf-8'))['worker']
                except Exception as exc:
                    # an unparsable watch file used to be swallowed here, which
                    # reported restarts as zero while the supervisor was working
                    parse_error = '%s: %s' % (type(exc).__name__, str(exc)[:60])
                    continue
                restarts = int(seen['restarts'])
                if int(seen['state']) == 2 and failed_at is None:
                    failed_at = restarts
            if failed_at is not None:
                break
        frozen = restarts
        time.sleep(1.2)
        try:
            frozen = int(json.loads(watch.read_text(encoding='utf-8'))['worker']['restarts'])
        except Exception:
            pass
        still = call('DBSIZE')
        # four separate assertions: a compound boolean that fails tells you
        # nothing about which part failed, which cost a whole round here
        check('v187 a dying worker is restarted at least once',
              parse_error is None and restarts >= 1,
              'restarts %d, watch parse error %r' % (restarts, parse_error))
        check('v187 the supervisor reaches the failed state at the cap',
              failed_at is not None,
              'the watch reported state 2 at restarts=%r ({} means it never did)'
              .format(None) % (failed_at,))
        check('v187 a failed service is not restarted again',
              failed_at is not None and frozen == failed_at,
              'frozen at %d after the failure was seen at %r' % (frozen, failed_at))
        check('v187 the native service survives the worker restarts',
              ':1' in still,
              'the native service answers %r while its supervised worker keeps dying' % (still,))

        baseline = json.loads((base / 'docs' / 'OS_ENTRY_EQUIVALENCE_BASELINE.json')
                              .read_text(encoding='utf-8'))
        # the earlier checks pushed onto this queue; the recorded digest came from
        # an empty one, so clear it rather than comparing two different states
        call('DEL', 'wsq')
        sock = socket.create_connection(('127.0.0.1', port), timeout=10.0)
        replies = []
        for cmd in (('LPUSH', 'wsq', 'a'), ('LPUSH', 'wsq', 'b'), ('DBSIZE',),
                    ('BRPOP', 'wsq', '1'), ('DBSIZE',), ('QUIT',)):
            sock.sendall(rc.request(*cmd))
            replies.append(rc.read_reply(sock))
        sock.close()
        digest = _vn.fnv1a64(repr(replies).encode('utf-8'))
        check('v187 the kernel-owned entry reproduces the recorded wire baseline',
              digest == baseline['scenarios']['wire']['digest'],
              'wire digest %d vs recorded %d (the other three scenarios are'
              ' in-process and cannot be affected by who owns the entry)'
              % (digest, baseline['scenarios']['wire']['digest']))
    finally:
        proc.kill()
        proc.wait(timeout=10)


def _standalone():
    import tempfile
    from pathlib import Path

    td = Path(tempfile.mkdtemp(prefix='pc_v187_'))
    checks = []

    def check(name, cond, detail):
        checks.append(bool(cond))
        print(('OK   ' if cond else 'FAIL ') + name + ' -- ' + str(detail))

    run_v187_entry_ownership(td, check)
    ok = sum(1 for c in checks if c)
    print('section 82 checks: %d/%d OK' % (ok, len(checks)))
    print('V187-OK' if ok == len(checks) else 'V187-FAIL')
    return 0 if ok == len(checks) else 1


if __name__ == '__main__':
    raise SystemExit(_standalone())
