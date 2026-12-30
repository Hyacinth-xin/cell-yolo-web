<script setup lang="ts">
import { CirclePlus } from 'lucide-vue-next'
import '@/assets/styles/colors.css'
import { ref, computed, onMounted, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useAnalysisStore } from '@/stores/analysisStore'
import { useUserStore } from '@/stores/userStore'
import { useAnalysisApi } from '@/composables/useAnalysisApi'
import { useToast } from '@/composables/useToast'
import { analysisApi } from '@/api/analysisApi'
import axios from 'axios'
import type { Project } from '@/views/workspace/workspace'
import Sidebar from '@/components/common/layout/Sidebar.vue'

const router = useRouter()
const route = useRoute()
const projects = ref<Project[]>([])
const projectId = ref<number | null>(null)

const groups = computed(() => projects.value.find(p => p.id === projectId.value)?.groups ?? [])
const groupId = ref<number | null>(null)
const sample = ref('')
const conditions = ref('')

function clearProjectFields() {
  groupId.value = null
  sample.value = ''
  conditions.value = ''
}

const loadingProjects = ref(true)

function selectRouteProject() {
  clearProjectFields()
  projectId.value = projects.value.find(p => String(p.id) === route.query.project)?.id ?? null
}

// 从项目跳回侧栏的个人新建入口时 Vue 会复用这个组件。
watch(() => route.query.project, selectRouteProject)

async function loadProjects() {
  try {
    const { data } = await axios.get<{projects: Project[]}>('/api/projects/', { timeout: 8000 })
    projects.value = data.projects.filter(p => !p.archived)
    selectRouteProject()
    if (route.query.project && !projectId.value) showToast('项目不可用，当前按个人任务保存', 'warning')
  } catch {
    if (route.query.project) showToast('项目加载失败，当前按个人任务保存', 'warning')
  } finally {
    loadingProjects.value = false
  }
}
const store = useAnalysisStore()
const userStore = useUserStore()
const api = useAnalysisApi()
const { showToast } = useToast()

const selectedFile = ref<File | null>(null)
const isDragging = ref(false)
const showAdvancedSettings = ref(false)
const currentOutputPath = ref('')

// 视频相关
const videos = ref<Array<{ id: number; name: string; size_mb: number; duration: number; total_frames: number }>>([])
const selectedVideo = ref<number | null>(null)
const isLoadingVideos = ref(false)

// 模型相关
const models = ref<Array<{ name: string; size_mb: number; path: string }>>([])
const selectedModel = ref('')  // 改为空字符串，表示未选择
const isLoadingModels = ref(false)
const hasModels = computed(() => models.value.length > 0)  // 判断是否有可用模型

function formatDuration(seconds: number): string {
  if (!seconds || seconds <= 0) return '0:00'
  const mins = Math.floor(seconds / 60)
  const secs = Math.floor(seconds % 60)
  return `${mins}:${secs.toString().padStart(2, '0')}`
}

// 模型参数
const modelParams = ref({
  conf: 0.3,
  imgsz: 1024,
  fps: 10
})

// 是否正在上传或已上传
const isProcessing = computed(() => api.isUploading.value || api.uploadProgress.value === 100)

// 上传状态
const uploadProgress = ref(0)
const uploadStatus = ref<'idle' | 'uploading' | 'processing' | 'completed'>('idle')
const uploadError = ref<string | null>(null)
const uploadStage = ref<string>('')
const uploadMessage = ref<string>('')
const currentFrame = ref<number | null>(null)
const totalFrames = ref<number | null>(null)

// 加载视频列表
async function loadVideos() {
  try {
    isLoadingVideos.value = true

    if (!userStore.currentUser?.username) {
      videos.value = []
      selectedVideo.value = null
      return
    }

    const username = userStore.currentUser.username
    const response = await axios.get('/api/videos/', { params: { username } })
    const videoList = response.data?.videos
    videos.value = Array.isArray(videoList) ? videoList : []
    selectedVideo.value = null
  } catch (error) {
    console.error('加载视频列表失败:', error)
    videos.value = []
    selectedVideo.value = null
  } finally {
    isLoadingVideos.value = false
  }
}

// 加载模型列表
async function loadModels() {
  try {
    isLoadingModels.value = true

    if (!userStore.currentUser?.username) {
      models.value = []
      selectedModel.value = ''
      return
    }

    const username = userStore.currentUser.username
    const data = await analysisApi.getModels(username)
    models.value = Array.isArray(data?.models) ? data.models : []
    // 始终默认为空，让用户手动选择
    selectedModel.value = ''
  } catch (error) {
    console.error('加载模型列表失败:', error)
    models.value = []
    selectedModel.value = ''
  } finally {
    isLoadingModels.value = false
  }
}

