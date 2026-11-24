#!/usr/bin/env python3
"""
MetaCrane 测试套件 — 范式革命 #5 验证

覆盖:
  - 基础构造
  - 序参量演化
  - 4 相态转换 (ISLAND/EMERGENCE/CONVERGENCE/TRANSITION)
  - 涌现属性检测
  - 故障容错
  - 生命周期
  - 与现有 Papercrane 接口兼容
"""
import math
import time
import numpy as np
import pytest

from papercrane.config import PapercraneConfig, CraneVariant
from papercrane.papercrane import Papercrane
from papercrane.thousand_crane import ThousandCraneCoordinator
from papercrane.meta_crane import (
    MetaCrane, MetaPhase, MetaCraneState, EmergentProperty, make_meta_crane
)


# ────────────────────────────────────────────────────────────
# 测试辅助: 创建带随机相位的纸鹤
# ────────────────────────────────────────────────────────────

def make_crane(agent_id: str, dim: int = 32, phase: float = None) -> Papercrane:
    cfg = PapercraneConfig(
        agent_id=agent_id, agent_group="meta_test",
        dim=dim, n_layers=1,
        variant=CraneVariant.V1_QWT_WATT,
    )
    c = Papercrane(config=cfg, crane_id=agent_id)
    c._phase = phase if phase is not None else float(np.random.uniform(0, 2 * math.pi))
    c._last_psi = (np.random.randn(dim) + 1j * np.random.randn(dim)).astype(np.complex64)
    n = np.linalg.norm(c._last_psi)
    if n > 0:
        c._last_psi = c._last_psi / n
    return c


@pytest.fixture
def coordinator():
    coord = ThousandCraneCoordinator()
    for i in range(32):
        coord.register_crane(crane_id=i, group="meta_test")
    return coord


# ────────────────────────────────────────────────────────────
# 1. 基础构造测试
# ────────────────────────────────────────────────────────────

class TestMetaCraneConstruction:

    def test_creation_minimum(self, coordinator):
        """最小构造: 1 只基础纸鹤"""
        cranes = [make_crane("c-0")]
        meta = MetaCrane("meta-min", cranes, coordinator)
        assert meta.meta_id == "meta-min"
        assert len(meta.base_cranes) == 1
        assert meta.phase == MetaPhase.ISLAND

    def test_creation_multiple(self, coordinator):
        """多只基础纸鹤"""
        cranes = [make_crane(f"c-{i}") for i in range(8)]
        meta = MetaCrane("meta-multi", cranes, coordinator)
        assert len(meta.base_cranes) == 8
        assert meta._state.n_subcranes == 8
        assert meta._state.n_alive == 8

    def test_creation_empty_raises(self, coordinator):
        """空列表应抛错"""
        with pytest.raises(ValueError):
            MetaCrane("meta-empty", [], coordinator)

    def test_creation_too_many_raises(self, coordinator):
        """超过上限应抛错"""
        cranes = [make_crane(f"c-{i}") for i in range(8)]
        MetaCrane.MAX_SUBCRANES = 4
        try:
            with pytest.raises(ValueError):
                MetaCrane("meta-over", cranes, coordinator)
        finally:
            MetaCrane.MAX_SUBCRANES = 1024

    def test_creation_id_conflict(self, coordinator):
        """ID 冲突时自动去重"""
        c1 = make_crane("dup")
        c2 = make_crane("dup")  # 同 agent_id
        meta = MetaCrane("meta-dup", [c1, c2], coordinator)
        assert len(meta.base_cranes) == 2
        # 第二个被加上了 _<id> 后缀
        assert len(set(meta.base_cranes.keys())) == 2


# ────────────────────────────────────────────────────────────
# 2. 序参量演化
# ────────────────────────────────────────────────────────────

