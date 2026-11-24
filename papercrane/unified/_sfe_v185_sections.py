# _sfe_v185_sections.py - papercrane.unified section 80: native service
# supervision (N6b). The kernel supervises PROCESSES with a restart policy and
# an optional probe, and no callback crosses back into the host language. The
# criteria are the ones decided for this stage: a crash is restarted and its
# exit code recorded, an exhausted policy STOPS restarting, a failing probe is
# treated as unhealthy, and every decision is logged with a sequence number.

ACT = {1: 'start', 2: 'restart', 3: 'unhealthy', 4: 'failed', 5: 'stopped'}
STATE = {0: 'stopped', 1: 'running', 2: 'failed'}


def _bind(lib):
    import ctypes
    lib.pc_kernel_svc_open.restype = ctypes.c_void_p
    lib.pc_kernel_svc_open.argtypes = []
    lib.pc_kernel_svc_register.restype = ctypes.c_int32
    lib.pc_kernel_svc_register.argtypes = [ctypes.c_void_p, ctypes.c_char_p,
                                           ctypes.c_char_p, ctypes.c_char_p,
                                           ctypes.c_uint32]
    lib.pc_kernel_svc_probe.restype = ctypes.c_int32
    lib.pc_kernel_svc_probe.argtypes = [ctypes.c_void_p, ctypes.c_char_p,
                                        ctypes.c_char_p, ctypes.c_char_p]
    lib.pc_kernel_svc_tick.restype = ctypes.c_int32
    lib.pc_kernel_svc_tick.argtypes = [ctypes.c_void_p]
    lib.pc_kernel_svc_state.restype = ctypes.c_int32
    lib.pc_kernel_svc_state.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_void_p]
    lib.pc_kernel_svc_stop.restype = ctypes.c_int32
    lib.pc_kernel_svc_stop.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
    lib.pc_kernel_svc_log_len.restype = ctypes.c_uint64
    lib.pc_kernel_svc_log_len.argtypes = [ctypes.c_void_p]
    lib.pc_kernel_svc_log_get.restype = ctypes.c_int32
    lib.pc_kernel_svc_log_get.argtypes = [ctypes.c_void_p, ctypes.c_uint64, ctypes.c_void_p]
    lib.pc_kernel_svc_running.restype = ctypes.c_uint64
    lib.pc_kernel_svc_running.argtypes = [ctypes.c_void_p]
    lib.pc_kernel_svc_close.restype = ctypes.c_int32
    lib.pc_kernel_svc_close.argtypes = [ctypes.c_void_p]


