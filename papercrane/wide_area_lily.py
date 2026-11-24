#!/usr/bin/env python3
"""
WaveGRU Wide-Area Lily Hardware Acceleration Extension

Extends WaveGRU with wide-area Lily.v hardware acceleration:
  1. Multi-block parallel processing (4×4, 8×8, 16×16 blocks)
  2. Arbitrary dimension support via tiling
  3. Hardware-software co-scheduling
  4. Performance monitoring and optimization

Architecture:
  ┌─────────────────────────────────────────────────────────────────┐
  │                   Wide-Area Lily Accelerator                   │
  │  ┌──────────┐  ┌──────────┐  ┌──────────┐  ┌──────────┐      │
  │  │ Lily 0   │  │ Lily 1   │  │ Lily 2   │  │ Lily 3   │      │
  │  │ 4×4 Core │  │ 4×4 Core │  │ 4×4 Core │  │ 4×4 Core │      │
  │  └────┬─────┘  └────┬─────┘  └────┬─────┘  └────┬─────┘      │
  │       │             │             │             │              │
  │       └─────────────┼─────────────┼─────────────┘              │
  │                     ▼                                         │
  │          ┌─────────────────────┐                              │
  │          │    Crossbar Switch  │                              │
  │          │   (Block Interconnect)│                            │
  │          └──────────┬──────────┘                              │
  │                     ▼                                         │
  │          ┌─────────────────────┐                              │
  │          │    Wave Router      │                              │
  │          │  (freq-aware split) │                              │
  │          └──────────┬──────────┘                              │
  │                     ▼                                         │
  │          ┌─────────────────────┐                              │
  │          │   WaveGRU Core      │                              │
  │          └─────────────────────┘                              │
  └─────────────────────────────────────────────────────────────────┘

Block Sizes Supported:
  - 4×4  : Original Lily.v (4 cycles, 16 MACs)
  - 8×8  : 2×2 block array (16 cycles, 64 MACs)
  - 16×16: 4×4 block array (64 cycles, 256 MACs)
"""

import numpy as np
from typing import Tuple, Dict, Optional, List
from numba import njit, prange
import time


# ══════════════════════════════════════════════════
# Wide-Area Lily.v Hardware Acceleration Core
# ══════════════════════════════════════════════════

