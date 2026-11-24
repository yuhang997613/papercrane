#!/usr/bin/env python3
"""
Papercrane AdamW — 统一优化器
消除 crane_v2/v3/train/gpt/gpt2 中 5 处重复实现
"""

import numpy as np
from typing import Dict, Tuple, Optional


class AdamW:
    def __init__(self, lr: float = 5e-4, wd: float = 1e-4,
                 beta1: float = 0.9, beta2: float = 0.999, eps: float = 1e-8):
        self.lr = lr
        self.wd = wd
        self.beta1 = beta1
        self.beta2 = beta2
        self.eps = eps
        self.t = 0
        self._states: Dict[int, Tuple[np.ndarray, np.ndarray]] = {}

    def step(self, param: np.ndarray, grad: np.ndarray,
             key: Optional[int] = None, decay: bool = True) -> None:
        self.t += 1
        k = key if key is not None else id(param)
        if k not in self._states:
            self._states[k] = (np.zeros_like(param), np.zeros_like(param))
        m, v = self._states[k]

        gn = np.linalg.norm(grad)
        if gn > 1.0:
            grad = grad * (1.0 / gn)

        m[:] = self.beta1 * m + (1 - self.beta1) * grad
        v[:] = self.beta2 * v + (1 - self.beta2) * grad ** 2
        m_hat = m / (1 - self.beta1 ** self.t)
        v_hat = v / (1 - self.beta2 ** self.t)
        param -= self.lr * m_hat / (np.sqrt(v_hat) + self.eps)
        if decay:
            param -= self.lr * self.wd * param

    def reset(self):
        self.t = 0
        self._states.clear()