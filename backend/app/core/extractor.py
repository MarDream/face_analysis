"""
特征提取器模块
使用 InsightFace 的 ArcFace 模型提取 512 维人脸特征向量
"""
import logging
import threading
from typing import List, Optional

import cv2
import numpy as np
from insightface.app import FaceAnalysis

from app.config import settings
from app.core.matcher import normalize_embedding

logger = logging.getLogger(__name__)

# ArcFace 输出维度
EMBEDDING_DIM = 512


class FaceExtractor:
    """
    人脸特征提取器

    基于 InsightFace 的 ArcFace 模型，将人脸图像转换为 512 维特征向量（embedding），
    支持 L2 归一化，用于后续的特征比对。
    """

    def __init__(
        self,
        det_size: tuple = (640, 640),
        device_id: int = -1,
    ):
        """
        初始化特征提取器

        Args:
            det_size: 检测输入尺寸 (width, height)
            device_id: GPU 设备 ID，-1 表示使用 CPU
        """
        self._det_size = det_size
        self._device_id = device_id
        self._app: Optional[FaceAnalysis] = None
        self._lock = threading.RLock()

    def _ensure_initialized(self) -> FaceAnalysis:
        """延迟初始化 InsightFace 分析器（包含检测+识别模块）"""
        with self._lock:
            if self._app is None:
                logger.info(
                    "初始化 InsightFace 提取器 (recognition=%s, device=%d)",
                    settings.FACE_RECOGNITION_MODEL,
                    self._device_id,
                )
                self._app = FaceAnalysis(
                    name=settings.FACE_RECOGNITION_MODEL,
                    allowed_modules=["detection", "recognition"],
                    providers=self._get_providers(),
                    root=settings.INSIGHTFACE_MODELS_ROOT,
                )
                self._app.prepare(
                    ctx_id=self._device_id,
                    det_size=self._det_size,
                )
                logger.info("InsightFace 提取器初始化完成")
        return self._app

    def _get_providers(self) -> List[str]:
        """根据设备 ID 返回 ONNX Runtime providers"""
        if self._device_id >= 0:
            return ["CUDAExecutionProvider", "CPUExecutionProvider"]
        return ["CPUExecutionProvider"]

    def extract(self, image: np.ndarray, face: dict) -> np.ndarray:
        """
        从人脸区域提取特征向量

        对已检测到的人脸，通过 ArcFace 模型提取 512 维特征向量，
        并执行 L2 归一化。

        Args:
            image: BGR 格式的原始图像 (H, W, C)
            face: 人脸信息字典，必须包含 bbox 和 kps

        Returns:
            L2 归一化后的 512 维 numpy 数组 (float32)

        Raises:
            ValueError: 图像或人脸信息无效时
        """
        if image is None or image.size == 0:
            raise ValueError("输入图像为空")

        if "bbox" not in face or "kps" not in face:
            raise ValueError("人脸信息缺少 bbox 或 kps 字段")

        # 如果 face 已包含 embedding（InsightFace 直接返回的），直接使用
        if face.get("embedding") is not None:
            embedding = np.array(face["embedding"], dtype=np.float32)
            return self.normalize(embedding)

        # 否则通过 InsightFace 重新提取
        app = self._ensure_initialized()
        with self._lock:
            faces = app.get(image)

        if not faces:
            raise ValueError("在给定图像中未检测到人脸，无法提取特征")

        # 根据 bbox IoU 找到匹配的人脸
        target_bbox = face["bbox"]
        best_match = None
        best_iou = 0.0

        for detected_face in faces:
            iou = self._compute_iou(target_bbox, detected_face.bbox)
            if iou > best_iou:
                best_iou = iou
                best_match = detected_face

        if best_match is None or best_iou < 0.3:
            raise ValueError("无法在图像中匹配到指定人脸区域")

        embedding = best_match.embedding.astype(np.float32)
        return self.normalize(embedding)

    def extract_batch(
        self, image: np.ndarray, faces: List[dict]
    ) -> List[np.ndarray]:
        """
        批量提取多个人脸的特征向量

        Args:
            image: BGR 格式的原始图像 (H, W, C)
            faces: 人脸信息字典列表

        Returns:
            512 维特征向量列表
        """
        embeddings = []
        for face in faces:
            try:
                emb = self.extract(image, face)
                embeddings.append(emb)
            except ValueError as e:
                logger.warning("特征提取失败: %s，跳过该人脸", e)
                embeddings.append(None)
        return embeddings

    @staticmethod
    def normalize(embedding: np.ndarray) -> np.ndarray:
        """
        L2 归一化特征向量

        Args:
            embedding: 原始特征向量

        Returns:
            L2 归一化后的特征向量
        """
        normalized = normalize_embedding(embedding)
        if normalized is None:
            return np.zeros_like(embedding, dtype=np.float32)
        return normalized

    @staticmethod
    def _compute_iou(bbox1: np.ndarray, bbox2: np.ndarray) -> float:
        """
        计算两个边界框的 IoU (Intersection over Union)

        Args:
            bbox1: [x1, y1, x2, y2]
            bbox2: [x1, y1, x2, y2]

        Returns:
            IoU 值 (0-1)
        """
        x1 = max(bbox1[0], bbox2[0])
        y1 = max(bbox1[1], bbox2[1])
        x2 = min(bbox1[2], bbox2[2])
        y2 = min(bbox1[3], bbox2[3])

        intersection = max(0, x2 - x1) * max(0, y2 - y1)
        area1 = (bbox1[2] - bbox1[0]) * (bbox1[3] - bbox1[1])
        area2 = (bbox2[2] - bbox2[0]) * (bbox2[3] - bbox2[1])
        union = area1 + area2 - intersection

        if union < 1e-6:
            return 0.0
        return intersection / union

    def release(self):
        """释放提取器资源"""
        with self._lock:
            self._app = None
        logger.info("提取器资源已释放")


# 模块级单例，延迟初始化
_extractor: Optional[FaceExtractor] = None
_extractor_lock = threading.RLock()


def get_extractor() -> FaceExtractor:
    """获取全局特征提取器单例"""
    global _extractor
    with _extractor_lock:
        if _extractor is None:
            from app.config import settings
            # 使用配置中的设备 ID（GPU 或 CPU）
            _extractor = FaceExtractor(device_id=settings.FACE_DEVICE_ID)
    return _extractor


def extract_embedding(image: np.ndarray) -> Optional[np.ndarray]:
    """
    模块级便捷函数：从图像中提取人脸特征向量

    自动检测人脸并提取特征（适用于单张人脸图像）

    Args:
        image: BGR 格式的人脸图像 (H, W, C)

    Returns:
        L2 归一化后的 512 维特征向量 (float32)，失败返回 None
    """
    # 直接使用 extractor，它初始化了 detection + recognition
    extractor = get_extractor()
    app = extractor._ensure_initialized()

    # 使用 ArcFace 一次性检测并提取特征
    with extractor._lock:
        faces = app.get(image)

    if not faces:
        logger.warning("未检测到人脸")
        return None

    # 使用置信度最高的人脸
    best_face = max(faces, key=lambda f: f.det_score if hasattr(f, 'det_score') else 0)

    # 返回 L2 归一化的 embedding
    embedding = np.array(best_face.embedding, dtype=np.float32)
    return extractor.normalize(embedding)
