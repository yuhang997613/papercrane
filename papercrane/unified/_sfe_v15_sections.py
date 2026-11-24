# _sfe_v15_sections.py - papercrane.unified v1.5.0 selftest section:
# regression checks for the defect sweep (D1-D6b).


def run_v15_defects(td, check):
    """Section 47: regression tests for every swept defect."""
    import base64 as _b64
    import inspect as _ins
    import json as _j
    import sys as _sys
    from pathlib import Path as _P
    import numpy as _np
    from papercrane.unified import cli as C
    from papercrane.unified import govern as G
    from papercrane.unified import kms as K
    from papercrane.unified import redis_global as RG
    from papercrane.unified.qc import probe_redis_store
    from papercrane.unified.redis_full import (FullRedisServer,
                                               FullRedisClient)
    from papercrane.unified.vector import HNSWIndex

    # ---- D0: no module-attribute use without an import (the defect class
    #          that silently disabled ACL persistence: json was used but
    #          never imported, and the failure was swallowed)
    from papercrane.unified import ci as _ci
    missing_imports = _ci._missing_module_imports()
    check('D0 no missing module imports',
          not missing_imports, str(missing_imports[:4]))

    # ---- D1: every declared CLI subcommand is really implemented
    src = _ins.getsource(C._cmd_devops)
    missing = [s for s in sorted(C.SUBS.get('devops', set()))
               if ("'" + s + "'") not in src]
    check('D1 cli devops subs implemented', not missing, str(missing))
    rc = C.main(['devops', 'coverage', '5', '--store', str(td / 'cli')])
    rc2 = C.main(['devops', 'matrix', '--store', str(td / 'cli')])
    check('D1b cli devops commands run',
          rc == 0 and rc2 == 0)

    # ---- D2: RedisRuntime iterates with SCAN, not blocking KEYS
    keyspace_src = _ins.getsource(RG.RedisRuntime.keyspace)
    iter_src = _ins.getsource(RG.RedisRuntime._iter_keys)
    srv = FullRedisServer().start()
    try:
        store, kind = probe_redis_store(srv.url)
        m = __import__('papercrane.unified', fromlist=['Manager']).Manager(
            td / 'scan')
        rt = m.redis(store=store, kind=kind)
        for i in range(12):
            rt.queue('q%d' % i).put({'i': i})
        ks = rt.keyspace()
        check('D2 redis runtime scan-based',
              'scan_iter' in iter_src and ('.keys(' not in keyspace_src) and
              len(ks) >= 12,
              'keys=%d' % len(ks))
        g = rt.globals()
        flushed = rt.flush_scope()
        check('D2b globals + flush scope',
              g['queues'] and flushed >= 1 and rt.keyspace() == [])
    finally:
        srv.stop()

    # ---- D3: ACL survives a restart + key patterns cover more commands
    acl = td / 'acl.json'
    s1 = FullRedisServer(acl_path=acl).start()
    c1 = FullRedisClient(host=s1.host, port=s1.port)
    c1.execute('ACL', 'SETUSER', 'bob', '>pw', 'ON', '+get', '+set',
               '+del', '+hset', '+mset', '~ns:*')
    s1.stop()
    s2 = FullRedisServer(acl_path=acl).start()
    try:
        check('D3a acl persisted across restart',
              'bob' in s2.acl_users() and acl.is_file() and
              s2.acl_error is None and
              acl.stat().st_size > 40)
        u = FullRedisClient(host=s2.host, port=s2.port)
        u.execute('AUTH', 'bob', 'pw')
        u.set('ns:ok', 'v')
        outside = []
        for cmd in (['DEL', 'other:k'], ['HSET', 'other:h', 'f', '1'],
                    ['MSET', 'ns:a', '1', 'other:b', '2'],
                    ['SET', 'elsewhere', 'x']):
            try:
                u.execute(*cmd)
                outside.append(cmd[0])
            except Exception:
                pass
        check('D3b acl key patterns enforced widely',
              u.get('ns:ok') == b'v' and not outside, str(outside))
    finally:
        s2.stop()

    # ---- D4: mmap-backed index persistence
    rng = _np.random.default_rng(4)
    X = _np.vstack([c0 + 0.25 * rng.normal(size=(150, 12))
                    for c0 in rng.normal(size=(4, 12))])
    ix = HNSWIndex(12, M=12, ef_construction=80)
    ix.add_batch([v for v in X], keys=['m%d' % i for i in range(len(X))])
    ix.save(td / 'mmap-idx', mmap=True)
    ix2 = HNSWIndex.load(td / 'mmap-idx')
    a = [r['key'] for r in ix.search(X[3], k=5)]
    b = [r['key'] for r in ix2.search(X[3], k=5)]
    check('D4 hnsw mmap persistence',
          a == b and getattr(ix2, '_mmap', None) is not None and
          ix2._matrix() is ix2._mmap,
          'keys match=%s' % (a == b))

    # ---- D5: SoftHsm material encrypted at rest under the PIN
    h = K.SoftHsm(root=td / 'hsm15', pin='Pin-15-Strong')
    kid = h.generate('k15')
    store = _j.loads((td / 'hsm15' / 'hsm-keys.json').read_text(
        encoding='utf-8'))
    enc = str(store['keys'][kid]['material'])
    wrong_pin = False
    try:
        K.SoftHsm(root=td / 'hsm15', pin='not-the-pin')
    except K.KmsError:
        wrong_pin = True
    blob = h.wrap(kid, b'z' * 32)   # SoftHsm order: (key_id, plaintext)
    check('D5 soft hsm encrypted at rest',
          enc.startswith('ENC1:') and wrong_pin and
          h.unwrap(blob) == b'z' * 32 and h.stats()['encrypted_at_rest']
          is True)

    # ---- D6: injectable hardware provider + KMS-backed chain signing
    class FakeHsm:
        def __init__(self):
            self.ops = []
            self.key = b'fake-hardware-key-32-bytes-long!'

        def generate(self, label='x', material=None):
            self.ops.append('generate')
            return 'hw-k1'

        def wrap(self, key_id, data):
            self.ops.append('wrap')
            return _b64.b64encode(b'HW:' + bytes(data)).decode()

        def unwrap(self, blob):
            self.ops.append('unwrap')
            raw = _b64.b64decode(blob)
            return raw[3:] if raw.startswith(b'HW:') else raw

        def rotate(self, material=None):
            self.ops.append('rotate')
            return 'hw-k2'

    kh = K.HsmKms(soft_root=td / 'hsm-hw')
    before = kh.stats()['backend']
    kh.set_hardware_provider(FakeHsm())
    st = kh.stats()
    wrapped = kh.wrap(b'payload-hw', key_id='hw-k1')
    check('D6 hardware provider injection',
          before == 'software-hsm' and st['backend'] == 'hardware-hsm' and
          st['hardware'] is True and kh.unwrap(wrapped) == b'payload-hw' and
          kh.rotate() == 'hw-k2')
    kh.set_hardware_provider(None)
    check('D6b provider detach falls back',
          kh.stats()['backend'] == 'software-hsm')
    G.append_chained(__import__('papercrane.unified',
                                fromlist=['Manager']).Manager(td / 'chain'),
                     'kms', 'unit', 'x')
    chain = td / 'chain' / 'audit-chain.jsonl'
    sig = G.sign_chain(chain, kms=K.SoftHsm(root=td / 'hsm15',
                                            pin='Pin-15-Strong'))
    ver = G.verify_chain_signature(chain,
                                   kms=K.SoftHsm(root=td / 'hsm15',
                                                 pin='Pin-15-Strong'))
    check('D6c kms-backed chain signature',
          sig.get('ok') is not False and sig.get('key_backend') ==
          'software-hsm' and ver['ok'] is True and ver['chain_ok'] is True,
          'alg=%s backend=%s' % (sig.get('alg'), sig.get('key_backend')))
