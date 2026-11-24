#!/usr/bin/env python3
"""
Papercrane Topology — PCU 拓扑管理

集成 pcu_mega_v2 的分级拓扑:
  256 PCU → 4 clusters × 64 → 可扩展到 10B
"""

import math
from typing import Dict, List, Tuple


class TopologyManager:
    def __init__(self, total: int = 256, cluster_size: int = 64):
        self.total = total
        self.cluster_size = min(cluster_size, total)
        self.n_clusters = max(1, total // self.cluster_size)
        self.clusters = [{'active': min(self.cluster_size, total - i * self.cluster_size),
                          'power': 0.0, 'tasks': []} for i in range(self.n_clusters)]

    def schedule(self, pcu_needed: int, label: str = "infer") -> Dict:
        needed_clusters = max(1, math.ceil(pcu_needed / self.cluster_size))
        for i in range(self.n_clusters):
            if i < needed_clusters:
                remain = max(1, pcu_needed - i * self.cluster_size)
                self.clusters[i]['active'] = min(self.cluster_size, remain)
                self.clusters[i]['power'] = self.clusters[i]['active'] * 0.0005
            else:
                self.clusters[i]['active'] = 0
                self.clusters[i]['power'] = 0.0001
        active = sum(c['active'] for c in self.clusters)
        power = sum(c['power'] for c in self.clusters)
        intra_delay = 3
        inter_delay = 50 * max(0, needed_clusters - 1)
        return {'task': label, 'pcu': active, 'power_w': power,
                'latency_ns': intra_delay + inter_delay,
                'clusters_active': needed_clusters}

    def summary(self) -> str:
        active = sum(c['active'] for c in self.clusters)
        power = sum(c['power'] for c in self.clusters)
        return (f"Topology: {self.total} PCU | {self.n_clusters} clusters × {self.cluster_size} "
                f"| active={active} power={power:.3f}W")