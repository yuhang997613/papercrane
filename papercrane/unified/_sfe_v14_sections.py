# _sfe_v14_sections.py - papercrane.unified v1.4.0 selftest section
# (PQ quality, dynamic coverage gate, software HSM).


def run_v14_extras(td, check):
    """Section 46: PQ improvement, dynamic-trace coverage, software HSM."""
    import base64 as _b64
    import json as _j
    from pathlib import Path as _P
    import numpy as _np
    from papercrane.unified import ci as C
    from papercrane.unified import kms as K
    from papercrane.unified.vecperf import (ProductQuantizer, IVFIndex,
                                            benchmark_pq)

    # ---------------- PQ quality: ADC + float rerank
    pqb = benchmark_pq(n=6000, dim=32, m=8, iters=6, rerank=200, queries=15)
    check('pq adc + rerank quality',
          pqb['rerank_recall'] >= 0.9 and pqb['adc_recall'] > 0.3 and
          pqb['compression_vs_f64'] >= 16 and
          pqb['target_rerank_recall_ge_0_9'] is True,
          'adc=%.3f rerank=%.3f compress=%.0fx' % (
              pqb['adc_recall'], pqb['rerank_recall'],
              pqb['compression_vs_f64']))
    rng = _np.random.default_rng(3)
    X = _np.vstack([c0 + 0.3 * rng.normal(size=(400, 32))
                    for c0 in rng.normal(size=(5, 32))])
    nrm = _np.linalg.norm(X, axis=1, keepdims=True)
    nrm[nrm == 0] = 1.0
    Xn = X / nrm
    pq = ProductQuantizer(32, m=8, k=128, iters=6, standardize=False)
    pq.train(Xn, sample=2000)
    codes = pq.encode(Xn)
    table = pq.adc_table(Xn[0])
    check('pq adc table + encode',
          codes.shape == (len(Xn), 8) and table.shape == (8, 128) and
          len(pq.adc_search(Xn[0], codes, k=5)) == 5)
    ivf = IVFIndex(32, nlist=32, pq_m=8)
    ivf.train(Xn, iters=5)
    ivf.add(keys=['x%d' % i for i in range(len(Xn))])
    qs = Xn[:12]
    r_plain = ivf.recall(qs, k=5, nprobe=8)
    r_ref = ivf.recall(qs, k=5, nprobe=8, rerank=120)
    r_full = ivf.recall(qs, k=5, nprobe=ivf.nlist, rerank=120)
    # with partial probe coverage recall is capped by which lists are
    # visited; rerank must never hurt, and with full coverage it must reach
    # the exact-quality target
    check('ivf pq rerank lifts recall',
          r_ref['recall'] >= r_plain['recall'] and r_full['recall'] >= 0.9,
          'partial plain=%.3f rerank=%.3f | full rerank=%.3f' % (
              r_plain['recall'], r_ref['recall'], r_full['recall']))

    # ---------------- dynamic coverage gate
    def work():
        from papercrane.unified import Manager
        from papercrane.unified import govern as G
        m = Manager(td / 'dyn')
        G.append_chained(m, 'dyn', 'unit', 'x')
        G.verify_chain(m.root / 'audit-chain.jsonl')
        return True
    rep = C.dynamic_coverage(work, include=('papercrane/unified',),
                             min_pct=2.0,
                             report_path=td / 'cov.json', top_n=5)
    rep_hi = C.dynamic_coverage(work, include=('papercrane/unified',),
                                min_pct=99.9)
    check('dynamic coverage discovers files at runtime',
          rep['engine'] == 'stdlib-trace-dynamic' and
          rep['files_discovered'] >= 3 and rep['statements'] > 0 and
          rep['covered'] > 0 and (_P(rep['report'])).is_file())
    check('dynamic coverage gate semantics',
          rep['ok'] is True and rep_hi['ok'] is False and
          rep['pct'] >= 2.0 and 0.0 <= rep['pct'] <= 100.0,
          'pct=%.2f%% files=%d' % (rep['pct'], rep['files_discovered']))
    check('dynamic coverage report detail',
          rep['least_covered'] and rep['most_executed'] and
          all('file' in r and 'pct' in r for r in rep['least_covered']))

    # ---------------- software HSM (HSM without hardware)
    h = K.HsmKms(soft_root=td / 'hsm', pin='Pin-v14-Strong')
    st = h.stats()
    check('hsm available without hardware',
          st['available'] is True and st['backend'] == 'software-hsm' and
          st['hardware'] is False and st['keys'] >= 1)
    kid = h.generate(label='unit')
    blob = h.wrap(b'k' * 32, key_id=kid)
    rt = h.unwrap(blob)
    sig = h.sign(b'evidence-hash')
    check('hsm wrap/unwrap/sign round trip',
          rt == b'k' * 32 and sig['alg'] == 'HMAC-SHA256' and
          len(sig['signature']) == 64)
    # format-agnostic integrity checks: mutate the envelope text, and drop
    # the key the envelope refers to
    tamper_ok = False
    mutated = blob[:-3] + ('AAA' if not blob.endswith('AAA') else 'BBB')
    try:
        h.unwrap(mutated)
    except K.KmsError:
        tamper_ok = True
    unknown_ok = False
    kid2 = h.generate(label='temp')
    blob2 = h.wrap(b'q' * 16, key_id=kid2)   # HsmKms order
    h.soft.state['keys'].pop(kid2, None)
    try:
        h.unwrap(blob2)
    except K.KmsError:
        unknown_ok = True
    check('hsm tamper + unknown key refused',
          tamper_ok and unknown_ok)
    pin_ok = False
    try:
        K.SoftHsm(root=td / 'hsm', pin='wrong')
    except K.KmsError:
        pin_ok = True
    check('hsm pin enrolment enforced',
          pin_ok and h.stats()['ops'] >= 2)
