<script setup lang="ts">
import '@/assets/styles/colors.css'
import { computed, watch, ref } from 'vue'
import axios from 'axios'
import { useUserStore } from '@/stores/userStore'
import { useRoute, useRouter } from 'vue-router'
import { useToast } from '@/composables/useToast'

const account = useUserStore()
const switching = ref(false)
const router = useRouter()
const route = useRoute()
const { showToast } = useToast()

async function toggleLab() {
  const enabled = !account.lab.enabled
  switching.value = true
  try {
    const { data } = await axios.post('/api/lab/switch/', { enabled })
    account.lab = data
    showToast(enabled ? '实验室管理已启用' : '实验室管理已关闭，成员和资源已保留', 'success')
    if (!enabled && route.name === 'lab') await router.replace('/cellTracking')
  } catch {
    showToast('开关未更新，请检查管理员身份及网络连接', 'error')
  } finally {
    switching.value = false
  }
}

interface Props {
  visible: boolean
  modelPath?: string
  outputPath?: string
}

const props = withDefaults(defineProps<Props>(), {
  modelPath: '',
  outputPath: ''
})

const emit = defineEmits<{
  'update:visible': [value: boolean]
  save: [modelPath: string, outputPath: string]
  'browse-model': []
  'browse-output': []
}>()

const dialogVisible = computed({
  get: () => props.visible,
  set: (value: boolean) => emit('update:visible', value)
})

const localModelPath = ref(props.modelPath)
const localOutputPath = ref(props.outputPath)

// 监听 props 变化，更新本地状态
watch(() => props.visible, (visible) => {
  if (visible) {
    localModelPath.value = props.modelPath
    localOutputPath.value = props.outputPath
  }
})

function handleSave() {
  if (localModelPath.value.trim() && localOutputPath.value.trim()) {
    emit('save', localModelPath.value.trim(), localOutputPath.value.trim())
    dialogVisible.value = false
  }
}

function handleCancel() {
  dialogVisible.value = false
}

// ESC 键关闭
function handleKeydown(event: KeyboardEvent) {
  if (event.key === 'Escape' && props.visible) {
    handleCancel()
  }
}

// 监听 visible 变化，添加/移除键盘事件监听
watch(() => props.visible, (visible) => {
  if (visible) {
    document.addEventListener('keydown', handleKeydown)
  } else {
    document.removeEventListener('keydown', handleKeydown)
  }
})
</script>

<template>
  <Teleport to="body">
    <Transition name="dialog">
      <div v-if="visible" class="dialog-overlay" @click.self="handleCancel">
        <div class="dialog-container">
          <div class="dialog-header">
            <h3>设置</h3>
            <button class="btn-close" @click="handleCancel" aria-label="关闭">
              <svg fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M6 18L18 6M6 6l12 12"></path>
              </svg>
            </button>
          </div>

          <div class="dialog-body">
            <div v-if="account.lab.admin" class="setting-item">
              <div class="lab-line">
                <span>实验室管理</span>
                <button type="button" role="switch" aria-label="实验室管理" :aria-checked="account.lab.enabled"
                  :disabled="switching" class="lab-switch" @click="toggleLab">
                  {{ account.lab.enabled ? '已开启' : '已关闭' }}
                </button>
              </div>
              <small>切换后立即对整个实例生效。关闭会隐藏成员和公共模型，保留所有项目。</small>
            </div>
            <!-- 模型存储路径 -->
            <div class="setting-item">
              <label class="setting-label">
                <span class="label-text">本地模型存储路径</span>
              </label>
              <div class="path-input-group">
                <input
                  v-model="localModelPath"
                  type="text"
                  class="path-input"
                  placeholder="请输入模型存储路径"
                />
                <button class="btn-browse" @click="$emit('browse-model')" title="浏览文件夹">
                  <svg fill="none" stroke="currentColor" viewBox="0 0 24 24">
                    <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M3 7v10a2 2 0 002 2h14a2 2 0 002-2V9a2 2 0 00-2-2h-6l-2-2H5a2 2 0 00-2 2z"></path>
                  </svg>
                  浏览
                </button>
              </div>
            </div>

            <!-- 任务存储路径 -->
            <div class="setting-item">
              <label class="setting-label">
                <span class="label-text">本地任务存储路径</span>
              </label>
              <div class="path-input-group">
                <input
                  v-model="localOutputPath"
                  type="text"
                  class="path-input"
                  placeholder="请输入任务存储路径"
                />
                <button class="btn-browse" @click="$emit('browse-output')" title="浏览文件夹">
                  <svg fill="none" stroke="currentColor" viewBox="0 0 24 24">
                    <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M3 7v10a2 2 0 002 2h14a2 2 0 002-2V9a2 2 0 00-2-2h-6l-2-2H5a2 2 0 00-2 2z"></path>
                  </svg>
                  浏览
                </button>
              </div>
            </div>
          </div>

          <div class="dialog-footer">
            <button class="btn btn-cancel" @click="handleCancel">
              取消
            </button>
            <button class="btn btn-save" @click="handleSave">
              保存
            </button>
          </div>
        </div>
      </div>
    </Transition>
  </Teleport>
