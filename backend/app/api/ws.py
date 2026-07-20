"""
WebSocket 进度推送路由
路径：/ws/tasks/{task_id}

认证：若 ENABLE_AUTH=true，须携带 ?token=<JWT>。
数据来源：优先订阅 Redis 频道（task:{task_id}:progress），
          Redis 不可用时回退为数据库轮询。
"""
import asyncio
import json
import logging

from fastapi import APIRouter, WebSocket, WebSocketDisconnect, Query

from app.config import settings
from app.core.auth import verify_token
from app.core.redis_client import get_redis
from app.database import async_session_factory
from app.models.task import Task
from sqlalchemy import select

logger = logging.getLogger(__name__)

ws_router = APIRouter()


async def _load_snapshot(task_id: str):
    """从数据库读取任务进度快照。"""
    try:
        async with async_session_factory() as db:
            res = await db.execute(select(Task).where(Task.id == task_id))
            task = res.scalars().first()
            if task is None:
                return None
            return {
                "task_id": task.id,
                "status": task.status,
                "progress": task.progress,
                "stages": task.stages,
                "video_name": task.video_name,
            }
    except Exception as e:  # noqa: BLE001
        logger.debug("load snapshot failed: %s", e)
        return None


@ws_router.websocket("/ws/tasks/{task_id}")
async def task_progress_ws(
    websocket: WebSocket,
    task_id: str,
    token: str = Query(default=None),
):
    # === 认证 ===
    if settings.ENABLE_AUTH:
        authed = False
        if token:
            try:
                verify_token(token)
                authed = True
            except Exception:  # noqa: BLE001
                authed = False
        if not authed:
            await websocket.close(code=4401)
            return

    await websocket.accept()

    # === 初始快照 ===
    snapshot = await _load_snapshot(task_id)
    if snapshot is not None:
        await websocket.send_json(snapshot)
    else:
        await websocket.send_json({"task_id": task_id, "status": "not_found"})

    redis = await get_redis()

    try:
        if redis is not None:
            # ---- Redis 订阅模式 ----
            pubsub = redis.pubsub()
            await pubsub.subscribe(f"task:{task_id}:progress")
            async for message in pubsub.listen():
                if message.get("type") != "message":
                    continue
                data = message.get("data")
                try:
                    await websocket.send_text(data)
                    payload = json.loads(data)
                    if payload.get("status") in ("completed", "failed", "cancelled"):
                        break
                except WebSocketDisconnect:
                    break
                except Exception:  # noqa: BLE001
                    break
        else:
            # ---- 数据库轮询兜底 ----
            while True:
                await asyncio.sleep(1.5)
                snap = await _load_snapshot(task_id)
                if snap is not None:
                    await websocket.send_json(snap)
                if snap and snap.get("status") in ("completed", "failed", "cancelled"):
                    break
    except WebSocketDisconnect:
        pass
    except Exception as e:  # noqa: BLE001
        logger.debug("ws error: %s", e)
    finally:
        try:
            await websocket.close()
        except Exception:  # noqa: BLE001
            pass
