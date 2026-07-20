"""
任务 API 路由
prefix=/api/v1/task
"""
import logging
import os
import uuid
import mimetypes
from datetime import datetime, timezone, timedelta
from typing import Optional
from urllib.parse import quote
import cv2
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse, RedirectResponse, StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from sqlalchemy.orm import load_only

from app.database import get_db
from app.models.task import Task
from app.models.result import Result
from app.models.face import Face
from app.services.task_state_service import repair_completed_task_state
from app.services.storage_service import get_storage
from app.config import settings
from app.core.auth import get_current_user


def now_beijing():
    """获取当前北京时间（无时区信息）"""
    return datetime.now()

logger = logging.getLogger(__name__)
from app.schemas.task import (
    TaskStatusAPIResponse,
    TaskStatusResponse,
    TaskListResponse,
    SimpleAPIResponse,
)
from app.schemas.result import (
    TaskResultResponse,
    TaskResultData,
    TaskTrackingResponse,
    TaskTrackingData,
    TrackingFaceResult,
    FaceResult,
    TimeSegment,
    VideoInfo,
    BoundingBox,
    FrameDetection,
)


def get_video_info(video_path: str) -> dict | None:
    """获取视频元信息"""
    if not os.path.exists(video_path):
        return None

    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        return None

    fps = cap.get(cv2.CAP_PROP_FPS)
    frame_count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))

    cap.release()

    duration = frame_count / fps if fps > 0 else 0

    return {
        "duration": round(duration, 2),
        "resolution": f"{width}x{height}",
        "fps": round(fps, 2),
    }


def _get_task_video_info(task: Task) -> dict | None:
    """优先使用任务创建时缓存的视频元信息，避免详情页重复打开视频文件。"""
    if task.video_duration is not None and task.video_resolution:
        return {
            "duration": round(float(task.video_duration), 2),
            "resolution": task.video_resolution,
            # 历史表结构未保存 FPS；详情页当前不展示该字段，使用 0 兼容响应模型。
            "fps": 0.0,
        }
    return get_video_info(task.video_path) if task.video_path else None


def _parse_minio_path(video_path: str | None) -> tuple[str, str] | None:
    """
    解析 MinIO 对象路径。
    video_path 形如 "face-videos/abc.mp4" 时返回 (bucket, object_name)；
    否则返回 None（视为本地文件）。
    """
    if not video_path or "/" not in video_path:
        return None
    # 仅识别已知 bucket 前缀，避免把本地 Windows 路径误判
    bucket_candidates = {
        settings.STORAGE_BUCKET,
        "face-videos",
        "videos",
        "videos-temp",
    }
    bucket, _, obj = video_path.partition("/")
    if bucket in bucket_candidates and obj:
        return bucket, obj
    return None


def _get_video_playback_url(video_path: str | None, task_id: str) -> str | None:
    """
    解析视频回放 URL：
    - MinIO 路径：返回 MinIO 预签名 URL，浏览器直连（最佳性能）
    - 本地文件：返回 API 路径 /api/v1/task/{task_id}/video
    - 不可用：返回 None
    """
    if not video_path:
        return None

    # MinIO 路径：返回预签名 URL
    minio_info = _parse_minio_path(video_path)
    if minio_info is not None:
        _, object_name = minio_info
        try:
            storage = get_storage()
            if storage.__class__.__name__ == "MinIOStorage":
                return storage.get_url(object_name, expires_hours=24)
        except Exception as e:
            logger.warning(f"生成 MinIO 预签名 URL 失败，回退到 API 代理: {e}")

    # 本地文件：返回 API 路径
    if os.path.exists(video_path):
        return f"/api/v1/task/{task_id}/video"
    return None

router = APIRouter(
    prefix="/api/v1/task",
    tags=["任务管理"],
    dependencies=[Depends(get_current_user)],
)


def _task_updated_at(task: Task):
    """使用可用时间字段推导任务更新时间。"""
    return task.completed_at or task.started_at or task.created_at


def _result_load_options(include_tracking: bool = False):
    """限制结果查询字段，避免详情接口默认加载大体积轨迹 JSON。"""
    columns = [
        Result.task_id,
        Result.face_id,
        Result.face_name,
        Result.exists,
        Result.present_segments,
        Result.absent_segments,
        Result.total_present_time,
        Result.total_absent_time,
        Result.presence_rate,
        Result.occurrence_count,
        Result.first_seen,
        Result.last_seen,
    ]
    if include_tracking:
        columns.append(Result.frame_detections)
    return load_only(*columns)


