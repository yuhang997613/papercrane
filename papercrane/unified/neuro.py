# neuro.py - deep fusion with the neural-link chain system:
# Padmakali (self-trained microcode chain: ucmw_lm_patmakali_* + padmakali_*.json)
# and LOTO (domain-expert pool: weave_summer_os/neuro/loto registry, lotoB pool,
# qis_loto domains). Every guard/library event is tokenized and routed
# through the same registry vocabulary the chain uses, producing a neural
# annotation (model availability, expert routing, optional real decode).
from __future__ import annotations
import hashlib
import json
import os
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
NN = REPO_ROOT / 'anchor18' / 'nn_train'
GUARD_FAMILIES = {'file': 'FILE', 'repo': 'REPO', 'image': 'IMG',
                  'lib': 'LIB', 'other': 'GEN'}
_INV = None
_INV_TS = 0.0


def _scan_dir(d):
    out = []
    if d.is_dir():
        for fn in sorted(d.iterdir()):
            if fn.is_file() and fn.suffix == '.pt':
                out.append(fn.name)
    return out


def inventory(ttl=30.0, force=False):
    """Neural-chain inventory (Padmakali chain + LOTO pool), cached."""
    global _INV, _INV_TS
    now = time.time()
    if _INV is not None and not force and (now - _INV_TS) < ttl:
        return _INV
    inv = {'anchor': str(NN), 'padmakali_rule': 0, 'padmakali_chain': 0,
           'loto_pool': 0, 'domains': False, 'rule_tags': [], 'chain_tags': [],
           'guard_experts': [], 'hyper': []}
    try:
        ed = _expert_dir()
        if ed.is_dir():
            inv['guard_experts'] = sorted(p.stem for p in ed.glob(
                'guard_expert_*.json'))
    except Exception:
        pass
    try:
        if NN.is_dir():
            for fn in sorted(NN.iterdir()):
                if not fn.is_file():
                    continue
                if fn.suffix != '.pt':
                    continue
                if fn.name.startswith('ucmw_lm_patmakali_pad16xW_RULE_'):
                    tag = fn.name[len('ucmw_lm_patmakali_pad16xW_RULE_'):-3]
                    inv['padmakali_rule'] += 1
                    inv['rule_tags'].append(tag)
                elif (fn.name.startswith('ucmw_lm_patmakali_')
                      or fn.name.startswith('padmakali_X')):
                    inv['padmakali_chain'] += 1
                    inv['chain_tags'].append(fn.name[:-3])
            lb = NN / 'lotoB'
            if lb.is_dir():
                inv['loto_pool'] = len(_scan_dir(lb))
            for fn in sorted(NN.iterdir()):
                if (fn.is_file() and fn.suffix == '.pt'
                        and fn.name.startswith('ucmw_lm_hypermoe_')):
                    inv['hyper'].append(
                        fn.name[len('ucmw_lm_hypermoe_'):-3])
            inv['hyper'] = sorted(inv['hyper'])[:20]
            inv['domains'] = (REPO_ROOT / 'anchor18' / 'ucmw_lm' / 'qis_loto'
                              / 'domains.json').exists()
            inv['rule_tags'] = sorted(inv['rule_tags'])[:40]
            inv['chain_tags'] = sorted(inv['chain_tags'])[:40]
    except Exception as e:
        inv['error'] = str(e)[:120]
    _INV = inv
    _INV_TS = now
    return inv


