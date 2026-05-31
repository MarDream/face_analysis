"""
人脸相关 Pydantic 模式
"""
from pydantic import BaseModel, Field
from typing import Optional, Dict, Any
from datetime import datetime
from uuid import UUID


class FaceRegisterRequest(BaseModel):
    """人脸注册请求"""
    name: str = Field(..., min_length=1, max_length=100, description="姓名")
    image: str = Field(..., description="Base64 编码的图片")
    metadata: Optional[Dict[str, Any]] = Field(default_factory=dict, description="额外元数据")


class FaceResponse(BaseModel):
    """人脸信息响应"""
    id: UUID
    name: str
    metadata: Dict[str, Any]
    created_at: datetime

    class Config:
        from_attributes = True


class FaceListResponse(BaseModel):
    """人脸列表响应"""
    code: int = 0
    message: str = "success"
    data: list[FaceResponse]


class FaceDetailResponse(BaseModel):
    """人脸详情响应"""
    code: int = 0
    message: str = "success"
    data: FaceResponse


class FaceRegisterResponse(BaseModel):
    """人脸注册响应"""
    code: int = 0
    message: str = "success"
    data: FaceResponse
    replaced: bool = False  # 是否替换了现有记录
