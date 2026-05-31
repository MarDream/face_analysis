"""
结果相关 Pydantic 模式
"""
from pydantic import BaseModel, Field
from typing import List, Dict, Any, Optional
from datetime import datetime
from uuid import UUID


class TimeSegment(BaseModel):
    """时间段"""
    start: float = Field(..., description="开始时间(秒)")
    end: float = Field(..., description="结束时间(秒)")


class FaceResult(BaseModel):
    """单个人脸的分析结果"""
    face_id: UUID
    name: str
    exists: bool
    image_url: Optional[str] = None  # 人脸缩略图 URL
    present_segments: List[TimeSegment]
    absent_segments: List[TimeSegment]
    total_present_time: float = Field(..., description="总出现时长(秒)")
    total_absent_time: float = Field(..., description="总缺席时长(秒)")
    presence_rate: float = Field(..., description="出现率(%)")
    occurrence_count: int = Field(..., description="出现次数（独立段数）")
    first_seen: Optional[float] = Field(None, description="首次出现时间(秒)")
    last_seen: Optional[float] = Field(None, description="最后出现时间(秒)")


class VideoInfo(BaseModel):
    """视频信息"""
    duration: float = Field(..., description="视频时长(秒)")
    resolution: str = Field(..., description="分辨率")
    fps: float = Field(..., description="帧率")


class TaskResultData(BaseModel):
    """任务结果数据"""
    task_id: UUID
    status: str
    video_info: Optional[VideoInfo]
    results: List[FaceResult]
    created_at: datetime
    completed_at: Optional[datetime]
    video_url: Optional[str] = None
    error_message: Optional[str] = None


class TaskResultResponse(BaseModel):
    """任务结果响应"""
    code: int = 0
    message: str = "success"
    data: TaskResultData