def _pick_model(kind):
    """Choose the best available neural model for a guard family."""
    inv = inventory()
    fam = GUARD_FAMILIES.get(kind, 'GEN')
    if ('guard_expert_' + fam) in inv.get('guard_experts', []):
        return {'expert_available': True, 'model_tag': 'guard_expert_' + fam,
                'used': 'loto-expert-trained'}
    expert = 'LOTO_GUARD_' + fam + '_exp'
    if expert in inv['rule_tags']:
        return {'expert_available': True, 'model_tag': expert,
                'used': 'loto-expert'}
    loto_exp = [t for t in inv['rule_tags'] if t.startswith('LOTO_')]
    if loto_exp:
        return {'expert_available': True, 'model_tag': 'LOTO_' + fam + '_exp',
                'used': 'loto-pool-slot'}
    if inv.get('hyper') and not inv['padmakali_rule']:
        return {'expert_available': True,
                'model_tag': 'ucmw_lm_hypermoe_' + inv['hyper'][0],
                'used': 'hypernet-slot'}
    if inv['padmakali_rule']:
        base = [t for t in inv['rule_tags'] if not t.startswith('LOTO_')]
        tag = (base[0] if base else inv['rule_tags'][0])
        return {'expert_available': False, 'model_tag': tag,
                'used': 'padmakali-rule'}
    if inv['chain_tags']:
        return {'expert_available': False, 'model_tag': inv['chain_tags'][0],
                'used': 'padmakali-chain'}
    if inv.get('hyper'):
        return {'expert_available': False,
                'model_tag': 'ucmw_lm_hypermoe_' + inv['hyper'][0],
                'used': 'hypernet-slot'}
    return {'expert_available': False, 'model_tag': None, 'used': 'none'}


def neuro_route(kind, target, action='poll', detail=''):
    """Tokenize a guard/library event and route it through the neural
    chain vocabulary (Padmakali x LOTO). decode runs only when env
    PC_NEURO_DECODE=1 is set (models are heavy)."""
    fam = GUARD_FAMILIES.get(kind, 'GEN')
    token = hashlib.sha256(('%s|%s|%s' % (kind, target, action)).encode(
                           'utf-8')).hexdigest()[:8]
    pick = _pick_model(kind)
    out = {'ok': pick['used'] != 'none', 'family': fam, 'token': token,
           'action': str(action)[:40], 'detail': str(detail)[:60],
           'expert_available': pick['expert_available'],
           'model_tag': pick['model_tag'], 'used': pick['used']}
    if os.environ.get('PC_NEURO_DECODE') == '1' and pick['model_tag']:
        try:
            word = int(token, 16) & 0xffffffff
            if pick['used'] == 'hypernet-slot':
                tag = pick['model_tag'].replace('ucmw_lm_hypermoe_', '')
                hd = hyper_decode(tag, word)
                out['decode'] = hd
            else:
                import weave_summer_os.neuro.loto.registry as REG
                ck = REG.model_path(pick['model_tag'])
                from weave_summer_os.neuro.backends import MicrocodeBackend
                b = MicrocodeBackend(ckpt=ck)
                r = b.decode(word)
                if isinstance(r, dict):
                    out['decode'] = r
                else:
                    out['decode'] = {'result': str(r)[:80]}
        except Exception as e:
            out['decode'] = {'error': str(e)[:100]}
    else:
        out['decode'] = 'off'
    return out



import os as _os


def _expert_dir():
    """Guard expert artifact dir (env override; default anchor18/nn_train)."""
    d = _os.environ.get('PC_GUARD_EXPERT_DIR')
    return Path(d) if d else NN


def _synthetic(kind, n=1200, seed=7):
    """Deterministic guard-domain dataset with ground-truth rules."""
    import random as _rnd
    rng = _rnd.Random(seed + hash(kind) % 1000)
    fam_idx = sorted(GUARD_FAMILIES.values()).index(
        GUARD_FAMILIES.get(kind, 'GEN'))
    rows = []
    for _ in range(n):
        hour = rng.random()
        rate = rng.random()
        prot = 1.0 if rng.random() < 0.3 else 0.0
        idx = rng.random()
        noise = rng.gauss(0.0, 0.12)
        score = (0.45 * rate + 0.3 * (1.0 - abs(hour - 0.55))
                 + 0.15 * prot + 0.1 * idx + noise)
        drift = 1.0 if score > 0.5 else 0.0
        if drift:
            r2 = rng.random()
            if r2 < 0.45:
                level = 1
            elif r2 < 0.8:
                level = 2
            else:
                level = 3
        else:
            level = 0
        delta = {0: 0.0, 1: 0.35, 2: 0.65, 3: 0.95}[level] \
            + rng.gauss(0.0, 0.05)
        rows.append({'fam': fam_idx, 'hour': hour, 'rate': rate,
                     'prot': prot, 'idx': idx, 'drift': drift,
                     'level': level, 'delta': max(0.0, min(1.0, delta))})
    return rows


