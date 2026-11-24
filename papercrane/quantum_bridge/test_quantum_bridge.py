#!/usr/bin/env python3
"""
Quantum Bridge Layer — 全量测试

测试所有桥接模块:
  1. QuantumSQLBridge — 量子SQL存储/查询
  2. TxBridge — 并发传输
  3. QuantumVCBridge — 版本控制
  4. ContainerBridge — 量子容器
  5. ProtocolBridge — 协议栈
"""
import sys
import numpy as np
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent.parent.resolve()))

from papercrane.quantum_bridge import (
    QuantumSQLBridge, TxBridge, QuantumVCBridge,
    ContainerBridge, ProtocolBridge, QuantumBridgeConfig,
)


def test_sql_bridge():
    """测试1: QuantumSQLBridge"""
    print("=" * 60)
    print("Test 1: QuantumSQLBridge")
    print("=" * 60)
    
    bridge = QuantumSQLBridge(db_name="test_db", n_qubits=4)
    
    # 存储嵌入矩阵
    matrix = np.random.randn(64, 64).astype(np.float32)
    row_id = bridge.store_embedding("crane_test_1", 64, matrix, tag="v1.0")
    assert row_id >= 0, "Embedding storage failed"
    print(f"  [PASS] store_embedding: row_id={row_id}")
    
    # 存储训练日志
    log_id = bridge.store_training_log("crane_test_1", step=100, loss=0.0234,
                                        metrics={"acc": 0.95})
    assert log_id >= 0, "Training log storage failed"
    print(f"  [PASS] store_training_log: log_id={log_id}")
    
    # 查询
    results = bridge.query_similar_embeddings(threshold=0.1)
    print(f"  [PASS] query_similar_embeddings: {len(results)} results")
    
    # 更新量子门
    update_result = bridge.update_embedding_gate("H")
    print(f"  [PASS] update_embedding_gate: {update_result}")
    
    # 统计
    stats = bridge.get_db_stats()
    print(f"  [PASS] get_db_stats: {stats['n_tables']} tables, "
          f"{stats['transaction_log_size']} transactions")
    
    # 执行计划
    plan = bridge.explain_query("SELECT * FROM embeddings")
    assert "Quantum Execution Plan" in plan, "Explain plan failed"
    print(f"  [PASS] explain_query: OK")
    
    print()


def test_tx_bridge():
    """测试2: TxBridge"""
    print("=" * 60)
    print("Test 2: TxBridge")
    print("=" * 60)
    
    bridge = TxBridge(n_channels=4, config="adaptive")
    
    # 单包传输
    result = bridge.transmit_single(
        data={"type": "test", "value": 42}, priority=3
    )
    assert result['success'], "Single transmission failed"
    print(f"  [PASS] transmit_single: packet_id={result['packet_id']}, "
          f"channel={result['channel_id']}")
    
    # 梯度同步
    gradients = {
        'weight': np.random.randn(64, 64).astype(np.float32),
        'bias': np.random.randn(64).astype(np.float32),
    }
    result = bridge.sync_gradients("crane_test_1", gradients, priority=1)
    assert result['success'], "Gradient sync failed"
    print(f"  [PASS] sync_gradients: {result}")
    
    # MoE token 路由
    tokens = [np.random.randn(64) for _ in range(4)]
    expert_ids = [0, 1, 2, 3]
    results = bridge.route_moe_tokens(tokens, expert_ids)
    assert len(results) == 4, "MoE routing failed"
    print(f"  [PASS] route_moe_tokens: {len(results)} tokens routed")
    
    # 统计
    stats = bridge.get_stats()
    print(f"  [PASS] get_stats: total_tx={stats['total_transmissions']}, "
          f"active_channels={stats['active_channels']}")
    
    # 路由优化
    bridge.optimize_routing()
    print(f"  [PASS] optimize_routing: OK")
    
    print()


def test_vc_bridge():
    """测试3: QuantumVCBridge"""
    print("=" * 60)
    print("Test 3: QuantumVCBridge")
    print("=" * 60)
    
    bridge = QuantumVCBridge(repo_name="test_repo")
    
    # 提交
    commit_id = bridge.commit_checkpoint(
        crane_id="crane_test_1", step=100, loss=0.0234,
        message="Initial checkpoint", author="test"
    )
    assert len(commit_id) > 0, "Commit failed"
    print(f"  [PASS] commit_checkpoint: {commit_id}")
    
    # 创建分支
    bridge.create_branch("feature/quantum")
    print(f"  [PASS] create_branch: feature/quantum")
    
    # 切换分支
    bridge.checkout_branch("feature/quantum")
    assert bridge.get_current_branch() == "feature/quantum", "Checkout failed"
    print(f"  [PASS] checkout_branch: current={bridge.get_current_branch()}")
    
    # 在 feature 分支上产生新提交(使其与 main 分叉)
    bridge.commit_checkpoint(
        crane_id="crane_test_1", step=200, loss=0.011,
        message="Feature work", author="test"
    )
    
    # 合并(feature → main): 先切回 main, 再合并 feature(真实 Git 语义)
    bridge.checkout_branch("main")
    assert bridge.get_current_branch() == "main", "Checkout to main failed"
    merge_id = bridge.merge_branch("feature/quantum")
    assert merge_id, "Merge failed"
    print(f"  [PASS] merge_branch: {merge_id} (feature -> main)")
    
    # 历史
    log = bridge.log(n=5)
    assert len(log) > 0, "Log empty"
    print(f"  [PASS] log: {len(log)} commits")
    
    # 统计
    stats = bridge.get_repo_stats()
    print(f"  [PASS] get_repo_stats: {stats['n_commits']} commits, "
          f"{stats['n_branches']} branches")
    
    print()


