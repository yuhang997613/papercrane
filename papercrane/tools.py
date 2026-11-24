#!/usr/bin/env python3
"""
Papercrane Tools — Agent 工具系统

每只纸鹤可以注册工具, 由推理策略决定何时调用:
  - search: 搜索记忆/嵌入空间
  - compare: 计算两个嵌入的相似度
  - generate: 生成下一个 token
  - evaluate: 评估 PPL
"""

import math
import numpy as np
from typing import Dict, List, Optional, Callable, Any


class AgentTool:
    def __init__(self, name: str, func: Callable, description: str = ""):
        self.name = name
        self.func = func
        self.description = description
        self.call_count = 0

    def __call__(self, **kwargs) -> Any:
        self.call_count += 1
        return self.func(**kwargs)


class ToolRegistry:
    def __init__(self):
        self._tools: Dict[str, AgentTool] = {}

    def register(self, name: str, func: Callable, description: str = ""):
        self._tools[name] = AgentTool(name, func, description)

    def get(self, name: str) -> Optional[AgentTool]:
        return self._tools.get(name)

    def invoke(self, name: str, **kwargs) -> Any:
        tool = self._tools.get(name)
        if tool is None:
            raise KeyError(f"Tool '{name}' not registered")
        return tool(**kwargs)

    def list_tools(self) -> List[str]:
        return [f"{t.name}: {t.description}" for t in self._tools.values()]


class DefaultAgentTools(ToolRegistry):
    def __init__(self, crane=None):
        super().__init__()
        self.crane = crane
        self._register_defaults()

    def _register_defaults(self):
        self.register("search_memory", self._search_memory,
                      "Search long-term memory by embedding similarity")
        self.register("compute_ppl", self._compute_ppl,
                      "Evaluate perplexity on test tokens")
        self.register("similarity", self._similarity,
                      "Compute cosine similarity between two words")
        self.register("reflect", self._reflect,
                      "Reflect on context via memory recall")

    def _search_memory(self, query: str = "", top_k: int = 5) -> List[Dict]:
        if self.crane is None:
            return []
        q_psi = self.crane.emb[query] if query else np.zeros(self.crane.cfg.dim)
        results = []
        for k, v in self.crane.memory.long_term.items():
            sim = float(np.dot(q_psi, v) / (
                np.linalg.norm(q_psi) * np.linalg.norm(v) + 1e-10))
            results.append({'key': k, 'similarity': sim})
        results.sort(key=lambda x: -x['similarity'])
        return results[:top_k]

    def _compute_ppl(self, tokens: List[str] = None, max_eval: int = 200) -> float:
        if self.crane is None or tokens is None:
            return 999.0
        return self.crane.eval_ppl(tokens, max_eval)

    def _similarity(self, word_a: str = "", word_b: str = "") -> float:
        if self.crane is None:
            return 0.0
        a = self.crane.emb[word_a]
        b = self.crane.emb[word_b]
        return float(np.dot(a, b) / (
            np.linalg.norm(a) * np.linalg.norm(b) + 1e-10))

    def _reflect(self, context: List[str] = None) -> str:
        if self.crane is None:
            return "no_crane"
        return self.crane.reflect(context or [])