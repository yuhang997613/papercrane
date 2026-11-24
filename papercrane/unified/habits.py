# habits.py - ELNN user-habit fingerprint with gradual adaptation
# Uses the real neurocognitive emotional LNN (SimpleEmotionalLNN) when
# available; falls back to a numpy liquid reservoir otherwise.
# Every guarded user action (audit event) feeds an online profile.
# Adaptation is prototype-memory based: up to MAX_PROTOS window-embedding
# prototypes with adaptive EMA, a robust median/MAD anomaly decision, and
# oscillation fusion so alternating A/B routines read as one habit.
from __future__ import annotations
import collections
import json
import math
import time
from pathlib import Path

import numpy as np

ACTIONS = ['repo_commit', 'repo_checkout', 'repo_branch', 'fs_write',
           'fs_read', 'fs_rm', 'image_build', 'image_run', 'queue_put',
           'queue_get', 'channel_send', 'channel_recv', 'logon',
           'sched_submit', 'acl_change', 'user_create', 'guard_poll',
           'guard_drift', 'other']
OBJ_KINDS = ['file', 'repo', 'image', 'queue', 'channel', 'config', 'job',
             'other']
FEAT_DIM = len(ACTIONS) + len(OBJ_KINDS) + 2  # + hour/24 + weekday/7
WINDOW = 6
ALPHA = 0.15
MAX_PROTOS = 3          # prototype-memory capacity per user
_NOV_MAXLEN = 64        # persisted novelty history for robust stats
_SPAWN_NOV = 0.35       # novelty above this opens a new prototype
_MAD_K = 1.4826         # MAD -> sigma scale (normal-ish distribution)
_MAD_FLOOR = 0.02       # never let the robust threshold collapse to ~0


def _feature(action, otype, ts=None):
    """Sparse-ish fixed-dim feature vector for one habit event."""
    v = [0.0] * FEAT_DIM
    a = action if action in ACTIONS else 'other'
    o = otype if otype in OBJ_KINDS else 'other'
    v[ACTIONS.index(a)] = 1.0
    v[len(ACTIONS) + OBJ_KINDS.index(o)] = 1.0
    t = time.localtime(ts if ts is not None else time.time())
    v[-2] = t.tm_hour / 24.0
    v[-1] = t.tm_wday / 7.0
    return v


def _normalize(v):
    """Unit-normalize a vector (direction is all cosine cares about)."""
    n = math.sqrt(sum(x * x for x in v))
    if n < 1e-12:
        return [0.0] * len(v)
    inv = 1.0 / n
    return [x * inv for x in v]


