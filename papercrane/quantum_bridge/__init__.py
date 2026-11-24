#!/usr/bin/env python3
"""
Papercrane Quantum Bridge — 量子通信桥接层

连接 WeaveSummer papercrane 框架与量子通信 RTL 模块:
  ├── sql_bridge.py      QuantumSQL ↔ MemoryPool/serialize
  ├── tx_bridge.py       ConcurrentTx ↔ Scheduler/RPC
  ├── vc_bridge.py       QuantumVC ↔ LifecycleManager/checkpoint
  ├── container_bridge.py QuantumContainer ↔ Orchestrator/Deployer
  ├── protocol_bridge.py QDataProtocol ↔ 全局通信
  └── config.py          量子增强配置
"""

from .config import QuantumBridgeConfig
from .sql_bridge import QuantumSQLBridge
from .tx_bridge import TxBridge
from .vc_bridge import QuantumVCBridge
from .container_bridge import ContainerBridge
from .protocol_bridge import ProtocolBridge

__all__ = [
    'QuantumBridgeConfig',
    'QuantumSQLBridge',
    'TxBridge',
    'QuantumVCBridge',
    'ContainerBridge',
    'ProtocolBridge',
]
