"""
人脸服务 - 注册、查询、删除人脸
"""
import base64
import logging
import uuid
from typing import Optional

import cv2
import numpy as np
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.face import Face
from app.config import settings

logger = logging.getLogger(__name__)


def _decode_base64_image(image_base64: str) -> np.ndarray:
    """将 Base64 字符串解码为 OpenCV 图像"""
    # 移除可能的 data URL 前缀
    if "," in image_base64:
        image_base64 = image_base64.split(",", 1)[1]

    image_bytes = base64.b64decode(image_base64)
    np_arr = np.frombuffer(image_bytes, dtype=np.uint8)
    image = cv2.imdecode(np_arr, cv2.IMREAD_COLOR)

    if image is None:
        raise ValueError("无法解码图片数据，请检查 Base64 编码是否正确")

    return image


async def register_face(
    name: str,
    image_base64: str,
    metadata: Optional[dict],
    db: AsyncSession,
    image_path: Optional[str] = None,
    file_hash: Optional[str] = None,
) -> Face:
    """
    注册人脸

    流程：
    1. 解码 Base64 图片
    2. 检测人脸
    3. 提取特征向量
    4. 存储到数据库

    Args:
        name: 人脸名称
        image_base64: Base64 编码的图片
        metadata: 额外元数据
        db: 数据库会话
        image_path: 已保存的图片路径（可选，API 层保存后再传入）
        file_hash: 文件哈希值，用于去重（可选）

    Returns:
        创建的 Face 对象

    Raises:
        ValueError: 图片解码失败或未检测到人脸
    """
    from app.core.extractor import extract_embedding

    # 1. 解码图片
    image = _decode_base64_image(image_base64)

    # 2. 提取特征（包含检测）
    embedding = extract_embedding(image)
    if embedding is None or len(embedding) == 0:
        raise ValueError("特征提取失败，请上传质量更高的人脸图片")

    # 4. 存储到数据库
    face = Face(
        id=str(uuid.uuid4()),
        name=name,
        embedding=np.array(embedding, dtype=np.float32).tobytes(),
        extra_data=metadata or {},
        image_path=image_path,
        file_hash=file_hash,
    )

    db.add(face)
    await db.flush()
    await db.refresh(face)

    logger.info(f"人脸注册成功: id={face.id}, name={name}")
    return face


async def get_face(face_id: uuid.UUID, db: AsyncSession) -> Optional[Face]:
    """
    获取人脸信息

    Args:
        face_id: 人脸 ID
        db: 数据库会话

    Returns:
        Face 对象，不存在返回 None
    """
    result = await db.execute(select(Face).where(Face.id == str(face_id)))
    return result.scalar_one_or_none()


async def list_faces(db: AsyncSession) -> list[Face]:
    """
    列出所有人脸

    Args:
        db: 数据库会话

    Returns:
        Face 对象列表
    """
    result = await db.execute(select(Face).order_by(Face.created_at.desc()))
    return list(result.scalars().all())


async def delete_face(face_id: uuid.UUID, db: AsyncSession) -> bool:
    """
    删除人脸

    Args:
        face_id: 人脸 ID
        db: 数据库会话

    Returns:
        是否删除成功（False 表示人脸不存在）
    """
    face = await get_face(face_id, db)
    if face is None:
        return False

    await db.delete(face)
    logger.info(f"人脸已删除: id={face_id}")
    return True
