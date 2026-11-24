#!/usr/bin/env python3
"""
Papercrane Memory Pool — 纸鹤内存池

集成 emram_unified_pool 的 eMRAM 三层存储:
  L0: PCU 私有 64KB 缓存
  L1: 簇内共享池
  L2: 全域统一池
"""

import numpy as np
from typing import Dict, Optional, Tuple


class MemoryPool:
    def __init__(self, total_mb: float = 16.0):
        self.total_bytes = int(total_mb * 1024 * 1024)
        self._allocations: Dict[str, Tuple[int, int]] = {}
        self._free_segments = [(0, self.total_bytes)]
        self._used_bytes = 0

    def allocate(self, tag: str, size: int) -> bool:
        if tag in self._allocations:
            return True
        for i, (start, end) in enumerate(self._free_segments):
            if end - start >= size:
                self._allocations[tag] = (start, start + size)
                if end - start > size:
                    self._free_segments[i] = (start + size, end)
                else:
                    self._free_segments.pop(i)
                self._used_bytes += size
                return True
        return False

    def free(self, tag: str):
        if tag in self._allocations:
            start, end = self._allocations.pop(tag)
            self._used_bytes -= (end - start)
            self._free_segments.append((start, end))
            self._free_segments.sort()

    def utilization(self) -> float:
        return self._used_bytes / self.total_bytes

    def summary(self) -> str:
        u = self.utilization()
        bar = "█" * int(20 * u) + "░" * (20 - int(20 * u))
        return (f"Memory: [{bar}] {self._used_bytes/(1024*1024):.1f}/{self.total_bytes/(1024*1024):.1f}MB "
                f"({u*100:.1f}%) allocs={len(self._allocations)}")