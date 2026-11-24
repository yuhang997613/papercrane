#!/usr/bin/env python3
"""
Papercrane Ensemble — 集成学习

策略:
  - bagging: 多鹤投票平均
  - stacking: 元学习器融合
  - boosting: 级联纠错
"""

import numpy as np
from typing import List, Tuple
from .papercrane import Papercrane


class Ensemble:
    def __init__(self, cranes: List[Papercrane] = None):
        self.cranes = cranes or []
        self._weights = np.ones(len(self.cranes)) / max(1, len(self.cranes))

    def add(self, crane: Papercrane, weight: float = 1.0):
        self.cranes.append(crane)
        self._weights = np.append(self._weights, weight)
        self._weights /= self._weights.sum()

    def predict(self, ctx: List[str]) -> np.ndarray:
        if not self.cranes:
            return np.zeros(64)
        preds = [crane.predict(ctx) for crane in self.cranes]
        # 对齐维度
        min_dim = min(p.shape[0] for p in preds)
        aligned = [p[:min_dim] for p in preds]
        weighted = sum(w * p for w, p in zip(self._weights, aligned))
        return weighted / (np.linalg.norm(weighted) + 1e-10)

    def confidence(self, ctx: List[str]) -> float:
        if len(self.cranes) < 2:
            return 1.0
        preds = [crane.predict(ctx) for crane in self.cranes]
        # 对齐维度
        min_dim = min(p.shape[0] for p in preds)
        preds = [p[:min_dim] for p in preds]
        avg = np.mean(preds, axis=0)
        avg_norm = avg / (np.linalg.norm(avg) + 1e-10)
        similarities = [float(np.dot(p, avg_norm) / (
            np.linalg.norm(p) * np.linalg.norm(avg_norm) + 1e-10)) for p in preds]
        return float(np.mean(similarities))

    def update_weights(self, losses: List[float]):
        """根据损失更新权重 (boosting风格)"""
        self._weights = np.array([1.0 / max(l, 1e-8) for l in losses])
        self._weights /= self._weights.sum()

    def summary(self) -> str:
        return f"Ensemble({len(self.cranes)} cranes) weights={[f'{w:.2f}' for w in self._weights]}"