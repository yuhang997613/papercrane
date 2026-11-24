#!/usr/bin/env python3
"""
FlockPerfOptimizer — 鹤群性能优化器

Numba JIT 编译核心操作、INT8 量化、批量处理优化、性能基准测试。
"""

import numpy as np
import time
from typing import Dict, Tuple, Optional, Any

# 尝试导入 numba
try:
    from numba import njit
    _NUMBA_AVAILABLE = True
except ImportError:
    _NUMBA_AVAILABLE = False


def _cosine_similarity_numba(query: np.ndarray, database: np.ndarray) -> np.ndarray:
    """Numba JIT 加速的批量余弦相似度"""
    # 归一化 query
    q_norm = np.sqrt(np.sum(query * query))
    if q_norm < 1e-10:
        return np.zeros(database.shape[0])
    q_normalized = query / q_norm

    # 归一化 database
    db_norms = np.sqrt(np.sum(database * database, axis=1))
    db_norms = np.maximum(db_norms, 1e-10)
    db_normalized = database / db_norms[:, np.newaxis]

    # 点积
    return db_normalized @ q_normalized


def _batch_encode_numba(data: np.ndarray, weights: np.ndarray) -> np.ndarray:
    """Numba JIT 加速的批量编码"""
    return data @ weights


if _NUMBA_AVAILABLE:
    _cosine_similarity_numba = njit(cache=True, fastmath=True)(_cosine_similarity_numba)
    _batch_encode_numba = njit(cache=True, fastmath=True)(_batch_encode_numba)


