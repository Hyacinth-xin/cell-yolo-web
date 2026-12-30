<script setup lang="ts">
import { FileArchive } from 'lucide-vue-next'
import '@/assets/styles/colors.css'
import { ref } from 'vue'
import { useRouter } from 'vue-router'
import { useUserStore } from '@/stores/userStore'
import { useAnalysisStore } from '@/stores/analysisStore'
import { useToast } from '@/composables/useToast'
import { analysisApi } from '@/api/analysisApi'
import Sidebar from '@/components/common/layout/Sidebar.vue'

const router = useRouter()
const userStore = useUserStore()
const store = useAnalysisStore()
const { showToast } = useToast()

const selectedFile = ref<File | null>(null)
const isDragging = ref(false)
const isImporting = ref(false)
const importProgress = ref(0)
const importStatus = ref<'idle' | 'importing' | 'completed' | 'error'>('idle')
const importError = ref<string | null>(null)

function handleFileSelect(event: Event) {
  const target = event.target as HTMLInputElement
  if (target.files && target.files.length > 0 && target.files[0]) {
    selectedFile.value = target.files[0]
  }
}

function handleDrop(event: DragEvent) {
  isDragging.value = false
  if (event.dataTransfer?.files && event.dataTransfer.files.length > 0 && event.dataTransfer.files[0]) {
    const file = event.dataTransfer.files[0]
    // 检查文件是否是zip文件
    if (file.name.endsWith('.zip')) {
      selectedFile.value = file
    } else {
      showToast('请上传ZIP格式的数据包', 'error')
    }
  }
}

function handleDragOver(event: DragEvent) {
  event.preventDefault()
  isDragging.value = true
}

function handleDragLeave(event: DragEvent) {
  if (event.target === event.currentTarget) {
    isDragging.value = false
  }
}

function clearFile() {
  selectedFile.value = null
  importStatus.value = 'idle'
  importProgress.value = 0
  importError.value = null
}

async function handleImport() {
  if (!selectedFile.value) return

  try {
    isImporting.value = true
    importStatus.value = 'importing'
    importProgress.value = 0
    importError.value = null

    if (!userStore.currentUser?.username) {
      showToast('请先登录', 'error')
      return
    }

    // 调用后端导入接口
    const result = await analysisApi.importDataPackage(
      selectedFile.value,
      userStore.currentUser.username,
      (progressEvent: any) => {
        if (progressEvent.total) {
          importProgress.value = Math.round((progressEvent.loaded * 100) / progressEvent.total)
        }
      }
    )

    importStatus.value = 'completed'
    importProgress.value = 100
    showToast('数据包导入成功！', 'success')

    // 刷新任务列表
    await store.loadHistoryTasks()

    // 2秒后跳转到主页并选中新任务
    setTimeout(() => {
      router.push('/').then(() => {
        if (result.task_id) {
          store.selectRecord(result.task_id)
        }
      })
    }, 2000)

  } catch (error: any) {
    importStatus.value = 'error'
    importError.value = error.response?.data?.error || error.message || '导入失败'
    showToast(importError.value || '导入失败', 'error')
  } finally {
    isImporting.value = false
  }
}
</script>

