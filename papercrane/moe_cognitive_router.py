#!/usr/bin/env python3
"""
MoE认知域路由 — 将专家映射到认知功能域, 量子通信存储路由决策
"""
import torch
import numpy as np
from typing import Dict, List, Optional
from wave_domain.core.wave_tensor import ComplexWaveTensor
from papercrane.quantum_bridge import QuantumSQLBridge, TxBridge

COGNITIVE_DOMAINS = {
    0: "PERCEPTION",     # 感知域: 特征提取
    1: "MEMORY",         # 记忆域: 长期记忆检索
    2: "REASONING",      # 推理域: 逻辑推导
    3: "EMOTION",        # 情感域: 情感分析
    4: "PLANNING",       # 规划域: 策略生成
    5: "COMMUNICATION",  # 通信域: 消息编码/解码
    6: "REFLECTION",     # 反思域: 自我评估
    7: "CREATIVITY",     # 创造域: 联想生成
}


class CognitiveMoERouter:
    """认知域MoE路由器 — 带量子通信集成"""

    def __init__(self, n_experts: int = 8, n_domains: int = 8,
                 enable_quantum: bool = False):
        self.n_experts = n_experts
        self.n_domains = n_domains
        self.enable_quantum = enable_quantum
        self.gate = torch.nn.Linear(256, n_experts)
        self.expert_domain = torch.arange(n_experts) % n_domains
        self.sql_bridge = QuantumSQLBridge() if enable_quantum else None
        self.tx_bridge = TxBridge(n_channels=4) if enable_quantum else None

    def route(self, wave_input: ComplexWaveTensor, crane_id: str = "",
              step: int = 0) -> Dict:
        """
        路由决策 + 量子通信存储/传输
        """
        features = torch.cat([wave_input.amplitude.flatten(),
                              wave_input.phase.flatten()])
        if features.dim() > 1:
            features = features.mean(dim=0) if features.dim() > 1 else features
        if features.shape[0] != 256:
            features = torch.nn.functional.pad(features, (0, max(0, 256 - features.shape[0])))[:256]

        expert_weights = torch.softmax(self.gate(features), dim=-1)
        top_k_values, top_k_indices = torch.topk(expert_weights, k=2)
        domains = [COGNITIVE_DOMAINS[int(self.expert_domain[i])]
                   for i in top_k_indices]

        result = {
            'expert_weights': expert_weights.tolist(),
            'top_experts': top_k_indices.tolist(),
            'top_domains': domains,
            'confidence': top_k_values.sum().item(),
        }

        if self.enable_quantum and self.sql_bridge:
            self.sql_bridge.store_embedding(
                crane_id=crane_id or "cognitive_router",
                dim=self.n_experts,
                matrix=expert_weights.detach().numpy(),
                tag=f"route_step_{step}"
            )

        return result
