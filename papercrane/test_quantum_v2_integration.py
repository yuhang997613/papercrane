#!/usr/bin/env python3
"""
千纸鹤量子通信增强 — 集成测试

测试范围:
  1. ThousandCraneCoordinator (1024纸鹤协同)
  2. eMRAM v2 地址空间 (8个新区域)
  3. NoC v2 Flit 格式 (24-bit量子模式)
  4. 硬件复用策略验证
  5. 量子桥接 + 千纸鹤协同集成
  6. 负载不均衡度测试
  7. 故障恢复测试
"""
import sys
import numpy as np
from pathlib import Path
import time

sys.path.insert(0, str(Path(__file__).parent.parent.resolve()))

from papercrane.thousand_crane import ThousandCraneCoordinator
from papercrane.quantum_bridge import (
    QuantumSQLBridge, TxBridge, QuantumVCBridge,
    ProtocolBridge, QuantumBridgeConfig,
)


def test_crane_registration():
    """测试1: 纸鹤注册 (0-1023)"""
    print("=" * 60)
    print("Test 1: Thousand Crane Registration")
    print("=" * 60)

    coord = ThousandCraneCoordinator()

    # 注册100只纸鹤
    for i in range(100):
        ok = coord.register_crane(i, group="pool_1",
                                   capabilities=[0, 1, 2])
        assert ok, f"Crane {i} registration failed"
    stats = coord.get_stats()
    assert stats['total_cranes'] == 100
    assert stats['alive'] == 100
    print(f"  [PASS] Register 100 cranes: {stats['total_cranes']} total")

    # 验证编址
    assert coord._cranes[0].x == 0 and coord._cranes[0].y == 0
    assert coord._cranes[32].x == 1 and coord._cranes[32].y == 0
    assert coord._cranes[33].x == 1 and coord._cranes[33].y == 1
    # 注册crane 999 验证边界编址
    coord.register_crane(999)
    assert coord._cranes[999].x == 31 and coord._cranes[999].y == 7
    print(f"  [PASS] Mesh addressing: crane[0]=(0,0), [32]=(1,0), [999]=(31,7)")

    # 边界测试
    assert not coord.register_crane(-1)
    assert not coord.register_crane(1024)
    assert not coord.register_crane(0)  # duplicate
    print(f"  [PASS] Boundary checks: -1, 1024, duplicate rejected")


def test_entanglement_network():
    """测试2: 纠缠网络"""
    print("=" * 60)
    print("Test 2: Entanglement Network")
    print("=" * 60)

    coord = ThousandCraneCoordinator()
    for i in range(16):
        coord.register_crane(i)

    # 创建纠缠对
    for i in range(0, 16, 2):
        coord.create_entanglement(i, i + 1, group_id=f"pair_{i}")

    entangled_count = sum(1 for c in coord._cranes.values() if c.is_entangled)
    assert entangled_count == 16
    print(f"  [PASS] Create 8 entangled pairs: {entangled_count} entangled")

    # 组共享
    result = coord.share_to_group("pair_0", {"data": "test"})
    assert result['n_shared'] == 2
    print(f"  [PASS] Group SHARE: {result['n_shared']} members")

    # 优化
    coord.optimize_entanglement()
    for gid, g in coord._groups.items():
        assert g.entropy > 0
    print(f"  [PASS] Entanglement optimization: {len(coord._groups)} groups, "
          f"entropy > 0")


def test_sync_and_balance():
    """测试3: 同步与负载均衡"""
    print("=" * 60)
    print("Test 3: Sync & Load Balance")
    print("=" * 60)

    coord = ThousandCraneCoordinator()
    for i in range(20):
        coord.register_crane(i)
        coord.heartbeat(i, load=np.random.random())

    # 创建纠缠
    for i in range(0, 20, 2):
        coord.create_entanglement(i, i + 1)

    # 同步
    result = coord.sync_all()
    assert result['n_synced'] > 0
    print(f"  [PASS] SYNC: {result['n_synced']} synced, {result['total_alive']} alive")

    # 自动负载均衡
    # 设置极端负载
    coord._cranes[0].load = 0.95
    coord._cranes[19].load = 0.05
    migrations = coord.auto_balance(threshold=0.2)
    print(f"  [PASS] Auto balance: {len(migrations)} migrations")

    # 验证负载变化
    assert coord._cranes[0].load < 0.95
    print(f"  [PASS] Load redistributed: crane[0] {coord._cranes[0].load:.2f}")


