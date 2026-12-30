<script setup lang="ts">
import { Boxes } from 'lucide-vue-next'
import '@/assets/styles/colors.css'
import { ref, computed, onMounted, watch } from 'vue'
import { useRouter } from 'vue-router'
import axios from 'axios'
import ConfirmDialog from '@/components/common/dialog/ConfirmDialog.vue'
import { useToast } from '@/composables/useToast'
import { useAnalysisStore } from '@/stores/analysisStore'
import { useUserStore } from '@/stores/userStore'

const router = useRouter()
const { showToast } = useToast()
const analysisStore = useAnalysisStore()
const userStore = useUserStore()

// ==================== 模型管理相关 ====================
const selectedModelFile = ref<File | null>(null)
const isModelDragging = ref(false)
const isModelUploading = ref(false)
const modelErrorMessage = ref('')

const models = ref<Array<{ name: string; size_mb: number; path: string }>>([])
const isLoadingModels = ref(false)
const showModelDeleteDialog = ref(false)
const modelToDelete = ref<string | null>(null)
const isModelDeleting = ref(false)
const currentModelPath = ref('')

const showModelRenameDialog = ref(false)
const modelToRename = ref<string | null>(null)
const newModelName = ref('')
const isModelRenaming = ref(false)

// ==================== 模型管理函数 ====================
function handleModelFileSelect(event: Event) {
  const target = event.target as HTMLInputElement
  if (target.files && target.files.length > 0 && target.files[0]) {
    selectedModelFile.value = target.files[0]
    modelErrorMessage.value = ''
  }
}

function handleModelDrop(event: DragEvent) {
  isModelDragging.value = false
  if (event.dataTransfer?.files && event.dataTransfer.files.length > 0 && event.dataTransfer.files[0]) {
    selectedModelFile.value = event.dataTransfer.files[0]
    modelErrorMessage.value = ''
  }
}

async function handleModelUpload() {
  if (!selectedModelFile.value) return

  isModelUploading.value = true
  modelErrorMessage.value = ''

  try {
    if (!userStore.currentUser?.username) {
      modelErrorMessage.value = '请先登录后再上传模型'
      isModelUploading.value = false
      return
    }

    const username = userStore.currentUser.username

    const formData = new FormData()
    formData.append('model', selectedModelFile.value)
    formData.append('username', username)

    const response = await axios.post('/api/models/upload/', formData, {
      headers: {
        'Content-Type': 'multipart/form-data',
      },
    })

    if (response.data.status === 'success' || response.data.status === 'existing') {
      showToast(response.data.message || '模型上传成功！', 'success')
      await loadModels()
      selectedModelFile.value = null
    }
  } catch (error: any) {
    modelErrorMessage.value = error.response?.data?.error || '上传失败，请重试'
    showToast(error.response?.data?.error || '上传失败，请重试', 'error')
  } finally {
    isModelUploading.value = false
  }
}

function handleModelCancel() {
  selectedModelFile.value = null
  modelErrorMessage.value = ''
}

async function loadModels() {
  try {
    isLoadingModels.value = true

    if (!userStore.currentUser?.username) {
      models.value = []
      currentModelPath.value = ''
      return
    }

    const username = userStore.currentUser.username
    currentModelPath.value = userStore.currentUser.model_base_path || 'models'

    const response = await axios.get('/api/models/', { params: { username } })
    const modelList = response.data?.models
    models.value = Array.isArray(modelList) ? modelList : []

  } catch (error) {
    console.error('加载模型列表失败:', error)
    models.value = []
  } finally {
    isLoadingModels.value = false
  }
}

function showModelDeleteConfirm(modelName: string) {
  modelToDelete.value = modelName
  showModelDeleteDialog.value = true
}

async function handleModelDeleteConfirm() {
  if (!modelToDelete.value) return

  isModelDeleting.value = true
  try {
    if (!userStore.currentUser?.username) {
      showToast('请先登录', 'error')
      return
    }

    const username = userStore.currentUser.username

    await axios.delete('/api/models/delete/', {
      params: { username, model_name: modelToDelete.value }
    })

    showToast('模型已从列表移除，本地文件已保留', 'success')
    await loadModels()
  } catch (error: any) {
    console.error('删除模型失败:', error)
    showToast(error.response?.data?.error || '删除模型失败', 'error')
  } finally {
    isModelDeleting.value = false
    modelToDelete.value = null
    showModelDeleteDialog.value = false
  }
}

function handleModelDeleteCancel() {
  modelToDelete.value = null
  showModelDeleteDialog.value = false
}

