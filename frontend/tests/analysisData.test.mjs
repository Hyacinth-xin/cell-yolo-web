import assert from 'node:assert/strict'
import { test } from 'node:test'
import { createJiti } from 'jiti'

const { isRunning, taskRecord, transformCellData } = await createJiti(import.meta.url)
  .import('../src/lib/analysisData.ts')

const job = { task_id: 'job', video_name: 'test.mp4' }
const result = {
  task_id: job.task_id, status: 'completed', total_frames: 4, video_duration: 1,
  cell_count: 0, cells: [], metrics_version: 2,
}

test('waiting and processing are both polled, never inferred as completed', () => {
  for (const status of ['pending', 'processing']) {
    const record = taskRecord({ ...job, status, result })
    assert.equal(record.status, status)
    assert.equal(record.result, undefined)
    assert.ok(isRunning(record.status))
  }
})

test('a failed task keeps the cause and cannot expose a stale previous result', () => {
  const previous = taskRecord({ ...job, status: 'completed', result })
  assert.equal(previous.status, 'completed')
  const failed = taskRecord({ ...job, status: 'failed', error_message: 'disk full' }, previous)
  assert.equal(failed.status, 'failed')
  assert.equal(failed.message, 'disk full')
  assert.equal(failed.result, undefined)
  assert.equal(isRunning(failed.status), false)
  assert.equal(taskRecord({ ...job, status: 'failed', result_unavailable: true }).status, 'unavailable')
})

test('a valid zero count is distinct from missing, mismatched or incomplete results', () => {
  for (const value of [undefined, {}, { ...result, task_id: 'other' }, { ...result, cell_count: 10 }]) {
    assert.equal(taskRecord({ ...job, status: 'completed', result: value }).status, 'unavailable')
  }
  const zero = taskRecord({ ...job, status: 'completed', result })
  assert.equal(zero.progress, 100)
  assert.equal(zero.result.cell_count, 0)
})

test('average speed skips the initial observation, and missing confidence is not a measurement', () => {
  const frame = (index, speed) => ({
    frame: index, track_id: 9, bb_left: 5 * index, bb_top: 0, bb_width: 4, bb_height: 6,
    area: 24, class_id: 0, speed, conf: null, metrics_json: { metrics_version: 2 },
  })
  const rows = [frame(4, 5), frame(1, 0), frame(3, 5)]
  const track = transformCellData(rows)
  assert.equal(track.avg_velocity, 5)
  assert.deepEqual(track.frames.map(f => f.frame_number), [1, 3, 4])
  assert.equal(track.avg_conf, null)
  assert.equal(transformCellData(rows.map(r => ({ ...r, conf: 1, metrics_json: {} }))).avg_conf, null)
  assert.equal(transformCellData(rows.map(r => ({ ...r, conf: 1 }))).avg_conf, 1)
})