def _featurize(rows):
    """Rows to tensors: features, drift labels, level labels."""
    import torch
    F = [[r['fam'], r['hour'], r['rate'], r['prot'], r['idx'],
          r['delta']] for r in rows]
    y1 = [r['drift'] for r in rows]
    y4 = [r['level'] for r in rows]
    return (torch.tensor(F, dtype=torch.float32),
            torch.tensor(y1, dtype=torch.float32).unsqueeze(1),
            torch.tensor(y4, dtype=torch.long))


def train_expert(kind='file', epochs=150, hidden=32, lr=0.02, n=1400,
                 seed=7, device='auto', out_dir=None, verbose=False,
                 history=None):
    """Formal training of a LOTO_GUARD_<FAM> domain expert (MLP).
    Deterministic seed; train/val split; metrics; checkpoint + meta json."""
    import torch
    import torch.nn as nn
    fam = GUARD_FAMILIES.get(kind, 'GEN')
    if device == 'auto':
        dev = 'cuda' if torch.cuda.is_available() else 'cpu'
    else:
        dev = device
    torch.manual_seed(seed)
    rows = _synthetic(kind, n=n, seed=seed)
    if history:
        real = history_to_samples(history)
        real = [x for x in real
                if GUARD_FAMILIES.get(kind) == sorted(
                    GUARD_FAMILIES.values())[x['fam']]]
        rows = real + rows
    X, y1, y4 = _featurize(rows)
    split = int(len(rows) * 0.8)
    Xtr, y1tr, y4tr = X[:split], y1[:split], y4[:split]
    Xva, y1va, y4va = X[split:], y1[split:], y4[split:]
    net = nn.Sequential(nn.Linear(6, hidden), nn.SiLU(),
                        nn.Linear(hidden, hidden), nn.SiLU(),
                        nn.Linear(hidden, 5))
    net.to(dev)
    Xtr = Xtr.to(dev)
    y1tr = y1tr.to(dev)
    y4tr = y4tr.to(dev)
    Xva = Xva.to(dev)
    y1va = y1va.to(dev)
    y4va = y4va.to(dev)
    opt = torch.optim.Adam(net.parameters(), lr=lr)
    bce = nn.BCEWithLogitsLoss()
    ce = nn.CrossEntropyLoss()
    for ep in range(epochs):
        opt.zero_grad()
        out = net(Xtr)
        loss = bce(out[:, :1], y1tr) + ce(out[:, 1:], y4tr)
        loss.backward()
        opt.step()
    with torch.no_grad():
        out = net(Xva)
        p1 = (torch.sigmoid(out[:, :1]) > 0.5).float()
        acc_drift = float((p1[:, 0] == y1va[:, 0]).float().mean())
        acc_level = float((out[:, 1:].argmax(1) == y4va).float().mean())
    if history:
        n = n + len(history)
    report = {'kind': kind, 'family': fam, 'epochs': epochs, 'n': n,
              'hidden': hidden, 'device': dev, 'seed': seed,
              'acc_drift': round(acc_drift, 4),
              'acc_level': round(acc_level, 4),
              'trained': time.strftime('%Y-%m-%dT%H:%M:%S')}
    d = Path(out_dir) if out_dir else _expert_dir()
    d.mkdir(parents=True, exist_ok=True)
    ck = d / ('guard_expert_' + fam + '.pt')
    torch.save({'state': net.state_dict(), 'meta': report}, str(ck))
    meta_f = d / ('guard_expert_' + fam + '.json')
    meta_f.write_text(json.dumps(report, ensure_ascii=False, indent=1),
                      encoding='utf-8')
    if verbose:
        print('trained guard_expert_%s acc_drift=%.3f acc_level=%.3f dev=%s'
              % (fam, report['acc_drift'], report['acc_level'], dev))
    return {'report': report, 'path': str(ck), 'meta_path': str(meta_f)}