def _median(xs):
    """median = sorted(xs)[len // 2] (upper-middle on even counts)."""
    if not xs:
        return 0.0
    s = sorted(xs)
    return s[len(s) // 2]


def _robust_stats(novs):
    """Median/MAD novelty stats plus the robust anomaly threshold.

    threshold = median + 2 * 1.4826 * max(MAD, 0.02); None when empty."""
    if not novs:
        return 0.0, 0.0, None
    med = _median(novs)
    ad = sorted(abs(x - med) for x in novs)
    mad = ad[len(ad) // 2]
    thr = med + 2.0 * _MAD_K * max(mad, _MAD_FLOOR)
    return med, mad, thr


class _NumpyLNN:
    """Liquid-echo fallback when torch / neurocognitive is unavailable."""

    def __init__(self, input_dim, hidden_dim=32, num_neurons=10):
        import numpy as np
        self.np = np
        self.dim = input_dim
        self.n = num_neurons
        rng = np.random.RandomState(0)
        self.w_in = rng.randn(num_neurons, input_dim) * 0.4
        w = rng.randn(num_neurons, num_neurons) * 0.5
        mask = rng.rand(num_neurons, num_neurons) < 0.35
        self.w = w * mask
        rho = max(abs(np.linalg.eigvals(self.w)).max(), 1e-6)
        self.w *= 0.9 / rho
        self.h = None

    def forward(self, x, reset=True):
        np = self.np
        if reset or self.h is None:
            self.h = np.zeros((x.shape[0], self.n))
        outs = []
        for t in range(x.shape[1]):
            u = x[:, t, :]
            self.h = (1 - 0.4) * self.h + 0.4 * np.tanh(
                u @ self.w_in.T + self.h @ self.w.T)
            outs.append(self.h.copy())
        out = np.stack(outs, axis=1)
        return out, {'engine': 'numpy-lnn-fallback'}


def _make_engine(dim):
    try:
        import torch  # noqa
        from neurocognitive.emotional_liquid_network import SimpleEmotionalLNN
        torch.manual_seed(42)
        net = SimpleEmotionalLNN(input_dim=dim, hidden_dim=64, emotion_dim=4,
                                 num_neurons=24)
        net.eval()
        return net, 'elnn(neurocognitive)', 'torch'
    except Exception:
        return _NumpyLNN(dim), 'elnn(numpy-fallback)', 'numpy'


def _window_bag(window):
    """Composition of the window (mean one-hot + hour/dow)."""
    n = len(window)
    return [sum(w[i] for w in window) / n for i in range(len(window[0]))]


def _embed(engine, window):
    """Embedding of an event window: ELNN liquid-state (memory/temporal)
    concatenated with the window bag (composition) -> list[float]."""
    eng = engine[0]
    if hasattr(eng, 'w_in'):  # numpy liquid reservoir
        out, _ = eng.forward(np.asarray([window], dtype=np.float64), reset=True)
        state = [float(x) for x in out[0, -1, :]]
    else:  # real neurocognitive ELNN: reservoir hidden state
        import torch
        torch.manual_seed(42)
        with torch.no_grad():
            x = torch.tensor([window], dtype=torch.float32)
            emotion = eng.emotion_encoder(x)
            lnn_in = torch.cat([x, emotion], -1)
            states, _diag = eng.liquid_cell(lnn_in)
            state = [float(v) for v in states[0, -1, :]]
    return state + _window_bag(window)


def _cos(a, b):
    na = math.sqrt(sum(x * x for x in a)) or 1.0
    nb = math.sqrt(sum(x * x for x in b)) or 1.0
    return sum(x * y for x, y in zip(a, b)) / (na * nb)


class HabitFingerprint:
    """Per-user online habit profile (persisted, adapts gradually).

    Event windows are embedded and matched against a small prototype memory
    (up to MAX_PROTOS) so oscillating A/B routines keep per-window novelty
    low instead of smearing one EMA midpoint.  The anomaly decision uses
    robust median/MAD statistics over a persisted novelty deque; the legacy
    'mu'/'sigma' EMA fields are still tracked for backward compatibility.
    """

    def __init__(self, root, user, alpha=ALPHA, window=WINDOW):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.user = str(user)
        self.alpha = alpha
        self.window = window
        self._file = self.root / (self.user + '.json')
        self._buf = []
        self._engine = None
        self.protos = []          # [{v: embedding(list), n: count}]
        self._novq = collections.deque(maxlen=_NOV_MAXLEN)
        self._recent_e = collections.deque(maxlen=6)
        self._recent_n = collections.deque(maxlen=6)
        self._last_e = None
        self._last_nov = None
        self._thr = 0.0
        self._load()

    def _load(self):
        import os
        if self._file.exists() and os.path.getsize(self._file) > 0:
            try:
                st = json.loads(self._file.read_text(encoding='utf-8'))
                self.fp = st.get('fp', [])
                self.n_windows = int(st.get('n_windows', 0))
                self.mu = float(st.get('mu', 0.0))
                self.sigma = float(st.get('sigma', 0.1))
                self.engine_name = st.get('engine', '?')
                raw = st.get('nov_deque') or []
                self._novq = collections.deque(
                    [float(x) for x in raw], maxlen=_NOV_MAXLEN)
                rawp = st.get('protos')
                if isinstance(rawp, list) and rawp:
                    self.protos = [{'v': _normalize(list(p['v'])),
                                    'n': int(p.get('n', 1))} for p in rawp]
                elif self.fp:
                    # legacy file (no protos): seed from the stored fp
                    self.protos = [{'v': _normalize(self.fp),
                                    'n': max(1, self.n_windows)}]
                _, _, thr = _robust_stats(self._novq)
                self._thr = 0.0 if thr is None else thr
            except Exception:
                self._fresh()
        else:
            self._fresh()

    def _fresh(self):
        self.fp = []
        self.n_windows = 0
        self.mu = 0.0
        self.sigma = 0.1
        self.engine_name = '?'
        self.protos = []
        self._novq = collections.deque(maxlen=_NOV_MAXLEN)
        self._recent_e = collections.deque(maxlen=6)
        self._recent_n = collections.deque(maxlen=6)
        self._last_e = None
        self._last_nov = None
        self._thr = 0.0

    def _save(self):
        (self.root / (self.user + '.json')).write_text(
            json.dumps({'user': self.user, 'fp': self.fp,
                        'n_windows': self.n_windows, 'mu': self.mu,
                        'sigma': self.sigma, 'alpha': self.alpha,
                        'engine': self.engine_name,
                        'protos': [{'v': p['v'], 'n': p['n']}
                                   for p in self.protos],
                        'nov_deque': list(self._novq)},
                       ensure_ascii=False),
            encoding='utf-8')

    def _ensure_engine(self):
        if self._engine is None:
            self._engine = _make_engine(FEAT_DIM)
            if self.engine_name == '?':
                self.engine_name = self._engine[1]
        return self._engine

    def _rebuild_fp(self):
        """Back-compat fp = count-weighted mean of prototypes, normalized."""
        if not self.protos:
            self.fp = []
            return
        d = len(self.protos[0]['v'])
        tot = sum(p['n'] for p in self.protos) or 1.0
        acc = [0.0] * d
        for p in self.protos:
            w = p['n'] / tot
            for k in range(d):
                acc[k] += w * p['v'][k]
        self.fp = _normalize(acc)

    def _nearest(self, e):
        return max(range(len(self.protos)),
                   key=lambda j: _cos(e, self.protos[j]['v']))

    def _maybe_fuse(self):
        """Oscillation fusion: recognize alternating A/B as one habit.

        If the last 6 novelties alternate above/below their median at least
        3 times while BOTH extremes stay far from every prototype, average
        the two most frequent window embeddings into one prototype so the
        alternation itself is the habit (guard: n_windows >= 12)."""
        if self.n_windows < 12 or len(self._recent_e) < 6:
            return
        rn = list(self._recent_n)
        med = _median(rn)
        if med <= 0.0:
            return
        flips = sum(1 for k in range(1, 6)
                    if (rn[k - 1] > med) != (rn[k] > med))
        if flips < 3:
            return
        # both extremes must stay far from every prototype (the window's
        # novelty IS its nearest-prototype distance), and the swing must be
        # real - this keeps well-separated A/B prototypes from being merged
        # just because one transient outlier passed through.
        if min(rn) < 0.06 or (max(rn) - min(rn)) < 0.08:
            return
        emb = list(self._recent_e)
        used = [False] * 6
        clusters = []
        for k in range(6):
            if used[k]:
                continue
            cl = [emb[k]]
            used[k] = True
            for m in range(k + 1, 6):
                if not used[m] and _cos(emb[k], emb[m]) > 0.90:
                    cl.append(emb[m])
                    used[m] = True
            clusters.append(cl)
        clusters.sort(key=len, reverse=True)
        big = [c for c in clusters if len(c) >= 2]
        if len(big) < 2:
            return
        c1, c2 = big[0], big[1]
        dim = len(emb[0])
        mean1 = [sum(v[j] for v in c1) / len(c1) for j in range(dim)]
        mean2 = [sum(v[j] for v in c2) / len(c2) for j in range(dim)]
        if _cos(mean1, mean2) > 0.92:
            return  # the two modes are not really distinct
        fused = _normalize([a + b for a, b in zip(mean1, mean2)])
        count = max(len(c1), len(c2))
        drop = set()
        for m in (mean1, mean2):
            if not self.protos:
                break
            j = max(range(len(self.protos)),
                    key=lambda q: _cos(m, self.protos[q]['v']))
            if _cos(m, self.protos[j]['v']) > 0.85:
                drop.add(j)
        keep = [p for k, p in enumerate(self.protos) if k not in drop]
        keep.append({'v': fused, 'n': count})
        if len(keep) > MAX_PROTOS:
            keep.sort(key=lambda p: p['n'])
            keep = keep[-MAX_PROTOS:]
        self.protos = keep
        self._recent_e.clear()
        self._recent_n.clear()
        self._rebuild_fp()

    def novelty_of(self, action, otype='-', ts=None):
        """Novelty of one event against the nearest prototype (no update)."""
        if not self.protos:
            return 1.0, False
        feats = [_feature(action, otype, ts)] * self.window  # single-event probe
        e = _normalize(_embed(self._ensure_engine(), feats))
        i = self._nearest(e)
        nov = max(0.0, 1.0 - _cos(e, self.protos[i]['v']))
        return nov, self._is_anomalous(nov)

    def _is_anomalous(self, nov):
        if self.n_windows < 8:
            return False
        _, _, thr = _robust_stats(self._novq)
        if thr is None:
            return False
        return nov > thr

    def record(self, action, otype='-', name='-', ts=None):
        """Feed one action; every `window` events -> ELNN embedding update."""
        self._ensure_engine()
        self._buf.append(_feature(action, otype, ts))
        out = {'novelty': None, 'anomalous': None, 'adapted': False,
               'windows': self.n_windows, 'engine': self.engine_name}
        if len(self._buf) < self.window:
            return out
        win = self._buf[:self.window]
        del self._buf[:self.window]
        e = _normalize(_embed(self._engine, win))
        self._last_e = e
        nov = None
        if self.protos:
            i = self._nearest(e)
            nov = max(0.0, 1.0 - _cos(e, self.protos[i]['v']))
            self._last_nov = nov
            out['novelty'] = round(nov, 4)
            out['anomalous'] = self._is_anomalous(nov)
            # legacy adaptive mu/sigma tracking (back-compat profile fields)
            self.mu = 0.9 * self.mu + 0.1 * nov
            self.sigma = 0.9 * self.sigma + 0.1 * abs(nov - self.mu)
            _, _, thr = _robust_stats(self._novq)
            self._thr = 0.0 if thr is None else thr
            # prototype memory: spawn a fresh prototype instead of smearing
            # when the window is far from everything seen so far (warmup:
            # only once at least 3 windows exist).
            post = self.n_windows + 1
            if (nov > _SPAWN_NOV and post >= 3
                    and len(self.protos) < MAX_PROTOS):
                self.protos.append({'v': list(e), 'n': 1})
            else:
                # adaptive EMA update of the matched prototype; established
                # prototypes (large n, low novelty) drift very slowly
                p = self.protos[i]
                n = p['n']
                aeff = (self.alpha * (1.0 - min(1.0, nov))
                        / (1.0 + math.log(1.0 + n)))
                p['v'] = _normalize(
                    [aeff * ex + (1.0 - aeff) * px
                     for ex, px in zip(e, p['v'])])
                p['n'] = n + 1
            self._novq.append(nov)
        else:
            self.protos.append({'v': list(e), 'n': 1})
        self.n_windows += 1
        self._recent_e.append(list(e))
        self._recent_n.append(nov if nov is not None else 0.0)
        self._maybe_fuse()
        self._rebuild_fp()
        out['adapted'] = True
        out['windows'] = self.n_windows
        self._save()
        return out

    def ingest_audit(self, sec, n=None):
        """Learn from the security kernel audit trail (user-attributed)."""
        evs = sec.audit_tail(n if n else 10 ** 9)
        mine = [e for e in evs if e.get('uid') == self.user
                and e.get('reason') != 'habit']
        for e in mine:
            action = str(e.get('action', 'other')).replace('.', '_')
            action = action if action in ACTIONS else 'other'
            self.record(action, otype=str(e.get('otype', 'other')),
                        name=str(e.get('obj', '-')), ts=None)
        return len(mine)

    def profile(self):
        return {'user': self.user, 'windows': self.n_windows,
                'vector': [round(x, 6) for x in (self.fp or [])],
                'mu': round(self.mu, 4), 'sigma': round(self.sigma, 4),
                'engine': self.engine_name, 'alpha': self.alpha,
                'buffer': len(self._buf),
                'threshold': round(self._thr, 4),
                'protos': [{'v': [round(x, 6) for x in p['v']], 'n': p['n']}
                           for p in self.protos]}

    def similarity(self, other):
        """cosine between two users' fingerprints (habit closeness)."""
        if not self.fp or not other.fp:
            return 0.0
        return round(_cos(self.fp, other.fp), 4)

    @staticmethod
    def risk_class(novelty):
        """Map a novelty score to a logon-risk class.

        <= 0.25 -> 'low', <= 0.55 -> 'medium', otherwise 'high'."""
        n = float(novelty)
        if n <= 0.25:
            return 'low'
        if n <= 0.55:
            return 'medium'
        return 'high'

    def classify(self):
        """Convenience: risk class of the stored drift mean (mu)."""
        return self.risk_class(self.mu)