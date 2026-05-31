"""
视频分析接口
POST /api/v1/business/video/analyze - 提交视频分析（URL）
POST /api/v1/business/video/upload - 上传视频分析
"""
import asyncio
import logging
import uuid
import os
from concurrent.futures import ThreadPoolExecutor
from typing import Optional, List

import aiofiles
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Query
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy import select
from pydantic import BaseModel, Field

from app.database import get_db, _create_engine
from app.models.task import Task
from app.models.face import Face
from app.config import settings
from app.core.auth import get_current_user
from app.schemas.common import APIResponse
from app.utils.file_hash import calculate_file_hash, get_file_extension

logger = logging.getLogger(__name__)

# 线程池
_executor = ThreadPoolExecutor(max_workers=settings.MAX_WORKERS if hasattr(settings, "MAX_WORKERS") else 2)

router = APIRouter(prefix="/api/v1/business/video", tags=["视频分析"])


def _process_video_sync(task_id: str) -> None:
    """同步封装的 process_video"""
    from app.services.video_service import process_video

    async def _run() -> None:
        engine = _create_engine()
        session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
        async with session_factory() as db:
            try:
                await process_video(task_id, db)
                await db.commit()
            except Exception:
                await db.rollback()
                logger.exception(f"后台任务执行失败: task_id={task_id}")
            finally:
                await engine.dispose()

    asyncio.run(_run())


async def _start_background_process(task_id: str) -> None:
    """后台启动视频分析"""
    loop = asyncio.get_event_loop()
    loop.run_in_executor(_executor, _process_video_sync, task_id)
    logger.info(f"视频分析任务已后台启动: task_id={task_id}")


class AnalyzeRequest(BaseModel):
    """视频分析请求"""
    video_url: str = Field(..., description="视频 URL")
    face_ids: List[str] = Field(..., min_length=1, description="待识别的人脸 ID 列表")
    options: Optional[dict] = Field(default_factory=dict, description="分析选项")


class TaskResponse(BaseModel):
    """任务响应"""
    task_id: str
    status: str
    video_name: Optional[str] = None


# ============ 提交视频分析 ============

@router.post("/analyze", response_model=APIResponse[TaskResponse])
async def analyze_video(
    req: AnalyzeRequest,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """提交视频分析任务（通过 URL）"""
    # 验证 face_ids
    result = await db.execute(select(Face.id).where(Face.id.in_(req.face_ids)))
    found_ids = {row[0] for row in result.fetchall()}
    missing = set(req.face_ids) - found_ids
    if missing:
        raise HTTPException(status_code=400, detail=f"以下人脸 ID 不存在: {missing}")

    task = Task(
        id=str(uuid.uuid4()),
        status="pending",
        video_path=req.video_url,
        video_name=req.video_url.split("/")[-1] if req.video_url else None,
        face_ids=req.face_ids,
        options=req.options or {},
    )
    db.add(task)
    await db.flush()
    await db.refresh(task)

    await _start_background_process(task.id)

    return APIResponse(
        data=TaskResponse(
            task_id=task.id,
            status=task.status,
            video_name=task.video_name,
        ),
        message="视频分析任务已创建"
    )


# ============ 上传视频分析 ============

@router.post("/upload", response_model=APIResponse[TaskResponse])
async def upload_video(
    file: UploadFile = File(..., description="视频文件"),
    face_ids: str = Query(..., description="逗号分隔的人脸 ID 列表"),
    options: Optional[str] = Query(None, description="JSON 格式的分析选项"),
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """上传视频文件并提交分析任务"""
    import json

    # 解析 face_ids
    try:
        parsed_face_ids = [fid.strip() for fid in face_ids.split(",")]
    except Exception:
        raise HTTPException(status_code=400, detail="face_ids 格式无效")

    if not parsed_face_ids:
        raise HTTPException(status_code=400, detail="至少需要一个人脸 ID")

    # 解析 options
    parsed_options = {}
    if options:
        try:
            parsed_options = json.loads(options)
        except json.JSONDecodeError:
            raise HTTPException(status_code=400, detail="options 不是有效的 JSON")

    # 验证 face_ids 存在
    result = await db.execute(select(Face.id).where(Face.id.in_(parsed_face_ids)))
    found_ids = {row[0] for row in result.fetchall()}
    missing = set(parsed_face_ids) - found_ids
    if missing:
        raise HTTPException(status_code=400, detail=f"以下人脸 ID 不存在: {missing}")

    # 保存上传文件
    video_id = str(uuid.uuid4())
    upload_dir = os.path.join(settings.UPLOAD_DIR, "videos")
    os.makedirs(upload_dir, exist_ok=True)

    ext = get_file_extension(file.filename or ".mp4")
    temp_path = os.path.join(upload_dir, f"temp_{video_id}{ext}")

    async with aiofiles.open(temp_path, "wb") as f:
        while chunk := await file.read(1024 * 1024):
            await f.write(chunk)

    # 计算哈希
    file_hash = calculate_file_hash(temp_path, algorithm="sha256")

    # 检查重复
    existing = await db.execute(select(Task).where(Task.video_hash == file_hash))
    existing_task = existing.scalar_one_or_none()

    if existing_task:
        if os.path.exists(temp_path):
            os.remove(temp_path)

        task = Task(
            id=video_id,
            status="pending",
            video_path=existing_task.video_path,
            video_name=file.filename,
            video_hash=file_hash,
            face_ids=parsed_face_ids,
            options=parsed_options,
        )
        db.add(task)
        await db.flush()
        await db.refresh(task)
        await _start_background_process(task.id)

        return APIResponse(
            data=TaskResponse(task_id=task.id, status=task.status, video_name=task.video_name),
            message="视频已存在，复用现有文件"
        )

    # 新视频
    final_path = os.path.join(upload_dir, f"{file_hash[:16]}{ext}")
    if os.path.exists(final_path):
        if os.path.exists(temp_path):
            os.remove(temp_path)
    else:
        os.rename(temp_path, final_path)

    task = Task(
        id=video_id,
        status="pending",
        video_path=final_path,
        video_name=file.filename,
        video_hash=file_hash,
        face_ids=parsed_face_ids,
        options=parsed_options,
    )
    db.add(task)
    await db.flush()
    await db.refresh(task)

    await _start_background_process(task.id)

    return APIResponse(
        data=TaskResponse(task_id=task.id, status=task.status, video_name=task.video_name),
        message="视频上传成功，分析任务已创建"
    )