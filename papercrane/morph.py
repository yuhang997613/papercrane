#!/usr/bin/env python3
"""
Papercrane Morph — 纸鹤形态变换引擎

折叠操作:
  fold:   模型压缩 (量化/剪枝/蒸馏)
  unfold: 恢复完整精度
  split:  一鹤变多鹤 (拆分专家/层)
  merge:  多鹤变一鹤 (合并参数)
  evolve: 在线学习适应
  hatch:  从配置孵化新纸鹤
  mirror: 镜像复制 (零拷贝引用)
"""

import numpy as np
from typing import List, Optional
from .config import FoldStrategy
from .papercrane import Papercrane
from .variants import VariantFactory


class MorphEngine:
    def __init__(self):
        self._history: List[dict] = []

    def fold(self, crane: Papercrane, strategy: FoldStrategy = FoldStrategy.QUANTIZE) -> Papercrane:
        return crane.fold(strategy)

    def unfold(self, crane: Papercrane) -> Papercrane:
        return crane.unfold()

    def split(self, crane: Papercrane, num_splits: int = 2) -> List[Papercrane]:
        """拆分: 将层分布到多只纸鹤"""
        children = []
        layers_per_crane = max(1, crane.cfg.n_layers // num_splits)
        for i in range(num_splits):
            child_cfg = crane.cfg.clone_with()
            child_cfg.n_layers = layers_per_crane
            child_cfg.agent_id = f"{crane.id}_split_{i}"
            child = Papercrane(config=child_cfg, crane_id=child_cfg.agent_id)
            if crane.emb.matrix is not None:
                child.emb._matrix = crane.emb.matrix.copy()
                child.emb._vocab = list(crane.emb.vocab)
                child.emb._vocab_map = dict(crane.emb._vocab_map)
            children.append(child)
        self._log("split", crane.id, f"→ {num_splits} children")
        return children

    def merge(self, cranes: List[Papercrane], alpha: float = 0.5) -> Papercrane:
        """合并: 多鹤参数加权平均"""
        if not cranes:
            return None
        base = cranes[0].clone(f"merged_{len(cranes)}")
        for other in cranes[1:]:
            base.merge(other, alpha)
        self._log("merge", f"{len(cranes)} cranes", f"→ {base.id}")
        return base

    def hatch(self, variant, **overrides) -> Papercrane:
        """孵化: 从配置创建新纸鹤"""
        crane = VariantFactory.create(variant, **overrides)
        self._log("hatch", str(variant), f"→ {crane.id}")
        return crane

    def mirror(self, crane: Papercrane) -> Papercrane:
        """镜像: 共享嵌入矩阵的轻量引用"""
        mirror_cfg = crane.cfg.clone_with(agent_id=f"{crane.id}_mirror")
        mirror = Papercrane(config=mirror_cfg, crane_id=mirror_cfg.agent_id)
        mirror.emb = crane.emb
        self._log("mirror", crane.id, f"→ {mirror.id}")
        return mirror

    def _log(self, op: str, src: str, dst: str):
        self._history.append({'op': op, 'src': src, 'dst': dst})

    def summary(self) -> str:
        lines = [f"── Morph Engine ({len(self._history)} ops) ──"]
        for h in self._history[-8:]:
            lines.append(f"  {h['op']}: {h['src']} {h['dst']}")
        return "\n".join(lines)