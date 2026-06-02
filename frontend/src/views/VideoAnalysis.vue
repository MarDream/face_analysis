<template>
  <div class="video-analysis">
    <el-card class="upload-card">
      <template #header>
        <div class="card-header">
          <span>上传视频</span>
        </div>
      </template>

      <VideoUpload ref="videoUploadRef" @change="handleVideoChange" />
    </el-card>

    <!-- 已注册人脸选择 -->
    <el-card class="face-select-card">
      <template #header>
        <div class="card-header">
          <span>选择已注册人脸</span>
          <el-button type="primary" text @click="refreshFaces">
            <el-icon><Refresh /></el-icon>
            刷新
          </el-button>
        </div>
      </template>

      <div v-if="faces.length === 0" class="empty-tip">
        <el-empty description="暂未注册人脸">
          <el-button type="primary" @click="goToRegister">去注册</el-button>
        </el-empty>
      </div>

      <div v-else class="face-grid">
        <div
          v-for="face in faces"
          :key="face.id"
          class="face-item"
          :class="{ selected: selectedFaceIds.includes(face.id) }"
          @click="toggleFace(face.id)"
        >
          <el-avatar :size="64" :src="face.image_url">
            {{ face.name?.charAt(0) }}
          </el-avatar>
          <div class="face-name">{{ face.name }}</div>
          <el-icon v-if="selectedFaceIds.includes(face.id)" class="check-icon">
            <CircleCheck />
          </el-icon>
        </div>
      </div>
    </el-card>

    <!-- 临时上传人脸 -->
    <el-card class="temp-face-card">
      <template #header>
        <div class="card-header">
          <span>临时上传人脸</span>
          <el-button type="info" text @click="clearTempFaces">
            <el-icon><Delete /></el-icon>
            清空
          </el-button>
        </div>
      </template>

      <div class="temp-face-upload">
        <div class="upload-area" @click="triggerTempUpload">
          <el-icon class="upload-icon"><UploadFilled /></el-icon>
          <div class="upload-text">点击上传人脸照片</div>
          <div class="upload-hint">支持 JPG、PNG 格式</div>
          <input
            ref="tempFileInput"
            type="file"
            accept="image/*"
            style="display: none"
            @change="handleTempFileChange"
          />
        </div>

        <div class="temp-faces-grid" v-if="tempFaces.length > 0">
          <div
            v-for="(temp, index) in tempFaces"
            :key="index"
            class="face-item"
            :class="{ selected: temp.selected }"
            @click="toggleTempFace(index)"
          >
            <el-avatar :size="64" :src="temp.preview" shape="square" />
            <div class="face-name">{{ temp.name }}</div>
            <el-icon v-if="temp.selected" class="check-icon">
              <CircleCheck />
            </el-icon>
            <el-icon class="remove-icon" @click.stop="removeTempFace(index)">
              <Close />
            </el-icon>
          </div>
        </div>

        <div v-if="tempFaces.length === 0" class="empty-hint">
          上传临时人脸将仅用于本次分析，不会保存到人脸库
        </div>
      </div>
    </el-card>

    <div class="action-bar">
      <el-button
        type="primary"
        size="large"
        :loading="loading"
        :disabled="!canSubmit"
        @click="startAnalysis"
      >
        <el-icon><VideoPlay /></el-icon>
        开始分析
      </el-button>
      <el-button size="large" @click="handleReset">重置</el-button>
    </div>

    <!-- 分析进度对话框 - 时间轴版本 -->
    <el-dialog
      v-model="showProgress"
      title="视频分析"
      :close-on-click-modal="false"
      :close-on-press-escape="false"
      :show-close="true"
      width="600px"
      @close="handleDialogClose"
    >
      <div class="timeline-container">
        <!-- 时间轴步骤 -->
        <el-steps :active="currentStep" finish-status="success" align-center>
          <el-step title="上传视频" :description="stepDescriptions.upload" />
          <el-step title="创建任务" :description="stepDescriptions.create" />
          <el-step title="人脸检测" :description="stepDescriptions.detect" />
          <el-step title="特征比对" :description="stepDescriptions.match" />
          <el-step title="时序分析" :description="stepDescriptions.analyze" />
        </el-steps>

        <!-- 视频预览缩略图 -->
        <div class="video-preview" v-if="videoPreviewUrl">
          <div class="preview-wrapper">
            <video :src="videoPreviewUrl" muted autoplay loop></video>
            <div class="video-duration" v-if="videoDuration">
              {{ formatDuration(videoDuration) }}
            </div>
          </div>
        </div>

        <!-- 进度信息卡 -->
        <div class="progress-card">
          <div class="progress-header">
            <span class="progress-title">{{ progressTitle }}</span>
            <el-tag :type="statusTagType" size="small">{{ statusText }}</el-tag>
          </div>

          <div class="progress-body">
            <div class="progress-bar-wrapper">
              <el-progress
                :percentage="progress"
                :status="progressStatus"
                :stroke-width="12"
                striped
                striped-flow
                :duration="10"
              />
            </div>
            <div class="progress-stats">
              <div class="stat-item">
                <span class="stat-label">分析进度</span>
                <span class="stat-value">{{ progress.toFixed(1) }}%</span>
              </div>
              <div class="stat-item" v-if="elapsedTime">
                <span class="stat-label">已用时间</span>
                <span class="stat-value">{{ formatDuration(elapsedTime) }}</span>
              </div>
              <div class="stat-item" v-if="estimatedTime">
                <span class="stat-label">预计剩余</span>
                <span class="stat-value">{{ formatDuration(estimatedTime) }}</span>
              </div>
            </div>
          </div>

          <div class="progress-detail" v-if="currentStageInfo">
            <el-icon class="detail-icon"><InfoFilled /></el-icon>
            <span>{{ currentStageInfo }}</span>
          </div>
        </div>

        <!-- 人脸检测状态 -->
        <div class="face-status" v-if="detectedFaces.length > 0">
          <div class="face-status-title">
            <el-icon><User /></el-icon>
            <span>已识别到 {{ detectedFaces.length }} 个人脸</span>
          </div>
          <div class="face-avatars">
            <div
              v-for="face in detectedFaces"
              :key="face.faceId"
              class="face-avatar-item"
            >
              <el-avatar :size="36" :src="face.imageUrl">
                {{ face.name?.charAt(0) || '?' }}
              </el-avatar>
              <span class="face-avatar-name">{{ face.name || '未知' }}</span>
            </div>
          </div>
        </div>
      </div>

      <template #footer>
        <div class="dialog-footer">
          <el-button @click="goToTaskList" type="info" plain>
            <el-icon><List /></el-icon>
            任务列表
          </el-button>
          <div class="footer-right">
            <el-button @click="cancelAnalysis" :disabled="!canCancel">
              取消
            </el-button>
            <el-button
              type="primary"
              @click="viewResult"
              :disabled="progress < 100"
            >
              查看结果
            </el-button>
          </div>
        </div>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted, onUnmounted } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { InfoFilled, User, List, CircleCheck } from '@element-plus/icons-vue'
