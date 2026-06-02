<template>
  <div class="task-result">
    <div v-if="!taskId" class="task-list">
      <el-card class="task-list-card">
        <template #header>
          <div class="card-header">
            <span>分析任务列表</span>
          </div>
        </template>

        <el-table
          :data="paginatedTasks"
          style="width: 100%"
          v-loading="loading"
          :max-height="tableMaxHeight"
        >
          <el-table-column prop="id" label="任务ID" min-width="140">
            <template #default="{ row }">
              <el-link type="primary" @click="viewTask(row.id)">
                {{ row.id.substring(0, 8) }}...
              </el-link>
            </template>
          </el-table-column>
          <el-table-column prop="video_name" label="视频名称" min-width="160" show-overflow-tooltip />
          <el-table-column label="视频大小" width="110" align="center">
            <template #default="{ row }">
              {{ formatFileSize(row.video_size_bytes) }}
            </template>
          </el-table-column>
          <el-table-column label="状态" width="100">
            <template #default="{ row }">
              <el-tag :type="getStatusType(row.status)" size="small">
                {{ getStatusText(row.status) }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column label="进度" width="90" align="center">
            <template #default="{ row }">
              <div class="progress-cell">
                <!-- 处理中/运行中：圆形进度条 + 旋转动画 -->
                <el-progress
                  v-if="row.status === 'processing' || row.status === 'running'"
                  type="circle"
                  :percentage="row.progress"
                  :stroke-width="4"
                  :width="36"
                  :show-text="false"
                  class="circle-progress"
                />
                <!-- 圆形进度条内部显示百分比 -->
                <span v-if="row.status === 'processing' || row.status === 'running'" class="progress-text">
                  {{ row.progress.toFixed(0) }}%
                </span>
                <!-- 完成状态：绿色对勾 -->
                <el-icon v-else-if="row.status === 'completed'" class="complete-icon"><CircleCheck /></el-icon>
                <!-- 失败/取消：显示状态图标 -->
                <el-icon v-else-if="row.status === 'failed'" class="fail-icon"><CircleClose /></el-icon>
                <el-icon v-else-if="row.status === 'cancelled'" class="cancel-icon"><Warning /></el-icon>
                <!-- 等待中：显示横线 -->
                <span v-else-if="row.status === 'pending'" class="pending-text">-</span>
              </div>
            </template>
          </el-table-column>
          <el-table-column label="人脸" min-width="140">
            <template #default="{ row }">
              <span v-if="row.face_names?.length">
                {{ row.face_names.join(', ') }}
              </span>
              <span v-else class="face-count">{{ row.face_ids?.length || 0 }}人</span>
            </template>
          </el-table-column>
          <el-table-column label="分析开始时间" min-width="160">
            <template #default="{ row }">
              {{ formatDateTime(row.started_at) }}
            </template>
          </el-table-column>
          <el-table-column label="分析完成时间" min-width="160">
            <template #default="{ row }">
              {{ formatDateTime(row.completed_at) }}
            </template>
          </el-table-column>
          <el-table-column label="分析时长" width="100">
            <template #default="{ row }">
              {{ formatDuration(row.duration_seconds) }}
            </template>
          </el-table-column>
          <el-table-column label="总出现时长" width="110">
            <template #default="{ row }">
              {{ formatDuration(row.total_present_time) }}
            </template>
          </el-table-column>
          <el-table-column label="出现率" width="80">
            <template #default="{ row }">
              {{ row.presence_rate ? row.presence_rate.toFixed(1) + '%' : '-' }}
            </template>
          </el-table-column>
          <el-table-column label="是否出现" width="90" align="center">
            <template #default="{ row }">
              <el-tag :type="row.is_appeared ? 'success' : 'info'" size="small">
                {{ row.is_appeared ? '是' : '否' }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column label="更新时间" min-width="160">
            <template #default="{ row }">
              {{ formatDateTime(row.updated_at) }}
            </template>
          </el-table-column>
          <el-table-column label="操作" width="130" fixed="right">
            <template #default="{ row }">
              <div class="action-buttons">
                <el-tooltip content="查看" placement="top">
                  <el-button type="primary" link @click="viewTask(row.id)">
                    <el-icon><View /></el-icon>
                  </el-button>
                </el-tooltip>
                <el-tooltip content="重新分析" placement="top" v-if="canReanalyzeTask(row.status)">
                  <el-button type="success" link @click="handleReanalyze(row)">
                    <el-icon><Refresh /></el-icon>
                  </el-button>
                </el-tooltip>
                <el-tooltip content="取消" placement="top" v-if="canCancelTask(row.status)">
                  <el-button type="warning" link @click="handleCancel(row)">
                    <el-icon><Close /></el-icon>
                  </el-button>
                </el-tooltip>
                <el-tooltip content="删除" placement="top">
                  <el-button type="danger" link @click="handleDelete(row)">
                    <el-icon><Delete /></el-icon>
                  </el-button>
                </el-tooltip>
              </div>
            </template>
          </el-table-column>
        </el-table>

        <div class="pagination-container">
          <el-pagination
            v-model:current-page="currentPage"
            v-model:page-size="pageSize"
            :page-sizes="[15, 30, 50]"
            :total="tasks.length"
            layout="total, sizes, prev, pager, next, jumper"
            @size-change="handleSizeChange"
            @current-change="handleCurrentChange"
          />
        </div>

        <div v-if="tasks.length === 0 && !loading" class="empty-tip">
          <el-empty description="暂无分析任务">
            <el-button type="primary" @click="goToAnalysis">去分析</el-button>
          </el-empty>
        </div>
      </el-card>
    </div>

    <div v-else class="task-detail">
      <el-page-header @back="goBack" class="page-header">
        <template #content>
          <span class="page-title">分析结果详情</span>
        </template>
      </el-page-header>

      <el-card class="info-card" v-loading="loading">
        <el-descriptions :column="3" border>
          <el-descriptions-item label="任务ID">
            {{ taskInfo?.id || '-' }}
          </el-descriptions-item>
          <el-descriptions-item label="状态">
            <el-tag :type="getStatusType(taskInfo?.status || 'pending')">
              {{ getStatusText(taskInfo?.status || 'pending') }}
            </el-tag>
          </el-descriptions-item>
          <el-descriptions-item label="进度">
            <div class="detail-progress">
              <el-progress
                type="circle"
                :percentage="taskInfo?.progress || 0"
                :stroke-width="4"
                :width="50"
                :status="getProgressStatus(taskInfo?.status)"
              />
            </div>
          </el-descriptions-item>
          <el-descriptions-item label="视频名称">
            {{ taskInfo?.video_name || '-' }}
          </el-descriptions-item>
          <el-descriptions-item label="人脸数量">
            {{ taskInfo?.face_ids?.length || 0 }}
          </el-descriptions-item>
          <el-descriptions-item label="更新时间">
            {{ formatDate(taskInfo?.updated_at || '') }}
          </el-descriptions-item>
          <el-descriptions-item label="创建时间">
            {{ formatDate(taskInfo?.created_at || '') }}
          </el-descriptions-item>
          <el-descriptions-item label="开始时间">
            {{ formatDate(taskInfo?.started_at || '') }}
          </el-descriptions-item>
          <el-descriptions-item label="完成时间">
            {{ formatDate(taskInfo?.completed_at || '') }}
          </el-descriptions-item>
        </el-descriptions>

        <el-alert
          v-if="taskInfo?.error_message"
          class="status-alert"
          :title="taskInfo.error_message"
          :type="taskInfo.status === 'failed' ? 'error' : 'warning'"
          :closable="false"
          show-icon
        />

        <div v-if="taskInfo && canCancelTask(taskInfo.status)" class="detail-actions">
          <el-button type="warning" @click="handleCancel(taskInfo)">
            取消任务
          </el-button>
        </div>

        <div v-if="taskInfo && canReanalyzeTask(taskInfo.status)" class="detail-actions">
          <el-button type="primary" @click="handleReanalyze">
            重新分析
          </el-button>
        </div>
      </el-card>

      <div v-if="result" class="summary-grid">
        <el-card class="summary-card">
          <div class="summary-value">{{ result.results.length }}</div>
          <div class="summary-label">分析人脸数</div>
        </el-card>
        <el-card class="summary-card">
          <div class="summary-value">{{ detectedFaceCount }}</div>
          <div class="summary-label">检测到的人脸数</div>
        </el-card>
        <el-card class="summary-card">
          <div class="summary-value">{{ formatDuration(result.video_info?.duration || 0) }}</div>
          <div class="summary-label">视频时长</div>
        </el-card>
        <el-card class="summary-card">
          <div class="summary-value">{{ result.video_info?.resolution || '-' }}</div>
          <div class="summary-label">视频分辨率</div>
        </el-card>
      </div>

      <el-card class="result-card" v-if="result">
        <template #header>
          <div class="card-header">
            <span>人脸分析结果</span>
          </div>
        </template>

        <el-table :data="result.results" style="width: 100%">
          <el-table-column label="照片" width="70">
            <template #default="{ row }">
              <el-avatar
                v-if="row.image_url"
                :src="row.image_url"
                :size="40"
                shape="square"
              />
              <el-avatar v-else :size="40" shape="square">
                <el-icon><User /></el-icon>
              </el-avatar>
            </template>
          </el-table-column>
          <el-table-column prop="name" label="姓名" min-width="120" />
          <el-table-column label="是否出现" width="100" align="center">
            <template #default="{ row }">
              <el-tag :type="row.exists ? 'success' : 'info'">
                {{ row.exists ? '出现' : '未出现' }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column prop="occurrence_count" label="出现次数" width="100" align="center" />
          <el-table-column label="首次出现" min-width="120">
            <template #default="{ row }">
              {{ formatTimePoint(row.first_seen) }}
            </template>
          </el-table-column>
          <el-table-column label="最后出现" min-width="120">
            <template #default="{ row }">
              {{ formatTimePoint(row.last_seen) }}
            </template>
          </el-table-column>
          <el-table-column label="总出现时长" min-width="120">
            <template #default="{ row }">
              {{ formatDuration(row.total_present_time) }}
            </template>
          </el-table-column>
          <el-table-column label="出现率" min-width="100">
            <template #default="{ row }">
              {{ row.presence_rate.toFixed(2) }}%
            </template>
          </el-table-column>
          <el-table-column label="出现时间段" min-width="280">
            <template #default="{ row }">
              <div class="segment-list">
                <el-tag
                  v-for="(seg, index) in row.present_segments"
                  :key="index"
                  class="segment-tag"
                  :type="isSegmentPlaying(row.face_id, seg) ? 'success' : 'info'"
                  :class="{ 'segment-active': isSegmentPlaying(row.face_id, seg) }"
                  @click="playSegment(seg)"
                >
                  {{ formatTimePoint(seg.start) }} - {{ formatTimePoint(seg.end) }}
                </el-tag>
                <span v-if="!row.present_segments?.length" class="segment-text">-</span>
              </div>
            </template>
          </el-table-column>
        </el-table>
      </el-card>

      <el-card class="video-card" v-if="result?.video_url" id="video-player-card">
        <template #header>
          <div class="card-header">
            <span>视频回放</span>
            <span v-if="currentSegment" class="current-segment-hint">
              正在播放: {{ formatTimePoint(currentSegment.start) }} - {{ formatTimePoint(currentSegment.end) }}
            </span>
          </div>
        </template>
        <div class="video-player" ref="videoContainerRef">
          <video
            ref="videoRef"
            :src="result.video_url"
            controls
            preload="auto"
            crossorigin="anonymous"
            class="video-element"
            @timeupdate="onTimeUpdate"
            @play="onPlay"
            @pause="onPause"
            @ended="onVideoEnded"
            @error="onVideoError"
            @loadeddata="onVideoLoaded"
          />
        </div>
      </el-card>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { View, Close, Delete, Refresh, CircleCheck, CircleClose, Warning } from '@element-plus/icons-vue'
import { useAppStore } from '@/stores/app'
import type { TaskInfo, TaskResult as TaskResultType, TaskStatus, TimeSegment } from '@/types'
import { cancelTask, deleteTask, reanalyzeTask } from '@/api/task'

const route = useRoute()
const router = useRouter()
const store = useAppStore()

const loading = ref(false)

// 分页相关
const currentPage = ref(1)
const pageSize = ref(15)
const tableMaxHeight = ref(window.innerHeight - 200)

// 计算当前页的任务
const paginatedTasks = computed(() => {
  const start = (currentPage.value - 1) * pageSize.value
  const end = start + pageSize.value
  return tasks.value.slice(start, end)
})

// 处理分页大小变化
function handleSizeChange() {
  currentPage.value = 1
}

// 处理页码变化
function handleCurrentChange() {
  // 滚动到表格顶部
  const table = document.querySelector('.el-table__body-wrapper')
  if (table) {
    table.scrollTop = 0
  }
}

// 视频元素引用
const videoRef = ref<HTMLVideoElement | null>(null)
const videoContainerRef = ref<HTMLElement | null>(null)

// 当前播放的分段信息
const currentSegment = ref<TimeSegment | null>(null)
const currentPlayingFaceId = ref<string | null>(null)
const isUserPlaying = ref(false)  // 标记用户是否手动播放
const isStartingSegmentPlayback = ref(false) // 标记程序化分段播放，避免误判为手动播放

const taskId = computed(() => route.params.taskId as string | undefined)
const tasks = computed(() => store.tasks)
const taskInfo = ref<TaskInfo | null>(null)
const result = ref<TaskResultType | null>(null)
let taskListTimer: number | null = null
let taskDetailTimer: number | null = null

const detectedFaceCount = computed(() =>
  result.value?.results.filter((item) => item.exists).length || 0
)

onMounted(() => {
  if (taskId.value) {
    loadTaskDetail(taskId.value)
  } else {
    refreshTasks()
  }
})

onUnmounted(() => {
  stopTaskListPolling()
  stopTaskDetailPolling()
})

watch(
  () => route.params.taskId,
  (newId) => {
    stopTaskDetailPolling()
    stopTaskListPolling()
    if (newId) {
      loadTaskDetail(newId as string)
    } else {
      taskInfo.value = null
      result.value = null
      refreshTasks()
    }
  }
)

watch(
  tasks,
  (value) => {
    if (!taskId.value) {
      const hasActiveTask = value.some((task) => isActiveTaskStatus(task.status))
      if (hasActiveTask) {
        startTaskListPolling()
      } else {
        stopTaskListPolling()
      }
    }
  },
  { deep: true }
)

async function refreshTasks() {
  loading.value = true
  try {
    await store.fetchTasks()
  } catch (error) {
    console.error('获取任务列表失败:', error)
  } finally {
    loading.value = false
  }
}

async function loadTaskDetail(id: string) {
  loading.value = true
  try {
    const taskRes = await store.fetchTask(id)
    taskInfo.value = taskRes || null
    result.value = null

    if (taskRes?.status === 'completed') {
      const resultRes = await store.fetchTaskResult(id)
      result.value = resultRes || null
    }

    if (taskRes && isActiveTaskStatus(taskRes.status)) {
      startTaskDetailPolling(id)
    } else {
      stopTaskDetailPolling()
    }
  } catch (error) {
    ElMessage.error('获取任务详情失败')
  } finally {
    loading.value = false
  }
}

function isActiveTaskStatus(status?: TaskStatus) {
  return status === 'pending' || status === 'processing' || status === 'running'
}

function startTaskListPolling() {
  if (taskListTimer) return

  taskListTimer = window.setInterval(async () => {
    if (taskId.value) {
      stopTaskListPolling()
      return
    }

    try {
      await store.fetchTasks()
    } catch (error) {
      console.error('轮询任务列表失败:', error)
    }
  }, 2000)
}

function stopTaskListPolling() {
  if (taskListTimer) {
    clearInterval(taskListTimer)
    taskListTimer = null
  }
}

function startTaskDetailPolling(id: string) {
  stopTaskDetailPolling()

  taskDetailTimer = window.setInterval(async () => {
    if (!taskId.value || taskId.value !== id) {
      stopTaskDetailPolling()
      return
    }

    try {
      const latestTask = await store.fetchTask(id)
      taskInfo.value = latestTask || null

      if (!latestTask) {
        stopTaskDetailPolling()
        return
      }

      if (latestTask.status === 'completed') {
        const resultRes = await store.fetchTaskResult(id)
        result.value = resultRes || null
        stopTaskDetailPolling()
        return
      }

      if (!isActiveTaskStatus(latestTask.status)) {
        stopTaskDetailPolling()
      }
    } catch (error) {
      console.error('轮询任务详情失败:', error)
    }
  }, 1000)
}

function stopTaskDetailPolling() {
  if (taskDetailTimer) {
    clearInterval(taskDetailTimer)
    taskDetailTimer = null
  }
}

function viewTask(id: string) {
  router.push(`/result/${id}`)
}

function goBack() {
  router.push('/tasks')
  taskInfo.value = null
  result.value = null
}

function goToAnalysis() {
  router.push('/analysis')
}

function canCancelTask(status?: TaskStatus) {
  return status === 'pending' || status === 'processing' || status === 'running'
}

function canReanalyzeTask(status?: TaskStatus) {
  return status === 'completed' || status === 'failed' || status === 'cancelled'
}

async function handleReanalyze(task?: TaskInfo) {
  const targetTask = task || taskInfo.value
  if (!targetTask) return

  try {
    await ElMessageBox.confirm(
      '确定要重新分析该任务吗？这将使用新的段合并参数重新分析视频。',
      '确认重新分析',
      {
        confirmButtonText: '确定',
        cancelButtonText: '取消',
        type: 'info'
      }
    )

    loading.value = true
    await reanalyzeTask(targetTask.id, { segment_merge_gap: 1.2 })
    ElMessage.success('重新分析已启动')

    if (taskId.value) {
      await loadTaskDetail(targetTask.id)
    } else {
      await refreshTasks()
    }
  } catch (error) {
    if (error !== 'cancel') {
      ElMessage.error('重新分析启动失败')
    }
  } finally {
    loading.value = false
  }
}

async function handleCancel(task: TaskInfo) {
  try {
    await ElMessageBox.confirm(
      '确定要取消该任务吗？已上传的视频会保留，分析进度将停止。',
      '确认取消',
      {
        confirmButtonText: '确定',
        cancelButtonText: '取消',
        type: 'warning'
      }
    )

    loading.value = true
    await cancelTask(task.id)
    ElMessage.success('任务已取消')

    if (taskId.value) {
      await loadTaskDetail(task.id)
    } else {
      await refreshTasks()
    }
  } catch (error) {
    if (error !== 'cancel') {
      ElMessage.error('取消失败')
    }
  } finally {
    loading.value = false
  }
}

async function handleDelete(task: TaskInfo) {
  try {
    await ElMessageBox.confirm(
      '确定要删除该任务吗？任务结果和已上传视频都会一起删除，且无法恢复。',
      '确认删除',
      {
        confirmButtonText: '确定',
        cancelButtonText: '取消',
        type: 'warning'
      }
    )

    loading.value = true
    await deleteTask(task.id)
    ElMessage.success('删除成功')

    if (taskId.value) {
      goBack()
      await refreshTasks()
    } else {
      await refreshTasks()
    }
  } catch (error) {
    if (error !== 'cancel') {
      ElMessage.error('删除失败')
    }
  } finally {
    loading.value = false
  }
}

function getStatusType(status: string): 'primary' | 'success' | 'warning' | 'danger' | 'info' {
  const statusMap: Record<string, 'primary' | 'success' | 'warning' | 'danger' | 'info'> = {
    pending: 'info',
    processing: 'primary',
    running: 'primary',
    completed: 'success',
    failed: 'danger',
    cancelled: 'warning'
  }
  return statusMap[status] || 'info'
}

function getStatusText(status: string): string {
  const statusMap: Record<string, string> = {
    pending: '等待中',
    processing: '分析中',
    running: '分析中',
    completed: '已完成',
    failed: '失败',
    cancelled: '已取消'
  }
  return statusMap[status] || status
}

function getProgressStatus(status?: TaskStatus): 'success' | 'exception' | 'warning' | undefined {
  if (status === 'completed') return 'success'
  if (status === 'failed') return 'exception'
  if (status === 'cancelled') return 'warning'
  return undefined
}

function formatDate(dateStr: string): string {
  if (!dateStr) return '-'
  const date = new Date(dateStr)
  return date.toLocaleString('zh-CN', {
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit'
  })
}

function formatDateTime(dateStr?: string): string {
  if (!dateStr) return '-'
  const date = new Date(dateStr)
  return date.toLocaleString('zh-CN', {
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit'
  })
}

function formatTimePoint(seconds?: number): string {
  if (seconds === undefined || seconds === null) return '-'
  const mins = Math.floor(seconds / 60)
  const secs = Math.floor(seconds % 60)
  return `${mins.toString().padStart(2, '0')}:${secs.toString().padStart(2, '0')}`
}

function formatDuration(seconds?: number): string {
  if (!seconds && seconds !== 0) return '-'
  if (seconds < 1) return `${(seconds * 1000).toFixed(0)}毫秒`
  if (seconds < 60) return `${seconds.toFixed(1)}秒`

  const mins = Math.floor(seconds / 60)
  const secs = seconds % 60
  if (seconds < 3600) return `${mins}分${secs.toFixed(0)}秒`

  const hours = Math.floor(seconds / 3600)
  const remainMins = Math.floor((seconds % 3600) / 60)
  return `${hours}时${remainMins}分`
}

function formatFileSize(bytes?: number): string {
  if (!bytes || bytes <= 0) return '-'

  const kb = 1024
  const mb = kb * 1024
  const gb = mb * 1024

  if (bytes >= gb) {
    return `${(bytes / gb).toFixed(2)} GB`
  }
  if (bytes >= mb) {
    return `${(bytes / mb).toFixed(1)} MB`
  }
  return `${(bytes / kb).toFixed(1)} KB`
}

// 播放指定分段
function playSegment(segment: TimeSegment) {
  const video = videoRef.value
  if (!video) return

  // 重置用户播放标记
  isUserPlaying.value = false
  isStartingSegmentPlayback.value = true

  // 设置当前播放的分段信息
  currentSegment.value = segment

  // 查找该分段属于哪个人脸
  const faceId = findFaceIdBySegment(segment)
  currentPlayingFaceId.value = faceId

  // 跳转到分段开始时间并播放
  video.currentTime = segment.start
  video.play().catch(err => {
    isStartingSegmentPlayback.value = false
    console.error('播放失败:', err)
    ElMessage.error('视频播放失败')
  })

  // 滚动到视频播放器位置
  scrollToVideoPlayer()
}

// 查找指定分段属于哪个人脸
function findFaceIdBySegment(segment: TimeSegment): string | null {
  if (!result.value) return null
  for (const faceResult of result.value.results) {
    if (faceResult.present_segments) {
      for (const seg of faceResult.present_segments) {
        if (seg.start === segment.start && seg.end === segment.end) {
          return faceResult.face_id
        }
      }
    }
  }
  return null
}

// 检查分段是否正在播放
function isSegmentPlaying(faceId: string, segment: TimeSegment): boolean {
  return currentPlayingFaceId.value === faceId &&
    currentSegment.value?.start === segment.start &&
    currentSegment.value?.end === segment.end
}

// 视频时间更新回调 - 用于段尾自动暂停
function onTimeUpdate() {
  const video = videoRef.value
  if (!video || !currentSegment.value) return

  // 如果用户手动点击了播放（isUserPlaying 为 true），不再自动暂停
  if (isUserPlaying.value) return

  const currentTime = video.currentTime
  const endTime = currentSegment.value.end
  const epsilon = 0.05 // 容差，秒

  // 如果当前时间已经超过分段结束时间（减去容差），自动暂停
  if (currentTime >= endTime - epsilon) {
    video.currentTime = endTime
    video.pause()
    clearSegmentPlaybackState()
  }
}

// 视频播放事件 - 检测用户手动播放
function onPlay() {
  if (isStartingSegmentPlayback.value) {
    isStartingSegmentPlayback.value = false
    return
  }

  // 用户手动点击播放，设置标记不再自动暂停
  isUserPlaying.value = true
}

// 视频暂停事件
function onPause() {
  // 用户手动暂停，重置标记（下次段尾仍可自动暂停）
  isUserPlaying.value = false
  isStartingSegmentPlayback.value = false
}

// 视频播放结束回调
function onVideoEnded() {
  // 播放结束后清除状态
  clearSegmentPlaybackState()
}

function clearSegmentPlaybackState() {
  currentSegment.value = null
  currentPlayingFaceId.value = null
  isUserPlaying.value = false
  isStartingSegmentPlayback.value = false
}

// 视频加载完成
function onVideoLoaded() {
  console.log('视频已加载')
}

// 视频加载错误
function onVideoError(e: Event) {
  const video = e.target as HTMLVideoElement
  console.error('视频加载错误:', video.error)
}

// 滚动到视频播放器位置
function scrollToVideoPlayer() {
  const container = videoContainerRef.value
  if (container) {
    container.scrollIntoView({ behavior: 'smooth', block: 'center' })
  } else {
    // fallback: 滚动到包含 video-player-card 的元素
    const videoCard = document.getElementById('video-player-card')
    if (videoCard) {
      videoCard.scrollIntoView({ behavior: 'smooth', block: 'center' })
    }
  }
}
</script>

<style scoped>
.task-result {
  width: 100%;
}

.task-result .task-list {
  width: 100%;
}

.task-list-card {
  width: 100%;
}

.page-header {
  margin-bottom: 24px;
}

.page-title {
  font-size: 18px;
  font-weight: 600;
}

.info-card,
.result-card,
.video-card {
  margin-bottom: 24px;
}

.card-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.card-header span {
  font-size: 16px;
  font-weight: 600;
}

.empty-tip {
  padding: 40px 0;
}

.pagination-container {
  display: flex;
  justify-content: center;
  margin-top: 16px;
}

.task-list-card {
  width: 100%;
  height: calc(100vh - 88px);
  display: flex;
  flex-direction: column;
}

.task-list-card :deep(.el-card__body) {
  flex: 1;
  display: flex;
  flex-direction: column;
  overflow: hidden;
  padding: 12px;
}

.task-list-card :deep(.el-table) {
  flex: 1;
}

/* 操作按钮不换行 */
.action-buttons {
  display: flex;
  align-items: center;
  gap: 4px;
}

.action-buttons .el-button {
  padding: 4px;
  margin: 0;
}

/* 进度单元格 - 统一居中 */
.progress-cell {
  display: flex;
  align-items: center;
  justify-content: center;
  position: relative;
  width: 100%;
  height: 100%;
}

/* 圆形进度条容器 */
.circle-progress {
  position: absolute;
}

/* 圆形进度条内文字（百分比） */
.progress-text {
  position: relative;
  z-index: 1;
  font-size: 9px;
  font-weight: 500;
  color: var(--el-color-primary);
}

/* 完成状态 - 绿色对勾 */
.complete-icon {
  font-size: 20px;
  color: var(--el-color-success);
}

/* 失败状态 - 红色叉号 */
.fail-icon {
  font-size: 20px;
  color: var(--el-color-danger);
}

/* 取消状态 - 警告图标 */
.cancel-icon {
  font-size: 20px;
  color: var(--el-color-warning);
}

/* 等待状态 - 横线 */
.pending-text {
  color: var(--el-color-info);
  font-size: 14px;
}

/* 详情页进度圆圈 */
.detail-progress {
  display: flex;
  align-items: center;
  justify-content: center;
}

.detail-progress :deep(.el-progress__text) {
  font-size: 18px !important;
  font-weight: 700;
}

.detail-progress :deep(.el-progress__text svg) {
  width: 22px;
  height: 22px;
  color: var(--el-color-success);
}

.status-alert {
  margin-top: 16px;
}

.detail-actions {
  margin-top: 16px;
  display: flex;
  justify-content: flex-end;
}

.summary-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
  gap: 16px;
  margin-bottom: 24px;
}

.summary-card {
  text-align: center;
}

.summary-value {
  font-size: 28px;
  font-weight: 700;
  color: var(--color-primary);
  line-height: 1.2;
}

.summary-label {
  margin-top: 8px;
  color: var(--color-text-secondary);
}

.segment-text {
  line-height: 1.6;
  color: var(--color-text-regular);
}

.segment-list {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
}

.segment-tag {
  cursor: pointer;
  transition: all 0.2s ease;
}

.segment-tag:hover {
  transform: scale(1.05);
}

.segment-active {
  background-color: var(--el-color-success-light-9);
  border-color: var(--el-color-success);
  color: var(--el-color-success);
}

.current-segment-hint {
  font-size: 12px;
  color: var(--el-color-success);
  margin-left: 12px;
}

.video-player {
  display: flex;
  justify-content: center;
}

.video-element {
  max-width: 100%;
  max-height: 500px;
  border-radius: 8px;
  background-color: #000;
}
</style>
