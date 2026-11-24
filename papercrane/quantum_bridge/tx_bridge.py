#!/usr/bin/env python3
"""
TxBridge — 并发传输桥接层

将 WeaveSummer 的调度/通信映射为 AdaptiveConcurrentTransmitter:
  - 分布式训练中梯度同步
  - MoE 专家间 token 路由
  - 多纸鹤协作时的状态同步
"""
import numpy as np
from typing import Dict, List, Optional, Any, Tuple
from datetime import datetime

# Import the formal quantum_comm package (quantum_base-backed)
import sys
from pathlib import Path
_repo_root = Path(__file__).resolve().parent.parent.parent
if str(_repo_root) not in sys.path:
    sys.path.insert(0, str(_repo_root))
from quantum_comm import AdaptiveConcurrentTransmitter, ConcurrentTxConfig


class TxBridge:
    """
    桥接 WeaveSummer ↔ AdaptiveConcurrentTransmitter
    
    提供:
    - 并发传输梯度到训练节点
    - 并发将 token 路由到 MoE 专家
    - 多纸鹤状态同步 (群体智能场景)
    - 传输统计和路由优化
    """
    
    def __init__(self, n_channels: int = 8,
                 config: str = "adaptive"):
        config_map = {
            "ultra_low_latency": ConcurrentTxConfig.ULTRA_LOW_LATENCY,
            "high_throughput": ConcurrentTxConfig.HIGH_THROUGHPUT,
            "adaptive": ConcurrentTxConfig.ADAPTIVE,
            "quantum_safe": ConcurrentTxConfig.QUANTUM_SAFE,
        }
        tx_config = config_map.get(config, ConcurrentTxConfig.ADAPTIVE)
        self.transmitter = AdaptiveConcurrentTransmitter(
            n_channels=n_channels, config=tx_config
        )
        self._tx_history: List[Dict] = []
    
    def sync_gradients(self, crane_id: str,
                       gradients: Dict[str, np.ndarray],
                       priority: int = 1) -> Dict:
        """并发传输梯度到训练节点 (高优先级)"""
        grad_data = {
            'type': 'gradient',
            'crane_id': crane_id,
            'n_params': sum(v.size for v in gradients.values()),
            'timestamp': datetime.now().isoformat(),
        }
        result = self.transmitter.transmit(
            data=grad_data, priority=priority
        )
        self._tx_history.append(result)
        return result
    
    def route_moe_tokens(self, tokens: List[np.ndarray],
                          expert_assignments: List[int]) -> List[Dict]:
        """并发将 token 路由到 MoE 专家"""
        packets = []
        for tok, eid in zip(tokens, expert_assignments):
            packets.append({
                'type': 'moe_token',
                'expert_id': int(eid),
                'token_norm': float(np.linalg.norm(tok)),
                'dim': tok.shape[0] if hasattr(tok, 'shape') else 0,
            })
        results = self.transmitter.transmit_concurrent(packets)
        self._tx_history.extend(results)
        return results
    
    def sync_crane_states(self, cranes_data: List[Dict]) -> List[Dict]:
        """多纸鹤状态同步 (群体智能场景)"""
        states = []
        for cd in cranes_data:
            states.append({
                'crane_id': cd.get('crane_id', 'unknown'),
                'dim': cd.get('dim', 64),
                'step': cd.get('step', 0),
                'loss': cd.get('loss', 0.0),
            })
        results = self.transmitter.transmit_concurrent(states)
        self._tx_history.extend(results)
        return results
    
    def transmit_single(self, data: Any, priority: int = 5,
                        protocol: Optional[str] = None) -> Dict:
        """单数据包传输"""
        result = self.transmitter.transmit(
            data=data, priority=priority, protocol=protocol
        )
        self._tx_history.append(result)
        return result
    
    def get_stats(self) -> Dict:
        """获取传输统计"""
        stats = self.transmitter.get_stats()
        stats['history_size'] = len(self._tx_history)
        if self._tx_history:
            latencies = [r.get('latency_ms', 0) for r in self._tx_history]
            stats['avg_latency_ms'] = float(np.mean(latencies))
            stats['max_latency_ms'] = float(np.max(latencies))
            stats['min_latency_ms'] = float(np.min(latencies))
        return stats
    
    def optimize_routing(self):
        """优化路由 (动态调整信道参数)"""
        self.transmitter.optimize_routing()
    
    def get_channel_status(self) -> List[Dict]:
        """获取所有信道状态"""
        return list(self.transmitter.channels)
