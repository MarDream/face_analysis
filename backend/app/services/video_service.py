"""
视频分析服务 - 创建任务、处理视频、帧提取、人脸比对
"""
import logging
import os
import threading
import uuid
from dataclasses import dataclass
from datetime import datetime

import cv2
import numpy as np
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.face import Face
from app.models.task import Task
from app.models.result import Result
from app.config import settings

logger = logging.getLogger(__name__)
_task_locks: dict[str, threading.Lock] = {}
_task_locks_guard = threading.Lock()


def _get_task_lock(task_id: str) -> threading.Lock:
    """Return a process-local lock for a task id."""
    with _task_locks_guard:
        lock = _task_locks.get(task_id)
        if lock is None:
            lock = threading.Lock()
            _task_locks[task_id] = lock
        return lock


def now_beijing():
    """获取当前北京时间（无时区信息）"""
    return datetime.now()


def _expand_bbox(
    bbox: np.ndarray,
    frame_width: int,
    frame_height: int,
    expand_ratio: float,
) -> tuple[int, int, int, int]:
    """按比例扩展边界框并裁剪到画面内。"""
    x1, y1, x2, y2 = [float(v) for v in bbox]
    box_w = max(1.0, x2 - x1)
    box_h = max(1.0, y2 - y1)
    pad_w = box_w * expand_ratio
    pad_h = box_h * expand_ratio

    rx1 = max(0, int(x1 - pad_w))
    ry1 = max(0, int(y1 - pad_h))
    rx2 = min(frame_width, int(x2 + pad_w))
    ry2 = min(frame_height, int(y2 + pad_h))
    return rx1, ry1, rx2, ry2


def _offset_detected_faces(
    detected_faces: list[dict],
    offset_x: int,
    offset_y: int,
) -> list[dict]:
    """将 ROI 内检测结果映射回原图坐标。"""
    remapped: list[dict] = []
    for det in detected_faces:
        remapped_det = {**det}
        remapped_det["bbox"] = det["bbox"].copy()
        remapped_det["bbox"][0] += offset_x
        remapped_det["bbox"][1] += offset_y
        remapped_det["bbox"][2] += offset_x
        remapped_det["bbox"][3] += offset_y
        if det.get("kps") is not None:
            remapped_det["kps"] = det["kps"].copy()
            remapped_det["kps"][:, 0] += offset_x
            remapped_det["kps"][:, 1] += offset_y
        remapped.append(remapped_det)
    return remapped


def _load_face_embeddings(
    face_ids: list[str], db_faces: list[Face]
) -> dict[str, np.ndarray]:
    """从数据库记录中加载人脸特征向量"""
    from app.core.matcher import normalize_embedding

    id_set = set(face_ids)
    embeddings: dict[str, np.ndarray] = {}
    for face in db_faces:
        if face.id not in id_set:
            continue
        embedding = normalize_embedding(np.frombuffer(face.embedding, dtype=np.float32).copy())
        if embedding is None:
            logger.warning("跳过无效人脸特征: face_id=%s", face.id)
            continue
        embeddings[face.id] = embedding
    return embeddings


async def _get_latest_task_status(task_id: str, db: AsyncSession) -> str | None:
    """查询任务最新状态，用于跨会话协作式取消。"""
    result = await db.execute(select(Task.status).where(Task.id == task_id))
    return result.scalar_one_or_none()


async def _commit_progress(db: AsyncSession) -> None:
    """提交中间状态，确保前端可见最新进度。"""
    await db.commit()


@dataclass
class SingleTargetTrackState:
    """单目标短时连续跟踪状态。"""

    bbox: np.ndarray | None = None
    track_points: np.ndarray | None = None
    prev_gray: np.ndarray | None = None
    last_confirmed_ts: float = -1.0
    last_tracked_ts: float = -1.0
    last_present_ts: float = -1.0

    def reset(self) -> None:
        self.bbox = None
        self.track_points = None
        self.prev_gray = None
        self.last_confirmed_ts = -1.0
        self.last_tracked_ts = -1.0
        self.last_present_ts = -1.0


