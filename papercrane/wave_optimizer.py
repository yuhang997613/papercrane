#!/usr/bin/env python3
"""
WaveOptimizer — 千纸鹤专属优化器

针对波域语言模型的 3 大特性设计:
  1. 单位球约束: 嵌入向量必须在单位球面上 (归一化)
  2. 波场方向性: 嵌入有方向性和相位信息 (复数→实数)
  3. 词频敏感性: 高频词更新多，低频词更新少

优化器族:
  ── WaveAdam: 波域自适应 (Adam + 球面投影 + 词频自适应)
  ── SphereAdam: 纯球面约束 (Riemann 流形上的 Adam)
  ── OrthoAdam: 正交性保持 (Gram 矩阵正则化 + Adam)
  ── FreqAdam: 词频自适应 (基于 token 频率的动态学习率)
"""

import numpy as np
from typing import Dict, Tuple, Optional, List
from dataclasses import dataclass, field


@dataclass
class OptimizerState:
    m: np.ndarray = None
    v: np.ndarray = None
    g: np.ndarray = None
    t: int = 0
    freq: int = 0


class BaseWaveOptimizer:
    def __init__(self, lr: float = 5e-4, beta1: float = 0.9, beta2: float = 0.999, eps: float = 1e-8):
        self.lr = lr
        self.beta1 = beta1
        self.beta2 = beta2
        self.eps = eps
        self._states: Dict[int, OptimizerState] = {}
        self.t_global = 0

    def _get_state(self, key: int, shape: tuple) -> OptimizerState:
        if key not in self._states:
            self._states[key] = OptimizerState(
                m=np.zeros(shape), v=np.zeros(shape), g=np.zeros(shape)
            )
        return self._states[key]

    @staticmethod
    def _sphere_project(param: np.ndarray) -> np.ndarray:
        norm = np.linalg.norm(param) + 1e-10
        return param / norm

    @staticmethod
    def _clip_grad(grad: np.ndarray, max_norm: float = 1.0) -> np.ndarray:
        gn = np.linalg.norm(grad)
        if gn > max_norm:
            return grad * (max_norm / gn)
        return grad

    def reset(self):
        self._states.clear()
        self.t_global = 0


# ═══════════════════════════════════════════════════════════════
# WaveAdam — 波域自适应优化器
# 核心创新: Adam + 球面投影 + 梯度方向保持
# ═══════════════════════════════════════════════════════════════

class WaveAdam(BaseWaveOptimizer):
    """
    波域自适应优化器:
      1. 标准 Adam 一/二阶动量
      2. 更新后投影到单位球面
      3. 梯度方向保持 (只沿切空间移动)
    """

    def step(self, param: np.ndarray, grad: np.ndarray,
             key: Optional[int] = None, lr_scale: float = 1.0) -> None:
        self.t_global += 1
        k = key if key is not None else id(param)
        state = self._get_state(k, param.shape)
        state.t += 1
        state.freq += 1

        grad = self._clip_grad(grad)

        # 切空间投影: 去除径向分量 (仅 1D 嵌入向量)
        if param.ndim == 1:
            param_norm = np.linalg.norm(param) + 1e-10
            radial_component = np.dot(grad, param) / param_norm
            grad_tangent = grad - radial_component * param / param_norm
        else:
            # 2D: 标准 Adam, 不强制球面约束
            grad_tangent = grad

        # Adam 动量更新
        state.m[:] = self.beta1 * state.m + (1 - self.beta1) * grad_tangent
        state.v[:] = self.beta2 * state.v + (1 - self.beta2) * grad_tangent ** 2
        m_hat = state.m / (1 - self.beta1 ** state.t)
        v_hat = state.v / (1 - self.beta2 ** state.t)

        # 自适应更新
        effective_lr = self.lr * lr_scale
        update = effective_lr * m_hat / (np.sqrt(v_hat) + self.eps)
        param -= update

        # 仅 1D 向量做球面投影 (嵌入向量)
        if param.ndim == 1:
            param[:] = self._sphere_project(param)


# ═══════════════════════════════════════════════════════════════
# SphereAdam — Riemann 流形优化器
# 核心创新: 指数映射 (Exponential Map) on Sphere Manifold
# ═══════════════════════════════════════════════════════════════

