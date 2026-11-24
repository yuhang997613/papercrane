# _sfe_v17_sections.py - papercrane.unified v1.7.0 selftest section:
# the v1.6.0 boundary list closed with measurements - a real lattice ML-KEM,
# production LMS parameters, multi-level QKD and PKCS#11 verification, real
# network-fault drills and the Kuramoto governor that drives allocation.


def run_v17_boundary_closure(td, check):
    """Section 49: every v1.6.0 boundary, re-verified end to end."""
    from papercrane.unified import mlkem as MK
    from papercrane.unified import netdrill as ND
    from papercrane.unified import pqlink as PQ
    from papercrane.unified import pqverify as PV
    from papercrane.unified.kuramoto_cont import KuramotoGovernor
    from papercrane.unified.pool import GlobalPool

    # ---- 1. real lattice ML-KEM: sizes, round trip, implicit rejection
    st = MK.selftest(rounds=3)
    check('v17 ml-kem round trip + implicit rejection',
          st['ok'] and st['round_trip'] and st['implicit_rejection'] and
          st['sizes']['ek'] == 800 and st['sizes']['dk'] == 1632,
          'ek=%d dk=%d ct=%d' % (st['sizes']['ek'], st['sizes']['dk'],
                                 MK.CT_BYTES))
    vf = MK.verify()
    check('v17 ml-kem ring/sampling/compression verified',
          vf['ok'] and vf['ring_mul_matches_naive'] and vf['uniform_ok'] and
          vf['cbd_ok'] and vf['compress_ok'] and vf['key_independence'],
          'chi2=%.0f cbd_var=%.3f err10=%s' % (vf['uniform_chi2'],
                                               vf['cbd_var'],
                                               vf['compress_max_err'][10]))
    be = PQ.backends()
    check('v17 ml-kem provider labelled honestly',
          isinstance(be.get('ml_kem'), str) and
          'self-implemented' in be['ml_kem'], str(be.get('ml_kem')))

    # ---- 2. the hybrid KEM really mixes the lattice KEM, and cannot be
    #         silently downgraded
    kem = PQ.HybridKem(qkd_bits=128)
    kp = kem.keypair()
    bnd = kem.encapsulate(kp)
    dec = kem.decapsulate(kp, bnd)
    check('v17 hybrid kem really mixes ml-kem',
          bool(bnd['pq_used']) and bnd['kem_alg'] == 'ML-KEM-512' and
          dec['matches'] and dec['pq_used'] and 'ML-KEM-512' in kp['alg'] and
          len(bnd['kem_ct']) // 2 == 768,
          'alg=%s ct=%dB' % (bnd['kem_alg'], len(bnd['kem_ct']) // 2))
    downgrade = False
    try:
        kem.decapsulate(kp['x25519_priv'], bnd)
    except Exception:
        downgrade = True
    tampered = dict(bnd)
    tampered['kem_ct'] = '00' * 768
    check('v17 hybrid kem refuses silent downgrade',
          downgrade and not kem.decapsulate(kp, tampered)['matches'])

    # ---- 3. LMS production parameters (h=10 -> 1024 one-time keys)
    prod = PV.lms_production(td / 'lmsprod')
    check('v17 lms production profile h=10',
          prod['ok'] and prod['max_signatures'] == 1024 and
          prod['height'] == 10 and prod['verified'] and
          prod['rejects_other_message'] and
          prod['used_after'] == prod['used_before'] + 1,
          'keygen=%.2fs sig=%dB idx=%d' % (prod['keygen_seconds'],
                                           prod['signature_bytes'],
                                           prod['used_after']))

    # ---- 4. QKD verified at every level we can actually reach here
    qk = PV.verify_qkd(runs=6, length=128)
    lv = qk['levels']
    check('v17 qkd multi-level internally verified',
          qk['ok'] and lv['protocol']['ok'] and lv['error_statistics']['ok']
          and lv['error_budget']['ok'] and lv['key_hygiene']['ok'] and
          lv['kem_integration']['ok'] and qk['hardware'] is False,
          'clean=%.4f eaves=%.4f rate=%.3f gap_ok=%s' %
          (lv['error_statistics']['clean_max'],
           lv['error_statistics']['eavesdrop_mean'],
           lv['error_budget']['rate_clean'],
           lv['error_statistics']['eavesdrop_detected']))

    # ---- 5. PKCS#11 verified against the standard's contract
    pk = PV.pkcs11_conformance()
    check('v17 pkcs11 token conformance',
          pk['ok'] and pk['passed'] == pk['checks'] and
          pk['levels_ok'] == pk['levels_total'] and pk['hardware'] is False,
          '%d/%d checks, %d/%d levels, hardware=%s' %
          (pk['passed'], pk['checks'], pk['levels_ok'], pk['levels_total'],
           pk['hardware']))

    # ---- 6. real network-fault drill: loss, partition, replay
    nd = ND.run_inprocess_drill(td / 'nd', nodes=3, msgs=4, loss=0.3,
                                retries=5)
    check('v17 multicast survives loss + partition + replay',
          nd['ok'] and nd['coverage'] == 1.0 and nd['dedupe_holds'] and
          nd['replay_refused'] and nd['partition_was_real'],
          'coverage=%.2f blocked=%d' %
          (nd['coverage'], sum(nd['partition_blocked_writes'].values())))
    g = ND.ReplayGuard(window=4)
    fresh = [g.accept('a', s) for s in range(1, 4)]
    dup_refused = g.accept('a', 2) is False
    for s in range(4, 60):
        g.accept('a', s)
    old_refused = g.accept('a', 20) is False
    check('v17 replay guard window is strict',
          all(fresh) and dup_refused and old_refused,
          'dup=%d stale=%d' % (g.stats()['refused_dup'],
                               g.stats()['refused_stale']))

    # ---- 7. the continuous controller drives the REAL allocation path
    p = GlobalPool(pcu_total=64)
    zones = sorted(u.uid for u in p.units.values()
                   if getattr(u, 'domain', None) == 'pcu')[:3]
    b = p.allocate({'pcu': 4}, owner='V17')
    b_n = (b['taken'] or [{}])[0].get('pcus')
    p.release(b['alloc'])
    p.set_zone_weights({zones[0]: 3.0, zones[1]: 0.5}, source='kuramoto')
    hi = p.allocate({'pcu': 4}, owner='V17', zone=zones[0])
    hi_t = (hi['taken'] or [{}])[0]
    p.release(hi['alloc'])
    lo = p.allocate({'pcu': 4}, owner='V17', zone=zones[1])
    lo_t = (lo['taken'] or [{}])[0]
    p.release(lo['alloc'])
    check('v17 kuramoto weights drive the real allocator',
          hi_t.get('pcus') == 12 and lo_t.get('pcus') == 2 and
          b_n == 4 and hi_t.get('weight_source') == 'kuramoto',
          'base=%s w3=%s w0.5=%s source=%s' %
          (b_n, hi_t.get('pcus'), lo_t.get('pcus'),
           hi_t.get('weight_source')))
    gov = KuramotoGovernor(p, zones=zones, target_r=0.9)
    loop = gov.run(steps=12, demand=2.0)
    check('v17 kuramoto governor closed loop on allocations',
          loop['authoritative'] and loop['allocations'] >= 12 and
          loop['r_end'] >= loop['r_start'] and
          gov.stats()['pool']['source'] == 'kuramoto',
          'r %.3f->%.3f allocs=%d K=%.2f' %
          (loop['r_start'], loop['r_end'], loop['allocations'],
           loop['coupling_end']))
