"""
认证 API 路由
prefix=/api/v1/auth
"""
import logging
import secrets
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm

from app.config import settings
from app.core.auth import (
    create_access_token,
    get_current_user,
    Token,
)
from app.schemas.common import APIResponse, success_response

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/auth", tags=["认证"])


@router.get("/config", response_model=APIResponse[dict])
async def auth_config():
    """返回认证是否启用的配置，供前端决定是否展示登录页。"""
    return success_response({"enabled": bool(settings.ENABLE_AUTH)})


@router.post("/login", response_model=APIResponse[Token])
async def login(form_data: OAuth2PasswordRequestForm = Depends()):
    """
    用户名密码登录，返回 JWT。

    使用 OAuth2 password 流程，前端可通过 axios 以 form-urlencoded 提交
    username / password。
    """
    username_ok = secrets.compare_digest(form_data.username, settings.AUTH_USERNAME)
    password_ok = secrets.compare_digest(form_data.password, settings.AUTH_PASSWORD)
    if not (username_ok and password_ok):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="用户名或密码错误",
            headers={"WWW-Authenticate": "Bearer"},
        )

    token, expires_in = create_access_token(
        data={"sub": settings.AUTH_USERNAME, "scopes": ["*"]}
    )
    return success_response(
        Token(access_token=token, token_type="bearer", expires_in=expires_in)
    )


@router.get("/me", response_model=APIResponse[dict])
async def auth_me(current_user: dict = Depends(get_current_user)):
    """返回当前登录用户信息。"""
    return success_response(
        {
            "sub": current_user.get("sub"),
            "scopes": current_user.get("scopes", []),
        }
    )
