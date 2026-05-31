"""
认证接口
POST /api/v1/business/auth/token - 获取访问令牌
"""
import logging
from datetime import timedelta
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from pydantic import BaseModel, Field

from app.config import settings
from app.core.auth import create_access_token, Token

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/business/auth", tags=["认证"])


class TokenRequest(BaseModel):
    """Token 请求（JSON格式）"""
    username: str = Field(..., description="用户名")
    password: str = Field(..., description="密码")
    grant_type: str = Field(default="password", description="授权类型")


class TokenResponse(BaseModel):
    """Token 响应"""
    code: int = 0
    message: str = "success"
    data: Token


# 预配置的用户凭证（生产环境应从数据库或配置中心读取）
# 格式: username -> (password_hash, scopes)
_PRE_CONFIGURED_USERS = {
    "admin": (
        "$2b$12$LQv3c1yqBWVHxkd0LHAkCOYz6TtxMQJqhN8/LewY5GyYuP4xX.L1m",  # password: admin123
        ["*"]
    ),
    "system": (
        "$2b$12$kQ4r/G7.V5t5sLbZ6p9Y5.X5a5R8F5V7K8h9i7v5s6x8y9z0a1b2c",  # password: system123
        ["face:*", "video:*", "task:*", "report:*"]
    ),
    "readonly": (
        "$2b$12$abc123def456GHI789jklMNO012p3q4r5s6t7u8v9w0x1y2z3A4B5C6",  # password: readonly123
        ["face:read", "task:read", "report:read"]
    ),
}


def verify_credentials(username: str, password: str) -> Optional[dict]:
    """
    验证用户凭证

    Returns:
        Optional[dict]: 用户信息，无效返回 None
    """
    if username not in _PRE_CONFIGURED_USERS:
        return None

    from passlib.context import CryptContext
    pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

    stored_hash, scopes = _PRE_CONFIGURED_USERS[username]
    if not pwd_context.verify(password, stored_hash):
        return None

    return {"sub": username, "scopes": scopes}


@router.post("/token", response_model=TokenResponse)
async def get_token(
    form_data: OAuth2PasswordRequestForm = Depends(),
):
    """
    获取访问令牌（OAuth2 密码模式）

    支持两种请求格式：
    1. Form Data (OAuth2 标准): username, password, grant_type
    2. JSON Body: username, password (通过 /token/json 接口)
    """
    user = verify_credentials(form_data.username, form_data.password)

    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="用户名或密码错误",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # 创建 Token
    token, expires_in = create_access_token(
        data={"sub": user["sub"], "scopes": user["scopes"]},
        expires_delta=timedelta(minutes=settings.JWT_EXPIRATION_MINUTES)
    )

    logger.info(f"用户 {user['sub']} 获取了访问令牌")

    return TokenResponse(
        data=Token(
            access_token=token,
            token_type="bearer",
            expires_in=expires_in
        )
    )


@router.post("/token/json", response_model=TokenResponse)
async def get_token_json(
    req: TokenRequest,
):
    """获取访问令牌（JSON 格式）"""
    user = verify_credentials(req.username, req.password)

    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="用户名或密码错误",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # 创建 Token
    token, expires_in = create_access_token(
        data={"sub": user["sub"], "scopes": user["scopes"]},
        expires_delta=timedelta(minutes=settings.JWT_EXPIRATION_MINUTES)
    )

    logger.info(f"用户 {user['sub']} 获取了访问令牌 (JSON)")

    return TokenResponse(
        data=Token(
            access_token=token,
            token_type="bearer",
            expires_in=expires_in
        )
    )