def _bbox_center(bbox: np.ndarray) -> np.ndarray:
    """计算边界框中心点。"""
    return np.array(
        [
            (float(bbox[0]) + float(bbox[2])) * 0.5,
            (float(bbox[1]) + float(bbox[3])) * 0.5,
        ],
        dtype=np.float32,
    )


def _bbox_size(bbox: np.ndarray) -> tuple[float, float]:
    """返回边界框宽高。"""
    return (
        max(1.0, float(bbox[2]) - float(bbox[0])),
        max(1.0, float(bbox[3]) - float(bbox[1])),
    )


def _bbox_iou(box1: np.ndarray, box2: np.ndarray) -> float:
    """计算两个边界框的 IoU。"""
    x1 = max(float(box1[0]), float(box2[0]))
    y1 = max(float(box1[1]), float(box2[1]))
    x2 = min(float(box1[2]), float(box2[2]))
    y2 = min(float(box1[3]), float(box2[3]))

    inter_w = max(0.0, x2 - x1)
    inter_h = max(0.0, y2 - y1)
    inter_area = inter_w * inter_h
    if inter_area <= 0.0:
        return 0.0

    area1 = max(1.0, (float(box1[2]) - float(box1[0])) * (float(box1[3]) - float(box1[1])))
    area2 = max(1.0, (float(box2[2]) - float(box2[0])) * (float(box2[3]) - float(box2[1])))
    union = area1 + area2 - inter_area
    if union <= 0.0:
        return 0.0

    return float(inter_area / union)


def _clip_bbox(
    bbox: np.ndarray,
    frame_width: int,
    frame_height: int,
) -> np.ndarray:
    """将边界框裁剪到画面内。"""
    clipped = np.asarray(bbox, dtype=np.float32).copy()
    clipped[0] = np.clip(clipped[0], 0, frame_width - 1)
    clipped[1] = np.clip(clipped[1], 0, frame_height - 1)
    clipped[2] = np.clip(clipped[2], clipped[0] + 1, frame_width)
    clipped[3] = np.clip(clipped[3], clipped[1] + 1, frame_height)
    return clipped


def _shift_bbox(
    bbox: np.ndarray,
    dx: float,
    dy: float,
    frame_width: int,
    frame_height: int,
) -> np.ndarray:
    """根据位移平移边界框。"""
    shifted = np.asarray(bbox, dtype=np.float32).copy()
    shifted[[0, 2]] += float(dx)
    shifted[[1, 3]] += float(dy)
    return _clip_bbox(shifted, frame_width, frame_height)


def _extract_tracking_points(
    gray_frame: np.ndarray,
    bbox: np.ndarray,
    expand_ratio: float,
) -> np.ndarray | None:
    """在目标附近提取可跟踪角点。"""
    h, w = gray_frame.shape[:2]
    rx1, ry1, rx2, ry2 = _expand_bbox(bbox, w, h, expand_ratio)
    roi = gray_frame[ry1:ry2, rx1:rx2]
    if roi.size == 0:
        return None

    points = cv2.goodFeaturesToTrack(
        roi,
        maxCorners=32,
        qualityLevel=0.01,
        minDistance=5,
        blockSize=7,
    )
    if points is None or len(points) == 0:
        return None

    points = points.astype(np.float32)
    points[:, 0, 0] += rx1
    points[:, 0, 1] += ry1
    return points


def _refresh_tracking_state(
    track_state: SingleTargetTrackState,
    frame: np.ndarray,
    bbox: np.ndarray,
    timestamp: float,
    confirmed: bool = True,
) -> None:
    """用当前确认目标重新初始化短时跟踪状态。"""
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    clipped_bbox = _clip_bbox(bbox, frame.shape[1], frame.shape[0])
    points = _extract_tracking_points(
        gray,
        clipped_bbox,
        settings.TARGET_TRACK_FEATURE_EXPAND_RATIO,
    )

    track_state.bbox = clipped_bbox
    track_state.track_points = points
    track_state.prev_gray = gray
    if confirmed:
        track_state.last_confirmed_ts = timestamp
    track_state.last_tracked_ts = timestamp if points is not None else -1.0
    track_state.last_present_ts = timestamp


