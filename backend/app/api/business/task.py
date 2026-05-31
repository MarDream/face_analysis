"""
任务管理接口
GET /api/v1/business/task/list - 任务列表（分页）
GET /api/v1/business/task/{task_id}/status - 查询任务状态
GET /api/v1/business/task/{task_id}/result - 获取分析结果
"""
import logging
import os
import mimetypes
import uuid as uuid_lib
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func

from app.database import get_db
from app.models.task import Task
from app.models.result import Result
from app.core.auth import get_current_user
from app.schemas.common import APIResponse, PaginatedResponse

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/business/task", tags=["任务管理"])


def _task_updated_at(task: Task):
    """获取任务更新时间"""
    return task.completed_at or task.started_at or task.created_at


class TaskStatus(BaseModel):
    """任务状态"""
    id: str
    status: str
    progress: float
    video_name: Optional[str] = None
    created_at: str
    updated_at: str
    started_at: Optional[str] = None
    completed_at: Optional[str] = None
    duration_seconds: Optional[float] = None


class VideoInfo(BaseModel):
    """视频信息"""
    duration: float
    resolution: str
    fps: float


class FaceResult(BaseModel):
    """人脸分析结果"""
    face_id: str
    name: str
    exists: bool
    present_segments: list[dict]
    absent_segments: list[dict]
    total_present_time: float
    total_absent_time: float
    presence_rate: float
    occurrence_count: int
    first_seen: Optional[float] = None
    last_seen: Optional[float] = None


class TaskResult(BaseModel):
    """任务分析结果"""
    task_id: str
    status: str
    video_info: Optional[VideoInfo] = None
    results: list[FaceResult]
    created_at: str
    completed_at: Optional[str] = None


def get_video_info(video_path: str) -> Optional[dict]:
    """获取视频信息"""
    if not os.path.exists(video_path):
        return None

    import cv2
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


# ============ 任务列表（分页）============

@router.get("/list", response_model=APIResponse[PaginatedResponse[TaskStatus]])
async def list_tasks(
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
    page: int = Query(1, ge=1, description="页码"),
    page_size: int = Query(20, ge=1, le=100, description="每页数量"),
):
    """查询任务列表（分页）"""
    # 查询总数
    count_result = await db.execute(select(func.count(Task.id)))
    total = count_result.scalar()

    # 查询分页数据
    offset = (page - 1) * page_size
    result = await db.execute(
        select(Task)
        .order_by(Task.created_at.desc())
        .offset(offset)
        .limit(page_size)
    )
    tasks = result.scalars().all()

    # 批量查询 results 用于统计
    task_ids = [t.id for t in tasks]
    all_results = {}
    if task_ids:
        results_query = await db.execute(select(Result).where(Result.task_id.in_(task_ids)))
        for r in results_query.scalars().all():
            if r.task_id not in all_results:
                all_results[r.task_id] = []
            all_results[r.task_id].append(r)

    items = []
    for task in tasks:
        # 计算分析时长
        duration_seconds = None
        started = task.started_at
        completed = task.completed_at

        if isinstance(started, str) and started:
            started = datetime.fromisoformat(started.replace('Z', '+00:00'))
        if isinstance(completed, str) and completed:
            completed = datetime.fromisoformat(completed.replace('Z', '+00:00'))

        if started and completed:
            duration_seconds = round((completed - started).total_seconds(), 2)

        items.append(TaskStatus(
            id=task.id,
            status=task.status,
            progress=round(task.progress or 0.0, 1),
            video_name=task.video_name,
            created_at=str(task.created_at),
            updated_at=str(_task_updated_at(task)),
            started_at=str(task.started_at) if task.started_at else None,
            completed_at=str(task.completed_at) if task.completed_at else None,
            duration_seconds=duration_seconds,
        ))

    return APIResponse(
        data=PaginatedResponse(
            items=items,
            total=total,
            page=page,
            page_size=page_size,
        )
    )


