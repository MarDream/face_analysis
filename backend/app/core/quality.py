"""
图像质量评估模块
评估人脸图像质量，过滤低质量帧以提高识别准确性
"""
import logging
from typing import List

import cv2
import numpy as np

from app.config import settings

logger = logging.getLogger(__name__)


def assess_image_quality(image: np.ndarray) -> float:
    """
    综合评估图像质量

    综合考虑以下指标：
    1. 清晰度（拉普拉斯方差）
    2. 亮度（均值是否在合理范围）
    3. 对比度（标准差）
    4. 过曝/欠曝检测

    Args:
        image: BGR 格式的 numpy 数组 (H, W, C)

    Returns:
        质量分数 [0, 1]，越高表示质量越好
    """
    if image is None or image.size == 0:
        return 0.0

    scores = []

    # 1. 清晰度评估（拉普拉斯方差）
    sharpness_score = _assess_sharpness(image)
    scores.append(("sharpness", sharpness_score, 0.35))

    # 2. 亮度评估
    brightness_score = _assess_brightness(image)
    scores.append(("brightness", brightness_score, 0.25))

    # 3. 对比度评估
    contrast_score = _assess_contrast(image)
    scores.append(("contrast", contrast_score, 0.20))

    # 4. 过曝/欠曝检测
    exposure_score = _assess_exposure(image)
    scores.append(("exposure", exposure_score, 0.20))

    # 加权求和
    total = sum(score * weight for _, score, weight in scores)
    result = max(0.0, min(1.0, total))

    logger.debug(
        "图像质量: %.3f (sharpness=%.2f, brightness=%.2f, contrast=%.2f, exposure=%.2f)",
        result,
        sharpness_score,
        brightness_score,
        contrast_score,
        exposure_score,
    )
    return result


def _assess_sharpness(image: np.ndarray) -> float:
    """
    使用拉普拉斯算子评估图像清晰度

    拉普拉斯方差越大，图像越清晰（边缘越丰富）。
    """
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if len(image.shape) == 3 else image
    laplacian = cv2.Laplacian(gray, cv2.CV_64F)
    variance = laplacian.var()

    # 映射到 [0, 1]：经验阈值，方差 > 500 认为非常清晰
    return min(1.0, variance / 500.0)


def _assess_brightness(image: np.ndarray) -> float:
    """
    评估图像亮度是否在合理范围

    理想均值在 [60, 200] 之间（8-bit 图像）。
    """
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if len(image.shape) == 3 else image
    mean_val = float(np.mean(gray))

    # 低于 30 或高于 230 为极端
    if mean_val < 30 or mean_val > 230:
        return 0.1
    if mean_val < 60:
        return 0.3 + 0.4 * (mean_val - 30) / 30.0
    if mean_val > 200:
        return 0.3 + 0.4 * (230 - mean_val) / 30.0
    return 0.7 + 0.3 * (1.0 - abs(mean_val - 130) / 70.0)


def _assess_contrast(image: np.ndarray) -> float:
    """
    评估图像对比度（灰度标准差）

    标准差越大，对比度越好。
    """
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if len(image.shape) == 3 else image
    std_val = float(np.std(gray))

    # 标准差 > 60 认为对比度良好
    return min(1.0, std_val / 60.0)


def _assess_exposure(image: np.ndarray) -> float:
    """
    检测图像过曝或欠曝

    统计直方图两端（极暗和极亮）的像素占比。
    """
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if len(image.shape) == 3 else image
    total_pixels = gray.size

    if total_pixels == 0:
        return 0.0

    # 极暗像素（< 10）
    dark_ratio = float(np.sum(gray < 10)) / total_pixels
    # 极亮像素（> 245）
    bright_ratio = float(np.sum(gray > 245)) / total_pixels

    extreme_ratio = dark_ratio + bright_ratio

    # 极端像素占比越少越好
    if extreme_ratio > 0.5:
        return 0.1
    if extreme_ratio > 0.3:
        return 0.3
    return max(0.3, 1.0 - extreme_ratio * 2.0)


