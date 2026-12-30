<script setup lang="ts">
import { computed, onUnmounted, ref, watch } from 'vue'
import axios from 'axios'
import { AlertTriangle, Archive, ArrowLeft, Clock3, HardDrive, RefreshCw, RotateCcw, Trash2 } from 'lucide-vue-next'
import Sidebar from '@/components/common/layout/Sidebar.vue'
import ConfirmDialog from '@/components/common/dialog/ConfirmDialog.vue'
import { useUserStore } from '@/stores/userStore'
import { useAnalysisStore } from '@/stores/analysisStore'
import { showToast } from '@/composables/useToast'
import {
  emptyConfirmation, formatBytes, retentionConfirmation, storageSummary, taskConfirmation,
  type Confirmation, type StorageChange, type StorageSnapshot,
} from '@/lib/storage'

const users = useUserStore()
const history = useAnalysisStore()
const username = computed(() => users.currentUser?.username)
const snapshot = ref<StorageSnapshot | null>(null)
const summary = computed(() => snapshot.value && storageSummary(snapshot.value))
const trashMode = ref(true)
const tasks = computed(() => trashMode.value ? summary.value?.trash : summary.value?.active)
const loading = ref(false)
const saving = ref(false)
const busy = computed(() => loading.value || saving.value)
const error = ref('')
const actionWarnings = ref<string[]>([])
const warnings = computed(() => [...new Set([
  ...actionWarnings.value, ...(snapshot.value?.warnings ?? []),
])].filter(message => message !== error.value))
const pending = ref<Confirmation | null>(null)
let version = 0
let unmounted = false

function errorText(cause: unknown) {
  if (axios.isAxiosError(cause)) {
    if ([401, 403].includes(cause.response?.status ?? 0)) return '登录状态已失效，请退出后重新登录。'
    if (cause.response?.data?.error) return cause.response.data.error
  }
  return '无法连接存储服务，请检查连接后刷新。'
}

async function refresh() {
  const owner = username.value
  if (!owner || saving.value || unmounted) return
  const current = ++version
  pending.value = null
  error.value = ''
  loading.value = true
  try {
    const { data } = await axios.get<StorageSnapshot>('/api/storage/', { params: { username: owner } })
    if (current === version) snapshot.value = data
  } catch (cause) {
    if (current !== version) return
    snapshot.value = null
    error.value = errorText(cause)
  } finally {
    if (current === version) loading.value = false
  }
}

watch(username, (_, previous) => {
  version++
  snapshot.value = null
  pending.value = null
  actionWarnings.value = []
  saving.value = false
  // 打开存储页时保留当前任务，只有切换账号才清除选择。
  if (previous !== undefined) history.clearSelection()
  void refresh()
}, { immediate: true })

onUnmounted(() => {
  unmounted = true
  version++
})

async function submit(change: StorageChange) {
  const owner = username.value
  if (busy.value || !owner || !snapshot.value) return
  saving.value = true
  pending.value = null
  actionWarnings.value = []
  try {
    const { data } = await axios.post<{ message: string; freed_bytes: number; warnings?: string[] }>(
      '/api/storage/', { username: owner, ...change },
    )
    if (owner !== username.value) return
    const freed = data.freed_bytes > 0 ? ` · 已释放 ${formatBytes(data.freed_bytes)}` : ''
    if (data.warnings?.length) {
      actionWarnings.value = data.warnings
      showToast(`操作有 ${data.warnings.length} 条提醒，请查看详情${freed}`, 'warning', 6000)
    } else {
      showToast(data.message + freed, 'success')
    }
  } catch (cause) {
    if (owner === username.value) {
      const message = errorText(cause)
      actionWarnings.value = [message]
      showToast(message, 'error', 6000)
    }
  } finally {
    // 清理中途失败也可能只完成了部分操作，重新读取磁盘和历史记录。
    if (owner === username.value) {
      saving.value = false
      history.clearAllCaches()
      void history.loadHistoryTasks()
      void refresh()
    }
  }
}

function chooseRetention(event: Event) {
  const select = event.target as HTMLSelectElement
  const days = Number(select.value)
  select.value = String(snapshot.value?.retention_days)
  if (days === 0) void submit({ action: 'retention', retention_days: 0, confirm: true })
  else if (days === 7 || days === 30) pending.value = retentionConfirmation(days)
}

function deletionTime(value: string) {
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString('zh-CN', {
    dateStyle: 'medium', timeStyle: 'short',
  })
}
</script>

