#!/usr/bin/env python3
"""
Swarm Intelligence — 群体智能引擎

群体策略:
  ant_colony:      蚁群算法 → 最优路径发现
  particle_swarm:  粒子群优化 → 全局最优嵌入
  stigmergy:       信息素通信 → 间接协作
  consensus:       共识协议 → 投票 + 加权
  tournament:      锦标赛选择 → 强者主导
  migration:       迁徙策略 → 群体移动、散开、聚合

通信模式:
  broadcast:   广播 (全连接)
  gossip:      八卦 (随机对等)
  hierarchical: 层级 (leader-follower)
  emergent:    涌现 (无中心, 自组织)
"""

import math, time
import numpy as np
from typing import Dict, List, Tuple, Optional, Any, Callable
from dataclasses import dataclass, field
from enum import IntEnum


class CommMode(IntEnum):
    BROADCAST = 0
    GOSSIP = 1
    HIERARCHICAL = 2
    EMERGENT = 3


@dataclass
class SwarmAgent:
    id: str = ""
    position: np.ndarray = None
    velocity: np.ndarray = None
    best_position: np.ndarray = None
    best_score: float = float('-inf')
    pheromone: float = 0.0
    neighbors: List[str] = field(default_factory=list)
    confidence: float = 0.5


class SwarmIntelligence:
    def __init__(self, dim: int = 64, pop_size: int = 16,
                 comm_mode: CommMode = CommMode.GOSSIP):
        self.dim = dim
        self.pop_size = pop_size
        self.comm_mode = comm_mode

        self.agents: Dict[str, SwarmAgent] = {}
        self._global_best_position: np.ndarray = None
        self._global_best_score: float = float('-inf')
        self._pheromone_grid: np.ndarray = None
        self._generation = 0

    # ── Agent 管理 ──

    def add_agent(self, agent_id: str, position: np.ndarray = None):
        if position is None:
            position = np.random.randn(self.dim) * 0.1
            position /= np.linalg.norm(position) + 1e-10

        agent = SwarmAgent(
            id=agent_id,
            position=position.copy(),
            velocity=np.zeros(self.dim),
            best_position=position.copy(),
            pheromone=1.0
        )
        self.agents[agent_id] = agent
        self._update_topology()

    def remove_agent(self, agent_id: str):
        if agent_id in self.agents:
            del self.agents[agent_id]
            self._update_topology()

    def _update_topology(self):
        keys = list(self.agents.keys())
        for i, aid in enumerate(keys):
            agent = self.agents[aid]
            if self.comm_mode == CommMode.BROADCAST:
                agent.neighbors = [k for k in keys if k != aid]
            elif self.comm_mode == CommMode.GOSSIP:
                n = min(3, len(keys) - 1)
                if n > 0:
                    agent.neighbors = list(np.random.choice(
                        [k for k in keys if k != aid], size=n, replace=False))
            elif self.comm_mode == CommMode.HIERARCHICAL:
                if i == 0:
                    agent.neighbors = keys[1:min(5, len(keys))]
                else:
                    agent.neighbors = [keys[0]]
            elif self.comm_mode == CommMode.EMERGENT:
                if len(keys) > 1:
                    agent.neighbors = list(np.random.choice(
                        [k for k in keys if k != aid], size=min(2, len(keys) - 1),
                        replace=False))

    # ── 粒子群优化 (PSO) ──

    def pso_step(self, fitness_fn: Callable[[np.ndarray], float],
                 inertia: float = 0.7, c1: float = 1.5, c2: float = 1.5) -> Dict:
        for aid, agent in self.agents.items():
            score = fitness_fn(agent.position)
            if score > agent.best_score:
                agent.best_score = score
                agent.best_position = agent.position.copy()
            if score > self._global_best_score:
                self._global_best_score = score
                self._global_best_position = agent.position.copy()

        for aid, agent in self.agents.items():
            r1, r2 = np.random.random(self.dim), np.random.random(self.dim)
            cognitive = c1 * r1 * (agent.best_position - agent.position)
            social = c2 * r2 * (self._global_best_position - agent.position)
            agent.velocity = inertia * agent.velocity + cognitive + social
            agent.position += agent.velocity * 0.01
            agent.position /= np.linalg.norm(agent.position) + 1e-10

        self._generation += 1
        return {'gen': self._generation, 'best_score': self._global_best_score}

    # ── 蚁群优化 (ACO) ──

    def aco_step(self, candidates: List[np.ndarray],
                 candidate_scores: List[float],
                 evaporation: float = 0.1) -> List[int]:
        if self._pheromone_grid is None:
            self._pheromone_grid = np.ones(len(candidates))

        self._pheromone_grid *= (1.0 - evaporation)
        for i, score in enumerate(candidate_scores):
            if i < len(self._pheromone_grid):
                self._pheromone_grid[i] += max(score, 0.0)

        probs = self._pheromone_grid / self._pheromone_grid.sum()
        selections = []
        for _ in range(self.pop_size):
            idx = int(np.random.choice(len(candidates), p=probs))
            selections.append(idx)
        return selections

    # ── 共识协议 ──

    def consensus(self, votes: List[Tuple[int, float]],
                  threshold: float = 0.5) -> Tuple[int, float]:
        vote_counts: Dict[int, float] = {}
        for idx, weight in votes:
            vote_counts[idx] = vote_counts.get(idx, 0.0) + weight
        total = sum(vote_counts.values()) + 1e-10
        best = max(vote_counts, key=vote_counts.get)
        confidence = vote_counts[best] / total
        if confidence >= threshold:
            return best, confidence
        return -1, 0.0

    # ── 锦标赛选择 ──

    def tournament(self, scores: Dict[str, float],
                   tournament_size: int = 3) -> str:
        keys = list(scores.keys())
        if len(keys) < tournament_size:
            return max(keys, key=lambda k: scores.get(k, 0.0))
        contestants = list(np.random.choice(keys, size=tournament_size, replace=False))
        return max(contestants, key=lambda k: scores.get(k, 0.0))

    # ── 涌现行为 ──

    def emerge(self, positions: List[np.ndarray],
               alignment_weight: float = 0.3,
               cohesion_weight: float = 0.2,
               separation_weight: float = 0.1) -> np.ndarray:
        """Boids 风格涌现: 对齐 + 聚合 + 分离"""
        if not positions:
            return np.zeros(self.dim)

        center = np.mean(positions, axis=0)
        avg_velocity = sum(p for p in positions[1:]) / max(1, len(positions) - 1)

        align = avg_velocity
        cohesion = center - positions[0]
        separation = np.zeros(self.dim)
        for p in positions[1:]:
            diff = positions[0] - p
            dist = np.linalg.norm(diff) + 1e-10
            if dist < 0.5:
                separation += diff / (dist ** 2)

        result = (alignment_weight * align +
                  cohesion_weight * cohesion +
                  separation_weight * separation)
        return result / (np.linalg.norm(result) + 1e-10)

    # ── 迁徙策略 ──

    def migrate_towards(self, target: np.ndarray, speed: float = 0.05):
        """向目标位置迁徙"""
        target = target / (np.linalg.norm(target) + 1e-10)

        for aid, agent in self.agents.items():
            direction = target - agent.position
            direction /= np.linalg.norm(direction) + 1e-10
            agent.position = agent.position + speed * direction
            agent.position /= np.linalg.norm(agent.position) + 1e-10

    def scatter(self, radius: float = 1.0):
        """散开智能体"""
        center = np.mean([a.position for a in self.agents.values()], axis=0)

        for aid, agent in self.agents.items():
            offset = np.random.randn(self.dim) * radius
            new_pos = center + offset
            agent.position = new_pos / (np.linalg.norm(new_pos) + 1e-10)

    def gather(self):
        """聚合智能体"""
        center = np.mean([a.position for a in self.agents.values()], axis=0)
        center /= np.linalg.norm(center) + 1e-10

        for aid, agent in self.agents.items():
            agent.position = 0.9 * agent.position + 0.1 * center
            agent.position /= np.linalg.norm(agent.position) + 1e-10

    def v_formation(self, leader_id: Optional[str] = None):
        """形成V字形编队"""
        if not self.agents:
            return

        if leader_id is None:
            leader_id = list(self.agents.keys())[0]

        leader = self.agents[leader_id]
        leader_pos = leader.position

        ortho = self._get_orthogonal(leader_pos)

        keys = list(self.agents.keys())
        n = len(keys)
        half = n // 2

        for i, aid in enumerate(keys):
            if aid == leader_id:
                continue

            agent = self.agents[aid]

            if i <= half:
                side = 1
                idx = i
            else:
                side = -1
                idx = n - i - 1

            angle = (idx + 1) * 0.3
            offset = np.cos(angle) * leader_pos + np.sin(angle) * side * ortho
            offset *= 0.8 ** idx

            new_pos = leader_pos + offset
            agent.position = new_pos / (np.linalg.norm(new_pos) + 1e-10)

    def _get_orthogonal(self, vec: np.ndarray) -> np.ndarray:
        """获取正交向量"""
        if np.allclose(vec, 0):
            return np.eye(self.dim)[0]

        idx = np.argmax(np.abs(vec) > 1e-10)
        ortho = np.zeros(self.dim)

        if idx < self.dim - 1:
            ortho[idx] = -vec[idx + 1]
            ortho[idx + 1] = vec[idx]
        else:
            ortho[idx] = -vec[idx - 1]
            ortho[idx - 1] = vec[idx]

        return ortho / (np.linalg.norm(ortho) + 1e-10)

    def summary(self) -> str:
        return (f"Swarm: {len(self.agents)} agents gen={self._generation} "
                f"mode={self.comm_mode.name} best={self._global_best_score:.4f}")