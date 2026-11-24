# _sfe_v17h_sections.py - papercrane.unified section 56: the LMS failure mode.
# LMS is stateful, so a corrupt one-time-index file destroys the signature
# scheme. The audit chain must not inherit that failure, and it must not paper
# over a broken lattice signature either.


def run_v17h_lms_failure_mode(td, check):
    from papercrane.unified import pqlink as PQ

    keys = PQ.mldsa_keypair(td / 'h', 'audit')
    lms = PQ.LMS(height=4)
    pub, bundle = lms.keygen()
    msg = b'audit-record'
    rec = PQ.sign_record(msg, (lms, bundle['state']), keys)
    rec['mldsa_pk'] = keys['pk']

    strict = PQ.verify_record(msg, rec, lms_root_hex=pub['root'],
                              policy='all')
    relaxed = PQ.verify_record(msg, rec, lms_root_hex=pub['root'])
    check('v17 dual record verifies under both policies',
          strict['ok'] and relaxed['ok'] and
          relaxed['parts'] == {'mldsa': True, 'lms': True},
          'parts=%s' % relaxed['parts'])

    # simulate a CORRUPT LMS state: the root no longer matches the signature
    broken = PQ.verify_record(msg, rec, lms_root_hex='00' * 32,
                              policy='all')
    survived = PQ.verify_record(msg, rec, lms_root_hex='00' * 32)
    check('v17 corrupt lms state does not destroy the audit chain',
          broken['ok'] is False and survived['ok'] is True and
          survived['lms_redundancy_broken'] is True and
          survived['anchor'] == 'ML-DSA-44',
          'strict=%s relaxed=%s anchor=%s' % (broken['ok'], survived['ok'],
                                              survived['anchor']))

    # the lattice signature stays mandatory: a bad ML-DSA must fail under
    # every policy, and a good ML-DSA must not be dropped silently either
    bad = dict(rec)
    sig = bytearray(bytes.fromhex(bad['mldsa']))
    sig[10] ^= 0x01
    bad['mldsa'] = bytes(sig).hex()
    bad_strict = PQ.verify_record(msg, bad, lms_root_hex=pub['root'],
                                  policy='all')
    bad_relaxed = PQ.verify_record(msg, bad, lms_root_hex=pub['root'])
    bad_lmsreq = PQ.verify_record(msg, bad, lms_root_hex=pub['root'],
                                  lms_required=True)
    check('v17 broken lattice signature fails under every policy',
          not bad_strict['ok'] and not bad_relaxed['ok'] and
          not bad_lmsreq['ok'],
          'strict=%s relaxed=%s lms_required=%s' %
          (bad_strict['ok'], bad_relaxed['ok'], bad_lmsreq['ok']))

    only = PQ.sign_record(msg, None, keys)
    only['mldsa_pk'] = keys['pk']
    lone = PQ.verify_record(msg, only)
    check('v17 stateless-only record is accepted without lms',
          lone['ok'] and lone['anchor'] == 'ML-DSA-44' and
          lone['parts'].get('lms') is None and
          not PQ.verify_record(b'x', only)['ok'],
          'parts=%s' % lone['parts'])
