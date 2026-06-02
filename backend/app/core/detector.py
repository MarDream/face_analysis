"""
人脸检测器模块
使用 InsightFace 的 FaceAnalysis 模型进行人脸检测，并尽量复用识别 embedding。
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


class FaceDetector:
    """
    人脸检测器

    基于 InsightFace 的 RetinaFace 模型，支持：
    - 单帧人脸检测
    - 带置信度的人脸检测
    """

    def __init__(
        self,
        det_size: tuple = (640, 640),
        det_thresh: float = 0.5,
        device_id: int = -1,
    ):
        """
        初始化人脸检测器

        Args:
            det_size: 检测输入尺寸 (width, height)
            det_thresh: 检测置信度阈值
            device_id: GPU 设备 ID，-1 表示使用 CPU
        """
        self._det_size = det_size
        self._det_thresh = det_thresh
        self._device_id = device_id
        self._app: Optional[FaceAnalysis] = None
        self._lock = threading.RLock()

    def _ensure_initialized(self) -> FaceAnalysis:
        """延迟初始化 InsightFace 分析器。"""
        with self._lock:
            if self._app is None:
                logger.info(
                    "初始化 InsightFace FaceAnalysis (model=%s, det_size=%s, device=%d)",
                    settings.FACE_DETECTION_MODEL,
                    self._det_size,
                    self._device_id,
                )
                self._app = FaceAnalysis(
                    name=settings.FACE_DETECTION_MODEL,
                    # 直接加载 recognition，避免视频分析时逐脸再次跑 extract_embedding。
                    allowed_modules=["detection", "recognition"],
                    providers=self._get_providers(),
                    root=settings.INSIGHTFACE_MODELS_ROOT,
                )
                self._app.prepare(
                    ctx_id=self._device_id,
                    det_size=self._det_size,
                    det_thresh=self._det_thresh,
                )
                logger.info("InsightFace 检测器初始化完成")
        return self._app

    def _get_providers(self) -> List[str]:
        """根据设备 ID 返回 ONNX Runtime providers"""
        if self._device_id >= 0:
            return ["CUDAExecutionProvider", "CPUExecutionProvider"]
        return ["CPUExecutionProvider"]

    def detect(self, image: np.ndarray) -> List[dict]:
        """
        检测图像中的人脸

        Args:
            image: BGR 格式的 numpy 数组 (H, W, C)

        Returns:
            人脸列表，每个人脸包含:
            - bbox: 边界框 [x1, y1, x2, y2]
            - kps: 关键点 (5, 2)
            - det_score: 检测置信度
            - embedding: 若模型支持识别则返回 512 维特征，否则为 None
        """
        if image is None or image.size == 0:
            logger.warning("输入图像为空")
            return []

        app = self._ensure_initialized()
        with self._lock:
            faces = app.get(image)

        results = []
        for face in faces:
            embedding = getattr(face, "normed_embedding", None)
            if embedding is None:
                embedding = normalize_embedding(getattr(face, "embedding", None))
            else:
                embedding = np.asarray(embedding, dtype=np.float32)
            results.append(
                {
                    "bbox": face.bbox.astype(np.float32),
                    "kps": face.kps.astype(np.float32),
                    "det_score": float(face.det_score),
                    "embedding": embedding,
                    "age": getattr(face, "age", None),
                    "gender": getattr(face, "gender", None),
                }
            )

        logger.debug("检测到 %d 张人脸", len(results))
        return results

    def detect_with_confidence(
        self, image: np.ndarray, min_confidence: float = 0.0
    ) -> List[dict]:
        """
        检测图像中的人脸并按置信度过滤

        Args:
            image: BGR 格式的 numpy 数组 (H, W, C)
            min_confidence: 最低置信度过滤阈值，默认使用配置值

        Returns:
            按置信度降序排列的人脸列表，包含额外的 confidence 字段
        """
        if min_confidence <= 0.0:
            min_confidence = self._det_thresh

        faces = self.detect(image)

        # 过滤低于阈值的结果
        filtered = []
        for face in faces:
            if face["det_score"] >= min_confidence:
                filtered.append(
                    {
                        **face,
                        "confidence": face["det_score"],
                        "confidence_level": self._classify_confidence(
                            face["det_score"]
                        ),
                    }
                )

        # 按置信度降序排列
        filtered.sort(key=lambda f: f["det_score"], reverse=True)

        logger.debug(
            "置信度过滤后: %d/%d 张人脸 (阈值=%.2f)",
            len(filtered),
            len(faces),
            min_confidence,
        )
        return filtered

    @staticmethod
    def _classify_confidence(score: float) -> str:
        """将置信度分数分类为等级"""
        if score >= 0.9:
            return "high"
        if score >= 0.7:
            return "medium"
        return "low"

    def release(self):
        """释放检测器资源"""
        with self._lock:
            self._app = None
        logger.info("检测器资源已释放")


# 模块级单例缓存，按 det_size / device 复用
_detectors: dict[tuple[tuple[int, int], int, float], FaceDetector] = {}
_detectors_lock = threading.RLock()


def get_detector(
    det_size: tuple[int, int] = (640, 640),
    det_thresh: float = 0.5,
    device_id: int = None,
) -> FaceDetector:
    """按配置获取复用的人脸检测器单例。"""
    # 默认使用配置中的设备 ID（GPU 或 CPU）
    if device_id is None:
        from app.config import settings
        device_id = settings.FACE_DEVICE_ID
    key = (det_size, device_id, det_thresh)
    with _detectors_lock:
        detector = _detectors.get(key)
        if detector is None:
            detector = FaceDetector(
                det_size=det_size,
                det_thresh=det_thresh,
                device_id=device_id,
            )
            _detectors[key] = detector
    return detector


def detect_faces(
    image: np.ndarray,
    det_size: tuple[int, int] = (640, 640),
    det_thresh: float = 0.5,
    device_id: int = None,
) -> List[dict]:
    """
    模块级便捷函数：检测图像中的人脸

    Args:
        image: BGR 格式的 numpy 数组 (H, W, C)

    Returns:
        人脸列表，每个人脸包含:
        - bbox: 边界框 [x1, y1, x2, y2]
        - kps: 关键点 (5, 2)
        - det_score: 检测置信度
        - embedding: 若模型支持识别则返回 512 维特征，否则为 None
    """
    detector = get_detector(
        det_size=det_size,
        det_thresh=det_thresh,
        device_id=device_id,
    )
    return detector.detect(image)