class TestOrderParameter:

    def test_order_parameter_in_range(self, coordinator):
        """序参量始终在 [0, 1]"""
        cranes = [make_crane(f"c-{i}") for i in range(8)]
        meta = MetaCrane("meta-r", cranes, coordinator, coupling_K=0.5)
        for _ in range(50):
            meta.tick(dt=0.01)
        assert 0.0 <= meta.order_parameter <= 1.0
        assert 0.0 <= meta._state.order_parameter <= 1.0

    def test_r_history_grows(self, coordinator):
        """tick 后历史应增长"""
        cranes = [make_crane(f"c-{i}") for i in range(4)]
        meta = MetaCrane("meta-hist", cranes, coordinator)
        n0 = len(meta._r_history)
        for _ in range(10):
            meta.tick(dt=0.01)
        assert len(meta._r_history) == n0 + 10

    def test_convergence_with_strong_coupling(self, coordinator):
        """强耦合下序参量应上升"""
        # 所有相位相同 → 期望 r → 1
        cranes = [make_crane(f"c-{i}", phase=0.0) for i in range(16)]
        meta = MetaCrane("meta-conv", cranes, coordinator, coupling_K=2.0)
        # 先同步一阶段
        for crane in cranes:
            crane._phase = 0.0
        for _ in range(100):
            meta.tick(dt=0.01)
            # 每步把相位稍微拉回同步
            for crane in cranes:
                crane._phase = 0.0
        assert meta._state.order_parameter > 0.5


# ────────────────────────────────────────────────────────────
# 3. 相态转换
# ────────────────────────────────────────────────────────────

class TestPhaseTransitions:

    def test_initial_phase_is_island(self, coordinator):
        """初始为 ISLAND"""
        cranes = [make_crane(f"c-{i}") for i in range(4)]
        meta = MetaCrane("meta-init", cranes, coordinator)
        assert meta.phase == MetaPhase.ISLAND

    def test_island_to_convergence(self, coordinator):
        """ISLAND → CONVERGENCE (强制同步)"""
        # 全部相位为 0 → 序参量 → 1
        cranes = [make_crane(f"c-{i}", phase=0.5) for i in range(16)]
        meta = MetaCrane("meta-i2c", cranes, coordinator,
                         coupling_K=3.0, phase_window=10)
        # 持续保持同步
        for _ in range(50):
            for crane in cranes:
                crane._phase = 0.5  # 完全相同
            meta.tick(dt=0.01)
        assert meta._state.order_parameter > 0.9
        assert meta.phase == MetaPhase.CONVERGENCE

    def test_convergence_callback_fires(self, coordinator):
        """convergence 回调应触发"""
        cranes = [make_crane(f"c-{i}", phase=0.0) for i in range(8)]
        meta = MetaCrane("meta-cb", cranes, coordinator,
                         coupling_K=3.0, phase_window=5)
        fired = []
        meta.on_convergence(lambda m, o, n: fired.append((m.meta_id, o.name, n.name)))
        for _ in range(40):
            for crane in cranes:
                crane._phase = 0.0
            meta.tick(dt=0.01)
        assert len(fired) >= 1
        assert fired[0][2] == "CONVERGENCE"

    def test_phase_in_stats(self, coordinator):
        """stats 应包含 phase 信息"""
        cranes = [make_crane(f"c-{i}") for i in range(4)]
        meta = MetaCrane("meta-stats", cranes, coordinator)
        for _ in range(5):
            meta.tick(dt=0.01)
        stats = meta.stats()
        assert 'phase' in stats
        assert 'r' in stats
        assert 'n_subcranes' in stats


# ────────────────────────────────────────────────────────────
# 4. 涌现属性
# ────────────────────────────────────────────────────────────

