# _sfe_v180_sections.py - papercrane.unified section 75: the kernel with no
# Python in the loop. The criterion is not a claim about the code, it is a run:
# self-test, service and client must all work in an environment that cannot
# resolve Python at all. Python appears here only as the observer.


def run_v180_python_free(td, check):
    import os
    import re
    import shutil
    import subprocess
    from pathlib import Path

    td = Path(td)
    exe = Path(__file__).resolve().parents[2] / 'rust' / 'pc_kernel' / 'target' / 'release' / 'pckernel.exe'
    if not exe.exists():
        check('v180 the native kernel binary exists', False, str(exe))
        return

    env = dict(os.environ)
    # WindowsApps carries a python.EXE stub that is not a working interpreter,
    # but leaving it on PATH would weaken the claim, so it goes too
    parts = [p for p in env.get('PATH', '').split(os.pathsep)
             if p and 'python' not in p.lower() and 'anaconda' not in p.lower()
             and 'conda' not in p.lower() and 'windowsapps' not in p.lower()]
    env['PATH'] = os.pathsep.join(parts)
    for name in ('PYTHONHOME', 'PYTHONPATH', 'PYTHONSTARTUP'):
        env.pop(name, None)
    found = shutil.which('python', path=env['PATH']) or shutil.which('python3', path=env['PATH'])
    check('v180 the environment used below cannot resolve Python',
          found is None,
          'PATH reduced to %d entries and Python variables removed; which() found %r'
          % (len(parts), found))

    sel = subprocess.run([str(exe), '--selftest'], capture_output=True, text=True,
                         env=env, timeout=600)
    summary = [l for l in sel.stdout.splitlines() if l.startswith('PC-KERNEL checks')]
    check('v180 the kernel self-tests with no Python available',
          sel.returncode == 0 and 'PC-KERNEL-OK' in sel.stdout,
          'rc=%d, %r' % (sel.returncode, summary[0] if summary else 'no summary line'))

    log = td / 'nopy.log'
    proc = subprocess.Popen([str(exe), '--serve', '127.0.0.1:0', str(log), 'wsq'],
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            env=env, text=True)
    try:
        banner = proc.stdout.readline() or ''
        m = re.search(r'listening on 127\.0\.0\.1:(\d+)', banner)
        port = int(m.group(1)) if m else 0
        check('v180 the kernel serves with no Python available', port > 0,
              'banner %r' % banner.strip()[:90])
        if port <= 0:
            return
        addr = '127.0.0.1:%d' % port

        def call(*argv):
            r = subprocess.run([str(exe), '--client', addr] + list(argv),
                               capture_output=True, text=True, env=env, timeout=60)
            return r.stdout.strip()

        r1 = call('LPUSH', 'wsq', 'alpha')
        r2 = call('LPUSH', 'wsq', 'beta')
        r3 = call('BRPOP', 'wsq', '1')
        r4 = call('DBSIZE')
        check('v180 a Python-free client drives a Python-free server',
              ':1' in r1 and ':2' in r2 and 'alpha' in r3 and ':1' in r4,
              'LPUSH %r / %r, BRPOP %r, DBSIZE %r' % (r1, r2, r3, r4))
    finally:
        proc.kill()
        proc.wait(timeout=10)

    from papercrane.unified import qlog_native as qn
    queue = qn.NativeQueue(log)
    left = [b.decode('utf-8', 'replace') for b in (queue.pop() for _ in range(len(queue)))]
    st = queue.stats()
    queue.close()
    check('v180 everything the Python-free run wrote replays afterwards',
          st['corrupt'] is False and left == ['beta'],
          '%d records replayed, %d items left %r'
          % (st['records_replayed'], len(left), left))


def _standalone():
    import tempfile
    from pathlib import Path

    td = Path(tempfile.mkdtemp(prefix='pc_v180_'))
    checks = []

    def check(name, cond, detail):
        checks.append(bool(cond))
        print(('OK   ' if cond else 'FAIL ') + name + ' -- ' + str(detail))

    run_v180_python_free(td, check)
    ok = sum(1 for c in checks if c)
    print('section 75 checks: %d/%d OK' % (ok, len(checks)))
    print('V180-OK' if ok == len(checks) else 'V180-FAIL')
    return 0 if ok == len(checks) else 1


if __name__ == '__main__':
    raise SystemExit(_standalone())
