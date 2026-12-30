<script setup lang="ts">
import '@/assets/styles/colors.css'
import { ref, watch } from 'vue'
import type { AnalysisRecord } from '@/stores/analysisStore'

const props = defineProps<{
  record: AnalysisRecord
}>()

const emit = defineEmits<{
  videoError: []
}>()

// 视频播放器引用
const originalVideoRef = ref<HTMLVideoElement | null>(null)
const annotatedVideoRef = ref<HTMLVideoElement | null>(null)

// 视频加载错误状态
const originalVideoError = ref(false)
const annotatedVideoError = ref(false)

// 视频布局模式：'side-by-side' (并排) 或 'stacked' (上下)
const videoLayoutMode = ref<'side-by-side' | 'stacked'>('side-by-side')

// 慢放便于观察轨迹。两路视频的默认值和当前值都使用菜单标示的实际倍率。
const defaultRate = 0.5
const playbackRates = [0.25, 0.5, 1, 2]
const currentPlaybackRate = ref(defaultRate)
const showRateMenu = ref(false)

watch(() => props.record.task_id, () => {
  currentPlaybackRate.value = defaultRate
  showRateMenu.value = false
  originalVideoError.value = false
  annotatedVideoError.value = false
})

// 切换视频布局模式
function toggleVideoLayout() {
  videoLayoutMode.value = videoLayoutMode.value === 'side-by-side' ? 'stacked' : 'side-by-side'
}

// 切换速率菜单显示
function toggleRateMenu() {
  showRateMenu.value = !showRateMenu.value
}

function closeRateMenuOnExit(event: FocusEvent) {
  if (!(event.currentTarget as HTMLElement).contains(event.relatedTarget as Node | null)) {
    showRateMenu.value = false
  }
}

function setPlaybackRate(rate: number) {
  currentPlaybackRate.value = rate
  showRateMenu.value = false
}

// 通过浏览器自带控件调整一路时，同步另一条视频和菜单显示。
function onNativeRateChange(event: Event) {
  const video = event.currentTarget as HTMLVideoElement
  if (video.playbackRate !== currentPlaybackRate.value) {
    setPlaybackRate(video.playbackRate)
  }
}

// 同时播放功能
function handlePlayBoth() {
  if (originalVideoRef.value && originalVideoRef.value.paused) {
    originalVideoRef.value.play()
  }
  if (annotatedVideoRef.value && annotatedVideoRef.value.paused) {
    annotatedVideoRef.value.play()
  }
}

// 同时暂停功能
function handlePauseBoth() {
  if (originalVideoRef.value && !originalVideoRef.value.paused) {
    originalVideoRef.value.pause()
  }
  if (annotatedVideoRef.value && !annotatedVideoRef.value.paused) {
    annotatedVideoRef.value.pause()
  }
}

// 回到开始并暂停功能
function handleRewindBoth() {
  if (originalVideoRef.value) {
    originalVideoRef.value.currentTime = 0
    originalVideoRef.value.pause()
  }
  if (annotatedVideoRef.value) {
    annotatedVideoRef.value.currentTime = 0
    annotatedVideoRef.value.pause()
  }
}

// 获取视频 URL
function getVideoUrl(taskId: string): string {
  return `/api/video/${taskId}/`
}

// 获取原始视频 URL
function getOriginalVideoUrl(taskId: string): string {
  return `/api/original-video/${taskId}/`
}

// 处理视频错误
function handleVideoError(event: Event) {
  const target = event.target as HTMLVideoElement
  if (target === originalVideoRef.value) {
    originalVideoError.value = true
  } else if (target === annotatedVideoRef.value) {
    annotatedVideoError.value = true
  }
  emit('videoError')
}
</script>

