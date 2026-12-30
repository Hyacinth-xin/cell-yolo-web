<script setup lang="ts">
import { ref } from 'vue'
import { ScanLine, Columns2, Waypoints, ChartNoAxesCombined, Layers, ChevronDown, Download,
  FileSpreadsheet, FileJson, Video, Package } from 'lucide-vue-next'
import type { AnalysisRecord } from '@/stores/analysisStore'
type TabType = 'workbench' | 'video' | 'cell' | 'chart' | 'frame'
defineProps<{
  record: AnalysisRecord
  isExportingCsv: boolean
  isExportingJson: boolean
  isDownloadingVideo: boolean
  isDownloadingDataPackage: boolean
  activeTab: TabType
}>()
const emit = defineEmits<{
  export: [format: 'csv' | 'json']
  download: []
  downloadDataPackage: []
  tabChange: [tab: TabType]
}>()
const tabs = [
  ['workbench','动态标注', Layers], ['video','原视频对比', Columns2],
  ['cell','细胞详情',Waypoints], ['chart','图表绘制',ChartNoAxesCombined], ['frame','逐帧分析',ScanLine],
] as const
const downloads = ref<HTMLDialogElement>()
function showDownloads(event: MouseEvent) {
  const menu = downloads.value
  if (!menu) return
  const rect = (event.currentTarget as HTMLElement).getBoundingClientRect()
  menu.style.top = Math.min(rect.bottom + 5, Math.max(0, window.innerHeight - 200)) + 'px'
  menu.style.right = Math.max(0, window.innerWidth - rect.right) + 'px'
  // The native top layer keeps the movable assistant from covering export actions.
  menu.showModal()
}
</script>
<template>
  <header class="result-header">
    <div class="heading">
      <div class="title">
        <h2 :title="record.task_name || record.video_name">{{record.task_name || record.video_name}}</h2>
        <div class="meta">
          <span>{{ record.model_name || record.result?.model_name || '未知模型' }}</span>
          <span>{{record.result?.total_frames}} 帧</span>
          <span>{{record.result?.video_duration.toFixed(2)}} s</span>
          <span :title="record.task_id">任务 ID · {{record.task_id}}</span>
        </div>
      </div>
      <div class="exports">
        <button class="trigger" @click="showDownloads" aria-haspopup="dialog"><Download/>导出数据<ChevronDown/></button>
        <dialog class="downloads" ref="downloads" aria-label="导出数据" @click="downloads?.close()">
          <button :disabled="isExportingCsv" @click="emit('export','csv')"><FileSpreadsheet/>{{ isExportingCsv?'导出中…':'导出 CSV' }}</button>
          <button :disabled="isExportingJson" @click="emit('export','json')"><FileJson/>{{ isExportingJson?'导出中…':'导出 JSON' }}</button>
          <button :disabled="isDownloadingVideo" @click="emit('download')"><Video/>{{ isDownloadingVideo?'下载中…':'下载视频' }}</button>
          <button :disabled="isDownloadingDataPackage" @click="emit('downloadDataPackage')"><Package/>{{ isDownloadingDataPackage?'导出中…':'导出数据包' }}</button>
        </dialog>
      </div>
    </div>
    <nav aria-label="结果视图">
      <button v-for="[key,name,icon] of tabs" :key="key" :aria-pressed="activeTab===key" @click="emit('tabChange',key)">
        <component :is="icon"/>{{name}}
      </button>
    </nav>
  </header>
</template>
<style scoped>
.result-header{padding:18px clamp(12px,2vw,34px) 0;background:var(--wb-bg);color:var(--wb-fg);flex:none;container-type:inline-size;z-index:2}
.heading{display:flex;align-items:center;justify-content:space-between;gap:10px}
.title{min-width:0}
h2{font-size:clamp(20px,1.8vw,27px);font-weight:650;line-height:1.5;margin:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.meta{display:flex;gap:12px;color:var(--wb-soft);font-size:12px;line-height:2}
.meta span{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.meta span:first-child{max-width:38%}
.meta span:nth-child(2),.meta span:nth-child(3){flex-shrink:0}
button{display:flex;align-items:center;gap:7px;cursor:pointer;color:var(--wb-ink);background:none;border:none;white-space:nowrap;font-size:14px}
button:disabled{cursor:wait;opacity:.6}
svg{width:17px;height:17px}
nav{display:flex;gap:clamp(14px,2vw,32px);overflow:auto;margin-top:8px;border-bottom:1px solid var(--wb-line)}
nav button{padding:11px 0;border-bottom:2px solid transparent}
nav button[aria-pressed=true],nav button:hover{color:var(--wb-teal);border-color:currentColor}
nav button[aria-pressed=true]{font-weight:600}
.exports{position:relative}
.trigger{border-radius:8px;padding:9px 14px;background:#007f77;color:white}
.trigger:hover{background:#046e69}
.downloads{position:fixed;inset:auto;margin:0;min-width:164px;padding:6px;border-radius:10px;background:var(--wb-paper);border:1px solid var(--wb-line);box-shadow:0 10px 32px #0e203527}
.downloads::backdrop{background:transparent}
.downloads button{width:100%;padding:9px 12px;border-radius:6px}
.downloads button:hover{background:var(--wb-wash);color:var(--wb-teal)}
@container(max-width:640px){nav svg,.trigger svg,.meta span:last-child{display:none}nav button{font-size:13px}.trigger{padding:7px 9px}}
@media(max-height:810px){.result-header{padding-top:10px}nav{margin-top:3px}nav button{padding:8px 0}}
</style>
