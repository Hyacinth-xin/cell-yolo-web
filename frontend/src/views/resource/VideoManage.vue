<script setup lang="ts">
import { Film } from 'lucide-vue-next'
import '@/assets/styles/colors.css'
import { ref, onMounted, watch } from 'vue'
import axios from 'axios'
import ConfirmDialog from '@/components/common/dialog/ConfirmDialog.vue'
import { useToast } from '@/composables/useToast'
import { useUserStore } from '@/stores/userStore'

const { showToast } = useToast()
const userStore = useUserStore()

// ==================== 视频管理相关 ====================
const selectedVideoFile = ref<File | null>(null)
const isVideoDragging = ref(false)
const isVideoUploading = ref(false)
const videoErrorMessage = ref('')

const videos = ref<Array<{ id: number; name: string; size_mb: number; path: string; total_frames: number; duration: number }>>([])
const isLoadingVideos = ref(false)
const showVideoDeleteDialog = ref(false)
const videoToDelete = ref<{ id: number; name: string } | null>(null)
const isVideoDeleting = ref(false)
const currentVideoPath = ref('')

const showVideoRenameDialog = ref(false)
const videoToRename = ref<{ id: number; name: string } | null>(null)
const newVideoName = ref('')
const isVideoRenaming = ref(false)

// ==================== 视频管理函数 ====================
function handleVideoFileSelect(event: Event) {
  const target = event.target as HTMLInputElement
  if (target.files && target.files.length > 0 && target.files[0]) {
    selectedVideoFile.value = target.files[0]
    videoErrorMessage.value = ''
  }
}

function handleVideoDrop(event: DragEvent) {
  isVideoDragging.value = false
  if (event.dataTransfer?.files && event.dataTransfer.files.length > 0 && event.dataTransfer.files[0]) {
    selectedVideoFile.value = event.dataTransfer.files[0]
    videoErrorMessage.value = ''
  }
}

async function handleVideoUpload() {
  if (!selectedVideoFile.value) return

  isVideoUploading.value = true
  videoErrorMessage.value = ''

  try {
    if (!userStore.currentUser?.username) {
      videoErrorMessage.value = '请先登录后再上传视频'
      isVideoUploading.value = false
      return
    }

    const username = userStore.currentUser.username

    const formData = new FormData()
    formData.append('video', selectedVideoFile.value)
    formData.append('username', username)

    const response = await axios.post('/api/upload/', formData, {
      headers: {
        'Content-Type': 'multipart/form-data',
      },
    })

    if (response.data.task_id) {
      showToast(response.data.status === 'existing' ? '视频内容相同，已使用已有文件' : '视频上传成功！', 'success')
      await loadVideos()
      selectedVideoFile.value = null
    }
  } catch (error: any) {
    videoErrorMessage.value = error.response?.data?.error || '上传失败，请重试'
    showToast(error.response?.data?.error || '上传失败，请重试', 'error')
  } finally {
    isVideoUploading.value = false
  }
}

function handleVideoCancel() {
  selectedVideoFile.value = null
  videoErrorMessage.value = ''
}

async function loadVideos() {
  try {
    isLoadingVideos.value = true

    if (!userStore.currentUser?.username) {
      videos.value = []
      currentVideoPath.value = ''
      return
    }

    const username = userStore.currentUser.username
    currentVideoPath.value = userStore.currentUser.output_base_path ? `${userStore.currentUser.output_base_path}/videos` : 'videos'

    const response = await axios.get('/api/videos/', { params: { username } })
    const videoList = response.data?.videos
    const normalizedVideos = Array.isArray(videoList) ? videoList : []
    videos.value = normalizedVideos

  } catch (error) {
    console.error('加载视频列表失败:', error)
    videos.value = []
  } finally {
    isLoadingVideos.value = false
  }
}

function showVideoDeleteConfirm(videoId: number, videoName: string) {
  videoToDelete.value = { id: videoId, name: videoName }
  showVideoDeleteDialog.value = true
}

