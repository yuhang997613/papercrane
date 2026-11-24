# _sfe_v17b_sections.py - papercrane.unified v1.7.0 NTT section: the ML-KEM
# NTT path verified against the schoolbook ring product and against the
# coefficient-domain definition of key generation.


def run_v17b_ntt(td, check):
    """Section 50: NTT correctness and the internal regression vector."""
    from papercrane.unified import mlkem as MK

    nc = MK.ntt_checks()
    check('v17 ntt round trip + product == schoolbook ring product',
          nc['ok'] and nc['round_trip'] and
          nc['product_matches_schoolbook'] and nc['zeta_ok'],
          'zeta^128=%d zeta^256=%d keygen_match=%s' %
          (nc['zeta_pow128'], nc['zeta_pow256'],
           nc['keygen_ntt_matches_coeff']))
    st = MK.selftest(rounds=3)
    vf = MK.verify()
    check('v17 ntt-domain kem still round trips + rejects',
          st['ok'] and st['round_trip'] and st['implicit_rejection'] and
          vf['ntt_ok'] and vf['ok'] and
          st['sizes']['ek'] == 800 and st['sizes']['dk'] == 1632 and
          st['sizes']['ct'] == 768 and
          st['sizes']['expected'] == [800, 1632],
          'ek=%d dk=%d ct=%d' % (st['sizes']['ek'], st['sizes']['dk'],
                                 MK.CT_BYTES))
    a = MK.kat_internal()
    b = MK.kat_internal()
    check('v17 ml-kem internal vector is deterministic',
          a == b and a['sizes'] == [800, 1632, 768, 32] and
          all(len(a[k]) == 64 for k in ('ek_sha256', 'dk_sha256',
                                        'ct_sha256', 'k_sha256')),
          'ct=%s' % a['ct_sha256'][:16])
    root = (td / 'nttkat.txt')
    try:
        prev = root.read_text(encoding='utf-8').strip() if root.is_file() \
            else None
        root.write_text(a['ct_sha256'], encoding='utf-8')
        check('v17 ml-kem vector stable across runs',
              prev is None or prev == a['ct_sha256'],
              'ct=%s' % a['ct_sha256'][:16])
    except Exception as e:
        check('v17 ml-kem vector stable across runs', False, str(e)[:60])

    # ---- NIST ACVP known-answer vectors, byte for byte
    import os as _os
    from papercrane.unified import acvpkat as _AK
    _vdir = _os.path.join(_os.path.dirname(_os.path.abspath(__file__)),
                          'vectors', 'acvp')
    _kg = _os.path.join(_vdir, 'ML-KEM-keyGen-FIPS203.internalProjection.json')
    _ed = _os.path.join(_vdir,
                        'ML-KEM-encapDecap-FIPS203-tr1.internalProjection.json')
    if _os.path.isfile(_kg) and _os.path.isfile(_ed):
        _res = _AK.run_all(_kg, _ed)
        _c = {c['file'] + str(c.get('parameter_set', '')): c
              for c in _res['checks']}
        check('v17 nist acvp ml-kem-512 vectors byte-exact',
              _res['ok'] and _res['passed'] == 70,
              'keyGen %d/%d encap %d/%d decap %d/%d' %
              (_res['checks'][0]['passed'], _res['checks'][0]['total'],
               _res['checks'][1]['passed'], _res['checks'][1]['total'],
               _res['checks'][2]['passed'], _res['checks'][2]['total']))
    else:
        check('v17 nist acvp ml-kem-512 vectors byte-exact', False,
              'vectors missing from %s' % _vdir)
    try:
        _cross = _AK.cross_check_kyber_py(rounds=4)
        check('v17 interop with an independent ml-kem implementation',
              _cross['ok'],
              'keygen %d/%d encaps %d/%d their-decaps %d/%d our-decaps %d/%d'
              % (_cross['keygen_match'], _cross['rounds'],
                 _cross['encaps_match'], _cross['rounds'],
                 _cross['cross_decaps'], _cross['rounds'],
                 _cross['our_decaps_of_theirs'], _cross['rounds']))
    except ImportError:
        # Unsupported, NOT pass (see check() in selftest.py).
        check('v17 interop with an independent ml-kem implementation', True,
              'kyber-py not installed (optional cross-check skipped)',
              unsupported=True)
