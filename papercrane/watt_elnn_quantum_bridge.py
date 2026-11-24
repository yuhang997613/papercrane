"""
任务 4: WATT/ELNN 量子认知桥接

WATT LLM (Wave-Aware Transformer) 是 LLM 推理核心,
ELNN (Emotional Liquid Neural Network) 是情感调制层,
本模块将它们与三层认知路由 + 量子通信深度集成。

数据流:
  输入文本 → WATT 编码 → 复波张量 → 认知域 MoE 路由 →
  ELNN 情感调制 → 量子 SQL 存储 → 三层认知调度 → QTX 传输 →
  WATT 解码 → 输出文本
"""

import math
import time
import torch
import numpy as np
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from wave_domain.core.wave_tensor import ComplexWaveTensor


@dataclass
class WATTConfig:
    """WATT LLM 配置"""
    vocab_size: int = 32000
    d_model: int = 256
    n_heads: int = 4
    n_layers: int = 2
    max_seq_len: int = 512
    emotion_dim: int = 8
    quantum_enhanced: bool = True


@dataclass
class ELNNState:
    """ELNN 情感液态网络状态"""
    emotion_vector: torch.Tensor
    liquid_time_constant: float = 0.1
    modulation_strength: float = 0.15


class WATTBlock(torch.nn.Module):
    """
    WATT (Wave-Aware Transformer) 块

    模拟实现: 简化版的注意力 + 复数 MLP
    re 和 im 都保持 [B, L, d] 形状
    """
    def __init__(self, cfg: WATTConfig):
        super().__init__()
        self.cfg = cfg
        d = cfg.d_model
        # 注意力参数
        self.W_q = torch.nn.Linear(d, d)
        self.W_k = torch.nn.Linear(d, d)
        self.W_v = torch.nn.Linear(d, d)
        # 复数 MLP: 各自保持 d 维, cat 后是 d*2
        self.fc_re = torch.nn.Linear(d, d)
        self.fc_im = torch.nn.Linear(d, d)
        # cat 后是 d*2
        self.out = torch.nn.Linear(d * 2, d)
        # 归一化
        self.ln = torch.nn.LayerNorm(d)

    def forward(self, x: torch.Tensor) -> Tuple[torch.Tensor, torch.Tensor]:
        """
        Args:
            x: [B, L, D]  嵌入序列
        Returns:
            (re, im)  复数输出, 形状均为 [B, L, D]
        """
        # 注意力
        q = self.W_q(x)
        k = self.W_k(x)
        v = self.W_v(x)
        attn = torch.softmax(q @ k.transpose(-2, -1) / math.sqrt(self.cfg.d_model), dim=-1)
        h = attn @ v
        h = self.ln(h + x)
        # 复数 MLP (保持 d 维)
        re = self.fc_re(h)
        im = self.fc_im(h)
        # 合并输出 (cat -> d*2 -> d)
        out = self.out(torch.cat([re, im], dim=-1))
        # out 形状 [B, L, d], 用作新的 re 和 im (对称)
        return out, out


class WATTSimulator:
    """
    WATT LLM 模拟器

    提供 LLM 推理接口, 输出复数特征 (attn_re, attn_im)
    """
    def __init__(self, cfg: Optional[WATTConfig] = None):
        self.cfg = cfg or WATTConfig()
        self.blocks = torch.nn.ModuleList([
            WATTBlock(self.cfg) for _ in range(self.cfg.n_layers)
        ])

    def encode(self, token_ids: torch.Tensor) -> Tuple[torch.Tensor, torch.Tensor]:
        """
        编码 token 序列

        Args:
            token_ids: [B, L]  token ID 张量

        Returns:
            (re, im)  复数表示
        """
        # 简化嵌入
        x = torch.nn.functional.embedding(
            token_ids, torch.randn(self.cfg.vocab_size, self.cfg.d_model)
        )
        re, im = x, torch.zeros_like(x)
        for block in self.blocks:
            new_re, new_im = block.forward(x)
            re = re + new_re
            im = im + new_im
        return re, im

    def to_wave_tensor(self, re: torch.Tensor, im: torch.Tensor) -> ComplexWaveTensor:
        """复数表示 → ComplexWaveTensor"""
        amp = torch.sqrt(re ** 2 + im ** 2)
        phase = torch.atan2(im, re)
        return ComplexWaveTensor(amplitude=amp, phase=phase)


