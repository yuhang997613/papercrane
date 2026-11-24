#!/usr/bin/env python3
"""
Papercrane Config — 千纸鹤统一配置系统

从所有 crane 变体中提取的超参数统一管理：
  crane v1:  QWT + WATT + MoE
  crane v2:  SSM 梯度 + 序列编码
  crane v3:  GRU + 复合损失
  crane word: SSM + 流形残差 + 注意力门控
  crane proper: 正交初始化 + AdamW + 梯度裁剪
  crane train: 波场对比损失 + 硬负挖掘
"""

from dataclasses import dataclass
from typing import Optional, List, Dict
from enum import IntEnum


class CraneVariant(IntEnum):
    V1_QWT_WATT = 0
    V2_SSM_GRAD = 1
    V3_GRU_COMPOSITE = 2
    WORD_SSM_MANIFOLD = 3
    PROPER_ADAMW = 4
    TRAIN_CONTRASTIVE = 5
    FINAL_CHAR = 6


class FoldStrategy(IntEnum):
    NONE = 0
    QUANTIZE = 1
    PRUNE = 2
    DISTILL = 3
    COMPRESS = 4


class AgentCapability(IntEnum):
    INFER = 0
    TRAIN = 1
    MEMORY = 2
    TOOL_USE = 3
    PLAN = 4
    REFLECT = 5
    COLLABORATE = 6


@dataclass
class PapercraneConfig:
    """千纸鹤核心配置 — 所有 crane 变体的超参数交集"""
    # ── 波域 ──
    dim: int = 64
    hidden: int = 128
    n_layers: int = 2
    n_experts: int = 8

    # ── 训练 ──
    lr: float = 5e-4
    wd: float = 1e-4
    grad_clip: float = 1.0
    beta1: float = 0.9
    beta2: float = 0.999

    # ── 上下文 ──
    ctx_len: int = 8
    temperature: float = 0.05

    # ── 损失权重 ──
    mse_weight: float = 0.3
    ce_weight: float = 0.7
    contrast_weight: float = 0.3
    reg_weight: float = 0.01

    # ── 纸鹤特性 ──
    variant: CraneVariant = CraneVariant.V3_GRU_COMPOSITE
    fold_strategy: FoldStrategy = FoldStrategy.NONE
    capabilities: List[int] = None

    # ── 端侧 ──
    pcu_count: int = 1
    precision: int = 16
    quantized: bool = False
    max_memory_mb: float = 8.0

    # ── Agent ──
    agent_id: str = ""
    agent_group: str = ""
    max_memory_slots: int = 256
    tool_registry: str = "default"

    # ── Phase 0-4 量子通信融合配置 ──
    enable_quantum_bridge: bool = False
    quantum_sql: bool = False
    quantum_tx: bool = False
    quantum_vc: bool = False
    n_tx_channels: int = 8

    # Phase 1
    moe_cognitive_domain: bool = False
    cognitive_experts: int = 8
    elnn_post_process: bool = False
    elnn_emotion_dim: int = 8

    # Phase 2
    sync_domain: str = "kuramoto"
    sync_experts: int = 4
    sync_interval_ms: float = 10.0

    # Phase 3
    physics_moe: bool = False
    tda_features: bool = True
    string_modes: int = 64

    # Phase 4
    cognitive_routing: str = "three_layer"
    cpbl_enabled: bool = True
    meta_reflection: bool = True
    checkpoint_interval: int = 100

    def __post_init__(self):
        if self.capabilities is None:
            self.capabilities = [AgentCapability.INFER]

    def to_v1(self) -> dict:
        return {'dim': self.dim, 'n_layers': self.n_layers,
                'n_experts': self.n_experts, 'n_pcu': self.pcu_count}

    def to_v2(self) -> dict:
        return {'dim': self.dim, 'lr': self.lr, 'layers': self.n_layers}

    def to_v3(self) -> dict:
        return {'dim': self.dim, 'hidden': self.hidden, 'lr': self.lr,
                'wd': self.wd, 'ctx_len': self.ctx_len}

    def to_word(self) -> dict:
        return {'dim': self.dim, 'layers': self.n_layers, 'lr': self.lr}

    def to_proper(self) -> dict:
        return {'dim': self.dim, 'layers': self.n_layers}

    def to_train(self) -> dict:
        return {'dim': self.dim, 'layers': self.n_layers, 'lr': self.lr}

    def clone_with(self, **overrides) -> 'PapercraneConfig':
        d = {k: v for k, v in self.__dict__.items()}
        d.update(overrides)
        return PapercraneConfig(**d)