function showModelRenameInputDialog(modelName: string) {
  modelToRename.value = modelName
  newModelName.value = modelName
  showModelRenameDialog.value = true
}

async function handleModelRenameConfirm() {
  if (!modelToRename.value || !newModelName.value) return

  isModelRenaming.value = true
  try {
    if (!userStore.currentUser?.username) {
      showToast('请先登录', 'error')
      return
    }

    const username = userStore.currentUser.username

    if (!newModelName.value.trim()) {
      showToast('新模型名称不能为空', 'error')
      return
    }

    if (newModelName.value === modelToRename.value) {
      showToast('新名称与原名称相同', 'warning')
      showModelRenameDialog.value = false
      return
    }

    await axios.post('/api/models/rename/', {
      username,
      old_model_name: modelToRename.value,
      new_model_name: newModelName.value
    })

    showToast('模型名称修改成功', 'success')
    await loadModels()
    await analysisStore.loadHistoryTasks()
  } catch (error: any) {
    console.error('修改模型名称失败:', error)
    showToast(error.response?.data?.error || '修改模型名称失败', 'error')
  } finally {
    isModelRenaming.value = false
    modelToRename.value = null
    newModelName.value = ''
    showModelRenameDialog.value = false
  }
}

function handleModelRenameCancel() {
  modelToRename.value = null
  newModelName.value = ''
  showModelRenameDialog.value = false
}

// ==================== 工具函数 ====================
function formatFileSize(bytes: number): string {
  if (bytes === 0) return '0 Bytes'
  const k = 1024
  const sizes = ['Bytes', 'KB', 'MB', 'GB']
  const i = Math.floor(Math.log(bytes) / Math.log(k))
  return Math.round((bytes / Math.pow(k, i)) * 100) / 100 + ' ' + sizes[i]
}

function getDisplayModelName(modelName: string): string {
  const raw = (modelName || '').trim()
  if (!raw) return '未命名模型'

  const normalized = raw.replace(/\\/g, '/')
  const isPathLike = normalized.includes('/') || normalized.toLowerCase().endsWith('.pt')

  if (!isPathLike) {
    return raw
  }

  const fileName = normalized.split('/').pop() || raw
  const baseName = fileName.replace(/\.pt$/i, '') || fileName
  return `${baseName}（导入视频使用）`
}

// ==================== 生命周期 ====================
onMounted(async () => {
  await loadModels()
})

watch(
  () => userStore.currentUser?.username,
  async (username, oldUsername) => {
    if (!username || username === oldUsername) return
    await loadModels()
  }
)
</script>