import { useAppStore } from '@/stores/app'
import VideoUpload from '@/components/VideoUpload.vue'
import { uploadVideo, registerTempFace } from '@/api/video'
import { getTask, cancelTask } from '@/api/task'
import type { FaceInfo } from '@/types'

const router = useRouter()
const store = useAppStore()
const videoUploadRef = ref<InstanceType<typeof VideoUpload> | null>(null)
const tempFileInput = ref<HTMLInputElement | null>(null)

const loading = ref(false)
const selectedFile = ref<File | null>(null)
const selectedFaceIds = ref<string[]>([])
const faces = ref<FaceInfo[]>([])

// 临时人脸
interface TempFace {
  id: string
  name: string
  file: File
  preview: string
  selected: boolean
}
const tempFaces = ref<TempFace[]>([])

// 进度相关
const showProgress = ref(false)
const progress = ref(0)
const progressText = ref('准备中...')
const progressStatus = ref<'success' | 'exception' | 'warning' | undefined>(undefined)
const currentTaskId = ref<string | null>(null)
let progressTimer: number | null = null

// 时间轴相关
const currentStep = ref(0)
const videoPreviewUrl = ref<string | null>(null)
const videoDuration = ref<number>(0)
const startTime = ref<number>(0)
const elapsedTime = ref<number>(0)
const estimatedTime = ref<number>(0)
const currentStageInfo = ref<string>('')

