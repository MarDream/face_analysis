"""
FastAPI 应用入口
"""
import os
import sys
import uuid
import asyncio
import logging
from contextlib import asynccontextmanager

# === 必须在 import 任何可能加载 onnxruntime / torch / insightface 的模块之前 ===
# 把 onnxruntime-gpu 所需的 nvidia DLL 目录注册到进程 DLL 搜索路径，
# 否则 onnxruntime_providers_cuda.dll 加载时会因找不到 cufft64_11.dll 等依赖而
# 静默回退到 CPU（错误 126 = ERROR_MOD_NOT_FOUND）。
_NV_BIN_DIRS = (
    "cuda_runtime/bin",
    "cudnn/bin",
    "cublas/bin",
    "cuda_nvrtc/bin",
    "cufft/bin",
    "nvjitlink/bin",
)
try:
    _NV_BASE = os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "..", "venv", "Lib", "site-packages", "nvidia"
    )
    _NV_BASE = os.path.normpath(_NV_BASE)
    for _sub in _NV_BIN_DIRS:
        _p = os.path.join(_NV_BASE, _sub)
        if os.path.isdir(_p):
            if hasattr(os, "add_dll_directory"):
                os.add_dll_directory(_p)
            os.environ["PATH"] = _p + os.pathsep + os.environ.get("PATH", "")
except Exception:  # noqa: BLE001
    # 找不到 venv 也不要阻断启动（生产环境可能用系统级 CUDA）
    pass

from fastapi import FastAPI, Request, HTTPException, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.database import init_db, close_db, async_session_factory
from app.models.result import Result
from app.models.task import Task
from app.api import api_router
from sqlalchemy import select
from app.services.task_state_service import repair_completed_task_state

from app.schemas.common import ErrorResponse


logger = logging.getLogger(__name__)


async def preload_face_models() -> None:
    """后台预加载模型，避免阻塞 API 启动监听。"""
    def _load_models() -> None:
        logger.info("Preloading face recognition models...")
        from app.core.detector import FaceDetector
        from app.core.extractor import FaceExtractor
        _ = FaceDetector()
        _ = FaceExtractor()
        logger.info("Face recognition models loaded successfully")

    try:
        await asyncio.to_thread(_load_models)
    except Exception as e:
        logger.error(f"Failed to preload models: {e}", exc_info=True)


async def run_startup_maintenance() -> None:
    """后台执行非阻塞启动维护任务。"""
    try:
        await backfill_missing_video_sizes()
        await backfill_empty_stages()
        await backfill_video_metadata()
        await preload_face_models()
    except asyncio.CancelledError:
        raise
    except Exception as e:
        logger.warning(f"startup maintenance skipped: {e}", exc_info=True)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """应用生命周期管理"""
    # --- 启动 ---
    # 初始化数据库
    await init_db()
    # 创建上传目录
    os.makedirs(os.path.join(settings.UPLOAD_DIR, "faces"), exist_ok=True)
    os.makedirs(os.path.join(settings.UPLOAD_DIR, "videos"), exist_ok=True)
    await recover_pending_tasks()
    maintenance_task = asyncio.create_task(run_startup_maintenance())
    app.state.startup_maintenance_task = maintenance_task

    try:
        yield
    finally:
        maintenance_task.cancel()
        try:
            await maintenance_task
        except asyncio.CancelledError:
            pass

    # --- 关闭 ---
    await close_db()


async def backfill_missing_video_sizes() -> None:
    """
    回填历史任务的 video_size_bytes 字段。
    """
    from sqlalchemy import select
    from app.models.task import Task

    try:
        async with async_session_factory() as db:
            rows = (
                await db.execute(
                    select(Task.id, Task.video_path).where(Task.video_size_bytes.is_(None))
                )
            ).all()
        if not rows:
            return
        try:
            from app.services.storage_service import get_storage
            storage = get_storage()
        except Exception:
            return

        from app.models.task import Task as TaskModel
        from sqlalchemy import update as sql_update
        async with async_session_factory() as db:
            for task_id, video_path in rows:
                if not video_path:
                    continue
                size = None
                try:
                    if hasattr(storage, "client") and hasattr(storage, "bucket"):
                        bucket = storage.bucket
                        object_name = video_path
                        if "/" in video_path and video_path.startswith(bucket + "/"):
                            object_name = video_path[len(bucket) + 1:]
                        stat = await asyncio.to_thread(storage.client.stat_object, bucket, object_name)
                        size = getattr(stat, "size", None)
                except Exception:
                    pass
                if size is None and os.path.exists(video_path):
                    try:
                        size = await asyncio.to_thread(os.path.getsize, video_path)
                    except OSError:
                        pass
                if size is not None:
                    await db.execute(
                        sql_update(TaskModel).where(TaskModel.id == task_id).values(video_size_bytes=size)
                    )
            await db.commit()
    except Exception as e:
        import logging
        logging.getLogger(__name__).warning(f"backfill video sizes skipped: {e}")


