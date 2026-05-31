import api from './index'
import type { FaceInfo, FaceRegisterParams, ApiResponse } from '@/types'

/**
 * 获取已注册人脸列表
 */
export function getFaces(): Promise<ApiResponse<FaceInfo[]>> {
  return api.get('/v1/face/list').then((res) => res.data)
}

/**
 * 获取单个人脸信息
 */
export function getFace(faceId: string): Promise<ApiResponse<FaceInfo>> {
  return api.get(`/v1/face/${faceId}`).then((res) => res.data)
}

/**
 * 注册人脸
 */
export function registerFace(
  data: { name: string; image: string; metadata?: Record<string, unknown> }
): Promise<ApiResponse<FaceInfo>> {
  return api.post('/v1/face/register', data).then((res) => res.data)
}

/**
 * 删除人脸
 */
export function deleteFace(faceId: string): Promise<ApiResponse<null>> {
  return api.delete(`/v1/face/${faceId}`).then((res) => res.data)
}

/**
 * 更新人脸信息
 */
export function updateFace(
  faceId: string,
  params: Partial<FaceRegisterParams>
): Promise<ApiResponse<FaceInfo>> {
  return api.put(`/v1/face/${faceId}`, params).then((res) => res.data)
}
