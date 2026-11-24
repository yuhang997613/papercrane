#!/usr/bin/env python3
"""
DynamicTaskAssigner — 动态任务分配系统

根据智能体能力和任务需求动态分配任务，支持多模态任务、负载均衡和优先级调度。

分配策略:
  1. 优先匹配模态能力 — 智能体在对应模态上的得分越高越优先
  2. 考虑当前负载 — 负载越轻的智能体越优先
  3. 考虑任务优先级 — 高优先级任务优先分配给最优智能体
  4. 负载均衡 — 综合评分确保任务均匀分布
"""

import numpy as np
from typing import Dict, List, Optional, Any
from enum import IntEnum
from dataclasses import dataclass, field
import time
import uuid


class TaskModality(IntEnum):
    """任务模态类型"""
    TEXT = 0
    IMAGE = 1
    AUDIO = 2
    MULTIMODAL = 3


@dataclass
class Task:
    """任务数据结构"""
    task_id: str
    modality: TaskModality
    priority: int  # 0=最高优先级
    data: Any = None
    assigned_to: Optional[str] = None
    status: str = "pending"  # pending / assigned / completed / failed
    result: Any = None
    created_at: float = field(default_factory=time.time)
    assigned_at: Optional[float] = None
    completed_at: Optional[float] = None


@dataclass
class AssignmentRecord:
    """分配记录"""
    task_id: str
    agent_id: str
    timestamp: float
    score: float