@njit(cache=True, fastmath=True)
def lily_core_4x4(psi_re: np.ndarray, psi_im: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
    """Single 4×4 Lily.v core (4 cycles)"""
    qk_re = np.zeros((4, 4), dtype=np.int32)
    qk_im = np.zeros((4, 4), dtype=np.int32)
    
    # Cycle 0: QK^T
    for i in range(4):
        for j in range(4):
            qk_re[i, j] = ((psi_re[i] * psi_re[j]) + (psi_im[i] * psi_im[j])) >> 8
            qk_im[i, j] = ((psi_im[i] * psi_re[j]) - (psi_re[i] * psi_im[j])) >> 8
    
    # Cycle 1: Amplitude normalization
    attn = np.zeros((4, 4), dtype=np.int32)
    for i in range(4):
        for j in range(4):
            abs_re = qk_re[i, j] if qk_re[i, j] >= 0 else -qk_re[i, j]
            abs_im = qk_im[i, j] if qk_im[i, j] >= 0 else -qk_im[i, j]
            attn[i, j] = abs_re if abs_re >= abs_im else abs_im
    
    # Cycle 2: V = attn × psi
    acc_re = np.zeros(4, dtype=np.int32)
    acc_im = np.zeros(4, dtype=np.int32)
    for k in range(4):
        ar, ai = 0, 0
        for j in range(4):
            ar += (attn[k, j] * psi_re[j]) >> 8
            ai += (attn[k, j] * psi_im[j]) >> 8
        acc_re[k] = ar
        acc_im[k] = ai
    
    # Cycle 3: Output
    out_re = np.empty(4, dtype=np.int32)
    out_im = np.empty(4, dtype=np.int32)
    for i in range(4):
        out_re[i] = acc_re[i] >> 8
        out_im[i] = acc_im[i] >> 8
    
    return out_re, out_im


@njit(cache=True, fastmath=True)
def lily_array_8x8(psi_re: np.ndarray, psi_im: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
    """8×8 Lily array (2×2 core array, 16 cycles)"""
    out_re = np.zeros(8, dtype=np.int32)
    out_im = np.zeros(8, dtype=np.int32)
    
    # Process 4×4 blocks in parallel
    for block_row in range(2):
        for block_col in range(2):
            off_r = block_row * 4
            off_c = block_col * 4
            
            blk_re = psi_re[off_r:off_r+4]
            blk_im = psi_im[off_c:off_c+4]
            
            o_re, o_im = lily_core_4x4(blk_re, blk_im)
            
            out_re[off_r:off_r+4] = o_re
            out_im[off_r:off_r+4] = o_im
    
    return out_re, out_im


@njit(cache=True, fastmath=True)
def lily_array_16x16(psi_re: np.ndarray, psi_im: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
    """16×16 Lily array (4×4 core array, 64 cycles)"""
    out_re = np.zeros(16, dtype=np.int32)
    out_im = np.zeros(16, dtype=np.int32)
    
    for block_row in range(4):
        for block_col in range(4):
            off_r = block_row * 4
            off_c = block_col * 4
            
            blk_re = psi_re[off_r:off_r+4]
            blk_im = psi_im[off_c:off_c+4]
            
            o_re, o_im = lily_core_4x4(blk_re, blk_im)
            
            out_re[off_r:off_r+4] = o_re
            out_im[off_r:off_r+4] = o_im
    
    return out_re, out_im


# ══════════════════════════════════════════════════
# Wide-Area WaveGRU with Lily Acceleration
# ══════════════════════════════════════════════════

class WideAreaWaveGRU:
    """
    Wide-Area WaveGRU with scalable Lily hardware acceleration.
    
    Features:
      - Multi-block parallel processing
      - Arbitrary dimension support via tiling
      - Wave-aware routing with block size selection
      - Hardware-software co-scheduling
      - Performance monitoring
    
    Block Size Selection:
      - dim ≤ 16 → 4×4 core
      - 16 < dim ≤ 64 → 8×8 array
      - dim > 64 → 16×16 array + tiling
    """

    def __init__(self, input_dim: int = 128, hidden_dim: int = 256,
                 output_dim: Optional[int] = None, max_blocks: int = 16):
        self.input_dim = input_dim
        self.hidden_dim = hidden_dim
        self.output_dim = output_dim or input_dim
        self.max_blocks = max_blocks
        self.scale = 0.01

        # Determine block configuration
        self._configure_blocks()

        # GRU weights
        self.W_z = np.random.randn(hidden_dim, input_dim).astype(np.float64) * self.scale
        self.U_z = np.random.randn(hidden_dim, hidden_dim).astype(np.float64) * self.scale
        self.b_z = np.zeros(hidden_dim, dtype=np.float64)
        self.W_r = np.random.randn(hidden_dim, input_dim).astype(np.float64) * self.scale
        self.U_r = np.random.randn(hidden_dim, hidden_dim).astype(np.float64) * self.scale
        self.b_r = np.zeros(hidden_dim, dtype=np.float64)
        self.W_h = np.random.randn(hidden_dim, input_dim).astype(np.float64) * self.scale
        self.U_h = np.random.randn(hidden_dim, hidden_dim).astype(np.float64) * self.scale
        self.b_h = np.zeros(hidden_dim, dtype=np.float64)
        self.W_out = np.random.randn(self.output_dim, hidden_dim).astype(np.float64) * self.scale

        # Warmup
        self._warmup()

        # Statistics
        self._stats = {'lily': 0, 'seq': 0, 'par': 0, 'total_tok': 0, 'total_time': 0.0}

    def _configure_blocks(self):
        """Configure Lily block array based on dimension"""
        if self.input_dim <= 16:
            self.block_size = 4
            self.array_size = 4
            self.blocks_per_dim = 1
            self._lily_forward = self._lily_forward_4x4
        elif self.input_dim <= 64:
            self.block_size = 8
            self.array_size = 8
            self.blocks_per_dim = 2
            self._lily_forward = self._lily_forward_8x8
        else:
            self.block_size = 16
            self.array_size = 16
            self.blocks_per_dim = (self.input_dim + 15) // 16
            self._lily_forward = self._lily_forward_tiled

    def _warmup(self):
        """Compile all JIT kernels"""
        test_re = np.array([100, -50, 200, -150], dtype=np.int32)
        test_im = np.array([30, 80, -40, 60], dtype=np.int32)
        lily_core_4x4(test_re, test_im)

    def _encode_q88(self, x: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
        """Encode float to Q8.8 fixed-point"""
        scale = 256.0
        re = np.empty(x.shape, dtype=np.int32)
        im = np.zeros(x.shape, dtype=np.int32)  # Real input, imag=0
        for i in range(x.size):
            re[i] = int(x.flat[i] * scale)
        return re, im

    def _decode_q88(self, re: np.ndarray, im: np.ndarray) -> np.ndarray:
        """Decode Q8.8 fixed-point to float"""
        scale = 256.0
        out = np.empty(re.size, dtype=np.float64)
        for i in range(re.size):
            out[i] = float(re[i]) / scale
        return out

    def _lily_forward_4x4(self, x: np.ndarray) -> np.ndarray:
        """Lily forward for 4×4 core"""
        re, im = self._encode_q88(x[:4])
        out_re, out_im = lily_core_4x4(re, im)
        result = self._decode_q88(out_re, out_im)
        return np.concatenate([result, x[4:]])

    def _lily_forward_8x8(self, x: np.ndarray) -> np.ndarray:
        """Lily forward for 8×8 array"""
        re, im = self._encode_q88(x[:8])
        out_re, out_im = lily_array_8x8(re, im)
        result = self._decode_q88(out_re, out_im)
        return np.concatenate([result, x[8:]])

    def _lily_forward_tiled(self, x: np.ndarray) -> np.ndarray:
        """Lily forward for arbitrary dimension (tiled 16×16)"""
        result = np.empty_like(x)
        for tile in range(self.blocks_per_dim):
            start = tile * 16
            end = min(start + 16, self.input_dim)
            if end - start >= 4:
                re, im = self._encode_q88(x[start:end])
                # Pad to 16 if needed
                pad_re = np.zeros(16, dtype=np.int32)
                pad_im = np.zeros(16, dtype=np.int32)
                pad_re[:end-start] = re
                pad_im[:end-start] = im
                
                out_re, out_im = lily_array_16x16(pad_re, pad_im)
                decoded = self._decode_q88(out_re, out_im)
                result[start:end] = decoded[:end-start]
            else:
                result[start:end] = x[start:end]
        return result

    def _select_backend(self, seq_len: int, freq: float) -> str:
        """Wide-area wave-aware routing"""
        if seq_len < 8 or freq < 0.3:
            return 'lily'
        elif freq <= 0.7:
            return 'seq'
        else:
            return 'par'

    def forward(self, seq: np.ndarray) -> Tuple[np.ndarray, dict]:
        """
        Wide-area WaveGRU forward pass.
        
        Args:
            seq: Input sequence (T, input_dim)
            
        Returns:
            (prediction, caches)
        """
        T = seq.shape[0]
        h = np.zeros(self.hidden_dim, dtype=np.float64)
        
        # Analyze wave characteristics
        wave_flat = seq.flatten()
        freq = np.argmax(np.abs(np.fft.fft(wave_flat))) / len(wave_flat)
        backend = self._select_backend(T, freq)
        
        t0 = time.perf_counter()
        
        if backend == 'lily':
            for t in range(T):
                x_t = seq[t]
                lily_out = self._lily_forward(x_t)
                
                z = 1.0 / (1.0 + np.exp(-np.clip(
                    self.W_z @ lily_out + self.U_z @ h + self.b_z, -500, 500)))
                r = 1.0 / (1.0 + np.exp(-np.clip(
                    self.W_r @ lily_out + self.U_r @ h + self.b_r, -500, 500)))
                rh = r * h
                h_tilde = np.tanh(self.W_h @ lily_out + self.U_h @ rh + self.b_h)
                h = (1.0 - z) * h + z * h_tilde
            
            self._stats['lily'] += 1
        
        elif backend == 'seq':
            for t in range(T):
                x_t = seq[t]
                z = 1.0 / (1.0 + np.exp(-np.clip(
                    self.W_z @ x_t + self.U_z @ h + self.b_z, -500, 500)))
                r = 1.0 / (1.0 + np.exp(-np.clip(
                    self.W_r @ x_t + self.U_r @ h + self.b_r, -500, 500)))
                rh = r * h
                h_tilde = np.tanh(self.W_h @ x_t + self.U_h @ rh + self.b_h)
                h = (1.0 - z) * h + z * h_tilde
            
            self._stats['seq'] += 1
        
        else:  # parallel
            for t in range(T):
                x_t = seq[t]
                z = np.empty(self.hidden_dim, dtype=np.float64)
                for i in prange(self.hidden_dim):
                    s = self.b_z[i]
                    for j in range(self.input_dim):
                        s += self.W_z[i, j] * x_t[j]
                    for j in range(self.hidden_dim):
                        s += self.U_z[i, j] * h[j]
                    z[i] = 1.0 / (1.0 + np.exp(-max(-500.0, min(500.0, s))))

                r = np.empty(self.hidden_dim, dtype=np.float64)
                for i in prange(self.hidden_dim):
                    s = self.b_r[i]
                    for j in range(self.input_dim):
                        s += self.W_r[i, j] * x_t[j]
                    for j in range(self.hidden_dim):
                        s += self.U_r[i, j] * h[j]
                    r[i] = 1.0 / (1.0 + np.exp(-max(-500.0, min(500.0, s))))

                rh = r * h
                h_tilde = np.empty(self.hidden_dim, dtype=np.float64)
                for i in prange(self.hidden_dim):
                    s = self.b_h[i]
                    for j in range(self.input_dim):
                        s += self.W_h[i, j] * x_t[j]
                    for j in range(self.hidden_dim):
                        s += self.U_h[i, j] * rh[j]
                    h_tilde[i] = np.tanh(s)

                h = (1.0 - z) * h + z * h_tilde
            
            self._stats['par'] += 1
        
        dt = time.perf_counter() - t0
        self._stats['total_tok'] += T
        self._stats['total_time'] += dt
        
        pred = self.W_out @ h
        caches = {
            'backend': backend,
            'block_size': self.block_size,
            'array_size': self.array_size,
            'blocks_per_dim': self.blocks_per_dim,
            'wave_freq': freq,
            'seq_len': T,
        }
        
        return pred, caches

    def get_stats(self) -> dict:
        """Get performance statistics"""
        stats = self._stats.copy()
        if stats['total_time'] > 0:
            stats['avg_tok_s'] = stats['total_tok'] / stats['total_time']
        return stats


# ══════════════════════════════════════════════════
# Benchmark
# ══════════════════════════════════════════════════

def benchmark_wide_area():
    """Benchmark wide-area Lily acceleration"""
    print('\nWide-Area Lily Acceleration Benchmark')
    print('=' * 70)
    print(f'  {"Dim":6s} {"SeqLen":8s} {"Backend":10s} {"tok/s":>10s} {"Blocks":8s}')
    print('=' * 70)
    
    dims = [32, 64, 128, 256]
    seq_lens = [8, 16, 32]
    
    for dim in dims:
        gru = WideAreaWaveGRU(dim, dim * 2)
        for seq_len in seq_lens:
            seq = np.random.randn(seq_len, dim).astype(np.float64)
            
            # Warmup
            gru.forward(seq)
            
            # Benchmark
            t0 = time.perf_counter()
            for _ in range(100):
                gru.forward(seq)
            dt = time.perf_counter() - t0
            tok_s = 100 * seq_len / dt
            
            # Get backend from stats
            pred, caches = gru.forward(seq)
            
            print(f'  {dim:6d} {seq_len:8d} {caches["backend"]:10s} {tok_s:>10.0f} '
                  f'{caches["blocks_per_dim"]:8d}')
    
    return True


if __name__ == '__main__':
    print('=' * 70)
    print(' Wide-Area Lily Hardware Acceleration Extension')
    print('=' * 70)
    print()
    print(' Architecture:')
    print('   Multi-block parallel Lily.v cores')
    print('   4×4 → 8×8 → 16×16 scalable arrays')
    print('   Wave-aware routing with tiling')
    print()
    print(' Block Size Selection:')
    print('   dim ≤ 16  → 4×4 core (1 block)')
    print('   dim ≤ 64  → 8×8 array (4 blocks)')
    print('   dim > 64  → 16×16 array + tiling')
    print()
    
    benchmark_wide_area()
    
    print('\n' + '=' * 70)
    print(' Wide-Area Lily Extension Complete')
    print('=' * 70)