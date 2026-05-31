"""
统计服务 - 生成分析报告
"""
import logging
import uuid
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.task import Task
from app.models.result import Result

logger = logging.getLogger(__name__)


async def generate_report(task_id: uuid.UUID, db: AsyncSession) -> dict:
    """
    生成统计报告

    Args:
        task_id: 任务 ID
        db: 数据库会话

    Returns:
        报告字典，包含任务信息和各人脸统计

    Raises:
        ValueError: 任务不存在或未完成
    """
    task_id_str = str(task_id)

    # 获取任务
    task_result = await db.execute(select(Task).where(Task.id == task_id_str))
    task = task_result.scalar_one_or_none()
    if task is None:
        raise ValueError(f"任务不存在: {task_id}")

    if task.status != "completed":
        raise ValueError(f"任务未完成，当前状态: {task.status}")

    # 获取所有结果
    result_query = await db.execute(
        select(Result).where(Result.task_id == task_id_str)
    )
    results = list(result_query.scalars().all())

    # 生成每个人脸的统计
    face_stats = []
    for r in results:
        face_stats.append({
            "face_id": str(r.face_id),
            "face_name": r.face_name,
            "exists": r.exists == "true",
            "present_segments": r.present_segments or [],
            "absent_segments": r.absent_segments or [],
            "total_present_time": r.total_present_time or 0.0,
            "total_absent_time": r.total_absent_time or 0.0,
            "presence_rate": r.presence_rate or 0.0,
            "occurrence_count": r.occurrence_count or 0,
            "first_seen": r.first_seen,
            "last_seen": r.last_seen,
        })

    # 计算汇总统计
    total_faces = len(face_stats)
    detected_faces = sum(1 for fs in face_stats if fs["exists"])
    avg_presence_rate = (
        sum(fs["presence_rate"] for fs in face_stats) / total_faces
        if total_faces > 0
        else 0.0
    )

    report = {
        "task_id": str(task.id),
        "video_name": task.video_name,
        "status": task.status,
        "summary": {
            "total_faces": total_faces,
            "detected_faces": detected_faces,
            "undetected_faces": total_faces - detected_faces,
            "average_presence_rate": round(avg_presence_rate, 2),
        },
        "face_stats": face_stats,
        "created_at": task.created_at.isoformat() if task.created_at else None,
        "completed_at": task.completed_at.isoformat() if task.completed_at else None,
    }

    logger.info(f"统计报告已生成: task_id={task_id}, 共 {total_faces} 个人脸")
    return report