</template>

<style scoped>
.lab-line { display:flex;align-items:center;justify-content:space-between;color:var(--text-primary) }
.lab-switch { background:var(--bg-input);color:var(--text-secondary);border:1px solid var(--border-color);border-radius:20px;padding:5px 14px;cursor:pointer }
.lab-switch[aria-checked=true] { background:#116c57;color:white;border-color:transparent }
.setting-item small { display:block;color:var(--text-muted);margin-top:8px;line-height:1.6 }

.dialog-overlay {
  position: fixed;
  inset: 0;
  background: var(--bg-overlay);
  backdrop-filter: blur(4px);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 9999;
  padding: 1rem;
}

.dialog-container {
  background: var(--bg-sidebar);
  border: 1px solid var(--border-secondary);
  border-radius: 12px;
  box-shadow: var(--shadow-xl);
  max-width: 540px;
  width: 100%;
  overflow: hidden;
  transition: all 0.3s ease;
}

.dialog-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 1.25rem 1.5rem;
  border-bottom: 1px solid var(--border-secondary);
}

.dialog-header h3 {
  margin: 0;
  font-size: 1.125rem;
  font-weight: 600;
  color: var(--text-primary);
}

.btn-close {
  background: transparent;
  border: none;
  color: var(--text-muted);
  cursor: pointer;
  padding: 0.25rem;
  border-radius: 4px;
  transition: all 0.2s;
  display: flex;
  align-items: center;
  justify-content: center;
}

.btn-close:hover {
  background: var(--wb-bg);
  color: var(--text-secondary);
}

.btn-close svg {
  width: 20px;
  height: 20px;
}

.dialog-body {
  padding: 1.5rem;
  display: flex;
  flex-direction: column;
  gap: 1.5rem;
}

.setting-item {
  display: flex;
  flex-direction: column;
  gap: 0.5rem;
}

.setting-label {
  display: flex;
  align-items: center;
  gap: 0.5rem;
}

.label-text {
  font-size: 0.875rem;
  font-weight: 500;
  color: var(--text-primary);
}

.path-input-group {
  display: flex;
  gap: 0.5rem;
}

.path-input {
  flex: 1;
  padding: 0.625rem 0.875rem;
  background: var(--bg-record);
  border: 1px solid var(--border-color);
  border-radius: 6px;
  font-size: 0.875rem;
  color: var(--text-primary);
  transition: all 0.2s;
}

.path-input::placeholder {
  color: var(--text-muted);
}

.path-input:focus {
  outline: none;
  border-color: var(--accent-blue);
  box-shadow: 0 0 0 3px var(--alpha-focus);
}

.btn-browse {
  padding: 0.625rem 1rem;
  background: var(--bg-record-hover);
  border: 1px solid var(--border-color);
  border-radius: 6px;
  font-size: 0.875rem;
  font-weight: 500;
  color: var(--text-secondary);
  cursor: pointer;
  transition: all 0.2s;
  display: flex;
  align-items: center;
  gap: 0.5rem;
  white-space: nowrap;
}

.btn-browse:hover {
  background: var(--bg-hover);
  border-color: var(--border-hover);
}

.btn-browse svg {
  width: 16px;
  height: 16px;
}

.dialog-footer {
  padding: 1rem 1.5rem;
  display: flex;
  gap: 0.75rem;
  justify-content: flex-end;
  border-top: 1px solid var(--border-secondary);
}

.btn {
  padding: 0.625rem 1.25rem;
  border-radius: 6px;
  font-size: 0.875rem;
  font-weight: 500;
  cursor: pointer;
  transition: all 0.2s;
  border: none;
}

.btn-cancel {
  background: transparent;
  color: var(--text-secondary);
  border: 1px solid var(--border-color);
}

.btn-cancel:hover {
  background: var(--wb-bg);
  border-color: var(--text-muted);
}

.btn-save {
  background: var(--accent-info);
  color: white;
}

.btn-save:hover {
  background: var(--accent-info-hover);
}

/* 动画效果 */
.dialog-enter-active,
.dialog-leave-active {
  transition: all 0.3s ease;
}

.dialog-enter-from,
.dialog-leave-to {
  opacity: 0;
}

.dialog-enter-from .dialog-container,
.dialog-leave-to .dialog-container {
  transform: scale(0.95) translateY(-10px);
}

.dialog-enter-to .dialog-container,
.dialog-leave-from .dialog-container {
  transform: scale(1) translateY(0);
}
.dialog-container { border-radius: var(--wb-radius); max-height: 92dvh; overflow: auto; min-width: 0; }
.path-input { min-width: 0; }
</style>