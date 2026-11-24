#!/usr/bin/env python3
"""
Hierarchical Semantic Memory — 层次化语义记忆

三层记忆架构:
  L0: 工作记忆 (Working) — 当前上下文, 容量 7±2
  L1: 情景记忆 (Episodic) — 最近经历, 时间衰减
  L2: 语义记忆 (Semantic) — 长期知识, 嵌入检索

特性:
  - Ebbinghaus 遗忘曲线: R = e^(-t/S)
  - 语义索引: 波场嵌入作为 key
  - 记忆合并: 相似记忆自动聚类
"""

import time, math
import numpy as np
from typing import Dict, List, Tuple, Optional, Any
from dataclasses import dataclass, field
from collections import deque


@dataclass
class MemorySlot:
    key: str
    value: Any
    embedding: np.ndarray = None
    created_at: float = 0.0
    accessed_at: float = 0.0
    access_count: int = 0
    strength: float = 1.0
    tags: List[str] = field(default_factory=list)


class EbbinghausDecay:
    """艾宾浩斯遗忘曲线: R = e^(-t/S), S=强度 """

    @staticmethod
    def retention(elapsed_sec: float, strength: float = 1.0) -> float:
        S = 20.0 * strength  # 强度越大遗忘越慢
        return math.exp(-elapsed_sec / S)

    @staticmethod
    def review_boost(strength: float) -> float:
        return min(strength * 1.5, 10.0)


class HierarchicalMemory:
    def __init__(self, dim: int = 64, working_capacity: int = 7):
        self.dim = dim

        # L0: 工作记忆 (FIFO ring buffer)
        self.working = deque(maxlen=working_capacity)

        # L1: 情景记忆 (按时间衰减)
        self.episodic: List[MemorySlot] = []
        self._episodic_capacity = 1024

        # L2: 语义记忆 (嵌入空间检索)
        self.semantic: Dict[int, MemorySlot] = {}
        self._semantic_embeddings: np.ndarray = None

        self._total_ops = 0
        self._key_index: Dict[str, int] = {}

    # ── L0: 工作记忆 ──

    def remember_now(self, key: str, value: Any, tags: List[str] = None):
        slot = MemorySlot(key=key, value=value,
                          created_at=time.time(), accessed_at=time.time(),
                          tags=tags or [])
        self.working.append(slot)
        self._total_ops += 1

    def recall_now(self, key: str = None, nth: int = -1) -> Optional[Any]:
        for slot in reversed(self.working):
            if key is None or slot.key == key:
                slot.accessed_at = time.time()
                slot.access_count += 1
                return slot.value
        return None

    def working_context(self) -> List[str]:
        return [s.key for s in self.working]

    # ── L1: 情景记忆 ──

    def encode_episode(self, key: str, value: Any, embedding: np.ndarray,
                       tags: List[str] = None):
        slot = MemorySlot(key=key, value=value, embedding=embedding.copy() if embedding is not None else None,
                          created_at=time.time(), accessed_at=time.time(),
                          tags=tags or [], strength=1.0)
        self.episodic.append(slot)
        if len(self.episodic) > self._episodic_capacity:
            self._consolidate_episodic()

    def recall_episode(self, query_embedding: np.ndarray = None,
                       top_k: int = 5, min_strength: float = 0.1) -> List[MemorySlot]:
        now = time.time()
        candidates = []
        for slot in self.episodic:
            retention = EbbinghausDecay.retention(now - slot.created_at, slot.strength)
            if retention < min_strength:
                continue
            sim = 0.0
            if query_embedding is not None and slot.embedding is not None:
                sim = float(np.dot(query_embedding, slot.embedding) / (
                    np.linalg.norm(query_embedding) * np.linalg.norm(slot.embedding) + 1e-10))
            score = sim * retention
            candidates.append((score, slot))

        candidates.sort(key=lambda x: -x[0])
        result = []
        for score, slot in candidates[:top_k]:
            slot.accessed_at = now
            slot.access_count += 1
            result.append(slot)
        return result

    def review(self, memory_key: str):
        for slot in self.episodic:
            if slot.key == memory_key:
                slot.strength = EbbinghausDecay.review_boost(slot.strength)
                slot.access_count += 1
                slot.accessed_at = time.time()
                break

    def _consolidate_episodic(self):
        """合并相似记忆 → 语义记忆"""
        now = time.time()
        survivors = []
        for slot in self.episodic:
            retention = EbbinghausDecay.retention(now - slot.created_at, slot.strength)
            if retention > 0.3 and slot.strength > 1.5:
                self.semantic[id(slot)] = slot
            elif retention > 0.05:
                survivors.append(slot)
        self.episodic = survivors[-self._episodic_capacity // 2:]

    # ── L2: 语义记忆 ──

    def remember_semantic(self, key: str, embedding: np.ndarray, value: Any = None):
        h = hash(key) % (1 << 31)
        slot = MemorySlot(key=key, value=value,
                          embedding=embedding.copy() if embedding is not None else None,
                          created_at=time.time(), accessed_at=time.time(),
                          strength=3.0)
        self.semantic[h] = slot
        self._rebuild_index()

    def recall_semantic(self, query_embedding: np.ndarray, top_k: int = 5) -> List[MemorySlot]:
        if not self.semantic or query_embedding is None:
            return []
        embeds = np.array([s.embedding for s in self.semantic.values()
                           if s.embedding is not None])
        if len(embeds) == 0:
            return []
        keys = [s for s in self.semantic.values() if s.embedding is not None]
        similarities = np.dot(embeds, query_embedding) / (
            np.linalg.norm(embeds, axis=1) * np.linalg.norm(query_embedding) + 1e-10)
        top_indices = np.argsort(-similarities)[:top_k]
        return [keys[i] for i in top_indices]

    def _rebuild_index(self):
        """重建索引: key → slot_id"""
        self._key_index = {}
        for slot_id, slot in self.semantic.items():
            self._key_index[slot.key] = slot_id

    # ── 跨层检索 ──

    def search(self, query_embedding: np.ndarray, top_k: int = 5) -> List[MemorySlot]:
        results = self.recall_semantic(query_embedding, top_k // 2)
        results += self.recall_episode(query_embedding, top_k - len(results))
        return results

    def consolidate(self):
        self._consolidate_episodic()

    def prune(self, max_age_sec: float = 3600.0):
        now = time.time()
        self.episodic = [s for s in self.episodic
                         if now - s.created_at < max_age_sec or s.strength > 2.0]

    def summary(self) -> str:
        return (f"Memory: L0={len(self.working)} L1={len(self.episodic)} "
                f"L2={len(self.semantic)} ops={self._total_ops}")