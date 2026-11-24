#!/usr/bin/env python3
"""
Papercrane Edge — 端侧部署系统

端侧特性:
  - 量化: INT8/INT4 精度压缩
  - 剪枝: 稀疏化权重矩阵
  - PCU绑定: 模型→PCU 亲和性绑定
  - 内存预算: 严格内存限制
  - 延迟优化: 层级→NS 精确计时
"""

import time
import numpy as np
from typing import Dict, List, Optional, Tuple
from dataclasses import dataclass
from .config import PapercraneConfig, FoldStrategy


@dataclass
class EdgeProfile:
    model_size_bytes: int = 0
    latency_per_infer_ns: float = 0.0
    memory_usage_mb: float = 0.0
    pcu_utilization: float = 0.0
    throughput_tok_per_sec: float = 0.0


class EdgeDeployer:
    def __init__(self, max_memory_mb: float = 8.0, pcu_constraint: int = 1):
        self.max_memory_mb = max_memory_mb
        self.pcu_constraint = pcu_constraint
        self._deployed: Dict[str, object] = {}

    def can_deploy(self, crane) -> Tuple[bool, str]:
        if hasattr(crane, 'cfg'):
            if crane.cfg.pcu_count > self.pcu_constraint:
                return False, f"PCU constraint: need {crane.cfg.pcu_count}, have {self.pcu_constraint}"
            if crane.cfg.max_memory_mb > self.max_memory_mb:
                return False, f"Memory constraint: need {crane.cfg.max_memory_mb}MB, have {self.max_memory_mb}MB"
        return True, "ok"

    def deploy(self, crane) -> bool:
        ok, reason = self.can_deploy(crane)
        if not ok:
            print(f"  [EdgeDeploy] {crane.id}: REJECTED ({reason})")
            return False
        self._deployed[crane.id] = crane
        crane.cfg.max_memory_mb = self.max_memory_mb
        crane.cfg.pcu_count = self.pcu_constraint
        if crane.cfg.fold_strategy == FoldStrategy.NONE:
            crane.fold(FoldStrategy.QUANTIZE)
        print(f"  [EdgeDeploy] {crane.id}: DEPLOYED ({reason})")
        return True

    def undeploy(self, crane_id: str):
        if crane_id in self._deployed:
            del self._deployed[crane_id]

    def profile(self, crane) -> EdgeProfile:
        dim = crane.cfg.dim
        model_size = dim * dim * crane.cfg.n_layers * 4
        latency = dim * dim * 0.5
        memory = model_size / (1024 * 1024)
        pcu_util = min(1.0, crane.cfg.pcu_count / self.pcu_constraint)
        throughput = 1e9 / max(latency, 1.0) * pcu_util
        return EdgeProfile(
            model_size_bytes=model_size,
            latency_per_infer_ns=latency,
            memory_usage_mb=memory,
            pcu_utilization=pcu_util,
            throughput_tok_per_sec=throughput,
        )

    def summary(self) -> str:
        lines = ["── Edge Deployer ──",
                 f"  Memory budget: {self.max_memory_mb}MB",
                 f"  PCU constraint: {self.pcu_constraint}",
                 f"  Deployed: {len(self._deployed)} cranes"]
        for cid in self._deployed:
            crane = self._deployed[cid]
            prof = self.profile(crane)
            lines.append(f"    {cid}: dim={crane.cfg.dim} mem={prof.memory_usage_mb:.1f}MB "
                         f"latency={prof.latency_per_infer_ns:.0f}ns")
        return "\n".join(lines)