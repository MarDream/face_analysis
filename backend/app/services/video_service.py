"""
视频分析服务 - 创建任务、处理视频、帧提取、人脸比对
"""
import logging
import os
import uuid
import math
from datetime import datetime, timezone, timedelta

import cv2
import numpy as np
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.face import Face
from app.models.task import Task
from app.models.result import Result
from app.config import settings

logger = logging.getLogger(__name__)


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
    id_set = set(face_ids)
    return {
        face.id: np.frombuffer(face.embedding, dtype=np.float32).copy()
        for face in db_faces
        if face.id in id_set
    }


async def _get_latest_task_status(task_id: str, db: AsyncSession) -> str | None:
    """查询任务最新状态，用于跨会话协作式取消。"""
    result = await db.execute(select(Task.status).where(Task.id == task_id))
    return result.scalar_one_or_none()


async def _commit_progress(db: AsyncSession) -> None:
    """提交中间状态，确保前端可见最新进度。"""
    await db.commit()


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
    from app.core.detector import detect_faces
    from app.core.extractor import extract_embedding
    from app.core.matcher import AdaptiveThreshold, cosine_similarity, weighted_similarity, compare_with_fusion
    from app.core.temporal import smooth_segments
    from app.core.quality import assess_quality, assess_image_quality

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
        id_name_map = {face.id: face.name for face in db_faces}

        # 读取分析选项
        options = task.options or {}
        is_single_face_task = len(task.face_ids) == 1
        sample_rate = options.get(
            "sample_rate",
            settings.SINGLE_FACE_SAMPLE_RATE if is_single_face_task else settings.DEFAULT_SAMPLE_RATE,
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

        # 按采样间隔计算（固定采样间隔，不再动态调整）
        frame_interval = max(1, int(fps / sample_rate))
        sampled_count = 0
        max_sampled_frames = max(1, math.ceil(total_frames / frame_interval))

        # 每个人脸的检测时间线: [(timestamp, detected)]
        face_timelines: dict[str, list[tuple[float, bool]]] = {
            fid: [] for fid in known_embeddings
        }
        previous_detected_faces: list[dict] = []
        # 移除动态采样逻辑，使用固定采样间隔以确保处理时间可预测
        # was_detected_in_last_frame: bool = False  # 已移除

        try:
            frame_idx = 0
            while True:
                ret, frame = cap.read()
                if not ret:
                    break

                if frame_idx % frame_interval == 0:
                    timestamp = frame_idx / fps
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

                    # 图像质量评估
                    if not assess_quality(frame, min_quality):
                        # 质量太低，该帧所有人脸标记为未检测到
                        for fid in face_timelines:
                            face_timelines[fid].append((timestamp, False))
                    else:
                        # 检测人脸
                        detected_faces: list[dict] = []
                        h, w = frame.shape[:2]

                        # 单人脸任务优先在上一帧 ROI 内检测，可显著降低 CPU 推理成本。
                        if is_single_face_task and previous_detected_faces:
                            roi_x1, roi_y1, roi_x2, roi_y2 = _expand_bbox(
                                previous_detected_faces[0]["bbox"],
                                frame_width=w,
                                frame_height=h,
                                expand_ratio=settings.ROI_EXPAND_RATIO,
                            )
                            roi = frame[roi_y1:roi_y2, roi_x1:roi_x2]
                            if roi.size > 0:
                                roi_faces = detect_faces(roi, det_size=det_size)
                                detected_faces = _offset_detected_faces(roi_faces, roi_x1, roi_y1)

                        if not detected_faces:
                            detected_faces = detect_faces(frame, det_size=det_size)

                        # 为每张已知人脸判断是否出现在该帧
                        matched_ids = set()
                        if detected_faces:
                            previous_detected_faces = detected_faces
                            for det in detected_faces:
                                # P1-1: 直接使用 detector 返回的 embedding（已 ArcFace 识别）
                                # 仅在 embedding 缺失时 fallback 到 extract_embedding
                                emb = det.get("embedding")
                                if emb is None or emb is None:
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
                                    if emb is None:
                                        continue

                                # 获取检测置信度
                                det_confidence = det.get("det_score", 0.5)

                                # 评估人脸区域图像质量
                                crop_quality = assess_image_quality(
                                    frame[max(0, int(det["bbox"][1])):min(h, int(det["bbox"][3])),
                                          max(0, int(det["bbox"][0])):min(w, int(det["bbox"][2]))]
                                )

                                # P1-2: 1:N 快速路径（单脸场景不遍历候选列表）
                                single_mode = len(known_embeddings) == 1

                                if single_mode:
                                    # 使用加权相似度替代原始余弦相似度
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
                                    if crop_quality < 0.5:
                                        threshold += 0.05
                                    threshold = max(0.35, min(0.7, threshold))
                                    if similarity >= threshold:
                                        matched_ids.add(face_id_key)
                                else:
                                    # N:N 通用路径：使用加权相似度并选最佳匹配
                                    candidate_list = list(known_embeddings.values())
                                    candidate_ids = list(known_embeddings.keys())

                                    # 找到加权相似度最高的候选人脸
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

                                    # 计算自适应阈值
                                    similarities = [
                                        cosine_similarity(emb, ce, normalized=True)
                                        for ce in candidate_list
                                    ]
                                    threshold = adaptive_threshold.compute_threshold(
                                        similarities, len(candidate_list)
                                    )
                                    if det_confidence < 0.5:
                                        threshold += 0.05
                                    if crop_quality < 0.5:
                                        threshold += 0.05

                                    # 只将最佳匹配（超过阈值）与已知人脸比对
                                    if max_sim_idx >= 0 and max_weighted_sim >= threshold:
                                        matched_ids.add(candidate_ids[max_sim_idx])
                        else:
                            previous_detected_faces = []

                        for fid in face_timelines:
                            face_timelines[fid].append((timestamp, fid in matched_ids))

                    # 固定采样：使用固定的 frame_interval，不再动态调整
                    # 这样可以确保处理时间可预测

                    # 更新进度（使用实际采样帧数与预估最大采样帧数的比例）
                    if sampled_count % 3 == 0 or sampled_count == max_sampled_frames:
                        task.progress = round(
                            min(95.0, sampled_count / max(max_sampled_frames, 1) * 100),
                            1,
                        )
                        await db.flush()
                        await _commit_progress(db)

                frame_idx += 1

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
        for i, face_id in enumerate(face_ids):
            timeline = face_timelines[face_id]
            # 从 options 中获取段合并间隔参数，默认为 1.2 秒（1~1.5 秒范围内）
            segment_merge_gap = options.get("segment_merge_gap", 1.2)

            present_segments, absent_segments = smooth_segments(
                timeline,
                duration,
                vote_window=settings.VOTE_WINDOW_SIZE,
                vote_threshold=settings.VOTE_THRESHOLD,
                max_gap=settings.MAX_GAP_DURATION,
                confirm_threshold=settings.CONFIRM_THRESHOLD,
                min_segment=settings.MIN_SEGMENT_DURATION,
                segment_merge_gap=segment_merge_gap,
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