def _serialize_frame_detections(row: Result) -> list[FrameDetection]:
    """将数据库中的轨迹 JSON 转换为回放叠加所需的数据。"""
    return [
        FrameDetection(
            timestamp=float(item.get("timestamp", 0.0)),
            frame_index=int(item.get("frame_index", 0)),
            bbox=BoundingBox(
                x=float((item.get("bbox") or {}).get("x", 0.0)),
                y=float((item.get("bbox") or {}).get("y", 0.0)),
                width=float((item.get("bbox") or {}).get("width", 0.0)),
                height=float((item.get("bbox") or {}).get("height", 0.0)),
            ),
            confidence=float(item.get("confidence", 0.0)),
            source=str(item.get("source", "face")),
        )
        for item in (getattr(row, "frame_detections", None) or [])
        if (
            isinstance(item, dict)
            and item.get("bbox")
            # 兼容旧任务：历史结果可能已保存 track/spatial 推断框，
            # 这些框不能继续作为视频回放中的红框身份证据。
            and str(item.get("source", "face")) in {"face", "appearance"}
        )
    ]


def _get_video_size_bytes(task: Task) -> int | None:
    """
    获取视频文件大小（字节）。

    优先使用 Task.video_size_bytes 字段（创建时记录，避免文件删除后丢失）。
    回退到文件系统（仅本地存储模式有效）。
    """
    if task.video_size_bytes is not None:
        return task.video_size_bytes
    # 回退：直接读本地文件（仅在 STORAGE_MODE=local 时有效）
    video_path = task.video_path
    if not video_path or not os.path.exists(video_path):
        return None
    try:
        return os.path.getsize(video_path)
    except OSError:
        return None


def _serialize_task(
    task: Task,
    results: list = None,
    face_names: list = None,
    stage_history_avg: dict | None = None,
    include_stages: bool = True,
) -> TaskStatusResponse:
    """统一序列化任务响应。"""
    # 计算分析时长（秒）
    duration_seconds = None

    # 处理可能为字符串或 datetime 对象的时间字段
    started_at = task.started_at
    completed_at = task.completed_at

    # 如果是字符串，转换为 datetime
    if isinstance(started_at, str) and started_at:
        from datetime import datetime
        started_at = datetime.fromisoformat(started_at.replace('Z', '+00:00'))
    if isinstance(completed_at, str) and completed_at:
        from datetime import datetime
        completed_at = datetime.fromisoformat(completed_at.replace('Z', '+00:00'))

    if started_at and completed_at:
        duration_seconds = (completed_at - started_at).total_seconds()

    # 汇总统计字段
    total_present_time = None
    presence_rate = None
    is_appeared = False
    if results:
        total_present_time = sum(r.total_present_time or 0 for r in results)
        rates = [r.presence_rate or 0 for r in results if r.presence_rate > 0]
        presence_rate = sum(rates) / len(rates) if rates else 0
        is_appeared = any(r.exists == "true" for r in results)

    # 解析 stages JSON（SQLAlchemy JSON 列读出后是 list/dict）
    stages_data: list = []
    if include_stages:
        raw_stages = task.stages or []
        if isinstance(raw_stages, list):
            for s in raw_stages:
                if isinstance(s, dict):
                    stages_data.append(s)

    return TaskStatusResponse(
        id=task.id,
        status=task.status,
        progress=round(task.progress or 0.0, 1),
        video_name=task.video_name,
        video_size_bytes=_get_video_size_bytes(task),
        video_duration=task.video_duration,
        video_resolution=task.video_resolution,
        face_ids=task.face_ids or [],
        face_names=face_names or [],
        created_at=task.created_at,
        updated_at=_task_updated_at(task),
        started_at=task.started_at,
        completed_at=task.completed_at,
        error_message=task.error_message,
        duration_seconds=round(duration_seconds, 2) if duration_seconds else None,
        total_present_time=round(total_present_time, 2) if total_present_time else 0,
        presence_rate=round(presence_rate, 2) if presence_rate else 0,
        is_appeared=is_appeared,
        stages=stages_data,
        stage_history_avg=stage_history_avg or {},
    )


