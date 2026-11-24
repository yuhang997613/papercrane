# _sfe_v17l_sections.py - papercrane.unified section 60: the audit chain signs
# with the constant-time back end when one is built, and says plainly when it
# is not.


def run_v17l_ct_preference(td, check):
    from papercrane.unified import pqlink as PQ

    st = PQ.ct_status()
    keys = PQ.mldsa_keypair(td / 'ct', 'audit')
    rec = PQ.sign_record(b'ct-record', None, keys, prefer_ct=True)
    check('v17 audit signing uses the constant-time back end when built',
          bool(rec.get('ct')) == bool(st['mldsa_ct']) and
          rec.get('ct_note') == st['note'],
          'ct=%s (%s)' % (rec.get('ct'), st['note']))

    # sign_record signs with context b'pc-audit', so verification has to use
    # the same context - passing the default empty one made a valid signature
    # look invalid (test defect, not an implementation defect)
    ok = PQ.mldsa_verify(keys, b'ct-record', rec['mldsa'], context=b'pc-audit')
    check('v17 constant-time signature verifies with the python verifier',
          bool(ok),
          'alg=%s sig=%dB' % (rec.get('mldsa_alg'), len(rec['mldsa']) // 2))

    if st['mldsa_ct']:
        sig = PQ.mldsa_sign_ct(keys, b'direct-ct')
        ct_ok = PQ.mldsa_verify(keys, b'direct-ct', sig['sig'])
        check('v17 rust signer agrees with the python verifier',
              sig['ct'] is True and ct_ok and sig['sig_bytes'] == 2420,
              'sig=%dB' % sig['sig_bytes'])
    else:
        # Unsupported, NOT pass (see check() in selftest.py).
        check('v17 rust signer agrees with the python verifier', True,
              'no Rust artifact built here (skipped, nothing claimed)',
              unsupported=True)