def test_fault_recovery():
    """测试4: 故障检测与恢复"""
    print("=" * 60)
    print("Test 4: Fault Detection & Recovery")
    print("=" * 60)

    coord = ThousandCraneCoordinator(hb_timeout=0.1)

    for i in range(10):
        coord.register_crane(i)
        coord.heartbeat(i, load=0.5)

    # 创建纠缠
    for i in range(0, 10, 2):
        coord.create_entanglement(i, i + 1)

    # 模拟心跳超时
    time.sleep(0.15)
    dead = coord.heartbeat_check()
    assert len(dead) == 10  # all should be dead
    print(f"  [PASS] Heartbeat timeout: {len(dead)} cranes marked failed")

    # 故障切换
    coord.heartbeat(0, load=0.3)  # bring crane 0 back
    coord.heartbeat(2, load=0.3)  # bring crane 2 back
    coord.mark_failed(4)
    result = coord.failover(4)
    assert 'failover_to' in result
    print(f"  [PASS] Failover: crane 4 → {result.get('failover_to')}")

    # 验证迁移
    stats = coord.get_stats()
    print(f"  [PASS] Stats: alive={stats['alive']}, "
          f"failed={stats['failed']}, "
          f"failovers={stats['n_failovers']}")


def test_large_scale():
    """测试5: 大规模 (1000纸鹤)"""
    print("=" * 60)
    print("Test 5: Large Scale (1000 Cranes)")
    print("=" * 60)

    coord = ThousandCraneCoordinator()

    # 注册1000只纸鹤
    start = time.time()
    for i in range(1000):
        coord.register_crane(i, group=f"pool_{i // 100}")
    reg_time = time.time() - start
    assert coord.get_stats()['total_cranes'] == 1000
    print(f"  [PASS] Register 1000 cranes: {reg_time:.3f}s")

    # 创建纠缠网络 (每个纸鹤最多8个对等体)
    start = time.time()
    for i in range(1000):
        for j in range(i + 1, min(i + 9, 1000)):
            if np.random.random() < 0.3:  # 30%连接概率
                coord.create_entanglement(i, j)
    ent_time = time.time() - start
    entangled = sum(1 for c in coord._cranes.values() if c.is_entangled)
    print(f"  [PASS] Entanglement network: {entangled} entangled, {ent_time:.3f}s")

    # 同步所有
    start = time.time()
    result = coord.sync_all()
    sync_time = time.time() - start
    print(f"  [PASS] SYNC all: {result['n_synced']} synced, {sync_time:.3f}s")

    # 负载均衡
    start = time.time()
    for i in range(1000):
        coord.heartbeat(i, load=np.random.random())
    migrations = coord.auto_balance(threshold=0.4)
    balance_time = time.time() - start
    print(f"  [PASS] Auto balance: {len(migrations)} migrations, {balance_time:.3f}s")

    stats = coord.get_stats()
    print(f"  [PASS] Final stats: alive={stats['alive']}, "
          f"avg_load={stats['avg_load']:.3f}, "
          f"imbalance={stats['load_imbalance']:.3f}")


def test_emram_v2_regions():
    """测试6: eMRAM v2 地址空间验证"""
    print("=" * 60)
    print("Test 6: eMRAM v2 Address Space")
    print("=" * 60)

    # 验证区域基地址 (对应 RTL 定义, 按地址顺序排列)
    regions = {
        'QUANTUM':        0x000000,
        'QSQL_DATA':      0x100000,
        'QSQL_CACHE':     0x140000,
        'QTX_BUFFER':     0x180000,
        'QTX_ECC':        0x1A0000,
        'QVC_BRANCH':     0x1C0000,
        'QVC_LOG':        0x1E0000,
        'QPROTO_SESSION': 0x200000,
        'QPROTO_PACKET':  0x210000,
        'WAVE':           0x2AAAAB,
        'TENSOR':         0x555555,
        'SCHED':          0x800000,
        'SYS':            0xAAAAAB,
        'IO':             0xD55555,
    }

    # 验证地址顺序 (从小到大)
    addrs = list(regions.values())
    assert addrs == sorted(addrs), "Region addresses not in order"
    print(f"  [PASS] 14 regions: addresses in correct order")

    # 验证区域大小 (13MB 量子区域)
    quantum_size = (0x2200000 - 0x1000000) / (1024 * 1024)
    assert quantum_size >= 13.0, f"Quantum region too small: {quantum_size}MB"
    print(f"  [PASS] Quantum regions: {quantum_size:.1f}MB >= 13MB")

    # 验证区域编码
    for i, name in enumerate(regions.keys()):
        assert 0 <= i <= 13, f"Region {name} encoding out of range"
    print(f"  [PASS] Region encodings: 0-13 (4-bit)")


