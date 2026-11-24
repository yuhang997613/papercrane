#!/usr/bin/env python3
"""
Papercrane Layers — 所有变体的神经网络层

层目录:
  WATT:   波域自注意力 (crane v1)
  MoE:    专家路由 (crane v1)
  SSMCell: Mamba 风格状态空间模型 (crane v2, crane word)
  ManifoldResidual: 流形保持残差 (crane word)
  AttnResidual: 注意力门控残差 (crane word)
  WaveGRUCell: 波域 GRU 单元 (crane v3)
  WaveGRU: 波域 GRU 序列编码器 (crane v3)
"""

import numpy as np
from typing import Tuple, List, Dict, Optional
from .wave_optimizer import WaveAdam, BaseWaveOptimizer, HybridAdam


# ══════════════════════════════════════════════════
# WATT — 波域自注意力层 (crane v1)
# ══════════════════════════════════════════════════

class WATT:
    def __init__(self, dim: int, lr: float = 5e-4, optimizer: Optional[BaseWaveOptimizer] = None):
        self.dim = dim
        self.W = np.random.randn(dim, dim) * 0.02
        self.optim = optimizer or WaveAdam(lr)

    def forward(self, psi: np.ndarray) -> np.ndarray:
        out = self.W @ psi
        return out / (np.linalg.norm(out) + 1e-8)

    def backward(self, grad: np.ndarray, psi_in: np.ndarray) -> np.ndarray:
        dW = np.outer(grad, psi_in)
        self.optim.step(self.W, dW)
        return self.W.T @ grad


# ══════════════════════════════════════════════════
# MoE — 专家路由层 (crane v1)
# ══════════════════════════════════════════════════

class MoE:
    def __init__(self, dim: int, n_experts: int = 8):
        self.dim = dim
        self.n_experts = n_experts
        self.W = np.random.randn(dim, n_experts) * 0.02

    def forward(self, psi: np.ndarray) -> Tuple[int, float]:
        scores = np.abs(psi @ self.W)
        expert = int(np.argmax(scores))
        return expert, float(scores[expert])


# ══════════════════════════════════════════════════
# SSM — Mamba 风格状态空间模型 (crane v2, crane word)
# ══════════════════════════════════════════════════

class SSMCell:
    def __init__(self, dim: int, lr: float = 3e-4, optimizer: Optional[BaseWaveOptimizer] = None):
        self.dim = dim
        self.A = np.random.randn(dim, dim) * 0.01
        self.B = np.random.randn(dim, 1) * 0.01
        self.C = np.random.randn(1, dim) * 0.01
        self.h = np.zeros(dim)
        self.optim = optimizer or WaveAdam(lr)

    def forward(self, x: np.ndarray) -> np.ndarray:
        Ah = self.A @ self.h
        Bx = (self.B * x).flatten()
        self.h = np.tanh(Ah + Bx)
        return (self.C @ self.h).flatten()

    def backward(self, dL_dh: np.ndarray) -> np.ndarray:
        dh = dL_dh * (1 - self.h ** 2)
        dA = np.outer(dh, self.h)
        self.optim.step(self.A, dA)
        return self.A.T @ dh

    def reset(self):
        self.h = np.zeros(self.dim)


# ══════════════════════════════════════════════════
# 流形残差 + 注意力门控 (crane word)
# ══════════════════════════════════════════════════

class ManifoldResidual:
    def __call__(self, psi: np.ndarray, delta: np.ndarray) -> np.ndarray:
        tangent = delta - np.dot(delta, psi) * psi
        return (psi + tangent) / (np.linalg.norm(psi + tangent) + 1e-10)


class AttnResidual:
    def __init__(self, dim: int = 64):
        self.gate = np.random.randn(dim) * 0.01

    def __call__(self, psi_in: np.ndarray, psi_out: np.ndarray) -> np.ndarray:
        g = 1.0 / (1.0 + np.exp(-self.gate))
        return g * psi_out + (1.0 - g) * psi_in


# ══════════════════════════════════════════════════
# WaveGRU — 波域 GRU (crane v3)
# ══════════════════════════════════════════════════

