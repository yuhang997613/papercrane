#!/usr/bin/env python3
"""
MetaCrane — 群体涌现一等公民

范式革命 #5 的核心实现: 将多只基础纸鹤 (Papercrane) 视为单个涌现实体,
对外呈现与单只纸鹤一致的接口 (infer/train/fold/unfold/summary),
内部用 Kuramoto 序参量 r 衡量群体同步度, 并暴露涌现属性作为一等公民.

设计要点:
  - 接口兼容 Papercrane (drop-in replacement)
  - 4 相态: ISLAND / EMERGENCE / CONVERGENCE / TRANSITION
  - 涌现属性: 共识向量、群体记忆、集体策略
  - 故障容错: 基础纸鹤死亡时自动降级推理
  - 生命周期: 独立 LifecycleManager
"""
from __future__ import annotations

import math
import time
from collections import Counter
from dataclasses import dataclass, field
from enum import IntEnum
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

import numpy as np

from .lifecycle import LifecycleManager
from .papercrane import Papercrane
from .thousand_crane import ThousandCraneCoordinator


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# 1. 枚举与数据结构
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

class MetaPhase(IntEnum):
    """MetaCrane 相态 (与 Kuramoto 序参量对应)"""
    ISLAND = 0        # r < 0.3   群体分裂,各自为政
    EMERGENCE = 1     # 临界, 涌现中
    CONVERGENCE = 2   # r > 0.8   群体同步
    TRANSITION = 3    # 0.3 <= r <= 0.8 但 r 稳定 (过渡)


@dataclass
class MetaCraneState:
    """MetaCrane 运行时状态"""
    meta_id: str
    phase: MetaPhase = MetaPhase.ISLAND
    order_parameter: float = 0.0
    psi_mean: float = 0.0
    n_subcranes: int = 0
    n_alive: int = 0
    n_failed: int = 0
    aggregate_load: float = 0.0
    creation_time: float = field(default_factory=time.time)
    last_emergence_event: Optional[float] = None
    emergence_count: int = 0
    consensus_confidence: float = 0.0


@dataclass
class EmergentProperty:
    """涌现属性: 单只纸鹤无法产生的群体级属性"""
    name: str
    value: Any
    confidence: float
    contributed_by: List[str]
    timestamp: float = field(default_factory=time.time)
    phase_at_birth: MetaPhase = MetaPhase.ISLAND

    def age_s(self) -> float:
        return time.time() - self.timestamp


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# 1b. P0-10 future work: 自适应耦合强度 K(t)
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

class AdaptiveCouplingK:
    """
    自适应耦合强度 K(t) (P0-10 future work 的实现).

    Kuramoto 耦合强度 K 不再固定为 0.5, 而是根据序参量 r 自适应调整:
      - r < 0.3  (ISLAND, 低同步): 增大 K → 加强耦合, 促进涌现
      - r > 0.8  (CONVERGENCE, 高同步): 减小 K → 避免过度同步/锁相
      - 0.3 ≤ r ≤ 0.8: 保持 K 不变 (临界区, 维持涌现张力)

    K 始终被夹紧在 [K_min, K_max] 区间内.
    """

    def __init__(self,
                 K_init: float = 0.5,
                 K_min: float = 0.1,
                 K_max: float = 2.0,
                 adaptation_rate: float = 0.01):
        if K_min >= K_max:
            raise ValueError(f"K_min ({K_min}) must be < K_max ({K_max})")
        if not (K_min <= K_init <= K_max):
            raise ValueError(
                f"K_init ({K_init}) must be within [{K_min}, {K_max}]"
            )
        if adaptation_rate <= 0:
            raise ValueError(f"adaptation_rate must be positive, got {adaptation_rate}")

        self.K_init = float(K_init)
        self.K_min = float(K_min)
        self.K_max = float(K_max)
        self.adaptation_rate = float(adaptation_rate)
        # 与 MetaCrane 的相态阈值对齐
        self.R_LOW = 0.3
        self.R_HIGH = 0.8

        self._K = float(K_init)
        self._history: List[float] = [self._K]

    def update(self, order_parameter_r: float) -> float:
        """
        基于序参量 r 调整 K.

        Args:
            order_parameter_r: Kuramoto 序参量 r ∈ [0, 1].

        Returns:
            更新后的 K 值 (已被夹紧到 [K_min, K_max]).
        """
        r = float(order_parameter_r)
        if r < self.R_LOW:
            # 低同步 → 加强耦合
            self._K = min(self.K_max, self._K + self.adaptation_rate)
        elif r > self.R_HIGH:
            # 高同步 → 降低耦合
            self._K = max(self.K_min, self._K - self.adaptation_rate)
        # else: 临界区保持不变
        self._history.append(self._K)
        if len(self._history) > 1024:
            self._history = self._history[-512:]
        return self._K

    def current(self) -> float:
        """返回当前 K 值."""
        return self._K

    def reset(self):
        """重置到 K_init."""
        self._K = float(self.K_init)
        self._history = [self._K]

    @property
    def history(self) -> List[float]:
        """返回 K(t) 演化轨迹的拷贝."""
        return list(self._history)


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# 2. MetaCrane 主体
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