<template>
  <div class="storage-view">
    <Sidebar class="storage-sidebar" @storage-changed="refresh" />
    <main :aria-busy="busy">
      <div class="content">
        <RouterLink to="/" class="back"><ArrowLeft :size="16" />返回分析</RouterLink>
        <header class="line">
          <h1><HardDrive :size="24" />存储管理</h1>
          <button :disabled="busy" @click="refresh">
            <RefreshCw :size="15" :class="{ spinning: busy }" />
            {{ saving ? '处理中' : loading ? '统计中' : '刷新' }}
          </button>
        </header>

        <details v-if="warnings.length" class="notice" open>
          <summary>存储提醒（{{ warnings.length }}）</summary>
          <p v-for="warning in warnings" :key="warning">{{ warning }}</p>
        </details>
        <p v-if="error" role="alert" class="notice"><AlertTriangle :size="18" />{{ error }}</p>
        <p v-else-if="!snapshot" role="status" class="placeholder">正在统计文件大小…</p>
        <template v-if="snapshot && summary">
          <section class="panel overview" aria-label="空间占用">
            <div class="line">
              <div><span>当前账号占用</span><strong>{{ formatBytes(summary.total) }}</strong></div>
              <span>任务中可精简 {{ formatBytes(snapshot.usage.intermediate) }}</span>
            </div>
            <div class="bar" aria-hidden="true">
              <i v-for="item in summary.segments" :key="item.label"
                :style="{ flexGrow: item.bytes, background: item.color }" />
            </div>
            <div class="legend">
              <div v-for="item in summary.segments" :key="item.label">
                <i :style="{ background: item.color }" />{{ item.label }}
                <b>{{ formatBytes(item.bytes) }}</b>
              </div>
            </div>
          </section>

          <section class="panel" aria-label="任务文件">
            <div class="modes">
              <button :aria-pressed="trashMode" @click="trashMode = true">
                <Trash2 :size="17" />回收站<span>{{ summary.trash.length }}</span>
              </button>
              <button :aria-pressed="!trashMode" @click="trashMode = false">
                <Archive :size="17" />精简任务<span>{{ summary.active.length }}</span>
              </button>
            </div>
            <template v-if="trashMode">
              <div class="line policy">
                <div>
                  <label for="retention"><Clock3 :size="16" />自动清理</label>
                  <p>按移入回收站的时间计算，启动程序或打开本页时检查。到期后永久删除。</p>
                </div>
                <select id="retention" :disabled="busy" :value="snapshot.retention_days" @change="chooseRetention">
                  <option value="0">永不自动清理</option>
                  <option value="7">保留 7 天</option>
                  <option value="30">保留 30 天</option>
                </select>
              </div>
              <div v-if="summary.trash.length" class="line cleanup">
                <span>{{ summary.purgeable.length }} 个任务可清理，预计释放 {{ formatBytes(summary.purgeBytes) }}</span>
                <button class="danger" :disabled="busy || !summary.purgeable.length"
                  @click="pending = emptyConfirmation(summary)">
                  <Trash2 :size="15" />清空回收站
                </button>
              </div>
            </template>
            <p v-else class="policy">
              精简会删除中间文件，保留分析结果和 ZIP 分享功能。之后从视频读取帧，画面可能有压缩差异。
            </p>

            <ul v-if="tasks?.length">
              <li v-for="task in tasks" :key="task.task_id" class="line task">
                <div class="details">
                  <h2>{{ task.task_name || task.video_name || task.task_id }}</h2>
                  <p v-if="task.task_name && task.video_name">{{ task.video_name }}</p>
                  <p>任务 ID {{ task.task_id }}</p>
                  <p v-if="task.deleted_at">{{ deletionTime(task.deleted_at) }} 移入回收站</p>
                  <p v-if="task.reason" class="reason">{{ task.reason }}</p>
                </div>
                <div class="size">
                  <b>{{ formatBytes(task.bytes) }}</b>
                  <p v-if="!trashMode && task.can_compact">可释放 {{ formatBytes(task.intermediate_bytes) }}</p>
                </div>
                <div v-if="trashMode" class="buttons">
                  <button :disabled="busy" @click="submit({ action: 'restore', task_id: task.task_id })">
                    <RotateCcw :size="15" />恢复
                  </button>
                  <button class="danger" :disabled="busy || !task.can_purge"
                    @click="pending = taskConfirmation('purge', task)">永久删除</button>
                </div>
                <button v-else :disabled="busy || !task.can_compact" @click="pending = taskConfirmation('compact', task)">
                  <Archive :size="15" />精简
                </button>
              </li>
            </ul>
            <div v-else class="placeholder">
              <Trash2 v-if="trashMode" :size="32" />
              <Archive v-else :size="32" />
              <h2>{{ trashMode ? '回收站为空' : '暂无分析任务' }}</h2>
              <p v-if="trashMode">从历史记录移除的任务会显示在这里。</p>
            </div>
          </section>
        </template>
      </div>
    </main>
    <ConfirmDialog
      :visible="!!pending"
      :type="pending?.change.action === 'compact' ? 'warning' : 'danger'"
      :title="pending?.title"
      :message="pending?.message"
      :confirm-text="pending?.confirmText"
      @cancel="pending = null"
      @confirm="pending && submit(pending.change)"
    />
  </div>
</template>

