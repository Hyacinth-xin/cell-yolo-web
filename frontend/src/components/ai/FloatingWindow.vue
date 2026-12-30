<template>
  <div
    class="floating-window" :class="{ docked, vertical }"
    :style="{ left: position.x + 'px', top: position.y + 'px' }"
  >
    <!-- 悬浮按钮区域 -->
    <div
      class="floating-buttons"
      @mousedown="startDrag"
      @touchstart="startDrag"
    >
      <!-- 机器人按钮 -->
      <button class="window-icon" type="button" aria-label="分析助手" :aria-expanded="isExpanded" @click="toggleChat">
        <svg
          width="20"
          height="20"
          viewBox="0 0 24 24"
          fill="none"
          xmlns="http://www.w3.org/2000/svg"
        >
          <!-- 机器人头部 -->
          <rect x="5" y="3" width="14" height="16" rx="3" stroke="currentColor" stroke-width="2"/>
          <!-- 眼睛 -->
          <circle cx="9" cy="9" r="1.5" fill="currentColor"/>
          <circle cx="15" cy="9" r="1.5" fill="currentColor"/>
          <!-- 天线 -->
          <line x1="12" y1="3" x2="12" y2="1" stroke="currentColor" stroke-width="2" stroke-linecap="round"/>
          <circle cx="12" cy="1" r="1" fill="currentColor"/>
          <!-- 嘴巴 -->
          <path d="M8 14C8 14 10 15.5 12 15.5C14 15.5 16 14 16 14" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/>
          <!-- 耳朵/天线 -->
          <line x1="5" y1="8" x2="3" y2="8" stroke="currentColor" stroke-width="2" stroke-linecap="round"/>
          <line x1="19" y1="8" x2="21" y2="8" stroke="currentColor" stroke-width="2" stroke-linecap="round"/>
        </svg>
      </button>

      <!-- 拖拽手柄 -->
      <div class="window-handle" title="拖动助手，双击复位" @dblclick="handleResize">
        <svg
          width="20"
          height="20"
          viewBox="0 0 24 24"
          fill="none"
          xmlns="http://www.w3.org/2000/svg"
        >
          <line x1="4" y1="6" x2="20" y2="6" stroke="currentColor" stroke-width="2" stroke-linecap="round"/>
          <line x1="4" y1="12" x2="20" y2="12" stroke="currentColor" stroke-width="2" stroke-linecap="round"/>
          <line x1="4" y1="18" x2="20" y2="18" stroke="currentColor" stroke-width="2" stroke-linecap="round"/>
        </svg>
      </div>
    </div>

    <!-- AI对话窗口 -->
    <Transition name="slide-up">
      <div v-if="isExpanded" class="chat-window" :style="chatPlacement" @click.stop>

        <!-- 消息列表 -->
        <div class="chat-messages">
          <MessageList />
        </div>

        <!-- 输入区域 -->
        <div class="chat-input">
          <ChatInput />
        </div>
      </div>
    </Transition>
  </div>
</template>

<script setup lang="ts">
import { useElementBounding, useWindowSize } from '@vueuse/core'
import { assistantDock } from './assistantDock'
import { computed, ref, reactive, onMounted, onUnmounted, watch, nextTick } from 'vue'
import MessageList from '@/components/ai/MessageList.vue'
import ChatInput from '@/components/ai/ChatInput.vue'

const { width, height } = useWindowSize()
const dock = useElementBounding(assistantDock)
const moved = ref(false)
const docked = computed(() => !moved.value && !!assistantDock.value && dock.width.value > 0)
const vertical = computed(() => docked.value && dock.width.value < 50)
const floating = reactive({ x: width.value - 90, y: 90 })
const position = computed(() => docked.value ? { x: dock.left.value, y: dock.top.value } : floating)
const chatPlacement = computed(() => {
  const panelWidth = Math.min(640, width.value - 24)
  const panelHeight = Math.min(450, height.value - 80)
  const x = Math.max(12, Math.min(width.value - 12 - panelWidth,
    docked.value ? position.value.x + 72 : position.value.x + 78 - panelWidth))
  const y = position.value.y + panelHeight + 64 <= height.value ? position.value.y + 52 :
    Math.max(12, position.value.y - panelHeight - 10)
  return { width: panelWidth + 'px', height: panelHeight + 'px',
    left: x - position.value.x + 'px', top: y - position.value.y + 'px' }
})
const isExpanded = ref(false)
const isDragging = ref(false)
const dragOffset = reactive({ x: 0, y: 0 })

const startDrag = (e: MouseEvent | TouchEvent) => {
  isDragging.value = true

  let clientX: number
  let clientY: number

  if ('touches' in e && e.touches[0]) {
    clientX = e.touches[0].clientX
    clientY = e.touches[0].clientY
  } else {
    const mouseEvent = e as MouseEvent
    clientX = mouseEvent.clientX
    clientY = mouseEvent.clientY
  }

  dragOffset.x = clientX - position.value.x
  dragOffset.y = clientY - position.value.y

  document.addEventListener('mousemove', onDrag)
  document.addEventListener('mouseup', stopDrag)
  document.addEventListener('touchmove', onDrag, { passive: false })
  document.addEventListener('touchend', stopDrag)
}