async def backfill_empty_stages() -> None:
    """
    回填历史已完成任务的 stages 字段（之前未记录的）。

    旧任务没有 stages 数据，按"全部 finished"补全一个合理回放，
    这样前端 PipelineTimeline 能展示历史耗时。
    """
    from sqlalchemy import select
    from app.models.task import Task
    from app.services.video_service import STAGE_DEFINITIONS

    try:
        from datetime import datetime
        async with async_session_factory() as db:
            # 已 completed 但 stages 缺数据（None、空列表、或节点没一个 finished）
            rows = (
                await db.execute(
                    select(Task).where(Task.status == "completed")
                )
            ).scalars().all()
            rows = [
                r for r in rows
                if not r.stages
                or not isinstance(r.stages, list)
                or len(r.stages) == 0
                or not any(s.get("status") == "finished" for s in r.stages if isinstance(s, dict))
            ]

            for task in rows:
                # 构造 8 个节点，全部 finished，时间戳用 started_at/completed_at 平均分配
                started = task.started_at or task.created_at
                completed = task.completed_at or task.created_at
                total_duration_ms = int((completed - started).total_seconds() * 1000)
                per_stage_ms = total_duration_ms // max(len(STAGE_DEFINITIONS), 1)
                # 简单均分：每个节点占 1/N 总时长
                stages = []
                cursor = started
                for idx, (name, display_name, order) in enumerate(STAGE_DEFINITIONS):
                    node_start = cursor
                    node_dur = per_stage_ms
                    node_end = datetime.fromtimestamp(node_start.timestamp() + node_dur / 1000)
                    stages.append({
                        "name": name,
                        "display_name": display_name,
                        "status": "finished",
                        "started_at": node_start.isoformat(),
                        "finished_at": node_end.isoformat(),
                        "duration_ms": node_dur,
                        "message": None,
                        "order": order,
                    })
                    cursor = node_end
                task.stages = stages
            if rows:
                await db.commit()
    except Exception as e:
        import logging
        logging.getLogger(__name__).warning(f"backfill empty stages skipped: {e}")


async def recover_pending_tasks() -> None:
    """启动时恢复已创建但后台线程未接手或中断的待分析任务。"""
    from app.api.video import _start_background_process
    from app.services.video_service import _init_stages, _update_stage
    from datetime import datetime

    async with async_session_factory() as db:
        result = await db.execute(
            select(Task).where(Task.status.in_(("pending", "processing", "running")))
        )
        tasks = result.scalars().all()
        task_ids: list[str] = []
        for task in tasks:
            result_rows = (
                await db.execute(select(Result).where(Result.task_id == task.id))
            ).scalars().all()
            repaired = await repair_completed_task_state(task, db, result_rows)
            if not repaired:
                task.status = "pending"
                task.progress = min(task.progress or 0.0, 99.0)
                task.completed_at = None
                # === 阶段状态恢复 ===
                # 若有已 finished 阶段，保留；其他阶段重置为 pending。
                # 整个流水线会从最前面的非 finished 阶段重新开始。
                if task.stages and isinstance(task.stages, list):
                    # 已有 stages：保留 finished，重置 running 为 failed（异常中断）
                    has_unfinished = any(
                        s.get("status") in ("pending", "running")
                        for s in task.stages if isinstance(s, dict)
                    )
                    if has_unfinished:
                        for s in task.stages:
                            if not isinstance(s, dict):
                                continue
                            if s.get("status") == "running":
                                # 异常中断的 running 阶段标记为 failed
                                _update_stage(
                                    task.stages, s["name"],
                                    status="failed",
                                    finished_at=datetime.now(),
                                    message="服务重启时中断",
                                )
                else:
                    # 没有 stages：初始化一份全新的
                    task.stages = _init_stages()
                task_ids.append(task.id)
        await db.commit()

    for task_id in task_ids:
        await _start_background_process(task_id)


