#!/usr/bin/env python3
"""
ProtocolBridge — 量子数据协议栈桥接层

将 WeaveSummer 的所有外部通信映射为 QuantumDataProtocol 7层栈:
  - EEG 数据传输 (unca_*.py)
  - 多节点分布式训练
  - 模型/参数远程加载
  - Agent 工具调用通信
"""
import numpy as np
from typing import Dict, List, Optional, Any
from datetime import datetime

# Import the formal quantum_comm package (quantum_base-backed)
import sys
from pathlib import Path
_repo_root = Path(__file__).resolve().parent.parent.parent
if str(_repo_root) not in sys.path:
    sys.path.insert(0, str(_repo_root))
from quantum_comm import QuantumDataProtocol


class ProtocolBridge:
    """
    桥接 WeaveSummer ↔ QuantumDataProtocol
    
    提供:
    - 将纸鹤消息编码为量子数据包 (L6/L7)
    - 可靠传输 (L4/L5)
    - 接收 + 解码 (L2/L3)
    - 协议统计
    """
    
    def __init__(self):
        self.protocol = QuantumDataProtocol()
        self._session_log: List[Dict] = []
    
    def encode_crane_message(self, crane_id: str,
                              message: Dict) -> Dict:
        """L6/L7: 将纸鹤消息编码为量子数据包"""
        packet = self.protocol.encode({
            'source': crane_id,
            'type': message.get('type', 'inference'),
            'payload': message,
            'timestamp': datetime.now().isoformat(),
        })
        return packet
    
    def send_crane_message(self, packet: Dict) -> Dict:
        """L4/L5: 可靠传输"""
        result = self.protocol.transmit(packet)
        self._session_log.append(result)
        return result
    
    def receive_crane_message(self, packet: Dict) -> Dict:
        """L2/L3: 接收 + 解码"""
        payload = self.protocol.receive(packet)
        return payload
    
    def full_roundtrip(self, crane_id: str, message: Dict) -> Dict:
        """完整往返: 编码 → 传输 → 接收"""
        packet = self.encode_crane_message(crane_id, message)
        tx_result = self.send_crane_message(packet)
        received = self.receive_crane_message(packet)
        return {
            'tx_result': tx_result,
            'received': received,
            'packet_id': packet.get('packet_id'),
        }
    
    def get_stats(self) -> Dict:
        """获取协议统计"""
        stats = self.protocol.get_stats()
        stats['session_log_size'] = len(self._session_log)
        return stats
    
    def get_layer_status(self) -> Dict:
        """获取各层状态"""
        return self.protocol.layers
    
    def reset_stats(self):
        """重置统计"""
        self.protocol.stats = {
            'packets_sent': 0,
            'packets_received': 0,
            'errors': 0,
            'retransmissions': 0,
        }
        self._session_log = []