// 组件挂载时加载视频和模型列表
onMounted(() => {
  void loadProjects()
  loadVideos()
  loadModels()

  // 获取用户的output_base_path
  if (userStore.currentUser) {
    currentOutputPath.value = userStore.currentUser.output_base_path || 'data/output/tasks'
  }
})

function handleFileSelect(event: Event) {
  const target = event.target as HTMLInputElement
  if (target.files && target.files.length > 0 && target.files[0]) {
    selectedFile.value = target.files[0]
  }
}

function handleDrop(event: DragEvent) {
  isDragging.value = false
  if (event.dataTransfer?.files && event.dataTransfer.files.length > 0 && event.dataTransfer.files[0]) {
    selectedFile.value = event.dataTransfer.files[0]
  }
}

function handleDragOver(event: DragEvent) {
  event.preventDefault()
  isDragging.value = true
}

function handleDragLeave(event: DragEvent) {
  // 防止从子元素触发 dragleave 事件
  if (event.target === event.currentTarget) {
    isDragging.value = false
  }
}

async function submitUpload() {
  if (route.query.project && loadingProjects.value) return
  if (!selectedVideo.value) {
    uploadError.value = '请先选择一个视频'
    return
  }

  if (!selectedModel.value) {
    uploadError.value = '请先选择一个模型'
    return
  }

  try {
    uploadProgress.value = 0
    uploadError.value = null

    if (!userStore.currentUser?.username) {
      showToast('请先登录', 'error')
      return
    }

    const username = userStore.currentUser.username

    // 获取选择的视频信息
    const selectedVideoInfo = videos.value.find(v => v.id === selectedVideo.value)
    if (!selectedVideoInfo) {
      uploadError.value = '未找到选择的视频'
      return
    }

    // 生成任务ID
    const taskId = crypto.randomUUID()
    uploadStatus.value = 'processing'

    // 启动处理任务（直接使用已存在的视频ID）
    const { data } = await axios.post('/api/process/', {
      task_id: taskId,
      ...(projectId.value ? {
        project_id: projectId.value,
        group_id: groupId.value,
        sample: sample.value,
        conditions: conditions.value,
      } : {}),
      video_id: selectedVideo.value,
      conf: modelParams.value.conf,
      imgsz: modelParams.value.imgsz,
      fps: modelParams.value.fps,
      model_name: selectedModel.value,
      username: username,
    })

    // 提交成功后由 store 统一轮询，等待中的任务不显示为运行中。
    store.addProcessingRecord({
      task_id: taskId,
      video_name: selectedVideoInfo.name,
      video_path: '',
      status: data.status === 'processing' ? 'processing' : 'pending',
      model_name: selectedModel.value,
      progress: 0,
      start_time: new Date(),
    })

    // 重置表单状态
    showAdvancedSettings.value = false
    selectedVideo.value = null
    uploadStatus.value = 'idle'
    uploadProgress.value = 0

    // 显示成功提示
    showToast(`已提交「${selectedVideoInfo.name}」的分析任务`, 'success')

    // 跳转前选中本次提交的任务
    store.selectRecord(taskId)
    await router.push('/')
  } catch (error: any) {
    uploadStatus.value = 'idle'
    const data = error.response?.data
    const message: string = data?.error || data?.detail || (Array.isArray(data) && data[0]) || error.message || '处理失败'
    console.error('Upload error:', error)
    uploadError.value = message
    showToast(message, 'error')
  }
}

function clearFile() {
  selectedFile.value = null
}

function getStageLabel(stage: string): string {
  const stageMap: Record<string, string> = {
    'extracting': '分解视频',
    'processing': 'YOLO 推理',
    'packaging': '生成结果',
    'status': '状态更新',
    'complete': '完成'
  }
  return stageMap[stage] || '处理中'
}
</script>

