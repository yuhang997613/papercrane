#!/usr/bin/env python3
"""
QuantumBridgeConfig — 量子通信桥接配置

所有量子增强功能的统一配置系统
"""
from dataclasses import dataclass
from typing import Optional

@dataclass
class QuantumBridgeConfig:
    """量子通信桥接配置"""
    # QuantumSQL
    enable_quantum_sql: bool = False
    max_qubits_per_table: int = 16
    sql_db_name: str = "papercrane_quantum_db"
    
    # ConcurrentTx
    enable_concurrent_tx: bool = False
    n_channels: int = 8
    tx_config: str = "adaptive"  # ultra_low_latency | high_throughput | adaptive | quantum_safe
    
    # VersionControl
    enable_version_control: bool = False
    vc_repo_name: str = "papercrane_checkpoints"
    auto_commit_interval: int = 100  # 每N步自动commit
    
    # Container
    enable_container: bool = False
    container_entangle: bool = True
    
    # Protocol
    enable_protocol: bool = False
    protocol_layers: int = 7
    
    # Performance
    batch_quantum_ops: int = 128
    cache_enabled: bool = True
