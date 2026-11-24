"""
Phase 3: TDA (拓扑数据分析) 量子增强特征提取器

TDA 用于从复杂波张量中提取拓扑特征:
  - 持久同调 (Persistent Homology): 识别数据中的拓扑特征
  - Betti 数: 连接组件、环、空腔等拓扑不变量
  - 拓扑条形码: 特征持久性可视化

与量子通信集成:
  - 拓扑特征用于量子路由优化
  - 持久同调用于 QSQL 索引加速
  - 拓扑签名用于 QTX 传输校验
"""

import torch
import numpy as np
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

from wave_domain.core.wave_tensor import ComplexWaveTensor


@dataclass
class TopologicalFeature:
    """拓扑特征"""
    betti_0: float  # 连接组件数
    betti_1: float  # 环数
    betti_2: float  # 空腔数
    persistence_norm: float  # 持久性归一化
    euler_characteristic: float  # 欧拉示性数


@dataclass
class TDAConfig:
    """TDA 配置"""
    n_bins: int = 32           # 直方图分桶数
    n_persistence_levels: int = 16  # 持久性层级数
    simplex_dim: int = 2       # 单纯形维度
    quantum_enhanced: bool = True  # 量子增强开关


class TDAFeatureExtractor:
    """
    TDA 拓扑特征提取器
    
    从 ComplexWaveTensor 中提取拓扑不变量，用于:
    - 物理域 MoE 路由增强
    - 量子通信特征校验
    - 数据拓扑结构分析
    """
    
    def __init__(self, config: Optional[TDAConfig] = None):
        self.config = config or TDAConfig()
        self.n_bins = self.config.n_bins
        self.n_levels = self.config.n_persistence_levels
        
    def extract(self, wave: ComplexWaveTensor) -> torch.Tensor:
        """
        提取拓扑特征
        
        Args:
            wave: 输入的复波张量
            
        Returns:
            拓扑特征向量
        """
        # 1. 计算振幅-相位联合分布
        joint_dist = self._compute_joint_distribution(wave)
        
        # 2. 计算持久同调特征
        persistence = self._compute_persistence(joint_dist)
        
        # 3. 计算 Betti 数
        betti_numbers = self._compute_betti_numbers(joint_dist, persistence)
        
        # 4. 计算拓扑签名
        topo_signature = self._compute_topological_signature(
            joint_dist, betti_numbers, persistence
        )
        
        # 5. 量子增强 (可选)
        if self.config.quantum_enhanced:
            topo_signature = self._quantum_enhance(topo_signature, wave)
        
        return topo_signature
    
    def _compute_joint_distribution(self, wave: ComplexWaveTensor) -> torch.Tensor:
        """计算振幅-相位联合分布"""
        amp = wave.amplitude.flatten()
        phase = wave.phase.flatten()
        
        # 归一化
        amp_norm = (amp - amp.min()) / (amp.max() - amp.min() + 1e-8)
        phase_norm = (phase - phase.min()) / (phase.max() - phase.min() + 1e-8)
        
        # 构建联合直方图
        hist = torch.zeros(self.n_bins, self.n_bins)
        for a, p in zip(amp_norm, phase_norm):
            i = min(int(a * self.n_bins), self.n_bins - 1)
            j = min(int(p * self.n_bins), self.n_bins - 1)
            hist[i, j] += 1
        
        return hist / (hist.sum() + 1e-8)
    
    def _compute_persistence(self, joint_dist: torch.Tensor) -> List[float]:
        """
        计算持久性特征 (简化版持久同调)
        
        使用阈值扫描模拟持久同调计算
        """
        persistence = []
        
        for level in range(self.n_levels):
            threshold = level / self.n_levels
            # 二值化
            binary = (joint_dist > threshold).float()
            # 计算该阈值下的拓扑复杂度
            complexity = self._topological_complexity(binary)
            persistence.append(complexity)
        
        return persistence
    
    def _topological_complexity(self, binary: torch.Tensor) -> float:
        """计算二值化矩阵的拓扑复杂度"""
        # 4-连通组件计数 (简化版)
        n_components = 0
        visited = torch.zeros_like(binary, dtype=torch.bool)
        
        for i in range(binary.shape[0]):
            for j in range(binary.shape[1]):
                if binary[i, j] > 0 and not visited[i, j]:
                    n_components += 1
                    self._flood_fill(binary, visited, i, j)
        
        # 边界交叉计数 (近似环检测)
        n_crossings = 0
        for i in range(binary.shape[0] - 1):
            for j in range(binary.shape[1] - 1):
                if binary[i, j] != binary[i+1, j] or binary[i, j] != binary[i, j+1]:
                    n_crossings += 1
        
        return n_components + 0.1 * n_crossings
    
    def _flood_fill(self, binary: torch.Tensor, 
                   visited: torch.Tensor, i: int, j: int):
        """洪水填充算法 (用于连通组件检测)"""
        stack = [(i, j)]
        while stack:
            ci, cj = stack.pop()
            if visited[ci, cj]:
                continue
            visited[ci, cj] = True
            
            for di, dj in [(0,1), (0,-1), (1,0), (-1,0)]:
                ni, nj = ci + di, cj + dj
                if (0 <= ni < binary.shape[0] and 
                    0 <= nj < binary.shape[1] and 
                    binary[ni, nj] > 0 and not visited[ni, nj]):
                    stack.append((ni, nj))
    
    def _compute_betti_numbers(self, joint_dist: torch.Tensor,
                              persistence: List[float]) -> TopologicalFeature:
        """计算 Betti 数和拓扑不变量"""
        # Betti-0: 从持久性曲线估计连接组件
        betti_0 = sum(1 for p in persistence if p > 0.5)
        
        # Betti-1: 从拓扑复杂度变化估计环数
        diffs = [abs(persistence[i] - persistence[i+1]) 
                for i in range(len(persistence)-1)]
        betti_1 = sum(1 for d in diffs if d > 0.3)
        
        # Betti-2: 从联合分布的峰值估计空腔
        peaks = self._count_peaks(joint_dist)
        betti_2 = max(0, peaks - betti_0)
        
        # 持久性归一化
        persistence_norm = sum(persistence) / len(persistence)
        
        # 欧拉示性数
        euler_char = betti_0 - betti_1 + betti_2
        
        return TopologicalFeature(
            betti_0=betti_0,
            betti_1=betti_1,
            betti_2=betti_2,
            persistence_norm=persistence_norm,
            euler_characteristic=euler_char
        )
    
    def _count_peaks(self, matrix: torch.Tensor) -> int:
        """计数矩阵中的局部峰值"""
        n_peaks = 0
        for i in range(1, matrix.shape[0] - 1):
            for j in range(1, matrix.shape[1] - 1):
                center = matrix[i, j]
                is_peak = True
                for di in [-1, 0, 1]:
                    for dj in [-1, 0, 1]:
                        if di == 0 and dj == 0:
                            continue
                        if matrix[i+di, j+dj] >= center:
                            is_peak = False
                            break
                    if not is_peak:
                        break
                if is_peak:
                    n_peaks += 1
        return n_peaks
    
    def _compute_topological_signature(self, 
                                       joint_dist: torch.Tensor,
                                       betti: TopologicalFeature,
                                       persistence: List[float]) -> torch.Tensor:
        """计算拓扑签名向量"""
        # Betti 数特征
        betti_features = torch.tensor([
            betti.betti_0, betti.betti_1, betti.betti_2,
            betti.persistence_norm, betti.euler_characteristic
        ], dtype=torch.float32)
        
        # 持久性曲线特征
        persistence_tensor = torch.tensor(persistence, dtype=torch.float32)
        
        # 联合分布的统计特征
        dist_stats = torch.tensor([
            joint_dist.mean(),
            joint_dist.std(),
            joint_dist.max(),
            joint_dist.min(),
            (joint_dist > joint_dist.mean()).float().mean()
        ], dtype=torch.float32)
        
        # 拼接签名
        signature = torch.cat([betti_features, persistence_tensor, dist_stats])
        
        # 补齐到固定维度
        target_dim = 64
        if signature.shape[0] < target_dim:
            padding = torch.zeros(target_dim - signature.shape[0])
            signature = torch.cat([signature, padding])
        
        return signature[:target_dim]
    
    def _quantum_enhance(self, signature: torch.Tensor,
                        wave: ComplexWaveTensor) -> torch.Tensor:
        """量子增强拓扑特征"""
        # 使用量子相位干涉增强特征
        phase_interference = torch.sin(wave.phase).mean()
        amp_coherence = (wave.amplitude ** 2).mean()
        
        # 量子纠缠指标
        quantum_factor = phase_interference * amp_coherence
        
        # 增强签名
        enhanced = signature * (1.0 + 0.1 * quantum_factor)
        
        return enhanced
    
    def compute_persistence_diagram(self, wave: ComplexWaveTensor) -> List[Tuple[float, float]]:
        """
        计算持久性图 (Persistence Diagram)
        
        Returns:
            List of (birth, death) pairs
        """
        joint_dist = self._compute_joint_distribution(wave)
        diagram = []
        
        for level in range(self.n_levels):
            threshold = level / self.n_levels
            binary = (joint_dist > threshold).float()
            complexity = self._topological_complexity(binary)
            
            if complexity > 0:
                birth = threshold
                death = min((level + 1) / self.n_levels, 1.0)
                diagram.append((birth, death))
        
        return diagram


def create_tda_extractor(config: Optional[TDAConfig] = None) -> TDAFeatureExtractor:
    """工厂函数: 创建 TDA 特征提取器"""
    return TDAFeatureExtractor(config)
