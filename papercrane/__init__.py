#!/usr/bin/env python3
"""
Papercrane — Thousand Papercrane: 千纸鹤波域语言模型统一框架

端侧扩展化 Agent 泛化设计:
  每只 "纸鹤" 是一个轻量、可折叠、可部署的波域语言模型,
  同时具备 Agent 智能体能力 (记忆/策略/工具/协作)。

架构:
  papercrane/
  ├── config.py            统一配置 (所有超参数)
  ├── wave_embedding.py    波域嵌入 (hash/random/trainable/pretrained)
  ├── adamw.py             统一优化器
  ├── layers.py            WATT | MoE | SSMCell | WaveGRU | ManifoldResidual
  ├── loss.py              CompositeLoss | ContrastiveLoss | compute_ppl
  ├── papercrane.py        Papercrane 核心 (Model + Agent 基类)
  ├── registry.py          PapercraneRegistry 注册/发现中心
  ├── lifecycle.py         LifecycleManager 生命周期管理
  ├── variants.py          VariantFactory 变体工厂
  ├── tools.py             AgentTools 工具系统
  ├── orchestrator.py      CraneOrchestrator 多Agent编排
  ├── deploy.py            EdgeDeployer 端侧部署
  ├── quantize.py          Quantizer 量化压缩
  ├── pcu_bind.py          PCUBinder PCU绑定
  ├── profile.py           Profiler 性能剖析
  ├── scheduler.py         PapercranePoolScheduler 池化调度
  ├── moe_router.py        MoERouter 专家路由
  ├── memory_pool.py       MemoryPool 内存池
  ├── topology.py          TopologyManager PCU拓扑
  ├── morph.py             MorphEngine 形态变换
  ├── distill.py           Distiller 知识蒸馏
  ├── ensemble.py          Ensemble 集成学习
  └──├── evolve.py            Evolver 进化优化
  ├── wave_optimizer.py    WaveAdam/SphereAdam/OrthoAdam/FreqAdam/HybridAdam
  └── intelligence/        智能层
      ├── memory.py        HierarchicalMemory 层次记忆 + 艾宾浩斯遗忘
      ├── cot.py           ChainOfThought 思维链推理
      ├── reflexion.py     ReflexionEngine 反思与自修正
      ├── policy.py        AdaptivePolicy 自适应策略选择
      ├── swarm.py         SwarmIntelligence 群体智能
      ├── hw_bridge.py     CricketBridge 硬件加速桥接
      ├── agent.py         SmartPapercrane 智能纸鹤 (最终形态)
      ├── multimodal_agent.py  MultimodalAgent 多模态智能体
      ├── flock_manager.py     FlockManager 鹤群管理器
      ├── migration_controller.py MigrationController 迁徙控制器
      └── group_memory.py      GroupMemory 群体记忆系统
"""

# --- 核心模块（必需） ---
from .config import PapercraneConfig, CraneVariant, FoldStrategy, AgentCapability
from .wave_embedding import WaveEmbedding
from .adamw import AdamW
from .layers import WATT, MoE, SSMCell, ManifoldResidual, AttnResidual, WaveGRUCell
from .wave_gru import WaveGRU, qsl_spectrum, qsl_freq_energy, lily_encode_q88
from .wide_area_lily import WideAreaWaveGRU
from .loss import CompositeLoss, ContrastiveLoss, compute_ppl
from .papercrane import Papercrane, AgentMemory, InferencePolicy
from .registry import PapercraneRegistry, CraneEntry
from .lifecycle import LifecycleManager, LifecycleState, LifecycleEvent
from .variants import VariantFactory
from .tools import AgentTool, ToolRegistry, DefaultAgentTools
from .orchestrator import CraneOrchestrator
from .deploy import EdgeDeployer, EdgeProfile
from .quantize import Quantizer
from .pcu_bind import PCUBinder, PCUAffinity
from .profile import Profiler, CraneProfile
from .scheduler import PapercranePoolScheduler, PoolTask, PoolAllocation, ScheduleStrategy
from .moe_router import MoERouter, ExpertSpec
from .memory_pool import MemoryPool
from .topology import TopologyManager
from .morph import MorphEngine
from .distill import Distiller
from .ensemble import Ensemble
from .evolve import Evolver
from .qis_compiler import PapercraneQisCompiler, Qis2Builder, QisRuntimeClient, PapercraneQisRunner
from .wave_optimizer import (WaveAdam, SphereAdam, OrthoAdam, FreqAdam, HybridAdam,
                              WaveOptimizerFactory, BaseWaveOptimizer)
from .serialize import save, load, save_npz, load_npz, checkpoint