<template>
  <div class="upload-view">
    <Sidebar />

    <main class="main-panel studio-page">
      <div class="page-body">
        <header class="page-title">
          <div>
            <h2><CirclePlus :size="24"/>新建任务</h2>
            <p>选择视频和模型，设置本次细胞追踪分析的参数。</p>
          </div>
        </header>
        <div class="upload-container sheet">
          <!-- 路径提示框 -->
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
              <p class="path-label">当前任务存储路径：</p>
              <p class="path-value" :title="currentOutputPath">{{ currentOutputPath || '未设置' }}</p>
            </div>
          </div>

          <div class="source-heading">
            <h3>分析素材</h3>
            <RouterLink class="page-link" to="/resource-manage">上传视频文件</RouterLink>
          </div>
          <div class="video-selector">
            <label for="video-select" class="video-label">选择视频</label>
            <select
              id="video-select"
              v-model="selectedVideo"
              class="video-select"
              :disabled="isLoadingVideos || uploadStatus !== 'idle'"
            >
              <option :value="null" disabled>请选择视频</option>
              <option v-if="isLoadingVideos" :value="null" disabled>加载中...</option>
              <option v-if="!isLoadingVideos && videos.length === 0" :value="null" disabled>暂无可用视频</option>
              <option v-for="video in videos" :key="video.id" :value="video.id">
                {{ video.name }} ({{ video.size_mb }} MB, {{ formatDuration(video.duration) }}, {{ video.total_frames }} 帧)
              </option>
            </select>
            <p v-if="!isLoadingVideos && videos.length === 0" class="video-warning">
              暂无可用视频。请先到 <RouterLink class="page-link" to="/resource-manage">资源管理</RouterLink> 上传视频。
            </p>
          </div>

          <!-- 模型选择 -->
          <div class="model-selector">
            <label for="model-select" class="model-label">选择模型</label>
            <select
              id="model-select"
              v-model="selectedModel"
              class="model-select"
              :disabled="isLoadingModels || uploadStatus !== 'idle'"
            >
              <option value="" disabled>请选择模型</option>
              <option v-if="isLoadingModels" value="" disabled>加载中...</option>
              <option v-if="!isLoadingModels && models.length === 0" value="" disabled>暂无可用模型</option>
              <option v-for="model in models" :key="model.name" :value="model.name">
                {{ model.name }} ({{ model.size_mb }} MB)
              </option>
            </select>
            <p v-if="!isLoadingModels && models.length === 0" class="model-warning">
              暂无可用模型。请先到 <RouterLink class="page-link" to="/resource-manage">资源管理</RouterLink> 上传模型。
            </p>
          </div>

          <div v-if="projects.length" class="model-selector">
            <label for="project-select" class="model-label">所属科研项目（可选）</label>
            <select id="project-select" v-model="projectId" @change="clearProjectFields" class="model-select" :disabled="uploadStatus !== 'idle'">
              <option :value="null">个人任务，不关联项目</option>
              <option v-for="p in projects" :key="p.id" :value="p.id">{{ p.name }}</option>
            </select>
          </div>

          <div v-if="projectId" class="project-fields">
            <label v-if="groups.length">实验分组
              <select v-model="groupId" class="model-select" :disabled="uploadStatus !== 'idle'">
                <option :value="null">暂不分组</option>
                <option v-for="group in groups" :key="group.id" :value="group.id">{{ group.name }}</option>
              </select>
            </label>
            <label>样本编号
              <input v-model.trim="sample" maxlength="100" placeholder="可选" :disabled="uploadStatus !== 'idle'" />
            </label>
            <label>实验条件
              <input v-model.trim="conditions" maxlength="500" placeholder="可选" :disabled="uploadStatus !== 'idle'" />
            </label>
          </div>

          <!-- 高级参数设置 -->
          <div class="advanced-settings">
            <button class="btn-toggle-settings" :aria-expanded="showAdvancedSettings" @click="showAdvancedSettings = !showAdvancedSettings">
              <span>高级参数设置</span>
              <svg
                class="chevron-icon"
                :class="{ expanded: showAdvancedSettings }"
                fill="none"
                stroke="currentColor"
                viewBox="0 0 24 24"
                xmlns="http://www.w3.org/2000/svg"
              >
                <path
                  stroke-linecap="round"
                  stroke-linejoin="round"
                  stroke-width="2"
                  d="M19 9l-7 7-7-7"
                ></path>
              </svg>
            </button>

            <div v-show="showAdvancedSettings" class="settings-content">
              <div class="setting-item">
                <label for="conf" class="setting-label">
                  置信度阈值 (Confidence)
                  <span class="setting-value">{{ modelParams.conf }}</span>
                </label>
                <input
                  id="conf"
                  type="range"
                  min="0.1"
                  max="0.9"
                  step="0.05"
                  v-model.number="modelParams.conf"
                  class="setting-slider"
                />
                <div class="setting-hint">值越大，检测越严格</div>
              </div>

              <div class="setting-item">
                <label for="imgsz" class="setting-label">
                  图像尺寸 (Image Size)
                  <span class="setting-value">{{ modelParams.imgsz }}px</span>
                </label>
                <select id="imgsz" v-model.number="modelParams.imgsz" class="setting-select">
                  <option value="640">640px (快速)</option>
                  <option value="1024">1024px (平衡)</option>
                  <option value="1280">1280px (精确)</option>
                </select>
                <div class="setting-hint">影响检测精度和处理速度</div>
              </div>

              <div class="setting-item">
                <label for="fps" class="setting-label">
                  输出视频帧率 (FPS)
                  <span class="setting-value">{{ modelParams.fps }}</span>
                </label>
                <select id="fps" v-model.number="modelParams.fps" class="setting-select">
                  <option value="5">5 fps</option>
                  <option value="10">10 fps</option>
                  <option value="15">15 fps</option>
                  <option value="30">30 fps</option>
                </select>
                <div class="setting-hint">输出标注视频的帧率</div>
              </div>
            </div>
          </div>

          <!-- 上传进度 -->
          <div v-if="uploadStatus === 'uploading' || uploadStatus === 'processing'" class="upload-progress">
            <div class="progress-bar">
              <div class="progress-fill" :style="{ width: `${uploadProgress}%` }"></div>
            </div>
            <p class="progress-text">
              <span v-if="uploadStatus === 'uploading'">上传中: {{ uploadProgress }}%</span>
              <span v-else>
                {{ getStageLabel(uploadStage) }}: {{ uploadProgress }}%
              </span>
            </p>
            <!-- 详细进度信息 -->
            <div v-if="uploadStatus === 'processing' && uploadMessage" class="progress-details">
              <p class="progress-message">{{ uploadMessage }}</p>
              <p v-if="currentFrame !== null && totalFrames !== null" class="progress-frame-info">
                帧: {{ currentFrame }} / {{ totalFrames }}
              </p>
            </div>
          </div>

          <!-- 错误提示 -->
          <div v-if="uploadError" class="upload-error">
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
            <span>{{ uploadError }}</span>
            <button class="btn-close-error" @click="uploadError = null" aria-label="关闭错误提示">
              <svg fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M6 18L18 6M6 6l12 12"></path>
              </svg>
            </button>
          </div>

          <div class="upload-actions">
            <button
              class="btn-submit"
              :disabled="(!!route.query.project && loadingProjects) || !selectedVideo || uploadStatus === 'uploading' || uploadStatus === 'processing' || !selectedModel"
              @click="submitUpload"
            >
              {{
                uploadStatus === 'uploading' ? '上传中...' :
                uploadStatus === 'processing' ? '处理中...' :
                !selectedModel ? '请选择模型' :
                '开始分析'
              }}
            </button>
          </div>
        </div>
      </div>
    </main>
  </div>