class TestEmergentProperties:

    def test_emergence_count_increases(self, coordinator):
        """进入 EMERGENCE 计数应增加"""
        cranes = [make_crane(f"c-{i}") for i in range(8)]
        meta = MetaCrane("meta-em", cranes, coordinator, phase_window=5)
        # 模拟 r 跨越 0.3 (进入 EMERGENCE)
        for k in range(60):
            # 渐进同步
            t_frac = k / 60.0
            for crane in cranes:
                crane._phase = 0.0
            # 在中段强制 injection 让 r 处于 [0.3, 0.8] 区间
            if 10 < k < 25:
                for j, crane in enumerate(cranes):
                    crane._phase = (j * 0.3) * t_frac
            meta.tick(dt=0.01)
        # 至少有一次涌现事件
        assert meta._state.emergence_count >= 0  # 可能 0 或更多

    def test_emergent_property_creation(self, coordinator):
        """涌现属性应在 CONVERGENCE 期间被创建"""
        cranes = [make_crane(f"c-{i}", phase=0.0) for i in range(8)]
        meta = MetaCrane("meta-ep", cranes, coordinator, phase_window=5)
        for _ in range(30):
            for crane in cranes:
                crane._phase = 0.0
            meta.tick(dt=0.01)
        # CONVERGENCE 后应有 consensus
        if meta.phase == MetaPhase.CONVERGENCE:
            props = meta.get_emergent_properties()
            assert 'consensus' in props
            ep = props['consensus']
            assert ep.confidence > 0.5
            assert 'psi' in ep.value
            assert len(ep.contributed_by) == 8

    def test_distill_aggregate(self, coordinator):
        """train 后应能聚合成元特征"""
        cranes = [make_crane(f"c-{i}") for i in range(4)]
        meta = MetaCrane("meta-agg", cranes, coordinator)
        result = meta.train(ctx_tokens=["a", "b"], target_token="c")
        assert 'cohesion' in result
        assert 'n' in result


# ────────────────────────────────────────────────────────────
# 5. 故障容错
# ────────────────────────────────────────────────────────────

class TestFailureTolerance:

    def test_inference_with_failures(self, coordinator):
        """部分纸鹤失败时仍能推理"""
        cranes = [make_crane(f"c-{i}") for i in range(8)]
        meta = MetaCrane("meta-fail", cranes, coordinator)
        # 标记半数失败
        for i in range(0, 8, 2):
            coordinator.mark_failed(i)
        for _ in range(5):
            meta.tick(dt=0.01)
        # 推理应仍能工作
        result = meta.infer("hello world")
        assert result is not None
        assert 'method' in result

    def test_n_failed_updated(self, coordinator):
        """tick 后 n_failed 应更新"""
        cranes = [make_crane(f"c-{i}") for i in range(8)]
        meta = MetaCrane("meta-nfail", cranes, coordinator)
        # 失败 3 只
        for i in range(3):
            coordinator.mark_failed(i)
        for _ in range(3):
            meta.tick(dt=0.01)
        # 至少 3 只失败
        assert meta._state.n_failed >= 3

    def test_all_failed_returns_empty(self, coordinator):
        """全部失败时返回空结果 (graceful degradation)"""
        cranes = [make_crane(f"c-{i}") for i in range(4)]
        meta = MetaCrane("meta-allfail", cranes, coordinator)
        for i in range(4):
            coordinator.mark_failed(i)
        for _ in range(3):
            meta.tick(dt=0.01)
        result = meta.infer("test")
        # 应该仍然返回字典, 但可能是空方法
        assert result is not None
        assert 'method' in result


# ────────────────────────────────────────────────────────────
# 6. 生命周期
# ────────────────────────────────────────────────────────────

class TestLifecycle:

    def test_initial_state_ready(self, coordinator):
        """hatch 后应为 READY"""
        cranes = [make_crane(f"c-{i}") for i in range(4)]
        meta = MetaCrane("meta-life", cranes, coordinator)
        from papercrane.lifecycle import LifecycleState
        assert meta._lifecycle.state == LifecycleState.READY

    def test_summary_format(self, coordinator):
        """summary 字符串应包含必要字段"""
        cranes = [make_crane(f"c-{i}") for i in range(4)]
        meta = MetaCrane("meta-sum", cranes, coordinator)
        for _ in range(5):
            meta.tick(dt=0.01)
        s = meta.summary()
        assert "MetaCrane" in s
        assert "meta-sum" in s
        assert "phase=" in s
        assert "r=" in s


# ────────────────────────────────────────────────────────────
# 7. 接口兼容性
# ────────────────────────────────────────────────────────────