# --- 智能层核心（必需） ---
from .intelligence import (
    HierarchicalMemory, MemorySlot, EbbinghausDecay,
    ChainOfThought, ThoughtType, ThoughtNode,
    ReflexionEngine, ReflectionEntry,
    AdaptivePolicy, StrategyResult,
    SwarmIntelligence, SwarmAgent, CommMode,
    CricketBridge, CricketInstruction,
    InstFamily, QOPSubclass, WOPSubclass, MOPSubclass, TOPSubclass,
    SmartPapercrane,
)

# --- 智能层扩展模块（容错导入） ---
try:
    from .intelligence import MultimodalAgent, ModalData, ModalityType
except ImportError as e:
    print(f"[papercrane] 导入 MultimodalAgent 等失败: {e}")
    MultimodalAgent = ModalData = ModalityType = None

try:
    from .intelligence import FlockManager, FormationType
except ImportError as e:
    print(f"[papercrane] 导入 FlockManager 等失败: {e}")
    FlockManager = FormationType = None

try:
    from .intelligence import MigrationController, MigrationState
except ImportError as e:
    print(f"[papercrane] 导入 MigrationController 等失败: {e}")
    MigrationController = MigrationState = None

try:
    from .intelligence import GroupMemory
except ImportError as e:
    print(f"[papercrane] 导入 GroupMemory 失败: {e}")
    GroupMemory = None

try:
    from .intelligence import FlockPerfOptimizer
except ImportError as e:
    print(f"[papercrane] 导入 FlockPerfOptimizer 失败: {e}")
    FlockPerfOptimizer = None

try:
    from .intelligence import CrossModalRetriever
except ImportError as e:
    print(f"[papercrane] 导入 CrossModalRetriever 失败: {e}")
    CrossModalRetriever = None

try:
    from .intelligence import DynamicTaskAssigner, Task, TaskModality
except ImportError as e:
    print(f"[papercrane] 导入 DynamicTaskAssigner 等失败: {e}")
    DynamicTaskAssigner = Task = TaskModality = None

__all__ = [
    'PapercraneConfig', 'CraneVariant', 'FoldStrategy', 'AgentCapability',
    'WaveEmbedding', 'AdamW',
    'WATT', 'MoE', 'SSMCell', 'ManifoldResidual', 'AttnResidual', 'WaveGRUCell', 'WaveGRU',
    'qsl_spectrum', 'qsl_freq_energy', 'lily_encode_q88', 'WideAreaWaveGRU',
    'CompositeLoss', 'ContrastiveLoss', 'compute_ppl',
    'Papercrane', 'AgentMemory', 'InferencePolicy',
    'PapercraneRegistry', 'CraneEntry',
    'LifecycleManager', 'LifecycleState', 'LifecycleEvent',
    'VariantFactory',
    'AgentTool', 'ToolRegistry', 'DefaultAgentTools',
    'CraneOrchestrator',
    'EdgeDeployer', 'EdgeProfile',
    'Quantizer',
    'PCUBinder', 'PCUAffinity',
    'Profiler', 'CraneProfile',
    'PapercranePoolScheduler', 'PoolTask', 'PoolAllocation', 'ScheduleStrategy',
    'MoERouter', 'ExpertSpec',
    'MemoryPool',
    'TopologyManager',
    'MorphEngine',
    'Distiller',
    'Ensemble',
    'Evolver',
    'PapercraneQisCompiler', 'Qis2Builder', 'QisRuntimeClient', 'PapercraneQisRunner',
    'WaveAdam', 'SphereAdam', 'OrthoAdam', 'FreqAdam', 'HybridAdam',
    'WaveOptimizerFactory', 'BaseWaveOptimizer',
    'save', 'load', 'save_npz', 'load_npz', 'checkpoint',
    'HierarchicalMemory', 'MemorySlot', 'EbbinghausDecay',
    'ChainOfThought', 'ThoughtType', 'ThoughtNode',
    'ReflexionEngine', 'ReflectionEntry',
    'AdaptivePolicy', 'StrategyResult',
    'SwarmIntelligence', 'SwarmAgent', 'CommMode',
    'CricketBridge', 'CricketInstruction',
    'InstFamily', 'QOPSubclass', 'WOPSubclass', 'MOPSubclass', 'TOPSubclass',
    'SmartPapercrane',
    'MultimodalAgent', 'ModalData', 'ModalityType',
    'FlockManager', 'FormationType',
    'MigrationController', 'MigrationState',
    'GroupMemory',
    'FlockPerfOptimizer',
    'CrossModalRetriever',
    'DynamicTaskAssigner', 'Task', 'TaskModality',
]