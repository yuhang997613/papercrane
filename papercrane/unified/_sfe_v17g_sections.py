# _sfe_v17g_sections.py - papercrane.unified section 55: ML-DSA wired into
# the product as a STATELESS post-quantum signer, used side by side with the
# stateful hash-based LMS so an audit record survives the break of either
# assumption and an interrupted state write can no longer destroy signing.


def run_v17g_mldsa_product(td, check):
    from papercrane.unified import pqlink as PQ

    root = td / 'signer'
    keys = PQ.mldsa_keypair(root, 'audit')
    pk2 = PQ.mldsa_keypair(root, 'audit')
    check('v17 mldsa signer is stateless and persistent',
          keys['pk'] == pk2['pk'] and keys['stateful'] is False and
          keys['alg'] == 'ML-DSA-44',
          '%s pk=%dB sk=%dB' % (keys['alg'], keys['pk_bytes'],
                                keys['sk_bytes']))

    # no state file is consulted, so signing is repeatable and cannot exhaust
    msgs = [b'record-%d' % i for i in range(12)]
    sigs = [PQ.mldsa_sign(keys, m) for m in msgs]
    ok = all(PQ.mldsa_verify(keys, m, s['sig'])
             for m, s in zip(msgs, sigs))
    repeat = PQ.mldsa_sign(keys, msgs[0])['sig'] == sigs[0]['sig']
    tamper = not PQ.mldsa_verify(keys, b'other', sigs[0]['sig'])
    check('v17 mldsa sign/verify without any one-time state',
          ok and repeat and tamper,
          '12/12 verified, deterministic=%s, tamper rejected=%s' %
          (repeat, tamper))

    lms = PQ.LMS(height=4)
    pub, bundle = lms.keygen()
    dual = PQ.sign_record(msgs[1], (lms, bundle['state']), keys)
    dual['mldsa_pk'] = keys['pk']
    dual_ok = PQ.verify_record(msgs[1], dual, lms_root_hex=pub['root'])
    dual_bad = PQ.verify_record(b'tampered', dual, lms_root_hex=pub['root'])
    check('v17 dual signature: lms + mldsa over one record',
          dual_ok['ok'] and not dual_bad['ok'] and
          dual_ok['parts'].get('lms') and dual_ok['parts'].get('mldsa'),
          'parts=%s tampered=%s' % (dual_ok['parts'], dual_bad['ok']))
    rec0 = PQ.sign_record(msgs[0], None, keys)
    v_ok = PQ.verify_record(msgs[0], rec0, mldsa_pk=keys['pk'])
    v_bad = PQ.verify_record(b'tampered', rec0, mldsa_pk=keys['pk'])
    check('v17 audit record carries a lattice signature',
          v_ok['ok'] and not v_bad['ok'] and
          rec0['mldsa_alg'] == 'ML-DSA-44' and len(rec0['mldsa']) // 2 == 2420,
          'sig=%dB verify=%s tamper=%s' % (len(rec0['mldsa']) // 2,
                                           v_ok['ok'], v_bad['ok']))

    be = PQ.backends()
    check('v17 backends report ml-dsa honestly',
          isinstance(be.get('ml_dsa'), str) and
          'self-implemented' in be['ml_dsa'] and
          'ACVP' in be['ml_dsa'], str(be.get('ml_dsa')))
