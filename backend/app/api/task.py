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
import cv2
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from app.database import get_db
from app.models.task import Task
from app.models.result import Result
from app.models.face import Face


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
    FaceResult,
    TimeSegment,
    VideoInfo,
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

router = APIRouter(prefix="/api/v1/task", tags=["任务管理"])


def _task_updated_at(task: Task):
    """使用可用时间字段推导任务更新时间。"""
    return task.completed_at or task.started_at or task.created_at


def _get_video_size_bytes(video_path: str | None) -> int | None:
    """获取视频文件大小（字节）。"""
    if not video_path or not os.path.exists(video_path):
        return None

    try:
        return os.path.getsize(video_path)
    except OSError:
        return None


def _serialize_task(task: Task, results: list = None, face_names: list = None) -> TaskStatusResponse:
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

    return TaskStatusResponse(
        id=task.id,
        status=task.status,
        progress=round(task.progress or 0.0, 1),
        video_name=task.video_name,
        video_size_bytes=_get_video_size_bytes(task.video_path),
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
    )


@router.get("/list", response_model=TaskListResponse)
async def list_tasks(
    db: AsyncSession = Depends(get_db),
):
    """查询任务列表（包含统计字段）。"""
    result = await db.execute(select(Task).order_by(Task.created_at.desc()))
    tasks = result.scalars().all()

    # 批量查询所有任务的 results
    task_ids = [t.id for t in tasks]
    all_results = {}
    if task_ids:
        results_query = await db.execute(
            select(Result).where(Result.task_id.in_(task_ids))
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

    return TaskListResponse(data=[
        _serialize_task(
            task,
            all_results.get(task.id, []),
            [face_names_map.get(fid, "") for fid in (task.face_ids or [])]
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
    result = await db.execute(select(Task).where(Task.id == task_id_str))
    task = result.scalar_one_or_none()

    if task is None:
        raise HTTPException(status_code=404, detail="任务不存在")

    # 查询该任务的 results 用于统计
    results_query = await db.execute(
        select(Result).where(Result.task_id == task_id_str)
    )
    results = results_query.scalars().all()

    # 查询人脸姓名
    face_names = []
    if task.face_ids:
        faces_query = await db.execute(
            select(Face).where(Face.id.in_(task.face_ids))
        )
        faces_map = {face.id: face.name for face in faces_query.scalars().all()}
        face_names = [faces_map.get(fid, "") for fid in task.face_ids]

    return TaskStatusAPIResponse(data=_serialize_task(task, list(results), face_names))


@router.get("/{task_id}/result", response_model=TaskResultResponse)
async def get_task_result(
    task_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
):
    """查询任务结果"""
    task_id_str = str(task_id)
    result = await db.execute(select(Task).where(Task.id == task_id_str))
    task = result.scalar_one_or_none()

    if task is None:
        raise HTTPException(status_code=404, detail="任务不存在")

    if task.status != "completed":
        raise HTTPException(
            status_code=400,
            detail=f"任务尚未完成，当前状态: {task.status}",
        )

    # 查询该任务的所有结果
    results_query = await db.execute(
        select(Result).where(Result.task_id == task_id_str)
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
            # 构建人脸图片 URL
            if face.image_path:
                filename = os.path.basename(face.image_path)
                face_images[face.id] = f"/api/v1/face/image/{filename}"

    face_results = []
    for r in rows:
        face_results.append(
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
        )

    # 获取视频信息
    video_info_data = get_video_info(task.video_path) if task.video_path else None
    video_info = VideoInfo(**video_info_data) if video_info_data else None

    return TaskResultResponse(
        data=TaskResultData(
            task_id=task.id,
            status=task.status,
            video_info=video_info,
            results=face_results,
            created_at=task.created_at,
            completed_at=task.completed_at,
            video_url=f"/api/v1/task/{task.id}/video" if task.video_path and os.path.exists(task.video_path) else None,
            error_message=task.error_message,
        )
    )


@router.get("/{task_id}/video")
async def get_task_video(
    task_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    request: Request = None,
):
    """获取任务对应的视频文件。支持 HTTP Range 请求实现拖动进度条。"""
    task_id_str = str(task_id)
    result = await db.execute(select(Task).where(Task.id == task_id_str))
    task = result.scalar_one_or_none()

    if task is None:
        raise HTTPException(status_code=404, detail="任务不存在")

    if not task.video_path or not os.path.exists(task.video_path):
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

    if range_header:
        # 解析 Range 头，格式: bytes=start-end
        try:
            range_spec = range_header.replace("bytes=", "")
            start_str, end_str = range_spec.split("-")
            start = int(start_str) if start_str else 0
            end = int(end_str) if end_str else file_size - 1

            # 确保范围合法
            if start >= file_size:
                start = 0
                end = min(file_size - 1, 1024 * 1024)  # 返回第一MB
            if end >= file_size:
                end = file_size - 1
            if start > end:
                start = 0
                end = min(file_size - 1, 1024 * 1024)

            content_length = end - start + 1

            # 读取指定范围的字节
            def iter_file():
                with open(file_path, "rb") as f:
                    f.seek(start)
                    remaining = content_length
                    while remaining > 0:
                        chunk_size = min(8192, remaining)
                        chunk = f.read(chunk_size)
                        if not chunk:
                            break
                        remaining -= len(chunk)
                        yield chunk

            # 返回 206 Partial Content
            from starlette.responses import Response
            return Response(
                content=iter_file(),
                status_code=206,
                media_type=content_type,
                headers={
                    "Accept-Ranges": "bytes",
                    "Content-Range": f"bytes {start}-{end}/{file_size}",
                    "Content-Length": str(content_length),
                    "Content-Disposition": f'inline; filename="{filename}"',
                }
            )
        except Exception as e:
            # Range 解析失败，返回完整文件
            import logging
            logging.warning(f"Range 请求解析失败: {e}")

    # 无 Range 头或解析失败，返回完整文件
    return FileResponse(
        path=file_path,
        media_type=content_type,
        filename=filename,
        headers={
            "Accept-Ranges": "bytes",
            "Content-Length": str(file_size),
        }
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
            video_size_bytes=_get_video_size_bytes(new_task.video_path),
            face_ids=new_task.face_ids or [],
            created_at=new_task.created_at,
            updated_at=new_task.created_at,
            started_at=None,
            completed_at=None,
            error_message=None,
        )
    )
