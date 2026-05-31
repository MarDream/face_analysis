<template>
  <div class="face-management">
    <el-card class="face-list-card">
      <template #header>
        <div class="card-header">
          <span>人脸管理</span>
          <el-button type="primary" text @click="refreshFaces">
            <el-icon><Refresh /></el-icon>
            刷新
          </el-button>
        </div>
      </template>

      <!-- 搜索表单 -->
      <el-form :inline="true" :model="searchForm" class="search-form">
        <el-form-item label="姓名">
          <el-input
            v-model="searchForm.name"
            placeholder="请输入姓名"
            clearable
            @keyup.enter="handleSearch"
          />
        </el-form-item>
        <el-form-item label="注册时间">
          <el-date-picker
            v-model="searchForm.dateRange"
            type="daterange"
            range-separator="至"
            start-placeholder="开始日期"
            end-placeholder="结束日期"
            value-format="YYYY-MM-DD"
            @change="handleSearch"
          />
        </el-form-item>
        <el-form-item>
          <el-button type="primary" @click="handleSearch">
            <el-icon><Search /></el-icon>
            搜索
          </el-button>
          <el-button @click="handleReset">
            <el-icon><RefreshLeft /></el-icon>
            重置
          </el-button>
        </el-form-item>
      </el-form>

      <!-- 人脸列表 -->
      <el-table
        :data="filteredFaces"
        style="width: 100%"
        v-loading="loading"
        :max-height="tableMaxHeight"
      >
        <el-table-column label="照片" width="80">
          <template #default="{ row }">
            <el-avatar :size="50" :src="row.image_url" shape="square">
              {{ row.name?.charAt(0) }}
            </el-avatar>
          </template>
        </el-table-column>
        <el-table-column prop="name" label="姓名" min-width="120">
          <template #default="{ row }">
            <span v-if="editingId !== row.id">{{ row.name }}</span>
            <el-input
              v-else
              v-model="editingName"
              size="small"
              style="width: 120px"
              @keyup.enter="handleSaveEdit(row)"
              @keyup.escape="handleCancelEdit"
            />
          </template>
        </el-table-column>
        <el-table-column label="注册时间" min-width="180">
          <template #default="{ row }">
            {{ formatDate(row.created_at) }}
          </template>
        </el-table-column>
        <el-table-column label="备注" min-width="160" show-overflow-tooltip>
          <template #default="{ row }">
            {{ row.metadata?.remark || '-' }}
          </template>
        </el-table-column>
        <el-table-column label="操作" width="180" fixed="right">
          <template #default="{ row }">
            <template v-if="editingId !== row.id">
              <el-button type="primary" link @click="handleEdit(row)">
                <el-icon><Edit /></el-icon>
                修改姓名
              </el-button>
              <el-button type="danger" link @click="handleDelete(row)">
                <el-icon><Delete /></el-icon>
                删除
              </el-button>
            </template>
            <template v-else>
              <el-button type="success" link @click="handleSaveEdit(row)">
                保存
              </el-button>
              <el-button type="info" link @click="handleCancelEdit">
                取消
              </el-button>
            </template>
          </template>
        </el-table-column>
      </el-table>

      <!-- 分页 -->
      <div class="pagination-container">
        <el-pagination
          v-model:current-page="currentPage"
          v-model:page-size="pageSize"
          :page-sizes="[10, 20, 50, 100]"
          :total="total"
          layout="total, sizes, prev, pager, next, jumper"
          @size-change="handleSizeChange"
          @current-change="handleCurrentChange"
        />
      </div>

      <div v-if="filteredFaces.length === 0 && !loading" class="empty-tip">
        <el-empty description="暂无匹配的人脸数据" />
      </div>
    </el-card>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { useAppStore } from '@/stores/app'
import { updateFace, deleteFace } from '@/api/face'
import type { FaceInfo } from '@/types'

const store = useAppStore()

const loading = ref(false)
const faces = ref<FaceInfo[]>([])

// 搜索表单
const searchForm = ref({
  name: '',
  dateRange: [] as string[]
})

// 分页
const currentPage = ref(1)
const pageSize = ref(20)
const total = computed(() => filteredFaces.value.length)

// 编辑状态
const editingId = ref<string | null>(null)
const editingName = ref('')

// 表格高度
const tableMaxHeight = ref(window.innerHeight - 280)

// 过滤后的人脸列表（前端分页）
const filteredFaces = computed(() => {
  let result = [...faces.value]

  // 姓名筛选
  if (searchForm.value.name) {
    const name = searchForm.value.name.toLowerCase()
    result = result.filter(f =>
      f.name?.toLowerCase().includes(name)
    )
  }

  // 日期筛选
  if (searchForm.value.dateRange?.length === 2) {
    const [startDate, endDate] = searchForm.value.dateRange
    result = result.filter(f => {
      if (!f.created_at) return false
      const date = new Date(f.created_at).toISOString().split('T')[0]
      return date >= startDate && date <= endDate
    })
  }

  return result
})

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

function handleSearch() {
  currentPage.value = 1
}

function handleReset() {
  searchForm.value = {
    name: '',
    dateRange: []
  }
  currentPage.value = 1
}

function handleSizeChange() {
  currentPage.value = 1
}

function handleCurrentChange() {
  const table = document.querySelector('.el-table__body-wrapper')
  if (table) {
    table.scrollTop = 0
  }
}

function handleEdit(row: FaceInfo) {
  editingId.value = row.id
  editingName.value = row.name
}

function handleCancelEdit() {
  editingId.value = null
  editingName.value = ''
}

async function handleSaveEdit(row: FaceInfo) {
  const newName = editingName.value.trim()
  if (!newName) {
    ElMessage.warning('姓名不能为空')
    return
  }
  if (newName === row.name) {
    editingId.value = null
    return
  }

  try {
    await updateFace(row.id, { name: newName })
    ElMessage.success('姓名修改成功')
    editingId.value = null
    await refreshFaces()
  } catch (error) {
    ElMessage.error('修改失败')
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
    await deleteFace(face.id)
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
.face-management {
  width: 100%;
}

.face-list-card {
  width: 100%;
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

.search-form {
  margin-bottom: 16px;
}

.pagination-container {
  display: flex;
  justify-content: center;
  margin-top: 16px;
}

.empty-tip {
  padding: 40px 0;
}
</style>