const onDrag = (e: MouseEvent | TouchEvent) => {
  if (!isDragging.value) return

  let clientX: number
  let clientY: number

  if ('touches' in e && e.touches[0]) {
    clientX = e.touches[0].clientX
    clientY = e.touches[0].clientY
  } else {
    const mouseEvent = e as MouseEvent
    clientX = mouseEvent.clientX
    clientY = mouseEvent.clientY
  }

  const newX = clientX - dragOffset.x
  const newY = clientY - dragOffset.y

  moved.value = true
  floating.x = Math.max(0, Math.min(newX, width.value - 78))
  floating.y = Math.max(0, Math.min(newY, height.value - 42))

  if ('preventDefault' in e) {
    e.preventDefault()
  }
}

const stopDrag = () => {
  isDragging.value = false
  document.removeEventListener('mousemove', onDrag)
  document.removeEventListener('mouseup', stopDrag)
  document.removeEventListener('touchmove', onDrag)
  document.removeEventListener('touchend', stopDrag)
}

const toggleChat = () => {
  if (!isDragging.value) {
    isExpanded.value = !isExpanded.value
  }
}

// 滚动聊天消息到底部
function scrollChatToBottom() {
  nextTick(() => {
    const container = document.querySelector('.chat-messages')
    if (container) {
      container.scrollTop = container.scrollHeight
    }
  })
}

// 打开聊天窗口时自动滚到底部
watch(isExpanded, (val) => {
  if (val) {
    scrollChatToBottom()
  }
})

const handleClickOutside = (e: MouseEvent) => {
  const target = e.target as HTMLElement
  const windowElement = document.querySelector('.floating-window')
  if (windowElement && !windowElement.contains(target)) {
    isExpanded.value = false
  }
}

const handleResize = () => {
  if (typeof window !== 'undefined') {
    moved.value = false
    floating.x = Math.max(0, window.innerWidth - 90)
    floating.y = Math.max(0, Math.min(90, window.innerHeight - 42))
  }
}

onMounted(() => {
  document.addEventListener('click', handleClickOutside)
  window.addEventListener('resize', handleResize)
})

onUnmounted(() => {
  document.removeEventListener('click', handleClickOutside)
  window.removeEventListener('resize', handleResize)
  document.removeEventListener('mousemove', onDrag)
  document.removeEventListener('mouseup', stopDrag)
  document.removeEventListener('touchmove', onDrag)
  document.removeEventListener('touchend', stopDrag)
})
</script>

<style scoped>
.floating-window {
  position: fixed;
  z-index: 500;
  cursor: move;
  user-select: none;

}

/* 悬浮按钮区域 */
.floating-buttons {
  touch-action: none;
  display: flex;
  gap: 4px;
  padding: 4px;
  background: var(--wb-paper);
  border: 1px solid var(--border-color);
  border-radius: 12px;
  box-shadow: 0 4px 12px rgba(0, 0, 0, 0.1);
}

.window-icon {
  width: 32px;
  height: 32px;
  border-radius: 8px;
  background: var(--wb-button);
  color: white;
  display: flex;
  align-items: center;
  justify-content: center;
  box-shadow: 0 4px 12px var(--alpha-focus-ring);
  transition: all 0.3s ease;
  cursor: pointer;
  flex-shrink: 0;
}

.window-icon:hover {
  box-shadow: 0 6px 16px var(--alpha-focus-ring);
  transform: scale(1.05);
}

.window-handle {
  width: 32px;
  height: 32px;
  border-radius: 8px;
  background: var(--wb-bg);
  color: var(--text-primary, #333);
  display: flex;
  align-items: center;
  justify-content: center;
  box-shadow: 0 4px 12px rgba(0, 0, 0, 0.15);
  transition: all 0.3s ease;
  flex-shrink: 0;
}

.window-handle:hover {
  box-shadow: 0 6px 16px rgba(0, 0, 0, 0.25);
  transform: scale(1.05);
}

/* AI对话窗口 */
.chat-window {
  position: absolute;

  background: var(--wb-bg);
  border: 1px solid var(--border-color);
  border-radius: 12px;
  box-shadow: 0 8px 24px rgba(0, 0, 0, 0.15);
  display: flex;
  flex-direction: column;
  overflow: hidden;
}

.chat-messages {
  flex: 1;
  overflow-y: auto;
  padding: 12px;
  padding-top: 40px;
}

.chat-input {
  padding: 12px;
  border-top: 1px solid var(--border-color);
  background: var(--wb-paper);
}

/* 动画 */
.slide-up-enter-active,
.slide-up-leave-active {
  transition: all 0.3s ease;
}

.slide-up-enter-from {
  opacity: 0;
  transform: translateY(-10px);
}

.slide-up-leave-to {
  opacity: 0;
  transform: translateY(-10px);
}
.docked .floating-buttons {
  padding: 2px;
  gap: 2px;
  box-shadow: none;
  border-radius: 8px;
}
.docked .window-icon { width: 30px; height: 30px; box-shadow: none; border-radius: 6px; }
.docked .window-handle { width: 22px; height: 30px; box-shadow: none; border-radius: 5px; color: var(--wb-soft); }
.vertical .floating-buttons { flex-direction: column; }
.vertical .window-handle { width: 30px; height: 22px; }
</style>