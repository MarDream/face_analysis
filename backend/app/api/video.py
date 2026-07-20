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
from app.core.auth import get_current_user
from app.utils.file_hash import calculate_file_hash, get_file_extension

logger = logging.getLogger(__name__)

# 线程池，用于运行包含同步 CV2 操作的 process_video
_executor = ThreadPoolExecutor(max_workers=settings.MAX_WORKERS if hasattr(settings, "MAX_WORKERS") else 2)

router = APIRouter(
    prefix="/api/v1/video",
    tags=["视频分析"],
    dependencies=[Depends(get_current_user)],
)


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


def _normalize_storage_object_name(video_path: str, bucket: str | None = None) -> str:
    """把 DB 中保存的路径归一为存储对象名。"""
    if video_path.startswith("minio://"):
        video_path = video_path[len("minio://"):]
    if bucket and video_path.startswith(f"{bucket}/"):
        return video_path[len(bucket) + 1:]
    return video_path


async def _stored_video_available(video_path: str | None) -> bool:
    """检查历史任务的视频文件是否仍可用于复用。"""
    if not video_path:
        return False
    if os.path.exists(video_path):
        return True

    try:
        from app.services.storage_service import get_storage
        storage = get_storage()
        object_name = _normalize_storage_object_name(
            video_path, getattr(storage, "bucket", None)
        )
        return await asyncio.wait_for(
            asyncio.to_thread(storage.exists, object_name),
            timeout=3.0,
        )
    except Exception as e:
        logger.warning(f"历史视频路径不可复用: path={video_path}, reason={e}")
        return False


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
    # 尝试读取本地文件元信息（URL 路径无法读取时由 backfill 兜底）
    try:
        if os.path.isfile(task.video_path):
            from app.api.task import get_video_info
            info = get_video_info(task.video_path)
            if info:
                task.video_size_bytes = os.path.getsize(task.video_path)
                task.video_duration = info.get("duration")
                task.video_resolution = info.get("resolution")
                await db.flush()
    except Exception as e:
        logger.debug(f"读取视频元信息失败（不影响任务创建）: {e}")
    await db.refresh(task)
    await db.commit()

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

    video_id = str(uuid.uuid4())

    # 读取文件内容到内存
    file_data = await file.read()

    # 计算视频哈希值（用于去重检测）
    import tempfile
    with tempfile.NamedTemporaryFile(delete=False, suffix=get_file_extension(file.filename or ".mp4")) as tmp:
        tmp.write(file_data)
        temp_path = tmp.name
    file_hash = calculate_file_hash(temp_path, algorithm="sha256")
    os.unlink(temp_path)

    # 检查是否已存在相同哈希的视频（重复上传）- 只取最新的一条记录
    existing = await db.execute(
        select(Task).where(Task.video_hash == file_hash).order_by(Task.created_at.desc()).limit(1)
    )
    existing_task = existing.scalar_one_or_none()

    if existing_task and await _stored_video_available(existing_task.video_path):
        logger.info(f"检测到重复视频，哈希={file_hash[:16]}...，复用现有记录: {existing_task.id}")

        # 创建新任务，但复用现有视频路径
        task = Task(
            id=video_id,
            status="pending",
            video_path=existing_task.video_path,
            video_name=file.filename,
            video_size_bytes=existing_task.video_size_bytes,
            video_duration=existing_task.video_duration,
            video_resolution=existing_task.video_resolution,
            video_hash=file_hash,
            face_ids=parsed_face_id_strings,
            options=parsed_options,
        )
        db.add(task)
        await db.flush()
        await db.refresh(task)
        await db.commit()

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
    elif existing_task:
        logger.warning(
            "检测到重复视频但原文件不可用，改为重新上传: "
            f"existing_task_id={existing_task.id}, path={existing_task.video_path}"
        )

    # 新视频：通过存储服务上传
    from app.services.storage_service import upload_file

    storage_path, access_url = await upload_file(
        file_data=file_data,
        filename=file.filename or "video.mp4",
        subdir="videos",
    )

    # 创建任务
    task = Task(
        id=video_id,
        status="pending",
        video_path=storage_path,  # 存储路径（本地路径或 MinIO 对象名）
        video_name=file.filename,
        video_hash=file_hash,
        face_ids=parsed_face_id_strings,
        options=parsed_options,
    )
    db.add(task)
    await db.flush()
    # 上传后立即读取本地文件的元信息（仅本地模式有效；MinIO 模式由 backfill 兜底）
    try:
        if os.path.isfile(storage_path):
            task.video_size_bytes = os.path.getsize(storage_path)
            from app.api.task import get_video_info
            info = get_video_info(storage_path)
            if info:
                task.video_duration = info.get("duration")
                task.video_resolution = info.get("resolution")
            await db.flush()
    except Exception as e:
        logger.debug(f"读取上传视频元信息失败（不影响任务创建）: {e}")
    await db.refresh(task)
    await db.commit()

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
