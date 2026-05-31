"""
通用响应模式 - 统一 API 响应格式
"""
from pydantic import BaseModel, Field
from typing import Optional, Any, List, TypeVar, Generic


T = TypeVar("T")


class APIResponse(BaseModel, Generic[T]):
    """统一成功响应"""
    code: int = 0
    message: str = "success"
    data: Optional[T] = None
    request_id: Optional[str] = None


class ErrorResponse(BaseModel):
    """统一错误响应"""
    code: int = Field(..., description="错误码，非0表示错误")
    message: str = Field(..., description="错误消息")
    detail: Optional[str] = Field(None, description="错误详情（生产环境可关闭）")
    request_id: Optional[str] = Field(None, description="请求追踪ID")


class PaginatedResponse(BaseModel, Generic[T]):
    """分页响应"""
    items: List[T] = Field(default_factory=list, description="数据项列表")
    total: int = Field(0, description="总数")
    page: int = Field(1, description="当前页码")
    page_size: int = Field(20, description="每页大小")


# 通用成功响应快捷函数
def success_response(data: Any = None, message: str = "success", request_id: str = None) -> APIResponse:
    """创建成功响应"""
    return APIResponse(code=0, message=message, data=data, request_id=request_id)


def error_response(code: int, message: str, detail: str = None, request_id: str = None) -> ErrorResponse:
    """创建错误响应"""
    return ErrorResponse(code=code, message=message, detail=detail, request_id=request_id)