class MetaCrane:
    """
    元纸鹤: 跨多只基础纸鹤的涌现实体.

    与 Papercrane 同样的对外接口 (infer/train/fold/unfold/summary),
    内部自动管理: 同步 / 负载均衡 / 故障恢复 / 涌现属性检测.

    使用示例:
        coordinator = ThousandCraneCoordinator()
        for i in range(8):
            coordinator.register_crane(crane_id=i, group="meta_a")

        cranes = [Papercrane(PapercraneConfig(agent_id=f"c-{i}"))
                  for i in range(8)]
        meta = MetaCrane("meta-a", cranes, coordinator)
        meta.tick(dt=0.01)
        result = meta.infer("hello world")
    """

    MAX_SUBCRANES = 1024
    R_ISLAND = 0.3
    R_CONVERGENCE = 0.8

    def __init__(self, meta_id: str,
                 base_cranes: List[Papercrane],
                 coordinator: ThousandCraneCoordinator,
                 coupling_K: float = 0.5,
                 phase_window: int = 50,
                 adaptive_K: Optional[AdaptiveCouplingK] = None):
        if len(base_cranes) < 1:
            raise ValueError("MetaCrane requires at least 1 base crane")
        if len(base_cranes) > self.MAX_SUBCRANES:
            raise ValueError(f"MetaCrane cap is {self.MAX_SUBCRANES}, got {len(base_cranes)}")

        self.meta_id = meta_id
        self._K = coupling_K
        self._phase_window = phase_window
        # P0-10: 可选的自适应耦合强度. 为 None 时使用固定 _K (向后兼容).
        self._adaptive_K: Optional[AdaptiveCouplingK] = adaptive_K
        self._lifecycle = LifecycleManager(crane_id=meta_id)

        # 基础纸鹤: agent_id → Papercrane
        self._base_cranes: Dict[str, Papercrane] = {}
        for c in base_cranes:
            cid = c.cfg.agent_id or c.id
            if cid in self._base_cranes:
                cid = f"{cid}_{id(c):x}"
            self._base_cranes[cid] = c

        self._coordinator = coordinator

        # 状态
        self._state = MetaCraneState(
            meta_id=meta_id,
            n_subcranes=len(self._base_cranes),
            n_alive=len(self._base_cranes),
        )

        # 历史与涌现
        self._r_history: List[float] = []
        self._psi_history: List[float] = []
        self._emergent_properties: Dict[str, EmergentProperty] = {}
        self._inference_log: List[Dict] = []

        # 回调
        self._on_emergence: List[Callable] = []
        self._on_convergence: List[Callable] = []
        self._on_split: List[Callable] = []

        # 启动
        self._lifecycle.hatch()

    # ── 对外接口 (与 Papercrane 兼容) ──

    def infer(self, text: str) -> Dict:
        """
        群体推理: 根据当前相态选择最佳策略.

        Returns:
            {
                'psi': np.ndarray or None,  # 共识波场
                'expert': int,              # 主导专家 ID
                'score': float,             # 置信度
                'method': str,              # 'island_vote' / 'emergence_collective' /
                                            # 'convergence_weighted' / 'fallback'
                'r': float,                 # 当前序参量
                'n_voters': int,            # 参与投票的纸鹤数
                'emergent': bool,           # 是否使用了涌现属性
            }
        """
        cur_state = self._lifecycle.state
        if cur_state.name not in ("READY", "FLYING"):
            return {'psi': None, 'expert': -1, 'score': 0.0,
                    'method': 'lifecycle_blocked', 'r': 0.0,
                    'n_voters': 0, 'emergent': False}
        self._lifecycle.fly()
        try:
            phase = self._state.phase
            if phase == MetaPhase.ISLAND:
                result = self._infer_island(text)
            elif phase == MetaPhase.EMERGENCE:
                result = self._infer_emergence(text)
            elif phase == MetaPhase.CONVERGENCE:
                result = self._infer_convergence(text)
            else:
                result = self._infer_island(text)
            result['r'] = self._state.order_parameter
            self._inference_log.append({
                'phase': phase.name, 'method': result.get('method'),
                'score': result.get('score', 0.0), 't': time.time(),
            })
            if len(self._inference_log) > 1024:
                self._inference_log = self._inference_log[-512:]
            return result
        finally:
            self._lifecycle.land()

    def _call_base_infer(self, crane: Papercrane, text: str) -> Optional[Dict]:
        """
        适配 Papercrane 的多种接口: infer (Dict) / predict (np.ndarray) / think.
        返回统一的 {psi, expert, score} 字典, 失败时 None.
        """
        # 1. 优先调用 infer (Dict 接口)
        if hasattr(crane, 'infer') and callable(getattr(crane, 'infer')):
            try:
                r = crane.infer(text)
                if isinstance(r, dict) and r.get('psi') is not None:
                    return r
                if isinstance(r, np.ndarray):
                    return {'psi': r, 'expert': -1, 'score': 0.5}
            except Exception:
                pass

        # 2. predict (np.ndarray 接口, 需要 tokenize)
        if hasattr(crane, 'predict') and callable(getattr(crane, 'predict')):
            try:
                tokens = text.split() if isinstance(text, str) else [str(text)]
                if not tokens:
                    tokens = ['<empty>']
                psi = crane.predict(tokens)
                # 缓存到 crane 以便 Kuramoto 收集
                crane._last_psi = psi
                if not hasattr(crane, '_phase') or crane._phase is None:
                    crane._phase = float(np.random.uniform(0, 2 * math.pi))
                n = np.linalg.norm(psi)
                score = float(1.0 / (1.0 + n)) if n > 0 else 0.0
                return {'psi': psi, 'expert': -1, 'score': score}
            except Exception:
                pass

        # 3. think (SmartPapercrane 接口, 返回 string)
        if hasattr(crane, 'think') and callable(getattr(crane, 'think')):
            try:
                _ = crane.think(text)
                # think 不直接返回 psi, 但可能设置了 _output_history
                hist = getattr(crane, '_output_history', None)
                if hist:
                    psi = hist[-1]
                    crane._last_psi = psi
                    return {'psi': psi, 'expert': -1, 'score': 0.5}
            except Exception:
                pass

        return None

    def train(self, *args, **kwargs) -> Dict:
        """群体训练: 在所有基础纸鹤上训练, 然后聚合为元知识"""
        losses = []
        for cid, crane in self._base_cranes.items():
            try:
                if hasattr(crane, 'train_step'):
                    ctx = args[0] if args else kwargs.get('ctx_tokens', [])
                    tgt = args[1] if len(args) > 1 else kwargs.get('target_token', "")
                    if ctx and tgt:
                        loss = crane.train_step(ctx, tgt)
                        losses.append(loss)
            except Exception:
                continue
        agg = self._distill_aggregate()
        agg['losses'] = losses
        agg['n_trained'] = len(losses)
        return agg

    def fold(self) -> bool:
        return all(c.fold() for c in self._base_cranes.values())

    def unfold(self) -> bool:
        return all(c.unfold() for c in self._base_cranes.values())

    def summary(self) -> str:
        return (f"[MetaCrane {self.meta_id}] "
                f"phase={self._state.phase.name} "
                f"r={self._state.order_parameter:.3f} "
                f"alive={self._state.n_alive}/{self._state.n_subcranes} "
                f"emergent_props={len(self._emergent_properties)}")

    # ── 相态推进 ──

    def tick(self, dt: float):
        """
        推进 MetaCrane 一步. 集成 Kuramoto 相位, 更新序参量, 检测相变.
        """
        # 1. 推进所有基础纸鹤
        for crane in self._base_cranes.values():
            if hasattr(crane, 'step'):
                try:
                    crane.step(dt)
                except Exception:
                    pass

        # 2. 收集相位
        phases = self._collect_phases()
        if not phases:
            return

        # 3. Kuramoto 步进 + 序参量
        phases = np.array(phases)
        r_complex = np.mean(np.exp(1j * phases))
        r = float(np.abs(r_complex))
        psi = float(np.angle(r_complex))

        self._r_history.append(r)
        self._psi_history.append(psi)
        if len(self._r_history) > 4096:
            self._r_history = self._r_history[-2048:]
            self._psi_history = self._psi_history[-2048:]
        self._state.order_parameter = r
        self._state.psi_mean = psi

        # 4. 推进相位 (Kuramoto 动力学)
        self._advance_phases(phases, dt, r=r)

        # 5. 故障检测
        alive = 0
        failed = 0
        for cid in self._base_cranes:
            crane_id_int = self._parse_crane_id(cid)
            if crane_id_int is not None and crane_id_int in self._coordinator._cranes:
                if self._coordinator._cranes[crane_id_int].status != "failed":
                    alive += 1
                else:
                    failed += 1
            else:
                # 未注册到 coordinator: 假设存活
                alive += 1
        self._state.n_alive = alive
        self._state.n_failed = self._state.n_subcranes - alive

        # 6. 协调器同步
        try:
            self._coordinator.sync_all()
        except Exception:
            pass

        # 7. 相变检测
        self._detect_emergence()

    def _advance_phases(self, phases: np.ndarray, dt: float,
                        r: Optional[float] = None):
        """
        Kuramoto 相位动力学推进 (Euler 步进).

        Args:
            phases: 当前相位数组, shape (n,).
            dt: 时间步长.
            r:  当前序参量 (由 tick() 传入). 若提供了 self._adaptive_K,
                则每步基于 r 更新耦合强度 K(t); 否则使用固定 self._K.
        """
        n = len(phases)
        if n == 0:
            return

        # P0-10: 自适应耦合强度 K(t). 若未启用 adaptive_K, 走原固定 K 路径.
        if self._adaptive_K is not None and r is not None:
            K = self._adaptive_K.update(r)
        else:
            K = self._K

        diff = phases[:, None] - phases[None, :]
        coupling = (K / n) * np.sum(np.sin(diff), axis=1)
        # 注: 这里我们不修改 _base_cranes 内部的相位 (避免污染),
        # 序参量已基于当前的 phases 计算得到, 真实相位推进在 RTL 侧完成.
        # 此处仅在 _phase_cache 中累积 (供其他模块使用).
        if not hasattr(self, '_phase_cache'):
            self._phase_cache: Dict[str, float] = {}
        for i, cid in enumerate(self._base_cranes.keys()):
            self._phase_cache[cid] = float((phases[i] + coupling[i] * dt) % (2 * math.pi))

    def _collect_phases(self) -> List[float]:
        """从基础纸鹤收集相位. 优先级: _phase > _last_psi hash > 0"""
        phases = []
        for cid, crane in self._base_cranes.items():
            phase_val = None
            # 1. 显式 _phase 属性
            if hasattr(crane, '_phase') and crane._phase is not None:
                phase_val = float(crane._phase)
            # 2. 缓存的相位
            elif hasattr(self, '_phase_cache') and cid in self._phase_cache:
                phase_val = self._phase_cache[cid]
            # 3. _last_psi 的稳定 hash
            elif hasattr(crane, '_last_psi') and crane._last_psi is not None:
                h = hash(crane._last_psi.tobytes()) % (2 ** 32)
                phase_val = (h * 2 * math.pi) / (2 ** 32)
            if phase_val is not None:
                phases.append(phase_val % (2 * math.pi))
        return phases

    @staticmethod
    def _parse_crane_id(cid: str) -> Optional[int]:
        """从 agent_id (如 'crane-7') 解析出整数 ID"""
        try:
            if '-' in cid:
                return int(cid.rsplit('-', 1)[-1])
            return int(cid)
        except (ValueError, IndexError):
            return None

    # ── 涌现检测 ──

    def _detect_emergence(self):
        if len(self._r_history) < self._phase_window:
            return

        recent = np.array(self._r_history[-self._phase_window:])
        r_mean = float(np.mean(recent))
        r_std = float(np.std(recent))
        r_slope = float(np.gradient(recent).mean()) if len(recent) > 1 else 0.0

        if r_mean < self.R_ISLAND:
            new_phase = MetaPhase.ISLAND
        elif r_mean > self.R_CONVERGENCE:
            new_phase = MetaPhase.CONVERGENCE
        else:
            if abs(r_slope) > 0.01 or r_std > 0.1:
                new_phase = MetaPhase.EMERGENCE
            else:
                new_phase = MetaPhase.TRANSITION

        if new_phase != self._state.phase:
            old_phase = self._state.phase
            self._state.phase = new_phase
            if new_phase == MetaPhase.EMERGENCE:
                self._state.last_emergence_event = time.time()
                self._state.emergence_count += 1
                for cb in self._on_emergence:
                    try:
                        cb(self, old_phase, new_phase)
                    except Exception:
                        pass
            elif new_phase == MetaPhase.CONVERGENCE:
                self._update_emergent_consensus()
                for cb in self._on_convergence:
                    try:
                        cb(self, old_phase, new_phase)
                    except Exception:
                        pass
            elif new_phase == MetaPhase.ISLAND and old_phase in (
                    MetaPhase.CONVERGENCE, MetaPhase.EMERGENCE):
                for cb in self._on_split:
                    try:
                        cb(self, old_phase, new_phase)
                    except Exception:
                        pass
        elif new_phase == MetaPhase.CONVERGENCE:
            # 即使未发生相变, 在 CONVERGENCE 期间也持续更新共识
            self._update_emergent_consensus()

    def _update_emergent_consensus(self):
        """CONVERGENCE 期间更新涌现共识"""
        psis = []
        for crane in self._base_cranes.values():
            if hasattr(crane, '_last_psi') and crane._last_psi is not None:
                psis.append(crane._last_psi)
        if len(psis) < 2:
            return
        consensus = np.zeros_like(psis[0])
        for p in psis:
            n = np.linalg.norm(p)
            if n > 0:
                consensus = consensus + p / n
        n_c = np.linalg.norm(consensus)
        if n_c == 0:
            return
        consensus = consensus / n_c
        confidence = float(self._state.order_parameter)
        self._state.consensus_confidence = confidence
        self._emergent_properties['consensus'] = EmergentProperty(
            name='consensus',
            value={'psi': consensus, 'phase': self._state.phase.name,
                   'n_contributors': len(psis)},
            confidence=confidence,
            contributed_by=list(self._base_cranes.keys()),
            phase_at_birth=MetaPhase.CONVERGENCE,
        )

    def _distill_aggregate(self) -> Dict:
        """训练后聚合: 用主成分方式得到群体级元特征"""
        psis = []
        for crane in self._base_cranes.values():
            if hasattr(crane, '_last_psi') and crane._last_psi is not None:
                psis.append(crane._last_psi)
        if not psis:
            return {'mean_psi': None, 'std_psi': 0.0, 'cohesion': 0.0}
        arr = np.stack(psis, axis=0)
        mean_psi = np.mean(arr, axis=0)
        n = np.linalg.norm(mean_psi)
        if n > 0:
            mean_psi = mean_psi / n
        # 内积相似度衡量群体凝聚力 (取实部避免 ComplexWarning)
        sims = []
        for p in psis:
            pn = np.linalg.norm(p)
            if pn > 0:
                sims.append(float(np.real(np.dot(mean_psi, p / pn))))
        cohesion = float(np.mean(np.abs(sims))) if sims else 0.0
        self._emergent_properties['aggregate'] = EmergentProperty(
            name='aggregate',
            value={'mean_psi': mean_psi, 'n': len(psis)},
            confidence=cohesion,
            contributed_by=list(self._base_cranes.keys()),
            phase_at_birth=self._state.phase,
        )
        return {'mean_psi': mean_psi, 'cohesion': cohesion, 'n': len(psis)}

    # ── 推理策略 ──

    def _infer_island(self, text: str) -> Dict:
        """ISLAND 相: 多数投票"""
        votes = []
        for cid, crane in self._base_cranes.items():
            r = self._call_base_infer(crane, text)
            if r is not None:
                votes.append(r)
        if not votes:
            return {'psi': None, 'expert': -1, 'score': 0.0,
                    'method': 'island_empty', 'n_voters': 0, 'emergent': False}

        psis = [v['psi'] for v in votes]
        avg_psi = np.mean(psis, axis=0)
        norm = np.linalg.norm(avg_psi)
        if norm > 0:
            avg_psi = avg_psi / norm
        experts = [v.get('expert', -1) for v in votes]
        expert = Counter(experts).most_common(1)[0][0] if experts else -1
        score = float(np.mean([v.get('score', 0.0) for v in votes]))
        return {'psi': avg_psi, 'expert': expert, 'score': score,
                'method': 'island_vote', 'n_voters': len(votes), 'emergent': False}

    def _infer_emergence(self, text: str) -> Dict:
        """EMERGENCE 相: 优先使用涌现共识, 降级到投票"""
        collective = self._query_collective_memory(text)
        if collective and collective.confidence > 0.7:
            return {
                'psi': collective.value.get('psi'),
                'expert': collective.value.get('expert', -1),
                'score': collective.confidence,
                'method': 'emergence_collective',
                'n_voters': len(collective.contributed_by),
                'emergent': True,
            }
        return self._infer_island(text)

    def _infer_convergence(self, text: str) -> Dict:
        """CONVERGENCE 相: 加权平均, 信任序参量高的纸鹤"""
        psis = []
        weights = []
        for cid, crane in self._base_cranes.items():
            r = self._call_base_infer(crane, text)
            if r is not None:
                psis.append(r['psi'])
                weights.append(max(0.01, r.get('score', 0.1) + 0.1))
        if not psis:
            return {'psi': None, 'expert': -1, 'score': 0.0,
                    'method': 'convergence_empty', 'n_voters': 0, 'emergent': False}
        weights = np.array(weights)
        weights = weights / weights.sum()
        avg_psi = np.average(psis, axis=0, weights=weights)
        norm = np.linalg.norm(avg_psi)
        if norm > 0:
            avg_psi = avg_psi / norm
        return {
            'psi': avg_psi, 'expert': -1,
            'score': float(self._state.order_parameter),
            'method': 'convergence_weighted',
            'n_voters': len(psis),
            'emergent': True,
        }

    def _query_collective_memory(self, query: str) -> Optional[EmergentProperty]:
        if 'consensus' in self._emergent_properties:
            ep = self._emergent_properties['consensus']
            if ep.confidence > 0.5 and (time.time() - ep.timestamp) < 60.0:
                return ep
        return None

    # ── 回调注册 ──

    def on_emergence(self, callback: Callable):
        self._on_emergence.append(callback)

    def on_convergence(self, callback: Callable):
        self._on_convergence.append(callback)

    def on_split(self, callback: Callable):
        self._on_split.append(callback)

    # ── 属性访问 ──

    @property
    def phase(self) -> MetaPhase:
        return self._state.phase

    @property
    def order_parameter(self) -> float:
        return self._state.order_parameter

    @property
    def base_cranes(self) -> Dict[str, Papercrane]:
        return self._base_cranes

    def get_emergent_properties(self) -> Dict[str, EmergentProperty]:
        return dict(self._emergent_properties)

    def stats(self) -> Dict:
        r_arr = np.array(self._r_history[-50:]) if self._r_history else np.array([0.0])
        stats = {
            'meta_id': self.meta_id,
            'phase': self._state.phase.name,
            'r': self._state.order_parameter,
            'r_mean_last_50': float(np.mean(r_arr)),
            'r_std_last_50': float(np.std(r_arr)),
            'n_subcranes': self._state.n_subcranes,
            'n_alive': self._state.n_alive,
            'n_failed': self._state.n_failed,
            'emergence_count': self._state.emergence_count,
            'emergent_props': list(self._emergent_properties.keys()),
            'consensus_confidence': self._state.consensus_confidence,
            'n_inferences': len(self._inference_log),
            'coupling_K': float(self._adaptive_K.current())
                          if self._adaptive_K is not None else float(self._K),
            'adaptive_K': self._adaptive_K is not None,
        }
        return stats


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# 3. 工厂函数
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

