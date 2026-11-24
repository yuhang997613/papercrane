#!/usr/bin/env python3
"""
Papercrane Lifecycle — 纸鹤生命周期管理

纸鹤生命周期:
  CREATED → INITIALIZING → READY → FLYING → FOLDING → RESTING → RECYCLED
              ↑                                            ↓
              └──────────── REVIVING ←─────────────────────┘

状态转换:
  - hatch():  CREATED → INITIALIZING → READY (初始化)
  - fly():    READY → FLYING (执行任务)
  - land():   FLYING → READY (任务完成)
  - fold():   READY → FOLDING (压缩/折叠)
  - rest():   READY → RESTING (休眠)
  - wake():   RESTING → READY (唤醒)
  - recycle(): ANY → RECYCLED (回收)
  - revive(): RECYCLED → READY (复用)
"""

import time
from enum import IntEnum
from typing import Dict, List, Optional, Callable
from dataclasses import dataclass, field


class LifecycleState(IntEnum):
    CREATED = 0
    INITIALIZING = 1
    READY = 2
    FLYING = 3
    FOLDING = 4
    RESTING = 5
    RECYCLED = 6
    ERROR = 7


VALID_TRANSITIONS = {
    LifecycleState.CREATED: {LifecycleState.INITIALIZING, LifecycleState.RECYCLED},
    LifecycleState.INITIALIZING: {LifecycleState.READY, LifecycleState.ERROR},
    LifecycleState.READY: {LifecycleState.FLYING, LifecycleState.FOLDING,
                           LifecycleState.RESTING, LifecycleState.RECYCLED},
    LifecycleState.FLYING: {LifecycleState.READY, LifecycleState.ERROR,
                            LifecycleState.RECYCLED},
    LifecycleState.FOLDING: {LifecycleState.READY, LifecycleState.RECYCLED},
    LifecycleState.RESTING: {LifecycleState.READY, LifecycleState.RECYCLED},
    LifecycleState.RECYCLED: {LifecycleState.READY},
    LifecycleState.ERROR: {LifecycleState.READY, LifecycleState.RECYCLED},
}


@dataclass
class LifecycleEvent:
    timestamp: float = 0.0
    from_state: LifecycleState = LifecycleState.CREATED
    to_state: LifecycleState = LifecycleState.CREATED
    detail: str = ""


class LifecycleManager:
    def __init__(self, crane_id: str = ""):
        self.crane_id = crane_id
        self.state = LifecycleState.CREATED
        self.history: List[LifecycleEvent] = []
        self._hooks: Dict[LifecycleState, List[Callable]] = {}
        self._record(LifecycleState.CREATED, LifecycleState.CREATED, "born")

    def _record(self, from_state: LifecycleState, to_state: LifecycleState, detail: str = ""):
        event = LifecycleEvent(time.time(), from_state, to_state, detail)
        self.history.append(event)

    def on(self, state: LifecycleState, callback: Callable):
        self._hooks.setdefault(state, []).append(callback)

    def _fire_hooks(self, state: LifecycleState):
        for cb in self._hooks.get(state, []):
            try:
                cb(self)
            except Exception as e:
                pass

    def transition(self, target: LifecycleState, detail: str = "") -> bool:
        if target not in VALID_TRANSITIONS.get(self.state, set()):
            return False
        old = self.state
        self.state = target
        self._record(old, target, detail)
        self._fire_hooks(target)
        return True

    def hatch(self) -> bool:
        """孵化: CREATED → INITIALIZING → READY"""
        if not self.transition(LifecycleState.INITIALIZING, "hatching"):
            return False
        return self.transition(LifecycleState.READY, "hatched")

    def fly(self) -> bool:
        return self.transition(LifecycleState.FLYING, "flying")

    def land(self) -> bool:
        return self.transition(LifecycleState.READY, "landed")

    def fold(self) -> bool:
        return self.transition(LifecycleState.FOLDING, "folding")

    def unfold(self) -> bool:
        if self.state != LifecycleState.FOLDING:
            return False
        return self.transition(LifecycleState.READY, "unfolded")

    def rest(self) -> bool:
        return self.transition(LifecycleState.RESTING, "resting")

    def wake(self) -> bool:
        if self.state != LifecycleState.RESTING:
            return False
        return self.transition(LifecycleState.READY, "woken")

    def recycle(self) -> bool:
        return self.transition(LifecycleState.RECYCLED, "recycled")

    def revive(self) -> bool:
        if self.state != LifecycleState.RECYCLED:
            return False
        return self.transition(LifecycleState.READY, "revived")

    def error(self) -> bool:
        return self.transition(LifecycleState.ERROR, "error")

    def uptime(self) -> float:
        if not self.history:
            return 0.0
        return time.time() - self.history[0].timestamp

    def summary(self) -> str:
        return (f"[{self.crane_id}] state={self.state.name} "
                f"uptime={self.uptime():.0f}s events={len(self.history)}")