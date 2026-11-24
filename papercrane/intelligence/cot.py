#!/usr/bin/env python3
"""
Chain of Thought Engine — 思维链推理引擎

实现:
  - 自动解构: 问题 → 子问题树
  - 逐步推理: 每一步输出 + 验证
  - 回溯修正: 验证失败 → 回溯重新推理
  - 最终合成: 子答案 → 综合结论

思维步类型:
  THINK:   分析问题, 提出假说
  PREDICT: 预测下一个 token/概念
  VERIFY:  验证预测是否自洽
  REVISE:  修正错误预测
  CONCLUDE:合成最终答案
"""

from enum import IntEnum
from typing import Dict, List, Tuple, Optional, Any
from dataclasses import dataclass, field
import numpy as np


class ThoughtType(IntEnum):
    THINK = 0
    PREDICT = 1
    VERIFY = 2
    REVISE = 3
    CONCLUDE = 4


@dataclass
class ThoughtNode:
    id: int = 0
    type: ThoughtType = ThoughtType.THINK
    content: str = ""
    embedding: np.ndarray = None
    confidence: float = 0.0
    parent_id: int = -1
    children_ids: List[int] = field(default_factory=list)
    verified: bool = False
    depth: int = 0


class ChainOfThought:
    def __init__(self, max_depth: int = 5, max_steps: int = 10,
                 verify_threshold: float = 0.3):
        self.max_depth = max_depth
        self.max_steps = max_steps
        self.verify_threshold = verify_threshold

        self.nodes: Dict[int, ThoughtNode] = {}
        self.current_id = 0
        self.root_id = -1
        self._history: List[Dict] = []

    # ── 思考 ──

    def think(self, prompt: str, context: List[str] = None) -> ThoughtNode:
        """分析问题, 拆解为子问题"""
        node = ThoughtNode(
            id=self.current_id, type=ThoughtType.THINK,
            content=f"think: {prompt}", depth=0
        )
        self.nodes[self.current_id] = node
        if self.root_id < 0:
            self.root_id = self.current_id
        self.current_id += 1
        self._log("THINK", prompt, node.confidence)
        return node

    def predict(self, parent_id: int, hypothesis: str,
                embedding: np.ndarray = None, confidence: float = 0.5) -> ThoughtNode:
        """提出假说/预测"""
        parent = self.nodes.get(parent_id)
        if parent is None:
            return None
        depth = parent.depth + 1
        if depth > self.max_depth:
            return None

        node = ThoughtNode(
            id=self.current_id, type=ThoughtType.PREDICT,
            content=hypothesis, embedding=embedding.copy() if embedding is not None else None,
            parent_id=parent_id, depth=depth, confidence=confidence
        )
        self.nodes[self.current_id] = node
        parent.children_ids.append(self.current_id)
        self.current_id += 1
        self._log("PREDICT", hypothesis[:40], confidence)
        return node

    def verify(self, node_id: int, target_embedding: np.ndarray = None) -> bool:
        """验证假说是否自洽"""
        node = self.nodes.get(node_id)
        if node is None:
            return False
        if target_embedding is not None and node.embedding is not None:
            sim = float(np.dot(node.embedding, target_embedding) / (
                np.linalg.norm(node.embedding) * np.linalg.norm(target_embedding) + 1e-10))
            node.confidence = max(node.confidence, sim)
        node.verified = node.confidence >= self.verify_threshold
        self._log("VERIFY", node.content[:30], node.confidence,
                  "PASS" if node.verified else "FAIL")
        return node.verified

    def revise(self, node_id: int, correction: str,
               new_embedding: np.ndarray = None) -> ThoughtNode:
        """修正错误假说"""
        node = self.nodes.get(node_id)
        if node is None:
            return None

        revision = ThoughtNode(
            id=self.current_id, type=ThoughtType.REVISE,
            content=correction, embedding=new_embedding.copy() if new_embedding is not None else None,
            parent_id=node.parent_id, depth=node.depth, confidence=0.6
        )
        self.nodes[self.current_id] = revision
        if node.parent_id >= 0:
            parent = self.nodes.get(node.parent_id)
            if parent is not None:
                parent.children_ids.remove(node_id)
                parent.children_ids.append(self.current_id)
        self.current_id += 1
        self._log("REVISE", correction[:30], 0.6)
        return revision

    def conclude(self, parent_id: int, synthesis: str) -> ThoughtNode:
        """合成最终答案"""
        node = ThoughtNode(
            id=self.current_id, type=ThoughtType.CONCLUDE,
            content=synthesis, parent_id=parent_id, depth=99, confidence=0.9
        )
        self.nodes[self.current_id] = node
        self.current_id += 1
        self._log("CONCLUDE", synthesis[:40], 0.9)
        return node

    # ── 推理链 ──

    def reason(self, problem: str, predict_fn, verify_fn,
               context: List[str] = None, steps: int = 5) -> List[ThoughtNode]:
        """完整推理链"""
        root = self.think(problem, context)
        chain = [root]

        for step in range(steps):
            if len(chain) >= self.max_steps:
                break

            # PREDICT
            hypothesis = predict_fn(chain[-1].content, context)
            pred = self.predict(chain[-1].id, hypothesis,
                                embedding=hypothesis if isinstance(hypothesis, np.ndarray) else None)

            if pred is None:
                break
            chain.append(pred)

            # VERIFY
            ok = verify_fn(pred.content, pred.embedding)
            verified = self.verify(pred.id)

            if not verified and not ok:
                correction = verify_fn(pred.content, pred.embedding, revise=True)
                if correction:
                    rev = self.revise(pred.id, str(correction))
                    if rev is not None:
                        chain[-1] = rev

        # CONCLUDE
        if chain:
            conclusion = self.conclude(chain[-1].id, f"conclusion: {problem} -> {len(chain)} steps")
            chain.append(conclusion)

        return chain

    # ── 浏览器式思维 ──

    def monologue(self, prompt: str, predict_fn, steps: int = 3) -> str:
        """内心独白: 自说自话式推理"""
        thoughts = [f"[THINK] {prompt}"]
        for s in range(steps):
            pred = predict_fn(thoughts[-1])
            thoughts.append(f"[STEP{s+1}] {pred}")
        thoughts.append(f"[END] concluded after {steps} steps")
        return "\n".join(thoughts)

    def _log(self, op: str, detail: str, confidence: float, status: str = ""):
        self._history.append({
            'op': op, 'detail': detail[:60], 'confidence': confidence, 'status': status
        })

    def trace(self) -> str:
        lines = [f"── CoT Trace ({len(self.nodes)} nodes) ──"]
        for nid in sorted(self.nodes):
            node = self.nodes[nid]
            indent = "  " * node.depth
            status = "✓" if node.verified else "✗"
            lines.append(f"{indent}[{nid}] {node.type.name} {status} "
                         f"'{node.content[:40]}' conf={node.confidence:.2f}")
        return "\n".join(lines)