@router.get("/list", response_model=TaskListResponse)
async def list_tasks(
    db: AsyncSession = Depends(get_db),
):
    """查询任务列表（包含统计字段）。"""
    result = await db.execute(
        select(Task)
        .options(
            load_only(
                Task.id,
                Task.status,
                Task.progress,
                Task.video_path,
                Task.video_name,
                Task.video_size_bytes,
                Task.video_duration,
                Task.video_resolution,
                Task.face_ids,
                Task.created_at,
                Task.started_at,
                Task.completed_at,
                Task.error_message,
            )
        )
        .order_by(Task.created_at.desc())
    )
    tasks = result.scalars().all()

    # 批量查询所有任务的 results
    task_ids = [t.id for t in tasks]
    all_results = {}
    if task_ids:
        results_query = await db.execute(
            select(Result)
            .options(
                load_only(
                    Result.task_id,
                    Result.face_id,
                    Result.exists,
                    Result.total_present_time,
                    Result.presence_rate,
                )
            )
            .where(Result.task_id.in_(task_ids))
        )
        for r in results_query.scalars().all():
            if r.task_id not in all_results:
                all_results[r.task_id] = []
            all_results[r.task_id].append(r)

    # 批量查询所有人脸姓名
    all_face_ids = set()
    for task in tasks:
        if task.face_ids:
            all_face_ids.update(task.face_ids)

    face_names_map = {}
    if all_face_ids:
        faces_query = await db.execute(
            select(Face).where(Face.id.in_(list(all_face_ids)))
        )
        for face in faces_query.scalars().all():
            face_names_map[face.id] = face.name

    for task in tasks:
        await repair_completed_task_state(task, db, all_results.get(task.id, []))

    return TaskListResponse(data=[
        _serialize_task(
            task,
            all_results.get(task.id, []),
            [face_names_map.get(fid, "") for fid in (task.face_ids or [])],
            include_stages=False,
        )
        for task in tasks
    ])


@router.get("/{task_id}/status", response_model=TaskStatusAPIResponse)
async def get_task_status(
    task_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
):
    """查询任务状态"""
    task_id_str = str(task_id)
    result = await db.execute(
        select(Task)
        .options(
            load_only(
                Task.id,
                Task.status,
                Task.progress,
                Task.video_path,
                Task.video_name,
                Task.video_size_bytes,
                Task.video_duration,
                Task.video_resolution,
                Task.face_ids,
                Task.created_at,
                Task.started_at,
                Task.completed_at,
                Task.error_message,
                Task.stages,
            )
        )
        .where(Task.id == task_id_str)
    )
    task = result.scalar_one_or_none()

    if task is None:
        raise HTTPException(status_code=404, detail="任务不存在")

    # 状态接口只需要汇总字段，禁止加载可能达到数百 KB 的轨迹 JSON。
    results_query = await db.execute(
        select(Result)
        .options(_result_load_options())
        .where(Result.task_id == task_id_str)
    )
    results = results_query.scalars().all()

    await repair_completed_task_state(task, db, results)

    # 查询人脸姓名
    face_names = []
    if task.face_ids:
        faces_query = await db.execute(
            select(Face).where(Face.id.in_(task.face_ids))
        )
        faces_map = {face.id: face.name for face in faces_query.scalars().all()}
        face_names = [faces_map.get(fid, "") for fid in task.face_ids]

    # 计算同名节点历史平均耗时
    from app.services.task_state_service import compute_stage_history_avg
    stage_history_avg = await compute_stage_history_avg(
        db, exclude_task_id=task_id_str
    )

    return TaskStatusAPIResponse(
        data=_serialize_task(
            task, list(results), face_names, stage_history_avg=stage_history_avg
        )
    )


