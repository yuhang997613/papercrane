#!/usr/bin/env python3
"""
Reflexion Engine — 反思与自修正引擎

Reflexion 循环:
  1. ACT:    执行动作, 产生输出
  2. EVALUATE: 自评输出质量 (损失, 一致性, 新颖性)
  3. REFLECT: 反思失败原因, 提取经验
  4. CORRECT:  修正模型/策略/记忆

自我改进机制:
  - 损失监控: 追踪训练/推理损失趋势
  - 异常检测: 检测输出分布异常
  - 经验提取: 失败→经验→策略更新
  - 记忆修正: 错误记忆→遗忘/修正
"""

import time, math
import numpy as np
from typing import Dict, List, Tuple, Optional, Any
from dataclasses import dataclass, field
from collections import deque


@dataclass
class ReflectionEntry:
    timestamp: float = 0.0
    action: str = ""
    loss: float = 0.0
    assessment: str = ""
    lesson: str = ""
    correction: str = ""


class ReflexionEngine:
    def __init__(self, window_size: int = 100, anomaly_threshold: float = 3.0):
        self.window_size = window_size
        self.anomaly_threshold = anomaly_threshold

        self.loss_history: deque = deque(maxlen=window_size)
        self._reflections: List[ReflectionEntry] = []
        self._experience: Dict[str, float] = {}

    # ── 评估 ──

    def evaluate_loss(self, current_loss: float) -> Tuple[float, bool]:
        self.loss_history.append(current_loss)
        if len(self.loss_history) < 10:
            return 0.0, False

        mean_loss = np.mean(list(self.loss_history)[-50:])
        std_loss = np.std(list(self.loss_history)[-50:]) if len(self.loss_history) >= 50 else 1.0

        z_score = (current_loss - mean_loss) / max(std_loss, 1e-10)
        is_anomaly = abs(z_score) > self.anomaly_threshold

        return float(z_score), is_anomaly

    def evaluate_consistency(self, outputs: List[np.ndarray]) -> float:
        """输出一致性: 连续输出之间的余弦相似度"""
        if len(outputs) < 2:
            return 1.0
        sims = []
        for i in range(len(outputs) - 1):
            a, b = outputs[i], outputs[i + 1]
            sim = float(np.dot(a, b) / (
                np.linalg.norm(a) * np.linalg.norm(b) + 1e-10))
            sims.append(sim)
        return float(np.mean(sims)) if sims else 1.0

    def evaluate_novelty(self, current_output: np.ndarray,
                         history: List[np.ndarray]) -> float:
        """新颖性: 与历史输出的最大相似度"""
        if not history:
            return 1.0
        max_sim = 0.0
        for h in history[-20:]:
            sim = float(np.dot(current_output, h) / (
                np.linalg.norm(current_output) * np.linalg.norm(h) + 1e-10))
            max_sim = max(max_sim, sim)
        return 1.0 - max_sim

    # ── 反思 ──

    def reflect(self, action: str, loss: float, assessment: str = "") -> ReflectionEntry:
        z_score, anomaly = self.evaluate_loss(loss)
        if anomaly:
            lesson = f"anomaly detected (z={z_score:.1f}): consider reverting recent updates"
        elif loss > np.mean(list(self.loss_history)[-20:]) if len(self.loss_history) >= 20 else loss > 1.0:
            lesson = "loss trending up: reduce learning rate or increase regularization"
        else:
            lesson = "training stable: continue current strategy"

        entry = ReflectionEntry(
            timestamp=time.time(), action=action, loss=loss,
            assessment=assessment, lesson=lesson, correction=""
        )
        self._reflections.append(entry)

        if lesson not in self._experience:
            self._experience[lesson] = 1.0
        else:
            self._experience[lesson] *= 1.1

        return entry

    # ── 修正 ──

    def suggest_correction(self, loss: float, current_lr: float) -> Dict:
        if len(self.loss_history) < 20:
            return {'action': 'continue', 'new_lr': current_lr}

        recent = list(self.loss_history)[-20:]
        trend = np.polyfit(range(len(recent)), recent, 1)[0]
        advice = {}

        if trend > 0.01:
            advice['action'] = 'reduce_lr'
            advice['new_lr'] = current_lr * 0.5
            advice['reason'] = f"loss trending up ({trend:.4f}/step)"
        elif trend < -0.001:
            advice['action'] = 'continue'
            advice['new_lr'] = current_lr
            advice['reason'] = f"loss trending down ({trend:.4f}/step)"
        else:
            advice['action'] = 'plateau'
            advice['new_lr'] = current_lr * 1.5
            advice['reason'] = f"loss plateau ({trend:.4f}/step): try higher lr"

        return advice

    # ── 记分 ──

    def score(self, loss: float, consistency: float, novelty: float) -> float:
        loss_score = 1.0 / (1.0 + loss)
        return 0.5 * loss_score + 0.3 * consistency + 0.2 * novelty

    def summary(self) -> str:
        recent_loss = np.mean(list(self.loss_history)[-20:]) if self.loss_history else 0
        return (f"Reflexion: {len(self._reflections)} reflections "
                f"loss={recent_loss:.4f} experience={len(self._experience)} rules")