async function handleVideoDeleteConfirm() {
  if (!videoToDelete.value) return

  isVideoDeleting.value = true
  try {
    if (!userStore.currentUser?.username) {
      showToast('请先登录', 'error')
      return
    }

    const username = userStore.currentUser.username

    await axios.delete('/api/videos/delete/', {
      params: { username, video_id: videoToDelete.value.id }
    })

    showToast('视频已从列表移除，本地文件已保留', 'success')
    await loadVideos()
  } catch (error: any) {
    console.error('删除视频失败:', error)
    showToast(error.response?.data?.error || '删除视频失败', 'error')
  } finally {
    isVideoDeleting.value = false
    videoToDelete.value = null
    showVideoDeleteDialog.value = false
  }
}

function handleVideoDeleteCancel() {
  videoToDelete.value = null
  showVideoDeleteDialog.value = false
}

function showVideoRenameInputDialog(videoId: number, videoName: string) {
  videoToRename.value = { id: videoId, name: videoName }
  newVideoName.value = videoName
  showVideoRenameDialog.value = true
}

async function handleVideoRenameConfirm() {
  if (!videoToRename.value || !newVideoName.value) return

  isVideoRenaming.value = true
  try {
    if (!userStore.currentUser?.username) {
      showToast('请先登录', 'error')
      return
    }

    const username = userStore.currentUser.username

    if (!newVideoName.value.trim()) {
      showToast('新视频名称不能为空', 'error')
      return
    }

    if (newVideoName.value === videoToRename.value.name) {
      showToast('新名称与原名称相同', 'warning')
      showVideoRenameDialog.value = false
      return
    }

    await axios.post('/api/videos/rename/', {
      username,
      video_id: videoToRename.value.id,
      new_video_name: newVideoName.value
    })

    showToast('视频名称修改成功', 'success')
    await loadVideos()
  } catch (error: any) {
    console.error('修改视频名称失败:', error)
    showToast(error.response?.data?.error || '修改视频名称失败', 'error')
  } finally {
    isVideoRenaming.value = false
    videoToRename.value = null
    newVideoName.value = ''
    showVideoRenameDialog.value = false
  }
}

function handleVideoRenameCancel() {
  videoToRename.value = null
  newVideoName.value = ''
  showVideoRenameDialog.value = false
}

// ==================== 工具函数 ====================
function formatDuration(seconds: number): string {
  if (!seconds || seconds <= 0) return '0:00'
  const mins = Math.floor(seconds / 60)
  const secs = Math.floor(seconds % 60)
  return `${mins}:${secs.toString().padStart(2, '0')}`
}

function formatFileSize(bytes: number): string {
  if (bytes === 0) return '0 Bytes'
  const k = 1024
  const sizes = ['Bytes', 'KB', 'MB', 'GB']
  const i = Math.floor(Math.log(bytes) / Math.log(k))
  return Math.round((bytes / Math.pow(k, i)) * 100) / 100 + ' ' + sizes[i]
}

// ==================== 生命周期 ====================
onMounted(async () => {
  await loadVideos()
})

watch(
  () => userStore.currentUser?.username,
  async (username, oldUsername) => {
    if (!username || username === oldUsername) return
    await loadVideos()
  }
)
</script>