@router.get("/{task_id}/result", response_model=TaskResultResponse)
async def get_task_result(
    task_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
):
    """查询统计结果。视频回放轨迹通过 /tracking 按需加载。"""
    task_id_str = str(task_id)
    result = await db.execute(
        select(Task)
        .options(
            load_only(
                Task.id,
                Task.status,
                Task.video_path,
                Task.video_duration,
                Task.video_resolution,
                Task.created_at,
                Task.completed_at,
                Task.error_message,
            )
        )
        .where(Task.id == task_id_str)
    )
    task = result.scalar_one_or_none()

    if task is None:
        raise HTTPException(status_code=404, detail="任务不存在")

    # 修复异常的“进度 100 但状态仍运行中”任务时，只查询人脸 ID。
    if task.status != "completed":
        repair_query = await db.execute(
            select(Result)
            .options(load_only(Result.face_id))
            .where(Result.task_id == task_id_str)
        )
        repair_rows = repair_query.scalars().all()
        await repair_completed_task_state(task, db, repair_rows)

    if task.status != "completed":
        raise HTTPException(
            status_code=400,
            detail=f"任务尚未完成，当前状态: {task.status}",
        )

    # 首屏只返回统计结果，不加载 frame_detections 大 JSON。
    results_query = await db.execute(
        select(Result)
        .options(_result_load_options())
        .where(Result.task_id == task_id_str)
    )
    rows = results_query.scalars().all()

    # 查询人脸图片信息
    face_ids = [r.face_id for r in rows]
    face_images = {}
    if face_ids:
        faces_query = await db.execute(
            select(Face).where(Face.id.in_(face_ids))
        )
        for face in faces_query.scalars().all():
            if face.image_path:
                face_images[face.id] = f"/api/v1/face/{face.id}/image"

    face_results = [
        FaceResult(
            face_id=r.face_id,
            name=r.face_name or "",
            exists=r.exists == "true",
            image_url=face_images.get(r.face_id),
            present_segments=[
                TimeSegment(start=s["start"], end=s["end"])
                for s in (r.present_segments or [])
            ],
            absent_segments=[
                TimeSegment(start=s["start"], end=s["end"])
                for s in (r.absent_segments or [])
            ],
            total_present_time=r.total_present_time or 0.0,
            total_absent_time=r.total_absent_time or 0.0,
            presence_rate=r.presence_rate or 0.0,
            occurrence_count=r.occurrence_count or 0,
            first_seen=r.first_seen,
            last_seen=r.last_seen,
        )
        for r in rows
    ]

    # 任务创建时已保存大部分元信息；仅对本地旧任务回退读取视频元数据。
    video_info_data = _get_task_video_info(task)
    video_info = VideoInfo(**video_info_data) if video_info_data else None

    return TaskResultResponse(
        data=TaskResultData(
            task_id=task.id,
            status=task.status,
            video_info=video_info,
            results=face_results,
            created_at=task.created_at,
            completed_at=task.completed_at,
            video_url=_get_video_playback_url(task.video_path, task.id),
            error_message=task.error_message,
        )
    )


@router.get("/{task_id}/tracking", response_model=TaskTrackingResponse)
async def get_task_tracking(
    task_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
):
    """按需获取视频回放红框轨迹，避免阻塞分析结果首屏。"""
    task_id_str = str(task_id)
    task_query = await db.execute(
        select(Task.id, Task.status).where(Task.id == task_id_str)
    )
    task_row = task_query.one_or_none()

    if task_row is None:
        raise HTTPException(status_code=404, detail="任务不存在")
    if task_row.status != "completed":
        raise HTTPException(
            status_code=400,
            detail=f"任务尚未完成，当前状态: {task_row.status}",
        )

    results_query = await db.execute(
        select(Result)
        .options(
            load_only(
                Result.face_id,
                Result.face_name,
                Result.frame_detections,
            )
        )
        .where(Result.task_id == task_id_str)
    )
    tracking = [
        TrackingFaceResult(
            face_id=row.face_id,
            name=row.face_name or "",
            frame_detections=_serialize_frame_detections(row),
        )
        for row in results_query.scalars().all()
    ]

    return TaskTrackingResponse(
        data=TaskTrackingData(task_id=task_id, tracking=tracking)
    )


