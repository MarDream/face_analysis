"""
统计报告接口
GET /api/v1/business/report/{task_id} - 获取分析统计报告
"""
import logging

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from app.database import get_db
from app.models.task import Task
from app.models.result import Result
from app.core.auth import get_current_user
from app.schemas.common import APIResponse

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/business/report", tags=["统计报告"])


class ReportFaceStats(BaseModel):
    """单人脸统计"""
    face_id: str
    name: str
    exists: bool
    total_present_time: float
    presence_rate: float
    occurrence_count: int


class VideoStats(BaseModel):
    """视频统计"""
    duration: float
    face_count: int
    detected_count: int
    total_present_time: float
    avg_presence_rate: float


class ReportData(BaseModel):
    """报告数据"""
    task_id: str
    video_name: str
    status: str
    video_stats: VideoStats
    face_stats: list[ReportFaceStats]


# ============ 获取统计报告 ============

@router.get("/{task_id}", response_model=APIResponse[ReportData])
async def get_report(
    task_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """获取任务统计报告"""
    # 查询任务
    result = await db.execute(select(Task).where(Task.id == task_id))
    task = result.scalar_one_or_none()

    if task is None:
        raise HTTPException(status_code=404, detail="任务不存在")

    if task.status != "completed":
        raise HTTPException(status_code=400, detail=f"任务尚未完成，当前状态: {task.status}")

    # 查询所有结果
    results_query = await db.execute(select(Result).where(Result.task_id == task_id))
    rows = results_query.scalars().all()

    if not rows:
        raise HTTPException(status_code=404, detail="任务结果不存在")

    # 视频信息
    import cv2
    duration = 0.0
    if task.video_path and __import__('os').path.exists(task.video_path):
        cap = cv2.VideoCapture(task.video_path)
        if cap.isOpened():
            fps = cap.get(cv2.CAP_PROP_FPS)
            frame_count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
            duration = frame_count / fps if fps > 0 else 0
            cap.release()

    # 汇总统计
    face_stats = []
    detected_count = 0
    total_present_time = 0.0
    total_presence_rate = 0.0

    for r in rows:
        exists = r.exists == "true"
        if exists:
            detected_count += 1

        total_present_time += r.total_present_time or 0
        if r.presence_rate:
            total_presence_rate += r.presence_rate

        face_stats.append(ReportFaceStats(
            face_id=r.face_id,
            name=r.face_name or "",
            exists=exists,
            total_present_time=r.total_present_time or 0.0,
            presence_rate=r.presence_rate or 0.0,
            occurrence_count=r.occurrence_count or 0,
        ))

    face_count = len(rows)
    avg_presence_rate = total_presence_rate / face_count if face_count > 0 else 0.0

    return APIResponse(
        data=ReportData(
            task_id=task.id,
            video_name=task.video_name or "",
            status=task.status,
            video_stats=VideoStats(
                duration=round(duration, 2),
                face_count=face_count,
                detected_count=detected_count,
                total_present_time=round(total_present_time, 2),
                avg_presence_rate=round(avg_presence_rate, 2),
            ),
            face_stats=face_stats,
        )
    )