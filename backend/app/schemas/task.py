"""
任务相关 Pydantic 模式
"""
from pydantic import BaseModel, Field
from typing import Optional, List, Dict, Any
from datetime import datetime
from uuid import UUID


class VideoAnalyzeRequest(BaseModel):
    """视频分析请求"""
    video_url: Optional[str] = Field(None, description="视频 URL")
    face_ids: List[UUID] = Field(..., min_length=1, description="待识别的人脸 ID 列表")
    options: Optional[Dict[str, Any]] = Field(default_factory=dict, description="分析选项")


class TaskStatusResponse(BaseModel):
    """任务状态响应"""
    id: UUID
    status: str
    progress: float
    video_name: Optional[str]
    video_size_bytes: Optional[int] = None
    face_ids: List[UUID] = Field(default_factory=list)
    face_names: List[str] = Field(default_factory=list)  # 人脸姓名列表
    created_at: datetime
    updated_at: datetime
    started_at: Optional[datetime]
    completed_at: Optional[datetime]
    error_message: Optional[str]
    # 新增：计算字段
    duration_seconds: Optional[float] = None  # 分析时长（秒）
    # 统计字段（从 results 汇总）
    total_present_time: Optional[float] = None  # 总出现时长（秒）
    presence_rate: Optional[float] = None       # 出现率（%）
    is_appeared: bool = False                  # 是否出现

    class Config:
        from_attributes = True


class TaskStatusAPIResponse(BaseModel):
    """任务状态 API 响应"""
    code: int = 0
    message: str = "success"
    data: TaskStatusResponse


class TaskListResponse(BaseModel):
    """任务列表响应"""
    code: int = 0
    message: str = "success"
    data: List[TaskStatusResponse]


class TaskCreateResponse(BaseModel):
    """任务创建响应"""
    code: int = 0
    message: str = "success"
    data: Dict[str, Any]


class SimpleAPIResponse(BaseModel):
    """通用简单响应"""
    code: int = 0
    message: str = "success"
    data: Optional[Dict[str, Any] | List[Any] | str | bool] = None
