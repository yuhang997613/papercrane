# _sfe_v16_sections.py - papercrane.unified v1.6.0 selftest section:
# post-quantum link, hopping multicast, continuous Kuramoto, staged guard
# pipeline and the boundary deep-dives.


def run_v16_quantum_pipeline(td, check):
    """Section 48: quantum-base/PQ link + hop multicast + continuous
    Kuramoto + staged guard pipeline + boundary fixes."""
    import json as _j
    from pathlib import Path as _P
    import numpy as _np
    from papercrane.unified import Manager
    from papercrane.unified import ci as C
    from papercrane.unified import kms as K
    from papercrane.unified import pqlink as PQ
    from papercrane.unified.guardpipeline import GuardPipeline
    from papercrane.unified.kuramoto_cont import ContinuousKuramoto
    from papercrane.unified.multicast import HoppingMulticast
    from papercrane.unified.qc import probe_redis_store
    from papercrane.unified.redis_full import FullRedisServer
    from papercrane.unified.vector import HNSWIndex

    # ---- post-quantum link: honest backends + hash-based signatures
    be = PQ.backends()
    check('v16 pq backends reported honestly',
          be['sha256'] is True and be['x25519'] is True and
          be['quantum_base'] is not None and
          ('ml_kem' not in be or be['ml_kem'] in (None, 'unavailable') or
           isinstance(be['ml_kem'], str)),
          'ml_kem=%s quantum_base=%s' % (be.get('ml_kem'),
                                         be.get('quantum_base')))
    lms = PQ.LMS(height=3)
    pub, bundle = lms.keygen()
    sig, state = lms.sign(b'v16-message', bundle['state'])
    ok = PQ.LMS.verify(pub['root'], b'v16-message', sig)['ok']
    tampered = PQ.LMS.verify(pub['root'], b'other', sig)['ok']
    reuse = False
    try:
        lms.sign(b'replay', dict(state, index=0))
    except PQ.PqError:
        reuse = True
    check('v16 lms post-quantum signature',
          ok is True and tampered is False and reuse is True and
          pub['alg'] == 'LMS-SHA256',
          'alg=%s sigs=%d' % (pub['alg'], pub['max_signatures']))

    # ---- hybrid KEM with a real BB84 component
    kem = PQ.HybridKem(qkd_bits=256)
    kp = kem.keypair()
    bnd = kem.encapsulate(kp['x25519_pub'])
    dec = kem.decapsulate(kp['x25519_priv'], bnd)
    wrong = kem.decapsulate(kem.keypair()['x25519_priv'], bnd)
    # The eavesdropper signal is a SAMPLE STATISTIC, so its threshold has to be
    # derived from the sample size instead of being a round number.
    #
    # History (2026-10-09): this check used `n=128` and asserted
    # `intrusion_gap > 0.2`. Sifting keeps about half the photons, so the gap
    # averages over ~n/2 = 64 sifted bits and has standard error
    # sqrt(0.25*0.75/64) = 0.054. A 0.2 threshold therefore sits only ~0.9 SE
    # below the textbook 0.25 and failed on roughly one run in five -- which is
    # why a 594-check suite reported 593/594 on some runs and 594/594 on others
    # with no code change.
    #
    # It passed consistently before only because the OLD BB84 model biased the
    # intercept-resend QBER upward to 0.368 (its resend never re-prepared the
    # photon). Correcting that model (quantum_base/qkd.py, same day) removed the
    # bias and exposed the threshold as under-powered: the assertion had been
    # resting on a bug. Raising n restores the ability to make the strong claim,
    # and the floor is now stated at 4 standard errors.
    _n_probe = 1024
    q = PQ.quantum_neural_features(n=_n_probe)
    feats = q['features']
    _sifted = max(1, _n_probe // 2)
    _se = (0.25 * 0.75 / _sifted) ** 0.5
    _floor = round(4.0 * _se, 4)
    check('v16 hybrid kem (x25519 + bb84)',
          dec['matches'] is True and wrong['matches'] is False and
          feats.get('qber_clean') == 0.0 and
          (feats.get('intrusion_gap') or 0.0) > _floor and
          abs((feats.get('chsh') or 0) - 2.8284) < 0.01,
          'qber=%.3f gap=%.3f (floor %.3f = 4 SE over %d sifted) chsh=%.3f '
          'ent=%.3f' % (
              feats.get('qber_clean') if feats.get('qber_clean') is not None
              else -1,
              feats.get('intrusion_gap') if feats.get('intrusion_gap')
              is not None else -1,
              _floor, _sifted,
              feats.get('chsh') if feats.get('chsh') is not None else -1,
              feats.get('entropy') if feats.get('entropy') is not None else -1))
    m = Manager(td / 'v16')
    with m.as_user('ADMIN', 'admin'):
        r = m.repo('app')
        r.fs.write('a.txt', 'v1')
        r.commit('i')
    inj = PQ.neural_inject(m, 'guard', 'app:a.txt')
    check('v16 quantum neural injection',
          len(inj.get('quantum_vector') or []) == 5 and
          inj.get('quantum_features', {}).get('available') is True)

    # ---- global hopping multicast across three nodes
    srv = FullRedisServer().start()
    try:
        store, kind = probe_redis_store(srv.url)
        rt = Manager(td / 'mc1').redis(store=store, kind=kind)
        nodes = []
        got = {}
        for nid in ('mc-a', 'mc-b', 'mc-c'):
            mn = HoppingMulticast(rt, nid, ttl=3)
            got[nid] = []
            mn.subscribe('t', lambda e, nid=nid: got[nid].append(e))
            mn.register()
            nodes.append(mn)
        env = nodes[0].send('t', {'v': 42})
        for mn in nodes[1:]:
            mn.relay()
        for mn in nodes[1:]:
            mn.relay()
        tamper = dict(env)
        tamper['payload'] = {'v': 0}
        tamper['id'] = 'forged'
        rt.queue('pool-mc-mc-c').put(tamper)
        ref = nodes[2].relay()
        check('v16 hopping multicast global reach',
              got['mc-b'] and got['mc-c'] and
              got['mc-c'][0]['payload']['v'] == 42 and
              ref['refused'] >= 1 and
              nodes[0].stats()['central'] is False,
              'b=%d c=%d refused=%d' % (len(got['mc-b']), len(got['mc-c']),
                                        ref['refused']))
    finally:
        srv.stop()

    # ---- continuous Kuramoto scheduling
    low = ContinuousKuramoto(n=6, k_coupling=0.0, seed=3)
    r_low = low.run(steps=300)
    hi = ContinuousKuramoto(n=6, k_coupling=4.0, seed=3)
    r_hi = hi.run(steps=400)
    ctl = hi.control()
    dem = hi.to_scheduler_demand(8.0, zones=4)
    check('v16 continuous kuramoto control',
          r_low < 0.5 and r_hi > 0.9 and
          hi.smoothness_ratio(window=200) < 0.02 and
          0.9 < sum(ctl['weights']) / len(ctl['weights']) < 1.1 and
          len(dem) == 4 and all(x > 0 for x in dem),
          'r %.3f->%.3f steady=%.4f' % (r_low, r_hi,
                                        hi.smoothness_ratio(window=200)))

    # ---- staged guard pipeline
    g = m.guard()
    b = g.attach('file', 'app:a.txt', user='USER', protected=True)
    for i in range(3):
        r.fs.write('a.txt', 'v%d' % (i + 2))
        g.poll(b['id'])
    lms2, pub2, state2, sp2 = PQ.load_or_create(td / 'lms-pipe', height=3)
    mc = HoppingMulticast(m.redis(), 'pipe', ttl=2)
    pipe = GuardPipeline(m, multicast=mc, signer=lms2, sign_state=state2)
    dry = pipe.run(b['id'], dry_run=True)
    live = pipe.run(b['id'])
    order = list(('collect', 'features', 'neural', 'policy', 'decision',
                  'enforce', 'audit'))
    rows = [x for x in m.ledger().read(80)
            if isinstance(x, dict) and x.get('kind') == 'guard-pipeline']
    check('v16 staged guard pipeline',
          dry['stage_order'] == order and dry['ok'] is True and
          live['ok'] is True and
          live['decision'] in ('observe', 'alert', 'block') and
          live['audit']['chained'] is True and
          bool(live['audit'].get('pq_signature')) and bool(rows) and
          all(s.get('ms', 0) >= 0 for s in live['stages']),
          'decision=%s stages=%d' % (live['decision'],
                                     len(live['stages'])))
    broken = GuardPipeline(m, stages=('collect', 'features', 'neural'))

    def boom(*a, **k):
        raise RuntimeError('boom')
    broken._features = boom
    rec = broken.run(b['id'], dry_run=True)
    check('v16 pipeline short circuit + timing',
          rec['ok'] is False and rec['failed_stage'] == 'features' and
          rec['stage_order'] == ['collect', 'features'] and
          rec['ms'] >= 0 and pipe.stats()['runs'] >= 2)

    # ---- boundary deep-dives
    scan = C.dynamic_import_scan()
    guard = C.dynamic_import_guard(lambda: __import__('json'), allowed=())
    flagged = C.dynamic_import_guard(
        lambda: __import__('papercrane.unified.tui'), allowed=())
    check('v16 dynamic import guards',
          len(scan) >= 1 and guard['ok'] is True and
          flagged['ok'] is False and 'papercrane' in flagged['unexpected'],
          'constructs=%d' % len(scan))
    weak = False
    try:
        K.SoftHsm(root=td / 'h-weak', pin='1234')
    except K.KmsError:
        weak = True
    h = K.SoftHsm(root=td / 'h-strong', pin='Str0ng-Pin-1')
    st = h.stats()
    kid = h.generate('k')
    blob = h.wrap(kid, b'material' * 4)
    (td / 'h-strong' / 'hsm.keyfile').unlink()
    factor_ok = False
    try:
        K.SoftHsm(root=td / 'h-strong', pin='Str0ng-Pin-1').unwrap(blob)
    except K.KmsError:
        factor_ok = True
    locked = False
    K.SoftHsm(root=td / 'h-lock', pin='An0ther-Pin-2')
    for _ in range(6):
        try:
            K.SoftHsm(root=td / 'h-lock', pin='wrong-but-long-pin')
        except K.KmsError as e:
            locked = locked or ('locked' in str(e))
    check('v16 soft hsm hardening',
          weak is True and st['kdf'].startswith('scrypt') and
          st['second_factor'] is True and factor_ok is True and
          locked is True,
          'kdf=%s second_factor=%s locked=%s' % (st['kdf'],
                                                 st['second_factor'],
                                                 locked))
    conf = K.provider_conformance(K.SoftHsm(root=td / 'h-conf',
                                            pin='Conform-Pin-3'))

    class FakeHw:
        def generate(self, label='x', material=None):
            return 'hw-1'

        def wrap(self, key_id, data):
            import base64
            return base64.b64encode(b'HW:' + bytes(data)).decode()

        def unwrap(self, blob):
            import base64
            return base64.b64decode(blob)[3:]

        def rotate(self, material=None):
            return 'hw-2'
    conf2 = K.provider_conformance(FakeHw())
    check('v16 hsm provider conformance',
          conf['ok'] is True and conf2['ok'] is True and
          all(conf['checks'].get(k) is True for k in
              ('generate', 'wrap', 'unwrap', 'tamper_refused', 'rotate')))
    rng = _np.random.default_rng(6)
    X = _np.vstack([c0 + 0.2 * rng.normal(size=(40, 8))
                    for c0 in rng.normal(size=(3, 8))])
    ix = HNSWIndex(8, M=8, ef_construction=60)
    ix.add_batch([v for v in X], keys=['w%d' % i for i in range(len(X))])
    ix.save(td / 'widx', mmap=True)
    w = HNSWIndex.load(td / 'widx', writable=True)
    mid = X[0] * 0.5 + X[1] * 0.5
    w.append(mid, key='appended', meta={'src': 'append'})
    w.flush()
    back = HNSWIndex.load(td / 'widx')
    hits = [x['key'] for x in back.search(mid, k=3)]
    ro = HNSWIndex.load(td / 'widx')
    refused = False
    try:
        ro.append(X[2], key='nope')
    except Exception:
        refused = True
    check('v16 writable mmap index',
          w.writable() is True and 'appended' in hits and refused is True and
          getattr(w, '_save_error', None) is None,
          'hits=%s' % hits[:3])
