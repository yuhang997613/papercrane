#!/usr/bin/env python3
"""
FlockManager — 鹤群管理器

实现鹤群编队策略、领导者轮换和群体行为控制。
"""

import numpy as np
from typing import Dict, List, Tuple, Optional, Any
from enum import IntEnum
from dataclasses import dataclass, field
from .multimodal_agent import MultimodalAgent, ModalData


class FormationType(IntEnum):
    """编队类型"""
    V_FORMATION = 0      # V字形编队
    ECHELON = 1          # 梯队编队
    SCATTERED = 2        # 散落状态
    COLUMN = 3           # 纵队
    WEDGE = 4            # 楔形


@dataclass
class FormationConfig:
    """编队配置"""
    formation_type: FormationType = FormationType.V_FORMATION
    spacing: float = 1.0  # 智能体间距
    leader_speed: float = 0.1  # 领导者速度
    rotation_interval: int = 10  # 领导者轮换间隔


class FlockManager:
    """
    鹤群管理器
    
    负责管理智能体编队、领导者轮换和群体行为。
    """
    
    def __init__(self, dim: int = 128, num_agents: int = 16):
        self.dim = dim
        self.num_agents = num_agents
        self.agents: List[MultimodalAgent] = []
        self.leader: Optional[MultimodalAgent] = None
        self.formation = FormationType.V_FORMATION
        self.target_position = np.random.randn(dim)
        self.target_position /= np.linalg.norm(self.target_position)
        
        # 状态
        self.step = 0
        self.rotation_counter = 0
        
        # 创建智能体
        self._init_agents()
    
    def _init_agents(self):
        """初始化智能体"""
        for i in range(self.num_agents):
            agent = MultimodalAgent(f"crane_{i:03d}", dim=self.dim)
            self.agents.append(agent)
        
        # 选择初始领导者
        self.leader = self.agents[0]
        self.leader.confidence = 1.0
    
    def set_formation(self, formation: FormationType):
        """设置编队类型"""
        self.formation = formation
        self._update_positions()
    
    def _update_positions(self):
        """根据编队类型更新智能体位置"""
        if self.leader is None:
            return
        
        leader_pos = self.leader.position.copy()
        
        if self.formation == FormationType.V_FORMATION:
            self._form_v_shape(leader_pos)
        elif self.formation == FormationType.ECHELON:
            self._form_echelon(leader_pos)
        elif self.formation == FormationType.SCATTERED:
            self._form_scattered(leader_pos)
        elif self.formation == FormationType.COLUMN:
            self._form_column(leader_pos)
        elif self.formation == FormationType.WEDGE:
            self._form_wedge(leader_pos)
    
    def _form_v_shape(self, leader_pos: np.ndarray):
        """形成V字形编队"""
        # 计算垂直于领导者方向的向量
        ortho = self._get_orthogonal(leader_pos)
        
        n = len(self.agents)
        half = n // 2
        
        for i, agent in enumerate(self.agents):
            if agent == self.leader:
                continue
            
            # 确定在V字的哪一侧
            if i <= half:
                side = 1
                idx = i
            else:
                side = -1
                idx = n - i - 1
            
            # V字形位置计算
            angle = (idx + 1) * 0.3  # 约17度
            offset = np.cos(angle) * leader_pos + np.sin(angle) * side * ortho
            offset *= 0.8 ** idx  # 距离衰减
            
            new_pos = leader_pos + offset
            agent.update_position(new_pos)
    
    def _form_echelon(self, leader_pos: np.ndarray):
        """形成梯队编队"""
        ortho = self._get_orthogonal(leader_pos)
        
        for i, agent in enumerate(self.agents):
            if agent == self.leader:
                continue
            
            offset = (i + 1) * 0.5 * ortho + (i + 1) * 0.3 * leader_pos
            new_pos = leader_pos + offset
            agent.update_position(new_pos)
    
    def _form_scattered(self, leader_pos: np.ndarray):
        """形成散落状态"""
        for i, agent in enumerate(self.agents):
            if agent == self.leader:
                continue
            
            # 随机分散，但保持大致方向
            noise = np.random.randn(self.dim) * 0.3
            new_pos = leader_pos + noise
            agent.update_position(new_pos)
    
    def _form_column(self, leader_pos: np.ndarray):
        """形成纵队"""
        for i, agent in enumerate(self.agents):
            if agent == self.leader:
                continue
            
            offset = (i + 1) * 0.6 * leader_pos
            new_pos = leader_pos - offset
            agent.update_position(new_pos)
    
    def _form_wedge(self, leader_pos: np.ndarray):
        """形成楔形编队"""
        ortho = self._get_orthogonal(leader_pos)
        
        n = len(self.agents)
        for i, agent in enumerate(self.agents):
            if agent == self.leader:
                continue
            
            row = i // 2
            col = i % 2
            side = 1 if col == 0 else -1
            
            offset = (row + 1) * 0.4 * leader_pos + side * (col + 1) * 0.3 * ortho
            new_pos = leader_pos + offset
            agent.update_position(new_pos)
    
    def _get_orthogonal(self, vec: np.ndarray) -> np.ndarray:
        """获取正交向量"""
        if np.allclose(vec, 0):
            return np.eye(self.dim)[0]
        
        # 找到第一个非零分量
        idx = np.argmax(np.abs(vec) > 1e-10)
        ortho = np.zeros(self.dim)
        
        # 创建正交向量
        if idx < self.dim - 1:
            ortho[idx] = -vec[idx + 1]
            ortho[idx + 1] = vec[idx]
        else:
            ortho[idx] = -vec[idx - 1]
            ortho[idx - 1] = vec[idx]
        
        ortho /= np.linalg.norm(ortho) + 1e-10
        return ortho
    
    def rotate_leader(self):
        """轮换领导者"""
        if len(self.agents) < 2:
            return
        
        # 选择下一个领导者（基于置信度）
        candidates = [a for a in self.agents if a != self.leader]
        if not candidates:
            return
        
        # 基于置信度加权随机选择
        confidences = np.array([a.confidence for a in candidates])
        probs = confidences / np.sum(confidences)
        idx = np.random.choice(len(candidates), p=probs)
        
        old_leader = self.leader
        self.leader = candidates[idx]
        self.leader.confidence = 1.0
        old_leader.confidence = 0.5
        
        print(f"Leader rotated: {old_leader.agent_id} -> {self.leader.agent_id}")
    
    def update(self, target: Optional[np.ndarray] = None):
        """更新整个群体"""
        self.step += 1
        
        # 更新目标位置
        if target is not None:
            self.target_position = target / (np.linalg.norm(target) + 1e-10)
        
        # 移动领导者
        if self.leader is not None:
            direction = self.target_position - self.leader.position
            direction /= np.linalg.norm(direction) + 1e-10
            new_leader_pos = self.leader.position + 0.05 * direction
            self.leader.update_position(new_leader_pos)
        
        # 更新编队
        self._update_positions()
        
        # 领导者轮换
        self.rotation_counter += 1
        if self.rotation_counter >= 10:
            self.rotate_leader()
            self.rotation_counter = 0
        
        # 更新智能体能量和置信度
        for agent in self.agents:
            agent.energy = max(0.1, agent.energy - 0.001)
            agent.confidence = 0.5 + 0.5 * np.random.rand()
    
    def get_flock_state(self) -> Dict[str, Any]:
        """获取群体状态"""
        return {
            'step': self.step,
            'formation': self.formation.name,
            'leader': self.leader.agent_id if self.leader else None,
            'num_agents': len(self.agents),
            'agent_states': [a.get_state() for a in self.agents],
        }
    
    def broadcast(self, message: np.ndarray):
        """广播消息给所有智能体"""
        for agent in self.agents:
            agent.communicate(self.leader, message)
    
    def add_agent(self, agent: MultimodalAgent):
        """添加智能体"""
        self.agents.append(agent)
        self.num_agents += 1
    
    def remove_agent(self, agent_id: str):
        """移除智能体"""
        self.agents = [a for a in self.agents if a.agent_id != agent_id]
        self.num_agents = len(self.agents)
        
        if self.leader and self.leader.agent_id == agent_id:
            self.leader = self.agents[0] if self.agents else None