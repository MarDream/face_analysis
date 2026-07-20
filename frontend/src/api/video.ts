import api from './index'
import type { ApiResponse } from '@/types'

/**
 * 注册临时人脸（用于分析完成后自动清理）
 */
export async function registerTempFace(name: string, file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = async (e) => {
      try {
        const base64 = (e.target?.result as string).split(',')[1] // 去掉 data:image/xxx;base64,
        const res = await api.post('/v1/face/register', {
          name,
          image: base64,
          metadata: { temp: true }
        })
        // 拦截器已解包，res 已经是 data 部分
        if (res.code === 0 && res.data) {
          resolve(res.data.id)
        } else {
          reject(new Error(res.message || '注册失败'))
        }
      } catch (error) {
        reject(error)
      }
    }
    reader.onerror = () => reject(new Error('读取文件失败'))
    reader.readAsDataURL(file)
  })
}

/**
 * 上传视频
 */
export function uploadVideo(params: {
  formData: FormData
  faceIds: string[]
  options?: Record<string, unknown>
}): Promise<ApiResponse<{ task_id: string; status: string; video_name: string }>> {
  return api
    .post('/v1/video/upload', params.formData, {
      headers: {
        'Content-Type': 'multipart/form-data'
      },
      params: {
        face_ids: params.faceIds.join(','),
        options: params.options ? JSON.stringify(params.options) : undefined
      }
    })
    .then((res) => res)
}

/**
 * 分析视频
 */
export function analyzeVideo(params: {
  video_url: string
  face_ids: string[]
  options?: Record<string, unknown>
}): Promise<ApiResponse<{ task_id: string; video_name: string }>> {
  return api.post('/v1/video/analyze', params).then((res) => res.data)
}