@router.get("/{task_id}/video")
async def get_task_video(
    task_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    request: Request = None,
):
    """获取任务对应的视频文件。支持 HTTP Range 请求实现拖动进度条。
    - MinIO 存储时：302 重定向到 MinIO 预签名 URL（浏览器直连）
    - 本地存储时：流式返回文件
    """
    task_id_str = str(task_id)
    result = await db.execute(select(Task).where(Task.id == task_id_str))
    task = result.scalar_one_or_none()

    if task is None:
        raise HTTPException(status_code=404, detail="任务不存在")

    if not task.video_path:
        raise HTTPException(status_code=404, detail="视频文件不存在")

    # MinIO 路径：302 重定向到预签名 URL
    minio_info = _parse_minio_path(task.video_path)
    if minio_info is not None:
        _, object_name = minio_info
        try:
            storage = get_storage()
            if storage.__class__.__name__ == "MinIOStorage":
                presigned_url = storage.get_url(object_name, expires_hours=24)
                logger.info(f"视频回放重定向到 MinIO: task={task_id_str}, object={object_name}")
                return RedirectResponse(url=presigned_url, status_code=302)
        except Exception as e:
            logger.error(f"MinIO 重定向失败: {e}")
            raise HTTPException(status_code=502, detail=f"MinIO 视频访问失败: {e}")

    # 本地文件：流式返回
    if not os.path.exists(task.video_path):
        raise HTTPException(status_code=404, detail="视频文件不存在")

    file_path = task.video_path
    file_size = os.path.getsize(file_path)
    content_type, _ = mimetypes.guess_type(file_path)
    content_type = content_type or "application/octet-stream"
    filename = task.video_name or os.path.basename(file_path)

    # 检查是否有 Range 请求头
    range_header = None
    if request and request.headers.get("Range"):
        range_header = request.headers.get("Range")

    content_disposition = f"inline; filename*=UTF-8''{quote(filename)}"

    def iter_file(start: int, content_length: int):
        with open(file_path, "rb") as f:
            f.seek(start)
            remaining = content_length
            while remaining > 0:
                chunk = f.read(min(1024 * 1024, remaining))
                if not chunk:
                    break
                remaining -= len(chunk)
                yield chunk

    if range_header:
        # 解析 Range 头，格式: bytes=start-end / bytes=start- / bytes=-suffix
        try:
            range_spec = range_header.replace("bytes=", "", 1).split(",", 1)[0].strip()
            start_str, end_str = range_spec.split("-", 1)

            if start_str == "":
                suffix_length = int(end_str)
                start = max(file_size - suffix_length, 0)
                end = file_size - 1
            else:
                start = int(start_str)
                end = int(end_str) if end_str else file_size - 1

            if start < 0 or start >= file_size or end < start:
                raise HTTPException(
                    status_code=416,
                    detail="Range Not Satisfiable",
                    headers={"Content-Range": f"bytes */{file_size}"},
                )
            end = min(end, file_size - 1)
            content_length = end - start + 1

            return StreamingResponse(
                iter_file(start, content_length),
                status_code=206,
                media_type=content_type,
                headers={
                    "Accept-Ranges": "bytes",
                    "Content-Range": f"bytes {start}-{end}/{file_size}",
                    "Content-Length": str(content_length),
                    "Content-Disposition": content_disposition,
                },
            )
        except HTTPException:
            raise
        except Exception as e:
            logger.warning(f"Range 请求解析失败，回退完整文件响应: {e}")

    # 无 Range 头或解析失败：仍以内联方式返回，避免浏览器当作附件下载。
    return FileResponse(
        path=file_path,
        media_type=content_type,
        headers={
            "Accept-Ranges": "bytes",
            "Content-Disposition": content_disposition,
        },
    )


@router.post("/{task_id}/cancel", response_model=SimpleAPIResponse)
async def cancel_task(
    task_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
):
    """取消尚未完成的任务。"""
    task_id_str = str(task_id)
    result = await db.execute(select(Task).where(Task.id == task_id_str))
    task = result.scalar_one_or_none()

    if task is None:
        raise HTTPException(status_code=404, detail="任务不存在")

    if task.status == "completed":
        raise HTTPException(status_code=400, detail="任务已完成，无法取消")
    if task.status == "failed":
        raise HTTPException(status_code=400, detail="任务已失败，无需取消")
    if task.status == "cancelled":
        return SimpleAPIResponse(message="任务已取消")

    task.status = "cancelled"
    task.error_message = "任务已取消"
    task.completed_at = now_beijing()
    await db.flush()

    return SimpleAPIResponse(message="任务已取消")


