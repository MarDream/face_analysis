<template>
  <div class="face-upload">
    <el-upload
      class="avatar-uploader"
      action="#"
      :auto-upload="false"
      :show-file-list="false"
      :on-change="handleFileChange"
      accept="image/*"
      drag
    >
      <div v-if="imageUrl" class="preview-container">
        <img :src="imageUrl" class="preview-image" />
        <div class="preview-overlay">
          <el-icon class="preview-icon"><ZoomIn /></el-icon>
        </div>
      </div>
      <div v-else class="upload-placeholder">
        <el-icon class="upload-icon"><Plus /></el-icon>
        <div class="upload-text">拖拽或点击上传人脸照片</div>
        <div class="upload-hint">支持 JPG、PNG 格式，文件大小不超过 5MB</div>
      </div>
    </el-upload>

    <div v-if="imageUrl" class="upload-actions">
      <el-button type="danger" text @click="clearImage">
        <el-icon><Delete /></el-icon>
        移除照片
      </el-button>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref } from 'vue'
import { ElMessage } from 'element-plus'
import type { UploadFile } from 'element-plus'

const emit = defineEmits<{
  (e: 'change', data: { file: File; base64: string } | null): void
}>()

const imageUrl = ref<string>('')
const selectedFile = ref<File | null>(null)

function handleFileChange(uploadFile: UploadFile) {
  const file = uploadFile.raw
  if (!file) return

  // 验证文件类型
  if (!file.type.startsWith('image/')) {
    ElMessage.error('请上传图片文件')
    return
  }

  // 验证文件大小 (5MB)
  if (file.size > 5 * 1024 * 1024) {
    ElMessage.error('图片大小不能超过 5MB')
    return
  }

  // 读取文件并转换为 Base64
  const reader = new FileReader()
  reader.onload = (e) => {
    const base64 = e.target?.result as string
    imageUrl.value = base64 // 使用 Base64 作为预览图
    selectedFile.value = file
    emit('change', { file, base64 })
  }
  reader.onerror = () => {
    ElMessage.error('读取图片失败')
  }
  reader.readAsDataURL(file)
}

function clearImage() {
  if (imageUrl.value && imageUrl.value.startsWith('data:')) {
    // Base64 URL 不需要 revoke
  }
  imageUrl.value = ''
  selectedFile.value = null
  emit('change', null)
}

defineExpose({
  getFile: () => selectedFile.value,
  getBase64: () => imageUrl.value,
  clear: clearImage
})
</script>

<style scoped>
.face-upload {
  width: 100%;
}

.avatar-uploader {
  width: 100%;
}

.avatar-uploader :deep(.el-upload) {
  width: 100%;
  border: 2px dashed var(--color-border-base);
  border-radius: var(--radius-large);
  cursor: pointer;
  position: relative;
  overflow: hidden;
  transition: border-color 0.3s;
}

.avatar-uploader :deep(.el-upload:hover) {
  border-color: var(--color-primary);
}

.avatar-uploader :deep(.el-upload-dragger) {
  width: 100%;
  padding: 40px 20px;
  background-color: var(--color-bg-page);
}

.avatar-uploader :deep(.el-upload-dragger:hover) {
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
  position: relative;
  width: 100%;
  max-width: 400px;
  margin: 0 auto;
}

.preview-image {
  width: 100%;
  height: auto;
  max-height: 300px;
  object-fit: contain;
  border-radius: var(--radius-base);
}

.preview-overlay {
  position: absolute;
  top: 0;
  left: 0;
  width: 100%;
  height: 100%;
  background-color: rgba(0, 0, 0, 0.5);
  display: flex;
  align-items: center;
  justify-content: center;
  opacity: 0;
  transition: opacity 0.3s;
  border-radius: var(--radius-base);
}

.preview-container:hover .preview-overlay {
  opacity: 1;
}

.preview-icon {
  font-size: 32px;
  color: #fff;
}

.upload-actions {
  margin-top: 12px;
  text-align: center;
}
</style>
