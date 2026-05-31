"""
人脸管理接口
POST /api/v1/business/face/register - 注册人脸
POST /api/v1/business/face/batch-register - 批量注册
GET /api/v1/business/face/list - 列出人脸
GET /api/v1/business/face/{face_id} - 查询人脸
DELETE /api/v1/business/face/{face_id} - 删除人脸
"""
import base64
import logging
import os
import uuid
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func

from app.database import get_db
from app.models.face import Face
from app.config import settings
from app.core.auth import get_current_user
from app.schemas.common import APIResponse, PaginatedResponse
from app.utils.file_hash import calculate_bytes_hash

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/business/face", tags=["人脸管理"])


def _normalize_base64_image(image: str) -> str:
    """兼容 data URL 和纯 Base64 两种图片输入格式"""
    if "," in image:
        return image.split(",", 1)[1]
    return image


class FaceRegisterItem(BaseModel):
    """批量注册单个人脸项"""
    name: str
    image: str
    metadata: Optional[dict] = {}


class FaceRegisterRequest(BaseModel):
    """人脸注册请求"""
    name: str
    image: str
    metadata: Optional[dict] = {}


class BatchFaceRegisterRequest(BaseModel):
    """批量人脸注册请求"""
    faces: list[FaceRegisterItem]
    max_batch_size: int = 50


class FaceInfo(BaseModel):
    """人脸信息"""
    id: str
    name: str
    metadata: dict
    created_at: str


class FaceResponse(BaseModel):
    """人脸响应"""
    id: str
    name: str
    metadata: dict
    created_at: str


# ============ 注册人脸 ============