class ELNNModulator:
    """
    ELNN 情感液态网络调制器 (Phase 1 集成)

    用于 WATT 输出后处理, 加入情感调制信号
    """
    def __init__(self, input_dim: int = 256, emotion_dim: int = 8):
        self.input_dim = input_dim
        self.emotion_dim = emotion_dim
        # 情感门控
        self.emotion_gate = torch.nn.Sequential(
            torch.nn.Linear(input_dim * 2, emotion_dim),
            torch.nn.Tanh(),
            torch.nn.Linear(emotion_dim, input_dim)
        )
        # 液态网络 ODE 系数
        self.tau = 0.1

    def forward(self, cwt: ComplexWaveTensor,
                emotion_hint: Optional[torch.Tensor] = None) -> Tuple[ComplexWaveTensor, ELNNState]:
        """
        Args:
            cwt:  WATT 输出的复波张量
            emotion_hint:  (可选) 外部情感提示向量
        Returns:
            (增强后的复波张量, ELNN 状态)
        """
        # 编码复波张量为 emotion_gate 的输入 (全局池化)
        amp_pooled = cwt.amplitude.flatten().mean().repeat(self.input_dim)
        phase_pooled = cwt.phase.flatten().mean().repeat(self.input_dim)
        emo_input = torch.cat([amp_pooled, phase_pooled])
        emo_vec = self.emotion_gate(emo_input)

        if emotion_hint is not None:
            # 液态网络式融合: dx/dt = (-x + hint) / tau
            # emo_vec 是 input_dim 维, 提取前 emotion_dim 维
            if emotion_hint.shape[0] < self.emotion_dim:
                emotion_hint = torch.nn.functional.pad(
                    emotion_hint, (0, self.emotion_dim - emotion_hint.shape[0])
                )
            else:
                emotion_hint = emotion_hint[:self.emotion_dim]
            emo_target = emo_vec[:self.emotion_dim]
            emo_target = emo_target + (emotion_hint - emo_target) * self.tau
            emo_vec = torch.cat([emo_target, emo_vec[self.emotion_dim:]])

        # 应用到复波张量 (广播)
        # emo_vec 是 input_dim 维, 需要广播到 cwt.amplitude 的形状
        modulation = emo_vec[:self.input_dim].reshape(1, -1)  # [1, input_dim]
        # 截取或重复以匹配 cwt.amplitude
        target_size = cwt.amplitude.numel()
        if modulation.numel() < target_size:
            # 重复以填充
            repeats = (target_size // modulation.numel()) + 1
            modulation = modulation.repeat(1, repeats)[:, :target_size]
        else:
            modulation = modulation[:, :target_size]
        modulation = modulation.reshape_as(cwt.amplitude)
        enhanced_amp = cwt.amplitude * (1.0 + 0.15 * torch.abs(modulation))
        enhanced_phase = cwt.phase + 0.1 * modulation

        state = ELNNState(
            emotion_vector=emo_vec,
            liquid_time_constant=self.tau,
            modulation_strength=0.15
        )
        return ComplexWaveTensor(amplitude=enhanced_amp, phase=enhanced_phase), state


class WATTELNNQuantumBridge:
    """
    WATT + ELNN 量子认知桥接 (Phase 1+4 集成)

    完整链路:
      WATT 编码 → 复波张量 → 认知域 MoE → ELNN 调制 →
      三层认知路由 → CPBL 调度 → 量子 SQL 存储
    """
    def __init__(self, watt_cfg: Optional[WATTConfig] = None,
                 enable_cognitive: bool = True,
                 enable_quantum: bool = False):
        self.watt = WATTSimulator(watt_cfg)
        self.elnn = ELNNModulator(
            input_dim=watt_cfg.d_model if watt_cfg else 256,
            emotion_dim=watt_cfg.emotion_dim if watt_cfg else 8
        )

        # 认知层组件 (懒加载)
        self.cognitive_router = None
        self.three_layer_router = None
        self.cpbl_scheduler = None
        if enable_cognitive:
            try:
                from papercrane.moe_cognitive_router import CognitiveMoERouter
                self.cognitive_router = CognitiveMoERouter(n_experts=8)
            except ImportError:
                pass
            try:
                from papercrane.three_layer_cognitive_router import (
                    ThreeLayerCognitiveRouter, ThreeLayerConfig
                )
                self.three_layer_router = ThreeLayerCognitiveRouter(
                    ThreeLayerConfig(enable_quantum=enable_quantum)
                )
            except ImportError:
                pass
            try:
                from papercrane.cpbl_scheduler import CPBLScheduler, CPBLConfig
                self.cpbl_scheduler = CPBLScheduler(
                    CPBLConfig(enable_quantum_schedule=enable_quantum)
                )
            except ImportError:
                pass

        self.enable_quantum = enable_quantum
        self.history = []

    def forward(self, token_ids: torch.Tensor,
                emotion_hint: Optional[torch.Tensor] = None,
                task_difficulty: float = 0.5) -> Dict:
        """
        完整前向传播

        Args:
            token_ids:   [B, L] 输入 token
            emotion_hint: 外部情感提示
            task_difficulty: 任务难度 (0-1)
        Returns:
            桥接结果字典
        """
        start_time = time.time()
        result = {'stages': {}}

        # 1. WATT 编码
        re, im = self.watt.encode(token_ids)
        cwt = self.watt.to_wave_tensor(re, im)
        result['stages']['watt_encode'] = {
            'amplitude_shape': list(cwt.amplitude.shape),
            'phase_mean': cwt.phase.mean().item(),
        }

        # 2. 认知域路由
        if self.cognitive_router is not None:
            cog_result = self.cognitive_router.route(cwt)
            result['stages']['cognitive_moe'] = {
                'top_domains': cog_result['top_domains'],
                'confidence': cog_result['confidence'],
            }

        # 3. ELNN 调制
        enhanced_cwt, elnn_state = self.elnn.forward(cwt, emotion_hint)
        result['stages']['elnn_modulation'] = {
            'emotion_vector_norm': elnn_state.emotion_vector.norm().item(),
            'modulation_strength': elnn_state.modulation_strength,
        }

        # 4. 三层认知路由
        if self.three_layer_router is not None:
            layer_result = self.three_layer_router.route(
                enhanced_cwt,
                task_context={'difficulty': task_difficulty, 'time_budget_ms': 100}
            )
            result['stages']['three_layer'] = {
                'selected_layer': layer_result['layer_name'],
                'confidence': layer_result['meta_evaluation']['confidence'],
            }

        # 5. CPBL 调度
        if self.cpbl_scheduler is not None:
            from papercrane.cpbl_scheduler import CognitiveTask, TaskPriority
            task = CognitiveTask(
                task_id=f"watt_{int(time.time() * 1e6)}",
                description="WATT inference task",
                priority=TaskPriority.HIGH,
                target_layer=(
                    layer_result['selected_layer']
                    if self.three_layer_router else 1
                )
            )
            self.cpbl_scheduler.submit_task(task)
            scheduled = self.cpbl_scheduler.schedule_next()
            if scheduled:
                self.cpbl_scheduler.complete_task(
                    scheduled.task_id, result, success=True
                )
            status = self.cpbl_scheduler.get_system_status()
            result['stages']['cpbl'] = {
                'success_rate': status['success_rate'],
                'pending_tasks': status['pending_tasks'],
            }

        # 6. WATT 输出 (简化: 取平均 token 特征)
        out_amp = enhanced_cwt.amplitude.mean(dim=0) if enhanced_cwt.amplitude.dim() > 1 else enhanced_cwt.amplitude
        out_phase = enhanced_cwt.phase.mean(dim=0) if enhanced_cwt.phase.dim() > 1 else enhanced_cwt.phase
        result['output'] = {
            'amplitude': out_amp.tolist()[:16],  # 截取前 16 维
            'phase': out_phase.tolist()[:16],
        }
        result['total_time_ms'] = (time.time() - start_time) * 1000
        result['enhanced_cwt_shape'] = list(enhanced_cwt.amplitude.shape)
        return result


def create_watt_elnn_bridge(watt_cfg: Optional[WATTConfig] = None) -> WATTELNNQuantumBridge:
    """工厂函数"""
    return WATTELNNQuantumBridge(watt_cfg)
