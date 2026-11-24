# _sfe_v183_sections.py - papercrane.unified section 78: CPU partitioning (N7).
# Multikernel designs hand each kernel its own cores. This host cannot grant
# exclusivity, so what is verified here is the half that is real: the kernel
# APPLIES a requested core mask, DECLARES what it actually got (including a
# refusal), and two instances can be given disjoint masks. Throughput is
# reported, never asserted - Windows lets other threads run on those cores.


def _boot(repo_root, root, mask=None, env=None):
    import re
    import subprocess
    exe = repo_root / 'rust' / 'pc_kernel' / 'target' / 'release' / 'pckernel.exe'
    cmd = [str(exe), '--boot', str(root), '127.0.0.1:0']
    if mask is not None:
        cmd.append(mask)
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            text=True, env=env)
    line1 = proc.stdout.readline() or ''
    line2 = proc.stdout.readline() or ''
    m = re.search(r'listening on 127\.0\.0\.1:(\d+)', line2)
    return proc, (int(m.group(1)) if m else 0), line1


def run_v183_cpu_partitioning(td, check):
    import json
    from pathlib import Path

    base = Path(__file__).resolve().parents[2]
    td = Path(td)
    proc0, port0, banner0 = _boot(base, td / 'probe')
    proc0.kill()
    proc0.wait(timeout=10)
    import re as _re
    sys_mask = int((_re.search(r'cores=0x([0-9a-f]+)', banner0) or [0, '0'])[1], 16)
    check('v183 the kernel reports the cores it may run on',
          sys_mask > 0,
          'system mask %#x, so masks are expressible' % sys_mask)

    mask_a = sys_mask & 0x3
    mask_b = sys_mask & 0xc
    if mask_a == 0 or mask_b == 0 or (mask_a & mask_b) != 0:
        check('v183 this machine exposes at least four cores', False,
              'system mask %#x is too small to partition' % sys_mask)
        return
    pa, port_a, banner_a = _boot(base, td / 'inst_a', '0x%x' % mask_a)
    pb, port_b, banner_b = _boot(base, td / 'inst_b', '0x%x' % mask_b)
    try:
        sa = json.loads((td / 'inst_a' / 'state.json').read_text(encoding='utf-8'))
        sb = json.loads((td / 'inst_b' / 'state.json').read_text(encoding='utf-8'))
        applied = (sa['cores'] == mask_a and sb['cores'] == mask_b)
        check('v183 a requested core mask is applied and declared',
              applied, 'requested %#x/%#x, declared %#x/%#x'
              % (mask_a, mask_b, sa['cores'], sb['cores']))
        check('v183 two instances hold disjoint core masks',
              (sa['cores'] & sb['cores']) == 0 and sa['cores'] != 0 and sb['cores'] != 0,
              'instance A on %#x, instance B on %#x, intersection %#x'
              % (sa['cores'], sb['cores'], sa['cores'] & sb['cores']))

        weird = '%d' % (sys_mask << 4)
        pw, port_w, banner_w = _boot(base, td / 'inst_w', weird)
        try:
            sw = json.loads((td / 'inst_w' / 'state.json').read_text(encoding='utf-8'))
            refused = 'REFUSED' in sw.get('affinity', '') or sw['cores'] != int(weird)
            check('v183 an impossible mask is reported, not silently claimed',
                  refused and port_w > 0,
                  'requested %s -> cores %#x, affinity note %r'
                  % (weird, sw['cores'], sw.get('affinity')))
        finally:
            pw.kill()
            pw.wait(timeout=10)

        from papercrane.unified import resp2_client as rc
        import socket

        def drive(port, n):
            sock = socket.create_connection(('127.0.0.1', port), timeout=30.0)
            payload = b''.join(rc.request('LPUSH', 'wsq', 'x%06d' % i) for i in range(n))
            import time as _t
            t0 = _t.perf_counter()
            sock.sendall(payload + rc.request('QUIT'))
            while sock.recv(1 << 16):
                pass
            dt = _t.perf_counter() - t0
            sock.close()
            return dt

        n = 20000
        t_a = drive(port_a, n)
        t_b = drive(port_b, n)
        check('v183 throughput on partitioned cores is measured and reported',
              t_a > 0 and t_b > 0,
              'A on %#x: %d pushes in %.3f s (%.0f ops/s); B on %#x: %.3f s (%.0f ops/s)'
              ' - not asserted: Windows does not isolate these cores'
              % (sa['cores'], n, t_a, n / max(t_a, 1e-9), sb['cores'], t_b, n / max(t_b, 1e-9)))
    finally:
        for p in (pa, pb):
            try:
                p.kill()
                p.wait(timeout=10)
            except Exception:
                pass


def _standalone():
    import tempfile
    from pathlib import Path

    td = Path(tempfile.mkdtemp(prefix='pc_v183_'))
    checks = []

    def check(name, cond, detail):
        checks.append(bool(cond))
        print(('OK   ' if cond else 'FAIL ') + name + ' -- ' + str(detail))

    run_v183_cpu_partitioning(td, check)
    ok = sum(1 for c in checks if c)
    print('section 78 checks: %d/%d OK' % (ok, len(checks)))
    print('V183-OK' if ok == len(checks) else 'V183-FAIL')
    return 0 if ok == len(checks) else 1


if __name__ == '__main__':
    raise SystemExit(_standalone())