<template>
  <div class="video-comparison">
    <!-- 统计卡片 -->
    <div class="stats-grid">
      <div class="stat-card">
        <div class="stat-icon">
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
              d="M17 20h5v-2a3 3 0 00-5.356-1.857M17 20H7m10 0v-2c0-.656-.126-1.283-.356-1.857M7 20H2v-2a3 3 0 015.356-1.857M7 20v-2c0-.656.126-1.283.356-1.857m0 0a5.002 5.002 0 019.288 0M15 7a3 3 0 11-6 0 3 3 0 016 0zm6 3a2 2 0 11-4 0 2 2 0 014 0zM7 10a2 2 0 11-4 0 2 2 0 014 0z"
            ></path>
          </svg>
        </div>
        <div class="stat-content">
          <p class="stat-label">{{ record.result?.raw_cell_count == null ? '轨迹数（旧版）' : '保留轨迹 / 原始轨迹' }}</p>
          <p class="stat-value">
            {{ record.result?.cell_count ?? '—' }}<template v-if="record.result?.raw_cell_count != null"> / {{ record.result.raw_cell_count }}</template>
          </p>
        </div>
      </div>

      <div class="stat-card">
        <div class="stat-icon">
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
              d="M7 4v16M17 4v16M3 8h4m10 0h4M3 12h18M3 16h4m10 0h4M4 20h16a1 1 0 001-1V5a1 1 0 00-1-1H4a1 1 0 00-1 1v14a1 1 0 001 1z"
            ></path>
          </svg>
        </div>
        <div class="stat-content">
          <p class="stat-label">总帧数</p>
          <p class="stat-value">{{ record.result?.total_frames || 0 }}</p>
        </div>
      </div>

      <div class="stat-card">
        <div class="stat-icon">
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
              d="M12 8v4l3 3m6-3a9 9 0 11-18 0 9 9 0 0118 0z"
            ></path>
          </svg>
        </div>
        <div class="stat-content">
          <p class="stat-label">视频时长</p>
          <p class="stat-value">
            {{ record.result?.video_duration || 0 }}s
          </p>
        </div>
      </div>
    </div>

    <!-- 视频播放器区域（支持并排和上下布局） -->
    <div
      v-if="record.video_path || record.result?.output_video_path"
      class="videos-wrapper"
      :class="`videos-wrapper-${videoLayoutMode}`"
    >
      <!-- 原始视频播放器 -->
      <div v-if="record.video_path" class="video-section video-section-half">
        <h3>原始视频</h3>
        <div class="video-container">
          <video
            ref="originalVideoRef"
            :src="getOriginalVideoUrl(record.task_id)"
            :defaultPlaybackRate.prop="currentPlaybackRate"
            :playbackRate.prop="currentPlaybackRate"
            @ratechange="onNativeRateChange"
            controls
            class="video-player"
            @error="handleVideoError"
          >
            您的浏览器不支持视频播放
          </video>
          <div v-if="originalVideoError" class="video-placeholder">
            <svg
              class="placeholder-icon"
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
            <p class="placeholder-text">无法播放视频</p>
            <p class="placeholder-hint">请检查文件是否存在以及浏览器是否支持此格式</p>
          </div>
        </div>
      </div>

      <!-- 分隔线 -->
      <div v-if="record.video_path && record.result?.output_video_path" class="video-divider"></div>

      <!-- 标注视频播放器 -->
      <div v-if="record.result?.output_video_path" class="video-section video-section-half">
        <h3>标注视频</h3>
        <div class="video-container">
          <video
            ref="annotatedVideoRef"
            :src="getVideoUrl(record.task_id)"
            :defaultPlaybackRate.prop="currentPlaybackRate"
            :playbackRate.prop="currentPlaybackRate"
            @ratechange="onNativeRateChange"
            controls
            class="video-player"
            @error="handleVideoError"
          >
            您的浏览器不支持视频播放
          </video>
          <div v-if="annotatedVideoError" class="video-placeholder">
            <svg
              class="placeholder-icon"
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
            <p class="placeholder-text">无法播放视频</p>
            <p class="placeholder-hint">请检查文件是否存在以及浏览器是否支持此格式</p>
          </div>
        </div>
      </div>
    </div>

    <!-- 视频功能栏 -->
    <div v-if="record.video_path || record.result?.output_video_path" class="video-controls-bar">
      <button class="btn-control btn-control-primary layout-switch" @click="toggleVideoLayout">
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
            d="M4 8V4m0 0h4M4 4l5 5m11-1V4m0 0h-4m4 0l-5 5M4 16v4m0 0h4m-4 0l5-5m11 5l-5-5m5 5v-4m0 4h-4"
          ></path>
        </svg>
        {{ videoLayoutMode === 'side-by-side' ? '分行显示' : '并排显示' }}
      </button>
      <button class="btn-control" @click="handlePlayBoth">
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
            d="M14.752 11.168l-3.197-2.132A1 1 0 0010 9.87v4.263a1 1 0 001.555.832l3.197-2.132a1 1 0 000-1.664z"
          ></path>
          <path
            stroke-linecap="round"
            stroke-linejoin="round"
            stroke-width="2"
            d="M21 12a9 9 0 11-18 0 9 9 0 0118 0z"
          ></path>
        </svg>
        同时播放
      </button>
      <button class="btn-control" @click="handlePauseBoth">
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
            d="M10 9v6m4-6v6m7-3a9 9 0 11-18 0 9 9 0 0118 0z"
          ></path>
        </svg>
        同时暂停
      </button>
      <!-- 按帧查看使用独立的「逐帧分析」页签，按帧号向后端取图。 -->
      <button class="btn-control" @click="handleRewindBoth">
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
            d="M3 10h10a8 8 0 018 8v2M3 10l6 6m-6-6l6-6"
          ></path>
        </svg>
        回到开始并暂停
      </button>
      <div class="rate-control-wrapper" @keydown.esc="showRateMenu = false"
           @focusout="closeRateMenuOnExit">
        <button class="btn-control" :aria-expanded="showRateMenu" @click="toggleRateMenu">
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
              d="M12 8v4l3 3m6-3a9 9 0 11-18 0 9 9 0 0118 0z"
            ></path>
          </svg>
          播放速度 {{ currentPlaybackRate }}×{{ currentPlaybackRate === defaultRate ? '（默认）' : '' }}
          <svg
            fill="none"
            stroke="currentColor"
            viewBox="0 0 24 24"
            xmlns="http://www.w3.org/2000/svg"
            class="dropdown-arrow"
            :class="{ 'dropdown-arrow-open': showRateMenu }"
          >
            <path
              stroke-linecap="round"
              stroke-linejoin="round"
              stroke-width="2"
              d="M19 9l-7 7-7-7"
            ></path>
          </svg>
        </button>
        <div v-if="showRateMenu" class="rate-dropdown-menu">
          <button
            v-for="rate in playbackRates"
            :key="rate"
            class="rate-option"
            :class="{ 'rate-option-active': rate === currentPlaybackRate }"
            @click="setPlaybackRate(rate)"
          >
            {{ rate }}×{{ rate === defaultRate ? '（默认）' : '' }}
          </button>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.video-comparison {
  container-type: inline-size;
  display: flex;
  flex-direction: column;
  gap: 0.7rem;
}

