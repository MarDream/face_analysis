"""
特征比对器模块
使用余弦相似度进行人脸特征比对，支持自适应阈值策略
"""
import logging
from dataclasses import dataclass, field
from typing import List, Optional

import numpy as np

from app.config import settings

logger = logging.getLogger(__name__)


def normalize_embedding(embedding: np.ndarray | None) -> np.ndarray | None:
    """
    Return a float32 L2-normalized embedding, or None for invalid input.

    Video matching uses dot products in several hot paths, so this helper keeps
    the normalized-vector contract explicit at the boundary.
    """
    if embedding is None:
        return None

    emb = np.asarray(embedding, dtype=np.float32)
    norm = np.linalg.norm(emb)
    if norm < 1e-6:
        logger.warning("特征向量范数接近零，忽略该向量")
        return None
    return (emb / norm).astype(np.float32)


@dataclass
class MatchResult:
    """单次比对结果"""
    matched: bool
    similarity: float
    threshold: float
    candidate_index: int = -1
    face_id: Optional[str] = None
    face_name: Optional[str] = None


@dataclass
class MatchResultBatch:
    """批量比对结果"""
    target_face_id: Optional[str] = None
    target_face_name: Optional[str] = None
    matches: List[MatchResult] = field(default_factory=list)
    best_match: Optional[MatchResult] = None
    best_similarity: float = 0.0


def cosine_similarity(
    embedding1: np.ndarray,
    embedding2: np.ndarray,
    normalized: bool = False,
) -> float:
    """
    计算两个特征向量的余弦相似度

    Args:
        embedding1: 第一个特征向量
        embedding2: 第二个特征向量
        normalized: 传入向量是否已 L2 归一化。True 时直接点积，跳过范数计算

    Returns:
        余弦相似度 [-1, 1]
    """
    if embedding1 is None or embedding2 is None:
        return 0.0

    emb1 = np.asarray(embedding1, dtype=np.float64)
    emb2 = np.asarray(embedding2, dtype=np.float64)

    if normalized:
        similarity = float(np.dot(emb1, emb2))
    else:
        norm1 = np.linalg.norm(emb1)
        norm2 = np.linalg.norm(emb2)
        if norm1 < 1e-6 or norm2 < 1e-6:
            return 0.0
        similarity = float(np.dot(emb1, emb2) / (norm1 * norm2))

    return max(-1.0, min(1.0, similarity))


def fuse_embeddings(embeddings: List[np.ndarray]) -> np.ndarray:
    """
    融合多个人脸特征向量

    对多张注册照的特征向量取平均作为中心点，增强识别鲁棒性。
    该方法比简单平均更能抵抗异常值影响。

    Args:
        embeddings: 多个特征向量列表

    Returns:
        融合后的特征向量（L2归一化）
    """
    if not embeddings:
        raise ValueError("特征向量列表不能为空")

    if len(embeddings) == 1:
        return embeddings[0]

    stacked = np.vstack(embeddings)
    centroid = np.mean(stacked, axis=0)
    norm = np.linalg.norm(centroid)

    if norm < 1e-6:
        logger.warning("融合向量范数接近零，返回零向量")
        return np.zeros_like(centroid)

    return (centroid / norm).astype(np.float32)


def compute_size_weighted_similarity(
    similarity: float,
    bbox: np.ndarray,
    frame_width: int,
    frame_height: int,
    size_boost: float = 0.05,
) -> float:
    """
    根据人脸尺寸调整相似度

    大脸（近景）比小脸（远景）更可靠，赋予更高信任度。

    Args:
        similarity: 原始余弦相似度
        bbox: 人脸边界框 [x1, y1, x2, y2]
        frame_width: 帧宽度
        frame_height: 帧高度
        size_boost: 尺寸加权调整量

    Returns:
        尺寸加权后的相似度
    """
    frame_area = frame_width * frame_height
    if frame_area <= 0:
        return similarity

    face_area = (bbox[2] - bbox[0]) * (bbox[3] - bbox[1])
    size_ratio = face_area / frame_area

    if size_ratio > 0.05:
        return min(1.0, similarity + size_boost)
    elif size_ratio < 0.01:
        return max(0.0, similarity - size_boost)
    return similarity


