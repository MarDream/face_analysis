"""
JWT 认证模块
"""
import os
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from jose import JWTError, jwt
from passlib.context import CryptContext
from pydantic import BaseModel

from app.config import settings

# OAuth2 方案
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/business/auth/token", auto_error=False)

# 密码哈希
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


class TokenData(BaseModel):
    """Token 数据"""
    sub: str  # subject: 用户标识
    exp: datetime  # 过期时间
    scopes: list[str] = []  # 权限范围


class Token(BaseModel):
    """Token 响应"""
    access_token: str
    token_type: str = "bearer"
    expires_in: int  # 有效期（秒）


class TokenPayload(BaseModel):
    """Token 载荷"""
    sub: str
    exp: int


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """验证密码"""
    return pwd_context.verify(plain_password, hashed_password)


def get_password_hash(password: str) -> str:
    """生成密码哈希"""
    return pwd_context.hash(password)


def create_access_token(
    data: dict,
    expires_delta: Optional[timedelta] = None
) -> tuple[str, int]:
    """
    创建访问令牌

    Returns:
        tuple[str, int]: (token字符串, 过期秒数)
    """
    to_encode = data.copy()
    expire_minutes = settings.JWT_EXPIRATION_MINUTES

    if expires_delta:
        expire_seconds = int(expires_delta.total_seconds())
        expire_minutes = expire_seconds // 60
    else:
        expire_seconds = expire_minutes * 60

    expire = datetime.now(timezone.utc) + timedelta(minutes=expire_minutes)
    to_encode.update({
        "exp": expire,
        "iat": datetime.now(timezone.utc),
    })

    encoded_jwt = jwt.encode(
        to_encode,
        settings.JWT_SECRET,
        algorithm=settings.JWT_ALGORITHM
    )
    return encoded_jwt, expire_seconds


def verify_token(token: str) -> dict:
    """
    验证 Token

    Returns:
        dict: 解码后的 payload

    Raises:
        HTTPException: Token 无效或已过期
    """
    try:
        payload = jwt.decode(
            token,
            settings.JWT_SECRET,
            algorithms=[settings.JWT_ALGORITHM]
        )
        return payload
    except JWTError as e:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token 无效或已过期",
            headers={"WWW-Authenticate": "Bearer"},
        )


async def get_current_user(
    token: str = Depends(oauth2_scheme)
) -> dict:
    """
    获取当前用户（依赖函数）

    用于需要认证的路由
    """
    if not settings.ENABLE_AUTH:
        # 认证关闭时返回匿名用户
        return {"sub": "anonymous", "scopes": ["*"]}

    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="缺少认证令牌",
            headers={"WWW-Authenticate": "Bearer"},
        )

    payload = verify_token(token)

    # 检查是否过期
    exp = payload.get("exp")
    if exp and datetime.fromtimestamp(exp, tz=timezone.utc) < datetime.now(timezone.utc):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token 已过期",
            headers={"WWW-Authenticate": "Bearer"},
        )

    return payload


async def get_current_active_user(
    current_user: dict = Depends(get_current_user)
) -> dict:
    """获取当前活跃用户"""
    return current_user