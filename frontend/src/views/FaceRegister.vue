<template>
  <div class="face-register">
    <el-card class="register-card">
      <template #header>
        <div class="card-header">
          <span>注册新人脸</span>
        </div>
      </template>

      <el-form
        ref="formRef"
        :model="form"
        :rules="rules"
        label-width="100px"
        @submit.prevent="handleSubmit"
      >
        <el-form-item label="人脸照片" required>
          <FaceUpload ref="faceUploadRef" @change="handleImageChange" />
        </el-form-item>

        <el-form-item label="姓名" prop="name">
          <el-input
            v-model="form.name"
            placeholder="请输入姓名"
            maxlength="50"
            show-word-limit
          />
        </el-form-item>

        <el-form-item label="备注">
          <el-input
            v-model="form.remark"
            type="textarea"
            placeholder="可选：添加备注信息"
            :rows="3"
            maxlength="200"
            show-word-limit
          />
        </el-form-item>

        <el-form-item>
          <el-button type="primary" :loading="loading" @click="handleSubmit">
            注册人脸
          </el-button>
          <el-button @click="handleReset">重置</el-button>
        </el-form-item>
      </el-form>
    </el-card>

    <!-- 已注册人脸列表 -->
    <el-card class="face-list-card">
      <template #header>
        <div class="card-header">
          <span>已注册人脸</span>
          <el-button type="primary" text @click="refreshFaces">
            <el-icon><Refresh /></el-icon>
            刷新
          </el-button>
        </div>
      </template>

      <el-table :data="faces" style="width: 100%" v-loading="loading">
        <el-table-column label="头像" width="80">
          <template #default="{ row }">
            <el-avatar :size="40" :src="row.image_url">
              {{ row.name?.charAt(0) }}
            </el-avatar>
          </template>
        </el-table-column>
        <el-table-column prop="name" label="姓名" min-width="120" />
        <el-table-column label="注册时间" min-width="180">
          <template #default="{ row }">
            {{ formatDate(row.created_at) }}
          </template>
        </el-table-column>
        <el-table-column label="操作" width="120" fixed="right">
          <template #default="{ row }">
            <el-button type="danger" text @click="handleDelete(row)">
              删除
            </el-button>
          </template>
        </el-table-column>
      </el-table>

      <div v-if="faces.length === 0 && !loading" class="empty-tip">
        <el-empty description="暂未注册任何人脸" />
      </div>
    </el-card>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import type { FormInstance, FormRules } from 'element-plus'
import { useAppStore } from '@/stores/app'
import FaceUpload from '@/components/FaceUpload.vue'
import type { FaceInfo } from '@/types'

const store = useAppStore()
const formRef = ref<FormInstance>()
const faceUploadRef = ref<InstanceType<typeof FaceUpload> | null>(null)

const loading = ref(false)
const selectedFile = ref<File | null>(null)

const form = ref({
  name: '',
  remark: ''
})

const rules: FormRules = {
  name: [
    { required: true, message: '请输入姓名', trigger: 'blur' },
    { min: 2, max: 50, message: '长度在 2 到 50 个字符', trigger: 'blur' }
  ]
}

// 计算属性
const faces = ref<FaceInfo[]>([])

onMounted(() => {
  refreshFaces()
})

async function refreshFaces() {
  loading.value = true
  try {
    await store.fetchFaces()
    faces.value = store.faces
  } catch (error) {
    console.error('获取人脸列表失败:', error)
  } finally {
    loading.value = false
  }
}

function handleImageChange(data: { file: File; base64: string } | null) {
  if (data) {
    selectedFile.value = data.file
  } else {
    selectedFile.value = null
  }
}

async function handleSubmit() {
  if (!faceUploadRef.value) {
    ElMessage.warning('请先上传人脸照片')
    return
  }

  const base64 = faceUploadRef.value.getBase64()
  if (!base64) {
    ElMessage.warning('请先上传人脸照片')
    return
  }

  const valid = await formRef.value?.validate().catch(() => false)
  if (!valid) return

  loading.value = true
  try {
    await store.addFace({
      name: form.value.name,
      image: base64,
      metadata: form.value.remark ? { remark: form.value.remark } : {}
    })
    ElMessage.success('人脸注册成功')
    handleReset()
    await refreshFaces()
  } catch (error) {
    ElMessage.error('注册失败，请重试')
  } finally {
    loading.value = false
  }
}

async function handleDelete(face: FaceInfo) {
  try {
    await ElMessageBox.confirm(
      `确定要删除 ${face.name} 的人脸数据吗？`,
      '确认删除',
      {
        confirmButtonText: '确定',
        cancelButtonText: '取消',
        type: 'warning'
      }
    )

    loading.value = true
    await store.removeFace(face.id)
    ElMessage.success('删除成功')
    await refreshFaces()
  } catch (error) {
    if (error !== 'cancel') {
      ElMessage.error('删除失败')
    }
  } finally {
    loading.value = false
  }
}

function handleReset() {
  form.value = { name: '', remark: '' }
  selectedFile.value = null
  faceUploadRef.value?.clear()
  formRef.value?.resetFields()
}

function formatDate(dateStr: string): string {
  if (!dateStr) return '-'
  const date = new Date(dateStr)
  return date.toLocaleString('zh-CN', {
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit'
  })
}
</script>

<style scoped>
.face-register {
  max-width: 1200px;
  margin: 0 auto;
}

.register-card {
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

.face-list-card {
  margin-top: 24px;
}

.empty-tip {
  padding: 40px 0;
}
</style>