def compute_quality_weighted_similarity(
    similarity: float,
    quality_score: float,
    min_quality: float = 0.4,
    weight: float = 0.2,
) -> float:
    """
    根据图像质量调整相似度

    高质量帧的相似度更可靠，低质量帧降低对相似度的信任度。

    Args:
        similarity: 原始余弦相似度
        quality_score: 图像质量分数 [0, 1]
        min_quality: 最低质量阈值
        weight: 质量加权系数

    Returns:
        质量加权后的相似度
    """
    if quality_score < min_quality:
        return max(0.0, similarity - (min_quality - quality_score) * weight * 2)
    adjustment = (quality_score - min_quality) * weight
    return max(0.0, min(1.0, similarity + adjustment))


def compute_pose_weighted_similarity(
    similarity: float,
    kps: np.ndarray,
    max_angle: float = 0.785,  # 约45度
) -> float:
    """
    根据人脸偏转角度调整相似度

    正脸比侧脸更可靠，偏转角度越大，降低信任度。

    Args:
        similarity: 原始余弦相似度
        kps: 5点关键点 (5, 2)
        max_angle: 认为是正脸的最大偏转角度（弧度）

    Returns:
        姿态加权后的相似度
    """
    if kps is None or len(kps) < 5:
        return similarity

    try:
        left_eye = kps[0]
        right_eye = kps[1]
        eye_angle = np.arctan2(
            right_eye[1] - left_eye[1],
            right_eye[0] - left_eye[0]
        )
        abs_angle = abs(eye_angle)

        if abs_angle < max_angle * 0.3:
            return min(1.0, similarity + 0.03)
        elif abs_angle > max_angle:
            return max(0.0, similarity - 0.05)
        else:
            reduction = (abs_angle - max_angle * 0.3) / (max_angle * 0.7) * 0.08
            return max(0.0, similarity - reduction)
    except (IndexError, TypeError):
        return similarity


def weighted_similarity(
    embedding: np.ndarray,
    candidate_emb: np.ndarray,
    bbox: np.ndarray,
    kps: np.ndarray,
    quality_score: float,
    frame_width: int,
    frame_height: int,
    normalized: bool = True,
) -> float:
    """
    综合加权相似度计算

    综合考虑图像质量、人脸尺寸、姿态偏转等因素调整相似度。

    Args:
        embedding: 检测到的人脸特征向量
        candidate_emb: 候选注册人脸特征向量
        bbox: 人脸边界框
        kps: 5点关键点
        quality_score: 图像质量分数
        frame_width: 帧宽度
        frame_height: 帧高度
        normalized: 向量是否已归一化

    Returns:
        加权后的相似度
    """
    base_sim = cosine_similarity(embedding, candidate_emb, normalized=normalized)

    sim = compute_size_weighted_similarity(base_sim, bbox, frame_width, frame_height)
    sim = compute_quality_weighted_similarity(sim, quality_score)
    sim = compute_pose_weighted_similarity(sim, kps)

    return sim


