<script setup lang="ts">
import { Box, FileArchive, Plus, ArrowUpRight, ScanLine, FolderOpen } from 'lucide-vue-next'
import { computed } from 'vue'
import { useAnalysisStore } from '@/stores/analysisStore'
import Sidebar from '@/components/common/layout/Sidebar.vue'
import ProgressView from '@/views/analysis/ProgressView.vue'
import AnalysisResult from '@/components/analysis/layout/AnalysisResult.vue'
import '@/assets/styles/colors.css'

const store = useAnalysisStore()
const recent = computed(() => store.records.filter(r => r.status === 'completed')
  .sort((a, b) => b.start_time.getTime() - a.start_time.getTime()).slice(0, 4))

// 当前显示的主面板
const currentPanel = computed(() => {
  if (store.selectedRecord) {
    if (store.selectedRecord.status === 'failed' || store.selectedRecord.status === 'unavailable') {
      return 'error'
    }
    if (store.selectedRecord.status === 'processing' || store.selectedRecord.status === 'pending') {
      return 'loading'
    }
    if (store.selectedRecord.status === 'completed') {
      return 'result'
    }
  }
  return 'welcome'
})
</script>

<template>
  <div class="cell-tracking-view">
    <Sidebar />

    <main class="main-panel" :class="{ 'studio-page': currentPanel === 'welcome' }">
      <section v-if="currentPanel === 'welcome'" class="page-body">
        <header class="page-title">
          <div>
            <h1><ScanLine :size="25"/>细胞跟踪分析</h1>
            <p>打开历史结果查看运动轨迹，或选择视频开始新的分析。</p>
          </div>
          <RouterLink to="/upload" class="start"><Plus :size="18"/>新建任务</RouterLink>
        </header>
        <div class="quick-links">
          <RouterLink class="sheet" to="/resource-manage">
            <Box/><div><h2>资源管理</h2><p>上传显微视频和模型</p></div><ArrowUpRight/>
          </RouterLink>
          <RouterLink class="sheet" to="/import">
            <FileArchive/><div><h2>导入任务</h2><p>打开已有的分析数据包</p></div><ArrowUpRight/>
          </RouterLink>
          <RouterLink class="sheet" to="/projects">
            <FolderOpen/><div><h2>科研项目</h2><p>管理分组和复核记录</p></div><ArrowUpRight/>
          </RouterLink>
        </div>
        <section class="sheet recent">
          <h2>近期分析</h2>
          <p v-if="!recent.length">完成分析或导入任务后，可以在这里打开结果。</p>
          <button v-for="item in recent" :key="item.task_id" @click="store.selectRecord(item.task_id)">
            <ScanLine :size="18"/>
            <strong>{{ item.task_name || item.video_name }}</strong>
            <span>{{ item.result?.total_frames }} 帧</span>
            <span>{{ item.start_time.toLocaleDateString() }}</span>
            <ArrowUpRight :size="16"/>
          </button>
        </section>
      </section>

      <section v-else-if="currentPanel === 'error'" class="welcome-panel">
        <div class="welcome-content task-issue" role="alert">
          <h1>{{ store.selectedRecord?.status === 'failed' ? '分析失败' : '结果不可用' }}</h1>
          <p>{{ store.selectedRecord?.task_name || store.selectedRecord?.video_name }}</p>
          <p class="issue-detail">{{ store.selectedRecord?.message }}</p>
          <button type="button" @click="store.loadHistoryTasks()">刷新状态</button>
          <RouterLink to="/upload">重新创建任务</RouterLink>
        </div>
      </section>

      <!-- 加载面板 -->
      <ProgressView
        v-else-if="currentPanel === 'loading'"
        :task-id="store.selectedRecord?.task_id"
        :embedded="true"
      />

      <!-- 结果面板 -->
      <AnalysisResult :key="store.selectedRecord?.task_id" v-else-if="currentPanel === 'result'" :record="store.selectedRecord!" />
    </main>
  </div>
</template>

<style scoped>
.cell-tracking-view {
  display: flex;
  height: 100vh;
  width: 100vw;
  overflow: hidden;
  background: var(--bg-main);
  color: var(--text-secondary);
  font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, 'Helvetica Neue', Arial,
    sans-serif;
  position: fixed;
  top: 0;
  left: 0;
}

.main-panel {
  flex: 1;
  display: flex;
  overflow: hidden;
}

.welcome-panel {
  flex: 1;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 2rem;
}

.welcome-content {
  text-align: center;
  max-width: 500px;
}


.main-panel.studio-page { display: block; overflow: auto; }
.quick-links { display: grid; gap: 16px; grid-template-columns: repeat(auto-fit, minmax(min(250px, 100%), 1fr)); }
.quick-links a, .recent button { display: flex; align-items: center; gap: 12px; color: inherit; text-decoration: none; }
.quick-links svg, .recent svg { color: var(--wb-teal); flex: none; }
.quick-links svg:last-child { margin-left: auto; width: 16px; }
.quick-links a:hover { border-color: var(--wb-teal); }
.page-body h2 { font-size: 16px; font-weight: 600; }
.quick-links p, .recent p, .recent span { color: var(--wb-soft); font-size: 13px; }
.recent { margin-top: 20px; }
.recent h2 { margin-bottom: 14px; }
.recent button { width: 100%; padding: 16px 4px; text-align: left; border-top: 1px solid var(--wb-line); cursor: pointer; }
.recent strong { flex: 1; min-width: 0; overflow-wrap: anywhere; font-weight: 550; }
.recent button:hover { color: var(--wb-teal); background: var(--wb-wash); }
@media (max-width: 760px) { .recent span { display: none; } }


.welcome-content h1 {
  font-size: 2rem;
  font-weight: 600;
  color: var(--text-primary);
  margin: 0 0 1rem 0;
}

.welcome-content p {
  font-size: 1.1rem;
  color: var(--text-primary);
  margin: 0;
  line-height: 1.6;
}

.task-issue .issue-detail {
  overflow-wrap: anywhere;
  white-space: pre-wrap;
  max-height: 40vh;
  overflow-y: auto;
  color: var(--danger-light);
  margin: 1rem 0 1.5rem;
}

.task-issue button, .task-issue a {
  display: inline-block;
  padding: 0.5rem 1rem;
  border-radius: 0.5rem;
  border: 1px solid var(--accent-blue);
  color: var(--accent-blue);
  cursor: pointer;
  text-decoration: none;
}

.task-issue a {
  background: var(--accent-blue);
  color: var(--bg-main);
  margin-left: 0.75rem;
}
</style>
