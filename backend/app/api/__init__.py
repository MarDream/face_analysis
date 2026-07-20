"""
API 路由包
汇总导出路由
"""
from fastapi import APIRouter
from app.api.face import router as face_router
from app.api.video import router as video_router
from app.api.task import router as task_router
from app.api.auth import router as auth_router
from app.api.ws import ws_router

api_router = APIRouter()
api_router.include_router(auth_router)
api_router.include_router(face_router)
api_router.include_router(video_router)
api_router.include_router(task_router)
api_router.include_router(ws_router)

__all__ = [
    "api_router",
    "face_router",
    "video_router",
    "task_router",
    "auth_router",
    "ws_router",
]