class WaveGRUCell:
    def __init__(self, input_dim: int, hidden_dim: int):
        scale = 0.01
        self.W_z = np.random.randn(hidden_dim, input_dim) * scale
        self.U_z = np.random.randn(hidden_dim, hidden_dim) * scale
        self.b_z = np.zeros(hidden_dim)
        self.W_r = np.random.randn(hidden_dim, input_dim) * scale
        self.U_r = np.random.randn(hidden_dim, hidden_dim) * scale
        self.b_r = np.zeros(hidden_dim)
        self.W_h = np.random.randn(hidden_dim, input_dim) * scale
        self.U_h = np.random.randn(hidden_dim, hidden_dim) * scale
        self.b_h = np.zeros(hidden_dim)
        param_names = ['W_z', 'U_z', 'b_z', 'W_r', 'U_r', 'b_r', 'W_h', 'U_h', 'b_h']
        self._optims = {n: WaveAdam(lr=5e-5) for n in param_names}

    @staticmethod
    def _sigmoid(x: np.ndarray) -> np.ndarray:
        return 1.0 / (1.0 + np.exp(-x))

    def forward(self, x: np.ndarray, h: np.ndarray) -> Tuple[np.ndarray, dict]:
        z = self._sigmoid(self.W_z @ x + self.U_z @ h + self.b_z)
        r = self._sigmoid(self.W_r @ x + self.U_r @ h + self.b_r)
        h_tilde = np.tanh(self.W_h @ x + self.U_h @ (r * h) + self.b_h)
        h_new = (1.0 - z) * h + z * h_tilde
        return h_new, {'z': z, 'r': r, 'h_tilde': h_tilde, 'x': x, 'h_prev': h}

    def backward_single(self, grad_h: np.ndarray, cache: dict) -> Tuple[np.ndarray, np.ndarray]:
        z, r = cache['z'], cache['r']
        h_tilde = cache['h_tilde']
        x, h_prev = cache['x'], cache['h_prev']

        dh_tilde = grad_h * z
        dtanh = dh_tilde * (1.0 - h_tilde ** 2)
        dW_h = np.outer(dtanh, x)
        dU_h = np.outer(dtanh, r * h_prev)
        db_h = dtanh

        dz = grad_h * (h_tilde - h_prev)
        dz_sig = dz * z * (1.0 - z)
        dW_z = np.outer(dz_sig, x)
        dU_z = np.outer(dz_sig, h_prev)
        db_z = dz_sig

        self._optims['W_h'].step(self.W_h, dW_h)
        self._optims['U_h'].step(self.U_h, dU_h)
        self._optims['b_h'].step(self.b_h, db_h)
        self._optims['W_z'].step(self.W_z, dW_z)
        self._optims['U_z'].step(self.U_z, dU_z)
        self._optims['b_z'].step(self.b_z, db_z)

        grad_x = self.W_h.T @ dtanh + self.W_z.T @ dz_sig
        grad_h_next = self.U_h.T @ (dtanh * r) + self.U_z.T @ dz_sig
        return grad_x, grad_h_next


class WaveGRU:
    def __init__(self, input_dim: int, hidden_dim: int, output_dim: Optional[int] = None):
        self.input_dim = input_dim
        self.hidden_dim = hidden_dim
        self.output_dim = output_dim or input_dim
        self.cell = WaveGRUCell(input_dim, hidden_dim)
        self.W_out = np.random.randn(self.output_dim, hidden_dim) * 0.01
        self._opt_out = WaveAdam(lr=5e-5)

    def forward(self, seq: np.ndarray) -> Tuple[np.ndarray, List[dict]]:
        T = len(seq)
        h = np.zeros(self.hidden_dim)
        caches = []
        for t in range(T):
            h, cache = self.cell.forward(seq[t], h)
            caches.append(cache)
        pred = self.W_out @ h
        return pred, caches

    def backward(self, grad_pred: np.ndarray, caches: List[dict]) -> np.ndarray:
        grad_h = self.W_out.T @ grad_pred
        last_cache = caches[-1]
        final_h = last_cache['z'] * last_cache['h_tilde'] + (1.0 - last_cache['z']) * last_cache['h_prev']
        self._opt_out.step(self.W_out, np.outer(grad_pred, final_h))

        grad_seq = np.zeros((len(caches), self.input_dim))
        for t_rev in range(len(caches) - 1, -1, -1):
            grad_x, grad_h = self.cell.backward_single(grad_h, caches[t_rev])
            grad_seq[t_rev] = grad_x
        return grad_seq