def _update_tracking_state(
    track_state: SingleTargetTrackState,
    frame: np.ndarray,
    timestamp: float,
) -> bool:
    """使用光流更新单目标短时跟踪状态。"""
    if track_state.prev_gray is None or track_state.track_points is None or track_state.bbox is None:
        return False

    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    next_points, status, _ = cv2.calcOpticalFlowPyrLK(
        track_state.prev_gray,
        gray,
        track_state.track_points,
        None,
        winSize=(21, 21),
        maxLevel=3,
        criteria=(cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 20, 0.03),
    )

    track_state.prev_gray = gray

    if next_points is None or status is None:
        track_state.track_points = None
        return False

    good_new = next_points[status.flatten() == 1].reshape(-1, 2)
    good_old = track_state.track_points[status.flatten() == 1].reshape(-1, 2)
    if len(good_new) < settings.TARGET_TRACK_MIN_POINTS:
        replacement_points = _extract_tracking_points(
            gray,
            track_state.bbox,
            settings.TARGET_TRACK_FEATURE_EXPAND_RATIO,
        )
        track_state.track_points = replacement_points
        if replacement_points is None:
            return False
        track_state.last_tracked_ts = timestamp
        return True

    displacement = np.median(good_new - good_old, axis=0)
    dx, dy = float(displacement[0]), float(displacement[1])
    track_state.bbox = _shift_bbox(
        track_state.bbox,
        dx,
        dy,
        frame_width=frame.shape[1],
        frame_height=frame.shape[0],
    )
    track_state.track_points = good_new.reshape(-1, 1, 2).astype(np.float32)
    track_state.last_tracked_ts = timestamp
    return True


def _select_spatially_consistent_face(
    reference_bbox: np.ndarray | None,
    detected_faces: list[dict],
) -> dict | None:
    """从检测结果中选出与上一目标位置最连续的人脸框。"""
    if reference_bbox is None or not detected_faces:
        return None

    ref_center = _bbox_center(reference_bbox)
    ref_w, ref_h = _bbox_size(reference_bbox)
    ref_diag = max(1.0, float(np.hypot(ref_w, ref_h)))

    best_det: dict | None = None
    best_score = -1e9

    for det in detected_faces:
        bbox = np.asarray(det["bbox"], dtype=np.float32)
        det_center = _bbox_center(bbox)
        center_shift = float(np.linalg.norm(det_center - ref_center) / ref_diag)
        iou = _bbox_iou(reference_bbox, bbox)
        det_w, det_h = _bbox_size(bbox)
        scale_ratio = max(det_w / ref_w, ref_w / det_w, det_h / ref_h, ref_h / det_h)

        if center_shift > settings.TARGET_TRACK_MAX_CENTER_SHIFT and iou < 0.05:
            continue
        if scale_ratio > 2.2:
            continue

        score = iou * 2.0 - center_shift * 0.8 - abs(scale_ratio - 1.0) * 0.2
        score += float(det.get("det_score", 0.0)) * 0.1
        if score > best_score:
            best_score = score
            best_det = det

    return best_det


def _should_hold_target(
    track_state: SingleTargetTrackState,
    timestamp: float,
) -> bool:
    """判断短时丢失期间是否仍保持目标在场。"""
    if track_state.last_confirmed_ts < 0:
        return False
    return (timestamp - track_state.last_confirmed_ts) <= settings.TARGET_TRACK_MAX_LOST_DURATION


def _infer_single_target_presence(
    track_state: SingleTargetTrackState,
    timestamp: float,
    frame: np.ndarray | None = None,
    spatial_candidate: dict | None = None,
) -> bool:
    """在转身/侧脸期间，根据连续轨迹推断目标仍在场。"""
    if not _should_hold_target(track_state, timestamp):
        return False

    has_recent_flow = (
        track_state.track_points is not None
        and track_state.last_tracked_ts >= 0
        and (timestamp - track_state.last_tracked_ts) <= settings.TARGET_TRACK_HOLD_DURATION
    )
    identity_gap = timestamp - track_state.last_confirmed_ts

    if spatial_candidate is not None and frame is not None:
        if has_recent_flow or identity_gap <= settings.TARGET_TRACK_HOLD_DURATION:
            _refresh_tracking_state(
                track_state,
                frame,
                spatial_candidate["bbox"],
                timestamp,
                confirmed=False,
            )
            track_state.last_present_ts = timestamp
            return True
        return False

    if has_recent_flow:
        track_state.last_present_ts = timestamp
        return True

    if track_state.last_present_ts >= 0 and (
        timestamp - track_state.last_present_ts
    ) <= settings.TARGET_TRACK_HOLD_DURATION:
        return True

    if (timestamp - track_state.last_confirmed_ts) <= settings.TARGET_TRACK_HOLD_DURATION:
        track_state.last_present_ts = timestamp
        return True

    return False