// 已检测到的人脸
interface DetectedFace {
  faceId: string
  name: string
  imageUrl?: string
}
const detectedFaces = ref<DetectedFace[]>([])

// 步骤描述
const stepDescriptions = ref({
  upload: '等待开始',
  create: '等待中',
  detect: '等待中',
  match: '等待中',
  analyze: '等待中'
})

// 进度标题
const progressTitle = computed(() => {
  switch (currentStep.value) {
    case 0: return '准备上传视频'
    case 1: return '正在创建分析任务'
    case 2: return '正在检测人脸'
    case 3: return '正在比对特征'
    case 4: return '正在进行时序分析'
    default: return '分析中'
  }
})

// 状态标签类型
const statusTagType = computed(() => {
  if (progress.value >= 100) return 'success'
  if (progressStatus.value === 'exception') return 'danger'
  if (progressStatus.value === 'warning') return 'warning'
  return 'primary'
})

// 状态文本
const statusText = computed(() => {
  if (progress.value >= 100) return '已完成'
  if (progressStatus.value === 'exception') return '失败'
  if (progressStatus.value === 'warning') return '已取消'
  return '处理中'
})

// 是否可取消
const canCancel = computed(() => {
  return currentTaskId.value && progress.value < 100 && progressStatus.value !== 'warning'
})

// 计算属性
const canSubmit = computed(() => {
  const hasRegistered = selectedFaceIds.value.length > 0
  const hasTemp = tempFaces.value.some(t => t.selected)
  return selectedFile.value && (hasRegistered || hasTemp)
})

onMounted(() => {
  refreshFaces()
})

onUnmounted(() => {
  stopProgressCheck()
})

async function refreshFaces() {
  try {
    await store.fetchFaces()
    faces.value = store.faces
  } catch (error) {
    console.error('获取人脸列表失败:', error)
  }
}

function handleVideoChange(file: File | null) {
  selectedFile.value = file
}

function toggleFace(faceId: string) {
  const index = selectedFaceIds.value.indexOf(faceId)
  if (index === -1) {
    selectedFaceIds.value.push(faceId)
  } else {
    selectedFaceIds.value.splice(index, 1)
  }
}

// 临时人脸上传
function triggerTempUpload() {
  tempFileInput.value?.click()
}

async function handleTempFileChange(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  if (!file) return

  // 生成预览
  const reader = new FileReader()
  reader.onload = (e) => {
    const preview = e.target?.result as string

    // 临时人脸自动生成名称
    const tempName = `临时人脸${tempFaces.value.length + 1}`

    tempFaces.value.push({
      id: `temp_${Date.now()}_${Math.random().toString(36).substr(2, 9)}`,
      name: tempName,
      file,
      preview,
      selected: true // 默认选中
    })

    // 清空 input 以便重复选择同一文件
    input.value = ''
  }
  reader.readAsDataURL(file)
}

function toggleTempFace(index: number) {
  tempFaces.value[index].selected = !tempFaces.value[index].selected
}

function removeTempFace(index: number) {
  tempFaces.value.splice(index, 1)
}

function clearTempFaces() {
  tempFaces.value = []
}

function goToRegister() {
  router.push('/register')
}

