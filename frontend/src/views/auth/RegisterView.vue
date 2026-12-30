<script setup lang="ts">
import { ref, onMounted, computed } from 'vue'
import { useRouter } from 'vue-router'
import { authApi, type User } from '@/api/authApi'

const router = useRouter()

// 表单数据
const username = ref('')
const password = ref('')
const confirmPassword = ref('')
const modelBasePath = ref('')
const outputBasePath = ref('')
const showPathSettings = ref(false)

const hasCustomPaths = computed(() => {
  return !!modelBasePath.value.trim() || !!outputBasePath.value.trim()
})

const pathStatusText = computed(() => {
  if (hasCustomPaths.value) {
    return '当前：已自定义路径'
  }

  return '当前：使用程序分配的默认目录'
})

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

  // 验证密码长度
  if (password.value.length < 6) {
    errorMessage.value = '密码长度至少为6位'
    return
  }

  // 验证密码确认
  if (password.value !== confirmPassword.value) {
    errorMessage.value = '两次输入的密码不一致'
    return
  }

  isLoading.value = true

  try {
    // 调用后端注册 API
    const response = await authApi.register(
      username.value.trim(),
      password.value,
      modelBasePath.value.trim() || undefined,
      outputBasePath.value.trim() || undefined
    )

    if (response.status === 'success' && response.user) {
      // 注册成功，跳转到登录页面
      errorMessage.value = ''
      alert('注册成功！请登录')
      router.push('/login')
    } else {
      errorMessage.value = '注册失败，请重试'
    }
  } catch (error: any) {
    console.error('Register error:', error)

    // 处理错误响应
    if (error.response?.data?.error) {
      errorMessage.value = error.response.data.error
    } else if (error.message) {
      errorMessage.value = error.message
    } else {
      errorMessage.value = '注册失败，请检查网络连接'
    }
  } finally {
    isLoading.value = false
  }
}

// 返回登录页面
function goToLogin() {
  router.push('/login')
}
</script>

<template>
  <div class="register-container account-page">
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

    <div class="register-card account-card">
      <div class="brand">
        <img src="@/assets/cellscope.png" alt="" />
        <strong>慧眼识胞<small>CELLSCOPE</small></strong>
      </div>
      <form @submit="handleSubmit">
        <h2>用户注册</h2>

        <!-- 错误消息 -->
        <div v-if="errorMessage" class="error-message" role="alert">
          {{ errorMessage }}
        </div>

        <label class="input-box">
          <span>用户名</span>
          <input type="text" v-model="username" autocomplete="username" required :disabled="isLoading">
        </label>

        <label class="input-box">
          <span>密码（至少6位）</span>
          <input type="password" v-model="password" autocomplete="new-password" required :disabled="isLoading">
        </label>

        <label class="input-box">
          <span>确认密码</span>
          <input type="password" v-model="confirmPassword" autocomplete="new-password" required :disabled="isLoading">
        </label>

        <div class="path-settings">
          <button
            type="button"
            class="path-settings-toggle"
            :disabled="isLoading"
            @click="showPathSettings = !showPathSettings"
          >
            {{ showPathSettings ? '收起路径设置（可选）' : '展开路径设置（可选）' }}
          </button>
          <p class="path-settings-status">
            {{ pathStatusText }}
          </p>
          <p v-if="!showPathSettings" class="path-settings-hint">
            路径留空时，系统会为此账号自动创建独立的模型和任务目录。登录后可在设置中查看位置。
          </p>
          <template v-if="showPathSettings">
            <label class="input-box path-input-box">
              <span>模型存储路径（留空使用默认）</span>
              <input type="text" v-model="modelBasePath" :disabled="isLoading">
            </label>

            <label class="input-box path-input-box">
              <span>任务存储路径（留空使用默认）</span>
              <input type="text" v-model="outputBasePath" :disabled="isLoading">
            </label>
          </template>
        </div>

        <div class="links">
          <a href="#" @click.prevent="goToLogin">返回登录</a>
        </div>

        <div class="input-box">
          <input type="submit" :value="isLoading ? '注册中...' : '注册'" :disabled="isLoading">
        </div>
      </form>
    </div>
  </div>
</template>

<style scoped src="./account.css"></style>