def _detect_faces_with_roi_fallback(
    frame: np.ndarray,
    detect_faces_func,
    det_size: tuple[int, int],
    reference_bbox: np.ndarray,
) -> list[dict]:
    """优先在局部 ROI 搜索目标，失败后逐步扩大搜索范围。"""
    h, w = frame.shape[:2]
    expand_ratios = [
        settings.ROI_EXPAND_RATIO,
        settings.TARGET_TRACK_ROI_EXPAND_RATIO,
    ]

    seen_ratios: set[float] = set()
    for expand_ratio in expand_ratios:
        rounded_ratio = round(float(expand_ratio), 3)
        if rounded_ratio in seen_ratios:
            continue
        seen_ratios.add(rounded_ratio)

        roi_x1, roi_y1, roi_x2, roi_y2 = _expand_bbox(
            reference_bbox,
            frame_width=w,
            frame_height=h,
            expand_ratio=float(expand_ratio),
        )
        roi = frame[roi_y1:roi_y2, roi_x1:roi_x2]
        if roi.size == 0:
            continue

        roi_faces = detect_faces_func(roi, det_size=det_size)
        if roi_faces:
            remapped = _offset_detected_faces(roi_faces, roi_x1, roi_y1)
            if _select_spatially_consistent_face(reference_bbox, remapped) is not None:
                return remapped

    return []


def _fast_forward_capture(
    cap: cv2.VideoCapture,
    current_frame_idx: int,
    target_frame_idx: int,
    seek_threshold: int = 24,
) -> int:
    """
    将视频读取位置快速前进到目标帧。

    小范围跳帧使用 `grab()`，避免完整解码中间帧；
    大范围跳转优先使用 `CAP_PROP_POS_FRAMES`，减少线性遍历成本。
    返回前进后下一次 `read()` 应读取的帧索引，失败时返回 -1。
    """
    if target_frame_idx <= current_frame_idx:
        return current_frame_idx

    frames_to_skip = target_frame_idx - current_frame_idx
    if frames_to_skip >= seek_threshold:
        if cap.set(cv2.CAP_PROP_POS_FRAMES, float(target_frame_idx)):
            return target_frame_idx

    for _ in range(frames_to_skip):
        if not cap.grab():
            return -1
    return target_frame_idx


async def create_analysis_task(
    video_path: str,
    face_ids: list[uuid.UUID],
    options: dict,
    db: AsyncSession,
) -> Task:
    """
    创建异步分析任务

    Args:
        video_path: 视频文件路径
        face_ids: 待识别的人脸 ID 列表
        options: 分析选项 (sample_rate, min_quality 等)
        db: 数据库会话

    Returns:
        创建的 Task 对象

    Raises:
        FileNotFoundError: 视频文件不存在
        ValueError: 未找到指定的人脸
    """
    # 检查视频文件
    if not os.path.exists(video_path):
        raise FileNotFoundError(f"视频文件不存在: {video_path}")

    # 验证人脸存在
    face_id_strings = [str(face_id) for face_id in face_ids]
    result = await db.execute(select(Face).where(Face.id.in_(face_id_strings)))
    found_faces = list(result.scalars().all())
    if len(found_faces) != len(face_id_strings):
        found_ids = {f.id for f in found_faces}
        missing = [fid for fid in face_id_strings if fid not in found_ids]
        raise ValueError(f"以下人脸 ID 不存在: {', '.join(missing)}")

    # 创建任务
    task = Task(
        id=str(uuid.uuid4()),
        status="pending",
        video_path=video_path,
        video_name=os.path.basename(video_path),
        face_ids=face_id_strings,
        options=options,
        progress=0.0,
    )

    db.add(task)
    await db.flush()
    await db.refresh(task)

    logger.info(f"分析任务已创建: task_id={task.id}")
    return task


