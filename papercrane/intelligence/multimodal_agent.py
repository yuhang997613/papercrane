#!/usr/bin/env python3
"""
MultimodalAgent — 多模态智能体

支持文本、图像、音频等多种模态的统一智能体实现。
"""

import numpy as np
from typing import Dict, List, Tuple, Optional, Any, Union
from enum import IntEnum
from dataclasses import dataclass, field


class ModalityType(IntEnum):
    """模态类型枚举"""
    TEXT = 0
    IMAGE = 1
    AUDIO = 2
    MULTIMODAL = 3


@dataclass
class ModalData:
    """模态数据容器"""
    text: Optional[str] = None
    image: Optional[np.ndarray] = None
    audio: Optional[np.ndarray] = None
    
    def get_modality(self) -> ModalityType:
        """获取模态类型"""
        has_text = self.text is not None
        has_image = self.image is not None
        has_audio = self.audio is not None
        
        if has_text + has_image + has_audio > 1:
            return ModalityType.MULTIMODAL
        elif has_text:
            return ModalityType.TEXT
        elif has_image:
            return ModalityType.IMAGE
        elif has_audio:
            return ModalityType.AUDIO
        return None


class MultimodalAgent:
    """
    多模态智能体
    
    支持文本、图像、音频的统一嵌入和推理。
    """
    
    def __init__(self, agent_id: str, dim: int = 128):
        self.agent_id = agent_id
        self.dim = dim
        self.position = np.random.randn(dim).astype(np.float64)
        self.position /= np.linalg.norm(self.position) + 1e-10
        
        # 模态编码器
        self.text_encoder = TextEncoder(dim)
        self.image_encoder = ImageEncoder(dim)
        self.audio_encoder = AudioEncoder(dim)
        
        # 融合权重
        self.fusion_weights = np.array([0.33, 0.33, 0.34])  # text, image, audio
        
        # 状态
        self.confidence = 0.5
        self.energy = 1.0
        
    def encode(self, data: ModalData) -> np.ndarray:
        """
        编码多模态数据
        
        Args:
            data: 模态数据
            
        Returns:
            编码后的波场向量 (单位向量)
        """
        embeddings = []
        
        if data.text is not None:
            txt_emb = self.text_encoder.encode(data.text)
            embeddings.append(txt_emb)
        
        if data.image is not None:
            img_emb = self.image_encoder.encode(data.image)
            embeddings.append(img_emb)
        
        if data.audio is not None:
            aud_emb = self.audio_encoder.encode(data.audio)
            embeddings.append(aud_emb)
        
        if not embeddings:
            return np.zeros(self.dim)
        
        # 融合
        fused = self._fuse_embeddings(embeddings, data.get_modality())
        fused /= np.linalg.norm(fused) + 1e-10
        
        return fused
    
    def _fuse_embeddings(self, embeddings: List[np.ndarray], modality: ModalityType) -> np.ndarray:
        """融合多个模态的嵌入"""
        if len(embeddings) == 1:
            return embeddings[0]
        
        # 注意力融合
        weights = self._compute_fusion_weights(embeddings)
        fused = np.zeros(self.dim)
        
        for i, emb in enumerate(embeddings):
            fused += weights[i] * emb
        
        return fused
    
    def _compute_fusion_weights(self, embeddings: List[np.ndarray]) -> np.ndarray:
        """计算融合权重"""
        # 基于置信度的注意力
        confidences = []
        for emb in embeddings:
            # 嵌入的能量作为置信度指标
            conf = np.sum(emb ** 2)
            confidences.append(conf)
        
        confidences = np.array(confidences)
        weights = np.exp(confidences) / np.sum(np.exp(confidences))
        
        return weights
    
    def update_position(self, new_pos: np.ndarray):
        """更新位置（保持单位范数）"""
        self.position = new_pos / (np.linalg.norm(new_pos) + 1e-10)
    
    def communicate(self, other: 'MultimodalAgent', message: np.ndarray):
        """与其他智能体通信"""
        # 简单的信息交换
        self.position = 0.9 * self.position + 0.1 * message
        self.position /= np.linalg.norm(self.position) + 1e-10
    
    def get_state(self) -> Dict[str, Any]:
        """获取智能体状态"""
        return {
            'agent_id': self.agent_id,
            'position': self.position.copy(),
            'confidence': self.confidence,
            'energy': self.energy,
            'dim': self.dim,
        }


class TextEncoder:
    """文本编码器"""
    
    def __init__(self, dim: int):
        self.dim = dim
        self.token_to_idx = {}
        self.embedding = np.random.randn(10000, dim).astype(np.float64) * 0.01
        
    def encode(self, text: str) -> np.ndarray:
        """编码文本"""
        tokens = text.lower().split()[:10]
        emb = np.zeros(self.dim)
        
        for token in tokens:
            idx = self.token_to_idx.setdefault(token, len(self.token_to_idx))
            if idx < self.embedding.shape[0]:
                emb += self.embedding[idx]
        
        if np.linalg.norm(emb) > 0:
            emb /= np.linalg.norm(emb)
        
        return emb


class ImageEncoder:
    """图像编码器"""
    
    def __init__(self, dim: int):
        self.dim = dim
        # 微型 CNN 参数
        self.conv_weights = np.random.randn(3, 3, 3, 16).astype(np.float64) * 0.01
        self.fc_weights = np.random.randn(16 * 112 * 112, dim).astype(np.float64) * 0.01
        
    def encode(self, image: np.ndarray) -> np.ndarray:
        """编码图像"""
        # 简单的特征提取
        if image.ndim == 3:
            h, w, c = image.shape
            # 平均池化
            features = np.mean(image, axis=(0, 1))
            # 投影到目标维度
            emb = np.random.randn(self.dim).astype(np.float64)
            emb[:min(len(features), self.dim)] = features[:min(len(features), self.dim)]
        else:
            emb = np.random.randn(self.dim).astype(np.float64)
        
        emb /= np.linalg.norm(emb) + 1e-10
        return emb


class AudioEncoder:
    """音频编码器"""
    
    def __init__(self, dim: int):
        self.dim = dim
        
    def encode(self, audio: np.ndarray) -> np.ndarray:
        """编码音频"""
        # 简单的特征提取
        if len(audio) > 0:
            # MFCC-like 特征
            mfcc = np.fft.fft(audio)[:self.dim]
            emb = np.abs(mfcc).astype(np.float64)
        else:
            emb = np.random.randn(self.dim).astype(np.float64)
        
        emb /= np.linalg.norm(emb) + 1e-10
        return emb