@router.post("/register", response_model=APIResponse[FaceResponse])
async def register_face(
    req: FaceRegisterRequest,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """注册人脸：接收 name、base64 图片和 metadata"""
    # 解码图片
    normalized_image = _normalize_base64_image(req.image)
    try:
        image_bytes = base64.b64decode(normalized_image)
    except Exception:
        raise HTTPException(status_code=400, detail="无效的 Base64 图片数据")

    # 计算图片哈希值
    file_hash = calculate_bytes_hash(image_bytes, algorithm="sha256")

    # 检查重复
    existing = await db.execute(select(Face).where(Face.file_hash == file_hash))
    existing_face = existing.scalar_one_or_none()

    if existing_face:
        return APIResponse(
            data=FaceResponse(
                id=existing_face.id,
                name=existing_face.name,
                metadata=existing_face.get_metadata() or {},
                created_at=str(existing_face.created_at),
            ),
            message="图片已存在，复用现有记录"
        )

    # 生成 ID 并保存图片
    face_id = str(uuid.uuid4())
    upload_dir = os.path.join(settings.UPLOAD_DIR, "faces")
    os.makedirs(upload_dir, exist_ok=True)
    image_path = os.path.join(upload_dir, f"{face_id}.jpg")

    with open(image_path, "wb") as f:
        f.write(image_bytes)

    # 调用 service
    try:
        from app.services.face_service import register_face as service_register_face
        face = await service_register_face(
            name=req.name,
            image_base64=normalized_image,
            metadata=req.metadata,
            db=db,
            image_path=image_path,
            file_hash=file_hash,
        )
    except ValueError as e:
        if os.path.exists(image_path):
            os.remove(image_path)
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        if os.path.exists(image_path):
            os.remove(image_path)
        logger.error(f"人脸注册失败: {e}")
        raise HTTPException(status_code=500, detail="人脸注册失败，请稍后重试")

    return APIResponse(
        data=FaceResponse(
            id=face.id,
            name=face.name,
            metadata=face.get_metadata() or {},
            created_at=str(face.created_at),
        ),
        message="人脸注册成功"
    )


# ============ 批量注册 ============

@router.post("/batch-register", response_model=APIResponse[list[FaceResponse]])
async def batch_register_faces(
    req: BatchFaceRegisterRequest,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """批量注册人脸"""
    if len(req.faces) > req.max_batch_size:
        raise HTTPException(
            status_code=400,
            detail=f"批量大小超过限制，最大 {req.max_batch_size} 条"
        )

    results = []
    errors = []

    for i, item in enumerate(req.faces):
        try:
            normalized_image = _normalize_base64_image(item.image)
            image_bytes = base64.b64decode(normalized_image)
            file_hash = calculate_bytes_hash(image_bytes, algorithm="sha256")

            # 检查重复
            existing = await db.execute(select(Face).where(Face.file_hash == file_hash))
            existing_face = existing.scalar_one_or_none()

            if existing_face:
                results.append(FaceResponse(
                    id=existing_face.id,
                    name=existing_face.name,
                    metadata=existing_face.get_metadata() or {},
                    created_at=str(existing_face.created_at),
                ))
                continue

            # 保存图片
            face_id = str(uuid.uuid4())
            upload_dir = os.path.join(settings.UPLOAD_DIR, "faces")
            os.makedirs(upload_dir, exist_ok=True)
            image_path = os.path.join(upload_dir, f"{face_id}.jpg")

            with open(image_path, "wb") as f:
                f.write(image_bytes)

            # 调用 service
            from app.services.face_service import register_face as service_register_face
            face = await service_register_face(
                name=item.name,
                image_base64=normalized_image,
                metadata=item.metadata,
                db=db,
                image_path=image_path,
                file_hash=file_hash,
            )

            results.append(FaceResponse(
                id=face.id,
                name=face.name,
                metadata=face.get_metadata() or {},
                created_at=str(face.created_at),
            ))

        except ValueError as e:
            errors.append({"index": i, "name": item.name, "error": str(e)})
        except Exception as e:
            errors.append({"index": i, "name": item.name, "error": "处理失败"})
            logger.error(f"批量注册第 {i} 条失败: {e}")

    message = f"成功 {len(results)} 条"
    if errors:
        message += f"，失败 {len(errors)} 条"

    return APIResponse(data=results, message=message)


# ============ 人脸列表（分页）============

@router.get("/list", response_model=APIResponse[PaginatedResponse[FaceResponse]])
async def list_faces(
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
    page: int = Query(1, ge=1, description="页码"),
    page_size: int = Query(20, ge=1, le=100, description="每页数量"),
):
    """列出已注册人脸（分页）"""
    # 查询总数
    count_result = await db.execute(select(func.count(Face.id)))
    total = count_result.scalar()

    # 查询分页数据
    offset = (page - 1) * page_size
    result = await db.execute(
        select(Face)
        .order_by(Face.created_at.desc())
        .offset(offset)
        .limit(page_size)
    )
    faces = result.scalars().all()

    items = [
        FaceResponse(
            id=f.id,
            name=f.name,
            metadata=f.get_metadata() or {},
            created_at=str(f.created_at),
        )
        for f in faces
    ]

    return APIResponse(
        data=PaginatedResponse(
            items=items,
            total=total,
            page=page,
            page_size=page_size,
        )
    )


# ============ 查询人脸 ============

@router.get("/{face_id}", response_model=APIResponse[FaceResponse])
async def get_face(
    face_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """获取指定人脸详情"""
    result = await db.execute(select(Face).where(Face.id == face_id))
    face = result.scalar_one_or_none()

    if face is None:
        raise HTTPException(status_code=404, detail="人脸不存在")

    return APIResponse(
        data=FaceResponse(
            id=face.id,
            name=face.name,
            metadata=face.get_metadata() or {},
            created_at=str(face.created_at),
        )
    )


# ============ 删除人脸 ============

@router.delete("/{face_id}", response_model=APIResponse)
async def delete_face(
    face_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """删除指定人脸"""
    result = await db.execute(select(Face).where(Face.id == face_id))
    face = result.scalar_one_or_none()

    if face is None:
        raise HTTPException(status_code=404, detail="人脸不存在")

    # 删除图片文件
    if face.image_path and os.path.exists(face.image_path):
        os.remove(face.image_path)

    await db.delete(face)
    await db.flush()

    return APIResponse(message="删除成功")
