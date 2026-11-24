#!/usr/bin/env python3
"""
QuantumSQLBridge — 量子SQL桥接层

将 WeaveSummer 的内部状态映射为 QuantumSQL 量子行:
  - Papercrane 嵌入矩阵  → QuantumTable "embeddings"
  - AgentMemory.long_term → QuantumTable "agent_memory"
  - 训练 loss_history    → QuantumTable "training_log"
  - MoE 路由统计         → QuantumTable "moe_stats"
"""
import numpy as np
import json
from typing import Dict, List, Optional, Any
from datetime import datetime

import sys
from pathlib import Path
_repo_root = Path(__file__).resolve().parent.parent.parent
if str(_repo_root) not in sys.path:
    sys.path.insert(0, str(_repo_root))
from quantum_comm import QuantumSQL, QuantumTable, QuantumRow


class QuantumSQLBridge:
    """
    桥接 WeaveSummer ↔ QuantumSQL 引擎
    
    提供:
    - 存储 Papercrane 嵌入矩阵为量子态
    - 存储 Agent 记忆为量子态
    - 基于振幅/相位查询相似嵌入
    - 训练日志的量子化存储
    """
    
    def __init__(self, db_name: str = "papercrane_quantum_db",
                 n_qubits: int = 3):
        self.db = QuantumSQL(db_name=db_name)
        self.n_qubits = n_qubits
        self._ensure_tables()
    
    def _ensure_tables(self):
        """确保必要的量子表存在"""
        tables = [
            ("embeddings", self.n_qubits),
            ("agent_memory", self.n_qubits),
            ("training_log", self.n_qubits),
            ("moe_stats", self.n_qubits),
        ]
        for name, nq in tables:
            if name not in self.db.tables:
                self.db.create_table(name, n_qubits=nq)
    
    def store_embedding(self, crane_id: str, dim: int,
                        matrix: np.ndarray, tag: str = "") -> int:
        """将纸鹤嵌入矩阵存为量子态"""
        data = {
            'crane_id': crane_id,
            'dim': dim,
            'matrix': matrix.tolist() if matrix is not None else [],
            'tag': tag,
            'timestamp': datetime.now().isoformat(),
        }
        result = self.db.execute(
            f"INSERT INTO embeddings VALUES ({json.dumps(data)})"
        )
        return result.get('row_id', -1)
    
    def store_agent_memory(self, crane_id: str,
                           memory: Dict[str, np.ndarray]) -> List[int]:
        """将 Agent 记忆存为量子态"""
        row_ids = []
        for key, value in memory.items():
            data = {
                'crane_id': crane_id,
                'key': key,
                'vector': value.tolist() if isinstance(value, np.ndarray) else value,
                'timestamp': datetime.now().isoformat(),
            }
            result = self.db.execute(
                f"INSERT INTO agent_memory VALUES ({json.dumps(data)})"
            )
            row_ids.append(result.get('row_id', -1))
        return row_ids
    
    def store_training_log(self, crane_id: str, step: int,
                           loss: float, metrics: Optional[Dict] = None) -> int:
        """存储训练日志"""
        data = {
            'crane_id': crane_id,
            'step': step,
            'loss': loss,
            'metrics': metrics or {},
            'timestamp': datetime.now().isoformat(),
        }
        result = self.db.execute(
            f"INSERT INTO training_log VALUES ({json.dumps(data)})"
        )
        return result.get('row_id', -1)
    
    def query_similar_embeddings(self, threshold: float = 0.5) -> List[Dict]:
        """基于振幅阈值查询相似嵌入"""
        result = self.db.execute(
            f"SELECT * FROM embeddings WHERE amplitude > {threshold}"
        )
        return result.get('results', [])
    
    def query_training_history(self, crane_id: str,
                                max_loss: float = 1.0) -> List[Dict]:
        """查询训练历史 (loss < threshold)"""
        result = self.db.execute(
            f"SELECT * FROM training_log WHERE amplitude > {max_loss}"
        )
        return result.get('results', [])
    
    def update_embedding_gate(self, gate: str = "H") -> Dict:
        """对嵌入量子态施加量子门"""
        result = self.db.execute(
            f"UPDATE embeddings SET gate={gate}"
        )
        return result
    
    def delete_old_memory(self, crane_id: str) -> Dict:
        """删除旧记忆 (测量坍缩)"""
        result = self.db.execute(
            f"DELETE FROM agent_memory WHERE entanglement = 0"
        )
        return result
    
    def get_db_stats(self) -> Dict:
        """获取数据库统计"""
        stats = {
            'db_name': self.db.db_name,
            'n_tables': len(self.db.tables),
            'tables': {},
            'transaction_log_size': len(self.db.transaction_log),
        }
        for name, table in self.db.tables.items():
            stats['tables'][name] = {
                'n_rows': len(table.rows),
                'n_qubits': table.n_qubits,
            }
        return stats
    
    def explain_query(self, sql: str) -> str:
        """解释SQL执行计划"""
        return self.db.explain(sql)
