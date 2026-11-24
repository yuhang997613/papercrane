#!/usr/bin/env python3
"""
Papercrane Loss — 复合损失 + PPL 评估 (统一所有变体)

损失策略:
  MSE:      波域重建 (crane v2, proper)
  CE:       分类交叉熵 (crane v3)
  Contrastive: 对比损失 + 硬负挖掘 (crane train, train_v2)
  Regularization: L2 正则
"""

import math
import numpy as np
from typing import Tuple, List, Optional, Callable
from .wave_embedding import WaveEmbedding
from .config import PapercraneConfig


class CompositeLoss:
    def __init__(self, emb: WaveEmbedding, config: PapercraneConfig):
        self.emb = emb
        self.cfg = config

    def compute(self, pred: np.ndarray, target_idx: int) -> Tuple[float, np.ndarray, float, float]:
        target_psi = self.emb[target_idx]
        T = self.cfg.temperature
        D = self.cfg.dim

        mse = float(np.mean((pred - target_psi) ** 2))
        d_mse = 2.0 * (pred - target_psi) / D

        vocab_size = self.emb.vocab_size or 1
        all_scores = np.array([
            -float(np.mean((pred - self.emb[i]) ** 2)) / T
            for i in range(vocab_size)
        ])
        s_max = all_scores.max()
        probs = np.exp(all_scores - s_max)
        probs /= probs.sum()

        d_ce = np.zeros(D)
        for k in range(vocab_size):
            coef = probs[k] - (1.0 if k == target_idx else 0.0)
            d_ce += coef * (pred - self.emb[k]) / (T * D)

        reg = float(np.mean(pred ** 2))
        d_reg = 2.0 * pred / D

        loss = (self.cfg.mse_weight * mse
                + self.cfg.ce_weight * (-math.log(max(probs[target_idx], 1e-10)))
                + self.cfg.reg_weight * reg)
        grad = (self.cfg.mse_weight * d_mse
                + self.cfg.ce_weight * d_ce
                + self.cfg.reg_weight * d_reg)

        ppl = math.exp(-math.log(max(probs[target_idx], 1e-10)))
        return loss, grad, mse, ppl


class ContrastiveLoss:
    """波场对比损失 + 硬负挖掘 (crane train, train_v2)"""

    def __init__(self, emb: WaveEmbedding, dim: int, margin: float = 0.3):
        self.emb = emb
        self.dim = dim
        self.margin = margin

    def compute(self, pred: np.ndarray, target: np.ndarray,
                negatives: List[np.ndarray]) -> Tuple[float, float, float]:
        pos_loss = float(np.mean(np.abs(pred - target) ** 2))

        neg_loss = 0.0
        for neg in negatives:
            sim = float(np.abs(np.vdot(pred, neg)) ** 2 / (
                np.linalg.norm(pred) ** 2 * np.linalg.norm(neg) ** 2 + 1e-10))
            neg_loss += max(0.0, sim - self.margin)

        total = pos_loss + 0.5 * neg_loss
        return total, pos_loss, neg_loss

    def hard_negatives(self, pred: np.ndarray, exclude: List[str],
                       vocab: List[str], top_k: int = 5) -> List[str]:
        candidates = [w for w in vocab if w not in exclude]
        if not candidates:
            return []
        sims = []
        for w in candidates[:100]:
            psi = self.emb[w]
            sim = float(np.abs(np.vdot(pred, psi)) ** 2 / (
                np.linalg.norm(pred) ** 2 * np.linalg.norm(psi) ** 2 + 1e-10))
            sims.append((w, sim))
        sims.sort(key=lambda x: -x[1])
        return [w for w, s in sims[:top_k] if s > 0.3]


def compute_ppl(
    predict_fn: Callable[[List[str]], np.ndarray],
    emb: WaveEmbedding,
    tokens: List[str],
    ctx_len: int = 8,
    vocab_subset: Optional[List[str]] = None,
    max_eval: int = 500,
    temperature: float = 0.05,
) -> Tuple[float, int]:
    vocab = vocab_subset or emb.vocab
    if not vocab:
        return 999, 0
    nll, n = 0.0, 0
    for t in range(ctx_len, min(max_eval, len(tokens) - 1)):
        target = tokens[t]
        if target not in emb:
            continue
        ctx = tokens[max(0, t - ctx_len):t]
        pred = predict_fn(ctx)
        scores = np.array([
            -float(np.mean((pred - emb[w]) ** 2)) / temperature
            for w in vocab
        ])
        sm = scores.max()
        pr = np.exp(scores - sm)
        pr /= pr.sum()
        try:
            target_idx = vocab.index(target)
        except ValueError:
            continue
        nll += -math.log(max(float(pr[target_idx]), 1e-10))
        n += 1
    return math.exp(nll / n) if n else 999, n