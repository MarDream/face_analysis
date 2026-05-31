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

    <!-- 分析进度对话框 -->
    <el-dialog
      v-model="showProgress"
      title="分析进行中"
      :close-on-click-modal="false"
      :close-on-press-escape="false"
      :show-close="false"
      width="400px"
    >
      <div class="progress-content">
        <el-progress
          :percentage="progress"
          :status="progressStatus"
          :stroke-width="20"
          striped
          striped-flow
        />
        <p class="progress-text">{{ progressText }}</p>
      </div>
      <template #footer>
        <el-button @click="cancelAnalysis" :disabled="!currentTaskId">
          取消
        </el-button>
        <el-button
          type="primary"
          @click="viewResult"
          :disabled="progress < 100"
        >
          查看结果
        </el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted, onUnmounted } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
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

    // 3. 上传视频并创建分析任务
    const formData = new FormData()
    formData.append('file', selectedFile.value)
    const uploadRes = await uploadVideo({
      formData,
      faceIds: allFaceIds
    })

    if (!uploadRes.data) {
      throw new Error('视频上传或任务创建失败')
    }

    // 4. 显示进度
    currentTaskId.value = uploadRes.data.task_id
    showProgress.value = true
    progress.value = 0
    progressText.value = '正在初始化...'
    progressStatus.value = undefined
    startProgressCheck()
  } catch (error) {
    console.error('启动分析失败:', error)
    ElMessage.error('启动分析失败，请重试')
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

      if (task.status === 'completed') {
        progress.value = 100
        progressStatus.value = 'success'
        progressText.value = '分析完成！'
        stopProgressCheck()
      } else if (task.status === 'cancelled') {
        progressStatus.value = 'warning'
        progressText.value = '分析已取消'
        stopProgressCheck()
      } else if (task.status === 'failed') {
        progressStatus.value = 'exception'
        progressText.value = '分析失败'
        stopProgressCheck()
      } else if (task.status === 'processing' || task.status === 'running') {
        progressText.value = `正在分析... ${task.progress.toFixed(1)}%`
      }
    } catch (error) {
      console.error('获取任务状态失败:', error)
    }
  }, 1000)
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
    showProgress.value = false
    stopProgressCheck()
  } catch (error) {
    ElMessage.error('取消失败')
  }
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
</style>