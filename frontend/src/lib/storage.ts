export type RetentionDays = 0 | 7 | 30

export interface StorageTask {
  task_id: string
  task_name: string
  video_name: string
  status: string
  deleted_at: string | null
  bytes: number
  intermediate_bytes: number
  can_compact: boolean
  can_purge: boolean
  reason: string
}

export interface StorageSnapshot {
  retention_days: RetentionDays
  usage: Record<'videos' | 'models' | 'tasks' | 'trash' | 'intermediate', number>
  tasks: StorageTask[]
  warnings: string[]
}

export type StorageChange =
  | { action: 'restore'; task_id: string }
  | { action: 'purge' | 'compact'; task_id: string; confirm: true }
  | { action: 'empty'; task_ids: string[]; confirm: true }
  | { action: 'retention'; retention_days: RetentionDays; confirm: true }

export interface Confirmation {
  change: Exclude<StorageChange, { action: 'restore' }>
  title: string
  message: string
  confirmText: string
}

export function formatBytes(bytes: number) {
  const units = ['B', 'KB', 'MB', 'GB', 'TB', 'PB']
  let index = 0
  while (bytes >= 1024 && index < units.length - 1) {
    bytes /= 1024
    index++
  }
  return `${Number(bytes.toFixed(2))} ${units[index]}`
}

export function storageSummary({ usage, tasks }: StorageSnapshot) {
  // 中间文件已计入任务，不能再次累加。
  const segments = [
    { label: '视频', bytes: usage.videos, color: '#4c92e4' },
    { label: '模型', bytes: usage.models, color: '#a688de' },
    { label: '任务', bytes: usage.tasks, color: '#2eb39b' },
    { label: '回收站', bytes: usage.trash, color: '#e99a52' },
  ]
  const total = segments.reduce((sum, item) => sum + item.bytes, 0)
  const trash = tasks.filter(task => task.deleted_at)
    .sort((a, b) => Date.parse(b.deleted_at!) - Date.parse(a.deleted_at!))
  const active = tasks.filter(task => task.deleted_at === null)
    .sort((a, b) => Number(b.can_compact) - Number(a.can_compact) || b.intermediate_bytes - a.intermediate_bytes)
  const purgeable = trash.filter(task => task.can_purge)
  const purgeBytes = purgeable.reduce((sum, task) => sum + task.bytes, 0)
  return { segments, total, trash, active, purgeable, purgeBytes }
}

export function taskConfirmation(action: 'purge' | 'compact', task: StorageTask): Confirmation | null {
  const name = task.task_name || task.video_name
  const target = name ? `「${name}」（${task.task_id}）` : task.task_id
  if (action === 'compact') {
    if (task.deleted_at !== null || !task.can_compact) return null
    return {
      change: { action, task_id: task.task_id, confirm: true },
      title: '精简任务',
      message: `将删除 ${target} 的中间文件，预计释放 ${formatBytes(task.intermediate_bytes)}。此操作不可撤销。以后将从视频读取帧，画面可能有压缩差异。分析结果和 ZIP 分享功能保留。`,
      confirmText: '确认精简',
    }
  }
  if (!task.deleted_at || !task.can_purge) return null
  return {
    change: { action, task_id: task.task_id, confirm: true },
    title: '永久删除任务',
    message: `将永久删除 ${target} 的记录及任务文件，预计释放 ${formatBytes(task.bytes)}。无法恢复，请先备份需要的结果。`,
    confirmText: '永久删除',
  }
}

// 在打开确认框时固定任务 ID 和预计大小，避免提交时包含后来移入的记录。
export function emptyConfirmation(summary: ReturnType<typeof storageSummary>): Confirmation | null {
  const { purgeable, trash, purgeBytes } = summary
  if (!purgeable.length) return null
  const skipped = trash.length - purgeable.length
  return {
    change: { action: 'empty', task_ids: purgeable.map(task => task.task_id), confirm: true },
    title: '清空回收站',
    message: `将永久删除当前可清理的 ${purgeable.length} 个任务及其文件，预计释放 ${formatBytes(purgeBytes)}。${skipped ? `跳过暂不可清理的 ${skipped} 个任务。` : ''}删除后无法恢复，请先备份需要的结果。`,
    confirmText: '永久删除',
  }
}

export function retentionConfirmation(days: 7 | 30): Confirmation {
  return {
    change: { action: 'retention', retention_days: days, confirm: true },
    title: '启用自动清理',
    message: `移入回收站满 ${days} 天的任务及其文件将被永久删除，无法恢复。此规则也适用于已有任务，已到期的任务可能立即被清理。请先恢复需要保留的任务。`,
    confirmText: '启用自动清理',
  }
}
