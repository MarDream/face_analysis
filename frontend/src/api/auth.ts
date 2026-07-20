import api from './index'
import type { ApiResponse } from '@/types'

export interface AuthToken {
  access_token: string
  token_type: string
  expires_in: number
}

export interface AuthConfig {
  enabled: boolean
}

/** 获取认证开关配置（决定前端是否展示登录页） */
export function getAuthConfig(): Promise<ApiResponse<AuthConfig>> {
  return api.get('/v1/auth/config').then((res) => res)
}

/** 用户名密码登录，返回 JWT */
export function login(username: string, password: string): Promise<ApiResponse<AuthToken>> {
  const form = new URLSearchParams()
  form.append('username', username)
  form.append('password', password)
  return api
    .post('/v1/auth/login', form, {
      headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
    })
    .then((res) => res)
}
