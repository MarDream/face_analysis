import api from './index'
import type { FaceInfo, FaceRegisterParams, ApiResponse, PaginatedResponse } from '@/types'

export interface FaceListParams {
  keyword?: string
  is_favorite?: boolean
  page?: number
  page_size?: number
  order_by?: string
  order_desc?: boolean
}

export interface BoundingBox {
  x: number
  y: number
  width: number
  height: number
}

export interface DetectedFace {
  face_id: string
  name: string
  bbox: BoundingBox
  confidence: number
}

export interface FrameDetectionRequest {
  image: string
  task_id: string
  face_ids?: string[]
}

/**
 * 获取已注册人脸列表（支持搜索、分页）
 */
export function getFaceList(params?: FaceListParams): Promise<ApiResponse<PaginatedResponse<FaceInfo>>> {
  return api.get('/v1/face/list', { params }).then((res) => res)
}

/**
 * 获取收藏的人脸列表（快捷选择）
 */
export function getFavoriteFaces(limit: number = 20): Promise<ApiResponse<FaceInfo[]>> {
  return api.get('/v1/face/favorites', { params: { limit } }).then((res) => res)
}

/**
 * 切换收藏状态
 */
export function toggleFaceFavorite(faceId: string, isFavorite: boolean): Promise<ApiResponse<FaceInfo>> {
  return api.put(`/v1/face/${faceId}/favorite`, null, { params: { is_favorite: isFavorite } }).then((res) => res)
}

/**
 * 获取已注册人脸列表（兼容旧版）
 */
export function getFaces(): Promise<ApiResponse<FaceInfo[]>> {
  return api.get('/v1/face/list').then((res) => res)
}

/**
 * 获取单个人脸信息
 */
export function getFace(faceId: string): Promise<ApiResponse<FaceInfo>> {
  return api.get(`/v1/face/${faceId}`).then((res) => res)
}

/**
 * 注册人脸
 */
export function registerFace(
  data: { name: string; company?: string; phone?: string; image: string; metadata?: Record<string, unknown> }
): Promise<ApiResponse<FaceInfo>> {
  return api.post('/v1/face/register', data).then((res) => res)
}

/**
 * 删除人脸
 */
export function deleteFace(faceId: string): Promise<ApiResponse<null>> {
  return api.delete(`/v1/face/${faceId}`).then((res) => res)
}

/**
 * 更新人脸信息
 */
export function updateFace(
  faceId: string,
  params: Partial<FaceRegisterParams>
): Promise<ApiResponse<FaceInfo>> {
  return api.put(`/v1/face/${faceId}`, params).then((res) => res)
}

/**
 * 检测视频帧中的目标人脸
 */
export function detectFrame(data: FrameDetectionRequest): Promise<ApiResponse<DetectedFace[]>> {
  return api.post('/v1/face/detect-frame', data).then((res) => res)
}