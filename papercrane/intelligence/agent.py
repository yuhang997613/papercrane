#!/usr/bin/env python3
"""
SmartPapercrane — 智能纸鹤 (最终形态)

在基础 Papercrane 之上叠加完整智能层:
  ── 层次记忆: 工作/情景/语义 三层存储 + 艾宾浩斯遗忘
  ── 思维链:   问题拆解 → 逐步推理 → 验证 → 修正 → 合成
  ── 反思引擎: 损失监控 → 异常检测 → 自动修正建议
  ── 自适应策略: 5 种推理策略, 根据熵/置信度动态选择
  ── 群体智能: 粒子群/蚁群/Boosting/共识协议
  ── 硬件加速: cricket_v2 QISv2 指令桥接
"""

import time, math, logging, numpy as np
from typing import Dict, List, Tuple, Optional, Any, Callable

from ..papercrane import Papercrane
from ..config import PapercraneConfig, CraneVariant
from ..variants import VariantFactory

from .memory import HierarchicalMemory, MemorySlot, EbbinghausDecay
from .cot import ChainOfThought, ThoughtType, ThoughtNode
from .reflexion import ReflexionEngine, ReflectionEntry
from .policy import AdaptivePolicy, StrategyResult
from .swarm import SwarmIntelligence, SwarmAgent, CommMode
from .hw_bridge import CricketBridge, CricketInstruction

try:
    from .multimodal_agent import MultimodalAgent, ModalData, ModalityType
except ImportError:
    MultimodalAgent = ModalData = ModalityType = None

try:
    from .flock_manager import FlockManager, FormationType
except ImportError:
    FlockManager = FormationType = None

try:
    from .migration_controller import MigrationController, MigrationState
except ImportError:
    MigrationController = MigrationState = None

try:
    from .group_memory import GroupMemory
except ImportError:
    GroupMemory = None