class SphereAdam(BaseWaveOptimizer):
    """
    Riemann 球面流形优化器:
      1. 切空间梯度
      2. 指数映射 (Exponential Map) 到流形
      3. 自动保持单位范数
    """

    def step(self, param: np.ndarray, grad: np.ndarray,
             key: Optional[int] = None, lr_scale: float = 1.0) -> None:
        self.t_global += 1
        k = key if key is not None else id(param)
        state = self._get_state(k, param.shape)
        state.t += 1
        state.freq += 1

        grad = self._clip_grad(grad)

        # 仅 1D 做切空间投影
        if param.ndim == 1:
            param_norm = np.linalg.norm(param) + 1e-10
            radial = np.dot(grad, param) / (param_norm ** 2)
            grad_tangent = grad - radial * param
        else:
            grad_tangent = grad

        # Adam 动量
        state.m[:] = self.beta1 * state.m + (1 - self.beta1) * grad_tangent
        state.v[:] = self.beta2 * state.v + (1 - self.beta2) * grad_tangent ** 2
        m_hat = state.m / (1 - self.beta1 ** state.t)
        v_hat = state.v / (1 - self.beta2 ** state.t)

        # Riemann 指数映射 (仅 1D)
        effective_lr = self.lr * lr_scale
        xi = effective_lr * m_hat / (np.sqrt(v_hat) + self.eps)

        if param.ndim == 1:
            xi_norm = np.linalg.norm(xi) + 1e-10
            if xi_norm < 1e-10:
                param[:] = self._sphere_project(param)
                return
            param_new = param * np.cos(xi_norm) + (xi / xi_norm) * np.sin(xi_norm)
            param[:] = self._sphere_project(param_new)
        else:
            param -= xi


# ═══════════════════════════════════════════════════════════════
# OrthoAdam — 正交性保持优化器
# 核心创新: Gram 矩阵正则化 + 正交惩罚
# ═══════════════════════════════════════════════════════════════

class OrthoAdam(BaseWaveOptimizer):
    """
    正交性保持优化器:
      1. 标准 Adam 更新
      2. 正交惩罚: 与其他嵌入的点积→最小化
      3. 防止词嵌入语义混淆
    """

    def __init__(self, lr: float = 5e-4, ortho_weight: float = 0.1,
                 beta1: float = 0.9, beta2: float = 0.999, eps: float = 1e-8):
        super().__init__(lr, beta1, beta2, eps)
        self.ortho_weight = ortho_weight
        self._all_params: Dict[int, np.ndarray] = {}

    def step(self, param: np.ndarray, grad: np.ndarray,
             key: Optional[int] = None, lr_scale: float = 1.0,
             ortho_targets: Optional[List[np.ndarray]] = None) -> None:
        self.t_global += 1
        k = key if key is not None else id(param)
        state = self._get_state(k, param.shape)
        state.t += 1
        state.freq += 1

        self._all_params[k] = param

        # 正交惩罚梯度
        if ortho_targets is not None and len(ortho_targets) > 0:
            for other in ortho_targets[:5]:
                overlap = float(np.dot(param, other))
                grad = grad + self.ortho_weight * overlap * other

        grad = self._clip_grad(grad)

        state.m[:] = self.beta1 * state.m + (1 - self.beta1) * grad
        state.v[:] = self.beta2 * state.v + (1 - self.beta2) * grad ** 2
        m_hat = state.m / (1 - self.beta1 ** state.t)
        v_hat = state.v / (1 - self.beta2 ** state.t)

        effective_lr = self.lr * lr_scale
        update = effective_lr * m_hat / (np.sqrt(v_hat) + self.eps)
        param -= update
        param[:] = self._sphere_project(param)


# ═══════════════════════════════════════════════════════════════
# FreqAdam — 词频自适应优化器
# 核心创新: 基于 token 频率的动态学习率调整
# ═══════════════════════════════════════════════════════════════

