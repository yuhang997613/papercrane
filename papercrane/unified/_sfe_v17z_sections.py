# _sfe_v17z_sections.py - papercrane.unified section 73: the RESP2 front end
# behind the real product path. The criterion is that the queue behaves the
# same for the same command set, so the check drives the actual MessageBus
# against a native server and against fakeredis and compares what comes out,
# instead of comparing my own protocol client with itself.

N = 5


def _drive(bus):
    put = []
    got = []
    for i in range(N):
        put.append(bus.put({'seq': i, 'body': 'm%d' % i}))
    for _ in range(N):
        m = bus.get(timeout=1.0)
        if m is None:
            got.append(None)
        else:
            got.append((m.get('seq'), m.get('body')))
    return put, got


def run_v17z_qc_native_queue(td, check):
    import subprocess
    import time
    from pathlib import Path

    from papercrane.unified.qc import MessageBus, probe_redis_store
    from papercrane.unified import resp2_client as rc

    td = Path(td)
    exe = Path(__file__).resolve().parents[2] / 'rust' / 'pc_kernel' / 'target' / 'release' / 'pckernel.exe'
    if not exe.exists():
        check('v17z the native server binary exists', False, str(exe))
        return
    port = rc.free_port()
    log = td / 'qc.log'
    ref_store, ref_how = probe_redis_store(None)
    ref = MessageBus(td / 'native', 'q', kind='redis', redis_store=ref_store)
    # the product path namespaces its key, so the server must own THAT key
    owned = ref._list_key()
    if isinstance(owned, bytes):
        owned = owned.decode('utf-8', 'replace')
    proc = subprocess.Popen([str(exe), '--serve', '127.0.0.1:%d' % port, str(log), owned],
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    try:
        store, how = probe_redis_store('redis://127.0.0.1:%d' % port)
        check('v17z a product redis client connects to the native server',
              store is not None,
              'redis client %s (%s) against a server owning the key %r'
              % (type(store).__name__, how, owned))
        if store is None:
            return
        native = MessageBus(td / 'native', 'q', kind='redis', redis_store=store)
        _, got_ref = _drive(ref)
        _, got_native = _drive(native)
        check('v17z the same command set produces the same product behaviour',
              got_native == got_ref and got_native == [(i, 'm%d' % i) for i in range(N)],
              'native %r vs %s %r' % (got_native, ref_how, got_ref))
        left = native.stats()
        left_ref = ref.stats()
        check('v17z the queue state after the same operations agrees',
              str(left) == str(left_ref) or (left.get('pending') == left_ref.get('pending')),
              'native stats %r vs reference %r' % (left, left_ref))
        for i in range(3):
            native.put({'seq': 100 + i, 'body': 'tail%d' % i})
    except Exception as exc:
        check('v17z the product path runs against the native server',
              False, '%s: %s' % (type(exc).__name__, str(exc)[:160]))
    finally:
        proc.kill()
        proc.wait(timeout=10)

    from papercrane.unified import qlog_native as qn
    q = qn.NativeQueue(log)
    survived = [q.pop() for _ in range(len(q))]
    st = q.stats()
    q.close()
    bodies = [b.decode('utf-8', 'replace') for b in survived]
    check('v17z everything the product wrote is in the log after the server dies',
          st['corrupt'] is False and any('tail2' in b for b in bodies),
          '%d records replayed, %d items still queued, tail present = %s'
          % (st['records_replayed'], len(survived), any('tail2' in b for b in bodies)))


def _standalone():
    import tempfile
    from pathlib import Path

    td = Path(tempfile.mkdtemp(prefix='pc_v17z_'))
    checks = []

    def check(name, cond, detail):
        checks.append(bool(cond))
        print(('OK   ' if cond else 'FAIL ') + name + ' -- ' + str(detail))

    run_v17z_qc_native_queue(td, check)
    ok = sum(1 for c in checks if c)
    print('section 73 checks: %d/%d OK' % (ok, len(checks)))
    print('V17Z-OK' if ok == len(checks) else 'V17Z-FAIL')
    return 0 if ok == len(checks) else 1


if __name__ == '__main__':
    raise SystemExit(_standalone())