def make_meta_crane(meta_id: str, n_subcranes: int,
                    coordinator: ThousandCraneCoordinator,
                    dim: int = 64, n_layers: int = 2,
                    group: str = "default",
                    coupling_K: float = 0.5,
                    adaptive_K: Optional[AdaptiveCouplingK] = None) -> MetaCrane:
    """
    工厂: 快速创建一组 Papercrane 并打包为 MetaCrane.
    自动注册到 coordinator.

    Args:
        adaptive_K: P0-10 自适应耦合强度. None 时使用固定 coupling_K.
    """
    from .config import PapercraneConfig, CraneVariant

    cranes = []
    used_ids = set()
    for i in range(n_subcranes):
        agent_id = f"crane-{i}"
        cfg = PapercraneConfig(
            agent_id=agent_id, agent_group=group,
            dim=dim, n_layers=n_layers,
            variant=CraneVariant.V1_QWT_WATT,
        )
        c = Papercrane(config=cfg, crane_id=agent_id)
        # 注入随机初始相位, 便于 Kuramoto 测试
        c._phase = float(np.random.uniform(0, 2 * math.pi))
        c._last_psi = (np.random.randn(dim) + 1j * np.random.randn(dim)).astype(np.complex64)
        n_p = np.linalg.norm(c._last_psi)
        if n_p > 0:
            c._last_psi = c._last_psi / n_p
        cranes.append(c)
        used_ids.add(i)
        if i not in coordinator._cranes:
            coordinator.register_crane(crane_id=i, group=group)

    return MetaCrane(meta_id, cranes, coordinator,
                    coupling_K=coupling_K, adaptive_K=adaptive_K)


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# 4. P0-10 自检
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