async function startAnalysis() {
  if (!selectedFile.value) {
    ElMessage.warning('请先上传视频')
    return
  }

  const hasRegistered = selectedFaceIds.value.length > 0
  const hasTemp = tempFaces.value.some(t => t.selected)

  if (!hasRegistered && !hasTemp) {
    ElMessage.warning('请选择已注册人脸或上传临时人脸')
    return
  }

  loading.value = true
  try {
    // 1. 处理临时人脸
    const tempFaceIds: string[] = []
    for (const temp of tempFaces.value.filter(t => t.selected)) {
      const faceId = await registerTempFace(temp.name, temp.file)
      tempFaceIds.push(faceId)
    }

    // 2. 合并人脸 ID
    const allFaceIds = [...selectedFaceIds.value, ...tempFaceIds]

    // 3. 创建视频预览 URL
    videoPreviewUrl.value = URL.createObjectURL(selectedFile.value)

    // 获取视频时长
    const videoEl = document.createElement('video')
    videoEl.src = videoPreviewUrl.value
    await new Promise<void>((resolve) => {
      videoEl.onloadedmetadata = () => {
        videoDuration.value = videoEl.duration
        resolve()
      }
    })

    // 4. 上传视频并创建分析任务
    const formData = new FormData()
    formData.append('file', selectedFile.value)
    const uploadRes = await uploadVideo({
      formData,
      faceIds: allFaceIds
    })

    if (!uploadRes.data) {
      throw new Error('视频上传或任务创建失败')
    }

    // 5. 保存任务 ID 到 store 以便在任务列表中继续监控
    currentTaskId.value = uploadRes.data.task_id
    const now = new Date().toISOString()
    store.currentTask = {
      id: currentTaskId.value,
      status: 'pending',
      progress: 0,
      created_at: now,
      updated_at: now,
      face_ids: allFaceIds
    }

    // 6. 重置时间轴状态
    currentStep.value = 0
    stepDescriptions.value = {
      upload: '已完成',
      create: '处理中',
      detect: '等待中',
      match: '等待中',
      analyze: '等待中'
    }
    detectedFaces.value = []
    startTime.value = Date.now()
    elapsedTime.value = 0
    estimatedTime.value = 0
    currentStageInfo.value = '正在创建分析任务...'

    // 7. 显示进度
    showProgress.value = true
    progress.value = 0
    progressText.value = '正在初始化...'
    progressStatus.value = undefined
    startProgressCheck()
  } catch (error) {
    console.error('启动分析失败:', error)
    ElMessage.error('启动分析失败，请重试')
    // 清理预览 URL
    if (videoPreviewUrl.value) {
      URL.revokeObjectURL(videoPreviewUrl.value)
      videoPreviewUrl.value = null
    }
  } finally {
    loading.value = false
  }
}

function startProgressCheck() {
  stopProgressCheck()
  progressTimer = window.setInterval(async () => {
    if (!currentTaskId.value) return

    try {
      const res = await getTask(currentTaskId.value)
      if (!res.data) return

      const task = res.data
      progress.value = task.progress
      store.currentTask = task

      // 计算已用时间
      if (startTime.value > 0) {
        elapsedTime.value = (Date.now() - startTime.value) / 1000
        // 估算剩余时间
        if (task.progress > 5 && task.progress < 100) {
          const totalEstimated = (elapsedTime.value / task.progress) * 100
          estimatedTime.value = Math.max(0, totalEstimated - elapsedTime.value)
        }
      }

      // 更新当前步骤和描述
      updateTimelineStep(task)

      if (task.status === 'completed') {
        progress.value = 100
        progressStatus.value = 'success'
        progressText.value = '分析完成！'
        currentStageInfo.value = '分析已完成，可以查看结果'
        currentStep.value = 4
        stepDescriptions.value = {
          upload: '已完成',
          create: '已完成',
          detect: '已完成',
          match: '已完成',
          analyze: '已完成'
        }
        stopProgressCheck()
        // 自动跳转到结果页面（可选）
        // 清理预览 URL 但保留任务 ID
        cleanupVideoPreview()
      } else if (task.status === 'cancelled') {
        progressStatus.value = 'warning'
        progressText.value = '分析已取消'
        currentStageInfo.value = '任务已取消'
        stopProgressCheck()
      } else if (task.status === 'failed') {
        progressStatus.value = 'exception'
        progressText.value = '分析失败'
        currentStageInfo.value = task.error_message || '分析过程中出现错误'
        stopProgressCheck()
      } else if (task.status === 'processing' || task.status === 'running') {
        progressText.value = `正在分析... ${task.progress.toFixed(1)}%`
      } else if (task.status === 'pending') {
        progressText.value = '等待开始...'
        currentStageInfo.value = '任务已创建，等待系统调度'
      }
    } catch (error) {
      console.error('获取任务状态失败:', error)
    }
  }, 1000)
}