<template>
  <div class="import-view">
    <Sidebar />

    <main class="main-panel studio-page">
      <div class="page-body">
        <header class="page-title">
          <div>
            <h2><FileArchive :size="24"/>导入分析数据</h2>
            <p>从已导出的 ZIP 数据包恢复分析结果。导入后可在历史记录中查看。</p>
          </div>
        </header>
        <div class="import-container sheet">
            <div
              class="upload-area"
              :class="{ dragging: isDragging, 'has-file': selectedFile }"
              @drop.prevent="handleDrop"
              @dragover.prevent="handleDragOver"
              @dragleave="handleDragLeave"
            >
              <div v-if="!selectedFile" class="upload-placeholder">
                <svg
                  class="upload-icon"
                  fill="none"
                  stroke="currentColor"
                  viewBox="0 0 24 24"
                  xmlns="http://www.w3.org/2000/svg"
                >
                  <path
                    stroke-linecap="round"
                    stroke-linejoin="round"
                    stroke-width="2"
                    d="M7 16a4 4 0 01-.88-7.903A5 5 0 1115.9 6L16 6a5 5 0 011 9.9M15 13l-3-3m0 0l-3 3m3-3v12"
                  ></path>
                </svg>
                <p class="upload-text">拖放数据包到这里，或点击选择文件</p>
                <p class="upload-hint">仅支持 ZIP 格式</p>
                <input
                  type="file"
                  accept=".zip"
                  class="file-input" aria-label="选择 ZIP 数据包"
                  @change="handleFileSelect"
                />
              </div>

              <div v-else class="file-info">
                <svg
                  class="file-icon"
                  fill="none"
                  stroke="currentColor"
                  viewBox="0 0 24 24"
                  xmlns="http://www.w3.org/2000/svg"
                >
                  <path
                    stroke-linecap="round"
                    stroke-linejoin="round"
                    stroke-width="2"
                    d="M9 12h6m-6 4h6m2 5H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z"
                  ></path>
                </svg>
                <div class="file-details">
                  <p class="file-name">{{ selectedFile?.name }}</p>
                  <p class="file-size">{{ selectedFile ? (selectedFile.size / 1024 / 1024).toFixed(2) : '0' }} MB</p>
                </div>
                <button class="btn-clear" aria-label="取消选择" @click="clearFile" :disabled="isImporting">
                  <svg
                    fill="none"
                    stroke="currentColor"
                    viewBox="0 0 24 24"
                    xmlns="http://www.w3.org/2000/svg"
                  >
                    <path
                      stroke-linecap="round"
                      stroke-linejoin="round"
                      stroke-width="2"
                      d="M6 18L18 6M6 6l12 12"
                    ></path>
                  </svg>
                </button>
              </div>
            </div>

            <!-- 导入进度 -->
            <div v-if="importStatus === 'importing' || importStatus === 'completed'" class="upload-progress">
              <div class="progress-bar">
                <div class="progress-fill" :style="{ width: `${importProgress}%` }"></div>
              </div>
              <p class="progress-text">
                <span v-if="importStatus === 'importing'">导入中: {{ importProgress }}%</span>
                <span v-else>导入完成</span>
              </p>
            </div>

            <!-- 错误提示 -->
            <div v-if="importError" class="upload-error">
              <svg
                fill="none"
                stroke="currentColor"
                viewBox="0 0 24 24"
                xmlns="http://www.w3.org/2000/svg"
              >
                <path
                  stroke-linecap="round"
                  stroke-linejoin="round"
                  stroke-width="2"
                  d="M12 8v4m0 4h.01M21 12a9 9 0 11-18 0 9 9 0 0118 0z"
                ></path>
              </svg>
              <span>{{ importError }}</span>
              <button class="btn-close-error" @click="importError = null" aria-label="关闭错误提示">
                <svg fill="none" stroke="currentColor" viewBox="0 0 24 24">
                  <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M6 18L18 6M6 6l12 12"></path>
                </svg>
              </button>
            </div>

            <div class="upload-actions">
              <button
                class="btn-submit"
                :disabled="!selectedFile || isImporting || importStatus === 'completed'"
                @click="handleImport"
              >
                {{
                  importStatus === 'importing' ? '导入中...' :
                  importStatus === 'completed' ? '导入完成' :
                  '开始导入'
                }}
              </button>
            </div>

            <!-- 使用说明 -->
            <div class="usage-info">
              <h3>数据包说明</h3>
              <p>请使用分析结果页「导出数据」中的「导出数据包」生成 ZIP，保留以下文件结构。</p>
              <ul>
                <li>result.json 分析结果</li>
                <li>frames 文件夹（精简任务可省略）</li>
                <li>output 文件夹</li>
                <li>original 文件夹</li>
                <li>processed_cells_{task_id}.csv 轨迹数据</li>
              </ul>
            </div>
          </div>
      </div>
    </main>
  </div>
</template>

<style scoped>
.studio-page .page-body { max-width: 960px; }
.studio-page .upload-placeholder { padding: clamp(30px, 7vh, 74px) 16px; }
.studio-page .upload-icon { width: 40px; height: 40px; }
.studio-page .upload-text { font-size: 16px; }
.usage-info { border-top: 1px solid var(--wb-line); margin-top: 20px; padding-top: 20px; color: var(--wb-ink); }
.usage-info h3 { font-size: 16px; color: var(--wb-fg); margin-bottom: 6px; font-weight: 600; }
.usage-info ul { display: grid; gap: 5px 22px; grid-template-columns: repeat(auto-fit, minmax(min(300px, 100%), 1fr)); margin-top: 14px; font-size: 13px; }
.usage-info li { overflow-wrap: anywhere; }
.usage-info li::before { content: "•"; color: var(--wb-teal); margin-right: 9px; }
</style>
