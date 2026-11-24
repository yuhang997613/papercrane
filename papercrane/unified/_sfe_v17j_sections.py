# _sfe_v17j_sections.py - papercrane.unified section 58: the PKCS#11 token as a
# real KMS back end (not a demonstration), and the honest labels that keep the
# difference between software and a device visible.


def run_v17j_pkcs11_backend(td, check):
    from papercrane.unified import kms as K

    prov = K.VirtualTokenProvider()
    hsm = K.HsmKms(td / 'hsm')
    backend = hsm.set_hardware_provider(prov)
    check('v17 pkcs11 token is a real kms back end',
          backend == 'pkcs11-virtual-token' and prov.hardware is False,
          'backend=%s hardware=%s' % (backend, prov.hardware))

    k = hsm.generate(label='audit', material=bytes(range(32)))
    blob = hsm.wrap(b'secret-material-32-bytes-long!!', k['key_id'])
    back = hsm.unwrap(blob)
    check('v17 wrap/unwrap go through the token and round trip',
          back == b'secret-material-32-bytes-long!!' and len(blob) > 16 and
          prov.token.wrap_errors == 0,
          'blob=%dB round_trip=%s' % (len(blob), back ==
                                      b'secret-material-32-bytes-long!!'))

    sig = hsm.sign(b'attestation')
    check('v17 token signing works through the kms contract',
          isinstance(sig, (bytes, bytearray)) and len(sig) == 32,
          'sig=%dB' % len(sig))

    conf = K.provider_conformance(prov)
    check('v17 provider conformance passes for the token',
          bool(conf.get('ok')) if isinstance(conf, dict) else bool(conf),
          str(conf)[:110])

    bad = K.VirtualTokenProvider(pin='Pin-v17-Strong')
    before = bad.unwrap(bad.wrap(bad.active(), b'x' * 16))
    other = K.VirtualTokenProvider(pin='Pin-v17-Strong')
    other_blob = other.wrap(other.active(), b'y' * 16)
    wrong_kek_rejected = False
    try:
        bad.unwrap(other_blob)
    except Exception:
        wrong_kek_rejected = True
    check('v17 wrong keystore cannot unwrap another token blob',
          before == b'x' * 16 and wrong_kek_rejected,
          'round_trip=%s cross_token_rejected=%s' % (before == b'x' * 16,
                                                     wrong_kek_rejected))