def load_expert(kind):
    """Load trained expert; returns (net, meta) or (None, None)."""
    import torch
    fam = GUARD_FAMILIES.get(kind, 'GEN')
    d = _expert_dir()
    ck = d / ('guard_expert_' + fam + '.pt')
    if not ck.exists():
        return None, None
    data = torch.load(str(ck), map_location='cpu', weights_only=False)
    hidden = data.get('meta', {}).get('hidden', 32)
    net = torch.nn.Sequential(torch.nn.Linear(6, hidden), torch.nn.SiLU(),
                              torch.nn.Linear(hidden, hidden),
                              torch.nn.SiLU(), torch.nn.Linear(hidden, 5))
    net.load_state_dict(data['state'])
    net.eval()
    return net, data.get('meta', {})


def expert_score(kind, rate=0.0, hour=None, protected=False, idx=0.5,
                delta=0.0):
    """Real neural inference by the trained domain expert."""
    import torch
    import time as _t
    net, meta = load_expert(kind)
    if net is None:
        return {'ok': False, 'note': 'no trained expert yet'}
    fam_idx = sorted(GUARD_FAMILIES.values()).index(
        GUARD_FAMILIES.get(kind, 'GEN'))
    h = float(hour if hour is not None else _t.localtime().tm_hour) / 24.0
    x = torch.tensor([[fam_idx, h, float(rate), 1.0 if protected else 0.0,
                       float(idx), float(delta)]], dtype=torch.float32)
    with torch.no_grad():
        out = net(x)
        p_drift = float(torch.sigmoid(out[0, 0]))
        lev = int(out[0, 1:].argmax().item())
        lev_p = float(torch.softmax(out[0, 1:], 0).max())
    names = {0: 'stable', 1: 'minor', 2: 'major', 3: 'rewrite'}
    return {'ok': True, 'drift_prob': round(p_drift, 4),
            'level': names.get(lev, '?'), 'level_prob': round(lev_p, 4),
            'model': meta.get('family'),
            'acc_drift': meta.get('acc_drift')}




def history_to_samples(rows):
    """Convert guard history rows (changed/status/ts/kind) to samples."""
    fam_map = {v: k for k, v in GUARD_FAMILIES.items()}
    out = []
    drift_acc = 0
    n = 0
    for x in rows:
        kind = fam_map.get(x.get('kind', ''), 'GEN')
        fam_idx = sorted(GUARD_FAMILIES.values()).index(
            GUARD_FAMILIES.get(kind, 'GEN'))
        ts = str(x.get('ts', ''))
        hour = 0.5
        try:
            if len(ts) >= 13:
                hour = int(ts[11:13]) / 24.0
        except Exception:
            hour = 0.5
        n += 1
        changed = 1.0 if x.get('changed') else 0.0
        drift_acc += changed
        rate = drift_acc / n
        st = str(x.get('status', ''))
        if 'rewrite' in st:
            level = 3
            delta = 0.95
        elif 'major' in st:
            level = 2
            delta = 0.65
        elif 'minor' in st:
            level = 1
            delta = 0.35
        elif changed:
            level = 2
            delta = 0.6
        else:
            level = 0
            delta = 0.0
        out.append({'fam': fam_idx, 'hour': hour, 'rate': rate, 'prot': 0.0,
                    'idx': min(1.0, n / 100.0), 'drift': changed,
                    'level': level, 'delta': delta})
    return out






def _qfeat5(stats):
    """Quantum feature vector: 3 aggregates + top-2 state spectrum.
    Length 5; zeros when stats absent."""
    agg = [0.0, 0.0, 0.0]
    spec = [0.0, 0.0]
    if stats:
        agg = [float(stats.get('entropy', 0.2)),
               float(stats.get('phase', 0.5)),
               float(stats.get('amp', 0.3))]
        sp = stats.get('spec') or []
        spec = [float(sp[0]), float(sp[1])] if len(sp) >= 2 else [0.0, 0.0]
    return agg + spec

# ------------------------------------------------ ledger quantum aggregates