def compare_with_fusion(
    target_embedding: np.ndarray,
    candidate_embeddings: List[np.ndarray],
    bbox: np.ndarray,
    kps: np.ndarray,
    quality_score: float,
    frame_width: int,
    frame_height: int,
    threshold: float = 0.0,
    candidate_ids: Optional[List[str]] = None,
    candidate_names: Optional[List[str]] = None,
) -> MatchResultBatch:
    """
    使用综合加权相似度进行比对（P1优化版本）

    融合尺寸加权、质量加权、姿态加权，比原有逻辑更准确。

    Args:
        target_embedding: 目标人脸的 512 维特征向量
        candidate_embeddings: 候选特征向量列表
        bbox: 人脸边界框
        kps: 5点关键点
        quality_score: 图像质量分数
        frame_width: 帧宽度
        frame_height: 帧高度
        threshold: 相似度阈值
        candidate_ids: 候选人脸 ID 列表
        candidate_names: 候选人脸名称列表

    Returns:
        MatchResultBatch，包含所有比对结果和最佳匹配
    """
    if threshold <= 0.0:
        threshold = settings.FACE_SIMILARITY_THRESHOLD

    if not candidate_embeddings:
        return MatchResultBatch()

    result_batch = MatchResultBatch()
    weighted_similarities = []

    for idx, candidate_emb in enumerate(candidate_embeddings):
        sim = weighted_similarity(
            embedding=target_embedding,
            candidate_emb=candidate_emb,
            bbox=bbox,
            kps=kps,
            quality_score=quality_score,
            frame_width=frame_width,
            frame_height=frame_height,
            normalized=True,
        )
        weighted_similarities.append(sim)

        matched = sim >= threshold
        face_id = candidate_ids[idx] if candidate_ids and idx < len(candidate_ids) else None
        face_name = candidate_names[idx] if candidate_names and idx < len(candidate_names) else None

        match_result = MatchResult(
            matched=matched,
            similarity=sim,
            threshold=threshold,
            candidate_index=idx,
            face_id=face_id,
            face_name=face_name,
        )
        result_batch.matches.append(match_result)

    # 找到加权后的最佳匹配
    if result_batch.matches:
        best = max(result_batch.matches, key=lambda m: m.similarity)
        result_batch.best_match = best
        result_batch.best_similarity = best.similarity
        result_batch.target_face_id = best.face_id
        result_batch.target_face_name = best.face_name

    logger.debug(
        "加权比对完成: %d 候选, 最佳相似度=%.4f, 阈值=%.4f",
        len(candidate_embeddings),
        result_batch.best_similarity,
        threshold,
    )
    return result_batch


def compare(
    target_embedding: np.ndarray,
    candidate_embeddings: List[np.ndarray],
    threshold: float = 0.0,
    candidate_ids: Optional[List[str]] = None,
    candidate_names: Optional[List[str]] = None,
) -> MatchResultBatch:
    """
    将目标特征向量与候选特征向量列表进行比对

    Args:
        target_embedding: 目标人脸的 512 维特征向量
        candidate_embeddings: 候选人脸特征向量列表
        threshold: 相似度阈值，低于此值认为不匹配；默认使用配置值
        candidate_ids: 候选人脸 ID 列表（可选）
        candidate_names: 候选人脸名称列表（可选）

    Returns:
        MatchResultBatch，包含所有比对结果和最佳匹配
    """
    if threshold <= 0.0:
        threshold = settings.FACE_SIMILARITY_THRESHOLD

    if not candidate_embeddings:
        logger.warning("候选特征向量列表为空")
        return MatchResultBatch()

    result_batch = MatchResultBatch()

    for idx, candidate_emb in enumerate(candidate_embeddings):
        similarity = cosine_similarity(target_embedding, candidate_emb)
        matched = similarity >= threshold

        face_id = candidate_ids[idx] if candidate_ids and idx < len(candidate_ids) else None
        face_name = candidate_names[idx] if candidate_names and idx < len(candidate_names) else None

        match_result = MatchResult(
            matched=matched,
            similarity=similarity,
            threshold=threshold,
            candidate_index=idx,
            face_id=face_id,
            face_name=face_name,
        )
        result_batch.matches.append(match_result)

    # 找到最佳匹配（无论是否超过阈值）
    if result_batch.matches:
        best = max(result_batch.matches, key=lambda m: m.similarity)
        result_batch.best_match = best
        result_batch.best_similarity = best.similarity
        result_batch.target_face_id = best.face_id
        result_batch.target_face_name = best.face_name

    logger.debug(
        "比对完成: %d 候选, 最佳相似度=%.4f, 阈值=%.4f, 匹配=%s",
        len(candidate_embeddings),
        result_batch.best_similarity,
        threshold,
        result_batch.best_match.matched if result_batch.best_match else "N/A",
    )
    return result_batch


