#!/usr/bin/env python3
"""
Papercrane Intelligence Layer — 智能层

架构:
  ┌─────────────────────────────────────────────┐
  │         SmartPapercrane                     │
  │  ┌─────┐ ┌─────┐ ┌─────┐ ┌──────┐        │
  │  │Memory│ │CoT  │ │Refl │ │Policy│        │
  │  └──┬──┘ └──┬──┘ └──┬──┘ └──┬───┘        │
  │     └───────┼───────┼───────┘             │
  │         ┌───┴───┐   │                     │
  │         │ Swarm │   │                     │
  │         └───┬───┘   │                     │
  │      ═══════╪═══════╪═══════════          │
  │      Cricket Bridge (HW Accel)            │
  │      ═══════════════════════════          │
  └─────────────────────────────────────────────┘
  
多模态扩展:
  ┌─────────────────────────────────────────────┐
  │         Multimodal Flock System            │
  │  ┌───────────┐  ┌───────────┐            │
  │  │MultiAgent │  │  Flock    │            │
  │  │(Text/Img/Audio)│Manager   │            │
  │  └─────┬─────┘  └─────┬─────┘            │
  │        └───────────────┼──────────────────│
  │                       ▼                  │
  │         ┌─────────────────────┐          │
  │         │ MigrationController │          │
  │         └──────────┬──────────┘          │
  │                    ▼                     │
  │         ┌─────────────────────┐          │
  │         │    GroupMemory      │          │
  │         └─────────────────────┘          │
  └─────────────────────────────────────────────┘
"""

# --- 核心模块（必需） ---
from .memory import HierarchicalMemory, MemorySlot, EbbinghausDecay
from .cot import ChainOfThought, ThoughtType, ThoughtNode
from .reflexion import ReflexionEngine, ReflectionEntry
from .policy import AdaptivePolicy, StrategyResult
from .swarm import SwarmIntelligence, SwarmAgent, CommMode
from .hw_bridge import (CricketBridge, CricketInstruction,
                         InstFamily, QOPSubclass, WOPSubclass,
                         MOPSubclass, TOPSubclass)
from .agent import SmartPapercrane

# --- 扩展模块（容错导入） ---
try:
    from .multimodal_agent import MultimodalAgent, ModalData, ModalityType
except ImportError as e:
    print(f"[papercrane.intelligence] 导入 multimodal_agent 失败: {e}")
    MultimodalAgent = ModalData = ModalityType = None

try:
    from .flock_manager import FlockManager, FormationType
except ImportError as e:
    print(f"[papercrane.intelligence] 导入 flock_manager 失败: {e}")
    FlockManager = FormationType = None

try:
    from .migration_controller import MigrationController, MigrationState
except ImportError as e:
    print(f"[papercrane.intelligence] 导入 migration_controller 失败: {e}")
    MigrationController = MigrationState = None

try:
    from .group_memory import GroupMemory
except ImportError as e:
    print(f"[papercrane.intelligence] 导入 group_memory 失败: {e}")
    GroupMemory = None

try:
    from .perf_optimizer import FlockPerfOptimizer
except ImportError as e:
    print(f"[papercrane.intelligence] 导入 perf_optimizer 失败: {e}")
    FlockPerfOptimizer = None

try:
    from .cross_modal_retrieval import CrossModalRetriever
except ImportError as e:
    print(f"[papercrane.intelligence] 导入 cross_modal_retrieval 失败: {e}")
    CrossModalRetriever = None

try:
    from .task_assignment import DynamicTaskAssigner, Task, TaskModality
except ImportError as e:
    print(f"[papercrane.intelligence] 导入 task_assignment 失败: {e}")
    DynamicTaskAssigner = Task = TaskModality = None

__all__ = [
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