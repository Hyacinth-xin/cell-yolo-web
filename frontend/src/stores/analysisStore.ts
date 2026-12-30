import { ref, computed } from 'vue'
import { defineStore } from 'pinia'
import axios from 'axios'
import { useUserStore } from './userStore'
import { taskRecord, isRunning, transformCellData, type TaskResponse, type RawCellFrame } from '@/lib/analysisData'

export type AnalysisStatus = 'uploading' | 'pending' | 'processing' | 'completed' | 'failed' | 'unavailable'

// ==========================================
// 类型定义（保持原有）
// ==========================================
export interface Position {
  x: number
  y: number
}

export interface Velocity {
  vx: number
  vy: number
  speed: number
}

export interface BoundingBox {
  x: number
  y: number
  width: number
  height: number
}

export interface CellFrameData {
  frame_number: number
  position: Position
  area: number
  velocity: Velocity
  bounding_box: BoundingBox
}

export interface CellData {
  cell_id: string
  first_frame: number
  last_frame: number
  frame_count: number
  avg_width: number
  avg_height: number
  avg_conf: number | null
  avg_velocity: number
  frames: CellFrameData[]
  rawMetrics?: any[]
  avgVisibility?: number
  cellClass?: number
}

export interface ProcessResult {
  tracking_data?: unknown
  metrics_definition?: { min_track_frames?: number }
  output_video_path: string
  cell_count: number
  raw_cell_count?: number
  metrics_version?: number
  total_frames: number
  video_duration: number
  model_name: string
  cells: CellData[]
}

export interface AnalysisRecord {
  task_id: string
  task_name?: string
  video_name: string
  video_path: string
  status: AnalysisStatus
  progress: number
  start_time: Date
  end_time?: Date
  result?: ProcessResult
  model_name?: string
  stage?: string
  message?: string
  currentFrame?: number
  totalFrames?: number
}

