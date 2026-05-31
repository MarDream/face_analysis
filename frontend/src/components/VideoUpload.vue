<template>
  <div class="video-upload">
    <el-upload
      class="video-uploader"
      action="#"
      :auto-upload="false"
      :show-file-list="false"
      :on-change="handleFileChange"
      accept="video/*"
      drag
    >
      <div v-if="videoUrl" class="preview-container">
        <video :src="videoUrl" class="preview-video" controls />
        <div class="video-info">
          <span class="video-name">{{ videoName }}</span>
          <span class="video-size">{{ formatFileSize(videoSize) }}</span>
        </div>
      </div>
      <div v-else class="upload-placeholder">
        <el-icon class="upload-icon"><VideoCamera /></el-icon>
        <div class="upload-text">拖拽或点击上传视频文件</div>
        <div class="upload-hint">支持 MP4、AVI、MOV 格式，文件大小不超过 500MB</div>
      </div>
    </el-upload>

    <div v-if="videoUrl" class="upload-actions">
      <el-button type="danger" text @click="clearVideo">
        <el-icon><Delete /></el-icon>
        移除视频
      </el-button>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref } from 'vue'
import { ElMessage } from 'element-plus'
import type { UploadFile } from 'element-plus'

const emit = defineEmits<{
  (e: 'change', file: File | null): void
}>()

const videoUrl = ref<string>('')
const videoName = ref<string>('')
const videoSize = ref<number>(0)
const selectedFile = ref<File | null>(null)

function handleFileChange(uploadFile: UploadFile) {
  const file = uploadFile.raw
  if (!file) return

  // 验证文件类型
  if (!file.type.startsWith('video/')) {
    ElMessage.error('请上传视频文件')
    return
  }

  // 验证文件大小 (500MB)
  if (file.size > 500 * 1024 * 1024) {
    ElMessage.error('视频大小不能超过 500MB')
    return
  }

  selectedFile.value = file
  videoName.value = file.name
  videoSize.value = file.size
  videoUrl.value = URL.createObjectURL(file)
  emit('change', file)
}

function clearVideo() {
  if (videoUrl.value) {
    URL.revokeObjectURL(videoUrl.value)
  }
  videoUrl.value = ''
  videoName.value = ''
  videoSize.value = 0
  selectedFile.value = null
  emit('change', null)
}

function formatFileSize(bytes: number): string {
  if (bytes === 0) return '0 B'
  const k = 1024
  const sizes = ['B', 'KB', 'MB', 'GB']
  const i = Math.floor(Math.log(bytes) / Math.log(k))
  return parseFloat((bytes / Math.pow(k, i)).toFixed(2)) + ' ' + sizes[i]
}

defineExpose({
  getFile: () => selectedFile.value,
  clear: clearVideo
})
</script>

<style scoped>
.video-upload {
  width: 100%;
}

.video-uploader {
  width: 100%;
}

.video-uploader :deep(.el-upload) {
  width: 100%;
  border: 2px dashed var(--color-border-base);
  border-radius: var(--radius-large);
  cursor: pointer;
  position: relative;
  overflow: hidden;
  transition: border-color 0.3s;
}

.video-uploader :deep(.el-upload:hover) {
  border-color: var(--color-primary);
}

.video-uploader :deep(.el-upload-dragger) {
  width: 100%;
  padding: 40px 20px;
  background-color: var(--color-bg-page);
}

.video-uploader :deep(.el-upload-dragger:hover) {
  background-color: var(--color-border-extra-light);
}

.upload-placeholder {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 12px;
}

.upload-icon {
  font-size: 48px;
  color: var(--color-text-placeholder);
}

.upload-text {
  font-size: var(--font-size-medium);
  color: var(--color-text-regular);
}

.upload-hint {
  font-size: var(--font-size-small);
  color: var(--color-text-secondary);
}

.preview-container {
  width: 100%;
  max-width: 600px;
  margin: 0 auto;
}

.preview-video {
  width: 100%;
  max-height: 300px;
  border-radius: var(--radius-base);
  background-color: #000;
}

.video-info {
  margin-top: 12px;
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 8px 12px;
  background-color: var(--color-border-extra-light);
  border-radius: var(--radius-base);
}

.video-name {
  font-size: var(--font-size-base);
  color: var(--color-text-primary);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  flex: 1;
  margin-right: 16px;
}

.video-size {
  font-size: var(--font-size-small);
  color: var(--color-text-secondary);
  white-space: nowrap;
}

.upload-actions {
  margin-top: 12px;
  text-align: center;
}
</style>