</template>

<style scoped>
.studio-page .page-body { max-width: 960px; }
.path-info-box { margin-bottom: 20px; padding-bottom: 16px; border-bottom: 1px solid var(--wb-line); }
.source-heading, .btn-toggle-settings, .setting-label {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
}
h3, .btn-toggle-settings span { font-size: 16px; font-weight: 620; }
.video-selector, .model-selector, .project-fields { margin-top: 17px; }
label { display: block; min-width: 0; color: var(--wb-ink); font-weight: 550; }
select, input { margin-top: 6px; }
.video-warning, .model-warning { color: var(--warning-light); margin-top: 6px; font-size: 13px; }
.advanced-settings { margin-top: 24px; border-block: 1px solid var(--wb-line); }
.btn-toggle-settings { width: 100%; cursor: pointer; padding: 16px 0; }
.btn-toggle-settings:hover { color: var(--wb-teal); }
.chevron-icon { width: 18px; height: 18px; transition: transform .2s; }
.chevron-icon.expanded { transform: rotate(180deg); }
.settings-content, .project-fields { display: grid; gap: 18px; grid-template-columns: repeat(auto-fit, minmax(min(205px, 100%), 1fr)); }
.settings-content { padding-bottom: 16px; }
.setting-slider { width: 100%; height: 42px; cursor: pointer; }
.setting-value { color: var(--wb-teal); font-weight: 600; }
.setting-hint { margin-top: 5px; color: var(--wb-soft); font-size: 12px; }
</style>
