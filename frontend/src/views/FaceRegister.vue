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
            name="register-name"
            placeholder="请输入姓名"
            maxlength="50"
            show-word-limit
          />
        </el-form-item>

        <el-form-item label="公司名称">
          <el-input
            v-model="form.company"
            name="register-company"
            placeholder="请输入公司名称（可选）"
            maxlength="200"
            show-word-limit
          />
        </el-form-item>

        <el-form-item label="手机号">
          <el-input
            v-model="form.phone"
            name="register-phone"
            placeholder="请输入手机号（可选）"
            maxlength="20"
          />
        </el-form-item>

        <el-form-item label="备注">
          <el-input
            v-model="form.remark"
            name="register-remark"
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
          <div class="header-actions">
            <el-input
              v-model="searchKeyword"
              name="register-search"
              placeholder="搜索姓名/公司/手机号"
              clearable
              style="width: 240px; margin-right: 12px"
              @input="handleSearch"
            >
              <template #prefix>
                <el-icon><Search /></el-icon>
              </template>
            </el-input>
            <el-button type="primary" text @click="refreshFaces">
              <el-icon><Refresh /></el-icon>
              刷新
            </el-button>
          </div>
        </div>
      </template>

      <el-table :data="faces" style="width: 100%" v-loading="loading">
        <el-table-column label="头像" width="70">
          <template #default="{ row }">
            <el-avatar :size="40" :src="row.image_url">
              {{ row.name?.charAt(0) }}
            </el-avatar>
          </template>
        </el-table-column>
        <el-table-column prop="name" label="姓名" min-width="100" />
        <el-table-column prop="company" label="公司" min-width="150" />
        <el-table-column prop="phone" label="手机号" min-width="120" />
        <el-table-column label="收藏" width="70" align="center">
          <template #default="{ row }">
            <el-icon
              :class="['favorite-icon', { active: row.is_favorite }]"
              @click="toggleFavorite(row)"
            >
              <StarFilled v-if="row.is_favorite" />
              <Star v-else />
            </el-icon>
          </template>
        </el-table-column>
        <el-table-column label="注册时间" min-width="160">
          <template #default="{ row }">
            {{ formatDate(row.created_at) }}
          </template>
        </el-table-column>
        <el-table-column label="操作" width="80" fixed="right" align="center">
          <template #default="{ row }">
            <el-popconfirm
              title="确定要删除这个人脸吗？"
              @confirm="handleDelete(row)"
            >
              <template #reference>
                <el-button type="danger" text size="small">
                  <el-icon><Delete /></el-icon>
                </el-button>
              </template>
            </el-popconfirm>
          </template>
        </el-table-column>
      </el-table>

      <!-- 分页 -->
      <div class="pagination-wrapper" v-if="total > 0">
        <el-pagination
          v-model:current-page="currentPage"
          v-model:page-size="pageSize"
          :total="total"
          :page-sizes="[10, 20, 50, 100]"
          layout="total, sizes, prev, pager, next, jumper"
          @size-change="handleSizeChange"
          @current-change="handlePageChange"
        />
      </div>

      <div v-if="faces.length === 0 && !loading" class="empty-tip">
        <el-empty description="暂未注册任何人脸" />
      </div>
    </el-card>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted } from 'vue'
import { ElMessage } from 'element-plus'
import { Search, Refresh, Delete, Star, StarFilled } from '@element-plus/icons-vue'
import type { FormInstance, FormRules } from 'element-plus'
import { useAppStore } from '@/stores/app'
import FaceUpload from '@/components/FaceUpload.vue'
import { getFaceList, toggleFaceFavorite } from '@/api/face'
import type { FaceInfo } from '@/types'

const store = useAppStore()
const formRef = ref<FormInstance>()
const faceUploadRef = ref<InstanceType<typeof FaceUpload> | null>(null)

const loading = ref(false)
const selectedFile = ref<File | null>(null)

// 搜索和分页
const searchKeyword = ref('')
const currentPage = ref(1)
const pageSize = ref(20)
const total = ref(0)

const form = ref({
  name: '',
  company: '',
  phone: '',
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
    const res = await getFaceList({
      keyword: searchKeyword.value || undefined,
      page: currentPage.value,
      page_size: pageSize.value,
      order_by: 'created_at',
      order_desc: true
    })
    if (res) {
      faces.value = res.items || []
      total.value = res.total || 0
    }
  } catch (error) {
    console.error('获取人脸列表失败:', error)
  } finally {
    loading.value = false
  }
}

function handleSearch() {
  currentPage.value = 1
  refreshFaces()
}

function handlePageChange(page: number) {
  currentPage.value = page
  refreshFaces()
}

function handleSizeChange(size: number) {
  pageSize.value = size
  currentPage.value = 1
  refreshFaces()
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
      company: form.value.company || undefined,
      phone: form.value.phone || undefined,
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

async function toggleFavorite(face: FaceInfo) {
  try {
    await toggleFaceFavorite(face.id, !face.is_favorite)
    face.is_favorite = !face.is_favorite
    ElMessage.success(face.is_favorite ? '已收藏' : '已取消收藏')
  } catch (error) {
    ElMessage.error('操作失败')
  }
}

async function handleDelete(face: FaceInfo) {
  try {
    loading.value = true
    await store.removeFace(face.id)
    ElMessage.success('删除成功')
    await refreshFaces()
  } catch (error) {
    ElMessage.error('删除失败')
  } finally {
    loading.value = false
  }
}

function handleReset() {
  form.value = { name: '', company: '', phone: '', remark: '' }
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
  max-width: 1400px;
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

.header-actions {
  display: flex;
  align-items: center;
}

.face-list-card {
  margin-top: 24px;
}

.pagination-wrapper {
  display: flex;
  justify-content: flex-end;
  margin-top: 16px;
}

.favorite-icon {
  font-size: 18px;
  color: #c0c4cc;
  cursor: pointer;
  transition: color 0.2s;
}

.favorite-icon:hover {
  color: #f6c23c;
}

.favorite-icon.active {
  color: #f6c23c;
}

.empty-tip {
  padding: 40px 0;
}
</style>