class FreqAdam(BaseWaveOptimizer):
    """
    词频自适应优化器:
      1. 记录每个参数 (词) 的更新频率
      2. 高频词→学习率衰减 (已稳定)
      3. 低频词→学习率提升 (需更多训练)
    """

    def __init__(self, lr: float = 5e-4, freq_alpha: float = 0.5,
                 beta1: float = 0.9, beta2: float = 0.999, eps: float = 1e-8):
        super().__init__(lr, beta1, beta2, eps)
        self.freq_alpha = freq_alpha

    def step(self, param: np.ndarray, grad: np.ndarray,
             key: Optional[int] = None, lr_scale: float = 1.0) -> None:
        self.t_global += 1
        k = key if key is not None else id(param)
        state = self._get_state(k, param.shape)
        state.t += 1
        state.freq += 1

        grad = self._clip_grad(grad)

        # 频率自适应学习率
        freq = state.freq
        freq_scale = 1.0 / (1.0 + self.freq_alpha * np.log(max(freq, 1)))
        effective_lr = self.lr * lr_scale * freq_scale

        state.m[:] = self.beta1 * state.m + (1 - self.beta1) * grad
        state.v[:] = self.beta2 * state.v + (1 - self.beta2) * grad ** 2
        m_hat = state.m / (1 - self.beta1 ** state.t)
        v_hat = state.v / (1 - self.beta2 ** state.t)

        update = effective_lr * m_hat / (np.sqrt(v_hat) + self.eps)
        param -= update
        param[:] = self._sphere_project(param)


# ═══════════════════════════════════════════════════════════════
# HybridAdam — 混合优化器 (推荐默认)
# 融合: WaveAdam + SphereAdam + FreqAdam
# ═══════════════════════════════════════════════════════════════

class HybridAdam(BaseWaveOptimizer):
    """
    混合优化器 (推荐默认):
      1. 切空间投影 (WaveAdam)
      2. 指数映射 (SphereAdam)
      3. 频率自适应学习率 (FreqAdam)
    """

    def __init__(self, lr: float = 5e-4, freq_alpha: float = 0.5,
                 beta1: float = 0.9, beta2: float = 0.999, eps: float = 1e-8):
        super().__init__(lr, beta1, beta2, eps)
        self.freq_alpha = freq_alpha

    def step(self, param: np.ndarray, grad: np.ndarray,
             key: Optional[int] = None, lr_scale: float = 1.0) -> None:
        self.t_global += 1
        k = key if key is not None else id(param)
        state = self._get_state(k, param.shape)
        state.t += 1
        state.freq += 1

        grad = self._clip_grad(grad)

        # 切空间投影 + 频率自适应 (仅 1D)
        if param.ndim == 1:
            param_norm = np.linalg.norm(param) + 1e-10
            radial = np.dot(grad, param) / (param_norm ** 2)
            grad_tangent = grad - radial * param
        else:
            grad_tangent = grad

        # 频率自适应
        freq_scale = 1.0 / (1.0 + self.freq_alpha * np.log(max(state.freq, 1)))
        effective_lr = self.lr * lr_scale * freq_scale

        # Adam 动量
        state.m[:] = self.beta1 * state.m + (1 - self.beta1) * grad_tangent
        state.v[:] = self.beta2 * state.v + (1 - self.beta2) * grad_tangent ** 2
        m_hat = state.m / (1 - self.beta1 ** state.t)
        v_hat = state.v / (1 - self.beta2 ** state.t)

        # Riemann 指数映射 + 频率缩放 (仅 1D)
        xi = effective_lr * m_hat / (np.sqrt(v_hat) + self.eps)

        if param.ndim == 1:
            xi_norm = np.linalg.norm(xi) + 1e-10
            if xi_norm < 1e-10:
                param[:] = self._sphere_project(param)
                return
            param_new = param * np.cos(xi_norm) + (xi / xi_norm) * np.sin(xi_norm)
            param[:] = self._sphere_project(param_new)
        else:
            param -= xi


# ═══════════════════════════════════════════════════════════════
# 优化器工厂
# ═══════════════════════════════════════════════════════════════

class WaveOptimizerFactory:
    _registry = {
        'wave': WaveAdam,
        'sphere': SphereAdam,
        'ortho': OrthoAdam,
        'freq': FreqAdam,
        'hybrid': HybridAdam,
        'adamw': None,
    }

    @classmethod
    def create(cls, name: str = 'hybrid', **kwargs) -> BaseWaveOptimizer:
        if name == 'adamw':
            from .adamw import AdamW
            return AdamW(**kwargs)
        cls_opt = cls._registry.get(name)
        if cls_opt is None:
            raise ValueError(f"Unknown optimizer: {name}. Choose from {list(cls._registry.keys())}")
        return cls_opt(**kwargs)

    @classmethod
    def list_optimizers(cls) -> List[str]:
        return list(cls._registry.keys())