<style scoped>
.storage-view {
  --rule: color-mix(in srgb, var(--text-primary) 15%, transparent);
  --primary: var(--wb-teal);
  --red: #bb2b33;
  --amber: #914b08;
  position: fixed;
  inset: 0;
  display: flex;
  background: var(--bg-main);
  color: var(--text-primary);
  font-size: 14px;
  line-height: 1.55;
}

:global(.dark .storage-view) {
  --primary: var(--accent-blue);
  --red: #ff8989;
  --amber: #f7bc76;
}

main { flex: 1; min-width: 0; overflow-y: auto; }
.content { max-width: 1240px; margin: 0 auto; padding: var(--wb-gap) var(--wb-gap) 100px; }
.line, .buttons, button, label, h1, .back, .modes {
  display: flex;
  align-items: center;
  gap: 8px;
}
.line { flex-wrap: wrap; justify-content: space-between; gap: 16px; }
h1 { font-size: var(--wb-title); font-weight: 650; gap: 12px; }
h2, label, b { font-weight: 600; }
p, .overview, .cleanup, .back { color: var(--text-secondary); }
b { color: var(--text-primary); font-variant-numeric: tabular-nums; }
.back { display: none; margin-bottom: 14px; width: fit-content; }
button, select {
  cursor: pointer;
  color: var(--text-primary);
  font-size: 14px;
  padding: 7px 12px;
  background: var(--bg-card);
  border: 1px solid var(--rule);
  border-radius: 7px;
  white-space: nowrap;
}
button:hover:enabled, select:hover:enabled { background: var(--alpha-focus); border-color: currentColor; }
button:disabled, select:disabled { opacity: .48; cursor: not-allowed; }
button.danger { color: var(--red); }
button.danger:hover:enabled { background: var(--danger-bg); }
button:focus-visible, select:focus-visible { outline: 2px solid var(--primary); outline-offset: 2px; }
.notice, .panel { background: var(--bg-card); border: 1px solid var(--rule); border-radius: 12px; margin-top: 18px; }
.notice { padding: 12px 18px; overflow-wrap: anywhere; }
p.notice { display: flex; align-items: center; gap: 10px; }
.notice summary { cursor: pointer; font-weight: 600; }
.notice p { margin-top: 6px; }
.notice svg { flex: none; }
.notice, .reason { color: var(--amber); }
.overview, .policy, .cleanup, .task { padding: 20px 24px; }
.overview strong { font-size: 27px; line-height: 1.2; font-weight: 650; color: var(--text-primary); margin-left: 14px; }
.bar { display: flex; background: var(--rule); border-radius: 6px; height: 11px; overflow: hidden; margin: 18px 0; }
.legend { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px; }
.legend i { display: inline-block; width: 10px; height: 10px; border-radius: 3px; margin-right: 7px; }
.legend b { display: block; font-size: 16px; margin-left: 17px; }
.modes { padding: 0 24px; gap: 28px; }
.modes button {
  padding: 16px 0 13px;
  border: 0;
  border-bottom: 3px solid transparent;
  border-radius: 0;
  background: none;
  font-weight: 600;
  color: var(--text-secondary);
}
.modes button[aria-pressed=true], .modes button:hover:enabled {
  background: none;
  color: var(--primary);
  border-color: currentColor;
}
.modes span { padding: 0 7px; font-size: 12px; border-radius: 12px; background: var(--alpha-focus); }
.policy, .cleanup, .task, .placeholder { border-top: 1px solid var(--rule); }
.policy { background: color-mix(in srgb, var(--text-primary) 3%, transparent); }
.policy p, .task p { margin-top: 3px; font-size: 13px; }
.policy div { flex: 1 1 280px; }
.cleanup { padding-block: 14px; }
.task { gap: 24px; }
.details { flex: 1 1 170px; min-width: 0; overflow-wrap: anywhere; }
.size { text-align: right; }
.placeholder { padding: 54px 16px; display: grid; gap: 8px; justify-items: center; text-align: center; }
.placeholder svg { color: var(--text-muted); margin-bottom: 6px; }
@media (max-width: 1024px) {
  .legend { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .task { gap: 12px; }
  .details { flex-basis: 100%; }
  .size { text-align: left; }
}
@media (max-width: 760px) {

  .back { display: flex; }
  .overview, .policy, .cleanup, .task { padding: 16px; }
  .modes { padding: 0 16px; gap: 16px; flex-wrap: wrap; }
  .modes button { gap: 5px; }
  .overview strong { font-size: 23px; margin-left: 8px; }
}
@media (prefers-reduced-motion: no-preference) {
  .spinning { animation: spin 1s linear infinite; }
  @keyframes spin { to { transform: rotate(360deg); } }
}
h1 svg { color: var(--wb-teal); }
.panel { border-color: var(--wb-line); border-radius: var(--wb-radius); }
@media (max-width: 500px) {
  .modes button { flex-wrap: wrap; white-space: normal; }
  .legend { grid-template-columns: minmax(0,1fr); }
  .line > div { min-width: 0; overflow-wrap: anywhere; }
}
</style>
