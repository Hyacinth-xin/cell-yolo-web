import type { AnalysisRecord, AnalysisStatus, CellData, CellFrameData, ProcessResult } from '@/stores/analysisStore'

export interface TaskResponse {
  task_id: string
  task_name?: string
  video_name?: string
  original_video_path?: string
  model_display_name?: string
  created_at?: string
  updated_at?: string
  status: string
  progress?: number
  current_frame?: number
  total_frames?: number
  stage?: string
  message?: string
  error?: string
  error_message?: string
  result_unavailable?: boolean
  result?: Partial<ProcessResult> & {
    annotated_video_path?: string
    original_video_path?: string
    task_id?: string
    status?: string
  }
}

export function isRunning(status: AnalysisStatus) {
  return status === 'pending' || status === 'processing'
}

// 列表、轮询和重新读取结果共用同一转换，仅就绪且可用的结果可进入分析界面。
export function taskRecord(task: TaskResponse, previous?: AnalysisRecord): AnalysisRecord {
  const record: AnalysisRecord = {
    task_id: previous?.task_id ?? task.task_id,
    task_name: task.task_name ?? previous?.task_name,
    model_name: task.model_display_name ?? previous?.model_name,
    video_name: task.video_name || previous?.video_name || '未知视频',
    video_path: task.original_video_path || previous?.video_path || '',
    start_time: task.created_at ? new Date(task.created_at) : previous?.start_time ?? new Date(),
    progress: task.progress ?? 0,
    stage: task.stage,
    currentFrame: task.current_frame || undefined,
    totalFrames: task.total_frames || undefined,
    status: 'unavailable',
    message: task.message,
    result: undefined,
  }
  if (task.task_id !== record.task_id) {
    record.message = '任务编号不匹配，请刷新记录。'
    return record
  }
  if (task.status === 'processing' || task.status === 'pending') {
    record.status = task.status
    return record
  }
  if (task.status === 'failed') {
    record.status = task.result_unavailable ? 'unavailable' : 'failed'
    record.message = task.error_message || task.error || task.message || '任务未能完成，请检查输入文件后重试。'
    return record
  }
  const result = task.result
  if (task.status !== 'completed' || task.error || !result ||
      (result.task_id && result.task_id !== record.task_id) ||
      (result.status && result.status !== 'completed') ||
      !Array.isArray(result.cells) || result.cell_count !== result.cells.length ||
      !result.total_frames || !Number.isInteger(result.total_frames) || result.total_frames < 0 ||
      result.video_duration == null || !Number.isFinite(result.video_duration)) {
    record.message = task.error || task.error_message || '任务状态或结果不完整，请刷新并检查输出目录。'
    return record
  }

  record.status = 'completed'
  record.progress = 100
  record.end_time = task.updated_at ? new Date(task.updated_at) : undefined
  record.video_path = result.original_video_path || record.video_path
  record.result = {
    tracking_data: result.tracking_data,
    metrics_definition: result.metrics_definition,
    output_video_path: result.annotated_video_path || result.output_video_path || '',
    cell_count: result.cell_count,
    raw_cell_count: result.raw_cell_count,
    metrics_version: result.metrics_version,
    total_frames: result.total_frames,
    video_duration: result.video_duration,
    model_name: result.model_name || record.model_name || '未知模型',
    cells: result.metrics_version ? result.cells : result.cells.map(cell =>
      cell.avg_conf === 1 ? { ...cell, avg_conf: null } : cell
    ),
  }
  return record
}

export type RawCellFrame = {
  frame: number
  track_id: number
  bb_left: number
  bb_top: number
  bb_width: number
  bb_height: number
  conf: number | null
  class_id: number
  visibility: number | null
  area: number
  speed: number
  tracking_persistence: number
  metrics_json: any
}

export function transformCellData(rows: RawCellFrame[]): CellData {
  const rawFrames = [...rows].sort((a, b) => a.frame - b.frame)
  if (rawFrames.length === 0) {
    throw new Error('No frame data provided')
  }

  const frames = rawFrames.map(r => r.frame)
  const widths = rawFrames.map(r => r.bb_width)
  const heights = rawFrames.map(r => r.bb_height)
  const confidences = rawFrames.map(r => r.conf).filter((v): v is number => v != null && v >= 0 && v <= 1)
  const velocities = rawFrames.slice(1).map(r => r.speed)
  const visibilities = rawFrames.map(r => r.visibility ?? 1)

  const firstFrame = frames[0]!
  const lastFrame = frames[frames.length - 1]!
  const frameCount = frames.length
  const avgWidth = widths.reduce((a, b) => a + b, 0) / widths.length
  const avgHeight = heights.reduce((a, b) => a + b, 0) / heights.length
  // 旧数据中全部为 1 的轨迹使用的是占位值，不能视为实测置信度。
  const legacyPlaceholder = !rawFrames[0]!.metrics_json?.metrics_version && confidences.every(v => v === 1)
  const avgConf = confidences.length && !legacyPlaceholder
    ? confidences.reduce((a, b) => a + b, 0) / confidences.length
    : null
  const avgVelocity = velocities.length ? velocities.reduce((a, b) => a + b, 0) / velocities.length : 0
  const avgVisibility = visibilities.reduce((a, b) => a + b, 0) / visibilities.length
  const cellClass = rawFrames[0]!.class_id

  const framesData: CellFrameData[] = rawFrames.map(r => {
    const metrics = r.metrics_json || {}
    return {
      frame_number: r.frame,
      position: {
        x: metrics.center?.cx ?? (r.bb_left + r.bb_width / 2),
        y: metrics.center?.cy ?? (r.bb_top + r.bb_height / 2)
      },
      area: r.area || (r.bb_width * r.bb_height),
      velocity: {
        vx: metrics.motion?.vx ?? 0,
        vy: metrics.motion?.vy ?? 0,
        speed: metrics.motion?.migration_speed ?? r.speed ?? 0
      },
      bounding_box: {
        x: metrics.bbox?.left ?? r.bb_left,
        y: metrics.bbox?.top ?? r.bb_top,
        width: metrics.bbox?.width ?? r.bb_width,
        height: metrics.bbox?.height ?? r.bb_height
      }
    }
  })

  return {
    cell_id: String(rawFrames[0]!.track_id),
    first_frame: firstFrame,
    last_frame: lastFrame,
    frame_count: frameCount,
    avg_width: avgWidth,
    avg_height: avgHeight,
    avg_conf: avgConf,
    avg_velocity: avgVelocity,
    frames: framesData,
    rawMetrics: rawFrames.map(r => r.metrics_json || {}),
    avgVisibility,
    cellClass
  }
}
