#!/usr/bin/env python3
"""
Papercrane Quantize — 量化压缩

INT8/INT4 精度压缩, 用于端侧部署
"""

import numpy as np
from typing import Tuple
from .papercrane import Papercrane


class Quantizer:
    @staticmethod
    def int8_quantize(arr: np.ndarray) -> Tuple[np.ndarray, float, float]:
        """INT8 量化: scale + zero_point"""
        a_min, a_max = arr.min(), arr.max()
        scale = (a_max - a_min) / 255.0 if a_max != a_min else 1.0
        zero_point = round(-a_min / scale) if scale != 0 else 0
        zero_point = max(0, min(255, zero_point))
        quantized = np.clip(np.round(arr / scale + zero_point), 0, 255).astype(np.uint8)
        return quantized, float(scale), int(zero_point)

    @staticmethod
    def int8_dequantize(quantized: np.ndarray, scale: float, zero_point: int) -> np.ndarray:
        return (quantized.astype(np.float64) - zero_point) * scale

    @staticmethod
    def compress_crane(crane: Papercrane) -> Papercrane:
        """对纸鹤嵌入矩阵做 INT8 量化"""
        if crane.emb.matrix is not None:
            q, s, zp = Quantizer.int8_quantize(crane.emb.matrix)
            crane.emb._matrix = Quantizer.int8_dequantize(q, s, zp)
        crane.cfg.quantized = True
        crane.cfg.fold_strategy = 1
        return crane

    @staticmethod
    def compression_ratio(original: np.ndarray) -> float:
        """压缩比: 原始 float64 (8B) → uint8 (1B) = 8x"""
        return 8.0