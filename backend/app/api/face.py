"""
人脸 API 路由
prefix=/api/v1/face
"""
import base64
import logging
import uuid
import os
import numpy as np
import cv2

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from app.database import get_db
from app.models.face import Face
from app.core.auth import get_current_user
from app.schemas.face import (
    FaceRegisterRequest,
    FaceRegisterResponse,
    FaceListResponse,
    FaceDetailResponse,
    FaceResponse,
    PaginatedResponse,
)
from app.config import settings
from app.utils.file_hash import calculate_bytes_hash

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/v1/face",
    tags=["人脸管理"],
    dependencies=[Depends(get_current_user)],
)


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
        logger.error(f"人脸注册失败: {e}", exc_info=True)
        import traceback
        raise HTTPException(status_code=500, detail=f"人脸注册失败: {str(e)}\n{traceback.format_exc()}")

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
    keyword: str = Query(None, description="搜索关键字"),
    page: int = Query(1, ge=1, description="页码"),
    page_size: int = Query(20, ge=1, le=100, description="每页数量"),
    order_by: str = Query("created_at", description="排序字段"),
    order_desc: bool = Query(True, description="是否降序"),
):
    """列出所有已注册人脸（支持搜索、分页）"""
    # 构建查询条件
    conditions = []
    if keyword:
        conditions.append(
            or_(
                Face.name.ilike(f"%{keyword}%"),
                Face.company.ilike(f"%{keyword}%"),
                Face.phone.ilike(f"%{keyword}%")
            )
        )

    # 查询总数
    from sqlalchemy import func, or_
    count_query = select(func.count(Face.id))
    if conditions:
        count_query = count_query.where(*conditions)
    count_result = await db.execute(count_query)
    total = count_result.scalar()

    # 查询分页数据
    offset = (page - 1) * page_size
    query = select(Face)
    if conditions:
        query = query.where(*conditions)

    # 排序
    order_column = getattr(Face, order_by, Face.created_at)
    if order_desc:
        query = query.order_by(order_column.desc())
    else:
        query = query.order_by(order_column.asc())

    query = query.offset(offset).limit(page_size)

    result = await db.execute(query)
    faces = result.scalars().all()

    items = [
        FaceResponse(
            id=f.id,
            name=f.name,
            company=f.company,
            phone=f.phone,
            is_favorite=f.is_favorite,
            image_url=f"/api/v1/face/{f.id}/image" if f.image_path else None,
            metadata=f.get_metadata() or {},
            created_at=f.created_at,
        )
        for f in faces
    ]
    return FaceListResponse(data=PaginatedResponse(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
    ))


# 注意: /favorites 必须定义在 /{face_id} 之前，否则会被后者的 UUID 校验抢先匹配
@router.get("/favorites")
async def list_favorite_faces(
    limit: int = Query(20, ge=1, le=100, description="返回数量"),
    db: AsyncSession = Depends(get_db),
):
    """获取收藏的人脸列表（用于快捷选择）"""
    result = await db.execute(
        select(Face)
        .where(Face.is_favorite == True)
        .order_by(Face.updated_at.desc())
        .limit(limit)
    )
    return {
        "code": 0,
        "message": "success",
        "data": [
            {
                "id": f.id,
                "name": f.name,
                "company": f.company,
                "phone": f.phone,
                "is_favorite": f.is_favorite,
                "image_url": f"/api/v1/face/{f.id}/image" if f.image_path else None,
                "metadata": f.get_metadata() or {},
                "created_at": f.created_at,
            }
            for f in result.scalars().all()
        ],
    }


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


@router.put("/{face_id}/favorite")
async def toggle_favorite(
    face_id: str,
    is_favorite: bool = Query(..., description="是否收藏"),
    db: AsyncSession = Depends(get_db),
):
    """收藏/取消收藏人脸"""
    result = await db.execute(select(Face).where(Face.id == face_id))
    face = result.scalar_one_or_none()

    if face is None:
        raise HTTPException(status_code=404, detail="人脸不存在")

    face.is_favorite = is_favorite
    await db.flush()

    return {
        "code": 0,
        "message": "收藏成功" if is_favorite else "已取消收藏",
        "data": {
            "id": face.id,
            "name": face.name,
            "company": face.company,
            "phone": face.phone,
            "is_favorite": face.is_favorite,
            "image_url": f"/api/v1/face/{face.id}/image" if face.image_path else None,
            "metadata": face.get_metadata() or {},
            "created_at": face.created_at,
        },
    }