async def backfill_video_metadata() -> None:
    """
    回填历史任务的 video_duration / video_resolution 字段。
    支持本地文件和 MinIO 对象（先下载到临时文件再读取）。
    """
    import logging
    import tempfile
    from sqlalchemy import select, update as sql_update
    from app.models.task import Task

    logger = logging.getLogger(__name__)
    try:
        async with async_session_factory() as db:
            rows = (
                await db.execute(
                    select(Task.id, Task.video_path).where(
                        (Task.video_duration.is_(None)) | (Task.video_resolution.is_(None))
                    )
                )
            ).all()
        if not rows:
            logger.info("backfill_video_metadata: 无需回填")
            return
        logger.info(f"backfill_video_metadata: 待回填 {len(rows)} 条")

        from app.api.task import get_video_info, _parse_minio_path
        from app.services.storage_service import get_storage

        storage = None
        try:
            storage = get_storage()
        except Exception as e:
            logger.debug(f"backfill: storage 不可用: {e}")

        filled = 0
        for task_id, video_path in rows:
            if not video_path:
                continue
            tmp_path = None
            try:
                if os.path.isfile(video_path):
                    # 本地文件
                    info = await asyncio.to_thread(get_video_info, video_path)
                else:
                    # 尝试 MinIO 路径
                    minio_info = _parse_minio_path(video_path) if storage else None
                    if minio_info is None:
                        continue
                    bucket, obj = minio_info
                    if not hasattr(storage, "client"):
                        continue
                    with tempfile.NamedTemporaryFile(delete=False, suffix=".mp4") as tmp:
                        tmp_path = tmp.name
                    try:
                        await asyncio.to_thread(storage.client.fget_object, bucket, obj, tmp_path)
                        info = await asyncio.to_thread(get_video_info, tmp_path)
                    finally:
                        if tmp_path and os.path.exists(tmp_path):
                            try:
                                os.unlink(tmp_path)
                            except OSError:
                                pass
            except Exception as e:
                logger.debug(f"backfill video info skipped for {task_id}: {e}")
                continue
            if not info:
                continue
            try:
                async with async_session_factory() as db:
                    await db.execute(
                        sql_update(Task)
                        .where(Task.id == task_id)
                        .values(
                            video_duration=info.get("duration"),
                            video_resolution=info.get("resolution"),
                        )
                    )
                    await db.commit()
                filled += 1
            except Exception as e:
                logger.warning(f"backfill video info persist failed for {task_id}: {e}")
        logger.info(f"backfill_video_metadata: 回填完成 {filled}/{len(rows)} 条")
    except Exception as e:
        logger.warning(f"backfill video metadata skipped: {e}")


app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    lifespan=lifespan,
)

# CORS 配置
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def add_request_id(request: Request, call_next):
    """添加请求追踪 ID"""
    request_id = str(uuid.uuid4())
    request.state.request_id = request_id
    response = await call_next(request)
    response.headers["X-Request-ID"] = request_id
    return response


# 全局异常处理
@app.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException):
    """HTTP 异常处理"""
    request_id = getattr(request.state, "request_id", None)
    return JSONResponse(
        status_code=exc.status_code,
        content=ErrorResponse(
            code=-exc.status_code,
            message=exc.detail,
            request_id=request_id
        ).model_dump()
    )


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    """请求验证异常处理"""
    request_id = getattr(request.state, "request_id", None)
    errors = exc.errors()
    detail = "; ".join([
        f"{'.'.join(str(loc) for loc in e['loc'])}: {e['msg']}"
        for e in errors
    ])
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        content=ErrorResponse(
            code=-422,
            message="参数验证失败",
            detail=detail,
            request_id=request_id
        ).model_dump()
    )


@app.exception_handler(Exception)
async def general_exception_handler(request: Request, exc: Exception):
    """通用异常处理"""
    request_id = getattr(request.state, "request_id", None)
    # 生产环境不应暴露内部错误详情
    detail = str(exc) if settings.DEBUG else "内部服务器错误"
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content=ErrorResponse(
            code=-500,
            message="服务器内部错误",
            detail=detail,
            request_id=request_id
        ).model_dump()
    )


# 注册路由
app.include_router(api_router)


@app.get("/health")
async def health_check():
    """健康检查端点"""
    return {"code": 0, "message": "ok", "data": {"status": "healthy"}}
