<script setup lang="ts">
import { ChartNoAxesColumn, ListPlus } from 'lucide-vue-next'
import { ref, computed } from 'vue'
import { useRouter } from 'vue-router'
import { useAnalysisStore, type AnalysisRecord } from '@/stores/analysisStore'
import Sidebar from '@/components/common/layout/Sidebar.vue'
import '@/assets/styles/colors.css'

const router = useRouter()
const store = useAnalysisStore()

// 选中的对比记录（最多两条）
const selectedRecords = ref<AnalysisRecord[]>([])

// 添加记录到对比列表
function addRecordToCompare(record: AnalysisRecord) {
  if (selectedRecords.value.length < 2) {
    selectedRecords.value.push(record)
  }
}

// 从对比列表中移除记录
function removeRecordFromCompare(index: number) {
  selectedRecords.value.splice(index, 1)
}

// 是否可以点击确定按钮
const canConfirm = computed(() => selectedRecords.value.length === 2)

// 点击确定按钮
function handleConfirm() {
  if (selectedRecords.value.length === 2) {
    store.goToCompareResult(selectedRecords.value[0], selectedRecords.value[1], router)
  }
}

// 点击返回分析按钮
function handleBackToMain() {
  router.push('/')
}

// 暴露方法给 Sidebar 调用
defineExpose({
  addRecordToCompare
})
</script>

<template>
  <div class="compare-view">
    <Sidebar :compare-mode="true" @select-record="addRecordToCompare" />

    <main class="main-panel studio-page">
      <div class="page-body">
        <div class="compare-topbar">
          <button class="btn-back" @click="handleBackToMain">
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
                d="M10 19l-7-7m0 0l7-7m-7 7h18"
              ></path>
            </svg>
            返回分析
          </button>
        </div>
        <div class="compare-content">
          <div class="compare-header page-title">
            <div><h1><ChartNoAxesColumn :size="24" />对比分析</h1>
            <p class="compare-description">从左侧历史记录依次选择两个任务，对照影像、细胞明细和图表。</p></div>
          </div>

          <div class="compare-items">
            <div
              v-for="(record, index) in selectedRecords"
              :key="index"
              class="compare-item sheet"
            >
              <div class="item-info">
                <div class="item-label">{{ index === 0 ? '记录 A' : '记录 B' }}</div>
                <div class="item-name">{{ record.task_name }}</div>
                <div class="item-details">
                  <span class="detail-item">
                    <svg
                      fill="none"
                      stroke="currentColor"
                      viewBox="0 0 24 24"
                      xmlns="http://www.w3.org/2000/svg"
                      class="detail-icon"
                    >
                      <path
                        stroke-linecap="round"
                        stroke-linejoin="round"
                        stroke-width="2"
                        d="M9 3v2m6-2v2M9 19v2m6-2v2M5 9H3m2 6H3m18-6h-2m2 6h-2M7 19h10a2 2 0 002-2V7a2 2 0 00-2-2H7a2 2 0 00-2 2v10a2 2 0 002 2zM9 9h6v6H9V9z"
                      ></path>
                    </svg>
                    {{ record.model_name || 'N/A' }}
                  </span>
                </div>
              </div>
              <button class="btn-remove" @click="removeRecordFromCompare(index)" title="取消选中">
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

            <div v-for="n in (2 - selectedRecords.length)" :key="'empty-' + n" class="compare-placeholder">
              <ListPlus :size="30" />
              <p>从历史记录选择任务 {{ selectedRecords.length + n === 1 ? 'A' : 'B' }}</p>
            </div>
          </div>

          <!-- 确定按钮 -->
          <div class="compare-actions">
            <span>已选择 {{ selectedRecords.length }} / 2</span>
            <button
              class="btn-confirm"
              :class="{ disabled: !canConfirm }"
              :disabled="!canConfirm"
              @click="handleConfirm"
            >
              开始对比
            </button>
          </div>
        </div>
      </div>
    </main>
  </div>
</template>

<style scoped>
.studio-page .page-body { max-width: 1100px; }
.compare-topbar { margin-bottom: 16px; }
.compare-items { display: grid; grid-template-columns: repeat(2,minmax(0,1fr)); gap: 16px; }
.compare-item, .compare-placeholder {
  display: flex;
  align-items: center;
  justify-content: center;
  flex-direction: column;
  min-height: clamp(165px, 30vh, 280px);
  text-align: center;
  border-radius: var(--wb-radius);
  position: relative;
}
.compare-placeholder { background: var(--wb-paper); border: 1.5px dashed var(--wb-field); color: var(--wb-soft); gap: 14px; }
.compare-placeholder svg { color: var(--wb-teal); }
.item-info { max-width: 100%; overflow-wrap: anywhere; }
.item-label { display: inline-block; font-size: 13px; color: var(--wb-teal); background: var(--wb-wash); padding: 4px 10px; border-radius: 6px; }
.item-name { margin: 14px 0; font-size: 18px; font-weight: 600; }
.detail-item { display: inline-flex; align-items: center; gap: 8px; color: var(--wb-soft); }
.detail-icon, .btn-remove svg { width: 17px; height: 17px; flex: none; }
.btn-remove { position: absolute; right: 10px; top: 10px; cursor: pointer; color: var(--wb-soft); padding: 6px; }
.btn-remove:hover { color: var(--danger-light); }
.compare-actions { margin-top: 20px; display: flex; justify-content: flex-end; align-items: center; gap: 16px; color: var(--wb-soft); }
@media (max-width: 820px) { .compare-items { grid-template-columns: minmax(0, 1fr); } }
</style>
