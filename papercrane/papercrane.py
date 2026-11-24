#!/usr/bin/env python3
"""
Papercrane — 千纸鹤核心类

Thousand Papercrane 设计哲学:
  每只 Papercrane 是一只"纸鹤":
    - 可折叠 (Fold):    量化/剪枝/蒸馏 缩减体积
    - 可展开 (Unfold):  加载完整模型参数
    - 可飞行 (Fly):     执行推理/训练任务
    - 可回收 (Recycle): 释放资源, 复用内存
    - 可复制 (Clone):   深拷贝到新 PCU
    - 可合并 (Merge):   多只纸鹤集成学习
    - 可进化 (Evolve):  在线学习更新参数

  每只 Papercrane 同时是 Model (波域语言模型) 和 Agent (智能体):
    - Model:     波场嵌入 + WATT/GRU/SSM 层 + 损失函数
    - Agent:     记忆 + 策略 + 工具 + 协作

架构:
  Papercrane
  ├── Model 层
  │   ├── emb: WaveEmbedding (波域词嵌入)
  │   ├── layers: [WATT | WaveGRU | SSMCell ...] (神经网络层)
  │   ├── loss: CompositeLoss | ContrastiveLoss (损失函数)
  │   └── optim: AdamW (优化器)
  ├── Agent 层
  │   ├── memory: AgentMemory (短期/长期记忆)
  │   ├── policy: InferencePolicy (推理策略)
  │   ├── tools: AgentTools (工具调用)
  │   └── state: LifecycleState (生命周期状态)
  └── Meta 层
  │   ├── id: str (唯一标识)
  │   ├── config: PapercraneConfig (超参数)
  │   └── registry: PapercraneRegistry (注册/发现)
"""

import time
import numpy as np
from typing import Dict, List, Optional, Tuple, Callable
from dataclasses import dataclass

from .config import PapercraneConfig, CraneVariant, FoldStrategy, AgentCapability
from .wave_embedding import WaveEmbedding
from .adamw import AdamW
from .layers import WATT, MoE, SSMCell, ManifoldResidual, AttnResidual, WaveGRU
from .loss import CompositeLoss, ContrastiveLoss, compute_ppl


@dataclass
class AgentMemory:
    short_term: List[Dict] = None
    long_term: Dict[str, np.ndarray] = None
    episodic: List[Dict] = None

    def __post_init__(self):
        self.short_term = self.short_term or []
        self.long_term = self.long_term or {}
        self.episodic = self.episodic or []

    def remember(self, key: str, value: np.ndarray):
        self.long_term[key] = value
        if len(self.long_term) > 1024:
            oldest = next(iter(self.long_term))
            del self.long_term[oldest]

    def recall(self, key: str) -> Optional[np.ndarray]:
        return self.long_term.get(key)

    def snapshot(self) -> Dict:
        import hashlib
        recent = self.short_term[-8:] if self.short_term else []
        return {'short_count': len(self.short_term), 'long_keys': len(self.long_term),
                'episodes': len(self.episodic), 'recent': recent}


class InferencePolicy:
    def __init__(self, strategy: str = 'greedy'):
        self.strategy = strategy

    def select(self, scores: np.ndarray, temperature: float = 0.05) -> int:
        if self.strategy == 'greedy':
            return int(np.argmax(scores))
        probs = np.exp((scores - scores.max()) / max(temperature, 0.01))
        probs /= probs.sum()
        if self.strategy == 'sample':
            return int(np.random.choice(len(probs), p=probs))
        return int(np.argmax(probs))


