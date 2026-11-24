#!/usr/bin/env python3
"""
Papercrane Registry — 千纸鹤注册/发现中心

全局管理所有 Papercrane 实例:
  - register:   注册新纸鹤
  - discover:   按能力/组/状态发现纸鹤
  - dispatch:   任务分发到最合适的纸鹤
  - heartbeat:  心跳检查, 自动回收死亡纸鹤
  - scale:      按需扩缩容 (增加/减少纸鹤数量)
"""

import time
from typing import Dict, List, Optional, Callable
from dataclasses import dataclass, field
from .config import AgentCapability


@dataclass
class CraneEntry:
    crane_id: str
    group: str
    capabilities: List[int]
    pcu_count: int
    load: float = 0.0
    last_heartbeat: float = field(default_factory=time.time)
    status: str = "idle"
    tags: Dict[str, str] = field(default_factory=dict)


class PapercraneRegistry:
    def __init__(self, heartbeat_timeout: float = 30.0):
        self._cranes: Dict[str, CraneEntry] = {}
        self._groups: Dict[str, List[str]] = {}
        self._heartbeat_timeout = heartbeat_timeout
        self._dispatch_count: Dict[str, int] = {}

    def register(self, crane_id: str, group: str = "default",
                 capabilities: List[int] = None,
                 pcu_count: int = 1, tags: Dict[str, str] = None) -> bool:
        if crane_id in self._cranes:
            return False
        self._cranes[crane_id] = CraneEntry(
            crane_id=crane_id, group=group,
            capabilities=capabilities or [AgentCapability.INFER],
            pcu_count=pcu_count, tags=tags or {},
        )
        self._groups.setdefault(group, []).append(crane_id)
        self._dispatch_count[crane_id] = 0
        return True

    def unregister(self, crane_id: str) -> bool:
        entry = self._cranes.pop(crane_id, None)
        if entry is None:
            return False
        self._groups.get(entry.group, []).remove(crane_id)
        self._dispatch_count.pop(crane_id, None)
        return True

    def discover(self, capability: int = None, group: str = None,
                 status: str = None, min_free_pcu: int = 0) -> List[CraneEntry]:
        results = []
        for entry in self._cranes.values():
            if capability is not None and capability not in entry.capabilities:
                continue
            if group is not None and entry.group != group:
                continue
            if status is not None and entry.status != status:
                continue
            if min_free_pcu > 0 and (1 - entry.load) * entry.pcu_count < min_free_pcu:
                continue
            results.append(entry)
        return sorted(results, key=lambda e: e.load)

    def dispatch(self, capability: int, group: str = None) -> Optional[str]:
        candidates = self.discover(capability=capability, group=group, status="idle")
        if not candidates:
            candidates = self.discover(capability=capability, group=group)
        if not candidates:
            return None
        best = candidates[0]
        best.load += 0.1
        best.status = "busy"
        self._dispatch_count[best.crane_id] += 1
        return best.crane_id

    def release(self, crane_id: str):
        if crane_id in self._cranes:
            self._cranes[crane_id].load = max(0.0, self._cranes[crane_id].load - 0.1)
            self._cranes[crane_id].status = "idle"

    def heartbeat(self, crane_id: str):
        if crane_id in self._cranes:
            self._cranes[crane_id].last_heartbeat = time.time()

    def cleanup_dead(self) -> List[str]:
        now = time.time()
        dead = []
        for cid, entry in list(self._cranes.items()):
            if now - entry.last_heartbeat > self._heartbeat_timeout:
                dead.append(cid)
                self.unregister(cid)
        return dead

    def stats(self) -> Dict:
        total = len(self._cranes)
        by_group = {g: len(ids) for g, ids in self._groups.items()}
        idle = sum(1 for e in self._cranes.values() if e.status == "idle")
        busy = total - idle
        total_dispatch = sum(self._dispatch_count.values())
        return {'total': total, 'idle': idle, 'busy': busy,
                'groups': by_group, 'total_dispatches': total_dispatch}

    def summary(self) -> str:
        s = self.stats()
        lines = ["=" * 50, f"  Papercrane Registry: {s['total']} cranes",
                  f"  Idle={s['idle']} Busy={s['busy']} Dispatches={s['total_dispatches']}",
                  f"  Groups: {s['groups']}", "=" * 50]
        return "\n".join(lines)