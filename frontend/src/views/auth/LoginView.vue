<script setup lang="ts">
import { ref, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { useUserStore } from '@/stores/userStore'
import { authApi, type User } from '@/api/authApi'

const router = useRouter()
const userStore = useUserStore()

// 表单数据
const username = ref('')
const password = ref('')

// 加载状态
const isLoading = ref(false)
const errorMessage = ref('')

// 主题切换
const isDark = ref(true)

// 初始化主题状态
onMounted(() => {
  const savedTheme = localStorage.getItem('theme')
  isDark.value = savedTheme !== 'light'
  applyTheme()
})

// 切换主题
function toggleTheme() {
  isDark.value = !isDark.value
  applyTheme()
}

function applyTheme() {
  if (isDark.value) {
    document.documentElement.classList.add('dark')
    localStorage.setItem('theme', 'dark')
  } else {
    document.documentElement.classList.remove('dark')
    localStorage.setItem('theme', 'light')
  }
}

// 表单处理
async function handleSubmit(event: Event) {
  event.preventDefault()
  errorMessage.value = ''

  // 验证输入
  if (!username.value.trim() || !password.value) {
    errorMessage.value = '用户名和密码不能为空'
    return
  }

  isLoading.value = true

  try {
    // 调用后端登录 API
    const response = await authApi.login(username.value.trim(), password.value)

    if (response.status === 'success' && response.user) {
      // 登录成功，保存用户信息到 store
      userStore.login(response.user.username, response.user)

      // 根据用户的 dark_mode 设置主题
      isDark.value = response.user.dark_mode
      applyTheme()

      router.push('/cellTracking')
    } else {
      errorMessage.value = '登录失败，请重试'
    }
  } catch (error: any) {
    console.error('Login error:', error)

    // 处理错误响应
    if (error.response?.data?.error) {
      errorMessage.value = error.response.data.error
    } else if (error.message) {
      errorMessage.value = error.message
    } else {
      errorMessage.value = '登录失败，请检查网络连接'
    }
  } finally {
    isLoading.value = false
  }
}
</script>

<template>
  <div class="login-container account-page">
    <!-- 主题切换按钮 -->
    <button class="theme-toggle" title="切换主题" @click="toggleTheme">
      <svg
        class="theme-icon"
        fill="none"
        stroke="currentColor"
        viewBox="0 0 24 24"
        xmlns="http://www.w3.org/2000/svg"
      >
        <!-- 太阳图标（浅色模式显示） -->
        <path
          v-if="!isDark"
          stroke-linecap="round"
          stroke-linejoin="round"
          stroke-width="2"
          d="M12 3v1m0 16v1m9-9h-1M4 12H3m15.364 6.364l-.707-.707M6.343 6.343l-.707-.707m12.728 0l-.707.707M6.343 17.657l-.707.707M16 12a4 4 0 11-8 0 4 4 0 018 0z"
        ></path>
        <!-- 月亮图标（深色模式显示） -->
        <path
          v-else
          stroke-linecap="round"
          stroke-linejoin="round"
          stroke-width="2"
          d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"
        ></path>
      </svg>
    </button>

    <div class="login-card account-card">
      <div class="brand">
        <img src="@/assets/cellscope.png" alt="" />
        <strong>慧眼识胞<small>CELLSCOPE</small></strong>
      </div>
      <form @submit="handleSubmit">
        <h2>登录分析工作台</h2>

        <!-- 错误消息 -->
        <div v-if="errorMessage" class="error-message" role="alert">
          {{ errorMessage }}
        </div>

        <label class="input-box">
          <span>用户名</span>
          <input type="text" v-model="username" autocomplete="username" required :disabled="isLoading">
        </label>
        <label class="input-box">
          <span>密码</span>
          <input type="password" v-model="password" autocomplete="current-password" required :disabled="isLoading">
        </label>
        <div class="links">
          <a href="#">忘记密码</a>
          <a href="/register" @click.prevent="router.push('/register')">注册账号</a>
        </div>
        <div class="input-box">
          <input type="submit" :value="isLoading ? '登录中...' : '登录'" :disabled="isLoading">
        </div>
      </form>
    </div>
  </div>
</template>

<style scoped src="./account.css"></style>