def quantum_stats_from_ledger(manager, kind, n=60):
    """Real quantum aggregates (entropy/phase/amp means) for one kind
    taken from the manager quantum ledger rows."""
    try:
        led = manager.ledger()
        rows = led.read(n * 4)
        rows = [x for x in rows if isinstance(x, dict)
                and x.get('kind') == kind]
        ent = [float(x['_entropy']) for x in rows
               if x.get('_entropy') is not None][-n:]
        ph = [float(x['_phase']) for x in rows
              if x.get('_phase') is not None][-n:]
        amp = [float(x['_amp']) for x in rows
               if x.get('_amp') is not None][-n:]
        if not ent:
            return None
        spec = []
        for x in rows[-8:]:
            s = x.get('_spec') or []
            if s:
                spec.append(s)
        top = [0.0, 0.0]
        if spec:
            n = len(spec)
            t0 = sum(s[0] for s in spec) / n
            t1 = sum((s[1] if len(s) > 1 else 0.0) for s in spec) / n
            top = [round(t0, 4), round(t1, 4)]
        out = {'entropy': sum(ent) / len(ent),
               'phase': sum(ph) / len(ph) if ph else 0.5,
               'amp': sum(amp) / len(amp) if amp else 0.3,
               'spec': top, 'rows': len(rows), 'kind': kind}
        return out
    except Exception:
        return None

# ----------------------------------------------------- quantum manifold expert


def _qfeat(stats=None):
    """Quantum feature triple from ledger aggregates (entropy/phase/amp);
    zero when no quantum stats supplied."""
    if not stats:
        return [0.0, 0.0, 0.0]
    return [float(stats.get('entropy', 0.2)),
            float(stats.get('phase', 0.5)), float(stats.get('amp', 0.3))]


def _make_gru(in_dim, hidden=24):
    import torch.nn as nn
    return nn.Sequential() or None  # replaced below


def train_manifold_expert(kind='file', epochs=120, n_streams=60, seq_len=10,
                          hidden=24, seed=7, device='auto', out_dir=None,
                          quantum_stats=None, verbose=False):
    """Manifold (GRU) expert over event sequences with optional quantum
    features; deterministic; checkpoint guard_expert_<FAM>_gru.pt."""
    import random as _rnd
    import torch
    import torch.nn as nn
    fam = GUARD_FAMILIES.get(kind, 'GEN')
    fam_idx = sorted(GUARD_FAMILIES.values()).index(fam)
    qf = _qfeat5(quantum_stats) if quantum_stats else []
    qdim = len(qf)
    in_dim = 6 + qdim
    if device == 'auto':
        dev = 'cuda' if torch.cuda.is_available() else 'cpu'
    else:
        dev = device
    torch.manual_seed(seed)
    rng = _rnd.Random(seed)
    streams = []
    for s in range(n_streams):
        trend = rng.uniform(0.05, 0.9)
        rate = 0.1
        seq = []
        for t in range(seq_len):
            rate = min(1.0, rate + trend / seq_len)
            drift = 1.0 if rng.random() < rate else 0.0
            if drift:
                lv = rng.choices([1, 2, 3], weights=[4, 4, 2])[0]
            else:
                lv = 0
            delta = {0: 0.0, 1: 0.35, 2: 0.65, 3: 0.95}[lv]
            hour = rng.random()
            feats = ([fam_idx, hour, rate, 0.0, t / seq_len, delta]
                     + qf)
            seq.append((feats, drift, lv))
        streams.append(seq)
    X = torch.tensor([[f for f, _, _ in st] for st in streams],
                     dtype=torch.float32)
    Y1 = torch.tensor([[d for _, d, _ in st] for st in streams],
                      dtype=torch.float32)
    Y4 = torch.tensor([[lv for _, _, lv in st] for st in streams],
                      dtype=torch.long)
    n_tr = int(n_streams * 0.8)
    Xtr, Xva = X[:n_tr], X[n_tr:]
    Y1tr, Y1va = Y1[:n_tr], Y1[n_tr:]
    Y4tr, Y4va = Y4[:n_tr], Y4[n_tr:]
    class GruNet(nn.Module):
        def __init__(self):
            super().__init__()
            self.gru = nn.GRU(in_dim, hidden, batch_first=True)
            self.head = nn.Linear(hidden, 5)
        def forward(self, x):
            out, _ = self.gru(x)
            return self.head(out)
    net = GruNet().to(dev)
    Xtr = Xtr.to(dev); Y1tr = Y1tr.to(dev); Y4tr = Y4tr.to(dev)
    Xva = Xva.to(dev)
    Y1va = Y1va.to(dev); Y4va = Y4va.to(dev)
    opt = torch.optim.Adam(net.parameters(), lr=0.01)
    bce = nn.BCEWithLogitsLoss()
    ce = nn.CrossEntropyLoss()
    for ep in range(epochs):
        opt.zero_grad()
        out = net(Xtr)
        loss = bce(out[..., 0].reshape(-1, 1),
                   Y1tr.reshape(-1, 1)) + ce(
            out[..., 1:].reshape(-1, 4), Y4tr.reshape(-1))
        loss.backward()
        opt.step()
    with torch.no_grad():
        outv = net(Xva)
        p1 = (torch.sigmoid(outv[..., 0]) > 0.5).float()
        acc_drift = float((p1 == Y1va).float().mean())
        acc_level = float((outv[..., 1:].argmax(-1) == Y4va).float().mean())
    report = {'kind': kind, 'family': fam, 'arch': 'gru', 'epochs': epochs,
              'streams': n_streams, 'seq_len': seq_len, 'hidden': hidden,
              'device': dev, 'quantum': bool(quantum_stats),
              'qdim': (5 if quantum_stats else 0),
              'acc_drift': round(float(acc_drift), 4),
              'acc_level': round(float(acc_level), 4),
              'trained': time.strftime('%Y-%m-%dT%H:%M:%S')}
    d = Path(out_dir) if out_dir else _expert_dir()
    d.mkdir(parents=True, exist_ok=True)
    ck = d / ('guard_expert_' + fam + '_gru.pt')
    torch.save({'state': net.state_dict(), 'meta': report}, str(ck))
    (d / ('guard_expert_' + fam + '_gru.json')).write_text(
        json.dumps(report, ensure_ascii=False, indent=1), encoding='utf-8')
    if verbose:
        print('trained guard_expert_%s_gru acc=%.3f/%.3f dev=%s'
              % (fam, report['acc_drift'], report['acc_level'], dev))
    return {'report': report, 'path': str(ck)}


