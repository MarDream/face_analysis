"""
应用配置管理
使用 pydantic-settings 从环境变量加载配置
"""
from pathlib import Path

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """应用配置"""

    # 应用基本配置
    APP_NAME: str = "视频人脸追踪系统"
    APP_VERSION: str = "1.0.0"
    DEBUG: bool = True

    # 服务器配置
    HOST: str = "0.0.0.0"
    PORT: int = 8000

    # PostgreSQL 配置
    POSTGRES_DB: str = "postgres"
    POSTGRES_USER: str = "postgres"
    POSTGRES_PASSWORD: str = "postgres"
    POSTGRES_HOST: str = "localhost"
    POSTGRES_PORT: int = 5432

    # 数据库配置（宿主机 PostgreSQL）
    DATABASE_URL: str | None = None

    # Redis 配置
    REDIS_PASSWORD: str = ""
    REDIS_HOST: str = "localhost"
    REDIS_PORT: int = 6379
    REDIS_URL: str | None = None

    # 文件存储配置
    UPLOAD_DIR: str = "./uploads"
    MAX_FILE_SIZE: int = 100 * 1024 * 1024  # 100MB

    # 人脸识别配置
    FACE_DETECTION_MODEL: str = "buffalo_l"   # buffalo_l (检测+识别一体包)
    FACE_RECOGNITION_MODEL: str = "buffalo_l"  # buffalo_l (检测+识别一体包)
    INSIGHTFACE_MODELS_ROOT: str = "E:/Project/Vue_demo/face_analysis"  # 父目录（内部拼接 models/buffalo_l）
    FACE_SIMILARITY_THRESHOLD: float = 0.45  # 相似度阈值（优化后降低，减少漏检）
    FACE_DEVICE_ID: int = -1  # GPU 设备 ID，-1=CPU，0=第一张显卡，1=第二张显卡...

    # 视频处理配置
    DEFAULT_SAMPLE_RATE: int = 2              # 多人脸任务默认采样帧率
    SINGLE_FACE_SAMPLE_RATE: int = 2          # 单人脸任务默认采样帧率
    SINGLE_FACE_TRACKING_SAMPLE_RATE: int = 6  # 单人脸锁定目标后的高频采样帧率
    VIDEO_DETECTION_SIZE: int = 640           # 视频分析专用检测输入尺寸（优化后提升，捕获远景）
    ROI_EXPAND_RATIO: float = 0.35            # 局部 ROI 检测时的扩展比例
    TARGET_TRACK_ROI_EXPAND_RATIO: float = 0.85  # 目标短时丢失时的 ROI 扩展比例
    TARGET_TRACK_FEATURE_EXPAND_RATIO: float = 0.6  # 轨迹特征点提取区域扩展比例
    TARGET_TRACK_HOLD_DURATION: float = 0.8   # 检测缺失后短时保持“仍在场”的时长
    TARGET_TRACK_MAX_LOST_DURATION: float = 1.8  # 最近确认目标后的最长连续跟踪时长
    TARGET_TRACK_MIN_POINTS: int = 6          # 光流跟踪最少特征点数量
    TARGET_TRACK_MAX_CENTER_SHIFT: float = 1.35  # 与上一目标框中心最大位移比例
    SINGLE_FACE_REENTRY_BURST_INTERVAL: float = 2.5  # 单目标重入探测周期（秒）
    SINGLE_FACE_REENTRY_BURST_DURATION: float = 0.8  # 单目标重入探测持续时间（秒）
    SINGLE_FACE_SEGMENT_MERGE_GAP: float = 0.9  # 单目标结果段合并间隔（秒）
    MIN_SEGMENT_DURATION: float = 0.3         # 最小段持续时间(秒)（优化后降低，捕获短片段）
    VOTE_WINDOW_SIZE: int = 5                 # 多帧投票窗口大小
    VOTE_WINDOW_DURATION: float = 1.2         # 多帧投票时间窗口（秒）
    VOTE_THRESHOLD: float = 0.5               # 投票阈值（优化后降低，放宽通过条件）
    MAX_GAP_DURATION: float = 0.5             # 最大允许间隔(秒)（优化后放宽）
    CONFIRM_THRESHOLD: int = 2                # 连续帧确认阈值（优化后降低，减少漏检）
    CONFIRM_MIN_DURATION: float = 0.45        # 连续确认最短持续时间（秒）
    MIN_QUALITY_SCORE: float = 0.35           # 最低图像质量分数（优化后降低，减少误过滤）

    # CORS 配置
    CORS_ORIGINS: list = ["http://localhost:5173", "http://localhost:3000"]

    # JWT 认证配置
    JWT_SECRET: str = "change-me-in-production-use-strong-secret"
    JWT_ALGORITHM: str = "HS256"
    JWT_EXPIRATION_MINUTES: int = 60
    ENABLE_AUTH: bool = False  # 总开关，生产环境应开启

    @model_validator(mode="after")
    def assemble_urls(self) -> "Settings":
        """兼容直接传入 URL 或使用拆分的连接配置。"""
        if not self.DATABASE_URL:
            self.DATABASE_URL = (
                f"postgresql+asyncpg://{self.POSTGRES_USER}:{self.POSTGRES_PASSWORD}"
                f"@{self.POSTGRES_HOST}:{self.POSTGRES_PORT}/{self.POSTGRES_DB}"
            )

        if not self.REDIS_URL:
            auth_part = f":{self.REDIS_PASSWORD}@" if self.REDIS_PASSWORD else ""
            self.REDIS_URL = f"redis://{auth_part}{self.REDIS_HOST}:{self.REDIS_PORT}/0"

        return self

    model_config = SettingsConfigDict(
        env_file=str(Path(__file__).resolve().parents[2] / ".env"),
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )


# 创建全局配置实例
settings = Settings()
