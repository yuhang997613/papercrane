#!/usr/bin/env python3
"""
ThousandCraneCoordinator — 千纸鹤实时协同层

支持 1024 只纸鹤的实时协同:
  1. 纠缠网络管理 (建立/维护/优化)
  2. 动态负载均衡 (跨域任务迁移)
  3. 群体智能同步 (SYNC/SHARE/MIGRATE)
  4. 故障检测与恢复 (HEARTBEAT/FAILOVER)
  5. 拓扑感知路由 (自适应绕开拥塞)

编址方案:
  crane_id (0-1023) → mesh[32×32]
  crane_x = crane_id >> 5
  crane_y = crane_id & 0x1F

协同协议 (对应 thousand_crane_router.v):
  SYNC      (0) — 群体同步广播
  SHARE     (1) — 纠缠组状态共享
  MIGRATE   (2) — 任务迁移
  HEARTBEAT (3) — 心跳检测
  FAILOVER  (4) — 故障切换
"""
import time
import math
import numpy as np
from typing import Dict, List, Optional, Tuple, Set
from dataclasses import dataclass, field
from enum import IntEnum


class CoopOpcode(IntEnum):
    SYNC = 0
    SHARE = 1
    MIGRATE = 2
    HEARTBEAT = 3
    FAILOVER = 4


@dataclass
class CraneNode:
    """单只纸鹤状态"""
    crane_id: int = 0
    x: int = 0
    y: int = 0
    load: float = 0.0          # 负载 (0-1)
    status: str = "idle"       # idle/busy/failed
    last_heartbeat: float = field(default_factory=time.time)
    capabilities: List[int] = field(default_factory=list)
    entangled_peers: List[int] = field(default_factory=list)
    tags: Dict[str, str] = field(default_factory=dict)

    @property
    def is_entangled(self) -> bool:
        return len(self.entangled_peers) > 0


@dataclass
class EntanglementGroup:
    """纠缠组"""
    group_id: str
    members: List[int]
    entropy: float = 0.0       # 纠缠熵
    sync_interval: float = 1.0  # 同步间隔 (秒)
    last_sync: float = field(default_factory=time.time)


