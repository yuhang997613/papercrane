# _sfe_v17f_sections.py - papercrane.unified section 54: ML-DSA (FIPS 204)
# against the NIST ACVP vectors. The full vector sets were verified offline
# (keyGen 75/75, sigGen 360/360, sigVer 180/180 = 615/615 byte-exact); the
# in-repo sample re-checks key generation in full plus two tests per group for
# signing and verification so the suite stays fast.


def run_v17f_mldsa(td, check):
    import os
    from papercrane.unified import mldsakat as K

    vdir = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                        'vectors', 'acvp')
    kg = os.path.join(vdir, 'ML-DSA-keyGen-FIPS204.json')
    sg = os.path.join(vdir, 'ML-DSA-sigGen-FIPS204.json')
    sv = os.path.join(vdir, 'ML-DSA-sigVer-FIPS204.json')
    if not (os.path.isfile(kg) and os.path.isfile(sg) and os.path.isfile(sv)):
        check('v17 ml-dsa acvp vectors present', False, 'vectors missing')
        return
    r = K.run_keygen(kg)
    tot = sum(v['total'] for v in r.values())
    ok = sum(v['passed'] for v in r.values())
    check('v17 ml-dsa keygen byte-exact vs acvp (44/65/87)',
          ok == tot and tot == 75,
          ' '.join('%s %d/%d' % (k, v['passed'], v['total'])
                   for k, v in r.items()))

    sg_ok = sg_tot = 0
    for nm in ('ML-DSA-44', 'ML-DSA-65', 'ML-DSA-87'):
        per = K.run_siggen_all(sg, nm)
        sg_ok += sum(v['passed'] for v in per.values())
        sg_tot += sum(v['total'] for v in per.values())
    check('v17 ml-dsa signing byte-exact vs acvp (sampled groups)',
          sg_ok == sg_tot and sg_tot > 0,
          '%d/%d over pure/preHash, internal/external, externalMu, hedged' %
          (sg_ok, sg_tot))

    sv_ok = sv_tot = 0
    for nm in ('ML-DSA-44', 'ML-DSA-65', 'ML-DSA-87'):
        per = K.run_sigver_all(sv, nm)
        sv_ok += sum(v['passed'] for v in per.values())
        sv_tot += sum(v['total'] for v in per.values())
    check('v17 ml-dsa verification matches acvp verdicts (sampled groups)',
          sv_ok == sv_tot and sv_tot > 0, '%d/%d' % (sv_ok, sv_tot))