class DynamicTaskAssigner:
    """
    动态任务分配器

    根据智能体能力、当前负载和任务优先级动态分配任务。
    """

    def __init__(self, flock_manager=None):
        self.flock = flock_manager
        self.tasks: Dict[str, Task] = {}
        self.agent_capabilities: Dict[str, Dict[TaskModality, float]] = {}
        self.assignment_history: List[AssignmentRecord] = []
        self._agent_loads: Dict[str, int] = {}  # agent_id -> 当前任务数

    def register_capability(self, agent_id: str, modality: TaskModality, score: float):
        """
        注册智能体能力

        Args:
            agent_id: 智能体ID
            modality: 模态类型
            score: 能力得分 (0.0 ~ 1.0)
        """
        if agent_id not in self.agent_capabilities:
            self.agent_capabilities[agent_id] = {}
            self._agent_loads[agent_id] = 0
        self.agent_capabilities[agent_id][modality] = np.clip(score, 0.0, 1.0)

    def add_task(self, task: Task) -> str:
        """
        添加任务

        Args:
            task: 任务对象

        Returns:
            任务ID
        """
        if not task.task_id:
            task.task_id = str(uuid.uuid4())[:8]
        self.tasks[task.task_id] = task
        return task.task_id

    def _compute_agent_score(self, agent_id: str, task: Task) -> float:
        """
        计算智能体对特定任务的综合得分

        综合评分 = 模态能力 * 能力权重 + 负载因子 * 负载权重

        模态能力: 智能体在该任务模态上的得分
        负载因子: 当前负载越低得分越高

        对于 MULTIMODAL 任务，取所有模态得分的加权平均。
        """
        capabilities = self.agent_capabilities.get(agent_id, {})
        if not capabilities:
            return 0.0

        # 模态能力得分
        if task.modality == TaskModality.MULTIMODAL:
            # 多模态任务：取所有已注册模态得分的加权平均
            scores = list(capabilities.values())
            modality_score = float(np.mean(scores)) if scores else 0.0
        else:
            modality_score = capabilities.get(task.modality, 0.0)

        # 负载因子: 负载越低得分越高
        current_load = self._agent_loads.get(agent_id, 0)
        max_load = max(self._agent_loads.values()) if self._agent_loads else 1
        max_load = max(max_load, 1)
        load_factor = 1.0 - (current_load / (max_load + 1))

        # 综合评分: 能力权重 0.7, 负载权重 0.3
        capability_weight = 0.7
        load_weight = 0.3
        score = capability_weight * modality_score + load_weight * load_factor

        return score

    def assign(self, task_id: str) -> str:
        """
        分配任务给最合适的智能体

        Args:
            task_id: 任务ID

        Returns:
            被分配的智能体ID

        Raises:
            ValueError: 任务不存在或无可用智能体
        """
        task = self.tasks.get(task_id)
        if task is None:
            raise ValueError(f"任务不存在: {task_id}")

        if not self.agent_capabilities:
            raise ValueError("无可用智能体，请先注册智能体能力")

        # 计算每个智能体的综合得分
        scores = {}
        for agent_id in self.agent_capabilities:
            scores[agent_id] = self._compute_agent_score(agent_id, task)

        # 选择得分最高的智能体
        best_agent = max(scores, key=scores.get)
        best_score = scores[best_agent]

        # 更新任务状态
        task.assigned_to = best_agent
        task.status = "assigned"
        task.assigned_at = time.time()

        # 更新负载
        self._agent_loads[best_agent] = self._agent_loads.get(best_agent, 0) + 1

        # 记录分配历史
        self.assignment_history.append(AssignmentRecord(
            task_id=task_id,
            agent_id=best_agent,
            timestamp=time.time(),
            score=best_score,
        ))

        return best_agent

    def assign_all(self) -> Dict[str, str]:
        """
        分配所有待处理任务

        按优先级排序（优先级数值越小越优先），依次分配。

        Returns:
            分配结果字典 {task_id: agent_id}
        """
        # 筛选待处理任务
        pending_tasks = [
            t for t in self.tasks.values()
            if t.status == "pending"
        ]

        # 按优先级排序（数值越小优先级越高）
        pending_tasks.sort(key=lambda t: t.priority)

        assignments = {}
        for task in pending_tasks:
            try:
                agent_id = self.assign(task.task_id)
                assignments[task.task_id] = agent_id
            except ValueError:
                continue

        return assignments

    def complete_task(self, task_id: str, result: Any = None):
        """
        完成任务

        Args:
            task_id: 任务ID
            result: 任务结果

        Raises:
            ValueError: 任务不存在
        """
        task = self.tasks.get(task_id)
        if task is None:
            raise ValueError(f"任务不存在: {task_id}")

        task.status = "completed"
        task.result = result
        task.completed_at = time.time()

        # 减少负载
        if task.assigned_to and task.assigned_to in self._agent_loads:
            self._agent_loads[task.assigned_to] = max(
                0, self._agent_loads[task.assigned_to] - 1
            )

    def fail_task(self, task_id: str):
        """
        标记任务为失败

        Args:
            task_id: 任务ID

        Raises:
            ValueError: 任务不存在
        """
        task = self.tasks.get(task_id)
        if task is None:
            raise ValueError(f"任务不存在: {task_id}")

        task.status = "failed"

        # 减少负载
        if task.assigned_to and task.assigned_to in self._agent_loads:
            self._agent_loads[task.assigned_to] = max(
                0, self._agent_loads[task.assigned_to] - 1
            )

    def get_load_balance(self) -> Dict[str, Any]:
        """
        获取负载均衡状态

        Returns:
            包含各智能体负载信息和均衡指标的字典
        """
        if not self._agent_loads:
            return {
                "agents": {},
                "total_load": 0,
                "avg_load": 0.0,
                "max_load": 0,
                "min_load": 0,
                "std_load": 0.0,
                "balance_score": 1.0,
            }

        loads = np.array(list(self._agent_loads.values()), dtype=np.float64)
        total_load = int(np.sum(loads))
        avg_load = float(np.mean(loads))
        max_load = int(np.max(loads))
        min_load = int(np.min(loads))
        std_load = float(np.std(loads))

        # 均衡得分: 标准差越小越均衡，归一化到 [0, 1]
        # 当所有负载相同时 std=0，balance_score=1.0
        balance_score = 1.0 / (1.0 + std_load)

        return {
            "agents": dict(self._agent_loads),
            "total_load": total_load,
            "avg_load": avg_load,
            "max_load": max_load,
            "min_load": min_load,
            "std_load": std_load,
            "balance_score": balance_score,
        }

    def reassign_failed(self) -> Dict[str, str]:
        """
        重新分配失败任务

        将所有失败任务重置为待处理状态并重新分配。

        Returns:
            重新分配结果字典 {task_id: agent_id}
        """
        failed_tasks = [
            t for t in self.tasks.values()
            if t.status == "failed"
        ]

        # 重置失败任务状态
        for task in failed_tasks:
            task.status = "pending"
            task.assigned_to = None
            task.assigned_at = None

        # 重新分配
        assignments = {}
        for task in failed_tasks:
            try:
                agent_id = self.assign(task.task_id)
                assignments[task.task_id] = agent_id
            except ValueError:
                continue

        return assignments

    def get_agent_tasks(self, agent_id: str) -> List[Task]:
        """
        获取智能体的所有活跃任务

        Args:
            agent_id: 智能体ID

        Returns:
            该智能体当前被分配的任务列表
        """
        return [
            t for t in self.tasks.values()
            if t.assigned_to == agent_id and t.status == "assigned"
        ]

    def get_task_status(self, task_id: str) -> Optional[Dict[str, Any]]:
        """
        获取任务状态详情

        Args:
            task_id: 任务ID

        Returns:
            任务状态字典
        """
        task = self.tasks.get(task_id)
        if task is None:
            return None

        return {
            "task_id": task.task_id,
            "modality": task.modality.name,
            "priority": task.priority,
            "status": task.status,
            "assigned_to": task.assigned_to,
            "created_at": task.created_at,
            "assigned_at": task.assigned_at,
            "completed_at": task.completed_at,
        }

    def get_statistics(self) -> Dict[str, Any]:
        """
        获取分配统计信息

        Returns:
            统计信息字典
        """
        status_counts = {"pending": 0, "assigned": 0, "completed": 0, "failed": 0}
        for task in self.tasks.values():
            if task.status in status_counts:
                status_counts[task.status] += 1

        modality_counts = {}
        for task in self.tasks.values():
            name = task.modality.name
            modality_counts[name] = modality_counts.get(name, 0) + 1

        return {
            "total_tasks": len(self.tasks),
            "status_counts": status_counts,
            "modality_counts": modality_counts,
            "total_agents": len(self.agent_capabilities),
            "total_assignments": len(self.assignment_history),
            "load_balance": self.get_load_balance(),
        }
