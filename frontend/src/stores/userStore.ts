import axios from 'axios'
import { ref } from 'vue'
import { defineStore } from 'pinia'

export interface User {
  id: number
  username: string
  email: string | null
  dark_mode: boolean
  model_base_path: string
  output_base_path: string
}

export const useUserStore = defineStore('user', () => {
  // 当前登录用户
  const currentUser = ref<User | null>(null)

  const noLab = { admin: false, enabled: false, access: false, curator: false }
  const lab = ref({ ...noLab })

  async function refreshSession() {
    const { data } = await axios.get('/api/session/', { timeout: 8000 })
    if (!data.user) {
      logout()
      return
    }
    login(data.user.username, data.user)
    lab.value = data.lab
  }

  // 登录
  function login(username: string, userData?: Partial<User>) {
    currentUser.value = {
      id: userData?.id || 0,
      username,
      email: userData?.email || null,
      dark_mode: userData?.dark_mode ?? true,
      model_base_path: userData?.model_base_path || 'models',
      output_base_path: userData?.output_base_path || 'output',
    }
    // 保存到 localStorage
    localStorage.setItem('currentUser', JSON.stringify(currentUser.value))
  }

  // 登出
  function logout() {
    currentUser.value = null
    lab.value = { ...noLab }
    localStorage.removeItem('currentUser')
  }

  // 从 localStorage 恢复用户信息
  function restoreUser() {
    const savedUser = localStorage.getItem('currentUser')
    if (savedUser) {
      try {
        currentUser.value = JSON.parse(savedUser)
      } catch (e) {
        console.error('恢复用户信息失败:', e)
      }
    }
  }

  // 初始化时恢复用户信息
  restoreUser()

  return {
    currentUser,
    login,
    logout,
    lab,
    refreshSession,
  }
})