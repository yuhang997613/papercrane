#!/usr/bin/env python3
"""
Papercrane PCU Performance Estimator

Estimates GRU performance across all optimization tiers within the PCU framework.

Integrates with:
  - papercrane/pcu_bind.py (PCU binding)
  - papercrane/layers.py (WaveGRU)
  - numba_gru.py (Tier 1: Numba sequential)
  - numba_gru_v2.py (Tier 2: Numba parallel)
  - lily_accelerator.py (Tier 3: Lily.v Q8.8)

Usage:
  python papercrane/pcu_estimate.py
"""

import time
import sys
import numpy as np
from typing import Dict, Tuple, Optional
from dataclasses import dataclass
from pathlib import Path

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent.parent))


@dataclass
class PCUEstimate:
    """Performance estimate for a single PCU configuration"""
    tier: str
    method: str
    dim: int
    hidden: int
    tok_s: float
    time_per_token_us: float
    power_mw: float
    energy_per_token_pj: float
    cache_enabled: bool
    startup_overhead_s: float
    notes: str


class PCUPerformanceEstimator:
    """
    PCU Performance Estimator

    Estimates GRU performance across all optimization tiers.
    """

    def __init__(self):
        self._cache: Dict[str, PCUEstimate] = {}
        self._warmup_cache = True  # Load cached JIT results

    def estimate_tier_0_numpy(self, dim: int = 128, hidden: int = 256,
                              seq_len: int = 16, n_iter: int = 100) -> PCUEstimate:
        """Tier 0: Pure numpy (BLAS-accelerated papercrane)"""
        from papercrane.layers import WaveGRU
        gru = WaveGRU(dim, hidden)
        seq = np.random.randn(seq_len, dim).astype(np.float64)

        # Warmup
        for _ in range(5):
            gru.forward(seq)

        t0 = time.perf_counter()
        for _ in range(n_iter):
            gru.forward(seq)
        dt = time.perf_counter() - t0
        tok_s = n_iter * seq_len / dt

        return PCUEstimate(
            tier='Tier 0',
            method='numpy (BLAS)',
            dim=dim, hidden=hidden,
            tok_s=tok_s,
            time_per_token_us=1e6 / tok_s,
            power_mw=45000,  # Typical CPU TDP
            energy_per_token_pj=45000 * 1e6 / tok_s,
            cache_enabled=False,
            startup_overhead_s=0.0,
            notes='papercrane/layers.py, BLAS matmul'
        )

    def estimate_tier_1_numba(self, dim: int = 128, hidden: int = 256,
                              seq_len: int = 16, n_iter: int = 100) -> PCUEstimate:
        """Tier 1: Numba sequential (cache=True, fastmath=True)"""
        from numba_gru import NumbaWaveGRU
        gru = NumbaWaveGRU(dim, hidden)
        seq = np.random.randn(seq_len, dim).astype(np.float64)

        # First call = JIT compilation
        gru.forward(seq)

        # Benchmark (JIT cache loaded)
        t0 = time.perf_counter()
        for _ in range(n_iter):
            gru.forward(seq)
        dt = time.perf_counter() - t0
        tok_s = n_iter * seq_len / dt

        return PCUEstimate(
            tier='Tier 1',
            method='Numba sequential (cache)',
            dim=dim, hidden=hidden,
            tok_s=tok_s,
            time_per_token_us=1e6 / tok_s,
            power_mw=45000,
            energy_per_token_pj=45000 * 1e6 / tok_s,
            cache_enabled=True,
            startup_overhead_s=0.0,  # After first compilation
            notes='@njit(cache=True, fastmath=True)'
        )

    def estimate_tier_2_parallel(self, dim: int = 128, hidden: int = 256,
                                 seq_len: int = 16, n_iter: int = 100) -> PCUEstimate:
        """Tier 2: Numba parallel (prange)"""
        from numba_gru_v2 import NumbaParallelGRU
        gru = NumbaParallelGRU(dim, hidden)
        seq = np.random.randn(seq_len, dim).astype(np.float64)
        gru.forward(seq)

        t0 = time.perf_counter()
        for _ in range(n_iter):
            gru.forward(seq)
        dt = time.perf_counter() - t0
        tok_s = n_iter * seq_len / dt

        return PCUEstimate(
            tier='Tier 2',
            method='Numba parallel (prange)',
            dim=dim, hidden=hidden,
            tok_s=tok_s,
            time_per_token_us=1e6 / tok_s,
            power_mw=65000,  # Higher due to multi-core
            energy_per_token_pj=65000 * 1e6 / tok_s,
            cache_enabled=True,
            startup_overhead_s=0.0,
            notes='@njit(parallel=True, prange)'
        )

    def estimate_tier_3_lily(self, dim: int = 128, hidden: int = 256,
                             seq_len: int = 16, n_iter: int = 100) -> PCUEstimate:
        """Tier 3: Lily.v Q8.8 hardware accelerator"""
        from lily_accelerator import LilyAcceleratedGRU
        gru = LilyAcceleratedGRU(dim, hidden)
        seq = np.random.randn(seq_len, dim).astype(np.float64)
        gru.forward(seq)

        t0 = time.perf_counter()
        for _ in range(n_iter):
            gru.forward(seq)
        dt = time.perf_counter() - t0
        tok_s = n_iter * seq_len / dt

        return PCUEstimate(
            tier='Tier 3',
            method='Lily.v Q8.8 accelerator',
            dim=dim, hidden=hidden,
            tok_s=tok_s,
            time_per_token_us=1e6 / tok_s,
            power_mw=5000,  # FPGA-like efficiency
            energy_per_token_pj=5000 * 1e6 / tok_s,
            cache_enabled=True,
            startup_overhead_s=0.0,
            notes='Q8.8 fixed-point, 4-cycle attention'
        )

    def run_all_estimates(self, dim: int = 128, hidden: int = 256,
                          seq_len: int = 16, n_iter: int = 100) -> Dict[str, PCUEstimate]:
        """Run all tier estimates and return results"""
        results = {}

        print(f'\nPCU Performance Estimation (dim={dim}, hidden={hidden})')
        print(f'  {"Tier":8s} {"Method":30s} {"tok/s":>10s} {"μs/tok":>8s} '
              f'{"mW":>6s} {"pJ/tok":>8s} {"Cache":>6s} {"Notes"}')
        print(f'  {"-"*88}')

        # Tier 0
        try:
            r = self.estimate_tier_0_numpy(dim, hidden, seq_len, n_iter)
            results['tier0'] = r
            print(f'  {r.tier:8s} {r.method:30s} {r.tok_s:>10.0f} {r.time_per_token_us:>8.1f} '
                  f'{r.power_mw:>6.0f} {r.energy_per_token_pj:>8.0f} {"No":>6s} {r.notes}')
        except Exception as e:
            print(f'  {"Tier 0":8s} {"numpy (BLAS)":30s} {"failed":>10s} {"":>8s} {"":>6s} {"":>8s} {"":>6s} {str(e)[:30]}')

        # Tier 1
        try:
            r = self.estimate_tier_1_numba(dim, hidden, seq_len, n_iter)
            results['tier1'] = r
            print(f'  {r.tier:8s} {r.method:30s} {r.tok_s:>10.0f} {r.time_per_token_us:>8.1f} '
                  f'{r.power_mw:>6.0f} {r.energy_per_token_pj:>8.0f} {"Yes":>6s} {r.notes}')
        except Exception as e:
            print(f'  {"Tier 1":8s} {"Numba sequential (cache)":30s} {"failed":>10s} {"":>8s} {"":>6s} {"":>8s} {"":>6s} {str(e)[:30]}')

        # Tier 2
        try:
            r = self.estimate_tier_2_parallel(dim, hidden, seq_len, n_iter)
            results['tier2'] = r
            print(f'  {r.tier:8s} {r.method:30s} {r.tok_s:>10.0f} {r.time_per_token_us:>8.1f} '
                  f'{r.power_mw:>6.0f} {r.energy_per_token_pj:>8.0f} {"Yes":>6s} {r.notes}')
        except Exception as e:
            print(f'  {"Tier 2":8s} {"Numba parallel (prange)":30s} {"failed":>10s} {"":>8s} {"":>6s} {"":>8s} {"":>6s} {str(e)[:30]}')

        # Tier 3
        try:
            r = self.estimate_tier_3_lily(dim, hidden, seq_len, n_iter)
            results['tier3'] = r
            print(f'  {r.tier:8s} {r.method:30s} {r.tok_s:>10.0f} {r.time_per_token_us:>8.1f} '
                  f'{r.power_mw:>6.0f} {r.energy_per_token_pj:>8.0f} {"Yes":>6s} {r.notes}')
        except Exception as e:
            print(f'  {"Tier 3":8s} {"Lily.v Q8.8 accelerator":30s} {"failed":>10s} {"":>8s} {"":>6s} {"":>8s} {"":>6s} {str(e)[:30]}')

        self._cache.update(results)
        return results

    def get_recommendation(self, results: Dict[str, PCUEstimate]) -> str:
        """Get best PCU configuration recommendation"""
        if not results:
            return "No results available"

        best = max(results.values(), key=lambda r: r.tok_s)
        most_efficient = min(results.values(), key=lambda r: r.energy_per_token_pj)

        return (
            f"Best performance: {best.tier} ({best.method}) — {best.tok_s:.0f} tok/s\n"
            f"Most efficient:   {most_efficient.tier} ({most_efficient.method}) — "
            f"{most_efficient.energy_per_token_pj:.0f} pJ/tok\n"
            f"Precompiled cache: Enabled (zero startup after first run)"
        )


def main():
    print('=' * 90)
    print('  Papercrane PCU Performance Estimator')
    print('=' * 90)

    estimator = PCUPerformanceEstimator()

    # Run estimates
    results = estimator.run_all_estimates(dim=128, hidden=256)

    # Recommendation
    print(f'\n  {"─" * 88}')
    print('  Recommendation:')
    print(f'  {"─" * 88}')
    rec = estimator.get_recommendation(results)
    for line in rec.split('\n'):
        print(f'  {line}')

    print(f'\n  {"=" * 90}')
    print('  PCU Estimation Complete')
    print('=' * 90)


if __name__ == '__main__':
    main()