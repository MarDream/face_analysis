import { defineStore } from 'pinia'
import { ref, computed } from 'vue'
import type { FaceInfo, TaskInfo, TaskResult } from '@/types'
import { getFaces, registerFace, deleteFace } from '@/api/face'
import { getTasks, getTask, getTaskResult } from '@/api/task'

export const useAppStore = defineStore('app', () => {
  // 状态
  const faces = ref<FaceInfo[]>([])
  const tasks = ref<TaskInfo[]>([])
  const currentTask = ref<TaskInfo | null>(null)
  const currentResult = ref<TaskResult | null>(null)
  const loading = ref(false)
  const error = ref<string | null>(null)

  // 计算属性
  const faceOptions = computed(() =>
    faces.value.map((face) => ({
      label: face.name,
      value: face.id
    }))
  )

  const pendingTasks = computed(() =>
    tasks.value.filter((t) => t.status === 'pending' || t.status === 'processing' || t.status === 'running')
  )

  const completedTasks = computed(() =>
    tasks.value.filter((t) => t.status === 'completed')
  )

  function upsertTask(task: TaskInfo | null | undefined) {
    if (!task) return

    const index = tasks.value.findIndex((item) => item.id === task.id)
    if (index >= 0) {
      tasks.value[index] = {
        ...tasks.value[index],
        ...task
      }
    } else {
      tasks.value.unshift(task)
    }
  }

  // 操作 - 人脸管理
  async function fetchFaces() {
    loading.value = true
    error.value = null
    try {
      const res = await getFaces()
      faces.value = res.data || []
    } catch (e) {
      error.value = (e as Error).message
      throw e
    } finally {
      loading.value = false
    }
  }

  async function addFace(data: { name: string; image: string; metadata?: Record<string, unknown> }) {
    loading.value = true
    error.value = null
    try {
      const res = await registerFace(data)
      if (res.data) {
        faces.value.push(res.data)
      }
      return res.data
    } catch (e) {
      error.value = (e as Error).message
      throw e
    } finally {
      loading.value = false
    }
  }

  async function removeFace(faceId: string) {
    loading.value = true
    error.value = null
    try {
      await deleteFace(faceId)
      faces.value = faces.value.filter((f) => f.id !== faceId)
    } catch (e) {
      error.value = (e as Error).message
      throw e
    } finally {
      loading.value = false
    }
  }

  // 操作 - 任务管理
  async function fetchTasks() {
    loading.value = true
    error.value = null
    try {
      const res = await getTasks()
      tasks.value = res.data || []
    } catch (e) {
      error.value = (e as Error).message
      throw e
    } finally {
      loading.value = false
    }
  }

  async function fetchTask(taskId: string) {
    loading.value = true
    error.value = null
    try {
      const res = await getTask(taskId)
      currentTask.value = res.data
      upsertTask(res.data)
      return res.data
    } catch (e) {
      error.value = (e as Error).message
      throw e
    } finally {
      loading.value = false
    }
  }

  async function fetchTaskResult(taskId: string) {
    loading.value = true
    error.value = null
    try {
      const res = await getTaskResult(taskId)
      currentResult.value = res.data
      return res.data
    } catch (e) {
      error.value = (e as Error).message
      throw e
    } finally {
      loading.value = false
    }
  }

  function clearError() {
    error.value = null
  }

  return {
    // 状态
    faces,
    tasks,
    currentTask,
    currentResult,
    loading,
    error,

    // 计算属性
    faceOptions,
    pendingTasks,
    completedTasks,

    // 操作
    fetchFaces,
    addFace,
    removeFace,
    fetchTasks,
    fetchTask,
    fetchTaskResult,
    upsertTask,
    clearError
  }
})
