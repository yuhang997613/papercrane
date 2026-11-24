# neuro_ops.py - papercrane.unified neural chain: decision-level landing
# (v1.3.0): real sampling distillation, model registry + rollback,
# expert-confidence modulation of the guard's quotas/alerts and
# vector-context retrieval for risk decisions.
from __future__ import annotations

import json
import math
import time
from pathlib import Path

import numpy as np


# ------------------------------------------------------------ registry
class ModelRegistry:
    """Model registry with the same semantics as the release registry:
    append-only history + active pointer + one-step rollback."""

    def __init__(self, root):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def register(self, name, path, metrics=None, note='', activate=True):
        rec = {'name': str(name), 'path': str(path), 'note': str(note),
               'metrics': dict(metrics or {}), 'ts': time.time(),
               'iso': time.strftime('%Y-%m-%dT%H:%M:%S')}
        with open(str(self.root / 'models.jsonl'), 'a', encoding='utf-8',
                  newline='') as f:
            f.write(json.dumps(rec, ensure_ascii=False) + chr(10))
        if activate:
            self.activate(name, rec['path'])
        return rec

    def history(self, name=None, n=50):
        p = self.root / 'models.jsonl'
        if not p.is_file():
            return []
        out = []
        for line in p.read_text(encoding='utf-8').splitlines():
            if not line.strip():
                continue
            try:
                r = json.loads(line)
            except Exception:
                continue
            if name is None or r.get('name') == name:
                out.append(r)
        return out[-n:]

    def activate(self, name, path=None):
        hist = [r for r in self.history(name) if path is None
                or r['path'] == str(path)]
        if not hist:
            return {'ok': False, 'reason': 'model not registered'}
        rec = hist[-1]
        act = self.root / ('active-%s.json' % name)
        with open(str(act), 'w', encoding='utf-8', newline='') as f:
            f.write(json.dumps(rec, ensure_ascii=False, indent=1))
        return {'ok': True, **rec}

    def active(self, name):
        p = self.root / ('active-%s.json' % name)
        return json.loads(p.read_text(encoding='utf-8')) if p.is_file() \
            else None

    def rollback(self, name):
        hist = self.history(name)
        if len(hist) < 2:
            return {'ok': False, 'reason': 'nothing to roll back to'}
        target = None
        cur = self.active(name)
        for r in reversed(hist[:-1] if cur and
                          hist[-1]['path'] == cur['path'] else hist):
            if cur is None or r['path'] != cur['path']:
                target = r
                break
        if target is None:
            return {'ok': False, 'reason': 'no earlier version'}
        self.activate(name, target['path'])
        with open(str(self.root / 'model-rollbacks.jsonl'), 'a',
                  encoding='utf-8', newline='') as f:
            f.write(json.dumps({'name': name, 'from': (cur or {}).get('path'),
                                'to': target['path'], 'ts': time.time()},
                               ensure_ascii=False) + chr(10))
        return {'ok': True, 'to': target['path'], 'version': target['ts']}


# --------------------------------------------------------- distillation
def _word_features(word, dim=24):
    """Deterministic feature map of a 32-bit instruction word (hashed)."""
    v = np.zeros(dim, dtype=np.float64)
    x = int(word) & 0xFFFFFFFF
    for i in range(dim):
        v[i] = ((x >> (i % 16)) & 0xFF) / 255.0
    for i in range(6):
        v[16 + i] = ((x >> (2 * i)) & 0x3) / 3.0
    return v


def _field_targets(payload, dim=8):
    """Decode fields -> fixed-width numeric target vector."""
    keys = ('op', 'rd', 'rs1', 'rs2', 'imm')
    vals = []
    for k in keys:
        raw = payload.get(k) if isinstance(payload, dict) else None
        try:
            vals.append(float(int(str(raw), 0)) / 255.0)
        except Exception:
            vals.append(0.0)
    while len(vals) < dim:
        vals.append(0.0)
    return np.asarray(vals[:dim], dtype=np.float64)


