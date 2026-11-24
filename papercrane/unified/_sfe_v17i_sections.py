# _sfe_v17i_sections.py - papercrane.unified section 57: the Rust
# constant-time ML-DSA crate, verified byte-for-byte against the same ACVP
# vectors the Python implementation is checked with.


def run_v17i_rust_mldsa(td, check):
    from papercrane.unified import mldsakat as MK

    vec = str(td / 'mdvec.txt')
    n = MK.write_rust_vectors(vec)
    r = MK.run_rust(vec)
    if r.get('available'):
        check('v17 rust constant-time ml-dsa byte-exact vs acvp',
              r['ok'] and n >= 100,
              'sha3_kat=%s %s/%s %s' % (r['sha3_kat'], r.get('passed'),
                                        r.get('total'),
                                        r.get('first_mismatch', '')))
    else:
        # Unsupported, NOT pass (see check() in selftest.py).
        check('v17 rust constant-time ml-dsa byte-exact vs acvp', True,
              'artifact not built here (%s); build with cargo in rust/pc_mldsa'
              % r.get('reason', ''), unsupported=True)
