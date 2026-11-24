"""
Phase 4: CPBL (Cognitive Planning & Behavior Learning) 量子调度器

CPBL 负责:
  - 认知任务规划: 分解复杂任务，分配专家资源
  - 行为学习优化: 基于反馈调整路由策略
  - 量子资源调度: 管理 QSQL/QTX/QVC 资源分配
  - 元认知监控: 系统级自我优化

与三层认知路由集成:
  - 接收 L3 元认知层的策略调整建议
  - 调度 L1/L2 层的专家计算资源
  - 通过量子通信实现跨节点协同
"""

import math
import torch
import time
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple, Any
from enum import Enum

from wave_domain.core.wave_tensor import ComplexWaveTensor


class TaskPriority(Enum):
    """任务优先级"""
    CRITICAL = 0
    HIGH = 1
    MEDIUM = 2
    LOW = 3


class TaskStatus(Enum):
    """任务状态"""
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


@dataclass
class CognitiveTask:
    """认知任务"""
    task_id: str
    description: str
    priority: TaskPriority
    input_wave: Optional[ComplexWaveTensor] = None
    target_layer: int = 1          # 目标认知层
    required_experts: List[str] = field(default_factory=list)
    time_budget_ms: float = 100.0
    status: TaskStatus = TaskStatus.PENDING
    result: Optional[Dict] = None
    start_time: Optional[float] = None
    end_time: Optional[float] = None


@dataclass
class ResourceAllocation:
    """资源分配"""
    qsql_capacity: float = 1.0     # QSQL 存储容量利用率
    qtx_bandwidth: float = 1.0     # QTX 传输带宽利用率
    qvc_branches: int = 0          # QVC 分支数
    compute_units: int = 0         # 计算单元分配
    memory_units: int = 0          # 内存单元分配


@dataclass
class CPBLConfig:
    """CPBL 配置"""
    max_tasks: int = 64             # 最大任务数
    n_cognitive_layers: int = 3     # 认知层数
    learning_rate: float = 0.01     # 学习率
    enable_quantum_schedule: bool = True  # 量子调度开关
    meta_reflection_interval: int = 10    # 元反思间隔 (任务数)
    optimization_target: str = "latency"  # latency | accuracy | resource


@dataclass
class LearningState:
    """学习状态"""
    total_tasks: int = 0
    successful_tasks: int = 0
    layer_routing_history: List[Dict] = field(default_factory=list)
    expert_performance: Dict[str, float] = field(default_factory=dict)
    quantum_resource_usage: Dict[str, float] = field(default_factory=dict)