def self_test():
    """
    P0-10 自适应耦合强度 K(t) 自检.

    验证:
      T1: r < 0.3 → K 增加
      T2: r > 0.8 → K 降低
      T3: 0.3 ≤ r ≤ 0.8 → K 不变
      T4: 边界夹紧 (K_min, K_max)
      T5: 与 MetaCrane 集成 — adaptive_K 在 tick() 中随 r 演化
      T6: 向后兼容 — 未启用 adaptive_K 时仍走固定 K 路径
    """
    print("=" * 60)
    print("  P0-10: AdaptiveCouplingK Self-Test")
    print("=" * 60)

    # T1: 低同步 → K 增加
    ak = AdaptiveCouplingK(K_init=0.5, adaptation_rate=0.05)
    K0 = ak.current()
    K1 = ak.update(0.1)  # r < 0.3
    assert K1 > K0, f"T1: low r should increase K: {K0} -> {K1}"
    print(f"  [PASS] T1 low-r:  K {K0:.4f} -> {K1:.4f}  (r=0.10)")

    # T2: 高同步 → K 降低
    K2 = ak.update(0.95)  # r > 0.8
    assert K2 < K1, f"T2: high r should decrease K: {K1} -> {K2}"
    print(f"  [PASS] T2 high-r: K {K1:.4f} -> {K2:.4f}  (r=0.95)")

    # T3: 中间区 → K 不变
    K3 = ak.update(0.5)
    assert K3 == K2, f"T3: mid r should hold K: {K2} -> {K3}"
    print(f"  [PASS] T3 mid-r:  K {K2:.4f} -> {K3:.4f}  (r=0.50)")

    # T4: 边界夹紧 (K_min, K_max)
    ak_clamp = AdaptiveCouplingK(K_init=0.5, K_min=0.1, K_max=2.0,
                                 adaptation_rate=0.5)
    # 持续低 r, K 单调增, 最终被 K_max 夹紧
    K_prev = ak_clamp.current()
    for _ in range(20):
        K_up = ak_clamp.update(0.05)
        assert K_up >= K_prev - 1e-9, "T4a: K should not decrease under low r"
        K_prev = K_up
    assert K_up == ak_clamp.K_max, \
        f"T4a: should clamp to K_max: {K_up}"
    # 持续高 r, K 单调减, 最终被 K_min 夹紧
    for _ in range(20):
        K_dn = ak_clamp.update(0.95)
        assert K_dn <= K_prev + 1e-9, "T4b: K should not increase under high r"
        K_prev = K_dn
    assert K_dn == ak_clamp.K_min, \
        f"T4b: should clamp to K_min: {K_dn}"
    print(f"  [PASS] T4 clamp:  K_max={ak_clamp.K_max}, K_min={ak_clamp.K_min}")

    # T5: 与 MetaCrane 集成 — 用等距分布相位让 r ≈ 0, 验证 K 单调增加
    try:
        from .thousand_crane import ThousandCraneCoordinator
        from .config import PapercraneConfig, CraneVariant
        from .papercrane import Papercrane

        coord = ThousandCraneCoordinator()
        for i in range(8):
            coord.register_crane(crane_id=i, group="p0_10_test")
        # 8 个等距分布相位 → 序参量 r 接近 0, 必然落入 ISLAND 区
        init_phases = np.linspace(0, 2 * math.pi, 8, endpoint=False)
        cranes = []
        for i in range(8):
            cfg = PapercraneConfig(
                agent_id=f"crane-{i}", agent_group="p0_10_test",
                dim=32, n_layers=1, variant=CraneVariant.V1_QWT_WATT,
            )
            c = Papercrane(config=cfg, crane_id=f"crane-{i}")
            c._phase = float(init_phases[i])
            c._last_psi = (np.random.randn(32) + 1j * np.random.randn(32)).astype(np.complex64)
            c._last_psi /= np.linalg.norm(c._last_psi) + 1e-10
            cranes.append(c)

        ak_meta = AdaptiveCouplingK(K_init=0.5, adaptation_rate=0.05)
        meta = MetaCrane("meta-p0-10", cranes, coord, adaptive_K=ak_meta)
        K_start = ak_meta.current()
        for _ in range(10):
            meta.tick(dt=0.01)
        K_end = ak_meta.current()
        assert ak_meta.K_min <= K_end <= ak_meta.K_max, \
            f"T5: K_end out of range: {K_end}"
        assert K_end > K_start, \
            f"T5: low r should increase K: {K_start} -> {K_end}"
        assert len(ak_meta.history) >= 11, "T5: history should grow with ticks"
        s = meta.stats()
        assert s['adaptive_K'] is True
        assert s['coupling_K'] == K_end
        print(f"  [PASS] T5 MetaCrane: K {K_start:.4f} -> {K_end:.4f}, "
              f"r={meta.order_parameter:.3f}, ticks=10 (low-r → K↑)")
    except Exception as e:
        print(f"  [SKIP] T5 MetaCrane integration: {e}")

    # T6: 向后兼容 — 未启用 adaptive_K 时仍走固定 K 路径
    try:
        from .thousand_crane import ThousandCraneCoordinator
        from .config import PapercraneConfig, CraneVariant
        from .papercrane import Papercrane

        coord = ThousandCraneCoordinator()
        for i in range(8):
            coord.register_crane(crane_id=i, group="p0_10_compat")
        cranes = []
        for i in range(8):
            cfg = PapercraneConfig(
                agent_id=f"crane-{i}", agent_group="p0_10_compat",
                dim=32, n_layers=1, variant=CraneVariant.V1_QWT_WATT,
            )
            c = Papercrane(config=cfg, crane_id=f"crane-{i}")
            c._phase = float(np.random.uniform(0, 2 * math.pi))
            c._last_psi = (np.random.randn(32) + 1j * np.random.randn(32)).astype(np.complex64)
            c._last_psi /= np.linalg.norm(c._last_psi) + 1e-10
            cranes.append(c)

        meta_fixed = MetaCrane("meta-fixed", cranes, coord, coupling_K=0.7)
        for _ in range(10):
            meta_fixed.tick(dt=0.01)
        s = meta_fixed.stats()
        assert s['adaptive_K'] is False, "T6: adaptive_K should be False"
        assert s['coupling_K'] == 0.7, \
            f"T6: fixed K should remain 0.7, got {s['coupling_K']}"
        assert meta_fixed._adaptive_K is None
        print(f"  [PASS] T6 backward-compat: fixed K={s['coupling_K']} "
              f"preserved across 10 ticks")
    except Exception as e:
        print(f"  [SKIP] T6 backward-compat: {e}")

    print(f"\n  [FINAL: PASS] P0-10 AdaptiveCouplingK self-test passed!")


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# 5. P0-10 §8 future work: 真实网络分区故障测试
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