@router.get("/{face_id}/image")
async def get_face_image(
    face_id: str,
    db: AsyncSession = Depends(get_db),
):
    """获取单个人脸的图片"""
    result = await db.execute(select(Face).where(Face.id == face_id))
    face = result.scalar_one_or_none()

    if face is None or not face.image_path or not os.path.exists(face.image_path):
        raise HTTPException(status_code=404, detail="图片不存在")

    from fastapi.responses import FileResponse
    return FileResponse(face.image_path, media_type="image/jpeg")


@router.post("/detect-frame")
async def detect_frame(
    req: dict,
    db: AsyncSession = Depends(get_db),
):
    """
    实时检测视频帧中的目标人脸并返回位置信息
    请求格式:
    {
        "image": "base64图片数据",
        "task_id": "任务UUID",
        "face_ids": ["face_uuid1", "face_uuid2"]  # 可选，优先使用；若未提供则从task读取
    }
    """
    from app.schemas.detection import FrameDetectionResponse, DetectedFace, BoundingBox
    from app.models.task import Task
    from app.core.detector import FaceDetector
    from app.core.extractor import FaceExtractor
    from app.core.matcher import FaceMatcher

    # 解析请求
    image_b64 = req.get("image", "")
    task_id = req.get("task_id")
    face_ids = req.get("face_ids", [])

    if not image_b64:
        raise HTTPException(status_code=400, detail="缺少图片数据")

    # 解码图片
    normalized_image = _normalize_base64_image(image_b64)
    try:
        image_bytes = base64.b64decode(normalized_image)
        nparr = np.frombuffer(image_bytes, np.uint8)
        frame = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
        if frame is None:
            raise ValueError("无法解码图片")
    except Exception as e:
        logger.error(f"图片解码失败: {e}")
        raise HTTPException(status_code=400, detail="无效的图片数据")

    # 获取目标人脸列表
    target_face_ids = face_ids if face_ids else []
    if not target_face_ids and task_id:
        # 从任务中获取目标人脸列表
        task_result = await db.execute(select(Task).where(Task.id == task_id))
        task = task_result.scalar_one_or_none()
        if task and task.face_ids:
            target_face_ids = task.face_ids

    if not target_face_ids:
        return FrameDetectionResponse(data=[])

    # 查询目标人脸的特征向量和姓名
    face_result = await db.execute(
        select(Face).where(Face.id.in_([str(fid) for fid in target_face_ids]))
    )
    target_faces = face_result.scalars().all()

    if not target_faces:
        return FrameDetectionResponse(data=[])

    # 初始化检测器和提取器
    detector = FaceDetector()
    extractor = FaceExtractor()
    matcher = FaceMatcher(threshold=settings.FACE_SIMILARITY_THRESHOLD)

    # 检测人脸
    detected_faces = detector.detect(frame)
    if not detected_faces:
        return FrameDetectionResponse(data=[])

    # 构建目标人脸特征库
    target_features = []
    target_info = []
    for face in target_faces:
        if face.embedding:
            feature = np.frombuffer(face.embedding, dtype=np.float32)
            target_features.append(feature)
            target_info.append({
                "id": face.id,
                "name": face.name
            })

    if not target_features:
        return FrameDetectionResponse(data=[])

    # 对每个检测到的人脸进行识别
    results = []
    for det_face in detected_faces:
        bbox_coords = det_face['bbox']  # [x1, y1, x2, y2]

        # 提取特征
        try:
            feature = extractor.extract(frame, bbox_coords)
            if feature is None:
                continue
        except Exception as e:
            logger.warning(f"特征提取失败: {e}")
            continue

        # 与目标人脸匹配
        best_match_idx = -1
        best_similarity = -1.0

        for idx, target_feature in enumerate(target_features):
            similarity = matcher.calculate_similarity(feature, target_feature)
            if similarity > best_similarity:
                best_similarity = similarity
                best_match_idx = idx

        # 如果匹配度超过阈值，则认为是目标人脸
        if best_match_idx >= 0 and best_similarity >= settings.FACE_SIMILARITY_THRESHOLD:
            matched_face = target_info[best_match_idx]

            # 转换边界框格式：[x1, y1, x2, y2] -> (x, y, width, height)
            x1, y1, x2, y2 = bbox_coords
            results.append(DetectedFace(
                face_id=matched_face["id"],
                name=matched_face["name"],
                bbox=BoundingBox(
                    x=float(x1),
                    y=float(y1),
                    width=float(x2 - x1),
                    height=float(y2 - y1)
                ),
                confidence=float(best_similarity)
            ))

    return FrameDetectionResponse(data=results)