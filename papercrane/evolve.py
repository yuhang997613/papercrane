#!/usr/bin/env python3
"""
Papercrane Evolve — 进化优化

每只纸鹤可以:
  - mutate: 随机微调参数
  - crossover: 两只纸鹤交叉繁殖
  - select: 基于适应度选择
  - generation: 一代进化
"""

import numpy as np
from typing import List, Tuple, Callable
from .papercrane import Papercrane
from .variants import VariantFactory


class Evolver:
    def __init__(self, population_size: int = 10,
                 mutation_rate: float = 0.01,
                 crossover_rate: float = 0.5):
        self.population_size = population_size
        self.mutation_rate = mutation_rate
        self.crossover_rate = crossover_rate
        self.generation = 0

    def mutate(self, crane: Papercrane) -> Papercrane:
        """随机微调嵌入矩阵"""
        if crane.emb.matrix is not None:
            noise = np.random.randn(*crane.emb.matrix.shape) * self.mutation_rate
            crane.emb._matrix += noise
            norms = np.linalg.norm(crane.emb._matrix, axis=1, keepdims=True) + 1e-10
            crane.emb._matrix /= norms
        return crane

    def crossover(self, parent_a: Papercrane, parent_b: Papercrane) -> Papercrane:
        """交叉繁殖: 参数取平均"""
        return parent_a.clone().merge(parent_b, alpha=0.5)

    def select(self, population: List[Papercrane],
               fitness_fn: Callable[[Papercrane], float],
               keep_top: int = 2) -> List[Papercrane]:
        """基于适应度选择"""
        scored = [(crane, fitness_fn(crane)) for crane in population]
        scored.sort(key=lambda x: -x[1])
        return [crane for crane, score in scored[:keep_top]]

    def step(self, population: List[Papercrane],
             fitness_fn: Callable[[Papercrane], float]) -> List[Papercrane]:
        """一代进化"""
        survivors = self.select(population, fitness_fn, max(2, self.population_size // 5))
        new_pop = list(survivors)

        while len(new_pop) < self.population_size:
            if np.random.random() < self.crossover_rate and len(survivors) >= 2:
                a, b = np.random.choice(survivors, 2, replace=False)
                child = self.crossover(a, b)
            else:
                parent = np.random.choice(survivors)
                child = parent.clone()
            child = self.mutate(child)
            new_pop.append(child)

        self.generation += 1
        return new_pop[:self.population_size]