class Papercrane:
    def __init__(self, config: Optional[PapercraneConfig] = None,
                 crane_id: str = ""):
        self.cfg = config or PapercraneConfig()
        self.id = crane_id or f"crane_{id(self):x}"
        self.emb = WaveEmbedding(self.cfg.dim)
        self.memory = AgentMemory()
        self.policy = InferencePolicy()

        self._layers: List = []
        self._build_layers()

        self.loss_fn = CompositeLoss(self.emb, self.cfg)
        if self.cfg.contrast_weight > 0:
            self.contrast_loss = ContrastiveLoss(self.emb, self.cfg.dim)
        else:
            self.contrast_loss = None

        self._step = 0
        self._total_loss = 0.0

    def _build_layers(self):
        variant = self.cfg.variant
        if variant == CraneVariant.V1_QWT_WATT:
            self._layers = [WATT(self.cfg.dim) for _ in range(self.cfg.n_layers)]
            self.moe = MoE(self.cfg.dim, self.cfg.n_experts)
        elif variant == CraneVariant.V2_SSM_GRAD:
            self._layers = [SSMCell(self.cfg.dim) for _ in range(self.cfg.n_layers)]
            self._watt = [WATT(self.cfg.dim) for _ in range(self.cfg.n_layers)]
        elif variant in (CraneVariant.V3_GRU_COMPOSITE, CraneVariant.TRAIN_CONTRASTIVE):
            self.gru = WaveGRU(self.cfg.dim, self.cfg.hidden, self.cfg.dim)
        elif variant == CraneVariant.WORD_SSM_MANIFOLD:
            self._layers = [SSMCell(self.cfg.dim) for _ in range(self.cfg.n_layers)]
            self._watt = [WATT(self.cfg.dim) for _ in range(self.cfg.n_layers)]
            self._manifold = [ManifoldResidual() for _ in range(self.cfg.n_layers)]
            self._attn_res = [AttnResidual(self.cfg.dim) for _ in range(self.cfg.n_layers)]
        elif variant in (CraneVariant.PROPER_ADAMW, CraneVariant.FINAL_CHAR):
            self._layers = [WATT(self.cfg.dim) for _ in range(self.cfg.n_layers)]

    # ── Model: 前向推理 ──

    def predict(self, ctx_tokens: List[str]) -> np.ndarray:
        variant = self.cfg.variant
        seq = self.emb.embed_batch(ctx_tokens[-self.cfg.ctx_len:])

        if variant in (CraneVariant.V3_GRU_COMPOSITE, CraneVariant.TRAIN_CONTRASTIVE):
            pred, _ = self.gru.forward(seq)
            return pred

        psi = np.mean(seq, axis=0)
        if variant == CraneVariant.V1_QWT_WATT:
            for layer in self._layers:
                psi = layer.forward(psi)
            return psi

        if variant == CraneVariant.V2_SSM_GRAD:
            for l in range(self.cfg.n_layers):
                a = np.tanh(self._watt[l].forward(psi))
                s = self._layers[l].forward(a)
                psi = a + 0.3 * s
            return psi

        if variant == CraneVariant.WORD_SSM_MANIFOLD:
            for l in range(self.cfg.n_layers):
                psi_attn = np.tanh(self._watt[l].forward(psi))
                psi_attn /= np.linalg.norm(psi_attn) + 1e-10
                psi_ssm = self._layers[l].forward(psi_attn)
                psi = self._manifold[l](psi, psi_ssm - psi_attn)
                psi = self._attn_res[l](psi_attn, psi)
            return psi

        for layer in self._layers:
            psi = np.tanh(layer.W @ psi)
        return psi / (np.linalg.norm(psi) + 1e-10)

    # ── Model: 训练 ──

    def train_step(self, ctx_tokens: List[str], target_token: str) -> float:
        target_idx = self.emb.encode(target_token)
        seq = self.emb.embed_batch(ctx_tokens[-self.cfg.ctx_len:])
        variant = self.cfg.variant

        if variant in (CraneVariant.V3_GRU_COMPOSITE, CraneVariant.TRAIN_CONTRASTIVE):
            pred, caches = self.gru.forward(seq)
            loss, grad, _, _ = self.loss_fn.compute(pred, target_idx)
            seq_grad = self.gru.backward(grad, caches)
            for i, (tok, g) in enumerate(zip(ctx_tokens[-self.cfg.ctx_len:], seq_grad)):
                self.emb.update(tok, g, self.cfg.lr * 0.01)
        else:
            psi = np.mean(seq, axis=0)
            pred = psi / (np.linalg.norm(psi) + 1e-10)
            loss, grad, _, _ = self.loss_fn.compute(pred, target_idx)
            avg_grad = grad / max(1, len(seq))
            for tok in ctx_tokens[-self.cfg.ctx_len:]:
                self.emb.update(tok, avg_grad, self.cfg.lr * 0.01)

        self._step += 1
        self._total_loss += loss
        return float(loss)

    def eval_ppl(self, tokens: List[str], max_eval: int = 500) -> float:
        ppl, _ = compute_ppl(self.predict, self.emb, tokens,
                             self.cfg.ctx_len, max_eval=max_eval,
                             temperature=self.cfg.temperature)
        return ppl

    # ── Agent: 记忆 ──

    def memorize(self, key: str, value: np.ndarray):
        self.memory.remember(key, value)

    def recall(self, key: str) -> Optional[np.ndarray]:
        return self.memory.recall(key)

    def reflect(self, ctx: List[str]) -> str:
        pred = self.predict(ctx)
        sims = {}
        for k, v in self.memory.long_term.items():
            sims[k] = float(np.dot(pred, v) / (
                np.linalg.norm(pred) * np.linalg.norm(v) + 1e-10))
        if not sims:
            return "no_memory"
        best = max(sims, key=sims.get)
        return f"recalled:{best} sim:{sims[best]:.3f}"

    # ── 纸鹤操作 ──

    def fold(self, strategy: FoldStrategy = FoldStrategy.QUANTIZE) -> 'Papercrane':
        """折叠: 压缩模型"""
        if strategy == FoldStrategy.QUANTIZE:
            if self.emb.matrix is not None:
                self.emb._matrix = (self.emb._matrix * 127).astype(np.int8).astype(np.float64) / 127.0
        self.cfg.fold_strategy = strategy
        self.cfg.quantized = True
        return self

    def unfold(self) -> 'Papercrane':
        """展开: 恢复完整精度"""
        self.cfg.fold_strategy = FoldStrategy.NONE
        self.cfg.quantized = False
        return self

    def clone(self, new_id: str = "") -> 'Papercrane':
        """复制: 深拷贝到新纸鹤"""
        new = Papercrane(self.cfg.clone_with(), crane_id=new_id or f"{self.id}_clone")
        new.emb = self.emb.clone()
        new.memory = AgentMemory(
            short_term=list(self.memory.short_term),
            long_term=dict(self.memory.long_term),
            episodic=list(self.memory.episodic),
        )
        return new

    def merge(self, other: 'Papercrane', alpha: float = 0.5) -> 'Papercrane':
        """合并: 两鹤参数插值"""
        if self.emb.matrix is not None and other.emb.matrix is not None:
            self.emb._matrix = alpha * self.emb.matrix + (1 - alpha) * other.emb.matrix
        return self

    def summary(self) -> str:
        return (f"[{self.id}] variant={self.cfg.variant.name} "
                f"dim={self.cfg.dim} pcu={self.cfg.pcu_count} "
                f"fold={self.cfg.fold_strategy.name} "
                f"step={self._step} loss={self._total_loss/max(1,self._step):.4f}")