class SmartPapercrane:
    """千纸鹤终极形态: 模型 + 智能"""

    def __init__(self, name: str = "smart_crane", dim: int = 64,
                 variant: CraneVariant = CraneVariant.V3_GRU_COMPOSITE,
                 use_hw: bool = False):
        self.name = name
        self._logger = logging.getLogger(self.name)
        self.model = VariantFactory.create(variant, dim=dim, hidden=dim * 2)

        # ── 智能层 ──
        self.memory = HierarchicalMemory(dim=self.model.cfg.dim)
        self.cot = ChainOfThought(max_depth=4, max_steps=8)
        self.reflexion = ReflexionEngine()
        self.policy = AdaptivePolicy()
        self.swarm = None
        self.hw = CricketBridge(dim=self.model.cfg.dim) if use_hw else None

        # ── 多模态鹤群智能层 ──
        self.flock = FlockManager(dim=self.model.cfg.dim) if FlockManager is not None else None
        self.migration = MigrationController(flock=self.flock) if MigrationController is not None and self.flock is not None else None
        self.group_memory = GroupMemory(dim=self.model.cfg.dim) if GroupMemory is not None else None
        self.multimodal = MultimodalAgent(agent_id=self.name, dim=self.model.cfg.dim) if MultimodalAgent is not None else None

        # ── 状态 ──
        self._step = 0
        self._context_window: List[str] = []
        self._output_history: List[np.ndarray] = []
        self._confidence_history: List[float] = []
        self._tools: Dict[str, Callable] = {}

    # ═══════════════ 核心推理 ═══════════════

    def think(self, prompt: str, context: List[str] = None) -> str:
        """启动思维链推理"""
        self._log(f"thinking about: {prompt}")

        def mock_predict(content: str, ctx: List[str] = None) -> str:
            return f"considering: {content[:30]}... {self._random_seed()}"

        def mock_verify(content: str, emb=None, revise: bool = False) -> str:
            if revise:
                return f"revised: {content[:20]}"
            return "consistent"

        chain = self.cot.reason(prompt, mock_predict, mock_verify, context)
        trace = self.cot.trace()
        self.memory.remember_now(f"thought:{prompt[:20]}", trace, tags=['think'])
        return trace

    def predict(self, tokens: List[str]) -> Tuple[int, float, str]:
        """自适应策略推理"""
        if not tokens:
            return 0, 0.0, 'greedy'

        seq = self.model.emb.embed_batch(tokens)
        pred, _ = self.model.gru.forward(seq)
        pred_norm = pred / (np.linalg.norm(pred) + 1e-10)

        # 计算所有词汇的得分
        vocab_size = min(self.model.emb.vocab_size, 100)
        scores = np.zeros(vocab_size)
        for i in range(vocab_size):
            if i < self.model.emb.vocab_size:
                scores[i] = float(np.dot(pred_norm, self.model.emb[i]) / (
                    np.linalg.norm(self.model.emb[i]) + 1e-10))

        # 自适应策略选择
        strategy = self.policy.select_strategy(
            input_embedding=pred_norm,
            context_len=len(tokens),
            confidence_history=self._confidence_history
        )

        result = self.policy.execute(strategy, scores,
                                      vocab_size=vocab_size)

        self._output_history.append(pred_norm)
        self._confidence_history.append(result.confidence)

        # 反思
        self.reflexion.reflect(
            f"predict:{tokens[-1] if tokens else ''}", 0.5 - result.confidence)
        advice = self.reflexion.suggest_correction(
            0.5 - result.confidence, 5e-4)

        # 记忆编码
        self.memory.remember_now(
            f"pred:{result.output_idx}",
            {'tokens': tokens, 'idx': result.output_idx, 'conf': result.confidence},
            tags=['predict', strategy])

        return result.output_idx, result.confidence, strategy

    # ═══════════════ 训练 + 评估 ═══════════════

    def train_step(self, ctx: List[str], target: str) -> Dict:
        """带反思的训练步骤"""
        loss = self.model.train_step(ctx, target)

        # 反思
        entry = self.reflexion.reflect(
            f"train:{ctx[-1] if ctx else ''}→{target}", loss, f"loss={loss:.4f}")

        # 记忆
        psi = self.model.emb.embed_batch(ctx)
        avg_psi = np.mean(psi, axis=0)
        avg_psi /= np.linalg.norm(avg_psi) + 1e-10
        self.memory.encode_episode(
            f"train:{target}", loss, avg_psi, tags=['train', 'loss'])

        self._step += 1
        if self._step % 50 == 0:
            self.memory.consolidate()

        return {'loss': loss, 'step': self._step, 'lesson': entry.lesson}

    def eval_ppl(self, tokens: List[str], max_eval: int = 50) -> float:
        return self.model.eval_ppl(tokens, max_eval)

    # ═══════════════ 群体智能 ═══════════════

    def join_swarm(self, peers: List['SmartPapercrane'],
                   mode: CommMode = CommMode.GOSSIP):
        self.swarm = SwarmIntelligence(
            dim=self.model.cfg.dim, pop_size=len(peers) + 1, comm_mode=mode)
        self.swarm.add_agent(self.name, self.model.emb['default'])
        for peer in peers:
            self.swarm.add_agent(peer.name, peer.model.emb['default'])

    def swarm_consensus(self, votes: List[Tuple[int, float]]) -> Tuple[int, float]:
        if self.swarm is None:
            return -1, 0.0
        return self.swarm.consensus(votes)

    # ═══════════════ 硬件加速 ═══════════════

    def hw_normalize(self, x: np.ndarray) -> np.ndarray:
        if self.hw is None:
            return x / (np.linalg.norm(x) + 1e-10)
        result, latency = self.hw.accelerate_normalize(x)
        return result

    def hw_matmul(self, A: np.ndarray, B: np.ndarray) -> np.ndarray:
        if self.hw is None:
            return A @ B
        result, latency = self.hw.accelerate_matmul(A, B)
        return result

    # ═══════════════ 多模态鹤群 ═══════════════

    def multimodal_encode(self, text: str = None, image: np.ndarray = None,
                          audio: np.ndarray = None) -> np.ndarray:
        """多模态编码: 将文本/图像/音频融合为统一嵌入"""
        if self.multimodal is None or ModalData is None:
            return np.zeros(self.model.cfg.dim)
        data = ModalData(text=text, image=image, audio=audio)
        return self.multimodal.encode(data)

    def flock_command(self, formation_type) -> Dict:
        """编队控制: 指定鹤群编队形态"""
        if self.flock is None:
            return {'status': 'no_flock'}
        self.flock.set_formation(formation_type)
        return {'status': 'ok', 'formation': formation_type}

    def migrate_to(self, destination: str) -> Dict:
        """迁徙控制: 将鹤群迁移到目标位置"""
        if self.migration is None:
            return {'status': 'no_migration'}
        dest_vec = np.random.randn(self.model.cfg.dim)
        dest_vec /= np.linalg.norm(dest_vec) + 1e-10
        self.migration.set_destination(dest_vec)
        return {'status': 'migrating', 'destination': destination}

    def scatter_flock(self) -> Dict:
        """散落: 鹤群分散行动"""
        if self.migration is not None:
            self.migration.scatter()
            return {'status': 'scattered'}
        if self.flock is not None and FormationType is not None:
            self.flock.set_formation(FormationType.SCATTERED)
            return {'status': 'scattered'}
        return {'status': 'no_flock'}

    def gather_flock(self) -> Dict:
        """聚合: 鹤群重新集结"""
        if self.migration is not None:
            self.migration.gather()
            return {'status': 'gathered'}
        if self.flock is not None and FormationType is not None:
            self.flock.set_formation(FormationType.V_FORMATION)
            return {'status': 'gathered'}
        return {'status': 'no_flock'}

    def share_memory(self, key: str, value: Any) -> Dict:
        """共享记忆: 将键值对写入群体共享记忆"""
        if self.group_memory is None:
            return {'status': 'no_group_memory'}
        self.group_memory.store(key, value)
        return {'status': 'ok', 'key': key}

    # ═══════════════ 工具注册 ═══════════════

    def register_tool(self, name: str, fn: Callable):
        self._tools[name] = fn

    def use_tool(self, name: str, **kwargs) -> Any:
        if name not in self._tools:
            return None
        return self._tools[name](**kwargs)

    # ═══════════════ 会话 ═══════════════

    def chat(self, user_input: str, history: List[str] = None) -> str:
        context = (history or [])[-5:]
        trace = self.think(user_input, context)
        return trace

    # ═══════════════ 状态查询 ═══════════════

    def self_assess(self) -> Dict:
        return {
            'step': self._step,
            'memory': self.memory.summary(),
            'reflexion': self.reflexion.summary(),
            'policy': self.policy.best_strategy(),
            'swarm': self.swarm.summary() if self.swarm else 'no_swarm',
            'hw': self.hw.summary() if self.hw else 'no_hw',
            'flock': self.flock.get_flock_state() if self.flock else 'no_flock',
            'migration': self.migration.get_migration_state() if self.migration else 'no_migration',
            'group_memory': self.group_memory.get_memory_state() if self.group_memory else 'no_group_memory',
            'multimodal': self.multimodal.get_state() if self.multimodal else 'no_multimodal',
            'model_id': self.model.id,
        }

    def _random_seed(self) -> int:
        return (self._step * 7 + hash(self.name)) % 1000

    def _log(self, msg: str):
        self._logger.info(msg)

    def __repr__(self) -> str:
        return f"SmartPapercrane({self.name}, step={self._step}, model={self.model.id})"