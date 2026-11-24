#!/usr/bin/env python3
"""
Papercrane MoE Router — Wave-MoE 路由

集成 wave_moe_router 的 M-OP 指令族:
  MRT: 波场特征→专家路由
  MSP: 多尺度分区
  MTR: 跨簇任务迁移
  MQX: 动态精度切换
  MCL: 集群拆分/合并
"""

import numpy as np
from typing import Dict, List, Optional, Tuple
from dataclasses import dataclass, field


@dataclass
class ExpertSpec:
    expert_id: int = 0
    pcu_range: Tuple[int, int] = (0, 15)
    load: float = 0.0
    speciality: str = "general"


class MoERouter:
    def __init__(self, total_pcu: int = 256, num_experts: int = 8, wave_dim: int = 64):
        self.total_pcu = total_pcu
        self.num_experts = num_experts
        self.wave_dim = wave_dim
        self.pcu_per_expert = max(4, total_pcu // num_experts)
        self.experts: Dict[int, ExpertSpec] = {}
        self._init_experts()

    def _init_experts(self):
        specialties = ["general", "convolution", "attention", "pooling",
                       "quantum", "classical", "fusion", "control"]
        for eid in range(self.num_experts):
            start = eid * self.pcu_per_expert
            end = min(start + self.pcu_per_expert - 1, self.total_pcu - 1)
            self.experts[eid] = ExpertSpec(
                expert_id=eid, pcu_range=(start, end),
                speciality=specialties[eid % 8],
            )

    def route(self, psi_entropy: float) -> Tuple[List[int], str]:
        if psi_entropy > 0.75:
            return [0, 1], "HIGH"
        elif psi_entropy > 0.4:
            return [2, 3], "MEDIUM"
        else:
            return [4, 5], "LOW"

    def precision_switch(self, entropy: float) -> Tuple[int, str]:
        if entropy > 0.75:
            return 64, "HIGH_PRECISION"
        elif entropy > 0.5:
            return 32, "MEDIUM_PRECISION"
        elif entropy > 0.25:
            return 16, "STANDARD"
        return 8, "LOW_POWER"

    def partition(self, entropy: float, demand_pcu: int) -> Dict:
        if entropy > 0.75:
            granularity = 64
        elif entropy > 0.4:
            granularity = 16
        else:
            granularity = 4
        n_partitions = max(1, demand_pcu // granularity)
        return {"granularity": granularity, "num_partitions": n_partitions,
                "entropy": entropy}

    def summary(self) -> str:
        lines = ["── MoE Router ──"]
        for eid, exp in self.experts.items():
            start, end = exp.pcu_range
            lines.append(f"  Expert#{eid}: PCU[{start}-{end}] load={exp.load:.2f} spec={exp.speciality}")
        return "\n".join(lines)