function updateTimelineStep(task: any) {
  const progressValue = task.progress
  const newStep = Math.min(4, Math.floor(progressValue / 20))
  currentStep.value = newStep

  if (progressValue < 20) {
    currentStageInfo.value = '正在创建分析任务...'
    stepDescriptions.value = {
      upload: '已完成',
      create: '处理中',
      detect: '等待中',
      match: '等待中',
      analyze: '等待中'
    }
  } else if (progressValue < 40) {
    currentStageInfo.value = '正在检测视频中的人脸...'
    stepDescriptions.value = {
      upload: '已完成',
      create: '已完成',
      detect: '处理中',
      match: '等待中',
      analyze: '等待中'
    }
  } else if (progressValue < 60) {
    currentStageInfo.value = '正在提取人脸特征...'
    stepDescriptions.value = {
      upload: '已完成',
      create: '已完成',
      detect: '已完成',
      match: '处理中',
      analyze: '等待中'
    }
  } else if (progressValue < 80) {
    currentStageInfo.value = '正在与目标人脸进行比对...'
    stepDescriptions.value = {
      upload: '已完成',
      create: '已完成',
      detect: '已完成',
      match: '已完成',
      analyze: '处理中'
    }
  } else if (progressValue < 100) {
    currentStageInfo.value = '正在进行时序分析和段合并...'
    stepDescriptions.value = {
      upload: '已完成',
      create: '已完成',
      detect: '已完成',
      match: '已完成',
      analyze: '处理中'
    }
  }
}

function cleanupVideoPreview() {
  if (videoPreviewUrl.value) {
    // 保留 URL 直到对话框关闭，方便用户回看
  }
}

function goToTaskList() {
  // 保存当前任务 ID 到 store，以便在任务列表中标记
  if (currentTaskId.value) {
    showProgress.value = false
    // 跳转到任务列表
    router.push('/tasks')
  }
}

function handleDialogClose(done: () => void) {
  // 如果任务还在进行中，提示用户
  if (currentTaskId.value && progress.value < 100 && progressStatus.value !== 'warning') {
    ElMessage.info('分析任务在后台继续运行，可在任务列表查看进度')
  }
  done()
}

function stopProgressCheck() {
  if (progressTimer) {
    clearInterval(progressTimer)
    progressTimer = null
  }
}

async function cancelAnalysis() {
  if (!currentTaskId.value) return

  try {
    await cancelTask(currentTaskId.value)
    ElMessage.success('已取消分析')
    progressStatus.value = 'warning'
    progressText.value = '分析已取消'
    currentStageInfo.value = '任务已取消，可关闭窗口'
    stopProgressCheck()
    // 清理预览 URL
    if (videoPreviewUrl.value) {
      URL.revokeObjectURL(videoPreviewUrl.value)
      videoPreviewUrl.value = null
    }
  } catch (error) {
    ElMessage.error('取消失败')
  }
}

function formatDuration(seconds: number): string {
  if (seconds < 60) {
    return `${Math.floor(seconds)}秒`
  }
  const mins = Math.floor(seconds / 60)
  const secs = Math.floor(seconds % 60)
  return `${mins}分${secs}秒`
}

function viewResult() {
  if (currentTaskId.value) {
    router.push(`/result/${currentTaskId.value}`)
  }
}

function handleReset() {
  selectedFile.value = null
  selectedFaceIds.value = []
  tempFaces.value = []
  videoUploadRef.value?.clear()
}
</script>

<style scoped>
.video-analysis {
  width: 100%;
}

.upload-card,
.face-select-card,
.temp-face-card {
  margin-bottom: 16px;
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

.face-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(120px, 1fr));
  gap: 16px;
  padding: 16px 0;
}