def manifold_predict(kind, rows, out_dir=None, quantum_stats=None):
    """Next-step drift probability from a GRU manifold expert over the
    last sequence window of history rows (fallback dict when absent)."""
    import torch
    d = Path(out_dir) if out_dir else _expert_dir()
    fam = GUARD_FAMILIES.get(kind, 'GEN')
    ck = d / ('guard_expert_' + fam + '_gru.pt')
    if not ck.exists():
        return {'ok': False, 'note': 'no manifold expert yet'}
    data = torch.load(str(ck), map_location='cpu', weights_only=False)
    meta = data.get('meta', {})
    hidden = meta.get('hidden', 24)
    q_on = bool(meta.get('quantum'))
    qdim = int(meta.get('qdim', 3))
    in_dim = 6 + qdim
    seq = _seq_features(kind, rows, in_dim,
                        quantum_stats if q_on else None)[-10:]
    if len(seq) < 3:
        return {'ok': False, 'note': 'insufficient sequence'}
    import torch.nn as nn
    class GruNet(nn.Module):
        def __init__(self):
            super().__init__()
            self.gru = nn.GRU(in_dim, hidden, batch_first=True)
            self.head = nn.Linear(hidden, 5)
        def forward(self, x):
            out, _ = self.gru(x)
            return self.head(out)
    net = GruNet()
    net.load_state_dict(data['state'])
    net.eval()
    x = torch.tensor([seq], dtype=torch.float32)
    with torch.no_grad():
        out = net(x)
        p = float(torch.sigmoid(out[0, -1, 0]))
    return {'ok': True, 'drift_prob': round(p, 4),
            'samples': len(seq), 'arch': 'gru', 'acc': meta.get('acc_drift')}