.stats-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(200px, 100%), 1fr));
  gap: 1rem;
}

.stat-card {
  background: var(--bg-card);
  border: 1px solid var(--border-color);
  border-radius: 8px;
  padding: 1.25rem;
  display: flex;
  gap: 1rem;
  align-items: center;
  transition: background 0.3s, border-color 0.3s;
}

.stat-icon {
  width: 48px;
  height: 48px;
  background: var(--alpha-badge);
  border-radius: 8px;
  display: flex;
  align-items: center;
  justify-content: center;
  color: var(--accent-blue);
  flex-shrink: 0;
  transition: background 0.3s;
}

.stat-icon svg {
  width: 24px;
  height: 24px;
}

.stat-content {
  flex: 1;
}

.stat-label {
  font-size: 0.875rem;
  color: var(--text-muted);
  margin: 0 0 0.25rem 0;
  transition: color 0.3s;
}

.stat-value {
  font-size: 1.75rem;
  font-weight: 600;
  color: var(--text-primary);
  margin: 0;
  transition: color 0.3s;
}

/* VideoPlayer 样式 */
.video-section {
  margin-bottom: 2rem;
}

.videos-wrapper {
  display: flex;
  gap: 0;
  margin-bottom: 2rem;
  align-items: flex-start;
}

/* 并排布局（默认） */
.videos-wrapper-side-by-side {
  flex-direction: row;
}

/* 上下布局 */
.videos-wrapper-stacked {
  flex-direction: column;
}

.video-section-half {
  flex: 1;
  margin-bottom: 0;
  min-width: 0;
  width: 100%;
}

/* 上下布局时，视频区域占满整个宽度 */
.videos-wrapper-stacked .video-section-half {
  flex: none;
  width: 100%;
}

.video-divider {
  width: 1px;
  background: var(--border-color);
  margin: 0 1.5rem;
  flex-shrink: 0;
  transition: background 0.3s;
}

/* 上下布局时的分隔线样式 */
.videos-wrapper-stacked .video-divider {
  width: 100%;
  height: 1px;
  margin: 1.5rem 0;
}

