"""
核心算法模块

提供人脸识别的检测、特征提取、比对、时序处理和图像质量评估功能。
"""
from app.core.detector import FaceDetector, get_detector, detect_faces
from app.core.extractor import FaceExtractor, get_extractor, EMBEDDING_DIM
from app.core.matcher import (
    AdaptiveThreshold,
    MatchResult,
    MatchResultBatch,
    compare,
    cosine_similarity,
    normalize_embedding,
)
from app.core.quality import assess_image_quality, filter_low_quality_frames
from app.core.temporal import (
    FrameResult,
    TimeSegment,
    continuous_frame_confirmation,
    merge_adjacent_segments,
    multi_frame_voting,
    temporal_smoothing,
)

__all__ = [
    # detector
    "FaceDetector",
    "get_detector",
    "detect_faces",
    # extractor
    "FaceExtractor",
    "get_extractor",
    "EMBEDDING_DIM",
    # matcher
    "AdaptiveThreshold",
    "MatchResult",
    "MatchResultBatch",
    "compare",
    "cosine_similarity",
    "normalize_embedding",
    # temporal
    "FrameResult",
    "TimeSegment",
    "continuous_frame_confirmation",
    "merge_adjacent_segments",
    "multi_frame_voting",
    "temporal_smoothing",
    # quality
    "assess_image_quality",
    "filter_low_quality_frames",
]
