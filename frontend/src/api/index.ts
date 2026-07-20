import axios from 'axios'
import { ElMessage } from 'element-plus'

const TOKEN_KEY = 'face_tracker_token'

const api = axios.create({
  baseURL: '/api',
  timeout: 30000,
  headers: {
    'Content-Type': 'application/json'
  }
})

// 请求拦截器：自动附加 JWT
api.interceptors.request.use(
  (config) => {
    const token = localStorage.getItem(TOKEN_KEY)
    if (token) {
      config.headers = config.headers || {}
      config.headers.Authorization = `Bearer ${token}`
    }
    return config
  },
  (error) => {
    return Promise.reject(error)
  }
)

// 响应拦截器：解包标准 API 响应格式 {code, message, data}
api.interceptors.response.use(
  (response) => {
    const res = response.data
    // 统一解包：{code, message, data} -> 直接返回 data
    if (res && typeof res.code !== 'undefined') {
      if (res.code !== 0) {
        return Promise.reject(new Error(res.message || '请求失败'))
      }
      return res.data
    }
    return response
  },
  (error) => {
    // 401：令牌失效，清除并跳转登录页
    if (error.response?.status === 401) {
      localStorage.removeItem(TOKEN_KEY)
      if (!window.location.pathname.startsWith('/login')) {
        window.location.href = '/login'
      }
    }
    const message =
      error.response?.data?.detail ||
      error.response?.data?.message ||
      error.message ||
      '请求失败'
    ElMessage.error(message)
    return Promise.reject(error)
  }
)

export default api

