#!/usr/bin/env python3
"""
GroupMemory — 群体记忆系统

实现智能体之间的共享记忆和信息素通信。
"""

import numpy as np
from typing import Dict, List, Tuple, Optional, Any
from datetime import datetime
from dataclasses import dataclass, field


@dataclass
class MemoryEntry:
    """记忆条目"""
    key: str
    value: np.ndarray
    timestamp: float = field(default_factory=lambda: datetime.now().timestamp())
    pheromone: float = 1.0
    access_count: int = 0


class GroupMemory:
    """
    群体记忆系统
    
    提供：
    - 共享记忆池
    - 信息素标记机制
    - 分布式知识存储
    - 记忆衰减和遗忘
    """
    
    def __init__(self, dim: int = 128, max_entries: int = 1000):
        self.dim = dim
        self.max_entries = max_entries
        self.memory_pool: Dict[str, MemoryEntry] = {}
        self.pheromone_decay = 0.99  # 信息素衰减因子
        self.forget_threshold = 0.01  # 遗忘阈值
    
    def store(self, key: str, value: np.ndarray):
        """存储记忆"""
        # 确保向量是单位向量
        value = value.copy()
        value /= np.linalg.norm(value) + 1e-10
        
        # 更新或创建条目
        if key in self.memory_pool:
            entry = self.memory_pool[key]
            entry.value = value
            entry.timestamp = datetime.now().timestamp()
            entry.pheromone = min(1.0, entry.pheromone + 0.1)
        else:
            # 如果池已满，移除信息素最低的条目
            if len(self.memory_pool) >= self.max_entries:
                self._evict_least_pheromone()
            
            self.memory_pool[key] = MemoryEntry(
                key=key,
                value=value,
                timestamp=datetime.now().timestamp(),
                pheromone=1.0,
                access_count=0
            )
    
    def retrieve(self, key: str) -> Optional[np.ndarray]:
        """检索记忆"""
        if key in self.memory_pool:
            entry = self.memory_pool[key]
            entry.access_count += 1
            entry.pheromone = min(1.0, entry.pheromone + 0.05)
            return entry.value.copy()
        return None
    
    def _evict_least_pheromone(self):
        """移除信息素最低的条目"""
        if not self.memory_pool:
            return
        
        min_key = min(self.memory_pool.keys(), 
                     key=lambda k: self.memory_pool[k].pheromone)
        del self.memory_pool[min_key]
    
    def query_similar(self, query: np.ndarray, k: int = 5) -> List[Tuple[str, float]]:
        """查询相似记忆"""
        query = query / (np.linalg.norm(query) + 1e-10)
        results = []
        
        for key, entry in self.memory_pool.items():
            similarity = np.dot(query, entry.value)
            results.append((key, similarity))
        
        # 按相似度排序
        results.sort(key=lambda x: x[1], reverse=True)
        
        return results[:k]
    
    def update_pheromone(self, key: str, delta: float):
        """更新信息素"""
        if key in self.memory_pool:
            entry = self.memory_pool[key]
            entry.pheromone = max(0.0, min(1.0, entry.pheromone + delta))
    
    def decay(self):
        """信息素衰减"""
        to_delete = []
        
        for key, entry in self.memory_pool.items():
            entry.pheromone *= self.pheromone_decay
            
            if entry.pheromone < self.forget_threshold:
                to_delete.append(key)
        
        for key in to_delete:
            del self.memory_pool[key]
    
    def mark_important(self, key: str):
        """标记为重要"""
        if key in self.memory_pool:
            self.memory_pool[key].pheromone = min(1.0, self.memory_pool[key].pheromone + 0.3)
    
    def get_memory_state(self) -> Dict[str, Any]:
        """获取记忆状态"""
        return {
            'num_entries': len(self.memory_pool),
            'avg_pheromone': np.mean([e.pheromone for e in self.memory_pool.values()]) if self.memory_pool else 0.0,
            'total_access': sum(e.access_count for e in self.memory_pool.values()),
        }
    
    def share(self, other: 'GroupMemory'):
        """与另一个群体记忆共享"""
        for key, entry in self.memory_pool.items():
            if key not in other.memory_pool:
                other.store(key, entry.value)
            else:
                # 融合两个条目
                combined = 0.5 * entry.value + 0.5 * other.memory_pool[key].value
                combined /= np.linalg.norm(combined) + 1e-10
                other.store(key, combined)
    
    def clear(self):
        """清空记忆"""
        self.memory_pool.clear()