#!/usr/bin/env python3
"""
MigrationController — 迁徙控制器

控制鹤群的散落和聚合行为，管理迁徙路径。
"""

import numpy as np
from typing import Dict, List, Tuple, Optional, Any
from enum import IntEnum
from .flock_manager import FlockManager, FormationType


class MigrationState(IntEnum):
    """迁徙状态"""
    RESTING = 0       # 休息
    GATHERING = 1     # 聚合中
    MIGRATING = 2     # 迁徙中
    SCATTERING = 3    # 散落中
    ARRIVED = 4       # 到达目的地


class MigrationController:
    """
    迁徙控制器
    
    管理鹤群的迁徙行为，包括：
    - 散落和聚合控制
    - 迁徙路径规划
    - 动态密度调节
    """
    
    def __init__(self, flock: FlockManager):
        self.flock = flock
        self.state = MigrationState.RESTING
        self.destination = np.random.randn(flock.dim)
        self.destination /= np.linalg.norm(self.destination)
        self.path: List[np.ndarray] = []
        self.speed = 0.05
        self.density = 1.0  # 1.0 = 紧密, 0.0 = 散落
        
        # 迁徙参数
        self.scatter_radius = 5.0
        self.gather_threshold = 0.1
        self.arrive_threshold = 0.05
    
    def set_destination(self, destination: np.ndarray):
        """设置目的地"""
        self.destination = destination / (np.linalg.norm(destination) + 1e-10)
        self.path = self._plan_path(destination)
        self.state = MigrationState.GATHERING
    
    def _plan_path(self, destination: np.ndarray) -> List[np.ndarray]:
        """规划迁徙路径"""
        start = self.flock.leader.position if self.flock.leader else np.zeros(self.flock.dim)
        path = []
        
        # 简单的直线路径，添加一些中间点
        n_steps = 20
        for i in range(n_steps + 1):
            t = i / n_steps
            point = (1 - t) * start + t * destination
            point += np.random.randn(self.flock.dim) * 0.05  # 添加噪声
            point /= np.linalg.norm(point) + 1e-10
            path.append(point)
        
        return path
    
    def scatter(self, radius: float = None):
        """散开群体"""
        if radius is not None:
            self.scatter_radius = radius
        
        self.state = MigrationState.SCATTERING
        self.flock.set_formation(FormationType.SCATTERED)
        self.density = 0.3
        
        # 设置随机目标
        for agent in self.flock.agents:
            noise = np.random.randn(self.flock.dim) * self.scatter_radius
            target = agent.position + noise
            target /= np.linalg.norm(target) + 1e-10
            agent.update_position(target)
    
    def gather(self):
        """聚合群体"""
        self.state = MigrationState.GATHERING
        self.flock.set_formation(FormationType.V_FORMATION)
        self.density = 1.0
    
    def migrate(self):
        """开始迁徙"""
        if not self.path:
            self.path = self._plan_path(self.destination)
        
        self.state = MigrationState.MIGRATING
        self.flock.set_formation(FormationType.V_FORMATION)
    
    def update(self):
        """更新迁徙状态"""
        if self.state == MigrationState.RESTING:
            return
        
        elif self.state == MigrationState.GATHERING:
            self._update_gathering()
        
        elif self.state == MigrationState.MIGRATING:
            self._update_migrating()
        
        elif self.state == MigrationState.SCATTERING:
            # 散落时保持松散状态
            self.density = min(1.0, self.density + 0.01)
            if self.density >= 0.9:
                self.state = MigrationState.RESTING
        
        elif self.state == MigrationState.ARRIVED:
            self.flock.set_formation(FormationType.V_FORMATION)
    
    def _update_gathering(self):
        """更新聚合状态"""
        # 检查是否聚合完成
        positions = np.array([a.position for a in self.flock.agents])
        center = np.mean(positions, axis=0)
        distances = np.linalg.norm(positions - center, axis=1)
        avg_distance = np.mean(distances)
        
        if avg_distance < self.gather_threshold:
            print("Gathering complete, starting migration")
            self.migrate()
    
    def _update_migrating(self):
        """更新迁徙状态"""
        if not self.path:
            self.state = MigrationState.ARRIVED
            print("Migration complete!")
            return
        
        # 获取下一个路径点
        target = self.path.pop(0)
        
        # 更新群体目标
        self.flock.update(target)
        
        # 检查是否到达目的地
        if self.flock.leader:
            distance = np.linalg.norm(self.flock.leader.position - self.destination)
            if distance < self.arrive_threshold:
                self.state = MigrationState.ARRIVED
                print("Arrived at destination!")
    
    def set_density(self, density: float):
        """设置群体密度"""
        self.density = max(0.1, min(1.0, density))
        
        if self.density > 0.7:
            self.flock.set_formation(FormationType.V_FORMATION)
        elif self.density > 0.4:
            self.flock.set_formation(FormationType.ECHELON)
        else:
            self.flock.set_formation(FormationType.SCATTERED)
    
    def get_migration_state(self) -> Dict[str, Any]:
        """获取迁徙状态"""
        return {
            'state': self.state.name,
            'destination': self.destination,
            'path_length': len(self.path),
            'density': self.density,
            'speed': self.speed,
        }
    
    def reset(self):
        """重置迁徙状态"""
        self.state = MigrationState.RESTING
        self.path = []
        self.density = 1.0