class CPBLScheduler:
    """
    CPBL 认知规划与行为学习调度器
    
    核心功能:
    1. 任务队列管理: 优先级调度、资源分配
    2. 行为学习: 基于历史数据优化路由策略
    3. 量子资源调度: 管理量子通信资源
    4. 元认知反思: 系统级自我优化
    """
    
    def __init__(self, config: Optional[CPBLConfig] = None):
        self.config = config or CPBLConfig()
        self.task_queue: List[CognitiveTask] = []
        self.completed_tasks: List[CognitiveTask] = []
        self.learning_state = LearningState()
        
        # 策略网络 (用于学习优化)
        self.policy_net = torch.nn.Sequential(
            torch.nn.Linear(128, 64),
            torch.nn.ReLU(),
            torch.nn.Linear(64, 32),
            torch.nn.ReLU(),
            torch.nn.Linear(32, 3)  # 输出三层权重
        )
        
        # 价值网络 (评估任务难度)
        self.value_net = torch.nn.Sequential(
            torch.nn.Linear(64, 32),
            torch.nn.ReLU(),
            torch.nn.Linear(32, 1),
            torch.nn.Sigmoid()
        )
        
        # 资源监控
        self.resource_allocation = ResourceAllocation()
        
        # 量子组件
        self.quantum_components = {}
        if self.config.enable_quantum_schedule:
            self._init_quantum_components()
    
    def _init_quantum_components(self):
        """初始化量子组件"""
        try:
            from papercrane.three_layer_cognitive_router import ThreeLayerCognitiveRouter
            self.quantum_components['three_layer_router'] = ThreeLayerCognitiveRouter()
        except ImportError:
            pass
        
        try:
            from papercrane.physics_domain_moe import PhysicsDomainMoERouter
            self.quantum_components['physics_moe'] = PhysicsDomainMoERouter()
        except ImportError:
            pass
    
    def submit_task(self, task: CognitiveTask) -> str:
        """
        提交认知任务
        
        Args:
            task: 认知任务对象
            
        Returns:
            task_id
        """
        self.task_queue.append(task)
        # 按优先级排序
        self.task_queue.sort(key=lambda t: t.priority.value)
        
        return task.task_id
    
    def schedule_next(self) -> Optional[CognitiveTask]:
        """
        调度下一个任务
        
        Returns:
            下一个要执行的任务，或 None
        """
        if not self.task_queue:
            return None
        
        # 检查资源可用性
        if not self._check_resources():
            return None
        
        task = self.task_queue.pop(0)
        task.status = TaskStatus.RUNNING
        task.start_time = time.time()
        
        # 分配资源
        self._allocate_resources(task)
        
        return task
    
    def complete_task(self, task_id: str, result: Dict, success: bool = True):
        """
        完成任务
        
        Args:
            task_id: 任务 ID
            result: 执行结果
            success: 是否成功
        """
        # 查找任务
        task = None
        for t in self.task_queue + self.completed_tasks:
            if t.task_id == task_id:
                task = t
                break
        
        if task is None:
            return
        
        task.status = TaskStatus.COMPLETED if success else TaskStatus.FAILED
        task.result = result
        task.end_time = time.time()
        
        # 更新学习状态
        self.learning_state.total_tasks += 1
        if success:
            self.learning_state.successful_tasks += 1
        
        # 更新专家性能
        self._update_expert_performance(task, result, success)
        
        # 释放资源
        self._release_resources(task)
        
        # 记录路由历史
        self.learning_state.layer_routing_history.append({
            'task_id': task_id,
            'target_layer': task.target_layer,
            'success': success,
            'duration_ms': (task.end_time - task.start_time) * 1000 if task.end_time and task.start_time else 0
        })
        
        # 触发元反思
        if self.learning_state.total_tasks % self.config.meta_reflection_interval == 0:
            self._meta_reflection()
    
    def get_routing_recommendation(self, task_features: torch.Tensor) -> Dict:
        """
        获取路由建议
        
        Args:
            task_features: 任务特征向量
            
        Returns:
            路由建议 (目标层、专家选择等)
        """
        # 补齐特征维度
        if task_features.shape[0] < 128:
            task_features = torch.cat([
                task_features, 
                torch.zeros(128 - task_features.shape[0])
            ])
        elif task_features.shape[0] > 128:
            task_features = task_features[:128]
        
        # 策略网络输出
        layer_weights = self.policy_net(task_features)
        
        # 价值网络评估难度
        if task_features.shape[0] >= 64:
            difficulty = self.value_net(task_features[:64]).item()
        else:
            difficulty = 0.5
        
        # 推荐层
        recommended_layer = torch.argmax(layer_weights).item()
        
        # 根据难度调整
        if difficulty > 0.7:
            recommended_layer = max(recommended_layer, 1)
        
        return {
            'recommended_layer': recommended_layer,
            'layer_weights': layer_weights.tolist(),
            'estimated_difficulty': difficulty,
            'confidence': layer_weights[recommended_layer].item(),
        }
    
    def _check_resources(self) -> bool:
        """检查资源是否可用"""
        return (self.resource_allocation.qsql_capacity < 0.9 and
                self.resource_allocation.qtx_bandwidth < 0.9)
    
    def _allocate_resources(self, task: CognitiveTask):
        """分配资源给任务"""
        # 根据任务优先级分配
        priority_factor = 1.0 - task.priority.value * 0.2
        
        self.resource_allocation.qsql_capacity += 0.05 * priority_factor
        self.resource_allocation.qtx_bandwidth += 0.03 * priority_factor
        self.resource_allocation.compute_units += 1
        self.resource_allocation.memory_units += 1
    
    def _release_resources(self, task: CognitiveTask):
        """释放任务占用的资源"""
        self.resource_allocation.qsql_capacity = max(0, self.resource_allocation.qsql_capacity - 0.05)
        self.resource_allocation.qtx_bandwidth = max(0, self.resource_allocation.qtx_bandwidth - 0.03)
        self.resource_allocation.compute_units = max(0, self.resource_allocation.compute_units - 1)
        self.resource_allocation.memory_units = max(0, self.resource_allocation.memory_units - 1)
    
    def _update_expert_performance(self, task: CognitiveTask, 
                                   result: Dict, success: bool):
        """更新专家性能记录"""
        if task.required_experts:
            for expert in task.required_experts:
                if expert not in self.learning_state.expert_performance:
                    self.learning_state.expert_performance[expert] = 0.5
                
                # 移动平均更新
                current = self.learning_state.expert_performance[expert]
                alpha = self.config.learning_rate
                self.learning_state.expert_performance[expert] = (
                    (1 - alpha) * current + alpha * (1.0 if success else 0.0)
                )
    
    def _meta_reflection(self):
        """元认知反思"""
        if not self.learning_state.layer_routing_history:
            return
        
        history = self.learning_state.layer_routing_history[-self.config.meta_reflection_interval:]
        
        # 分析各层成功率
        layer_success = {0: [], 1: [], 2: []}
        for record in history:
            layer = record['target_layer']
            if layer in layer_success:
                layer_success[layer].append(1 if record['success'] else 0)
        
        # 计算最优层
        best_layer = 1  # 默认 L2
        best_rate = 0
        for layer, results in layer_success.items():
            if results:
                rate = sum(results) / len(results)
                if rate > best_rate:
                    best_rate = rate
                    best_layer = layer
        
        # 调整策略网络
        self._adjust_policy_network(best_layer)
    
    def _adjust_policy_network(self, best_layer: int):
        """调整策略网络偏向最优层"""
        # 简单调整: 对策略网络最后一层加权
        with torch.no_grad():
            last_layer = self.policy_net[-1]
            weights = last_layer.weight.data.clone()
            
            # 增强最优层对应的权重
            weights[best_layer] *= (1 + self.config.learning_rate)
            
            last_layer.weight.data = weights
    
    def get_system_status(self) -> Dict:
        """获取系统状态"""
        return {
            'pending_tasks': len(self.task_queue),
            'completed_tasks': len(self.completed_tasks),
            'success_rate': (
                self.learning_state.successful_tasks / 
                max(1, self.learning_state.total_tasks)
            ),
            'resource_usage': {
                'qsql_capacity': self.resource_allocation.qsql_capacity,
                'qtx_bandwidth': self.resource_allocation.qtx_bandwidth,
                'compute_units': self.resource_allocation.compute_units,
                'memory_units': self.resource_allocation.memory_units,
            },
            'expert_performance': self.learning_state.expert_performance,
        }


def create_cpbl_scheduler(config: Optional[CPBLConfig] = None) -> CPBLScheduler:
    """工厂函数: 创建 CPBL 调度器"""
    return CPBLScheduler(config)