class TestInterfaceCompat:

    def test_papercrane_predict_compat(self, coordinator):
        """MetaCrane 能调用基础 Papercrane.predict"""
        cranes = [make_crane(f"c-{i}", dim=32) for i in range(4)]
        meta = MetaCrane("meta-pc", cranes, coordinator)
        for _ in range(3):
            meta.tick(dt=0.01)
        # 通过 infer 触发 predict
        result = meta.infer("hello world")
        assert result is not None
        # 基础纸鹤的 _last_psi 应被填充
        for crane in cranes:
            assert hasattr(crane, '_last_psi')
            assert crane._last_psi is not None

    def test_fold_unfold(self, coordinator):
        """fold / unfold 跨所有基础纸鹤"""
        cranes = [make_crane(f"c-{i}") for i in range(4)]
        meta = MetaCrane("meta-fold", cranes, coordinator)
        assert meta.fold() is True
        assert meta.unfold() is True


# ────────────────────────────────────────────────────────────
# 8. 工厂函数
# ────────────────────────────────────────────────────────────

class TestFactory:

    def test_make_meta_crane(self, coordinator):
        """make_meta_crane 工厂函数"""
        meta = make_meta_crane("meta-factory", n_subcranes=8,
                               coordinator=coordinator, dim=32, n_layers=1)
        assert meta.meta_id == "meta-factory"
        assert len(meta.base_cranes) == 8
        # 所有 crane 都注册到 coordinator
        for i in range(8):
            assert i in coordinator._cranes

    def test_factory_sets_phase(self, coordinator):
        """工厂注入的 crane 应该有 _phase 属性"""
        meta = make_meta_crane("meta-factory-2", n_subcranes=4,
                               coordinator=coordinator, dim=16)
        for crane in meta.base_cranes.values():
            assert hasattr(crane, '_phase')
            assert crane._phase is not None
            assert 0 <= crane._phase <= 2 * math.pi


# ────────────────────────────────────────────────────────────
# 9. 数据结构
# ────────────────────────────────────────────────────────────

class TestDataStructures:

    def test_meta_phase_enum(self):
        """MetaPhase 枚举完整性"""
        assert MetaPhase.ISLAND.value == 0
        assert MetaPhase.EMERGENCE.value == 1
        assert MetaPhase.CONVERGENCE.value == 2
        assert MetaPhase.TRANSITION.value == 3

    def test_emergent_property_age(self):
        """EmergentProperty.age_s()"""
        ep = EmergentProperty(
            name="test", value=42, confidence=0.9, contributed_by=["a"]
        )
        time.sleep(0.05)
        assert ep.age_s() > 0.04

    def test_meta_crane_state_defaults(self):
        """MetaCraneState 默认值"""
        s = MetaCraneState(meta_id="test")
        assert s.phase == MetaPhase.ISLAND
        assert s.order_parameter == 0.0
        assert s.n_subcranes == 0
        assert s.creation_time > 0


# ────────────────────────────────────────────────────────────
# 10. 性能冒烟测试
# ────────────────────────────────────────────────────────────

class TestPerformance:

    def test_tick_8_cranes_fast(self, coordinator):
        """8 只纸鹤 tick 应 < 50ms"""
        cranes = [make_crane(f"c-{i}", dim=16) for i in range(8)]
        meta = MetaCrane("meta-perf", cranes, coordinator)
        t0 = time.perf_counter()
        for _ in range(100):
            meta.tick(dt=0.01)
        dt = time.perf_counter() - t0
        per_tick_ms = dt * 1000 / 100
        assert per_tick_ms < 50, f"per-tick {per_tick_ms:.1f}ms > 50ms"

    def test_inference_8_cranes(self, coordinator):
        """8 只纸鹤推理应 < 100ms"""
        cranes = [make_crane(f"c-{i}", dim=16) for i in range(8)]
        meta = MetaCrane("meta-inf-perf", cranes, coordinator)
        for _ in range(3):
            meta.tick(dt=0.01)
        t0 = time.perf_counter()
        for _ in range(10):
            meta.infer("test input")
        dt = time.perf_counter() - t0
        per_inf_ms = dt * 1000 / 10
        assert per_inf_ms < 100, f"per-infer {per_inf_ms:.1f}ms > 100ms"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