async def process_video(task_id: str, db: AsyncSession) -> None:
    """
    处理视频的核心逻辑

    流程：提取帧 → 检测人脸 → 提取特征 → 比对 → 时序处理 → 生成结果

    Args:
        task_id: 任务 ID
        db: 数据库会话
    """
    task_lock = _get_task_lock(task_id)
    if not task_lock.acquire(blocking=False):
        logger.warning("任务已在当前进程中处理，跳过重复启动: task_id=%s", task_id)
        return

    try:
        await _process_video_locked(task_id, db)
    finally:
        task_lock.release()
        with _task_locks_guard:
            if _task_locks.get(task_id) is task_lock and not task_lock.locked():
                _task_locks.pop(task_id, None)


async def _process_video_locked(task_id: str, db: AsyncSession) -> None:
    """处理视频的核心逻辑，调用方需持有 task 级别锁。"""
    from app.core.detector import detect_faces
    from app.core.extractor import extract_embedding
    from app.core.matcher import AdaptiveThreshold, normalize_embedding, weighted_similarity
    from app.core.temporal import smooth_segments
    from app.core.quality import assess_image_quality

    # 初始化自适应阈值策略
    adaptive_threshold = AdaptiveThreshold(
        base_threshold=settings.FACE_SIMILARITY_THRESHOLD,
        min_threshold=0.35,
        max_threshold=0.7,
    )

    # 获取任务
    result = await db.execute(select(Task).where(Task.id == task_id))
    task = result.scalar_one_or_none()
    if task is None:
        logger.error(f"任务不存在: {task_id}")
        return

    latest_status = await _get_latest_task_status(task_id, db)
    if latest_status == "cancelled":
        logger.info(f"任务已取消，跳过处理: task_id={task_id}")
        return

    # 更新状态
    task.status = "processing"
    task.started_at = now_beijing()
    task.progress = max(task.progress or 0.0, 1.0)
    await db.flush()
    await _commit_progress(db)

    try:
        # 加载人脸库
        face_result = await db.execute(
            select(Face).where(Face.id.in_(task.face_ids))
        )
        db_faces = list(face_result.scalars().all())
        known_embeddings = _load_face_embeddings(task.face_ids, db_faces)
        if not known_embeddings:
            raise RuntimeError("未加载到有效的人脸特征向量")
        id_name_map = {face.id: face.name for face in db_faces}

        # 读取分析选项
        options = task.options or {}
        is_single_face_task = len(task.face_ids) == 1
        sample_rate = options.get(
            "sample_rate",
            settings.SINGLE_FACE_SAMPLE_RATE if is_single_face_task else settings.DEFAULT_SAMPLE_RATE,
        )
        tracking_sample_rate = options.get(
            "tracking_sample_rate",
            settings.SINGLE_FACE_TRACKING_SAMPLE_RATE,
        )
        reentry_burst_interval = options.get(
            "reentry_burst_interval",
            settings.SINGLE_FACE_REENTRY_BURST_INTERVAL,
        )
        reentry_burst_duration = options.get(
            "reentry_burst_duration",
            settings.SINGLE_FACE_REENTRY_BURST_DURATION,
        )
        vote_window_seconds = options.get(
            "vote_window_seconds",
            settings.VOTE_WINDOW_DURATION,
        )
        confirm_min_duration = options.get(
            "confirm_min_duration",
            settings.CONFIRM_MIN_DURATION,
        )
        min_quality = options.get("min_quality", settings.MIN_QUALITY_SCORE)
        det_size = (
            settings.VIDEO_DETECTION_SIZE,
            settings.VIDEO_DETECTION_SIZE,
        )

        # 打开视频
        cap = cv2.VideoCapture(task.video_path)
        if not cap.isOpened():
            raise RuntimeError(f"无法打开视频: {task.video_path}")

        fps = cap.get(cv2.CAP_PROP_FPS)
        total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        duration = total_frames / fps if fps > 0 else 0

        if fps <= 0 or total_frames <= 0:
            raise RuntimeError("视频元数据无效（fps 或帧数为 0）")

        base_frame_interval = max(1, int(fps / max(sample_rate, 1)))
        tracking_frame_interval = max(
            1,
            int(fps / max(tracking_sample_rate, sample_rate, 1)),
        )
        sampled_count = 0
        next_sample_frame = 0

        # 每个人脸的检测时间线: [(timestamp, detected)]
        face_timelines: dict[str, list[tuple[float, bool]]] = {
            fid: [] for fid in known_embeddings
        }
        single_face_id = next(iter(known_embeddings.keys()), None) if is_single_face_task else None
        single_target_track = SingleTargetTrackState()
        continuous_frame_mode = False
        reentry_probe_until = -1.0
        next_reentry_probe_ts = 0.0

        try:
            current_frame_idx = 0
            while current_frame_idx < total_frames:
                if not continuous_frame_mode and current_frame_idx < next_sample_frame:
                    advanced_frame_idx = _fast_forward_capture(
                        cap,
                        current_frame_idx=current_frame_idx,
                        target_frame_idx=next_sample_frame,
                    )
                    if advanced_frame_idx < 0:
                        break
                    current_frame_idx = advanced_frame_idx

                ret, frame = cap.read()
                if not ret:
                    break

                frame_idx = current_frame_idx
                current_frame_idx += 1
                timestamp = frame_idx / fps

                if (
                    continuous_frame_mode
                    and is_single_face_task
                    and single_target_track.bbox is not None
                ):
                    _update_tracking_state(single_target_track, frame, timestamp)

                if frame_idx < next_sample_frame:
                    continue

                sampled_count += 1

                latest_status = await _get_latest_task_status(task_id, db)
                if latest_status == "cancelled":
                    task.status = "cancelled"
                    task.error_message = "任务已取消"
                    task.completed_at = now_beijing()
                    await db.flush()
                    await _commit_progress(db)
                    logger.info(f"视频分析已取消: task_id={task.id}")
                    return

                h, w = frame.shape[:2]
                matched_ids: set[str] = set()
                detected_faces: list[dict] = []

                frame_quality_score = assess_image_quality(frame)
                frame_quality_penalty = 0.05 if frame_quality_score < min_quality else 0.0

                # Full-frame quality can be dragged down by background; rely on crop quality
                # and threshold penalties instead of skipping detection outright.
                if frame_quality_score >= 0.0:
                    if is_single_face_task and single_target_track.bbox is not None:
                        detected_faces = _detect_faces_with_roi_fallback(
                            frame=frame,
                            detect_faces_func=detect_faces,
                            det_size=det_size,
                            reference_bbox=single_target_track.bbox,
                        )

                    if not detected_faces:
                        detected_faces = detect_faces(frame, det_size=det_size)

                    if detected_faces:
                        single_mode = len(known_embeddings) == 1
                        best_single_match: dict | None = None
                        best_single_similarity = -1.0

                        for det in detected_faces:
                            # 直接优先使用检测器返回的 embedding，缺失时再回退局部提特征。
                            emb = normalize_embedding(det.get("embedding"))
                            if emb is None:
                                bbox = det["bbox"]
                                x1, y1, x2, y2 = (
                                    int(bbox[0]), int(bbox[1]),
                                    int(bbox[2]), int(bbox[3]),
                                )
                                x1, y1 = max(0, x1), max(0, y1)
                                x2, y2 = min(w, x2), min(h, y2)
                                if x2 <= x1 or y2 <= y1:
                                    continue
                                face_crop = frame[y1:y2, x1:x2]
                                emb = extract_embedding(face_crop)
                                emb = normalize_embedding(emb)
                                if emb is None:
                                    continue

                            det_confidence = float(det.get("det_score", 0.5))
                            crop_quality = assess_image_quality(
                                frame[
                                    max(0, int(det["bbox"][1])):min(h, int(det["bbox"][3])),
                                    max(0, int(det["bbox"][0])):min(w, int(det["bbox"][2])),
                                ]
                            )

                            if single_mode:
                                face_id_key, known_emb = next(iter(known_embeddings.items()))
                                similarity = weighted_similarity(
                                    embedding=emb,
                                    candidate_emb=known_emb,
                                    bbox=det["bbox"],
                                    kps=det.get("kps"),
                                    quality_score=crop_quality,
                                    frame_width=w,
                                    frame_height=h,
                                    normalized=True,
                                )
                                threshold = adaptive_threshold._base_threshold
                                if det_confidence < 0.5:
                                    threshold += 0.05
                                threshold += frame_quality_penalty
                                if crop_quality < 0.5:
                                    threshold += 0.05
                                threshold = max(0.35, min(0.7, threshold))

                                if similarity >= threshold:
                                    matched_ids.add(face_id_key)
                                    if similarity > best_single_similarity:
                                        best_single_similarity = similarity
                                        best_single_match = det
                            else:
                                candidate_list = list(known_embeddings.values())
                                candidate_ids = list(known_embeddings.keys())

                                max_sim_idx = -1
                                max_weighted_sim = -1.0

                                for idx, candidate_emb in enumerate(candidate_list):
                                    sim = weighted_similarity(
                                        embedding=emb,
                                        candidate_emb=candidate_emb,
                                        bbox=det["bbox"],
                                        kps=det.get("kps"),
                                        quality_score=crop_quality,
                                        frame_width=w,
                                        frame_height=h,
                                        normalized=True,
                                    )
                                    if sim > max_weighted_sim:
                                        max_weighted_sim = sim
                                        max_sim_idx = idx

                                similarities: list[float] = []
                                for candidate_emb in candidate_list:
                                    similarities.append(
                                        weighted_similarity(
                                            embedding=emb,
                                            candidate_emb=candidate_emb,
                                            bbox=det["bbox"],
                                            kps=det.get("kps"),
                                            quality_score=crop_quality,
                                            frame_width=w,
                                            frame_height=h,
                                            normalized=True,
                                        )
                                    )
                                threshold = adaptive_threshold.compute_threshold(
                                    similarities, len(candidate_list)
                                )
                                if det_confidence < 0.5:
                                    threshold += 0.05
                                threshold += frame_quality_penalty
                                if crop_quality < 0.5:
                                    threshold += 0.05
                                threshold = max(0.35, min(0.7, threshold))

                                if max_sim_idx >= 0 and max_weighted_sim >= threshold:
                                    matched_ids.add(candidate_ids[max_sim_idx])

                        if single_mode and single_face_id is not None:
                            if single_face_id in matched_ids and best_single_match is not None:
                                _refresh_tracking_state(
                                    single_target_track,
                                    frame,
                                    best_single_match["bbox"],
                                    timestamp,
                                )
                            else:
                                spatial_candidate = _select_spatially_consistent_face(
                                    single_target_track.bbox,
                                    detected_faces,
                                )
                                if _infer_single_target_presence(
                                    single_target_track,
                                    timestamp,
                                    frame=frame,
                                    spatial_candidate=spatial_candidate,
                                ):
                                    matched_ids.add(single_face_id)
                    elif is_single_face_task and single_face_id is not None:
                        if _infer_single_target_presence(single_target_track, timestamp):
                            matched_ids.add(single_face_id)
                if (
                    is_single_face_task
                    and single_face_id is not None
                    and single_face_id not in matched_ids
                    and not _should_hold_target(single_target_track, timestamp)
                ):
                    single_target_track.reset()

                for fid in face_timelines:
                    face_timelines[fid].append((timestamp, fid in matched_ids))

                tracking_holds_target = (
                    is_single_face_task
                    and single_face_id is not None
                    and (
                        single_face_id in matched_ids
                        or _should_hold_target(single_target_track, timestamp)
                    )
                )
                if tracking_holds_target:
                    reentry_probe_until = -1.0

                if (
                    is_single_face_task
                    and single_face_id is not None
                    and not tracking_holds_target
                    and timestamp >= next_reentry_probe_ts
                ):
                    reentry_probe_until = timestamp + reentry_burst_duration
                    next_reentry_probe_ts = timestamp + reentry_burst_interval

                reentry_probe_active = (
                    is_single_face_task
                    and single_face_id is not None
                    and not tracking_holds_target
                    and timestamp <= reentry_probe_until
                )
                dense_tracking_active = (
                    tracking_holds_target or reentry_probe_active
                )
                continuous_frame_mode = bool(
                    is_single_face_task and dense_tracking_active
                )
                next_sample_frame = frame_idx + (
                    tracking_frame_interval if dense_tracking_active else base_frame_interval
                )

                if sampled_count % 3 == 0 or frame_idx >= total_frames - 1:
                    task.progress = round(
                        min(95.0, ((frame_idx + 1) / max(total_frames, 1)) * 95.0),
                        1,
                    )
                    await db.flush()
                    await _commit_progress(db)
        finally:
            cap.release()

        latest_status = await _get_latest_task_status(task_id, db)
        if latest_status == "cancelled":
            task.status = "cancelled"
            task.error_message = "任务已取消"
            task.completed_at = now_beijing()
            await db.flush()
            await _commit_progress(db)
            logger.info(f"视频分析已取消: task_id={task.id}")
            return

        # 时序平滑 & 生成结果
        face_ids = list(face_timelines.keys())
        await db.execute(delete(Result).where(Result.task_id == task.id))
        await db.flush()

        for i, face_id in enumerate(face_ids):
            timeline = face_timelines[face_id]
            default_segment_merge_gap = (
                settings.SINGLE_FACE_SEGMENT_MERGE_GAP
                if is_single_face_task
                else 1.2
            )
            segment_merge_gap = options.get(
                "segment_merge_gap",
                default_segment_merge_gap,
            )

            present_segments, absent_segments = smooth_segments(
                timeline,
                duration,
                vote_window=settings.VOTE_WINDOW_SIZE,
                vote_threshold=settings.VOTE_THRESHOLD,
                max_gap=settings.MAX_GAP_DURATION,
                confirm_threshold=settings.CONFIRM_THRESHOLD,
                min_segment=settings.MIN_SEGMENT_DURATION,
                segment_merge_gap=segment_merge_gap,
                vote_window_seconds=vote_window_seconds,
                confirm_min_duration=confirm_min_duration,
            )

            occurrence_count = len(present_segments)
            first_seg = present_segments[0] if present_segments else None
            last_seg = present_segments[-1] if present_segments else None

            total_present = sum(s["end"] - s["start"] for s in present_segments)
            total_absent = sum(s["end"] - s["start"] for s in absent_segments)
            presence_rate = (total_present / duration * 100) if duration > 0 else 0

            task_result = Result(
                id=str(uuid.uuid4()),
                task_id=task.id,
                face_id=face_id,
                face_name=id_name_map.get(face_id, "unknown"),
                exists="true" if present_segments else "false",
                present_segments=present_segments,
                absent_segments=absent_segments,
                total_present_time=round(total_present, 2),
                total_absent_time=round(total_absent, 2),
                presence_rate=round(presence_rate, 2),
                occurrence_count=occurrence_count,
                first_seen=round(first_seg["start"], 2) if first_seg else None,
                last_seen=round(last_seg["end"], 2) if last_seg else None,
            )
            db.add(task_result)

            # 更新进度：从 95% 逐步平滑到 100%
            task.progress = round(95.0 + (i + 1) / len(face_ids) * 5.0, 1)
            await db.flush()
            await _commit_progress(db)

        # 完成
        task.status = "completed"
        task.progress = 100.0
        task.completed_at = now_beijing()
        await db.flush()
        await _commit_progress(db)

        logger.info(f"视频分析完成: task_id={task.id}")

    except Exception as e:
        latest_status = await _get_latest_task_status(task_id, db)
        if latest_status == "cancelled":
            task.status = "cancelled"
            task.error_message = "任务已取消"
            task.completed_at = now_beijing()
            await db.flush()
            await _commit_progress(db)
            logger.info(f"视频分析已取消: task_id={task.id}")
            return

        task.status = "failed"
        task.error_message = str(e)[:500]
        task.completed_at = now_beijing()
        await db.flush()
        await _commit_progress(db)
        logger.exception(f"视频分析失败: task_id={task.id}")