class StudentModel:
    """Tiny MLP student distilled from real hyper decode labels."""

    def __init__(self, in_dim=24, out_dim=8, hidden=64, seed=11):
        rng = np.random.default_rng(int(seed))
        self.W1 = rng.normal(0, 0.3, (in_dim, hidden))
        self.b1 = np.zeros(hidden)
        self.W2 = rng.normal(0, 0.3, (hidden, out_dim))
        self.b2 = np.zeros(out_dim)
        self.in_dim, self.out_dim, self.hidden = in_dim, out_dim, hidden
        self.trained = False

    def forward(self, X):
        h = np.tanh(X @ self.W1 + self.b1)
        return h @ self.W2 + self.b2

    def train(self, X, Y, epochs=200, lr=0.05, seed=3):
        rng = np.random.default_rng(int(seed))
        n = len(X)
        for _ in range(int(epochs)):
            idx = rng.permutation(n)
            for s in range(0, n, max(1, n // 8)):
                b = idx[s:s + max(1, n // 8)]
                xb, yb = X[b], Y[b]
                h = np.tanh(xb @ self.W1 + self.b1)
                out = h @ self.W2 + self.b2
                do = (out - yb) / max(1, len(b))
                self.W2 -= lr * (h.T @ do)
                self.b2 -= lr * do.sum(axis=0)
                dh = (do @ self.W2.T) * (1 - h ** 2)
                self.W1 -= lr * (xb.T @ dh)
                self.b1 -= lr * dh.sum(axis=0)
        self.trained = True
        return self.evaluate(X, Y)

    def evaluate(self, X, Y):
        pred = self.forward(X)
        mae = float(np.abs(pred - Y).mean())
        return {'mae': round(mae, 4), 'n': int(len(X))}

    def save(self, path):
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        np.savez_compressed(str(p), W1=self.W1, b1=self.b1, W2=self.W2,
                            b2=self.b2)
        return p

    @classmethod
    def load(cls, path):
        z = np.load(str(path))
        m = cls(z['W1'].shape[0], z['W2'].shape[1], z['W1'].shape[1])
        m.W1, m.b1, m.W2, m.b2 = z['W1'], z['b1'], z['W2'], z['b2']
        m.trained = True
        return m


def distill_student(manager=None, tag='HYPER_V3R', n=12, epochs=150,
                    cache=None, out=None, timeout_s=90):
    """Distil a tiny student from REAL hyper decode labels.

    Sampling distillation: n instruction words are decoded by the real
    HyperMoE backend (labels are cached, so repeats are free). When the
    assets/backend are missing the function reports 'unavailable' with the
    reason instead of fabricating labels."""
    from . import neuro as N
    cache = Path(cache) if cache else (
        (Path(manager.root) / 'distill-labels.jsonl') if manager
        else Path('distill-labels.jsonl'))
    labels = []
    if cache.is_file():
        for line in cache.read_text(encoding='utf-8').splitlines():
            if line.strip():
                try:
                    labels.append(json.loads(line))
                except Exception:
                    continue
    have = {int(r['word']) for r in labels}
    probe = N.hyper_probe(tag)
    if not probe.get('ok'):
        return {'status': 'unavailable',
                'reason': str(probe.get('error') or 'no-backend')[:120],
                'labels': len(labels)}
    words = [0x00000093 + 7 * i for i in range(int(n))]
    decoded = 0
    for w in words:
        if w in have:
            continue
        r = N.hyper_decode(tag, w, timeout_s=timeout_s)
        if not r.get('ok'):
            continue
        payload = r.get('result')
        rec = {'word': int(w), 'ts': time.time(),
               'fields': (payload if isinstance(payload, dict)
                          else {'text': str(payload)[:120]})}
        labels.append(rec)
        have.add(int(w))
        decoded += 1
        with open(str(cache), 'a', encoding='utf-8', newline='') as f:
            f.write(json.dumps(rec, ensure_ascii=False) + chr(10))
    if len(labels) < 4:
        return {'status': 'unavailable',
                'reason': 'not enough decoded labels (%d)' % len(labels),
                'labels': len(labels)}
    X = np.stack([_word_features(r['word']) for r in labels])
    Y = np.stack([_field_targets(r['fields']) for r in labels])
    split = max(1, int(len(X) * 0.75))
    stu = StudentModel(X.shape[1], Y.shape[1])
    tr = stu.train(X[:split], Y[:split], epochs=epochs)
    va = stu.evaluate(X[split:], Y[split:]) if len(X) > split else tr
    # versioned artefact per distillation run: the registry keeps every
    # version, so rollback has something to roll back to
    import secrets as _sec
    # unique per run: two distillations inside the same second must still
    # produce distinct versioned artefacts for the registry to roll back
    stamp = time.strftime('%Y%m%d-%H%M%S') + '-' + _sec.token_hex(2)
    path = Path(out) if out else ((Path(manager.root) / 'models'
                                   / ('guard-adapter-%s.npz' % stamp))
                                  if manager
                                  else Path('guard-adapter-%s.npz' % stamp))
    stu.save(path)
    reg = None
    if manager is not None:
        reg = ModelRegistry(Path(manager.root) / 'models').register(
            'guard-adapter', path,
            metrics={'train_mae': tr['mae'], 'val_mae': va['mae'],
                     'labels': len(labels), 'decoded_now': decoded},
            note='sampling distill from %s' % tag)
        try:
            manager.ledger().append('neuro', 'guard-adapter', 'distill',
                                    status='OK', changed=False,
                                    extra={'labels': len(labels),
                                           'val_mae': va['mae']})
        except Exception:
            pass
    return {'status': 'distilled', 'labels': len(labels),
            'decoded_now': decoded, 'path': str(path),
            'train': tr, 'val': va, 'registry': reg}


# --------------------------------------------- neural decision in the loop
def confidence_to_quota(expert_conf, base_max_per_hour=3.0, tier='medium'):
    """Closed loop: expert confidence means RISK confidence, so a higher
    value TIGHTENS the write quota and raises the alert level."""
    c = max(0.0, min(1.0, float(expert_conf or 0.0)))
    factor = 1.0 - 0.5 * c if tier in ('high', 'medium') else 1.0
    quota = max(1, int(round(float(base_max_per_hour) * factor)))
    base = float(base_max_per_hour)
    return {'expert_confidence': round(c, 4), 'tier': tier,
            'base_max_per_hour': base, 'max_per_hour': quota,
            'alert_level': ('high' if c >= 0.7 else
                            'medium' if c >= 0.35 else 'low'),
            'action': ('tighten' if quota < base else
                       'relax' if quota > base else 'hold')}


def modulate_quota(manager, kind='file', target='app:doc.txt', user='USER',
                   base_max_per_hour=3, expert_conf=None, apply=True):
    """Use the neural expert confidence to modulate an object quota
    (closed loop) and record the decision on the ledger."""
    if expert_conf is None:
        expert_conf = 0.5
        try:
            from .neuro import neuro_route
            r = neuro_route('lib', '%s:%s' % (kind, target), 'quota')
            expert_conf = 0.7 if r.get('used') else 0.4
        except Exception:
            pass
    dec = confidence_to_quota(expert_conf, base_max_per_hour,
                             tier=('high' if expert_conf >= 0.5
                                   else 'medium'))
    if apply:
        try:
            manager.guard().object_quota_register(
                kind, target, max_per_hour=dec['max_per_hour'],
                note='neural-modulated conf=%.3f' % expert_conf)
        except Exception as e:
            dec['apply_error'] = str(e)[:80]
    try:
        manager.ledger().append('neuro', '%s:%s' % (kind, target),
                                'quota-modulate', status='OK',
                                changed=False, extra=dec)
    except Exception:
        pass
    return dec


def vector_context(manager, row, name='ledger', k=5, dim=8):
    """Feature-retrieval augmentation: nearest historical ledger events
    for a decision (the vector database as neural context)."""
    try:
        vs = manager.vectors()
        if not (vs.root / name / 'graph.json').is_file():
            vs.create(name, dim)
        hits = vs.search(name, row, k=k)
        return {'available': True, 'hits': len(hits),
                'context': [{'key': h['key'], 'score': h['score'],
                             'meta': h.get('meta')} for h in hits]}
    except Exception as e:
        return {'available': False, 'reason': str(e)[:100]}
