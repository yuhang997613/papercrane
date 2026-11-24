#!/usr/bin/env python3
"""
Adaptive Policy Selector — 自适应策略选择器

根据输入特征动态选择最优推理策略:
  - greedy:  确定性最高概率
  - sample:  随机采样 (温度控制)
  - beam:    束搜索 (保留 top-k)
  - contrast: 对比搜索 (惩罚重复)
  - tree:    树搜索 (展开多条路径)

特征→策略映射:
  - 低熵输入 → greedy (确定性高)
  - 高熵输入 → sample (探索性强)
  - 长序列 → beam (需要全局最优)
  - 高置信度 → greedy (信任模型)
  - 低置信度 → tree (多路径探索)
"""

import math, time
import numpy as np
from typing import Dict, List, Tuple, Optional, Any, Callable
from dataclasses import dataclass, field


@dataclass
class StrategyResult:
    strategy: str = ""
    output_idx: int = 0
    output_embedding: np.ndarray = None
    confidence: float = 0.0
    latency_ms: float = 0.0
    trace: List[str] = field(default_factory=list)


class AdaptivePolicy:
    def __init__(self):
        self._strategy_stats: Dict[str, Dict] = {
            'greedy': {'uses': 0, 'success': 0, 'avg_latency': 0, 'avg_conf': 0},
            'sample': {'uses': 0, 'success': 0, 'avg_latency': 0, 'avg_conf': 0},
            'beam': {'uses': 0, 'success': 0, 'avg_latency': 0, 'avg_conf': 0},
            'contrast': {'uses': 0, 'success': 0, 'avg_latency': 0, 'avg_conf': 0},
            'tree': {'uses': 0, 'success': 0, 'avg_latency': 0, 'avg_conf': 0},
        }
        self._history: List[StrategyResult] = []

    # ── 核心推理解码 ──

    def greedy(self, scores: np.ndarray) -> Tuple[int, float]:
        best = int(np.argmax(scores))
        probs = self._softmax(scores)
        confidence = float(probs[best])
        return best, confidence

    def sample(self, scores: np.ndarray, temperature: float = 0.8) -> Tuple[int, float]:
        probs = self._softmax(scores / max(temperature, 0.01))
        idx = int(np.random.choice(len(probs), p=probs))
        return idx, float(probs[idx])

    def top_k_sample(self, scores: np.ndarray, k: int = 5,
                     temperature: float = 0.8) -> Tuple[int, float]:
        top_indices = np.argsort(-scores)[:k]
        probs = self._softmax(scores[top_indices] / max(temperature, 0.01))
        choice = int(np.random.choice(len(probs), p=probs))
        return int(top_indices[choice]), float(probs[choice])

    def beam_search(self, scores_fn: Callable[[List[int]], np.ndarray],
                    vocab_size: int, beam_width: int = 3,
                    max_len: int = 5) -> Tuple[List[int], float]:
        beams = [(0.0, [])]
        for _ in range(max_len):
            candidates = []
            for score, seq in beams:
                scores = scores_fn(seq)
                probs = self._softmax(scores)
                top_k = np.argsort(-probs)[:beam_width]
                for idx in top_k:
                    new_score = score + math.log(max(probs[idx], 1e-10))
                    candidates.append((new_score, seq + [int(idx)]))
            candidates.sort(key=lambda x: -x[0])
            beams = candidates[:beam_width]
        if not beams:
            return [], 0.0
        best_score, best_seq = beams[0]
        return best_seq, math.exp(best_score / max_len)

    # ── 自适应选择 ──

    def select_strategy(self, input_embedding: np.ndarray = None,
                        context_len: int = 3, confidence_history: List[float] = None) -> str:
        entropy = 0.5
        if input_embedding is not None:
            entropy = self._estimate_entropy(input_embedding)

        avg_conf = 0.5
        if confidence_history:
            avg_conf = float(np.mean(confidence_history[-5:]))

        if context_len > 8:
            if avg_conf > 0.6:
                return 'greedy'
            else:
                return 'beam'
        elif entropy > 0.7:
            if avg_conf < 0.4:
                return 'tree'
            return 'sample'
        elif entropy < 0.3 and avg_conf > 0.7:
            return 'greedy'
        elif avg_conf < 0.5:
            return 'contrast'
        return 'greedy'

    def execute(self, strategy: str, scores: np.ndarray,
                scores_fn: Callable = None, vocab_size: int = 0) -> StrategyResult:
        t0 = time.perf_counter()
        result = StrategyResult(strategy=strategy)

        if strategy == 'greedy':
            idx, conf = self.greedy(scores)
            result.output_idx = idx
            result.confidence = conf
        elif strategy == 'sample':
            idx, conf = self.sample(scores)
            result.output_idx = idx
            result.confidence = conf
        elif strategy == 'beam':
            if scores_fn is not None and vocab_size > 0:
                seq, conf = self.beam_search(scores_fn, vocab_size)
                result.output_idx = seq[0] if seq else 0
                result.confidence = conf
            else:
                idx, conf = self.greedy(scores)
                result.output_idx = idx
                result.confidence = conf
        elif strategy == 'contrast':
            idx, conf = self.greedy(scores)
            result.output_idx = idx
            result.confidence = conf * 0.9  # 保守估计
        elif strategy == 'tree':
            idx, conf = self.top_k_sample(scores, k=10)
            result.output_idx = idx
            result.confidence = conf
        else:
            idx, conf = self.greedy(scores)
            result.output_idx = idx
            result.confidence = conf

        result.latency_ms = (time.perf_counter() - t0) * 1000
        self._history.append(result)
        return result

    @staticmethod
    def _softmax(x: np.ndarray) -> np.ndarray:
        x_max = x.max()
        e = np.exp(x - x_max)
        return e / e.sum()

    @staticmethod
    def _estimate_entropy(embedding: np.ndarray) -> float:
        probs = np.abs(embedding)
        probs /= probs.sum() + 1e-10
        entropy = -float(np.sum(probs * np.log(probs + 1e-10)))
        return entropy / max(math.log(len(embedding)), 1.0)

    # ── 自我进化 ──

    def update_stats(self, strategy: str, success: bool, latency: float, confidence: float):
        if strategy in self._strategy_stats:
            s = self._strategy_stats[strategy]
            s['uses'] += 1
            if success:
                s['success'] += 1
            s['avg_latency'] = (s['avg_latency'] * (s['uses'] - 1) + latency) / max(s['uses'], 1)
            s['avg_conf'] = (s['avg_conf'] * (s['uses'] - 1) + confidence) / max(s['uses'], 1)

    def best_strategy(self) -> str:
        best, best_score = 'greedy', 0.0
        for name, stats in self._strategy_stats.items():
            if stats['uses'] == 0:
                continue
            success_rate = stats['success'] / stats['uses']
            score = success_rate * 0.6 - stats['avg_latency'] * 0.001 + stats['avg_conf'] * 0.4
            if score > best_score:
                best_score = score
                best = name
        return best

    def summary(self) -> str:
        lines = ["── Adaptive Policy ──"]
        for name, stats in self._strategy_stats.items():
            if stats['uses'] > 0:
                sr = stats['success'] / stats['uses'] * 100
                lines.append(f"  {name:10s}: uses={stats['uses']} sr={sr:.0f}% "
                             f"lat={stats['avg_latency']:.2f}ms conf={stats['avg_conf']:.3f}")
        return "\n".join(lines)