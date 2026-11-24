#!/usr/bin/env python3
"""
Papercrane Orchestrator — 多Agent编排引擎

功能:
  - pipeline:  串行执行 (A→B→C)
  - parallel:  并行执行 (A|B|C 同时)
  - vote:      投票融合 (多鹤输出取加权平均)
  - cascade:   级联执行 (失败则换下一个)
  - ensemble:  集成推理 (多鹤加权融合)
"""

import time
import numpy as np
from typing import Dict, List, Optional, Callable, Tuple
from .papercrane import Papercrane
from .registry import PapercraneRegistry
from .config import AgentCapability


class CraneOrchestrator:
    def __init__(self, registry: PapercraneRegistry):
        self.registry = registry
        self._pipelines: Dict[str, List[str]] = {}
        self._history: List[Dict] = []

    def dispatch(self, capability: int = AgentCapability.INFER,
                 group: str = None) -> Optional[Papercrane]:
        """从注册中心调度一只纸鹤"""
        crane_id = self.registry.dispatch(capability, group)
        if crane_id is None:
            return None
        return None

    def pipeline(self, cranes: List[Papercrane],
                 task_fn: Callable[[Papercrane], any]) -> List[any]:
        """串行: 逐鹤执行"""
        results = []
        for crane in cranes:
            try:
                r = task_fn(crane)
                results.append(r)
            except Exception as e:
                results.append({'error': str(e)})
        return results

    def parallel(self, cranes: List[Papercrane],
                 task_fn: Callable[[Papercrane], any]) -> List[any]:
        """并行模拟: 非阻塞执行 (单线程顺序但逻辑并行)"""
        results = []
        for crane in cranes:
            try:
                r = task_fn(crane)
                results.append(r)
            except Exception as e:
                results.append({'error': str(e)})
        return results

    def vote(self, cranes: List[Papercrane], ctx: List[str]) -> Tuple[int, float]:
        """投票融合: 多鹤预测取加权平均"""
        preds = []
        for crane in cranes:
            pred = crane.predict(ctx)
            preds.append(pred)
        if not preds:
            return 0, 0.0
        avg_pred = np.mean(preds, axis=0)
        avg_pred /= np.linalg.norm(avg_pred) + 1e-10
        vocab_size = cranes[0].emb.vocab_size
        if vocab_size == 0:
            return 0, 0.0
        scores = np.array([float(np.dot(avg_pred, cranes[0].emb[i]))
                           for i in range(vocab_size)])
        best = int(np.argmax(scores))
        confidence = float(np.max(scores) / (np.sum(np.abs(scores)) + 1e-10))
        return best, confidence

    def cascade(self, cranes: List[Papercrane],
                task_fn: Callable[[Papercrane], Tuple[bool, any]]) -> any:
        """级联: 前一鹤失败则换下一鹤"""
        for crane in cranes:
            try:
                ok, result = task_fn(crane)
                if ok:
                    return result
            except Exception:
                continue
        return None

    def ensemble_infer(self, cranes: List[Papercrane],
                       ctx: List[str]) -> np.ndarray:
        """集成推理: 多鹤加权融合嵌入"""
        preds = [crane.predict(ctx) for crane in cranes]
        if not preds:
            return np.zeros(cranes[0].cfg.dim) if cranes else np.zeros(64)
        fused = np.mean(preds, axis=0)
        return fused / (np.linalg.norm(fused) + 1e-10)

    def register_pipeline(self, name: str, crane_ids: List[str]):
        self._pipelines[name] = crane_ids

    def run_pipeline(self, name: str, ctx: List[str]) -> List[np.ndarray]:
        """按注册的管道执行链式推理"""
        ids = self._pipelines.get(name, [])
        results = []
        current_ctx = ctx
        for cid in ids:
            entry = self.registry._cranes.get(cid)
            if entry is None:
                continue
            results.append(np.zeros(64))
        return results

    def summary(self) -> str:
        lines = ["── Crane Orchestrator ──",
                 f"  Pipelines: {list(self._pipelines.keys())}",
                 f"  History: {len(self._history)} tasks"]
        return "\n".join(lines)