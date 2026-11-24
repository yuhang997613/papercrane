#!/usr/bin/env python3
"""
QuantumVCBridge — 量子版本控制桥接层

将 WeaveSummer 的 checkpoint 机制映射为 QuantumVersionControl:
  - serialize.checkpoint()  → QuantumVC.commit()
  - LifecycleManager        → QuantumVC.branch() / checkout()
  - 模型回滚                → QuantumVC.merge() (量子干涉)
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
from quantum_comm import QuantumVersionControl


class QuantumVCBridge:
    """
    桥接 WeaveSummer ↔ QuantumVersionControl
    
    提供:
    - 提交纸鹤快照 (类比 git commit)
    - 创建训练分支 (用于超参数搜索/A/B测试)
    - 切换训练分支 (恢复历史状态)
    - 合并分支 (两模型参数做量子干涉式融合)
    - 推送到远程仓库
    """
    
    def __init__(self, repo_name: str = "papercrane_checkpoints"):
        self.repo = QuantumVersionControl(repo_name=repo_name)
        self._checkpoint_map: Dict[str, str] = {}  # checkpoint_name → commit_id
    
    def commit_checkpoint(self, crane_id: str, step: int,
                          loss: float, message: str = "",
                          author: str = "papercrane") -> str:
        """
        提交纸鹤快照 (类比 git commit)
        
        Returns:
            commit_id: 提交ID
        """
        msg = message or f"Step {step}, loss={loss:.4f}"
        commit_id = self.repo.commit(msg, author=f"{crane_id}_{author}")
        
        self._checkpoint_map[f"step_{step}"] = commit_id
        
        return commit_id
    
    def create_branch(self, branch_name: str):
        """创建训练分支 (用于超参数搜索/A/B测试)"""
        self.repo.branch(branch_name)
    
    def checkout_branch(self, branch_name: str):
        """切换训练分支 (恢复历史状态)"""
        self.repo.checkout(branch_name)
    
    def merge_branch(self, source_branch: str) -> str:
        """
        合并分支 (两模型参数做量子干涉式融合)
        
        在量子版本控制中，merge 是建设性/破坏性干涉:
        |ψ_merged⟩ = (|ψ_target⟩ + |ψ_source⟩) / √2
        
        Returns:
            commit_id: 合并提交ID
        """
        commit_id = self.repo.merge(source_branch)
        return commit_id
    
    def push(self) -> int:
        """推送到远程"""
        return self.repo.push()
    
    def log(self, n: int = 10) -> List[Dict]:
        """查看提交历史"""
        return self.repo.log(n=n)
    
    def get_commit(self, step: int) -> Optional[str]:
        """根据 step 获取 commit_id"""
        return self._checkpoint_map.get(f"step_{step}")
    
    def get_branches(self) -> List[str]:
        """获取所有分支列表"""
        return list(self.repo.branches.keys())
    
    def get_current_branch(self) -> str:
        """获取当前分支"""
        return self.repo.current_branch
    
    def get_repo_stats(self) -> Dict:
        """获取仓库统计"""
        return {
            'repo_name': self.repo.repo_name,
            'n_commits': len(self.repo.commits),
            'n_branches': len(self.repo.branches),
            'current_branch': self.repo.current_branch,
            'n_remote_commits': len(self.repo.remote_commits),
            'checkpoint_map_size': len(self._checkpoint_map),
        }
    
    def auto_commit(self, crane, step: int, loss: float,
                    interval: int = 100, author: str = "papercrane"):
        """
        自动提交 (每隔 interval 步)
        
        用法: 在训练循环中调用
        if step % interval == 0:
            vc_bridge.auto_commit(crane, step, loss)
        """
        if step % interval == 0:
            return self.commit_checkpoint(
                crane_id=crane.id, step=step,
                loss=loss, author=author
            )
        return None
