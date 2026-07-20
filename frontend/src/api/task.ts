import api from './index'
import type { TaskInfo, TaskResult, TaskTracking, ApiResponse } from '@/types'

/**
 * 获取任务状态
 */
export function getTaskStatus(taskId: string): Promise<ApiResponse<TaskInfo>> {
  return api.get(`/v1/task/${taskId}/status`).then((res) => res)
}

/**
 * 获取任务结果
 */
export function getTaskResult(taskId: string): Promise<ApiResponse<TaskResult>> {
  return api.get(`/v1/task/${taskId}/result`).then((res) => res)
}

/**
 * 按需获取视频回放红框轨迹。
 */
export function getTaskTracking(taskId: string): Promise<ApiResponse<TaskTracking>> {
  return api.get(`/v1/task/${taskId}/tracking`).then((res) => res)
}

/**
 * 获取任务列表
 */
export function getTasks(): Promise<ApiResponse<TaskInfo[]>> {
  return api.get('/v1/task/list').then((res) => res)
}

/**
 * 获取任务（别名）
 */
export function getTask(taskId: string): Promise<ApiResponse<TaskInfo>> {
  return getTaskStatus(taskId)
}

/**
 * 取消任务
 */
export function cancelTask(taskId: string): Promise<ApiResponse<null>> {
  return api.post(`/v1/task/${taskId}/cancel`).then((res) => res)
}

/**
 * 删除任务
 */
export function deleteTask(taskId: string): Promise<ApiResponse<null>> {
  return api.delete(`/v1/task/${taskId}`).then((res) => res)
}

/**
 * 重新分析任务
 */
export interface ReanalyzeParams {
  segment_merge_gap?: number  // 段合并间隔（秒），默认 1.2
}

export function reanalyzeTask(taskId: string, params?: ReanalyzeParams): Promise<ApiResponse<TaskInfo>> {
  return api.post(`/v1/task/${taskId}/reanalyze`, params || {}).then((res) => res)
}