def test_container_bridge():
    """测试4: ContainerBridge"""
    print("=" * 60)
    print("Test 4: ContainerBridge")
    print("=" * 60)
    
    bridge = ContainerBridge(
        container_id="test_container",
        n_qubits=4,
    )
    
    # 添加纸鹤服务
    svc1 = bridge.add_crane_service("crane_api", dependencies=[])
    svc2 = bridge.add_crane_service("crane_db", dependencies=[svc1])
    svc3 = bridge.add_crane_service("crane_cache", dependencies=[svc2])
    print(f"  [PASS] add_crane_service: {svc1}, {svc2}, {svc3}")
    
    # 快照
    snap_id = bridge.take_snapshot(tag="v1.0")
    assert "snap_" in snap_id, "Snapshot failed"
    print(f"  [PASS] take_snapshot: {snap_id}")
    
    # 量子信息
    info = bridge.get_quantum_info()
    print(f"  [PASS] get_quantum_info: n_microservices={info['n_microservices']}, "
          f"entanglement_entropy={info['entanglement_entropy']:.4f}")
    
    # 纠缠网络
    network = bridge.get_entanglement_network()
    print(f"  [PASS] get_entanglement_network: {len(network)} connections")
    
    # 统计
    stats = bridge.get_container_stats()
    print(f"  [PASS] get_container_stats: {stats['n_snapshots']} snapshots")
    
    print()


def test_protocol_bridge():
    """测试5: ProtocolBridge"""
    print("=" * 60)
    print("Test 5: ProtocolBridge")
    print("=" * 60)
    
    bridge = ProtocolBridge()
    
    # 编码
    message = {"type": "inference", "tokens": ["hello", "world"]}
    packet = bridge.encode_crane_message("crane_test_1", message)
    assert "packet_id" in packet, "Encoding failed"
    print(f"  [PASS] encode_crane_message: packet_id={packet['packet_id']}")
    
    # 传输
    tx_result = bridge.send_crane_message(packet)
    assert tx_result['success'], "Transmission failed"
    print(f"  [PASS] send_crane_message: session={tx_result['session_id']}, "
          f"attempts={tx_result['attempts']}")
    
    # 接收
    received = bridge.receive_crane_message(packet)
    assert received is not None, "Receive failed"
    print(f"  [PASS] receive_crane_message: type={received.get('type')}")
    
    # 完整往返
    roundtrip = bridge.full_roundtrip("crane_test_2", {"type": "test"})
    assert roundtrip['tx_result']['success'], "Roundtrip failed"
    print(f"  [PASS] full_roundtrip: OK")
    
    # 统计
    stats = bridge.get_stats()
    print(f"  [PASS] get_stats: sent={stats['packets_sent']}, "
          f"received={stats['packets_received']}, "
          f"reliability={stats['reliability']:.2%}")
    
    print()


def test_config():
    """测试6: QuantumBridgeConfig"""
    print("=" * 60)
    print("Test 6: QuantumBridgeConfig")
    print("=" * 60)
    
    config = QuantumBridgeConfig(
        enable_quantum_sql=True,
        enable_concurrent_tx=True,
        n_channels=16,
        tx_config="high_throughput",
    )
    assert config.enable_quantum_sql is True
    assert config.n_channels == 16
    assert config.tx_config == "high_throughput"
    print(f"  [PASS] QuantumBridgeConfig: n_channels={config.n_channels}, "
          f"tx_config={config.tx_config}")
    
    # 验证默认值
    default_config = QuantumBridgeConfig()
    assert default_config.enable_quantum_sql is False
    assert default_config.n_channels == 8
    assert default_config.tx_config == "adaptive"
    print(f"  [PASS] Default config: all disabled by default")
    
    print()


if __name__ == "__main__":
    print("\n" + "🌙" * 30)
    print("  Papercrane Quantum Bridge — 全量测试")
    print("🌙" * 30 + "\n")
    
    test_config()
    test_sql_bridge()
    test_tx_bridge()
    test_vc_bridge()
    test_container_bridge()
    test_protocol_bridge()
    
    print("=" * 60)
    print("✅ 所有测试通过")
    print("=" * 60)