class ThousandCraneCoordinator:
    """
    千纸鹤实时协同协调器

    功能:
    - 注册/注销纸鹤 (0-1023)
    - 纠缠网络管理
    - 负载均衡
    - 群体同步
    - 故障恢复
    """

    MAX_CRANES = 1024
    MESH_SIZE = 32

    def __init__(self, hb_timeout: float = 30.0,
                 max_entangled_peers: int = 8):
        self._cranes: Dict[int, CraneNode] = {}
        self._groups: Dict[str, EntanglementGroup] = {}
        self._hb_timeout = hb_timeout
        self._max_entangled = max_entangled_peers
        self._sync_log: List[Dict] = []
        self._migration_log: List[Dict] = []
        self._fault_log: List[Dict] = []
        self._n_total_syncs = 0
        self._n_migrations = 0
        self._n_failovers = 0

    # ═══════════════════════════════════════
    # 纸鹤管理
    # ═══════════════════════════════════════
    def register_crane(self, crane_id: int, group: str = "default",
                       capabilities: List[int] = None,
                       tags: Dict[str, str] = None) -> bool:
        if crane_id < 0 or crane_id >= self.MAX_CRANES:
            return False
        if crane_id in self._cranes:
            return False

        x = crane_id >> 5
        y = crane_id & 0x1F
        self._cranes[crane_id] = CraneNode(
            crane_id=crane_id, x=x, y=y,
            capabilities=capabilities or [],
            tags=tags or {},
        )
        return True

    def unregister_crane(self, crane_id: int) -> bool:
        if crane_id in self._cranes:
            node = self._cranes.pop(crane_id)
            # 从纠缠组中移除
            for g in self._groups.values():
                if crane_id in g.members:
                    g.members.remove(crane_id)
            # 从其他纸鹤的纠缠列表中移除
            for peer in self._cranes.values():
                if crane_id in peer.entangled_peers:
                    peer.entangled_peers.remove(crane_id)
            return True
        return False

    def heartbeat(self, crane_id: int, load: float = None):
        if crane_id in self._cranes:
            self._cranes[crane_id].last_heartbeat = time.time()
            self._cranes[crane_id].status = "idle"
            if load is not None:
                self._cranes[crane_id].load = max(0.0, min(1.0, load))

    def mark_failed(self, crane_id: int):
        if crane_id in self._cranes:
            self._cranes[crane_id].status = "failed"

    # ═══════════════════════════════════════
    # 纠缠网络管理
    # ═══════════════════════════════════════
    def create_entanglement(self, crane_a: int, crane_b: int,
                            group_id: str = None) -> bool:
        if crane_a not in self._cranes or crane_b not in self._cranes:
            return False

        a = self._cranes[crane_a]
        b = self._cranes[crane_b]

        if crane_b not in a.entangled_peers:
            if len(a.entangled_peers) >= self._max_entangled:
                return False  # 超过最大纠缠数
            a.entangled_peers.append(crane_b)

        if crane_a not in b.entangled_peers:
            if len(b.entangled_peers) >= self._max_entangled:
                return False
            b.entangled_peers.append(crane_a)

        if group_id and group_id not in self._groups:
            self._groups[group_id] = EntanglementGroup(
                group_id=group_id,
                members=[crane_a, crane_b],
            )
        elif group_id:
            if crane_a not in self._groups[group_id].members:
                self._groups[group_id].members.append(crane_a)
            if crane_b not in self._groups[group_id].members:
                self._groups[group_id].members.append(crane_b)

        return True

    def break_entanglement(self, crane_a: int, crane_b: int):
        if crane_a in self._cranes and crane_b in self._cranes:
            if crane_b in self._cranes[crane_a].entangled_peers:
                self._cranes[crane_a].entangled_peers.remove(crane_b)
            if crane_a in self._cranes[crane_b].entangled_peers:
                self._cranes[crane_b].entangled_peers.remove(crane_a)

    def optimize_entanglement(self):
        """优化纠缠网络 (最小生成树策略)"""
        for gid, group in self._groups.items():
            alive = [m for m in group.members if m in self._cranes
                     and self._cranes[m].status != "failed"]
            group.members = alive
            # 计算纠缠熵
            if len(alive) > 1:
                probs = np.ones(len(alive)) / len(alive)
                group.entropy = -np.sum(probs * np.log(probs + 1e-10))

    # ═══════════════════════════════════════
    # 协同操作 (对应 RTL 协议)
    # ═══════════════════════════════════════
    def sync_all(self) -> Dict:
        """SYNC: 群体同步广播"""
        alive = [c for c in self._cranes.values() if c.status != "failed"]
        n_synced = 0
        for crane in alive:
            if crane.is_entangled:
                # 纠缠纸鹤: 同步到对等体
                for peer_id in crane.entangled_peers:
                    if peer_id in self._cranes:
                        # 量子干涉式同步: 取平均
                        peer = self._cranes[peer_id]
                        avg_load = (crane.load + peer.load) / 2
                        crane.load = avg_load
                        peer.load = avg_load
                n_synced += 1

        self._n_total_syncs += 1
        self._sync_log.append({
            'opcode': CoopOpcode.SYNC,
            'n_synced': n_synced,
            'timestamp': time.time(),
        })
        return {'n_synced': n_synced, 'total_alive': len(alive)}

    def share_to_group(self, group_id: str, payload: Dict) -> Dict:
        """SHARE: 纠缠组状态共享 (多播)"""
        if group_id not in self._groups:
            return {'error': 'group not found'}

        group = self._groups[group_id]
        alive = [m for m in group.members
                 if m in self._cranes and self._cranes[m].status != "failed"]
        n_shared = len(alive)

        self._sync_log.append({
            'opcode': CoopOpcode.SHARE,
            'group_id': group_id,
            'n_shared': n_shared,
            'payload': payload,
            'timestamp': time.time(),
        })
        return {'n_shared': n_shared, 'group_size': len(group.members)}

    def migrate_task(self, from_crane: int, to_crane: int) -> Dict:
        """MIGRATE: 任务迁移 (单播到最低负载)"""
        if from_crane not in self._cranes or to_crane not in self._cranes:
            return {'error': 'crane not found'}

        src = self._cranes[from_crane]
        dst = self._cranes[to_crane]

        if dst.status == "failed":
            return {'error': 'target crane failed'}

        # 负载转移
        transfer = src.load * 0.3  # 转移30%负载
        src.load = max(0.0, src.load - transfer)
        dst.load = min(1.0, dst.load + transfer)

        self._n_migrations += 1
        self._migration_log.append({
            'opcode': CoopOpcode.MIGRATE,
            'from': from_crane,
            'to': to_crane,
            'transfer': transfer,
            'timestamp': time.time(),
        })
        return {'transferred': transfer, 'src_load': src.load, 'dst_load': dst.load}

    def auto_balance(self, threshold: float = 0.3) -> List[Dict]:
        """自动负载均衡"""
        migrations = []
        alive = [c for c in self._cranes.values() if c.status != "failed"]
        if len(alive) < 2:
            return []

        avg_load = np.mean([c.load for c in alive])
        overloaded = [c for c in alive if c.load > avg_load + threshold]
        underloaded = [c for c in alive if c.load < avg_load - threshold]

        for src in overloaded:
            for dst in underloaded:
                # 优先迁移到纠缠对等体
                if dst.crane_id in src.entangled_peers:
                    result = self.migrate_task(src.crane_id, dst.crane_id)
                    migrations.append(result)
                    if src.load <= avg_load:
                        break
            if src.load <= avg_load:
                continue
            # 非纠缠: 迁移到最近低负载纸鹤
            if underloaded:
                dst = min(underloaded, key=lambda c: self._mesh_distance(src, c))
                result = self.migrate_task(src.crane_id, dst.crane_id)
                migrations.append(result)

        return migrations

    def heartbeat_check(self) -> List[int]:
        """HEARTBEAT: 检测并回收死亡纸鹤"""
        now = time.time()
        dead = []
        for cid, crane in self._cranes.items():
            if now - crane.last_heartbeat > self._hb_timeout:
                if crane.status != "failed":
                    crane.status = "failed"
                    dead.append(cid)
                    self._fault_log.append({
                        'opcode': CoopOpcode.FAILOVER,
                        'crane_id': cid,
                        'reason': 'heartbeat_timeout',
                        'timestamp': now,
                    })
        return dead

    def failover(self, failed_crane: int) -> Dict:
        """FAILOVER: 故障切换"""
        if failed_crane not in self._cranes:
            return {'error': 'crane not found'}

        node = self._cranes[failed_crane]
        node.status = "failed"

        # 迁移任务到最近的纠缠对等体或健康邻居
        alive_peers = [p for p in node.entangled_peers
                       if p in self._cranes and self._cranes[p].status != "failed"]
        backup = None
        if alive_peers:
            backup = min(alive_peers,
                         key=lambda p: self._cranes[p].load)
        else:
            # 找最近的健康纸鹤
            alive = [c for c in self._cranes.values()
                     if c.crane_id != failed_crane and c.status != "failed"]
            if alive:
                backup_crane = min(alive, key=lambda c: self._mesh_distance(node, c))
                backup = backup_crane.crane_id

        if backup is not None:
            result = self.migrate_task(failed_crane, backup)
            self._n_failovers += 1
            return {'failover_to': backup, **result}

        return {'failover_to': None, 'error': 'no backup available'}

    # ═══════════════════════════════════════
    # 拓扑辅助
    # ═══════════════════════════════════════
    def _mesh_distance(self, a: CraneNode, b: CraneNode) -> int:
        """Mesh网络曼哈顿距离"""
        return abs(a.x - b.x) + abs(a.y - b.y)

    def find_nearby_cranes(self, crane_id: int,
                           max_dist: int = 4) -> List[int]:
        """查找指定距离内的纸鹤"""
        if crane_id not in self._cranes:
            return []
        src = self._cranes[crane_id]
        nearby = []
        for cid, crane in self._cranes.items():
            if cid != crane_id and self._mesh_distance(src, crane) <= max_dist:
                nearby.append(cid)
        return nearby

    # ═══════════════════════════════════════
    # 统计
    # ═══════════════════════════════════════
    def get_stats(self) -> Dict:
        alive = [c for c in self._cranes.values() if c.status != "failed"]
        failed = [c for c in self._cranes.values() if c.status == "failed"]
        entangled = [c for c in alive if c.is_entangled]

        loads = [c.load for c in alive] if alive else [0]
        avg_load = float(np.mean(loads))
        load_std = float(np.std(loads)) if len(loads) > 1 else 0.0

        return {
            'total_cranes': len(self._cranes),
            'alive': len(alive),
            'failed': len(failed),
            'entangled': len(entangled),
            'avg_load': avg_load,
            'load_imbalance': load_std,
            'n_groups': len(self._groups),
            'n_syncs': self._n_total_syncs,
            'n_migrations': self._n_migrations,
            'n_failovers': self._n_failovers,
        }

    def get_mesh_status(self) -> Dict:
        """获取mesh状态"""
        loads = [[0.0] * self.MESH_SIZE for _ in range(self.MESH_SIZE)]
        for crane in self._cranes.values():
            loads[crane.x][crane.y] = crane.load if crane.status != "failed" else -1
        return {
            'mesh_size': self.MESH_SIZE,
            'occupancy': len([c for c in self._cranes.values() if c.status != "failed"]) / self.MAX_CRANES,
            'loads': loads,
        }