<template>
  <div class="video-manage-wrapper">
    <div class="section-header">
      <h2><Film :size="20" />视频管理</h2>
    </div>

    <!-- 视频上传区域 -->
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
          <p class="path-label">当前视频存储路径：</p>
          <p class="path-value" :title="currentVideoPath">{{ currentVideoPath || '未设置' }}</p>
        </div>
      </div>

      <div
        class="upload-area"
        :class="{ 'has-file': selectedVideoFile, dragging: isVideoDragging }"
        @drop.prevent="handleVideoDrop"
        @dragover.prevent="isVideoDragging = true"
        @dragleave.prevent="isVideoDragging = false"
      >
        <div v-if="!selectedVideoFile" class="upload-placeholder">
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
          <p class="upload-text">拖拽视频文件到此处，或点击选择</p>
          <p class="upload-hint">支持 .mp4, .avi, .mov, .mkv 格式</p>
          <input
            type="file"
            accept=".mp4,.avi,.mov,.mkv"
            class="file-input" aria-label="选择视频文件"
            @change="handleVideoFileSelect"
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
              d="M15 10l4.553-2.276A1 1 0 0121 8.618v6.764a1 1 0 01-1.447.894L15 14M5 18h8a2 2 0 002-2V8a2 2 0 00-2-2H5a2 2 0 00-2 2v8a2 2 0 002 2z"
            ></path>
          </svg>
          <div class="file-details">
            <p class="file-name">{{ selectedVideoFile?.name }}</p>
            <p class="file-size">{{ formatFileSize(selectedVideoFile?.size || 0) }}</p>
          </div>
          <button class="btn-clear" aria-label="取消选择视频" @click="handleVideoCancel">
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
          :disabled="!selectedVideoFile || isVideoUploading"
          @click="handleVideoUpload"
        >
          {{ isVideoUploading ? '上传中...' : '确认上传' }}
        </button>
      </div>

      <div v-if="videoErrorMessage" class="error-message">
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
        <span>{{ videoErrorMessage }}</span>
        <button class="btn-close-error" @click="videoErrorMessage = ''">
          <svg fill="none" stroke="currentColor" viewBox="0 0 24 24">
            <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M6 18L18 6M6 6l12 12"></path>
          </svg>
        </button>
      </div>
    </div>

    <!-- 视频列表 -->
    <div class="list-container">
      <div class="list-header">
        <h3>我的视频 <span>{{ videos.length }}</span></h3>
      </div>
      <div class="list-content">
        <div v-if="isLoadingVideos" class="loading-message">
          加载中...
        </div>
        <div v-else-if="videos.length === 0" class="empty-message">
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
              d="M15 10l4.553-2.276A1 1 0 0121 8.618v6.764a1 1 0 01-1.447.894L15 14M5 18h8a2 2 0 002-2V8a2 2 0 00-2-2H5a2 2 0 00-2 2v8a2 2 0 002 2z"
            ></path>
          </svg>
          <p>暂无视频</p>
        </div>
        <div v-else class="item-list">
          <div
            v-for="video in videos"
            :key="video.id"
            class="item"
          >
            <div class="item-icon video-icon">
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
                  d="M15 10l4.553-2.276A1 1 0 0121 8.618v6.764a1 1 0 01-1.447.894L15 14M5 18h8a2 2 0 002-2V8a2 2 0 00-2-2H5a2 2 0 00-2 2v8a2 2 0 002 2z"
                ></path>
              </svg>
            </div>
            <div class="item-info">
              <p class="item-name" :title="video.name">{{ video.name }}</p>
              <p class="item-meta">{{ formatFileSize(video.size_mb * 1024 * 1024) }} | {{ formatDuration(video.duration) }} | {{ video.total_frames }} 帧</p>
            </div>
            <div class="item-actions">
              <button
                class="btn-rename"
                @click="showVideoRenameInputDialog(video.id, video.name)"
                :disabled="isVideoRenaming"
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
                @click="showVideoDeleteConfirm(video.id, video.name)"
                :disabled="isVideoDeleting"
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

    <!-- 视频删除确认对话框 -->
    <ConfirmDialog
      v-model:visible="showVideoDeleteDialog"
      title="移除视频"
      :message="`确定要移除视频「${videoToDelete?.name}」吗？仅移除列表记录，本地文件会保留。仍有关联任务时无法移除。`"
      type="danger"
      confirm-text="移除"
      cancel-text="取消"
      @confirm="handleVideoDeleteConfirm"
      @cancel="handleVideoDeleteCancel"
    />

    <!-- 视频改名对话框 -->
    <div v-if="showVideoRenameDialog" class="rename-dialog-overlay" @click="handleVideoRenameCancel">
      <div class="rename-dialog" @click.stop>
        <div class="rename-dialog-header">
          <h3>重命名视频</h3>
          <button class="btn-close-rename" @click="handleVideoRenameCancel">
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
              :value="videoToRename?.name"
              disabled
            />
          </div>
          <div class="rename-field">
            <label class="rename-label">新名称</label>
            <input
              type="text"
              class="rename-input"
              v-model="newVideoName"
              placeholder="请输入新的视频名称"
              :disabled="isVideoRenaming"
            />
          </div>
        </div>
        <div class="rename-dialog-footer">
          <button
            class="btn-cancel-rename"
            @click="handleVideoRenameCancel"
            :disabled="isVideoRenaming"
          >
            取消
          </button>
          <button
            class="btn-confirm-rename"
            @click="handleVideoRenameConfirm"
            :disabled="isVideoRenaming || !newVideoName.trim()"
          >
            {{ isVideoRenaming ? '修改中...' : '确认修改' }}
          </button>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped src="./resource-list.css"></style>