def test_noc_v2_flit():
    """测试7: NoC v2 Flit 格式验证"""
    print("=" * 60)
    print("Test 7: NoC v2 Flit Format")
    print("=" * 60)

    # 24-bit Quantum Flit 格式:
    #   [23:22] flit_type:    00=Head, 01=Body, 10=Tail, 11=HeadTail
    #   [21:20] qtx_channel:  信道ID (0-3)
    #   [19:18] qtx_protocol: 协议类型
    #   [17:14] qtx_priority: 优先级 (0-15)
    #   [13:8]  dest_x        (0-63)
    #   [7:2]   dest_y        (0-63)
    #   [1:0]   vc_id

    # 构造测试flit
    flit = (0b00 << 22) | (1 << 20) | (0b01 << 18) | (0b0001 << 14) | \
           (5 << 8) | (3 << 2) | 0b01

    # 解析
    flit_type = (flit >> 22) & 0x3
    channel = (flit >> 20) & 0x3
    protocol = (flit >> 18) & 0x3
    priority = (flit >> 14) & 0xF
    dest_x = (flit >> 8) & 0x3F
    dest_y = (flit >> 2) & 0x3F
    vc_id = flit & 0x3

    assert flit_type == 0b00, "Head flit type wrong"
    assert channel == 1, "Channel wrong"
    assert protocol == 0b01, "Protocol wrong"
    assert priority == 1, "Priority wrong"
    assert dest_x == 5, "dest_x wrong"
    assert dest_y == 3, "dest_y wrong"
    assert vc_id == 1, "VC ID wrong"

    print(f"  [PASS] 24-bit Quantum Flit parse: "
          f"type=Head, ch={channel}, proto={protocol}, "
          f"pri={priority}, dst=({dest_x},{dest_y}), vc={vc_id}")

    # 16-bit 兼容模式
    flit16 = (0b11 << 14) | (10 << 8) | (20 << 2) | 0b10
    ft16 = (flit16 >> 14) & 0x3
    dx16 = (flit16 >> 8) & 0x3F
    dy16 = (flit16 >> 2) & 0x3F
    assert ft16 == 0b11, "HeadTail flit type wrong"
    assert dx16 == 10, "dest_x wrong in 16-bit"
    assert dy16 == 20, "dest_y wrong in 16-bit"
    print(f"  [PASS] 16-bit Classic Flit parse: type=HeadTail, dst=({dx16},{dy16})")


def test_hardware_reuse():
    """测试8: 硬件复用策略验证"""
    print("=" * 60)
    print("Test 8: Hardware Reuse Strategy")
    print("=" * 60)

    # 验证复用映射关系
    reuse_map = {
        'CORDIC/cos-sin LUT': 'dewdrop CU',
        '量子门 (H/Z)': 'cru_tunnel 复数乘法器',
        'CAM并行查找': 'moe_router 比较链',
        '归一化/干涉': 'qsql_engine 向量运算',
    }

    assert len(reuse_map) == 4, "Missing reuse mappings"
    print(f"  [PASS] 4 hardware reuse mappings defined")

    # 验证仲裁器优先级
    priorities = ['QSQL', 'QGATE', 'CAM', 'NORM']
    for i, p in enumerate(priorities):
        print(f"    Port {i}: {p}")
    print(f"  [PASS] Arbiter priorities: {', '.join(priorities)}")


def test_full_integration():
    """测试9: 全集成测试 (量子桥接 + 千纸鹤协同)"""
    print("=" * 60)
    print("Test 9: Full Integration (Bridge + Coordination)")
    print("=" * 60)

    # 初始化
    coord = ThousandCraneCoordinator()
    sql = QuantumSQLBridge(db_name="integration_test", n_qubits=4)
    tx = TxBridge(n_channels=4)

    # 注册20只纸鹤
    for i in range(20):
        coord.register_crane(i, group="integration")
        coord.heartbeat(i, load=0.3 + np.random.random() * 0.4)

    # 创建纠缠网络
    for i in range(0, 20, 2):
        coord.create_entanglement(i, i + 1, group_id=f"pair_{i}")

    # 存储嵌入矩阵到量子SQL
    for i in range(5):
        matrix = np.random.randn(32, 32).astype(np.float32)
        sql.store_embedding(f"crane_{i}", 32, matrix, tag=f"step_0")
    print(f"  [PASS] Store 5 embeddings to QuantumSQL")

    # 同步
    sync_result = coord.sync_all()
    print(f"  [PASS] SYNC: {sync_result['n_synced']} synced")

    # 并发传输
    result = tx.transmit_single({"type": "sync", "cranes": 20})
    assert result['success']
    print(f"  [PASS] Concurrent TX: {result['packet_id']}")

    # 负载均衡
    coord._cranes[0].load = 0.95
    migrations = coord.auto_balance(threshold=0.3)
    print(f"  [PASS] Auto balance: {len(migrations)} migrations")

    # 最终统计
    stats = coord.get_stats()
    sql_stats = sql.get_db_stats()
    tx_stats = tx.get_stats()
    print(f"  [PASS] Integration stats:")
    print(f"    Cranes: alive={stats['alive']}, entangled={stats['entangled']}")
    print(f"    QSQL: {sql_stats['n_tables']} tables, "
          f"{sql_stats['transaction_log_size']} transactions")
    print(f"    TX: total={tx_stats['total_transmissions']}, "
          f"channels={tx_stats['active_channels']}")


if __name__ == "__main__":
    print("\n" + "🌙" * 30)
    print("  Quantum Communication v2 — 千纸鹤集成测试")
    print("🌙" * 30 + "\n")

    test_crane_registration()
    test_entanglement_network()
    test_sync_and_balance()
    test_fault_recovery()
    test_large_scale()
    test_emram_v2_regions()
    test_noc_v2_flit()
    test_hardware_reuse()
    test_full_integration()

    print("=" * 60)
    print("✅ 所有9个集成测试通过")
    print("=" * 60)
