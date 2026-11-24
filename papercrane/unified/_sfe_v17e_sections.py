# _sfe_v17e_sections.py - papercrane.unified v1.7.0 section 53: the Rust
# constant-time ML-KEM, verified byte-for-byte against the same NIST ACVP
# vectors the Python implementation is checked with.


def run_v17e_rust(td, check):
    from papercrane.unified import rustkat as RK

    vec = str(td / 'mkvec.txt')
    n = RK.write_vectors(vec)
    r = RK.run(vec)
    if r.get('available'):
        check('v17 rust constant-time ml-kem byte-exact vs acvp',
              r['ok'] and n == 210,
              'sha3_kat=%s %s/%s %s' % (r['sha3_kat'], r.get('passed'),
                                        r.get('total'),
                                        r.get('first_mismatch', '')))
    else:
        # Unsupported, NOT pass: no artifact in this checkout means nothing was
        # verified. `unsupported=True` keeps it out of the pass count (see the
        # check() docstring in selftest.py).
        check('v17 rust constant-time ml-kem byte-exact vs acvp', True,
              'artifact not built here (%s); build with cargo in '
              'rust/pc_mlkem to enable' % r.get('reason', ''),
              unsupported=True)