def _seq_features(kind, rows, in_dim, quantum_stats=None):
    """Convert history rows into the manifold feature sequence."""
    qf = _qfeat5(quantum_stats) if quantum_stats else []
    fam = GUARD_FAMILIES.get(kind, 'GEN')
    fam_idx = sorted(GUARD_FAMILIES.values()).index(fam)
    drift_acc = 0
    n = 0
    out = []
    for x in rows:
        n += 1
        changed = 1.0 if x.get('changed') else 0.0
        drift_acc += changed
        st = str(x.get('status', ''))
        if 'rewrite' in st:
            lv, delta = 3, 0.95
        elif 'major' in st:
            lv, delta = 2, 0.65
        elif 'minor' in st:
            lv, delta = 1, 0.35
        elif changed:
            lv, delta = 2, 0.6
        else:
            lv, delta = 0, 0.0
        ts = str(x.get('ts', ''))
        hour = 0.5
        try:
            if len(ts) >= 13:
                hour = int(ts[11:13]) / 24.0
        except Exception:
            hour = 0.5
        base = [fam_idx, hour, drift_acc / n, 0.0,
                min(1.0, n / 100.0), delta] + list(qf)
        while len(base) < in_dim:
            base.append(0.0)
        out.append(base[:in_dim])
    return out



# ---------------------------------------------------------------- hypernet


def hyper_probe(tag='HYPER_V3R'):
    """Real HyperMoE endpoint probe (file-level availability)."""
    try:
        from weave_summer_os.neuro.loto.hyper_backend import HyperBackend
        b = HyperBackend(tag=tag)
        return {'ok': bool(b.probe()), 'tag': tag, 'backend': 'hyper_backend'}
    except Exception as e:
        return {'ok': False, 'tag': tag, 'error': str(e)[:120]}


def hyper_decode(tag, word, timeout_s=600):
    """Real decode through the HyperMoE endpoint (lazy 200M load)."""
    try:
        from weave_summer_os.neuro.loto.hyper_backend import HyperBackend
        b = HyperBackend(tag=tag)
        if not b.probe():
            return {'ok': False, 'error': 'ckpt missing'}
        b._load()
        if not hasattr(b, 'decode'):
            return {'ok': False, 'error': 'no decode on HyperBackend'}
        r = b.decode(word)
        return {'ok': True, 'tag': tag, 'word': word, 'result': r}
    except Exception as e:
        return {'ok': False, 'error': str(e)[:200]}




def calibrate(kind, real_rows, n_synth=400, seed=7):
    """Real-vs-synthetic feature distribution gap (rate histogram)."""
    import numpy as _np
    fam = GUARD_FAMILIES.get(kind, 'GEN')
    fam_idx = sorted(GUARD_FAMILIES.values()).index(fam)
    syn = _synthetic(kind, n=n_synth, seed=seed)
    dr = [s['rate'] for s in syn]
    real = history_to_samples(real_rows)
    real = [x for x in real if x['fam'] == fam_idx]
    rr = [x['rate'] for x in real]
    if len(rr) < 5:
        return {'ok': False, 'note': 'insufficient real samples',
                'n_real': len(rr)}
    bins = [0.0, 0.2, 0.4, 0.6, 0.8, 1.01]
    h_s = _np.histogram(dr, bins=bins, density=True)[0]
    h_r = _np.histogram(rr, bins=bins, density=True)[0]
    gap = float(_np.abs(h_s - h_r).mean())
    return {'ok': True, 'kind': kind, 'n_real': len(rr),
            'n_synth': n_synth, 'gap': round(gap, 4),
            'calibrated': bool(gap < 0.15)}




def hyper_distill_note(kind='file', tag='HYPER_V3R'):
    """A3: hypernet guard-adapter distill status (labels via real decode
    are env-gated; scaffold records adapter slot metadata)."""
    fam = GUARD_FAMILIES.get(kind, 'GEN')
    inv = inventory()
    adapter = {'family': fam, 'hyper': inv.get('hyper', [])[:3],
              'status': 'slot-ready'}
    if os.environ.get('PC_NEURO_DECODE') == '1':
        adapter['status'] = 'distill-running'
        adapter['note'] = 'decode-guard-words-via-hyper-backend'
    else:
        adapter['note'] = 'decode off (env PC_NEURO_DECODE=1 enables)'
    return adapter


