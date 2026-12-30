import assert from 'node:assert/strict'
import { test } from 'node:test'
import { createJiti } from 'jiti'

const {
  emptyConfirmation, formatBytes, retentionConfirmation, storageSummary, taskConfirmation,
} = await createJiti(import.meta.url).import('../src/lib/storage.ts')

const active = {
  task_id: 'active', task_name: 'analysis', bytes: 1024, intermediate_bytes: 800,
  can_compact: true, can_purge: false, deleted_at: null,
}
const trashed = {
  ...active, task_id: 'deleted', bytes: 100, deleted_at: '2026-01-01T00:00:00Z',
  can_compact: false, can_purge: true,
}
const locked = {
  ...trashed, task_id: 'locked', bytes: 500, deleted_at: '2026-01-02T00:00:00Z',
  can_purge: false, reason: '任务正在处理中',
}
const usage = { videos: 20, models: 30, tasks: 1024, trash: 600, intermediate: 800 }

test('usage counts intermediates only once and separates active and deleted tasks', () => {
  const tasks = [active, trashed, locked]
  const summary = storageSummary({ usage, tasks })
  assert.equal(summary.total, 1674)
  assert.deepEqual(summary.active, [active])
  assert.deepEqual(summary.trash, [locked, trashed])
  assert.equal(summary.purgeBytes, 100)
  assert.deepEqual(tasks, [active, trashed, locked])
  assert.equal(formatBytes(0), '0 B')
  assert.equal(formatBytes(1536), '1.5 KB')
  assert.equal(formatBytes(1024 ** 4), '1 TB')
})

test('emptying trash captures only eligible task IDs at the time of confirmation', () => {
  const summary = storageSummary({ usage, tasks: [active, trashed, locked] })
  const plan = emptyConfirmation(summary)
  summary.purgeable.push({ ...trashed, task_id: 'later' })
  assert.deepEqual(plan.change, { action: 'empty', task_ids: ['deleted'], confirm: true })
  assert.match(plan.message, /100 B/)
  assert.match(plan.message, /跳过.*1 个任务/)
  for (const tasks of [[], [active, locked]]) {
    assert.equal(emptyConfirmation(storageSummary({ usage, tasks })), null)
  }
})

test('single-task confirmations enforce eligibility and use the appropriate byte estimate', () => {
  assert.equal(taskConfirmation('purge', { ...active, can_purge: true }), null)
  assert.equal(taskConfirmation('purge', locked), null)
  assert.equal(taskConfirmation('compact', { ...trashed, can_compact: true }), null)
  assert.equal(taskConfirmation('compact', { ...active, can_compact: false }), null)
  const purge = taskConfirmation('purge', trashed)
  assert.deepEqual(purge.change, { action: 'purge', task_id: 'deleted', confirm: true })
  assert.match(purge.message, /100 B/)
  assert.match(purge.message, /无法恢复/)
  const compact = taskConfirmation('compact', active)
  assert.deepEqual(compact.change, { action: 'compact', task_id: 'active', confirm: true })
  assert.match(compact.message, /800 B/)
  assert.match(compact.message, /压缩差异/)
})

test('retention changes warn about already deleted tasks', () => {
  for (const days of [7, 30]) {
    const plan = retentionConfirmation(days)
    assert.deepEqual(plan.change, { action: 'retention', retention_days: days, confirm: true })
    assert.ok(plan.message.includes(days + ' 天'))
    assert.match(plan.message, /已有任务/)
  }
})
