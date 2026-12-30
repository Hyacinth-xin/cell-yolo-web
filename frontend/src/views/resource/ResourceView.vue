<script setup lang="ts">
import '@/assets/styles/colors.css'
import { Box } from 'lucide-vue-next'
import Sidebar from '@/components/common/layout/Sidebar.vue'
import VideoManage from './VideoManage.vue'
import ModelManage from './ModelManage.vue'
import CompareCard from './CompareCard.vue'

</script>

<template>
  <div class="resource-view">
    <Sidebar />

    <main class="main-panel studio-page">
      <div class="page-body">
        <header class="page-title">
          <div>
            <h1><Box :size="24" />资源管理</h1>
            <p>管理分析视频和模型，或对比同一视频的不同模型结果。</p>
          </div>
          <RouterLink class="start" to="/upload">新建任务</RouterLink>
        </header>
        <div class="content-container">
          <div class="sheet content-section video-section">
            <VideoManage />
          </div>
          <div class="sheet content-section model-section">
            <ModelManage />
          </div>

          <div class="sheet content-section compare-section">
            <CompareCard />
          </div>
        </div>
      </div>
    </main>
  </div>
</template>

<style scoped>
.content-container {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 18px;
}
.compare-section { grid-column: 1 / -1; }
@media (max-width: 1080px) {
  .content-container { grid-template-columns: minmax(0, 1fr); }
}
</style>
