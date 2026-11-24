#!/usr/bin/env python3
"""
CrossModalRetriever — 跨模态检索系统

基于球面余弦相似度的跨模态检索，支持:
  文本→图像、图像→文本、音频→文本、文本→音频

所有嵌入向量均为单位向量（球面约束），
因此余弦相似度 = 点积 (dot product)。
"""

import numpy as np
from typing import Any, Callable, Dict, List, Optional, Tuple


class CrossModalRetriever:
    """跨模态检索器

    使用球面余弦相似度（单位向量点积）作为检索度量，
    支持文本/图像/音频之间的跨模态检索。

    Args:
        dim: 嵌入向量维度，默认 128
    """

    def __init__(self, dim: int = 128):
        self.dim = dim
        self.index: Dict[str, np.ndarray] = {}       # key -> embedding (单位向量)
        self.metadata: Dict[str, Dict[str, Any]] = {}  # key -> {modality, content}

    @staticmethod
    def _normalize(vec: np.ndarray) -> np.ndarray:
        """将向量归一化为单位向量（球面约束）"""
        norm = np.linalg.norm(vec)
        if norm < 1e-12:
            return vec
        return vec / norm

    def index_text(self, key: str, text: str, encoder: Callable[[str], np.ndarray]) -> None:
        """索引文本

        Args:
            key: 索引键
            text: 文本内容
            encoder: 文本编码器，接受文本返回嵌入向量
        """
        embedding = self._normalize(encoder(text))
        self.index[key] = embedding
        self.metadata[key] = {'modality': 'text', 'content': text}

    def index_image(self, key: str, image: Any, encoder: Callable[[Any], np.ndarray]) -> None:
        """索引图像

        Args:
            key: 索引键
            image: 图像数据
            encoder: 图像编码器，接受图像返回嵌入向量
        """
        embedding = self._normalize(encoder(image))
        self.index[key] = embedding
        self.metadata[key] = {'modality': 'image', 'content': image}

    def index_audio(self, key: str, audio: Any, encoder: Callable[[Any], np.ndarray]) -> None:
        """索引音频

        Args:
            key: 索引键
            audio: 音频数据
            encoder: 音频编码器，接受音频返回嵌入向量
        """
        embedding = self._normalize(encoder(audio))
        self.index[key] = embedding
        self.metadata[key] = {'modality': 'audio', 'content': audio}

    def retrieve(
        self,
        query_embedding: np.ndarray,
        modality_filter: Optional[str] = None,
        k: int = 5,
    ) -> List[Tuple[str, float, Dict[str, Any]]]:
        """跨模态检索

        使用球面余弦相似度（单位向量点积）进行检索。

        Args:
            query_embedding: 查询嵌入向量
            modality_filter: 模态过滤，如 'text'/'image'/'audio'，None 表示不过滤
            k: 返回 top-k 结果

        Returns:
            列表，每项为 (key, similarity, metadata)，按相似度降序排列
        """
        query = self._normalize(query_embedding)
        if not self.index:
            return []

        # 构建候选键列表
        if modality_filter is not None:
            candidate_keys = [
                key for key, meta in self.metadata.items()
                if meta['modality'] == modality_filter
            ]
        else:
            candidate_keys = list(self.index.keys())

        if not candidate_keys:
            return []

        # 批量计算余弦相似度（单位向量点积）
        keys_arr = np.array(candidate_keys)
        embeds = np.stack([self.index[key] for key in candidate_keys])
        similarities = embeds @ query  # (N,)

        # top-k
        actual_k = min(k, len(candidate_keys))
        if actual_k >= len(candidate_keys):
            # 候选数不足 k，直接全排序
            sorted_indices = np.argsort(-similarities)
            top_indices = sorted_indices[:actual_k]
        else:
            top_indices = np.argpartition(-similarities, actual_k)[:actual_k]
            top_indices = top_indices[np.argsort(-similarities[top_indices])]

        results = []
        for idx in top_indices:
            key = candidate_keys[idx]
            sim = float(similarities[idx])
            results.append((key, sim, self.metadata[key]))
        return results

    def text_to_image(
        self,
        text: str,
        encoder: Callable[[str], np.ndarray],
        k: int = 5,
    ) -> List[Tuple[str, float, Dict[str, Any]]]:
        """文本→图像检索

        Args:
            text: 查询文本
            encoder: 文本编码器
            k: 返回 top-k 结果

        Returns:
            列表，每项为 (key, similarity, metadata)
        """
        query_embedding = self._normalize(encoder(text))
        return self.retrieve(query_embedding, modality_filter='image', k=k)

    def image_to_text(
        self,
        image: Any,
        encoder: Callable[[Any], np.ndarray],
        k: int = 5,
    ) -> List[Tuple[str, float, Dict[str, Any]]]:
        """图像→文本检索

        Args:
            image: 查询图像
            encoder: 图像编码器
            k: 返回 top-k 结果

        Returns:
            列表，每项为 (key, similarity, metadata)
        """
        query_embedding = self._normalize(encoder(image))
        return self.retrieve(query_embedding, modality_filter='text', k=k)

    def audio_to_text(
        self,
        audio: Any,
        encoder: Callable[[Any], np.ndarray],
        k: int = 5,
    ) -> List[Tuple[str, float, Dict[str, Any]]]:
        """音频→文本检索

        Args:
            audio: 查询音频
            encoder: 音频编码器
            k: 返回 top-k 结果

        Returns:
            列表，每项为 (key, similarity, metadata)
        """
        query_embedding = self._normalize(encoder(audio))
        return self.retrieve(query_embedding, modality_filter='text', k=k)

    def text_to_audio(
        self,
        text: str,
        encoder: Callable[[str], np.ndarray],
        k: int = 5,
    ) -> List[Tuple[str, float, Dict[str, Any]]]:
        """文本→音频检索

        Args:
            text: 查询文本
            encoder: 文本编码器
            k: 返回 top-k 结果

        Returns:
            列表，每项为 (key, similarity, metadata)
        """
        query_embedding = self._normalize(encoder(text))
        return self.retrieve(query_embedding, modality_filter='audio', k=k)

    def batch_index(
        self,
        items: List[Dict[str, Any]],
        encoder: Callable[[Any], np.ndarray],
    ) -> None:
        """批量索引

        Args:
            items: 列表，每项为字典，包含:
                - 'key': 索引键
                - 'modality': 模态类型 ('text'/'image'/'audio')
                - 'content': 内容数据
            encoder: 编码器，接受内容返回嵌入向量
        """
        for item in items:
            key = item['key']
            modality = item['modality']
            content = item['content']
            embedding = self._normalize(encoder(content))
            self.index[key] = embedding
            self.metadata[key] = {'modality': modality, 'content': content}