def filter_low_quality_frames(
    results: List[dict],
    scores: List[float],
    min_quality: float = 0.0,
) -> List[dict]:
    """
    过滤低质量帧的识别结果

    Args:
        results: 帧识别结果列表，每个元素为 dict，通常包含 frame_index, detected 等
        scores: 与 results 一一对应的图像质量分数列表
        min_quality: 最低质量分数阈值；默认使用配置值

    Returns:
        过滤后的结果列表（低质量帧的 detected 被强制设为 False）

    Raises:
        ValueError: results 和 scores 长度不一致时
    """
    if len(results) != len(scores):
        raise ValueError(
            f"结果列表长度 ({len(results)}) 与质量分数列表长度 ({len(scores)}) 不一致"
        )

    if min_quality <= 0.0:
        min_quality = settings.MIN_QUALITY_SCORE

    filtered: List[dict] = []
    suppressed = 0

    for result, score in zip(results, scores):
        if score >= min_quality:
            filtered.append(result)
        else:
            # 低质量帧：保留记录但标记为未检测
            suppressed_result = {**result, "detected": False, "quality_suppressed": True}
            filtered.append(suppressed_result)
            suppressed += 1

    logger.debug(
        "质量过滤: %d 帧, %d 帧被抑制 (min_quality=%.2f)",
        len(results),
        suppressed,
        min_quality,
    )
    return filtered


def assess_quality(image: np.ndarray, min_quality: float = 0.0) -> bool:
    """
    判断图像质量是否达到最低要求

    Args:
        image: BGR 格式的图像
        min_quality: 最低质量分数阈值；默认使用配置值

    Returns:
        True 如果质量 >= min_quality，否则 False
    """
    if min_quality <= 0.0:
        min_quality = settings.MIN_QUALITY_SCORE

    quality_score = assess_image_quality(image)
    return quality_score >= min_quality


def assess_pose(kps: np.ndarray) -> float:
    """
    评估人脸偏转姿态

    基于5点关键点（双眼、鼻尖、嘴角）判断人脸是否为正脸。
    偏转角度越大（侧脸），分数越低。

    Args:
        kps: 5点关键点 (5, 2)，顺序为：左眼、右眼、鼻尖、左嘴角、右嘴角

    Returns:
        姿态��数 [0, 1]，1表示正脸，0表示严重侧脸
    """
    if kps is None or len(kps) < 5:
        return 0.5  # 未知姿态，返回中间值

    try:
        # 计算双眼水平倾角（检���左右歪头）
        left_eye = np.array(kps[0])
        right_eye = np.array(kps[1])
        eye_angle = np.arctan2(
            right_eye[1] - left_eye[1],
            right_eye[0] - left_eye[0]
        )

        # 计算嘴角与鼻尖的水平偏移（检测侧脸程度）
        nose = np.array(kps[2])
        left_mouth = np.array(kps[3])
        right_mouth = np.array(kps[4])

        mouth_center = (left_mouth + right_mouth) / 2
        horizontal_offset = abs(mouth_center[0] - nose[0])

        # 归一化水平偏移（相对于人脸宽度估计）
        face_width = np.linalg.norm(right_eye - left_eye) * 2.5
        if face_width > 0:
            normalized_offset = horizontal_offset / face_width
        else:
            normalized_offset = 0.5

        # 计算综合姿态分数
        # 1. 双眼倾角分数（正负45度内）
        max_angle = np.pi / 4  # 45度
        angle_score = max(0, 1 - abs(eye_angle) / max_angle)

        # 2. 水平偏移分数（0表示完全正脸）
        offset_score = max(0, 1 - normalized_offset * 2)

        # 综合得分（水平偏移更重要）
        pose_score = angle_score * 0.3 + offset_score * 0.7

        return float(max(0.0, min(1.0, pose_score)))

    except (IndexError, TypeError, ValueError):
        return 0.5


def assess_occlusion(bbox: np.ndarray, frame_width: int, frame_height: int) -> float:
    """
    评估人脸是否有遮挡风险

    检测人脸是否靠近画面边缘（可能被裁切）。

    Args:
        bbox: 人脸边界框 [x1, y1, x2, y2]
        frame_width: 帧宽度
        frame_height: 帧高度

    Returns:
        遮挡分数 [0, 1]，1表示无遮挡，0表示严重遮挡
    """
    if bbox is None or frame_width <= 0 or frame_height <= 0:
        return 0.5

    try:
        x1, y1, x2, y2 = bbox
        face_width = x2 - x1
        face_height = y2 - y1

        if face_width <= 0 or face_height <= 0:
            return 0.5

        # 计算边缘距离（归一化到人脸尺寸）
        margin_left = x1 / face_width
        margin_right = (frame_width - x2) / face_width
        margin_top = y1 / face_height
        margin_bottom = (frame_height - y2) / face_height

        # 如果任意一边距小于0.2人脸宽度，认为有遮挡风险
        margins = [margin_left, margin_right, margin_top, margin_bottom]
        min_margin = min(margins)

        if min_margin < 0:
            return 0.0
        elif min_margin < 0.2:
            return 0.3
        elif min_margin < 0.5:
            return 0.7
        else:
            return 1.0

    except (IndexError, TypeError, ValueError):
        return 0.5