class FlockPerfOptimizer:
    """
    鹤群性能优化器

    功能:
      - Numba JIT 编译核心操作（余弦相似度、批量编码）
      - INT8 量化支持
      - 批量处理优化
      - 性能基准测试
    """

    def __init__(self, dim: int = 128):
        self.dim = dim
        self.use_numba = False
        self.use_int8 = False
        self._check_numba()

    def _check_numba(self):
        """检查 numba 是否可用"""
        if _NUMBA_AVAILABLE:
            self.use_numba = True

    def cosine_similarity_batch(self, query: np.ndarray, database: np.ndarray) -> np.ndarray:
        """
        批量余弦相似度计算

        Args:
            query: 查询向量, shape=(dim,)
            database: 数据库矩阵, shape=(n, dim)

        Returns:
            相似度数组, shape=(n,)
        """
        if self.use_numba:
            return _cosine_similarity_numba(query, database)

        # numpy matmul 实现
        q_norm = np.linalg.norm(query)
        if q_norm < 1e-10:
            return np.zeros(database.shape[0])
        q_normalized = query / q_norm

        db_norms = np.linalg.norm(database, axis=1)
        db_norms = np.maximum(db_norms, 1e-10)
        db_normalized = database / db_norms[:, np.newaxis]

        return db_normalized @ q_normalized

    def quantize_int8(self, embeddings: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
        """
        INT8 对称量化

        量化公式: scale = max(|w|) / 127
                  quantized = round(w / scale)

        Args:
            embeddings: 浮点嵌入矩阵, shape=(n, dim)

        Returns:
            (quantized, scale): quantized 为 int8 数组, scale 为每行的缩放因子
        """
        # 每行独立计算 scale
        max_abs = np.max(np.abs(embeddings), axis=1)
        scale = max_abs / 127.0
        # 避免除零
        scale = np.maximum(scale, 1e-10)

        quantized = np.clip(
            np.round(embeddings / scale[:, np.newaxis]),
            -128, 127
        ).astype(np.int8)

        return quantized, scale

    def dequantize_int8(self, quantized: np.ndarray, scale: np.ndarray) -> np.ndarray:
        """
        INT8 反量化

        Args:
            quantized: int8 量化矩阵, shape=(n, dim)
            scale: 每行的缩放因子, shape=(n,)

        Returns:
            反量化后的浮点矩阵, shape=(n, dim)
        """
        return quantized.astype(np.float64) * scale[:, np.newaxis]

    def benchmark(self, n_agents: int = 100, n_iterations: int = 100) -> Dict[str, Any]:
        """
        性能基准测试

        测试编码/检索/分配的延迟。

        Args:
            n_agents: 模拟智能体数量
            n_iterations: 测试迭代次数

        Returns:
            包含各项延迟统计的字典
        """
        results = {}

        # 生成测试数据
        database = np.random.randn(n_agents, self.dim).astype(np.float64)
        query = np.random.randn(self.dim).astype(np.float64)
        weights = np.random.randn(self.dim, self.dim).astype(np.float64) * 0.01
        data = np.random.randn(n_agents, self.dim).astype(np.float64)

        # --- 编码延迟 ---
        encode_times = []
        for _ in range(n_iterations):
            t0 = time.perf_counter()
            _ = data @ weights
            encode_times.append(time.perf_counter() - t0)
        results['encode'] = {
            'mean_ms': np.mean(encode_times) * 1000,
            'std_ms': np.std(encode_times) * 1000,
            'min_ms': np.min(encode_times) * 1000,
            'max_ms': np.max(encode_times) * 1000,
        }

        # --- 检索延迟 (余弦相似度) ---
        retrieve_times = []
        for _ in range(n_iterations):
            t0 = time.perf_counter()
            _ = self.cosine_similarity_batch(query, database)
            retrieve_times.append(time.perf_counter() - t0)
        results['retrieve'] = {
            'mean_ms': np.mean(retrieve_times) * 1000,
            'std_ms': np.std(retrieve_times) * 1000,
            'min_ms': np.min(retrieve_times) * 1000,
            'max_ms': np.max(retrieve_times) * 1000,
        }

        # --- 分配延迟 (INT8 量化 + 反量化) ---
        alloc_times = []
        for _ in range(n_iterations):
            t0 = time.perf_counter()
            q, s = self.quantize_int8(database)
            _ = self.dequantize_int8(q, s)
            alloc_times.append(time.perf_counter() - t0)
        results['allocate'] = {
            'mean_ms': np.mean(alloc_times) * 1000,
            'std_ms': np.std(alloc_times) * 1000,
            'min_ms': np.min(alloc_times) * 1000,
            'max_ms': np.max(alloc_times) * 1000,
        }

        # --- 量化精度 ---
        q, s = self.quantize_int8(database)
        deq = self.dequantize_int8(q, s)
        mse = np.mean((database - deq) ** 2)
        results['quantization_error'] = {
            'mse': float(mse),
            'rmse': float(np.sqrt(mse)),
        }

        results['config'] = {
            'dim': self.dim,
            'n_agents': n_agents,
            'n_iterations': n_iterations,
            'use_numba': self.use_numba,
            'use_int8': self.use_int8,
        }

        return results

    def optimize_flock(self, flock) -> Dict[str, Any]:
        """
        优化鹤群性能

        对鹤群的嵌入数据进行 INT8 量化和批量相似度优化。

        Args:
            flock: FlockManager 实例

        Returns:
            优化结果统计
        """
        stats = {
            'agents_optimized': 0,
            'int8_enabled': False,
            'memory_saved_bytes': 0,
        }

        if not hasattr(flock, 'agents') or len(flock.agents) == 0:
            return stats

        # 收集所有智能体的位置向量
        positions = np.array([a.position for a in flock.agents])
        original_bytes = positions.nbytes

        # INT8 量化
        quantized, scale = self.quantize_int8(positions)
        dequantized = self.dequantize_int8(quantized, scale)

        # 写回量化后的位置
        for i, agent in enumerate(flock.agents):
            agent.position = dequantized[i]

        quantized_bytes = quantized.nbytes + scale.nbytes
        stats['agents_optimized'] = len(flock.agents)
        stats['int8_enabled'] = True
        stats['memory_saved_bytes'] = original_bytes - quantized_bytes

        # 批量计算领导者与所有智能体的相似度，更新置信度
        if flock.leader is not None:
            leader_pos = flock.leader.position
            similarities = self.cosine_similarity_batch(leader_pos, dequantized)
            for i, agent in enumerate(flock.agents):
                if agent != flock.leader:
                    agent.confidence = float(0.5 + 0.5 * max(0.0, similarities[i]))

        self.use_int8 = True
        return stats