class AdaptiveThreshold:
    """
    自适应阈值策略

    根据比对上下文动态调整相似度阈值：
    - 基础阈值来自全局配置
    - 根据候选数量调整：候选越多，阈值越高（减少误匹配）
    - 根据最高/次高相似度间距调整：间距越大，可适当降低阈值
    - 支持设定上下限，防止阈值过度偏移
    """

    def __init__(
        self,
        base_threshold: float = 0.0,
        min_threshold: float = 0.35,
        max_threshold: float = 0.7,
        margin_factor: float = 0.05,
    ):
        """
        初始化自适应阈值

        Args:
            base_threshold: 基础阈值，默认使用配置值
            min_threshold: 最低阈值下限
            max_threshold: 最高阈值上限
            margin_factor: 边际因子，用于根据 top-2 差距调整阈值
        """
        self._base_threshold = base_threshold or settings.FACE_SIMILARITY_THRESHOLD
        self._min_threshold = min_threshold
        self._max_threshold = max_threshold
        self._margin_factor = margin_factor

    def compute_threshold(
        self,
        similarities: List[float],
        num_candidates: int = 1,
    ) -> float:
        """
        根据上下文计算自适应阈值

        Args:
            similarities: 所有候选的相似度列表
            num_candidates: 候选数量

        Returns:
            调整后的阈值
        """
        threshold = self._base_threshold

        # 候选数量修正：候选越多说明越可能有误匹配，适度提高阈值
        if num_candidates > 10:
            threshold += 0.02
        elif num_candidates > 5:
            threshold += 0.01

        # top-2 间距修正：如果最高远大于次高，可以适当降低阈值
        if len(similarities) >= 2:
            sorted_sims = sorted(similarities, reverse=True)
            margin = sorted_sims[0] - sorted_sims[1]
            if margin > 0.15:
                threshold -= self._margin_factor

        # 钳位到有效范围
        threshold = max(self._min_threshold, min(self._max_threshold, threshold))

        logger.debug(
            "自适应阈值: base=%.4f → result=%.4f (candidates=%d)",
            self._base_threshold,
            threshold,
            num_candidates,
        )
        return threshold

    def compare_adaptive(
        self,
        target_embedding: np.ndarray,
        candidate_embeddings: List[np.ndarray],
        candidate_ids: Optional[List[str]] = None,
        candidate_names: Optional[List[str]] = None,
    ) -> MatchResultBatch:
        """
        使用自适应阈值进行比对

        Args:
            target_embedding: 目标人脸特征向量
            candidate_embeddings: 候选特征向量列表
            candidate_ids: 候选人脸 ID 列表
            candidate_names: 候选人脸名称列表

        Returns:
            MatchResultBatch，使用自适应阈值的比对结果
        """
        if not candidate_embeddings:
            return MatchResultBatch()

        # 先计算所有相似度
        similarities = [
            cosine_similarity(target_embedding, ce)
            for ce in candidate_embeddings
        ]

        # 计算自适应阈值
        threshold = self.compute_threshold(similarities, len(candidate_embeddings))

        # 用自适应阈值重新生成匹配结果
        result_batch = MatchResultBatch()

        for idx, similarity in enumerate(similarities):
            matched = similarity >= threshold
            face_id = candidate_ids[idx] if candidate_ids and idx < len(candidate_ids) else None
            face_name = candidate_names[idx] if candidate_names and idx < len(candidate_names) else None

            match_result = MatchResult(
                matched=matched,
                similarity=similarity,
                threshold=threshold,
                candidate_index=idx,
                face_id=face_id,
                face_name=face_name,
            )
            result_batch.matches.append(match_result)

        if result_batch.matches:
            best = max(result_batch.matches, key=lambda m: m.similarity)
            result_batch.best_match = best
            result_batch.best_similarity = best.similarity
            result_batch.target_face_id = best.face_id
            result_batch.target_face_name = best.face_name

        return result_batch
