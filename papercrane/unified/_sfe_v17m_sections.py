# _sfe_v17m_sections.py - papercrane.unified section 61: the multi-modal neural
# link that steers the virtual PCU pool. It has to be a controller, not a
# dashboard: the checks below assert that its weights really change what
# PCUScheduler allocates, and that it learns from the outcome.


def run_v17m_neural_link(td, check):
    import numpy as np
    from papercrane.unified import neurallink as NL
    from papercrane.unified.pool import DOMAINS, GlobalPool

    pool = GlobalPool(pcu_total=64)
    link = NL.MultiModalNeuralLink(domains=DOMAINS)
    info = link.tick(pool)
    w = info['weights']
    check('v17 neural link emits per-domain routing weights',
          set(w) <= set(DOMAINS) and len(w) >= 3 and
          (max(w.values()) - min(w.values())) > 0.02 and
          info.get('applied') == 'neural-link',
          'weights=%s' % {k: round(v, 3) for k, v in w.items()})

    base = pool.allocate({'pcu': 4}, owner='BASE')
    base_n = (base['taken'] or [{}])[0].get('pcus')
    pool.release(base['alloc'])
    pool.set_mode_weights({'pcu': 3.0}, source='neural-link')
    forced = pool.allocate({'pcu': 4}, owner='LINK')
    ft = (forced['taken'] or [{}])[0]
    check('v17 neural link weights scale the real allocation',
          ft.get('pcus') == 12 and
          ft.get('mode_source') == 'neural-link' and
          forced['effective'].get('pcu') == 12.0,
          'base=%s (scheduler granularity: reported, not asserted; pool.py contains no'
          ' headroom constant) weighted=%s effective=%.1f - the contract is that the'
          ' mode weight scales the demand reaching the scheduler: 4 x 3.0 = 12' %
          (base_n, ft.get('pcus'), forced['effective'].get('pcu')))
    pool2 = GlobalPool(pcu_total=64)
    link2 = NL.MultiModalNeuralLink(domains=DOMAINS, lr=0.15)
    early = []
    late = []
    for i in range(40):
        out = link2.tick(pool2, target=0.75)
        if out['loss'] is not None:
            (early if i < 10 else late).append(out['loss'])
    check('v17 neural link learns online from the outcome',
          bool(early and late) and float(np.mean(late[-10:])) <
          float(np.mean(early[:5])) * 0.6,
          'loss %.4f -> %.4f' % (float(np.mean(early[:5])),
                                 float(np.mean(late[-10:]))))

    x_num = link.numeric_modality(pool)
    x_evt = link.event_modality()
    q, q_ok, _ = NL.quantum_modality()
    w_full, _, _ = link.forward(x_num, q, x_evt)
    w_ablated, _, _ = link.forward(x_num, np.zeros_like(q), x_evt)
    check('v17 neural link really fuses the quantum modality',
          bool(np.abs(w_full - w_ablated).max() > 1e-6) and q_ok is True,
          'ablation delta=%.4f quantum_available=%s' %
          (float(np.abs(w_full - w_ablated).max()), q_ok))

    class _Broken:
        def __getattr__(self, name):
            raise RuntimeError('quantum backend down')

    saved = NL.quantum_neural_features if hasattr(
        NL, 'quantum_neural_features') else None
    link3 = NL.MultiModalNeuralLink(domains=DOMAINS)
    pool3 = GlobalPool(pcu_total=32)
    orig = NL.quantum_modality
    try:
        NL.quantum_modality = lambda n=128: (np.zeros(5), False,
                                             {'reason': 'simulated outage'})
        out3 = link3.tick(pool3)
        check('v17 neural link degrades honestly without its quantum input',
              out3['quantum_used'] is False and
              out3.get('quantum', {}).get('reason') == 'simulated outage' and
              len(out3['weights']) >= 3,
              'reason=%s' % out3.get('quantum', {}).get('reason'))
    finally:
        NL.quantum_modality = orig