@router.delete("/{task_id}", response_model=SimpleAPIResponse)
async def delete_task(
    task_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
):
    """删除任务及其结果。仅运行中的任务不允许直接删除。"""
    task_id_str = str(task_id)
    result = await db.execute(select(Task).where(Task.id == task_id_str))
    task = result.scalar_one_or_none()

    if task is None:
        raise HTTPException(status_code=404, detail="任务不存在")

    if task.status in {"pending", "processing", "running"}:
        raise HTTPException(status_code=409, detail="任务仍在运行中，请先取消任务")

    result_query = await db.execute(select(Result).where(Result.task_id == task_id_str))
    task_results = result_query.scalars().all()
    for row in task_results:
        await db.delete(row)

    if task.video_path and os.path.exists(task.video_path):
        try:
            os.remove(task.video_path)
        except PermissionError as e:
            # 文件被占用或权限不足，跳过删除
            import logging
            logging.warning(f"无法删除视频文件 {task.video_path}: {e}")

    await db.delete(task)
    await db.flush()

    return SimpleAPIResponse(message="删除成功")


class ReanalyzeRequest(BaseModel):
    """任务重新分析请求体"""
    segment_merge_gap: Optional[float] = Field(default=1.2, description="段合并间隔（秒）")


@router.post("/{task_id}/reanalyze", response_model=TaskStatusAPIResponse)
async def reanalyze_task(
    task_id: uuid.UUID,
    req: ReanalyzeRequest,
    db: AsyncSession = Depends(get_db),
):
    """重新分析已完成的任务。支持自定义段合并间隔参数。创建新任务保留历史记录。"""
    from app.services.video_service import process_video
    import asyncio
    from concurrent.futures import ThreadPoolExecutor

    task_id_str = str(task_id)
    result = await db.execute(select(Task).where(Task.id == task_id_str))
    original_task = result.scalar_one_or_none()

    if original_task is None:
        raise HTTPException(status_code=404, detail="任务不存在")

    if original_task.status not in {"completed", "failed", "cancelled"}:
        raise HTTPException(
            status_code=400,
            detail=f"任务状态为 {original_task.status}，仅支持对已完成、失败或已取消的任务进行重新分析",
        )

    # 创建新任务（新任务ID），保留原任务历史记录
    new_task_id = str(uuid.uuid4())
    new_task = Task(
        id=new_task_id,
        status="pending",
        video_path=original_task.video_path,  # 复用同一视频文件
        video_name=original_task.video_name,
        video_size_bytes=original_task.video_size_bytes,  # 继承原任务视频大小
        video_duration=original_task.video_duration,
        video_resolution=original_task.video_resolution,
        video_hash=original_task.video_hash,
        face_ids=original_task.face_ids,
        options={
            **(original_task.options or {}),
            "segment_merge_gap": req.segment_merge_gap,
            "reanalyze_of": task_id_str,  # 记录重新分析的原任务ID
            "original_video_name": original_task.video_name,
        },
        progress=0.0,
    )
    db.add(new_task)
    await db.flush()
    await db.commit()

    # 在后台启动重新分析
    loop = asyncio.get_event_loop()
    executor = ThreadPoolExecutor(max_workers=1)

    def _run_process():
        asyncio.run(_process_task(new_task_id))

    async def _process_task(tid: str):
        from app.database import _create_engine
        from sqlalchemy.ext.asyncio import async_sessionmaker, AsyncSession

        engine = _create_engine()
        session_factory = async_sessionmaker(
            engine,
            class_=AsyncSession,
            expire_on_commit=False,
        )
        async with session_factory() as db_session:
            try:
                await process_video(tid, db_session)
                await db_session.commit()
            except Exception:
                await db_session.rollback()
                logger.exception(f"重新分析任务失败: task_id={tid}")
            finally:
                await engine.dispose()

    loop.run_in_executor(executor, _run_process)

    logger.info(f"任务重新分析已启动（新任务）: original_task_id={task_id_str}, new_task_id={new_task_id}, segment_merge_gap={req.segment_merge_gap}")

    return TaskStatusAPIResponse(
        data=TaskStatusResponse(
            id=new_task.id,
            status=new_task.status,
            progress=new_task.progress,
            video_name=new_task.video_name,
            video_size_bytes=_get_video_size_bytes(new_task),
            face_ids=new_task.face_ids or [],
            created_at=new_task.created_at,
            updated_at=new_task.created_at,
            started_at=None,
            completed_at=None,
            error_message=None,
        )
    )
