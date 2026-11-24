#!/usr/bin/env python3
"""
Papercrane WaveEmbedding — 波域词嵌入 (统一所有变体策略)

策略融合：
  hash:    crane.py (MD5→complex→real), crane_train (BPE-free)
  random:  crane_final.py, crane_proper.py
  trainable: crane_v3.py (matrix-based, unit sphere)
  pretrained: crane_v2.py, crane_cuda.py (.wave_full.json)
  semantic: crane_gpt.py (GPT-2 embeddings)
"""

import hashlib, json
import numpy as np
from pathlib import Path
from typing import Dict, List, Optional, Tuple, Union


class WaveEmbedding:
    def __init__(self, dim: int, vocab_size: int = 0):
        self.dim = dim
        self._emb: Dict[str, np.ndarray] = {}
        self._matrix: Optional[np.ndarray] = None
        self._vocab: List[str] = []
        self._vocab_map: Dict[str, int] = {}
        if vocab_size > 0:
            self._init_matrix(vocab_size)

    def _init_matrix(self, vocab_size: int):
        self._matrix = np.random.randn(vocab_size, self.dim) * 0.02
        norms = np.linalg.norm(self._matrix, axis=1, keepdims=True) + 1e-10
        self._matrix /= norms

    def _hash_psi(self, token: str) -> np.ndarray:
        h = hashlib.md5(token.encode()).digest()
        psi = np.zeros(self.dim, dtype=np.complex64)
        for i in range(min(len(h), self.dim // 2)):
            a = h[i % 16] / 255.0
            phi = (h[(i + 1) % 16] / 255.0) * 2 * np.pi
            psi[i] = a * np.exp(1j * phi)
        real_imag = np.empty(self.dim, dtype=np.float64)
        real_imag[::2] = psi[:self.dim // 2].real
        real_imag[1::2] = psi[:self.dim // 2].imag
        if self.dim > len(real_imag):
            real_imag = np.pad(real_imag, (0, self.dim - len(real_imag)))
        return real_imag[:self.dim] / (np.linalg.norm(real_imag[:self.dim]) + 1e-10)

    def _random_psi(self) -> np.ndarray:
        A = np.abs(np.random.randn(self.dim)) * 0.05
        phi = np.random.rand(self.dim) * 2 * np.pi
        psi = A * np.exp(1j * phi)
        emb = np.empty(self.dim, dtype=np.float64)
        emb[::2] = psi[:self.dim // 2].real
        emb[1::2] = psi[:self.dim // 2].imag
        return emb / (np.linalg.norm(emb) + 1e-10)

    def init_vocab(self, tokens: List[str], strategy: str = 'hash'):
        """strategy: 'hash' | 'random' | 'trainable'"""
        self._vocab = sorted(set(tokens))
        self._vocab_map = {w: i for i, w in enumerate(self._vocab)}
        if strategy == 'hash':
            self._matrix = np.array([self._hash_psi(w) for w in self._vocab])
        elif strategy == 'random':
            self._matrix = np.array([self._random_psi() for _ in self._vocab])
        elif strategy == 'trainable':
            self._init_matrix(len(self._vocab))

    def load_pretrained(self, path: str, tokens: List[str]):
        data = json.loads(Path(path).read_text())
        w2v = data.get('W', {})
        self._vocab = list(tokens)
        self._vocab_map = {w: i for i, w in enumerate(self._vocab)}
        self._matrix = np.zeros((len(self._vocab), self.dim))
        for i, w in enumerate(self._vocab):
            if w in w2v:
                A = np.array(w2v[w]['A'][:self.dim // 2])
                phi = np.array(w2v[w]['phi'][:self.dim // 2])
                psi = A * np.exp(1j * phi)
                emb = np.empty(self.dim, dtype=np.float64)
                emb[::2] = psi.real
                emb[1::2] = psi.imag
                self._matrix[i] = emb
            else:
                self._matrix[i] = self._hash_psi(w)
        norms = np.linalg.norm(self._matrix, axis=1, keepdims=True) + 1e-10
        self._matrix /= norms

    def __getitem__(self, key: Union[str, int]) -> np.ndarray:
        if isinstance(key, str):
            if key not in self._emb:
                if self._matrix is not None and key in self._vocab_map:
                    return self._matrix[self._vocab_map[key]].copy()
                self._emb[key] = self._hash_psi(key)
            return self._emb.get(key, self._hash_psi(key))
        if self._matrix is not None:
            return self._matrix[key].copy()
        raise KeyError(f"Token index {key} not found")

    def __setitem__(self, key: str, value: np.ndarray):
        self._emb[key] = value

    def __contains__(self, key: str) -> bool:
        return key in self._emb or (self._matrix is not None and key in self._vocab_map)

    def encode(self, token: str) -> int:
        return self._vocab_map.get(token, 0)

    def decode(self, idx: int) -> str:
        if 0 <= idx < len(self._vocab):
            return self._vocab[idx]
        return '<unk>'

    def update(self, key: str, grad: np.ndarray, lr: float):
        if key in self._emb:
            self._emb[key] -= lr * grad
            self._emb[key] /= (np.linalg.norm(self._emb[key]) + 1e-10)
        elif self._matrix is not None and key in self._vocab_map:
            idx = self._vocab_map[key]
            self._matrix[idx] -= lr * grad
            self._matrix[idx] /= (np.linalg.norm(self._matrix[idx]) + 1e-10)

    def embed_batch(self, tokens: List[str]) -> np.ndarray:
        return np.array([self[t] for t in tokens])

    @property
    def vocab(self) -> List[str]:
        return self._vocab

    @property
    def vocab_size(self) -> int:
        return len(self._vocab) if self._vocab else 0

    @property
    def matrix(self) -> Optional[np.ndarray]:
        return self._matrix

    def clone(self) -> 'WaveEmbedding':
        """深拷贝 (用于纸鹤折叠/复制)"""
        new = WaveEmbedding(self.dim)
        new._vocab = list(self._vocab)
        new._vocab_map = dict(self._vocab_map)
        new._emb = {k: v.copy() for k, v in self._emb.items()}
        if self._matrix is not None:
            new._matrix = self._matrix.copy()
        return new


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# P0-9 future work: 可学习 hash
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

class WaveLearnableHash:
    """
    可学习 hash 函数 (P0-9 future work 的实现).

    替代 WaveEmbedding 中固定不变的 MD5 hash: 使用 num_hashes 个
    线性投影 + tanh 激活生成复数波场 (real, imag), 所有参数可由外部
    优化器 (AdamW / SphereAdam 等) 训练.

    接口与 WaveEmbedding 兼容:
      - __getitem__(token_or_id) -> np.ndarray  (交错 real/imag, 维度 2*hash_dim)
      - encode(token) -> int
      - decode(idx) -> str

    与 WaveEmbedding 的区别:
      - 无 MD5: 每个词的 hash 由 (W_real, W_imag) 决定, 随训练变化
      - parameters() 暴露所有可学习参数, 供梯度更新
    """

    def __init__(self, vocab_size: int, hash_dim: int, num_hashes: int = 4):
        if vocab_size <= 0:
            raise ValueError(f"vocab_size must be positive, got {vocab_size}")
        if hash_dim <= 0:
            raise ValueError(f"hash_dim must be positive, got {hash_dim}")
        if num_hashes <= 0:
            raise ValueError(f"num_hashes must be positive, got {num_hashes}")

        self.vocab_size = int(vocab_size)
        self.hash_dim = int(hash_dim)
        self.num_hashes = int(num_hashes)
        # 与 WaveEmbedding 的 dim 对齐: 交错 real/imag 后的总维度
        self.dim = 2 * self.hash_dim

        # 可学习参数: 每个 hash 头一对实/虚投影矩阵 + 偏置.
        # 与 _init_matrix 同量级 (0.02 高斯), 便于与 WaveEmbedding 混用.
        scale = 0.02
        self.W_real: List[np.ndarray] = [
            np.random.randn(self.vocab_size, self.hash_dim) * scale
            for _ in range(self.num_hashes)
        ]
        self.W_imag: List[np.ndarray] = [
            np.random.randn(self.vocab_size, self.hash_dim) * scale
            for _ in range(self.num_hashes)
        ]
        self.b_real: List[np.ndarray] = [
            np.zeros(self.hash_dim) for _ in range(self.num_hashes)
        ]
        self.b_imag: List[np.ndarray] = [
            np.zeros(self.hash_dim) for _ in range(self.num_hashes)
        ]

        # 词表 (初始为空, init_vocab 填充; encode/decode 也会查询)
        self._vocab: List[str] = []
        self._vocab_map: Dict[str, int] = {}

    def init_vocab(self, tokens: List[str]):
        """初始化词表. 重复 token 去重并排序, 与 WaveEmbedding 一致."""
        self._vocab = sorted(set(tokens))
        self._vocab_map = {w: i for i, w in enumerate(self._vocab)}
        if len(self._vocab) > self.vocab_size:
            raise ValueError(
                f"vocab has {len(self._vocab)} tokens but WaveLearnableHash "
                f"was initialized with vocab_size={self.vocab_size}"
            )

    def forward(self, token_ids) -> Tuple[np.ndarray, np.ndarray]:
        """
        前向传播: token_ids -> (real, imag).

        Args:
            token_ids: int 或 array of int, 形状 (B,).

        Returns:
            (real, imag): 各形状 (B, hash_dim), 复数波场的实部与虚部.
            多个 hash 头通过平均聚合, 输出按 L2 归一化 (与 WaveEmbedding 对齐).
            标量输入返回 (hash_dim,) 形状的数组.
        """
        ids = np.asarray(token_ids, dtype=np.int64)
        scalar_input = ids.ndim == 0
        if scalar_input:
            ids = ids.reshape(1)
        # 越界保护: clip 到 [0, vocab_size - 1]
        ids = np.clip(ids, 0, self.vocab_size - 1)

        real_acc = np.zeros((len(ids), self.hash_dim), dtype=np.float64)
        imag_acc = np.zeros((len(ids), self.hash_dim), dtype=np.float64)
        for h in range(self.num_hashes):
            # 行索引提取 (等价于 one-hot × W), + tanh 激活
            real_acc += np.tanh(self.W_real[h][ids] + self.b_real[h])
            imag_acc += np.tanh(self.W_imag[h][ids] + self.b_imag[h])
        real_acc /= self.num_hashes
        imag_acc /= self.num_hashes
        # 复数 L2 归一化 (与 WaveEmbedding._hash_psi 一致)
        norms = np.linalg.norm(real_acc + 1j * imag_acc, axis=1, keepdims=True) + 1e-10
        real_acc = real_acc / norms
        imag_acc = imag_acc / norms

        if scalar_input:
            return real_acc[0], imag_acc[0]
        return real_acc, imag_acc

    def parameters(self) -> Dict[str, List[np.ndarray]]:
        """返回可学习参数字典 (供外部优化器读取/更新)."""
        return {
            'W_real': self.W_real,
            'W_imag': self.W_imag,
            'b_real': self.b_real,
            'b_imag': self.b_imag,
        }

    def apply_grad(self, grads: Dict[str, List[np.ndarray]], lr: float):
        """
        梯度下降一步 (简单 SGD, 供未接 AdamW 的训练循环使用).
        每个参数数组原地更新.
        """
        for h in range(self.num_hashes):
            self.W_real[h] -= lr * grads['W_real'][h]
            self.W_imag[h] -= lr * grads['W_imag'][h]
            self.b_real[h] -= lr * grads['b_real'][h]
            self.b_imag[h] -= lr * grads['b_imag'][h]

    def __getitem__(self, key: Union[str, int, np.integer]) -> np.ndarray:
        """
        接口兼容 WaveEmbedding: 返回交错 real/imag 的实向量,
        形状 (dim,) = (2*hash_dim,).
        """
        if isinstance(key, str):
            idx = self.encode(key)
            real, imag = self.forward(idx)
        elif isinstance(key, (int, np.integer)):
            real, imag = self.forward(int(key))
        else:
            raise TypeError(f"Unsupported key type: {type(key)}")
        out = np.empty(self.dim, dtype=np.float64)
        out[::2] = real
        out[1::2] = imag
        return out

    def __contains__(self, key: str) -> bool:
        return key in self._vocab_map

    def encode(self, token: str) -> int:
        """接口兼容 WaveEmbedding: token -> id, 未登录返回 0."""
        return self._vocab_map.get(token, 0)

    def decode(self, idx: int) -> str:
        """接口兼容 WaveEmbedding: id -> token, 越界返回 '<unk>'."""
        if 0 <= idx < len(self._vocab):
            return self._vocab[idx]
        return '<unk>'

    def embed_batch(self, token_ids) -> np.ndarray:
        """批量嵌入: 输入 int 序列, 返回 (B, dim) 的实数矩阵."""
        real, imag = self.forward(token_ids)
        if real.ndim == 1:
            real = real.reshape(1, -1)
            imag = imag.reshape(1, -1)
        out = np.empty((real.shape[0], self.dim), dtype=np.float64)
        out[:, ::2] = real
        out[:, 1::2] = imag
        return out

    @property
    def vocab(self) -> List[str]:
        return self._vocab

    @property
    def vocab_size_actual(self) -> int:
        """已初始化词表的实际大小 (≤ vocab_size)."""
        return len(self._vocab)

    def clone(self) -> 'WaveLearnableHash':
        """深拷贝 (用于纸鹤折叠/复制)."""
        new = WaveLearnableHash(self.vocab_size, self.hash_dim, self.num_hashes)
        new.W_real = [w.copy() for w in self.W_real]
        new.W_imag = [w.copy() for w in self.W_imag]
        new.b_real = [b.copy() for b in self.b_real]
        new.b_imag = [b.copy() for b in self.b_imag]
        new._vocab = list(self._vocab)
        new._vocab_map = dict(self._vocab_map)
        return new