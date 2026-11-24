#!/usr/bin/env python3
"""
Papercrane Distiller — 知识蒸馏

从大纸鹤 (teacher) 到小纸鹤 (student):
  - 软标签蒸馏: teacher 的 softmax 分布→student
  - 嵌入蒸馏: teacher 的嵌入矩阵→student (投影)
  - 层蒸馏: teacher 中间层输出→student 对应层
"""

import numpy as np
from typing import List, Optional
from .papercrane import Papercrane


class Distiller:
    def __init__(self, temperature: float = 3.0, alpha: float = 0.5):
        self.temperature = temperature
        self.alpha = alpha

    def distill_embedding(self, teacher: Papercrane, student: Papercrane):
        """嵌入蒸馏: 大词表→小词表投影"""
        if teacher.emb.matrix is None or student.emb.matrix is None:
            return
        overlap = [w for w in teacher.emb.vocab if w in student.emb._vocab_map]
        for w in overlap:
            t_idx = teacher.emb._vocab_map[w]
            s_idx = student.emb._vocab_map[w]
            student.emb._matrix[s_idx] = 0.9 * student.emb._matrix[s_idx] + 0.1 * teacher.emb._matrix[t_idx]

    def distill_logits(self, teacher: Papercrane, student: Papercrane,
                       ctx_tokens: List[str]) -> float:
        """软标签蒸馏: teacher logits→student training signal"""
        teacher_pred = teacher.predict(ctx_tokens)
        student_pred = student.predict(ctx_tokens)

        # 对齐维度 (取较小维度投影)
        t_dim = teacher_pred.shape[0]
        s_dim = student_pred.shape[0]
        if t_dim != s_dim:
            min_dim = min(t_dim, s_dim)
            teacher_pred = teacher_pred[:min_dim]
            student_pred = student_pred[:min_dim]

        t_soft = np.exp(teacher_pred / self.temperature)
        t_soft /= t_soft.sum()
        s_soft = np.exp(student_pred / self.temperature)
        s_soft /= s_soft.sum()

        kl_loss = float(np.sum(t_soft * np.log(t_soft / (s_soft + 1e-10))))
        mse_loss = float(np.mean((student_pred - teacher_pred) ** 2))
        return self.alpha * kl_loss + (1 - self.alpha) * mse_loss

    def summary(self) -> str:
        return f"Distiller(T={self.temperature}, alpha={self.alpha})"