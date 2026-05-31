import { createRouter, createWebHistory } from 'vue-router'

const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  routes: [
    {
      path: '/',
      redirect: '/register'
    },
    {
      path: '/register',
      name: 'FaceRegister',
      component: () => import('@/views/FaceRegister.vue'),
      meta: { title: '人脸注册' }
    },
    {
      path: '/analysis',
      name: 'VideoAnalysis',
      component: () => import('@/views/VideoAnalysis.vue'),
      meta: { title: '视频分析' }
    },
    {
      path: '/result/:taskId',
      name: 'TaskResult',
      component: () => import('@/views/TaskResult.vue'),
      meta: { title: '分析结果' }
    },
    {
      path: '/tasks',
      name: 'TaskList',
      component: () => import('@/views/TaskResult.vue'),
      meta: { title: '任务列表' }
    },
    {
      path: '/face-management',
      name: 'FaceManagement',
      component: () => import('@/views/FaceManagement.vue'),
      meta: { title: '人脸管理' }
    }
  ]
})

// 路由守卫 - 设置页面标题
router.beforeEach((to, _from, next) => {
  const title = to.meta.title as string
  if (title) {
    document.title = `${title} - 人脸分析平台`
  }
  next()
})

export default router