// ==========================================
// Store 定义
// ==========================================
export const useAnalysisStore = defineStore('analysis', () => {
  // ==========================================
  // 状态
  // ==========================================
  const records = ref<AnalysisRecord[]>([])
  const selectedId = ref<string | null>(null)
  const sortConditions = ref<Array<{ id: string; field: string; direction: string }>>([
    { id: '1', field: 'createdAt', direction: 'desc' }
  ])
  const selectedCellId = ref<string | null>(null)
  const compareRecords = ref<AnalysisRecord[]>([])

  // 缓存机制
  const cellsCache = new Map<string, CellData[]>()
  const cellDetailCache = new Map<string, CellData>()

  // ==========================================
  // 图表专用缓存（新增）
  // ==========================================
  const chartDataCache = ref<Map<string, {
    cells: CellData[],
    filteredCells: CellData[],
    config: any,
    timestamp: number
  }>>(new Map())

  const CACHE_TTL = 5 * 60 * 1000 // 5分钟

  // ==========================================
  // 计算属性
  // ==========================================
  const selectedRecord = computed(() => {
    if (!selectedId.value) return null
    return records.value.find((r) => r.task_id === selectedId.value) || null
  })

  const selectedCellData = computed(() => {
    if (!selectedCellId.value || !selectedRecord.value?.result?.cells) {
      return null
    }
    return selectedRecord.value.result.cells.find(
      (cell) => cell.cell_id === selectedCellId.value
    ) || null
  })

  // ==========================================
  // 基础操作函数（保持原有）
  // ==========================================
  function selectRecord(id: string) {
    selectedId.value = id
    selectedCellId.value = null
    clearCellsCache()
    clearChartDataCache() // 同时清空图表缓存
  }

  function clearCellsCache() {
    cellsCache.clear()
  }

  function clearCellDetailCache() {
    cellDetailCache.clear()
  }

  function clearAllCaches() {
    cellsCache.clear()
    cellDetailCache.clear()
    clearChartDataCache()
  }

  function clearChartDataCache() {
    chartDataCache.value.clear()
  }

  function setSortConditions(conditions: Array<{ id: string; field: string; direction: string }>) {
    sortConditions.value = conditions
  }

  function clearSelection() {
    selectedId.value = null
    selectedCellId.value = null
  }

  function selectCell(cellId: string) {
    selectedCellId.value = cellId
  }

  function backToResultList() {
    selectedCellId.value = null
  }

  function goToCompareResult(recordA: AnalysisRecord | undefined, recordB: AnalysisRecord | undefined, router: any) {
    if (!recordA || !recordB) {
      console.error('缺少对比记录')
      return
    }
    compareRecords.value = [recordA, recordB]
    router.push({ name: 'compareResult' })
  }

  function backToCompareList(router: any) {
    compareRecords.value = []
    router.push({ name: 'compare' })
  }

  // ==========================================
  // 仅采用最新一次请求，防止排序、启动任务和轮询的旧响应覆盖当前记录。
  // ==========================================
  let historyVersion = 0
  const historyError = ref('')

  async function loadHistoryTasks() {
    const userStore = useUserStore()
    const username = userStore.currentUser?.username
    const version = ++historyVersion
    if (!username) {
      records.value = []
      return
    }
    try {
      const { data } = await axios.get('/api/tasks/', {
        params: { username, sort_by: JSON.stringify(sortConditions.value) },
      })
      if (version !== historyVersion || username !== userStore.currentUser?.username) return
      records.value = data.tasks.map((task: TaskResponse) => taskRecord(task))
      historyError.value = ''
    } catch (error) {
      if (version !== historyVersion || username !== userStore.currentUser?.username) return
      historyError.value = '历史记录加载失败，请检查连接后刷新。'
      console.error('加载历史任务失败:', error)
    }
  }

  function resetHistory() {
    historyVersion++
    clearSelection()
    clearAllCaches()
    records.value = []
    compareRecords.value = []
    historyError.value = ''
  }

  function addUploadedRecord(record: AnalysisRecord) {
    records.value.unshift(record)
    selectedId.value = record.task_id
  }

  function updateTaskStatus(taskId: string, updates: { status?: AnalysisStatus; progress?: number }) {
    const record = records.value.find((r) => r.task_id === taskId)
    if (record) {
      // 收到完成通知后仍需先确认结果可读，避免提前停止轮询。
      if (updates.status === 'completed') return
      if (updates.status !== undefined) record.status = updates.status
      if (updates.progress !== undefined) record.progress = updates.progress
    }
  }

  function updateTaskResult(taskId: string, result: ProcessResult) {
    const record = records.value.find((r) => r.task_id === taskId)
    if (record) {
      Object.assign(record, taskRecord({ task_id: taskId, status: 'completed', result }, record))
    }
  }

  async function deleteRecord(taskId: string) {
    try {
      await axios.delete(`/api/delete/${taskId}/`)
      historyVersion++
      const index = records.value.findIndex((r) => r.task_id === taskId)
      if (index !== -1) records.value.splice(index, 1)
      if (selectedId.value === taskId) clearSelection()
      if (compareRecords.value.some((record) => record.task_id === taskId)) compareRecords.value = []
      clearAllCaches()
      return true
    } catch (error: any) {
      console.error('删除记录失败:', error)
      throw new Error(error.response?.data?.error || '删除失败')
    }
  }

  function addProcessingRecord(record: AnalysisRecord) {
    historyVersion++
    records.value.unshift(record)
  }

  const polling = new Set<string>()
  let pollIntervalId: number | null = null

  async function pollTask(task: AnalysisRecord) {
    if (!isRunning(task.status) || polling.has(task.task_id)) return
    const id = task.task_id
    polling.add(id)
    try {
      const { data } = await axios.get<TaskResponse>(`/api/status/${id}/`, { timeout: 30000 })
      if (data.status === 'completed' && !data.result && !data.error) {
        data.result = (await axios.get(`/api/result/${id}/`, { timeout: 30000 })).data
      }
      // 只修改发起查询时的对象，避免已切换或已删除的任务被旧响应重建。
      if (isRunning(task.status)) Object.assign(task, taskRecord(data, task))
    } catch (error) {
      if (!isRunning(task.status)) return
      if (axios.isAxiosError(error) && error.response && [404, 409].includes(error.response.status)) {
        task.status = 'unavailable'
        task.message = error.response.data?.error || '任务或结果文件不存在。'
      } else {
        task.message = '暂时无法刷新任务，正在重试。'
      }
    } finally {
      polling.delete(id)
    }
  }

  function startGlobalPolling() {
    if (pollIntervalId !== null) return
    pollIntervalId = window.setInterval(() => {
      for (const task of records.value) {
        if (isRunning(task.status)) void pollTask(task)
      }
    }, 2000)
  }

  function stopGlobalPolling() {
    if (pollIntervalId !== null) {
      clearInterval(pollIntervalId)
      pollIntervalId = null
    }
  }

  startGlobalPolling()

  // ==========================================
  // 数据聚合函数（保持原有）
  // ==========================================
  function aggregateCells(rawCells: RawCellFrame[]): CellData[] {
    const groups = new Map<number, RawCellFrame[]>()
    for (const row of rawCells) {
      if (!groups.has(row.track_id)) groups.set(row.track_id, [])
      groups.get(row.track_id)!.push(row)
    }
    return Array.from(groups.values(), transformCellData)
      .sort((a, b) => Number(a.cell_id) - Number(b.cell_id))
  }

  // ==========================================
  // 细胞数据加载（保持原有）
  // ==========================================
  async function loadCellsByTask(taskId: string): Promise<CellData[]> {
    if (cellsCache.has(taskId)) {
      return cellsCache.get(taskId)!
    }

    try {
      const response = await axios.get(`/api/cells/${taskId}/`)
      if (response.data.success && response.data.data) {
        const cells = aggregateCells(response.data.data)
        cellsCache.set(taskId, cells)
        return cells
      }
      return []
    } catch (error) {
      console.error('加载细胞数据失败:', error)
      return []
    }
  }

  async function loadCellDetail(taskId: string, trackId: string): Promise<CellData | null> {
    const cacheKey = `${taskId}_${trackId}`
    if (cellDetailCache.has(cacheKey)) {
      return cellDetailCache.get(cacheKey)!
    }

    try {
      const response = await axios.get(`/api/cells/${taskId}/${trackId}/`)
      if (response.data.success && response.data.data) {
        const cellDetail = transformCellData(response.data.data)
        cellDetailCache.set(cacheKey, cellDetail)
        return cellDetail
      }
      return null
    } catch (error) {
      console.error('加载细胞详情失败:', error)
      return null
    }
  }

  // ==========================================
  // 图表专用函数（新增，全部在 store 内部）
  // ==========================================

  // 图表数据获取（带缓存）
  async function getCellsForChart(taskId: string, forceRefresh = false): Promise<CellData[]> {
    const cached = chartDataCache.value.get(taskId)
    if (!forceRefresh && cached && (Date.now() - cached.timestamp < CACHE_TTL)) {
      console.log('使用图表缓存数据')
      return cached.cells
    }

    let cells: CellData[]
    if (cellsCache.has(taskId)) {
      cells = cellsCache.get(taskId)!
    } else {
      cells = await loadCellsByTask(taskId)
    }

    chartDataCache.value.set(taskId, {
      cells,
      filteredCells: cells,
      config: null,
      timestamp: Date.now()
    })

    return cells
  }

  // 细胞筛选函数
  function filterCells(
    cells: CellData[],
    config: {
      cellSelection: 'top' | 'range' | 'all'
      sortBy?: string
      topN?: number
      cellRange?: [number, number]
    }
  ): CellData[] {
    let result = [...cells]

    if (config.cellSelection === 'top' && config.sortBy && config.topN) {
      result.sort((a, b) => {
        const aVal = getCellSortValue(a, config.sortBy!)
        const bVal = getCellSortValue(b, config.sortBy!)
        return bVal - aVal
      })
      result = result.slice(0, config.topN)
    }

    if (config.cellSelection === 'range' && config.cellRange) {
      const [start, end] = config.cellRange
      result = result.filter(c => {
        const id = parseInt(c.cell_id.replace(/\D/g, '') || '0', 10)
        return id >= start && id <= end
      })
    }

    return result
  }

  // 提取排序值
  function getCellSortValue(cell: CellData, sortBy: string): number {
    switch (sortBy) {
      case 'tracking_duration':
      case 'frame_count':
        return cell.frame_count
      case 'area':
        return cell.frames.reduce((s, f) => s + f.area, 0) / cell.frames.length
      case 'speed':
      case 'velocity':
        return cell.avg_velocity
      case 'circularity':
        return cell.rawMetrics?.reduce((s, m) => s + (m.shape?.circularity || 0), 0) / (cell.rawMetrics?.length || 1) || 0
      case 'aspect_ratio':
        return cell.rawMetrics?.reduce((s, m) => s + (m.shape?.aspect_ratio || 0), 0) / (cell.rawMetrics?.length || 1) || 0
      case 'perimeter':
        return cell.rawMetrics?.reduce((s, m) => s + (m.shape?.perimeter || 0), 0) / (cell.rawMetrics?.length || 1) || 0
      case 'distance':
        return cell.rawMetrics?.reduce((s, m) => s + (m.motion?.distance || 0), 0) / (cell.rawMetrics?.length || 1) || 0
      case 'migration_speed':
        return cell.avg_velocity
      case 'mean_square_displacement':
        return cell.rawMetrics?.reduce((s, m) => s + (m.motion?.mean_square_displacement || 0), 0) / (cell.rawMetrics?.length || 1) || 0
      default:
        return 0
    }
  }

function extractFeatureValue(cell: CellData, feature: string, frameIndex?: number): number {
  // 指定帧模式
  if (frameIndex !== undefined) {
    if (frameIndex < 0 || frameIndex >= cell.frames.length) {
      console.warn(`帧索引 ${frameIndex} 超出范围 [0, ${cell.frames.length - 1}]`)
      return 0
    }

    const frame = cell.frames[frameIndex]
    if (!frame) {
      console.warn(`帧 ${frameIndex} 数据不存在`)
      return 0
    }

    const metrics = cell.rawMetrics?.[frameIndex]

    switch (feature) {
      case 'area': 
        return frame.area ?? 0
      case 'speed': 
        return frame.velocity?.speed ?? 0
      case 'perimeter': 
        return metrics?.shape?.perimeter ?? 0
      case 'circularity': 
        return metrics?.shape?.circularity ?? 0
      case 'aspect_ratio': 
        return metrics?.shape?.aspect_ratio ?? 0
      case 'distance': 
        return metrics?.motion?.distance ?? 0
      case 'migration_speed': 
        // 优先使用 metrics 中的值，回退到 frame.velocity.speed
        return metrics?.motion?.migration_speed ?? frame.velocity?.speed ?? 0
      case 'mean_square_displacement': 
        return metrics?.motion?.mean_square_displacement ?? 0
      default: 
        return 0
    }
  }
  
  // 平均模式（原有代码）...
  switch (feature) {
    case 'area':
      return cell.frames.length > 0 
        ? cell.frames.reduce((s, f) => s + (f.area ?? 0), 0) / cell.frames.length 
        : 0
    case 'speed':
    case 'migration_speed':
      return cell.avg_velocity ?? 0
    case 'perimeter':
    case 'circularity':
    case 'aspect_ratio':
    case 'distance':
    case 'mean_square_displacement':
      return getCellSortValue(cell, feature)
    default:
      return 0
  }
}

  // ==========================================
  // 导出（新增图表函数）
  // ==========================================
  return {
    records,
    selectedId,
    selectedRecord,
    selectedCellId,
    selectedCellData,
    compareRecords,
    sortConditions,
    selectRecord,
    clearSelection,
    resetHistory,
    historyError,
    selectCell,
    backToResultList,
    goToCompareResult,
    backToCompareList,
    addUploadedRecord,
    updateTaskStatus,
    updateTaskResult,
    loadHistoryTasks,
    deleteRecord,
    addProcessingRecord,
    startGlobalPolling,
    stopGlobalPolling,
    setSortConditions,
    aggregateCells,
    loadCellsByTask,
    loadCellDetail,
    clearCellsCache,
    clearCellDetailCache,
    clearAllCaches,
    // 图表专用导出
    chartDataCache,
    getCellsForChart,
    filterCells,
    extractFeatureValue,
    clearChartDataCache,
    getCellSortValue,
  }
})