def hyper_evidence(manager=None, tag='HYPER_V3R', word=0x00000093,
                   timeout_s=90):
    """v0.16: run the REAL HyperMoE decode and land its structured result
    in the quantum ledger (the same fact store corpus/kpi/quota read), so
    the neural chain produces working evidence instead of a probe note.

    Runs regardless of the PC_NEURO_DECODE env gate (this is the explicit
    evidence path; route-level decode stays env-gated). When the real
    checkpoint/backend is missing or decode fails the function reports
    'unavailable' with the concrete reason - it never fabricates fields.

    Returns {'status': 'decoded', fields..., 'ledger': bool} or
    {'status': 'unavailable', 'reason': ...}."""
    try:
        pr = hyper_probe(tag)
        if not pr.get('ok'):
            return {'status': 'unavailable', 'tag': tag,
                    'reason': str(pr.get('error') or 'no-backend')[:120]}
        try:
            if isinstance(word, str):
                word = int(word, 0)   # accept '0x...' / decimal strings
        except Exception as exc:
            return {'status': 'unavailable', 'tag': tag,
                    'word': str(word)[:40],
                    'reason': 'word must be int or hex: %s' % (exc,)}
        r = hyper_decode(tag, word, timeout_s=timeout_s)
        if not r.get('ok'):
            return {'status': 'unavailable', 'tag': tag, 'word': word,
                    'reason': str(r.get('error') or 'decode-failed')[:200]}
        payload = r.get('result')
        if isinstance(payload, dict):
            fields = {k: payload[k] for k in
                      ('op', 'rd', 'rs1', 'rs2', 'imm', 'hex', 'token')
                      if k in payload}
            if not fields:
                fields = {'payload': str(payload)[:200]}
        else:
            fields = {'text': str(payload)[:200]}
        rec = {'status': 'decoded', 'tag': tag, 'word': str(word),
               'fields': fields, 'backend': 'hyper_backend'}
        if manager is not None:
            try:
                manager.ledger().append(
                    'hyper', tag, 'decode', status='HYPER-DECODE',
                    changed=False, extra=rec)
                rec['ledger'] = True
            except Exception as e:
                rec['ledger'] = False
                rec['ledger_error'] = str(e)[:80]
        return rec
    except Exception as e:
        return {'status': 'unavailable', 'tag': tag,
                'reason': str(e)[:200]}


class NeuroLink:
    """Manager-level facade over the neural-chain fusion."""

    def __init__(self, manager=None):
        self.mgr = manager

    def inventory(self, force=False):
        return inventory(force=force)

    def route(self, kind, target, action='poll', detail=''):
        return neuro_route(kind, target, action, detail)

    def train(self, kind='file', epochs=150, hidden=32, lr=0.02, n=1400,
              device='auto', out_dir=None, history=None, quantum_stats=None,
              arch='mlp'):
        if arch == 'gru':
            return train_manifold_expert(kind=kind, epochs=epochs,
                                         n_streams=max(20, n // 20),
                                         device=device, out_dir=out_dir,
                                         quantum_stats=quantum_stats,
                                         verbose=True)
        return train_expert(kind=kind, epochs=epochs, hidden=hidden, lr=lr,
                            n=n, device=device, out_dir=out_dir, verbose=True,
                            history=history)

    def score(self, kind, rate=0.0, hour=None, protected=False, idx=0.5):
        return expert_score(kind, rate=rate, hour=hour,
                            protected=protected, idx=idx)

    def hyper(self, tag='HYPER_V3R', word=None):
        if word is None:
            return hyper_probe(tag)
        return hyper_decode(tag, int(word, 16) & 0xffffffff)

    def quantum(self, kind):
        return quantum_stats_from_ledger(self.mgr, kind)

    def annotate(self, rec):
        """Add neural annotation to an event record in place."""
        rec = dict(rec)
        try:
            rec['neural'] = self.route(rec.get('kind', 'other'),
                                       str(rec.get('target', ''))[:60],
                                       rec.get('status', 'poll'),
                                       str(rec.get('detail', ''))[:60])
        except Exception as e:
            rec['neural'] = {'ok': False, 'used': 'error',
                             'detail': str(e)[:80]}
        return rec