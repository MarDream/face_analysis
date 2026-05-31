"""
人脸 API 路由
prefix=/api/v1/face
"""
import base64
import logging
import uuid
import os

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from app.database import get_db
from app.models.face import Face
from app.schemas.face import (
    FaceRegisterRequest,
    FaceRegisterResponse,
    FaceListResponse,
    FaceDetailResponse,
    FaceResponse,
)
from app.config import settings
from app.utils.file_hash import calculate_bytes_hash

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/face", tags=["人脸管理"])


def _normalize_base64_image(image: str) -> str:
    """兼容 data URL 和纯 Base64 两种图片输入格式。"""
    if "," in image:
        return image.split(",", 1)[1]
    return image


@router.post("/register", response_model=FaceRegisterResponse)
async def register_face(
    req: FaceRegisterRequest,
    db: AsyncSession = Depends(get_db),
):
    """注册人脸：接收 name、base64 图片和 metadata，保存图片并提取特征"""
    from app.services.face_service import register_face as service_register_face

    # 解码图片
    normalized_image = _normalize_base64_image(req.image)
    try:
        image_bytes = base64.b64decode(normalized_image)
    except Exception:
        raise HTTPException(status_code=400, detail="无效的 Base64 图片数据")

    # 计算图片哈希值，用于去重
    file_hash = calculate_bytes_hash(image_bytes, algorithm="sha256")

    # 检查是否已存在相同哈希的人脸（重复上传）
    existing = await db.execute(
        select(Face).where(Face.file_hash == file_hash)
    )
    existing_face = existing.scalar_one_or_none()

    if existing_face:
        # 返回现有记录，提示用户（不重复创建）
        logger.info(f"检测到重复人脸图片，哈希={file_hash[:16]}...，复用现有记录: {existing_face.id}")
        return FaceRegisterResponse(
            data=FaceResponse(
                id=existing_face.id,
                name=existing_face.name,
                metadata=existing_face.get_metadata() or {},
                created_at=existing_face.created_at,
            ),
            message="图片已存在，复用现有记录",
            replaced=False,
        )

    # 生成新人脸 ID
    face_id = str(uuid.uuid4())
    upload_dir = os.path.join(settings.UPLOAD_DIR, "faces")
    os.makedirs(upload_dir, exist_ok=True)
    image_path = os.path.join(upload_dir, f"{face_id}.jpg")

    with open(image_path, "wb") as f:
        f.write(image_bytes)

    # 调用 service 层进行特征提取和人脸注册
    try:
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

    return FaceRegisterResponse(
        data=FaceResponse(
            id=face.id,
            name=face.name,
            metadata=face.get_metadata() or {},
            created_at=face.created_at,
        ),
        message="人脸注册成功",
        replaced=False,
    )


@router.get("/list", response_model=FaceListResponse)
async def list_faces(
    db: AsyncSession = Depends(get_db),
):
    """列出所有已注册人脸"""
    result = await db.execute(select(Face).order_by(Face.created_at.desc()))
    faces = result.scalars().all()

    items = [
        FaceResponse(
            id=f.id,
            name=f.name,
            metadata=f.get_metadata() or {},
            created_at=f.created_at,
        )
        for f in faces
    ]
    return FaceListResponse(data=items)


@router.get("/{face_id}", response_model=FaceDetailResponse)
async def get_face(
    face_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
):
    """获取指定人脸详情"""
    result = await db.execute(select(Face).where(Face.id == str(face_id)))
    face = result.scalar_one_or_none()

    if face is None:
        raise HTTPException(status_code=404, detail="人脸不存在")

    return FaceDetailResponse(
        data=FaceResponse(
            id=face.id,
            name=face.name,
            metadata=face.get_metadata() or {},
            created_at=face.created_at,
        )
    )


@router.put("/{face_id}")
async def update_face(
    face_id: uuid.UUID,
    req: dict,
    db: AsyncSession = Depends(get_db),
):
    """更新人脸信息"""
    result = await db.execute(select(Face).where(Face.id == str(face_id)))
    face = result.scalar_one_or_none()

    if face is None:
        raise HTTPException(status_code=404, detail="人脸不存在")

    # 更新姓名
    if "name" in req:
        face.name = req["name"]

    # 更新 metadata
    if "metadata" in req:
        face.extra_data = req["metadata"]

    await db.flush()

    return {"code": 0, "message": "更新成功", "data": None}


@router.delete("/{face_id}")
async def delete_face(
    face_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
):
    """删除指定人脸"""
    result = await db.execute(select(Face).where(Face.id == str(face_id)))
    face = result.scalar_one_or_none()

    if face is None:
        raise HTTPException(status_code=404, detail="人脸不存在")

    # 删除图片文件
    if face.image_path and os.path.exists(face.image_path):
        os.remove(face.image_path)

    await db.delete(face)

    return {"code": 0, "message": "删除成功", "data": None}


@router.get("/image/{filename}")
async def get_face_image(
    filename: str,
    db: AsyncSession = Depends(get_db),
):
    """获取人脸缩略图"""
    # 查找对应的人脸记录
    result = await db.execute(
        select(Face).where(Face.image_path.like(f"%{filename}"))
    )
    face = result.scalar_one_or_none()

    if face is None or not face.image_path or not os.path.exists(face.image_path):
        raise HTTPException(status_code=404, detail="图片不存在")

    from fastapi.responses import FileResponse
    return FileResponse(
        path=face.image_path,
        media_type="image/jpeg",
    )