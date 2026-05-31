"""
API 路由包
汇总导出路由
"""
from fastapi import APIRouter
from app.api.face import router as face_router
from app.api.video import router as video_router
from app.api.task import router as task_router
from app.api.business.auth import router as business_auth_router
from app.api.business.face import router as business_face_router
from app.api.business.video import router as business_video_router
from app.api.business.task import router as business_task_router
from app.api.business.report import router as business_report_router

api_router = APIRouter()
api_router.include_router(face_router)
api_router.include_router(video_router)
api_router.include_router(task_router)

# 外部业务 API（需认证）
api_router.include_router(business_auth_router)
api_router.include_router(business_face_router)
api_router.include_router(business_video_router)
api_router.include_router(business_task_router)
api_router.include_router(business_report_router)

__all__ = [
    "api_router",
    "face_router",
    "video_router",
    "task_router",
    "business_auth_router",
    "business_face_router",
    "business_video_router",
    "business_task_router",
    "business_report_router",
]
