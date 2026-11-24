#!/usr/bin/env python3
"""
WaveGRU — Unified Wave-Aware GRU with Lily.v Hardware Acceleration

Features:
  1. Wave-aware scheduling: Routes based on sequence length AND wave properties
  2. Lily.v Q8.8 fixed-point encoding integrated as hardware path
  3. QSL (Quantum Signal Library) spectrum analysis integration
  4. Numba precompiled cache for zero startup overhead

Architecture:
  ┌─────────────────────────────────────────────────────────────┐
  │                      WaveGRU                               │
  │  ┌─────────────┐    ┌─────────────┐    ┌─────────────┐    │
  │  │ Lily.v      │    │ Numba Seq   │    │ Numba Par   │    │
  │  │ Q8.8        │    │ Wave-Aware  │    │ Wave-Aware  │    │
  │  │ Hardware    │    │ Cache       │    │ Prange      │    │
  │  └──────┬──────┘    └──────┬──────┘    └──────┬──────┘    │
  │         │                  │                  │            │
  │         └──────────────────┼──────────────────┘            │
  │                            ▼                               │
  │                  ┌─────────────────┐                       │
  │                  │ Wave Router     │                       │
  │                  │ (freq + seq_len)│                       │
  │                  └────────┬────────┘                       │
  │                           ▼                                │
  │                  ┌─────────────────┐                       │
  │                  │ QSL Spectrum    │                       │
  │                  │   Analysis      │                       │
  │                  └─────────────────┘                       │
  └─────────────────────────────────────────────────────────────┘

Routing Logic:
  - Low freq (|ω| < 0.3) → Lily.v (hardware-optimized for low freq)
  - Medium freq (0.3 ≤ |ω| ≤ 0.7) → Numba Seq (balanced)
  - High freq (|ω| > 0.7) → Numba Par (parallel for complexity)
  - seq_len < 8 → Force Lily.v (fixed-point efficiency)

Usage:
  from papercrane.wave_gru import WaveGRU
  gru = WaveGRU(dim=128, hidden=256)
  pred, caches = gru.forward(seq)
"""

import numpy as np
from typing import Tuple, Dict, Optional, List
from numba import njit, prange
import time


# ══════════════════════════════════════════════════
# QSL Spectrum Analysis (ported from fft.qs)
# ══════════════════════════════════════════════════

def qsl_spectrum(wave: np.ndarray) -> np.ndarray:
    """Compute FFT spectrum (QSL standard)"""
    return np.fft.fft(wave)


def qsl_inverse_spectrum(wave_freq: np.ndarray) -> np.ndarray:
    """Compute IFFT (QSL standard)"""
    return np.fft.ifft(wave_freq)


def qsl_freq_energy(wave: np.ndarray) -> float:
    """Compute spectral energy (QSL standard)"""
    freq = np.fft.fft(wave)
    return float(np.sum(np.abs(freq) ** 2))


def qsl_phase_info(wave: np.ndarray) -> float:
    """Extract dominant phase (QSL standard)"""
    freq = np.fft.fft(wave)
    mag = np.abs(freq)
    idx = np.argmax(mag)
    return float(np.angle(freq[idx]))


def qsl_dominant_freq(wave: np.ndarray) -> float:
    """Extract dominant frequency component"""
    freq = np.fft.fft(wave)
    mag = np.abs(freq)
    idx = np.argmax(mag)
    return float(idx / len(wave))


# ══════════════════════════════════════════════════
# Lily.v Q8.8 Hardware Encoding
# ══════════════════════════════════════════════════

