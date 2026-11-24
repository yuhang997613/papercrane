# _sfe_v17c_sections.py - papercrane.unified v1.7.0 polar-coding section:
# the channel polar code (SC, CRC-aided SC-Flip, erasure decoding) and the
# packet-loss repair it enables on the same lossy link the multicast drill
# uses.


def run_v17c_polar(td, check):
    """Section 51: polar coding and loss repair."""
    import numpy as np
    from papercrane.unified import netdrill as ND
    from papercrane.unified.polar import PolarCode

    rng = np.random.default_rng(5)
    pc64 = PolarCode(N=256, K=64, design_eps=0.5, list_size=8)
    pl = rng.integers(0, 2, pc64.payload_bits).tolist()
    cw = pc64.encode_bits(pl)
    noiseless_sc = pc64.decode_sc(pc64.bsc_llr(cw, 1e-9))[:pc64.payload_bits] == pl
    # (256,64) at BSC 0.06: uncoded is hopeless, the polar code is not
    trials, sc_ok = 40, 0
    for _ in range(trials):
        p2 = rng.integers(0, 2, pc64.payload_bits).tolist()
        c2 = pc64.encode_bits(p2)
        rx = (c2 ^ (rng.random(256) < 0.06).astype(np.int64)).tolist()
        if pc64.decode_sc(pc64.bsc_llr(rx, 0.06))[:pc64.payload_bits] == p2:
            sc_ok += 1
    check('v17 polar code sc decoding verified',
          noiseless_sc and sc_ok == trials,
          'noiseless=%s BSC0.06 %d/%d vs uncoded %.4f' %
          (noiseless_sc, sc_ok, trials, 1 - 0.94 ** 256))

    pc128 = PolarCode(N=256, K=128, design_eps=0.5, list_size=8)
    sc_n = fl_n = 0
    trials = 40
    for _ in range(trials):
        p3 = rng.integers(0, 2, pc128.payload_bits).tolist()
        c3 = pc128.encode_bits(p3)
        rx = (c3 ^ (rng.random(256) < 0.09).astype(np.int64)).tolist()
        llr = pc128.bsc_llr(rx, 0.09)
        if pc128.decode_sc(llr)[:pc128.payload_bits] == p3:
            sc_n += 1
        if pc128.decode_list(llr)[:pc128.payload_bits] == p3:
            fl_n += 1
    check('v17 crc-aided sc-flip strengthens the list decoder',
          fl_n >= sc_n and fl_n > 0,
          'BSC0.09 sc %d/%d sc_flip %d/%d' % (sc_n, trials, fl_n, trials))

    er = {}
    for eps in (0.2, 0.3, 0.4):
        ok = 0
        tri = 25
        for _ in range(tri):
            p4 = rng.integers(0, 2, pc128.payload_bits).tolist()
            c4 = pc128.encode_bits(p4)
            erased = rng.random(256) < eps
            rx = [None if erased[i] else int(c4[i]) for i in range(256)]
            if pc128.decode_erasure(rx)[:pc128.payload_bits] == p4:
                ok += 1
        er['eps%.1f' % eps] = ok / tri
    # a rate-0.5 code at eps 0.4 sits at its design point, so the honest
    # assertion is "full recovery up to the design point, and near-full
    # just beyond it", not perfection
    check('v17 polar erasure decoding repairs dropped symbols',
          er['eps0.2'] == 1.0 and er['eps0.3'] == 1.0 and
          er['eps0.4'] >= 0.8,
          'recovery ' + ' '.join('%s=%.2f' % (k, v) for k, v in er.items()))

    rep = ND.run_repair_drill(loss=0.35, seed=23)
    check('v17 polar fec + arq repairs heavy packet loss',
          rep['ok'] and rep['fix']['message_delivery_fec_arq'] == 1.0 and
          rep['fix']['message_delivery_before'] < 1.0,
          'delivery %.2f -> fec %.2f -> fec+arq %.2f (overhead %.2f)' %
          (rep['fix']['message_delivery_before'],
           rep['fix']['message_delivery_fec'],
           rep['fix']['message_delivery_fec_arq'], rep['fec_arq']['overhead']))

    rep50 = ND.run_repair_drill(loss=0.5, seed=23)
    check('v17 loss repair honest past the fec capacity',
          rep50['fec']['batch_recovered'] is False and
          rep50['fec_arq']['batch_recovered'] is True,
          '50%% loss: fec alone recovers %.2f, fec+arq %.2f' %
          (rep50['fix']['message_delivery_fec'],
           rep50['fix']['message_delivery_fec_arq']))
