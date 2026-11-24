#!/usr/bin/env python3
"""
Papercrane PCU Bind — PCU 绑定管理

将纸鹤绑定到特定 PCU 以实现：
  - 亲和性调度: 纸鹤→PCU 固定映射
  - 电源门控: 空闲纸鹤释放 PCU
  - NUMA 感知: 纸鹤优先分配到本地内存的 PCU
"""

import time
from typing import Dict, List, Tuple, Optional
from dataclasses import dataclass, field


@dataclass
class PCUAffinity:
    pcu_id: int
    bound_crane: str = ""
    bound_since: float = 0.0
    power_mw: float = 0.0
    temperature_c: float = 35.0
    state: str = "idle"


class PCUBinder:
    def __init__(self, total_pcu: int = 256):
        self.total_pcu = total_pcu
        self._pcus: Dict[int, PCUAffinity] = {
            i: PCUAffinity(pcu_id=i) for i in range(total_pcu)
        }
        self._bindings: Dict[str, int] = {}

    def bind(self, crane_id: str, preferred_pcu: int = -1) -> Optional[int]:
        if crane_id in self._bindings:
            return self._bindings[crane_id]
        pcu_id = None
        if preferred_pcu >= 0 and self._pcus[preferred_pcu].state == "idle":
            pcu_id = preferred_pcu
        else:
            for pid in range(self.total_pcu):
                if self._pcus[pid].state == "idle":
                    pcu_id = pid
                    break
        if pcu_id is None:
            return None
        pcu = self._pcus[pcu_id]
        pcu.bound_crane = crane_id
        pcu.bound_since = time.time()
        pcu.state = "bound"
        pcu.power_mw = 0.5
        self._bindings[crane_id] = pcu_id
        return pcu_id

    def unbind(self, crane_id: str):
        if crane_id in self._bindings:
            pcu_id = self._bindings.pop(crane_id)
            pcu = self._pcus[pcu_id]
            pcu.bound_crane = ""
            pcu.state = "idle"
            pcu.power_mw = 0.0

    def get_bound_pcu(self, crane_id: str) -> Optional[int]:
        return self._bindings.get(crane_id)

    def utilization(self) -> float:
        bound = sum(1 for p in self._pcus.values() if p.state == "bound")
        return bound / self.total_pcu

    def summary(self) -> str:
        bound = sum(1 for p in self._pcus.values() if p.state == "bound")
        return f"PCU Binder: {bound}/{self.total_pcu} bound ({self.utilization()*100:.1f}%)"