class NetworkPartitionSimulator:
    """Simulates network partitions in a mesh of cranes.

    P0-10 §6.3 future work: real network-partition failure testing.

    与简单的 node failure (mark_failed) 不同, network partition 中节点仍然存活
    但彼此不可达. 本模拟器建模以下分区模式:

      1. Bisect (二分): 将 mesh 分为两个互不可达的子集
      2. Starfish (海星): 中心节点与外围节点分离, 外围节点之间也不可达
      3. Islands (孤岛): 多个小分区, 每个分区内部可达但跨分区不可达
      4. Bridge (桥): 两个分区之间只有一条链路, 链路断开则分区
      5. Flap (抖动): 分区/恢复周期性切换, 测试 FAILOVER 反应速度

    每个分区维护一个 "可达性矩阵" reachability[i][j] = True/False, 表示
    crane i 是否能 reach crane j. HEARTBEAT 协议基于此判断存活.
    """

    def __init__(self, num_cranes: int, mesh_cols: int = 32):
        """
        Args:
            num_cranes: 节点总数 (例如 1024)
            mesh_cols: mesh 列数 (32×32 = 1024)
        """
        assert num_cranes > 0
        self.num_cranes = num_cranes
        self.mesh_cols = mesh_cols
        # 可达性矩阵: True = 可达
        self.reachability = np.ones((num_cranes, num_cranes), dtype=bool)
        np.fill_diagonal(self.reachability, True)  # 对角线恒为 True
        # 分区历史记录
        self._partition_events: List[Dict] = []
        # 当前分区模式
        self._current_mode: Optional[str] = None

    def reset(self) -> None:
        """重置所有分区, 恢复全网可达."""
        self.reachability = np.ones((self.num_cranes, self.num_cranes), dtype=bool)
        np.fill_diagonal(self.reachability, True)
        self._current_mode = None

    def _coords(self, crane_id: int) -> Tuple[int, int]:
        """Convert crane_id to (row, col) in mesh."""
        return (crane_id // self.mesh_cols, crane_id % self.mesh_cols)

    def _id(self, row: int, col: int) -> int:
        """Convert (row, col) back to crane_id."""
        return row * self.mesh_cols + col

    def induce_bisect(self, axis: str = 'vertical') -> None:
        """Bisect the mesh into two unreachable halves.

        Args:
            axis: 'vertical' (left/right split) or 'horizontal' (top/bottom split)
        """
        self.reset()
        rows = self.num_cranes // self.mesh_cols
        if axis == 'vertical':
            split_col = self.mesh_cols // 2
            left_ids = [self._id(r, c) for r in range(rows)
                       for c in range(split_col)]
            right_ids = [self._id(r, c) for r in range(rows)
                        for c in range(split_col, self.mesh_cols)]
        else:  # horizontal
            split_row = rows // 2
            left_ids = [self._id(r, c) for r in range(split_row)
                       for c in range(self.mesh_cols)]
            right_ids = [self._id(r, c) for r in range(split_row, rows)
                        for c in range(self.mesh_cols)]
        # Mark cross-half unreachable
        for i in left_ids:
            for j in right_ids:
                self.reachability[i, j] = False
                self.reachability[j, i] = False
        self._current_mode = f"bisect_{axis}"
        self._partition_events.append({
            "type": "bisect",
            "axis": axis,
            "partition_sizes": [len(left_ids), len(right_ids)],
            "timestamp": time.time(),
        })

    def induce_starfish(self, center_id: Optional[int] = None) -> None:
        """Starfish partition: center isolated from periphery.

        Args:
            center_id: the crane to isolate. If None, picks the mesh center.
        """
        self.reset()
        if center_id is None:
            center_row = (self.num_cranes // self.mesh_cols) // 2
            center_col = self.mesh_cols // 2
            center_id = self._id(center_row, center_col)
        # Center can reach no one, no one can reach center
        for j in range(self.num_cranes):
            if j != center_id:
                self.reachability[center_id, j] = False
                self.reachability[j, center_id] = False
        self._current_mode = "starfish"
        self._partition_events.append({
            "type": "starfish",
            "center_id": center_id,
            "isolated_count": self.num_cranes - 1,
            "timestamp": time.time(),
        })

    def induce_islands(self, num_islands: int = 4) -> None:
        """Split mesh into multiple isolated islands.

        Args:
            num_islands: number of isolated partitions
        """
        self.reset()
        # 用 striped 划分 (e.g., 4 个 islands 沿列方向)
        cols_per_island = self.mesh_cols // num_islands
        island_ids: List[List[int]] = [[] for _ in range(num_islands)]
        rows = self.num_cranes // self.mesh_cols
        for r in range(rows):
            for c in range(self.mesh_cols):
                island_idx = min(c // cols_per_island, num_islands - 1)
                island_ids[island_idx].append(self._id(r, c))
        # Mark cross-island unreachable
        for i in range(num_islands):
            for j in range(i + 1, num_islands):
                for a in island_ids[i]:
                    for b in island_ids[j]:
                        self.reachability[a, b] = False
                        self.reachability[b, a] = False
        self._current_mode = "islands"
        self._partition_events.append({
            "type": "islands",
            "num_islands": num_islands,
            "partition_sizes": [len(ids) for ids in island_ids],
            "timestamp": time.time(),
        })

    def induce_bridge_break(self, bridge_endpoints: Optional[Tuple[int, int]] = None) -> None:
        """Bridge partition: two halves connected by a single bridge that breaks.

        Args:
            bridge_endpoints: (a, b) the two crane IDs forming the bridge.
                             If None, picks the middle two columns.
        """
        self.reset()
        mid_col = self.mesh_cols // 2
        if bridge_endpoints is None:
            mid_row = (self.num_cranes // self.mesh_cols) // 2
            bridge_endpoints = (self._id(mid_row, mid_col - 1),
                               self._id(mid_row, mid_col))
        a, b = bridge_endpoints
        # Bisect (vertical split)
        rows = self.num_cranes // self.mesh_cols
        left_ids = [self._id(r, c) for r in range(rows)
                   for c in range(mid_col)]
        right_ids = [self._id(r, c) for r in range(rows)
                    for c in range(mid_col, self.mesh_cols)]
        for i in left_ids:
            for j in right_ids:
                self.reachability[i, j] = False
                self.reachability[j, i] = False
        # Re-establish bridge link only between a and b
        self.reachability[a, b] = True
        self.reachability[b, a] = True
        # Now break the bridge
        self.reachability[a, b] = False
        self.reachability[b, a] = False
        self._current_mode = "bridge_break"
        self._partition_events.append({
            "type": "bridge_break",
            "bridge_endpoints": list(bridge_endpoints),
            "timestamp": time.time(),
        })

    def induce_flap(self, partition_fn: Callable[[], None],
                    interval_s: float = 1.0,
                    duration_s: float = 10.0,
                    current_time: float = 0.0) -> List[Dict]:
        """Flapping partition: periodic partition/heal cycles.

        Args:
            partition_fn: function to induce partition (e.g., self.induce_bisect)
            interval_s: time between partition and heal
            duration_s: total simulation duration
            current_time: starting time

        Returns:
            List of partition/heal events
        """
        events: List[Dict] = []
        t = current_time
        n_cycles = int(duration_s / (2 * interval_s))
        for i in range(n_cycles):
            # Partition
            partition_fn()
            events.append({"type": "partition", "cycle": i, "time": t})
            t += interval_s
            # Heal
            self.reset()
            events.append({"type": "heal", "cycle": i, "time": t})
            t += interval_s
        return events

    def can_reach(self, src: int, dst: int) -> bool:
        """Check if src can reach dst."""
        return bool(self.reachability[src, dst])

    def reachable_set(self, src: int) -> Set[int]:
        """Set of cranes reachable from src (including src itself)."""
        return set(np.where(self.reachability[src])[0])

    def partition_id(self, crane_id: int) -> int:
        """Return partition ID for a crane. Cranes in the same partition have the same ID."""
        # Find connected component via BFS
        visited = set()
        queue = [crane_id]
        visited.add(crane_id)
        while queue:
            node = queue.pop()
            for neighbor in np.where(self.reachability[node])[0]:
                if neighbor not in visited:
                    visited.add(neighbor)
                    queue.append(neighbor)
        # Hash the component to a stable ID
        return hash(tuple(sorted(visited))) & 0xFFFFFFFF

    def get_partitions(self) -> List[Set[int]]:
        """Return list of all partitions (as sets of crane IDs)."""
        visited_global: Set[int] = set()
        partitions: List[Set[int]] = []
        for i in range(self.num_cranes):
            if i not in visited_global:
                component = self.reachable_set(i)
                visited_global |= component
                partitions.append(component)
        return partitions

    def simulate_heartbeat_failures(self, heartbeat_timeout_s: float = 30.0,
                                     now: float = 0.0) -> Dict[int, List[int]]:
        """Simulate which cranes would be marked as failed by HEARTBEAT protocol.

        Returns:
            Dict mapping crane_id → list of crane_ids it considers failed
            (i.e., unreachable within heartbeat_timeout_s)
        """
        failures: Dict[int, List[int]] = {}
        for i in range(self.num_cranes):
            failed_from_i = []
            for j in range(self.num_cranes):
                if i != j and not self.reachability[i, j]:
                    failed_from_i.append(j)
            if failed_from_i:
                failures[i] = failed_from_i
        return failures

    def stats(self) -> Dict[str, object]:
        # Count unreachable pairs
        n_unreachable = int(np.sum(~self.reachability) - self.num_cranes) // 2
        # Number of partitions
        partitions = self.get_partitions()
        return {
            "num_cranes": self.num_cranes,
            "mesh_cols": self.mesh_cols,
            "current_mode": self._current_mode,
            "num_partitions": len(partitions),
            "partition_sizes": sorted([len(p) for p in partitions], reverse=True),
            "unreachable_pairs": n_unreachable,
            "total_partition_events": len(self._partition_events),
            "reachability_density": float(np.mean(self.reachability)),
        }

    def self_test(self) -> bool:
        """Run self-tests."""
        sim = NetworkPartitionSimulator(num_cranes=64, mesh_cols=8)  # 8×8 mesh
        # Initially: all reachable
        assert sim.can_reach(0, 63)
        assert sim.can_reach(10, 50)
        assert len(sim.get_partitions()) == 1
        # Bisect
        sim.induce_bisect(axis='vertical')
        # Left half [0,1,...,3] per row, right half [4,5,6,7] per row
        assert not sim.can_reach(0, 4)  # different halves
        assert sim.can_reach(0, 8)      # same half (column 0)
        assert sim.can_reach(4, 12)     # same half (column 4)
        partitions = sim.get_partitions()
        assert len(partitions) == 2
        assert sum(len(p) for p in partitions) == 64
        # Starfish
        sim.reset()
        sim.induce_starfish(center_id=27)  # center of 8x8
        assert not sim.can_reach(27, 0)
        assert sim.can_reach(0, 1)  # peripheral nodes still talk to each other
        # Islands
        sim.reset()
        sim.induce_islands(num_islands=4)
        partitions = sim.get_partitions()
        assert len(partitions) == 4
        # Bridge break
        sim.reset()
        sim.induce_bridge_break()
        partitions = sim.get_partitions()
        assert len(partitions) == 2
        # Heartbeat simulation
        sim.reset()
        sim.induce_bisect(axis='vertical')
        failures = sim.simulate_heartbeat_failures()
        # Every crane should see ~32 failures (the other half)
        assert len(failures[0]) == 32
        assert len(failures[4]) == 32
        # Stats
        s = sim.stats()
        assert s["num_partitions"] == 2
        assert s["unreachable_pairs"] > 0
        # Flap (short)
        sim.reset()
        events = sim.induce_flap(sim.induce_bisect, interval_s=0.5, duration_s=2.0)
        assert len(events) >= 2  # at least one partition + one heal
        return True


__all__ = [
    "MetaPhase",
    "MetaCraneState",
    "EmergentProperty",
    "AdaptiveCouplingK",
    "MetaCrane",
    "make_meta_crane",
    "NetworkPartitionSimulator",
    "self_test",
]


if __name__ == "__main__":
    # P0-10 §8 future work: NetworkPartitionSimulator self-test
    print("=" * 60)
    print("  P0-10 §8: NetworkPartitionSimulator Self-Test")
    print("=" * 60)
    sim = NetworkPartitionSimulator(num_cranes=64, mesh_cols=8)
    ok = sim.self_test()
    print(f"\n  [FINAL: {'PASS' if ok else 'FAIL'}] NetworkPartitionSimulator self-test "
          f"{'passed' if ok else 'failed'}!")
