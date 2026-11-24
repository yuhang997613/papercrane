# _sfe_v17d_sections.py - papercrane.unified v1.7.0 closing section: the
# three ML-KEM parameter sets against the NIST ACVP vectors (including the
# key-check groups) and the state-level QKD chain with Cascade and Toeplitz
# privacy amplification.


def run_v17d_sets_and_qkd(td, check):
    """Section 52: all parameter sets + real post-processing."""
    import os
    from papercrane.unified import acvpkat as AK
    from papercrane.unified import mlkem as MK
    from papercrane.unified import qkd_core as Q

    vdir = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                        'vectors', 'acvp')
    kg = os.path.join(vdir, 'ML-KEM-keyGen-FIPS203.internalProjection.json')
    ed = os.path.join(vdir,
                      'ML-KEM-encapDecap-FIPS203-tr1.internalProjection.json')
    names = ('ML-KEM-512', 'ML-KEM-768', 'ML-KEM-1024')
    if os.path.isfile(kg) and os.path.isfile(ed):
        tot = passd = 0
        detail = []
        for name in names:
            r = AK.run_all(kg, ed, name)
            tot += r['total']
            passd += r['passed']
            detail.append('%s %d/%d' % (name.split('-')[-1], r['passed'],
                                        r['total']))
        check('v17 all three ml-kem sets byte-exact vs nist acvp',
              tot == 210 and passd == tot, ' '.join(detail))
        agreed = sup = 0
        for name in names:
            kc = AK.run_keychecks(ed, name)
            agreed += kc['agreed']
            sup += kc['supported']
        check('v17 acvp key-check groups agree where fips 203 defines them',
              agreed == sup and sup >= 45,
              'agreed %d/%d supported; noisy-linear-system class reported '
              'unsupported' % (agreed, sup))
    else:
        check('v17 all three ml-kem sets byte-exact vs nist acvp', False,
              'vectors missing')
        check('v17 acvp key-check groups agree where fips 203 defines them',
              False, 'vectors missing')
    sets = {MK.SET_NAME[k]: MK.selftest(rounds=2, k=k)['ok']
            for k in (2, 3, 4)}
    check('v17 ml-kem 512/768/1024 all round trip + reject',
          all(sets.values()), str(sets))

    q = Q.verify_qkd(runs=4, length=256)
    lv = q['levels']
    check('v17 state-level bb84: intercept-resend shows qber 0.25',
          q['ok'] and lv['intercept_resend_detection']['clean_quiet'] and
          lv['intercept_resend_detection']['eve_detected'] and
          lv['intercept_resend_detection']['eve_near_quarter'],
          'clean %.4f eve %.4f (threshold %.2f) sifted %s' %
          (lv['intercept_resend_detection']['clean_qber_mean'],
           lv['intercept_resend_detection']['eve_qber_mean'],
           Q.QBER_THRESHOLD,
           lv['state_preparation']['mean_sifted']))
    l3 = lv['cascade_and_toeplitz']
    check('v17 cascade reconciliation + toeplitz amplification',
          l3['ok'] and l3['errors_after'] == 0 and
          l3['amplification_implemented'] and l3['keys_match'],
          'errors %d->%d leaked %d key %d bits' %
          (l3['errors_before'], l3['errors_after'], l3['leaked_bits'],
           l3['amplified_bits']))