.video-controls-bar {
  display: flex;
  justify-content: center;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.625rem;
  width: 100%;
  padding: 0.875rem;
  background: var(--bg-card);
  border: 1px solid var(--border-color);
  border-radius: 10px;
  transition: background 0.3s, border-color 0.3s;
}

.btn-control {
  padding: 0.625rem 0.875rem;
  white-space: nowrap;
  background: var(--bg-input);
  color: var(--text-secondary);
  border: 1px solid var(--border-color);
  border-radius: 8px;
  font-size: 0.9375rem;
  cursor: pointer;
  transition: all 0.2s;
  display: flex;
  align-items: center;
  gap: 0.625rem;
}

.btn-control:hover {
  background: var(--bg-hover);
  border-color: var(--text-muted);
}

.btn-control svg {
  width: 18px;
  height: 18px;
}

.btn-control-primary {
  background: var(--wb-button);
  color: #fff;
  border-color: var(--accent-blue);
  transition: all 0.2s;
}

.btn-control-primary:hover {
  background: var(--accent-blue-hover);
  border-color: var(--accent-blue-hover);
}

.video-section h3 {
  font-size: 1.25rem;
  font-weight: 600;
  color: var(--text-primary);
  margin: 0 0 1rem 0;
  transition: color 0.3s;
}

.video-container {
  position: relative;
  background: var(--bg-main);
  border-radius: 8px;
  overflow: hidden;
  transition: background 0.3s;
}

.video-placeholder {
  position: absolute;
  top: 0;
  left: 0;
  right: 0;
  bottom: 0;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  background: var(--alpha-toast);
  transition: background 0.3s;
}

.placeholder-icon {
  width: 64px;
  height: 64px;
  color: var(--text-muted);
  margin-bottom: 1rem;
  transition: color 0.3s;
}

.placeholder-text {
  font-size: 1rem;
  color: var(--text-secondary);
  margin: 0 0 0.5rem 0;
  transition: color 0.3s;
}

.placeholder-hint {
  font-size: 0.875rem;
  color: var(--text-muted);
  margin: 0;
  transition: color 0.3s;
}

.video-container {
  background: var(--bg-video);
  border-radius: 8px;
  overflow: hidden;
  border: 1px solid var(--border-color);
  transition: border-color 0.3s;
}

.video-player {
  width: 100%;
  height: auto;
  display: block;
  max-height: 600px;
}

/* 上下布局时，让视频撑满宽度并调整最大高度 */
.videos-wrapper-stacked .video-player {
  max-height: 500px;
  object-fit: contain;
}

/* 速率控制下拉菜单 */
.rate-control-wrapper {
  position: relative;
}

.rate-dropdown-menu {
  display: flex;
  flex-direction: column;
  position: absolute;
  bottom: calc(100% + 8px);
  right: 0;
  width: 100%;
  white-space: nowrap;
  background: var(--bg-input);
  border: 1px solid var(--border-color);
  border-radius: 6px;
  padding: 0.5rem 0;
  z-index: 100;
  box-shadow: var(--shadow-lg);
}

.rate-option {
  width: 100%;
  padding: 0.5rem 1rem;
  background: transparent;
  color: var(--text-secondary);
  border: none;
  text-align: left;
  cursor: pointer;
  transition: all 0.2s;
  font-size: 0.875rem;
}

.rate-option:hover {
  background: var(--bg-hover);
}

.rate-option-active {
  background: var(--wb-button);
  color: #fff;
}

.rate-option-active:hover {
  background: var(--accent-blue-hover);
}

.dropdown-arrow {
  width: 12px;
  height: 12px;
  transition: transform 0.2s;
  margin-left: auto;
}

.dropdown-arrow-open {
  transform: rotate(180deg);
}
@container (max-width: 640px) {
  .videos-wrapper { flex-direction: column; gap: 1.25rem; }
  .video-section-half { flex: none; }
  .video-divider, .layout-switch { display: none; }
  .video-player { max-height: 50vh; object-fit: contain; }
}
.stat-card { border-radius: var(--wb-radius); }
.video-container { background: var(--bg-video); border-radius: 12px; }
.video-controls-bar { border-radius: 12px; }
@container (max-width: 440px) {
  .video-controls-bar { padding: 8px; gap: 6px; }
  .btn-control { padding: 8px; font-size: 13px; }
  .stat-card { padding: 12px; }
  .stat-value { font-size: 20px; }
}
</style>
