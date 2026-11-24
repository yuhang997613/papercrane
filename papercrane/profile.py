#!/usr/bin/env python3
"""
Papercrane Profile — 性能剖析

测量每只纸鹤的关键指标:
  - 推理延迟
  - 内存占用
  - 吞吐量
  - 精度
"""

import time
import numpy as np
from typing import List, Dict
from dataclasses import dataclass
from .papercrane import Papercrane


@dataclass
class CraneProfile:
    crane_id: str = ""
    dim: int = 64
    layers: int = 2
    vocab_size: int = 0
    inference_latency_ns: float = 0.0
    training_step_ns: float = 0.0
    embedding_memory_mb: float = 0.0
    ppl: float = 999.0
    throughput_tok_per_sec: float = 0.0


class Profiler:
    @staticmethod
    def profile_inference(crane: Papercrane, ctx: List[str], warmup: int = 3, runs: int = 10) -> float:
        for _ in range(warmup):
            crane.predict(ctx)
        latencies = []
        for _ in range(runs):
            t0 = time.perf_counter()
            crane.predict(ctx)
            latencies.append((time.perf_counter() - t0) * 1e9)
        return float(np.mean(latencies))

    @staticmethod
    def profile_training(crane: Papercrane, ctx: List[str], target: str, runs: int = 5) -> float:
        latencies = []
        for _ in range(runs):
            t0 = time.perf_counter()
            crane.train_step(ctx, target)
            latencies.append((time.perf_counter() - t0) * 1e9)
        return float(np.mean(latencies))

    @staticmethod
    def profile_memory(crane: Papercrane) -> float:
        total = 0
        if crane.emb.matrix is not None:
            total += crane.emb.matrix.nbytes
        for k, v in crane.emb._emb.items():
            if isinstance(v, np.ndarray):
                total += v.nbytes
        return total / (1024 * 1024)

    @staticmethod
    def full_profile(crane: Papercrane, ctx: List[str],
                     target: str = "", eval_tokens: List[str] = None) -> CraneProfile:
        inf_lat = Profiler.profile_inference(crane, ctx)
        train_lat = Profiler.profile_training(crane, ctx, target) if target else 0.0
        mem = Profiler.profile_memory(crane)
        ppl = crane.eval_ppl(eval_tokens, max_eval=100) if eval_tokens else 999.0
        throughput = 1e9 / max(inf_lat, 1.0)
        return CraneProfile(
            crane_id=crane.id, dim=crane.cfg.dim, layers=crane.cfg.n_layers,
            vocab_size=crane.emb.vocab_size, inference_latency_ns=inf_lat,
            training_step_ns=train_lat, embedding_memory_mb=mem,
            ppl=ppl, throughput_tok_per_sec=throughput,
        )