.face-item {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 8px;
  padding: 12px;
  border: 2px solid transparent;
  border-radius: 10px;
  cursor: pointer;
  transition: all 0.3s;
  position: relative;
}

.face-item:hover {
  background-color: #f5f7fa;
  border-color: #e4e7ed;
}

.face-item.selected {
  background-color: #ecf5ff;
  border-color: #409eff;
}

.face-name {
  font-size: 13px;
  color: #303133;
  text-align: center;
  max-width: 100px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.check-icon {
  position: absolute;
  top: 4px;
  right: 4px;
  font-size: 18px;
  color: #409eff;
}

.remove-icon {
  position: absolute;
  top: 4px;
  right: 4px;
  font-size: 14px;
  color: #909399;
  cursor: pointer;
}

.remove-icon:hover {
  color: #f56c6c;
}

/* 临时人脸上传区域 */
.temp-face-upload {
  padding: 12px 0;
}

.upload-area {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  padding: 24px;
  border: 2px dashed #dcdfe6;
  border-radius: 8px;
  cursor: pointer;
  transition: all 0.3s;
  margin-bottom: 16px;
}

.upload-area:hover {
  border-color: #409eff;
  background-color: #f5f7fa;
}

.upload-icon {
  font-size: 32px;
  color: #909399;
  margin-bottom: 8px;
}

.upload-text {
  font-size: 14px;
  color: #303133;
  margin-bottom: 4px;
}

.upload-hint {
  font-size: 12px;
  color: #909399;
}

.temp-faces-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(100px, 1fr));
  gap: 12px;
  margin-top: 16px;
}

.empty-hint {
  text-align: center;
  color: #909399;
  font-size: 13px;
  padding: 16px;
  background-color: #f5f7fa;
  border-radius: 4px;
}

.action-bar {
  display: flex;
  justify-content: center;
  gap: 16px;
  padding: 24px 0;
}

.progress-content {
  text-align: center;
  padding: 20px 0;
}

.progress-text {
  margin-top: 16px;
  color: #606266;
}

/* 时间轴动画 */
.timeline-container {
  padding: 10px 0;
}

.video-preview {
  margin: 20px auto;
  max-width: 300px;
}

.preview-wrapper {
  position: relative;
  border-radius: 8px;
  overflow: hidden;
  background: #000;
}

.preview-wrapper video {
  width: 100%;
  display: block;
  max-height: 180px;
  object-fit: contain;
}

.video-duration {
  position: absolute;
  bottom: 8px;
  right: 8px;
  background: rgba(0, 0, 0, 0.7);
  color: #fff;
  padding: 2px 8px;
  border-radius: 4px;
  font-size: 12px;
}

.progress-card {
  background: #f5f7fa;
  border-radius: 8px;
  padding: 16px;
  margin: 16px 0;
}

.progress-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 12px;
}

.progress-title {
  font-size: 15px;
  font-weight: 600;
  color: #303133;
}

.progress-body {
  margin-bottom: 8px;
}

.progress-bar-wrapper {
  margin-bottom: 12px;
}

.progress-stats {
  display: flex;
  justify-content: space-around;
  gap: 16px;
}

.stat-item {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 4px;
}

.stat-label {
  font-size: 12px;
  color: #909399;
}

.stat-value {
  font-size: 14px;
  font-weight: 600;
  color: #409eff;
}

.progress-detail {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 12px;
  background: #ecf5ff;
  border-radius: 4px;
  font-size: 13px;
  color: #409eff;
}

.detail-icon {
  flex-shrink: 0;
}

.face-status {
  margin-top: 16px;
  padding: 12px;
  background: #f0f9eb;
  border-radius: 8px;
}

.face-status-title {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 14px;
  color: #67c23a;
  margin-bottom: 12px;
}

.face-avatars {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
}

.face-avatar-item {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 4px;
}

.face-avatar-name {
  font-size: 11px;
  color: #606266;
  max-width: 60px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.dialog-footer {
  display: flex;
  justify-content: space-between;
  align-items: center;
  width: 100%;
}

.footer-right {
  display: flex;
  gap: 12px;
}
</style>