# ============ 任务状态 ============

@router.get("/{task_id}/status", response_model=APIResponse[TaskStatus])
async def get_task_status(
    task_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """查询任务状态"""
    result = await db.execute(select(Task).where(Task.id == task_id))
    task = result.scalar_one_or_none()

    if task is None:
        raise HTTPException(status_code=404, detail="任务不存在")

    # 计算时长
    duration_seconds = None
    started = task.started_at
    completed = task.completed_at

    if isinstance(started, str) and started:
        started = datetime.fromisoformat(started.replace('Z', '+00:00'))
    if isinstance(completed, str) and completed:
        completed = datetime.fromisoformat(completed.replace('Z', '+00:00'))

    if started and completed:
        duration_seconds = round((completed - started).total_seconds(), 2)

    return APIResponse(
        data=TaskStatus(
            id=task.id,
            status=task.status,
            progress=round(task.progress or 0.0, 1),
            video_name=task.video_name,
            created_at=str(task.created_at),
            updated_at=str(_task_updated_at(task)),
            started_at=str(task.started_at) if task.started_at else None,
            completed_at=str(task.completed_at) if task.completed_at else None,
            duration_seconds=duration_seconds,
        )
    )


# ============ 任务结果 ============

@router.get("/{task_id}/result", response_model=APIResponse[TaskResult])
async def get_task_result(
    task_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """获取任务分析结果"""
    result = await db.execute(select(Task).where(Task.id == task_id))
    task = result.scalar_one_or_none()

    if task is None:
        raise HTTPException(status_code=404, detail="任务不存在")

    if task.status != "completed":
        raise HTTPException(status_code=400, detail=f"任务尚未完成，当前状态: {task.status}")

    # 查询结果
    results_query = await db.execute(select(Result).where(Result.task_id == task_id))
    rows = results_query.scalars().all()

    face_results = []
    for r in rows:
        face_results.append(FaceResult(
            face_id=r.face_id,
            name=r.face_name or "",
            exists=r.exists == "true",
            present_segments=r.present_segments or [],
            absent_segments=r.absent_segments or [],
            total_present_time=r.total_present_time or 0.0,
            total_absent_time=r.total_absent_time or 0.0,
            presence_rate=r.presence_rate or 0.0,
            occurrence_count=r.occurrence_count or 0,
            first_seen=r.first_seen,
            last_seen=r.last_seen,
        ))

    # 视频信息
    video_info = None
    if task.video_path:
        info = get_video_info(task.video_path)
        if info:
            video_info = VideoInfo(**info)

    return APIResponse(
        data=TaskResult(
            task_id=task.id,
            status=task.status,
            video_info=video_info,
            results=face_results,
            created_at=str(task.created_at),
            completed_at=str(task.completed_at) if task.completed_at else None,
        )
    )


# ============ 获取视频 ============

@router.get("/{task_id}/video")
async def get_task_video(
    task_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
    request: Request = None,
):
    """获取任务对应的视频文件（支持 Range 请求）"""
    result = await db.execute(select(Task).where(Task.id == task_id))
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

    # 检查 Range 请求
    range_header = None
    if request and request.headers.get("Range"):
        range_header = request.headers.get("Range")

    if range_header:
        try:
            range_spec = range_header.replace("bytes=", "")
            start_str, end_str = range_spec.split("-")
            start = int(start_str) if start_str else 0
            end = int(end_str) if end_str else file_size - 1

            if start >= file_size:
                start = 0
                end = min(file_size - 1, 1024 * 1024)
            if end >= file_size:
                end = file_size - 1
            if start > end:
                start = 0
                end = min(file_size - 1, 1024 * 1024)

            content_length = end - start + 1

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
            logger.warning(f"Range 请求解析失败: {e}")

    return FileResponse(
        path=file_path,
        media_type=content_type,
        filename=filename,
        headers={"Accept-Ranges": "bytes", "Content-Length": str(file_size)},
    )