<template>
  <div class="model-manage-wrapper">
    <div class="section-header">
      <h2><Boxes :size="20" />模型管理</h2>
    </div>

    <!-- 模型上传区域 -->
    <div class="upload-area-container">
      <div class="path-info-box">
        <svg
          class="path-icon"
          fill="none"
          stroke="currentColor"
          viewBox="0 0 24 24"
          xmlns="http://www.w3.org/2000/svg"
        >
          <path
            stroke-linecap="round"
            stroke-linejoin="round"
            stroke-width="2"
            d="M13 16h-1v-4h-1m1-4h.01M21 12a9 9 0 11-18 0 9 9 0 0118 0z"
          ></path>
        </svg>
        <div class="path-content">
          <p class="path-label">当前模型存储路径：</p>
          <p class="path-value" :title="currentModelPath">{{ currentModelPath || '未设置' }}</p>
        </div>
      </div>

      <div
        class="upload-area"
        :class="{ 'has-file': selectedModelFile, dragging: isModelDragging }"
        @drop.prevent="handleModelDrop"
        @dragover.prevent="isModelDragging = true"
        @dragleave.prevent="isModelDragging = false"
      >
        <div v-if="!selectedModelFile" class="upload-placeholder">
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
          <p class="upload-text">拖拽模型文件到此处，或点击选择</p>
          <p class="upload-hint">支持 .pt 格式</p>
          <input
            type="file"
            accept=".pt"
            class="file-input" aria-label="选择模型文件"
            @change="handleModelFileSelect"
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
            <p class="file-name">{{ selectedModelFile?.name }}</p>
            <p class="file-size">{{ formatFileSize(selectedModelFile?.size || 0) }}</p>
          </div>
          <button class="btn-clear" aria-label="取消选择模型" @click="handleModelCancel">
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

      <div class="upload-actions">
        <button
          class="btn-submit"
          :disabled="!selectedModelFile || isModelUploading"
          @click="handleModelUpload"
        >
          {{ isModelUploading ? '上传中...' : '确认上传' }}
        </button>
      </div>

      <div v-if="modelErrorMessage" class="error-message">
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
        <span>{{ modelErrorMessage }}</span>
        <button class="btn-close-error" @click="modelErrorMessage = ''">
          <svg fill="none" stroke="currentColor" viewBox="0 0 24 24">
            <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M6 18L18 6M6 6l12 12"></path>
          </svg>
        </button>
      </div>
    </div>

    <!-- 模型列表 -->
    <div class="list-container">
      <div class="list-header">
        <h3>我的模型 <span>{{ models.length }}</span></h3>
      </div>
      <div class="list-content">
        <div v-if="isLoadingModels" class="loading-message">
          加载中...
        </div>
        <div v-else-if="models.length === 0" class="empty-message">
          <svg
            class="empty-icon"
            fill="none"
            stroke="currentColor"
            viewBox="0 0 24 24"
            xmlns="http://www.w3.org/2000/svg"
          >
            <path
              stroke-linecap="round"
              stroke-linejoin="round"
              stroke-width="2"
              d="M9 13h6m-3-3v6m-9 1V7a2 2 0 012-2h6l2 2h6a2 2 0 012 2v8a2 2 0 01-2 2H5a2 2 0 01-2-2z"
            ></path>
          </svg>
          <p>暂无模型</p>
        </div>
        <div v-else class="item-list">
          <div
            v-for="model in models"
            :key="model.name"
            class="item"
          >
            <div class="item-icon model-icon">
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
                  d="M9 12h6m-6 4h6m2 5H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z"
                ></path>
              </svg>
            </div>
            <div class="item-info">
              <p class="item-name" :title="model.name">{{ getDisplayModelName(model.name) }}</p>
              <p class="item-meta">{{ formatFileSize(model.size_mb * 1024 * 1024) }}</p>
            </div>
            <div class="item-actions">
              <button
                class="btn-rename"
                @click="showModelRenameInputDialog(model.name)"
                :disabled="isModelRenaming"
                title="重命名"
              >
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
                    d="M15.232 5.232l3.536 3.536m-2.036-5.036a2.5 2.5 0 113.536 3.536L6.5 21.036H3v-3.572L16.732 3.732z"
                  ></path>
                </svg>
              </button>
              <button
                class="btn-delete"
                @click="showModelDeleteConfirm(model.name)"
                :disabled="isModelDeleting"
                title="移除"
              >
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
                    d="M19 7l-.867 12.142A2 2 0 0116.138 21H7.862a2 2 0 01-1.995-1.858L5 7m5 4v6m4-6v6m1-10V4a1 1 0 00-1-1h-4a1 1 0 00-1 1v3M4 7h16"
                  ></path>
                </svg>
              </button>
            </div>
          </div>
        </div>
      </div>
    </div>

    <!-- 模型删除确认对话框 -->
    <ConfirmDialog
      v-model:visible="showModelDeleteDialog"
      title="移除模型"
      :message="`确定要移除模型「${modelToDelete}」吗？仅移除列表记录，本地文件会保留。仍有关联任务时无法移除。`"
      type="danger"
      confirm-text="移除"
      cancel-text="取消"
      @confirm="handleModelDeleteConfirm"
      @cancel="handleModelDeleteCancel"
    />

    <!-- 模型改名对话框 -->
    <div v-if="showModelRenameDialog" class="rename-dialog-overlay" @click="handleModelRenameCancel">
      <div class="rename-dialog" @click.stop>
        <div class="rename-dialog-header">
          <h3>重命名模型</h3>
          <button class="btn-close-rename" @click="handleModelRenameCancel">
            <svg fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M6 18L18 6M6 6l12 12"></path>
            </svg>
          </button>
        </div>
        <div class="rename-dialog-body">
          <div class="rename-field">
            <label class="rename-label">原名称</label>
            <input
              type="text"
              class="rename-input"
              :value="modelToRename"
              disabled
            />
          </div>
          <div class="rename-field">
            <label class="rename-label">新名称</label>
            <input
              type="text"
              class="rename-input"
              v-model="newModelName"
              placeholder="请输入新的模型名称"
              :disabled="isModelRenaming"
            />
          </div>
        </div>
        <div class="rename-dialog-footer">
          <button
            class="btn-cancel-rename"
            @click="handleModelRenameCancel"
            :disabled="isModelRenaming"
          >
            取消
          </button>
          <button
            class="btn-confirm-rename"
            @click="handleModelRenameConfirm"
            :disabled="isModelRenaming || !newModelName.trim()"
          >
            {{ isModelRenaming ? '修改中...' : '确认修改' }}
          </button>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped src="./resource-list.css"></style>