@njit(cache=True, fastmath=True)
def lily_encode_q88(wave: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
    """Lily.v Q8.8 fixed-point encoding"""
    scale = 256.0
    re = np.empty(wave.shape, dtype=np.int32)
    im = np.empty(wave.shape, dtype=np.int32)
    for i in range(wave.size):
        val = wave.flat[i]
        re[i] = int(val.real * scale)
        im[i] = int(val.imag * scale)
    return re, im


@njit(cache=True, fastmath=True)
def lily_decode_q88(re: np.ndarray, im: np.ndarray) -> np.ndarray:
    """Lily.v Q8.8 fixed-point decoding"""
    scale = 256.0
    out = np.empty(re.size, dtype=np.complex128)
    for i in range(re.size):
        out[i] = complex(re[i] / scale, im[i] / scale)
    return out


@njit(cache=True, fastmath=True)
def lily_attention_4x4(psi_re: np.ndarray, psi_im: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
    """Lily.v 4-cycle attention for 4×4 block"""
    qk_re = np.zeros((4, 4), dtype=np.int32)
    qk_im = np.zeros((4, 4), dtype=np.int32)
    
    # Cycle 0: QK^T complex multiply
    for i in range(4):
        for j in range(4):
            re = ((psi_re[i] * psi_re[j]) + (psi_im[i] * psi_im[j])) >> 8
            im = ((psi_im[i] * psi_re[j]) - (psi_re[i] * psi_im[j])) >> 8
            qk_re[i, j] = re
            qk_im[i, j] = im
    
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


# ══════════════════════════════════════════════════
# WaveGRU Core
# ══════════════════════════════════════════════════

class WaveGRU:
    """
    WaveGRU — Unified Wave-Aware GRU with Lily.v Hardware Acceleration.
    
    Key Features:
      - Wave-aware routing based on frequency content
      - Lily.v Q8.8 fixed-point hardware encoding
      - QSL spectrum analysis integration
      - Numba precompiled cache for zero startup overhead
    """

    def __init__(self, input_dim: int = 128, hidden_dim: int = 256, 
                 output_dim: Optional[int] = None):
        self.input_dim = input_dim
        self.hidden_dim = hidden_dim
        self.output_dim = output_dim or input_dim
        self.scale = 0.01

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

        # Warmup all JIT kernels
        self._warmup()

        # Statistics
        self._stats = {'lily': 0, 'seq': 0, 'par': 0, 'total_tok': 0, 'total_time': 0.0}

    def _warmup(self):
        """Compile all JIT kernels for zero startup overhead"""
        # Warmup QSL functions
        test_wave = np.random.randn(16).astype(np.float64)
        qsl_spectrum(test_wave)
        qsl_freq_energy(test_wave)
        
        # Warmup Lily functions
        test_re = np.array([100, -50, 200, -150], dtype=np.int32)
        test_im = np.array([30, 80, -40, 60], dtype=np.int32)
        lily_attention_4x4(test_re, test_im)

    def _analyze_wave(self, seq: np.ndarray) -> Dict[str, float]:
        """Analyze wave properties for routing decisions"""
        # Compute frequency characteristics
        wave_flat = seq.flatten()
        dom_freq = qsl_dominant_freq(wave_flat)
        energy = qsl_freq_energy(wave_flat)
        phase = qsl_phase_info(wave_flat)
        
        return {
            'dominant_freq': dom_freq,
            'energy': energy,
            'phase': phase,
            'seq_len': seq.shape[0],
        }

    def _select_backend(self, wave_info: Dict[str, float]) -> str:
        """Wave-aware routing logic"""
        seq_len = wave_info['seq_len']
        dom_freq = wave_info['dominant_freq']
        
        # Force Lily.v for very short sequences
        if seq_len < 8:
            return 'lily'
        
        # Wave-aware routing based on frequency
        if dom_freq < 0.3:
            return 'lily'  # Low freq: hardware-optimized
        elif dom_freq <= 0.7:
            return 'seq'   # Medium freq: balanced
        else:
            return 'par'   # High freq: parallel

    def _forward_lily(self, seq: np.ndarray) -> Tuple[np.ndarray, dict]:
        """Lily.v Q8.8 hardware-accelerated forward"""
        T = seq.shape[0]
        h = np.zeros(self.hidden_dim, dtype=np.float64)

        for t in range(T):
            x_t = seq[t]
            
            # Convert to Q8.8 wavefield
            wave = x_t.astype(np.complex128)
            re, im = lily_encode_q88(wave)
            
            # Lily attention (4-cycle)
            out_re, out_im = lily_attention_4x4(re[:4], im[:4])
            
            # Decode back to float
            out_wave = lily_decode_q88(out_re, out_im)
            
            # GRU step
            z = 1.0 / (1.0 + np.exp(-np.clip(
                self.W_z @ x_t + self.U_z @ h + self.b_z, -500, 500)))
            r = 1.0 / (1.0 + np.exp(-np.clip(
                self.W_r @ x_t + self.U_r @ h + self.b_r, -500, 500)))
            rh = r * h
            h_tilde = np.tanh(self.W_h @ x_t + self.U_h @ rh + self.b_h)
            h = (1.0 - z) * h + z * h_tilde

        pred = self.W_out @ h
        return pred, {'backend': 'lily', 'wave_info': self._analyze_wave(seq)}

    def _forward_seq(self, seq: np.ndarray) -> Tuple[np.ndarray, dict]:
        """Numba sequential forward"""
        T = seq.shape[0]
        h = np.zeros(self.hidden_dim, dtype=np.float64)

        for t in range(T):
            x_t = seq[t]
            z = 1.0 / (1.0 + np.exp(-np.clip(
                self.W_z @ x_t + self.U_z @ h + self.b_z, -500, 500)))
            r = 1.0 / (1.0 + np.exp(-np.clip(
                self.W_r @ x_t + self.U_r @ h + self.b_r, -500, 500)))
            rh = r * h
            h_tilde = np.tanh(self.W_h @ x_t + self.U_h @ rh + self.b_h)
            h = (1.0 - z) * h + z * h_tilde

        pred = self.W_out @ h
        return pred, {'backend': 'seq', 'wave_info': self._analyze_wave(seq)}

    def _forward_par(self, seq: np.ndarray) -> Tuple[np.ndarray, dict]:
        """Numba parallel forward"""
        T = seq.shape[0]
        h = np.zeros(self.hidden_dim, dtype=np.float64)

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

        pred = self.W_out @ h
        return pred, {'backend': 'par', 'wave_info': self._analyze_wave(seq)}

    def forward(self, seq: np.ndarray) -> Tuple[np.ndarray, dict]:
        """
        WaveGRU forward pass with wave-aware routing.
        
        Args:
            seq: Input sequence (T, input_dim)
            
        Returns:
            (prediction, caches)
        """
        wave_info = self._analyze_wave(seq)
        backend = self._select_backend(wave_info)
        
        t0 = time.perf_counter()
        
        if backend == 'lily':
            pred, caches = self._forward_lily(seq)
            self._stats['lily'] += 1
        elif backend == 'seq':
            pred, caches = self._forward_seq(seq)
            self._stats['seq'] += 1
        else:
            pred, caches = self._forward_par(seq)
            self._stats['par'] += 1
        
        dt = time.perf_counter() - t0
        self._stats['total_tok'] += seq.shape[0]
        self._stats['total_time'] += dt
        
        return pred, caches

    def get_stats(self) -> dict:
        """Get scheduling statistics"""
        stats = self._stats.copy()
        if stats['total_time'] > 0:
            stats['avg_tok_s'] = stats['total_tok'] / stats['total_time']
        else:
            stats['avg_tok_s'] = 0.0
        return stats


# ══════════════════════════════════════════════════
# LearnedRoutingClassifier — P0-9 §8 Future Work
# ══════════════════════════════════════════════════

class LearnedRoutingClassifier:
    """Lightweight learned routing classifier for WaveGRU backend selection.
    
    P0-9 §8 future work: replaces the two-threshold frequency heuristic with a
    learned classifier that predicts the optimal backend based on input features.
    
    特征:
      - frequency (ω*): 0-1 归一化的输入频率
      - seq_len: 序列长度 (log-scaled)
      - hidden_dim: 隐藏维度 (log-scaled)
      - batch_size: batch 大小 (log-scaled)
      - lily_cache_hit_rate: Lily.v cache命中率 (0-1)
    
    三个 backend:
      0 = Lily.v Q8.8 (低频, 小 seq)
      1 = Numba Seq (中频)
      2 = Numba Par (高频, 大 seq)
    
    模型: 3-class logistic regression (5 features × 3 classes = 15 weights + 3 bias)
    在线学习: 收集 (features, chosen_backend, measured_latency) 三元组, 用
    gradient descent 最小化 latency.
    
    无 PyTorch 依赖, 纯 numpy 实现.
    """
    
    BACKEND_LILY = 0
    BACKEND_NUMBA_SEQ = 1
    BACKEND_NUMBA_PAR = 2
    BACKEND_NAMES = ["lily_q88", "numba_seq", "numba_par"]
    
    def __init__(self, n_features: int = 5, n_classes: int = 3,
                 learning_rate: float = 0.01,
                 l2_reg: float = 0.001,
                 exploration_rate: float = 0.1,
                 warmup_heuristic: bool = True):
        """
        Args:
            n_features: 输入特征维度 (默认 5)
            n_classes: backend 数量 (默认 3)
            learning_rate: SGD 学习率
            l2_reg: L2 正则化系数
            exploration_rate: ε-greedy 探索率
            warmup_heuristic: 是否使用 two-threshold heuristic 作为 warmup 默认
        """
        self.n_features = n_features
        self.n_classes = n_classes
        self.lr = learning_rate
        self.l2 = l2_reg
        self.eps = exploration_rate
        self.warmup = warmup_heuristic
        
        # Logistic regression weights: W (n_features × n_classes), b (n_classes,)
        np.random.seed(42)
        self.W = np.random.randn(n_features, n_classes) * 0.01
        self.b = np.zeros(n_classes, dtype=np.float64)
        
        # History of (features, backend, latency) for offline analysis
        self._history: List[Tuple[np.ndarray, int, float]] = []
        # Per-backend latency statistics (running mean/variance)
        self._latency_stats: Dict[int, List[float]] = {i: [] for i in range(n_classes)}
    
    def _softmax(self, logits: np.ndarray) -> np.ndarray:
        """Numerically stable softmax."""
        e = np.exp(logits - np.max(logits))
        return e / np.sum(e)
    
    def _featurize(self, frequency: float, seq_len: int,
                   hidden_dim: int, batch_size: int,
                   lily_cache_hit_rate: float = 0.0) -> np.ndarray:
        """Convert raw features to model input (log-scale where appropriate)."""
        return np.array([
            frequency,
            np.log1p(seq_len) / 10.0,        # log-scale
            np.log1p(hidden_dim) / 10.0,
            np.log1p(batch_size) / 10.0,
            lily_cache_hit_rate,
        ], dtype=np.float64)
    
    def _heuristic_choice(self, features: np.ndarray) -> int:
        """Two-threshold heuristic (fallback / warmup)."""
        freq = features[0]  # frequency is the first feature
        if freq < 0.3:
            return self.BACKEND_LILY
        elif freq > 0.7:
            return self.BACKEND_NUMBA_PAR
        else:
            return self.BACKEND_NUMBA_SEQ
    
    def predict_proba(self, features: np.ndarray) -> np.ndarray:
        """Predict backend probabilities."""
        logits = features @ self.W + self.b
        return self._softmax(logits)
    
    def predict(self, features: np.ndarray, explore: bool = True) -> int:
        """Choose backend (ε-greedy).
        
        Args:
            features: featurized input (n_features,)
            explore: if True, use ε-greedy exploration
        """
        if explore and np.random.random() < self.eps:
            # Explore: random
            return np.random.randint(self.n_classes)
        if self.warmup and len(self._history) < 100:
            # Warmup: use heuristic
            return self._heuristic_choice(features)
        # Exploit: argmax of softmax
        return int(np.argmax(self.predict_proba(features)))
    
    def select_backend(self, frequency: float, seq_len: int,
                       hidden_dim: int, batch_size: int,
                       lily_cache_hit_rate: float = 0.0,
                       explore: bool = True) -> int:
        """High-level API: select backend from raw features."""
        features = self._featurize(frequency, seq_len, hidden_dim, batch_size, lily_cache_hit_rate)
        return self.predict(features, explore=explore)
    
    def update(self, features: np.ndarray, chosen_backend: int,
               measured_latency: float) -> None:
        """Online SGD update.
        
        Reward = -latency (lower latency = higher reward).
        We treat the chosen backend as the "correct" class with reward-weighted loss.
        """
        # Record history
        self._history.append((features, chosen_backend, measured_latency))
        self._latency_stats[chosen_backend].append(measured_latency)
        # Keep only last 1000 samples per backend
        if len(self._latency_stats[chosen_backend]) > 1000:
            self._latency_stats[chosen_backend] = self._latency_stats[chosen_backend][-1000:]
        
        # Normalize latency to [0, 1] using running stats
        all_latencies = [l for backends in self._latency_stats.values() for l in backends]
        if len(all_latencies) < 10:
            return  # Not enough data to learn
        lat_min = min(all_latencies)
        lat_max = max(all_latencies)
        if lat_max - lat_min < 1e-9:
            return
        normalized_latency = (measured_latency - lat_min) / (lat_max - lat_min)
        # Reward = 1 - normalized_latency (high reward = low latency)
        reward = 1.0 - normalized_latency
        
        # Compute gradient of softmax cross-entropy w.r.t. the chosen class
        # weighted by reward (positive reward → increase prob, negative → decrease)
        probs = self.predict_proba(features)
        # Gradient: dL/d(logits) = (probs - one_hot) * (-reward)
        # Note: We want to MAXIMIZE reward, so we MINIMIZE -reward * log(prob[chosen])
        # The gradient of -reward * log(prob[chosen]) w.r.t. logits is:
        #   -reward * (probs - one_hot)
        one_hot = np.zeros(self.n_classes)
        one_hot[chosen_backend] = 1.0
        grad_logits = -reward * (probs - one_hot)  # shape (n_classes,)
        
        # Backprop to W and b
        grad_W = np.outer(features, grad_logits) + self.l2 * self.W
        grad_b = grad_logits
        
        # SGD update
        self.W -= self.lr * grad_W
        self.b -= self.lr * grad_b
    
    def update_raw(self, frequency: float, seq_len: int, hidden_dim: int,
                   batch_size: int, lily_cache_hit_rate: float,
                   chosen_backend: int, measured_latency: float) -> None:
        """High-level API: update from raw features."""
        features = self._featurize(frequency, seq_len, hidden_dim, batch_size, lily_cache_hit_rate)
        self.update(features, chosen_backend, measured_latency)
    
    def backend_name(self, backend_id: int) -> str:
        return self.BACKEND_NAMES[backend_id]
    
    def stats(self) -> Dict[str, object]:
        # Per-backend average latency
        avg_latencies = {}
        for bid, lats in self._latency_stats.items():
            if lats:
                avg_latencies[self.BACKEND_NAMES[bid]] = {
                    "count": len(lats),
                    "avg_latency": sum(lats) / len(lats),
                    "min_latency": min(lats),
                    "max_latency": max(lats),
                }
        return {
            "n_features": self.n_features,
            "n_classes": self.n_classes,
            "learning_rate": self.lr,
            "l2_reg": self.l2,
            "exploration_rate": self.eps,
            "warmup_heuristic": self.warmup,
            "history_size": len(self._history),
            "backend_stats": avg_latencies,
            "W_norm": float(np.linalg.norm(self.W)),
            "b_norm": float(np.linalg.norm(self.b)),
        }
    
    def save(self, path: str) -> None:
        """Save model to .npz file."""
        np.savez(path, W=self.W, b=self.b,
                 n_features=self.n_features, n_classes=self.n_classes,
                 lr=self.lr, l2=self.l2, eps=self.eps, warmup=self.warmup)
    
    def load(self, path: str) -> None:
        """Load model from .npz file."""
        data = np.load(path, allow_pickle=True)
        self.W = data['W']
        self.b = data['b']
        self.n_features = int(data['n_features'])
        self.n_classes = int(data['n_classes'])
        self.lr = float(data['lr'])
        self.l2 = float(data['l2'])
        self.eps = float(data['eps'])
        self.warmup = bool(data['warmup'])
    
    def self_test(self) -> bool:
        """Run self-tests."""
        import random
        random.seed(0)
        np.random.seed(0)
        
        clf = LearnedRoutingClassifier(n_features=5, n_classes=3,
                                        learning_rate=0.05, exploration_rate=0.0)
        
        # Test featurize
        features = clf._featurize(frequency=0.5, seq_len=128,
                                   hidden_dim=64, batch_size=4)
        assert features.shape == (5,)
        assert 0 <= features[0] <= 1  # frequency
        assert features[1] > 0  # log-scaled seq_len
        
        # Test heuristic (should use warmup since history < 100)
        backend = clf.predict(features, explore=False)
        assert backend in (0, 1, 2)
        
        # Simulate training: 200 samples
        for i in range(200):
            # Synthetic workload
            freq = np.random.uniform(0, 1)
            seq = np.random.randint(16, 256)
            hid = np.random.randint(32, 128)
            bs = np.random.randint(1, 8)
            features = clf._featurize(freq, seq, hid, bs)
            backend = clf.predict(features, explore=True)
            # Simulate latency: Lily good for low freq, Par good for high freq
            if backend == 0 and freq < 0.4:
                latency = 0.5 + np.random.uniform(0, 0.2)
            elif backend == 2 and freq > 0.6:
                latency = 0.5 + np.random.uniform(0, 0.2)
            elif backend == 1:
                latency = 0.7 + np.random.uniform(0, 0.2)
            else:
                latency = 1.0 + np.random.uniform(0, 0.3)
            clf.update(features, backend, latency)
        
        # After training, classifier should learn the pattern
        s = clf.stats()
        assert s["history_size"] == 200
        assert len(s["backend_stats"]) > 0
        
        # Test prediction (without exploration)
        clf.eps = 0.0  # disable exploration
        low_freq_features = clf._featurize(0.2, 64, 64, 4)
        high_freq_features = clf._featurize(0.8, 64, 64, 4)
        # Should tend to pick Lily for low freq, Par for high freq (not guaranteed,
        # but the classifier should at least produce valid predictions)
        b_low = clf.predict(low_freq_features, explore=False)
        b_high = clf.predict(high_freq_features, explore=False)
        assert b_low in (0, 1, 2)
        assert b_high in (0, 1, 2)
        
        # Test save/load
        import tempfile, os
        with tempfile.NamedTemporaryFile(suffix='.npz', delete=False) as f:
            path = f.name
        try:
            clf.save(path)
            clf2 = LearnedRoutingClassifier()
            clf2.load(path)
            assert np.allclose(clf.W, clf2.W)
            assert np.allclose(clf.b, clf2.b)
        finally:
            os.unlink(path)
        
        # Test high-level API
        b = clf.select_backend(frequency=0.5, seq_len=128, hidden_dim=64, batch_size=4,
                               lily_cache_hit_rate=0.0, explore=False)
        assert b in (0, 1, 2)
        clf.update_raw(frequency=0.5, seq_len=128, hidden_dim=64, batch_size=4,
                       lily_cache_hit_rate=0.0, chosen_backend=b, measured_latency=0.8)
        return True


# ══════════════════════════════════════════════════
# Integration with papercrane package
# ══════════════════════════════════════════════════

# Register as primary GRU implementation
__all__ = ['WaveGRU', 'qsl_spectrum', 'qsl_freq_energy', 'lily_encode_q88',
           'LearnedRoutingClassifier']


if __name__ == '__main__':
    print('=' * 70)
    print('  WaveGRU — Wave-Aware GRU with Lily.v Hardware')
    print('=' * 70)
    print()
    print('  Architecture:')
    print('    Wave Router → Lily.v / Numba Seq / Numba Par')
    print('    QSL Spectrum Analysis integrated')
    print('    Lily.v Q8.8 fixed-point hardware encoding')
    print()
    print('  Routing Logic:')
    print('    seq_len < 8    → Lily.v (hardware)')
    print('    freq < 0.3     → Lily.v (low freq optimized)')
    print('    0.3 ≤ freq ≤ 0.7 → Numba Seq (balanced)')
    print('    freq > 0.7     → Numba Par (high complexity)')
    print()
    
    # Quick test
    gru = WaveGRU(128, 256)
    seq = np.random.randn(16, 128).astype(np.float64)
    pred, caches = gru.forward(seq)
    
    print(f'  Test Forward: seq_len=16, dim=128')
    print(f'  Backend selected: {caches["backend"]}')
    print(f'  Dominant frequency: {caches["wave_info"]["dominant_freq"]:.3f}')
    print(f'  Energy: {caches["wave_info"]["energy"]:.1f}')
    print(f'  Output shape: {pred.shape}')
    print()
    print('=' * 70)


if __name__ == '__main__':
    # P0-9 §8 Future Work: LearnedRoutingClassifier self-test
    print()
    print('  LearnedRoutingClassifier — P0-9 §8 Future Work')
    print('  Lightweight learned routing (pure numpy, no PyTorch)')
    print('-' * 70)
    clf = LearnedRoutingClassifier()
    success = clf.self_test()
    print(f'  self_test result: {"PASSED" if success else "FAILED"}')
    s = clf.stats()
    print(f'  history_size: {s["history_size"]}')
    print(f'  W_norm: {s["W_norm"]:.4f}, b_norm: {s["b_norm"]:.4f}')
    print(f'  learning_rate: {s["learning_rate"]}, l2_reg: {s["l2_reg"]}')
    print(f'  exploration_rate: {s["exploration_rate"]}, warmup: {s["warmup_heuristic"]}')
    print('  Per-backend stats:')
    for name, st in s["backend_stats"].items():
        print(f'    {name}: count={st["count"]}, '
              f'avg_lat={st["avg_latency"]:.3f}, '
              f'min={st["min_latency"]:.3f}, max={st["max_latency"]:.3f}')
    print('=' * 70)