def run_v185_service_supervision(td, check):
    import ctypes
    import time
    from pathlib import Path

    from papercrane.unified import policy_sandbox as ps
    from papercrane.unified import resp2_client as rc

    lib = ps._load()
    if lib is None:
        check('v185 native supervisor is reachable', False, ps.load_error())
        return
    _bind(lib)
    exe = str(Path(__file__).resolve().parents[2] / 'rust' / 'pc_kernel'
              / 'target' / 'release' / 'pckernel.exe')
    td = Path(td)
    port = rc.free_port()
    sup = lib.pc_kernel_svc_open()

    def state(name):
        out = (ctypes.c_uint64 * 4)()
        if lib.pc_kernel_svc_state(sup, name.encode(), out) != 4:
            raise RuntimeError('no such service %s' % name)
        return {'state': STATE.get(out[0], out[0]), 'restarts': out[1],
                'last_exit': out[2], 'probe_failures': out[3]}

    def log():
        n = int(lib.pc_kernel_svc_log_len(sup))
        entries = []
        for i in range(n):
            vals = (ctypes.c_uint64 * 3)()
            if lib.pc_kernel_svc_log_get(sup, i, vals) != 3:
                break
            entries.append((vals[0], ACT.get(vals[1], vals[1]), vals[2]))
        return entries

    log_path = td / 'svc_queue.log'
    ok_reg = lib.pc_kernel_svc_register(sup, b'queue', exe.encode(),
                                        ('--serve 127.0.0.1:%d %s wsq'
                                         % (port, log_path)).encode(), 2)
    lib.pc_kernel_svc_probe(sup, b'queue', exe.encode(),
                            ('--client 127.0.0.1:%d PING' % port).encode())
    lib.pc_kernel_svc_tick(sup)
    time.sleep(0.4)
    lib.pc_kernel_svc_tick(sup)
    st = state('queue')
    check('v185 the kernel starts a service and keeps it up while it answers probes',
          ok_reg == 1 and st['state'] == 'running' and st['probe_failures'] == 0
          and st['restarts'] == 0,
          'service queue: state %s, restarts %d, probe failures %d (probe is the'
          ' native client asking the native server for PING)'
          % (st['state'], st['restarts'], st['probe_failures']))

    lib.pc_kernel_svc_register(sup, b'crasher', b'cmd.exe', b'/c exit 3', 2)
    for _ in range(6):
        lib.pc_kernel_svc_tick(sup)
        time.sleep(0.05)
    cr = state('crasher')
    check('v185 a crashing service is restarted and its exit code is recorded',
          cr['restarts'] == 2 and cr['last_exit'] == 3,
          'restarts %d, last exit %d' % (cr['restarts'], cr['last_exit']))
    check('v185 an exhausted restart policy stops restarting instead of looping',
          cr['state'] == 'failed',
          'after %d restarts the service is %s; further ticks leave it there'
          % (cr['restarts'], cr['state']))
    before = cr['restarts']
    for _ in range(4):
        lib.pc_kernel_svc_tick(sup)
    after = state('crasher')
    check('v185 a failed service is not restarted again',
          after['restarts'] == before and after['state'] == 'failed',
          'restarts stayed at %d across four more supervision rounds' % after['restarts'])

    lib.pc_kernel_svc_register(sup, b'sleeper', b'ping', b'-n 6 127.0.0.1', 3)
    lib.pc_kernel_svc_probe(sup, b'sleeper', b'cmd.exe', b'/c exit 1')
    lib.pc_kernel_svc_tick(sup)
    time.sleep(0.3)
    lib.pc_kernel_svc_tick(sup)
    sl = state('sleeper')
    check('v185 a failing probe is treated as unhealthy and triggers a restart',
          sl['probe_failures'] >= 1 and sl['restarts'] >= 1,
          'probe failures %d, restarts %d, state %s'
          % (sl['probe_failures'], sl['restarts'], sl['state']))

    entries = log()
    seqs = [e[0] for e in entries]
    kinds = set(e[1] for e in entries)
    check('v185 every supervision decision is logged with a sequence number',
          len(entries) > 0 and seqs == sorted(seqs) and len(set(seqs)) == len(seqs)
          and {'start', 'restart'} <= kinds,
          '%d decisions, strictly increasing sequence numbers, kinds %s'
          % (len(entries), sorted(kinds)))

    lib.pc_kernel_svc_stop(sup, b'queue')
    check('v185 stopping a service is also a logged decision',
          state('queue')['state'] == 'stopped' and log()[-1][1] == 'stopped',
          'queue is %s and the last decision is %r'
          % (state('queue')['state'], log()[-1]))
    lib.pc_kernel_svc_close(sup)


def _standalone():
    import tempfile
    from pathlib import Path

    td = Path(tempfile.mkdtemp(prefix='pc_v185_'))
    checks = []

    def check(name, cond, detail):
        checks.append(bool(cond))
        print(('OK   ' if cond else 'FAIL ') + name + ' -- ' + str(detail))

    run_v185_service_supervision(td, check)
    ok = sum(1 for c in checks if c)
    print('section 80 checks: %d/%d OK' % (ok, len(checks)))
    print('V185-OK' if ok == len(checks) else 'V185-FAIL')
    return 0 if ok == len(checks) else 1


if __name__ == '__main__':
    raise SystemExit(_standalone())
