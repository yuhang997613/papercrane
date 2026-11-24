#!/usr/bin/env python3
"""
Papercrane Pool Scheduler — 纸鹤池化调度

集成 global_pool_scheduler 的 5 级调度 + PCU 分级拓扑:
  L5: 全局能效优化
  L4: Wave-MoE 路由决策
  L3: 分域调度 (Quantum/Render/Compute/...)
  L2: PCU 集群分配
  L1: 隧穿通道调度

类比: 纸鹤池 = 一群折纸鹤, 按需起飞/降落
"""

import time
import math
from typing import Dict, List, Optional, Tuple
from dataclasses import dataclass, field
from enum import IntEnum


class ScheduleStrategy(IntEnum):
    ROUND_ROBIN = 0
    LOAD_AWARE = 1
    ENERGY_AWARE = 2
    LATENCY_AWARE = 3
    MOE_ROUTED = 4


@dataclass
class PoolTask:
    task_id: str = ""
    required_dim: int = 64
    required_pcu: int = 1
    priority: int = 0
    max_latency_ns: float = 1000.0
    wave_entropy: float = 0.5


@dataclass 
class PoolAllocation:
    crane_id: str = ""
    pcu_start: int = 0
    pcu_count: int = 1
    latency_estimate_ns: float = 0.0


class PapercranePoolScheduler:
    def __init__(self, total_pcu: int = 256, strategy: ScheduleStrategy = ScheduleStrategy.LOAD_AWARE):
        self.total_pcu = total_pcu
        self.strategy = strategy
        self._allocations: Dict[int, PoolAllocation] = {}
        self._pcu_free = list(range(total_pcu))
        self._crane_pcu_map: Dict[str, Tuple[int, int]] = {}
        self._total_scheduled = 0

    def allocate(self, crane_id: str, pcu_count: int) -> Optional[PoolAllocation]:
        if pcu_count > len(self._pcu_free):
            return None
        start = self._pcu_free[0]
        allocated = self._pcu_free[:pcu_count]
        self._pcu_free = self._pcu_free[pcu_count:]
        alloc = PoolAllocation(
            crane_id=crane_id, pcu_start=start,
            pcu_count=pcu_count,
            latency_estimate_ns=pcu_count * 3.0,
        )
        self._crane_pcu_map[crane_id] = (start, start + pcu_count - 1)
        self._allocations[start] = alloc
        self._total_scheduled += 1
        return alloc

    def release(self, crane_id: str):
        if crane_id in self._crane_pcu_map:
            start, end = self._crane_pcu_map.pop(crane_id)
            count = end - start + 1
            self._pcu_free.extend(range(start, end + 1))
            self._pcu_free.sort()
            self._allocations.pop(start, None)

    def utilization(self) -> float:
        return 1.0 - len(self._pcu_free) / self.total_pcu

    def summary(self) -> str:
        used = self.total_pcu - len(self._pcu_free)
        bar = "█" * int(20 * used / self.total_pcu) + "░" * (20 - int(20 * used / self.total_pcu))
        return (f"Pool: [{bar}] {used}/{self.total_pcu} PCU "
                f"({self.utilization()*100:.1f}%) "
                f"allocated={len(self._crane_pcu_map)} scheduled={self._total_scheduled}")