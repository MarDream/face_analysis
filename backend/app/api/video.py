"""
视频分析 API 路由
prefix=/api/v1/video
"""
import asyncio
import logging
import uuid
import os
from concurrent.futures import ThreadPoolExecutor

import aiofiles
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Query
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy import select
from typing import Optional, List
from pydantic import BaseModel, Field

from app.database import get_db, _create_engine
from app.models.task import Task
from app.models.face import Face
from app.schemas.task import TaskCreateResponse
from app.config import settings
from app.utils.file_hash import calculate_file_hash, get_file_extension

logger = logging.getLogger(__name__)

# 线程池，用于运行包含同步 CV2 操作的 process_video
_executor = ThreadPoolExecutor(max_workers=settings.MAX_WORKERS if hasattr(settings, "MAX_WORKERS") else 2)

router = APIRouter(prefix="/api/v1/video", tags=["视频分析"])


def _process_video_sync(task_id: str) -> None:
    """
    同步封装的 process_video，用于 ThreadPoolExecutor。

    每个后台任务创建独立的数据库会话，避免跨线程共享 AsyncSession。
    """
    import asyncio
    from app.services.video_service import process_video

    async def _run() -> None:
        engine = _create_engine()
        session_factory = async_sessionmaker(
            engine,
            class_=AsyncSession,
            expire_on_commit=False,
        )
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
    """
    将 _process_video_sync 提交到线程池，在后台非阻塞执行。
    """
    loop = asyncio.get_event_loop()
    loop.run_in_executor(_executor, _process_video_sync, task_id)
    logger.info(f"视频分析任务已后台启动: task_id={task_id}")


class AnalyzeRequest(BaseModel):
    """视频分析请求体"""
    video_url: Optional[str] = Field(None, description="视频 URL")
    face_ids: List[uuid.UUID] = Field(..., min_length=1, description="待识别的人脸 ID 列表")
    options: Optional[dict] = Field(default_factory=dict, description="分析选项")


@router.post("/analyze", response_model=TaskCreateResponse)
async def analyze_video(
    req: AnalyzeRequest,
    db: AsyncSession = Depends(get_db),
):
    """提交视频分析任务（通过 URL）"""
    if not req.video_url:
        raise HTTPException(status_code=400, detail="请提供 video_url")

    # 验证所有 face_id 存在
    parsed_face_ids = [str(face_id) for face_id in req.face_ids]
    result = await db.execute(select(Face.id).where(Face.id.in_(parsed_face_ids)))
    found_ids = {row[0] for row in result.fetchall()}
    missing = set(parsed_face_ids) - found_ids
    if missing:
        raise HTTPException(status_code=400, detail=f"以下人脸 ID 不存在: {missing}")

    task = Task(
        id=str(uuid.uuid4()),
        status="pending",
        video_path=req.video_url,
        video_name=req.video_url.split("/")[-1] if req.video_url else None,
        face_ids=parsed_face_ids,
        options=req.options or {},
    )
    db.add(task)
    await db.flush()
    await db.refresh(task)

    # 后台启动视频分析，不阻塞 API 响应
    await _start_background_process(task.id)

    return TaskCreateResponse(
        data={
            "task_id": task.id,
            "status": task.status,
            "video_name": task.video_name,
        }
    )


@router.post("/upload", response_model=TaskCreateResponse)
async def upload_video(
    file: UploadFile = File(..., description="视频文件"),
    face_ids: str = Query(..., description="逗号分隔的人脸 ID 列表"),
    options: Optional[str] = Query(None, description="JSON 格式的分析选项"),
    db: AsyncSession = Depends(get_db),
):
    """上传视频文件并提交分析任务"""
    import json

    # 解析 face_ids
    try:
        parsed_face_ids = [uuid.UUID(fid.strip()) for fid in face_ids.split(",")]
    except ValueError:
        raise HTTPException(status_code=400, detail="face_ids 格式无效，需为逗号分隔的 UUID")

    if not parsed_face_ids:
        raise HTTPException(status_code=400, detail="至少需要一个人脸 ID")

    parsed_face_id_strings = [str(face_id) for face_id in parsed_face_ids]

    # 解析 options
    parsed_options = {}
    if options:
        try:
            parsed_options = json.loads(options)
        except json.JSONDecodeError:
            raise HTTPException(status_code=400, detail="options 不是有效的 JSON")

    # 验证 face_id 存在
    result = await db.execute(select(Face.id).where(Face.id.in_(parsed_face_id_strings)))
    found_ids = {row[0] for row in result.fetchall()}
    missing = set(parsed_face_id_strings) - found_ids
    if missing:
        raise HTTPException(status_code=400, detail=f"以下人脸 ID 不存在: {missing}")

    # 保存上传文件到临时位置
    video_id = str(uuid.uuid4())
    upload_dir = os.path.join(settings.UPLOAD_DIR, "videos")
    os.makedirs(upload_dir, exist_ok=True)

    ext = get_file_extension(file.filename or ".mp4")
    temp_path = os.path.join(upload_dir, f"temp_{video_id}{ext}")

    # 先写入临时文件
    async with aiofiles.open(temp_path, "wb") as f:
        while chunk := await file.read(1024 * 1024):  # 1MB chunks
            await f.write(chunk)

    # 计算视频哈希值
    file_hash = calculate_file_hash(temp_path, algorithm="sha256")

    # 检查是否已存在相同哈希的视频（重复上传）
    existing = await db.execute(
        select(Task).where(Task.video_hash == file_hash)
    )
    existing_task = existing.scalar_one_or_none()

    if existing_task:
        # 删除临时文件，复用现有视频
        if os.path.exists(temp_path):
            os.remove(temp_path)
        logger.info(f"检测到重复视频，哈希={file_hash[:16]}...，复用现有记录: {existing_task.id}")

        # 创建新任务，但复用现有视频路径
        task = Task(
            id=video_id,
            status="pending",
            video_path=existing_task.video_path,
            video_name=file.filename,
            video_hash=file_hash,
            face_ids=parsed_face_id_strings,
            options=parsed_options,
        )
        db.add(task)
        await db.flush()
        await db.refresh(task)

        # 后台启动视频分析
        await _start_background_process(task.id)

        return TaskCreateResponse(
            data={
                "task_id": task.id,
                "status": task.status,
                "video_name": task.video_name,
                "reused": True,
            },
            message="视频已存在，复用现有文件",
        )

    # 新视频：移动到正式路径（使用哈希作为文件名的一部分避免重复）
    # 保留原始扩展名，但用哈希值作为主文件名
    final_path = os.path.join(upload_dir, f"{file_hash[:16]}{ext}")

    # 如果同名文件已存在（哈希碰撞极低），删除临时文件
    if os.path.exists(final_path):
        if os.path.exists(temp_path):
            os.remove(temp_path)
    else:
        # 移动临时文件到正式路径
        os.rename(temp_path, final_path)

    # 创建任务
    task = Task(
        id=video_id,
        status="pending",
        video_path=final_path,
        video_name=file.filename,
        video_hash=file_hash,
        face_ids=parsed_face_id_strings,
        options=parsed_options,
    )
    db.add(task)
    await db.flush()
    await db.refresh(task)

    # 后台启动视频分析，不阻塞 API 响应
    await _start_background_process(task.id)

    return TaskCreateResponse(
        data={
            "task_id": task.id,
            "status": task.status,
            "video_name": task.video_name,
            "reused": False,
        },
        message="视频上传成功",
    )