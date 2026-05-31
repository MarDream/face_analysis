"""
时区工具模块
统一处理北京时间（东八区）
"""
from datetime import datetime, timezone, timedelta

# 北京时区 (UTC+8)
BEIJING_TZ = timezone(timedelta(hours=8))


def now_beijing() -> datetime:
    """获取当前北京时间"""
    return datetime.now(BEIJING_TZ)


def utcnow() -> datetime:
    """获取当前 UTC 时间"""
    return datetime.now(timezone.utc)


def to_beijing_time(dt: datetime) -> datetime:
    """
    将任意时区的 datetime 转换为北京时间

    Args:
        dt: 输入的 datetime，如果无时区信息则假定为 UTC

    Returns:
        北京时间的 datetime 对象
    """
    if dt is None:
        return None

    # 如果 datetime 没有时区信息，假定为 UTC
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)

    # 转换为北京时间
    return dt.astimezone(BEIJING_TZ)


def to_naive_beijing_time(dt: datetime) -> datetime:
    """
    将 datetime 转换为无时区的北京时间（仅日期时间部分）

    Args:
        dt: 输入的 datetime

    Returns:
        仅包含日期时间的 datetime（无时区信息）
    """
    if dt is None:
        return None

    beijing_time = to_beijing_time(dt)
    return beijing_time.replace(tzinfo=None)


# 简化的别名
now = now_beijing