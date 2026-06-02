/** 人脸注册参数 */
export interface FaceRegisterParams {
  name: string
  metadata?: Record<string, unknown>
}

/** 人脸信息 */
export interface FaceInfo {
  id: string
  name: string
  metadata?: Record<string, unknown>
  created_at: string
  image_url?: string
}

/** 视频分析任务参数 */
export interface VideoAnalysisParams {
  face_ids: string[]
  video_path?: string
}

/** 任务状态枚举 */
export type TaskStatus = 'pending' | 'processing' | 'running' | 'completed' | 'failed' | 'cancelled'

/** 任务信息 */
export interface TaskInfo {
  id: string
  status: TaskStatus
  progress: number
  video_size_bytes?: number
  created_at: string
  started_at?: string
  completed_at?: string
  updated_at: string
  face_ids: string[]
  face_names?: string[]  // 人脸姓名列表
  video_name?: string
  error_message?: string
  duration_seconds?: number  // 分析时长（秒）
  total_present_time?: number  // 总出现时长（秒）
  presence_rate?: number        // 出现率（%）
  is_appeared?: boolean         // 是否出现
}

/** 时间段 */
export interface TimeSegment {
  start: number
  end: number
}

/** 单个人脸分析结果 */
export interface FaceResult {
  face_id: string
  name: string
  exists: boolean
  image_url?: string  // 人脸缩略图 URL
  present_segments: TimeSegment[]
  absent_segments: TimeSegment[]
  total_present_time: number
  total_absent_time: number
  presence_rate: number
  occurrence_count: number
  first_seen?: number
  last_seen?: number
}

/** 视频信息 */
export interface VideoInfo {
  duration: number
  resolution: string
  fps: number
}

/** 兼容旧图表组件的人脸检测结果 */
export interface FaceDetection {
  timestamp: number
  face_id: string
  face_name: string
  confidence: number
  bbox?: [number, number, number, number]
}

/** 兼容旧图表组件的分析统计 */
export interface AnalysisStats {
  total_detections: number
  unique_faces: number
  duration: number
  face_distribution: Record<string, number>
  timeline_data: Array<{
    timestamp: number
    count: number
    face_name: string
  }>
}

/** 任务结果 */
export interface TaskResult {
  task_id: string
  status: TaskStatus
  video_info?: VideoInfo
  results: FaceResult[]
  created_at: string
  completed_at?: string
  video_url?: string
  error_message?: string
}

/** API 响应包装 */
export interface ApiResponse<T = unknown> {
  code: number
  message: string
  data: T
}

/** 分页参数 */
export interface PaginationParams {
  page: number
  page_size: number
}

/** 分页响应 */
export interface PaginatedResponse<T> {
  items: T[]
  total: number
  page: number
  page_size: number
}
