import assert from 'node:assert/strict'
import { test } from 'node:test'
import { createJiti } from 'jiti'

const { frameBuffer } = createJiti(import.meta.url)('../src/views/workspace/frameBuffer.ts')

function setup(t) {
  const requests = []
  const old = globalThis.Image
  globalThis.Image = class {
    constructor() { requests.push(this) }
    decode() {
      return new Promise((resolve, reject) => {
        this.finish = () => { this.complete = true; resolve() }
        this.reject = reject
      })
    }
    removeAttribute(name) { if (name === 'src') this.reject() }
  }
  t.after(() => { globalThis.Image = old })
  const log = []
  const buffer = frameBuffer('abc', (image, frame) => log.push([frame, image.src]), () => log.push('error'))
  return { requests, log, buffer }
}

test('keeps the old picture until decode, then displays only the last requested frame', async t => {
  const { requests, log, buffer } = setup(t)
  const first = buffer.seek(1)
  requests[0].finish()
  await first
  assert.equal(requests[1].src, '/api/frame/abc/1/')
  const second = buffer.seek(2)
  const third = buffer.seek(3)
  assert.deepEqual(log, [[1, '/api/frame/abc/0/']])
  requests[2].finish()
  await third
  requests[1].finish()
  await second
  assert.deepEqual(log, [[1, '/api/frame/abc/0/'], [3, '/api/frame/abc/2/']])
  await buffer.seek(2)
  assert.equal(requests.filter(r => r.src.endsWith('/1/')).length, 1)
  assert.equal(log.at(-1)[0], 2)
  buffer.clear()
})

test('missing and invalid frames fail closed, retry works and disposal cancels a seek', async t => {
  const { requests, log, buffer } = setup(t)
  for (const frame of [0, 1.5, '', -1]) await buffer.seek(frame)
  assert.equal(requests.length, 0)
  const missing = buffer.seek(10)
  requests[0].reject()
  await missing
  assert.deepEqual(log, Array(5).fill('error'))
  const retry = buffer.seek(10)
  requests[1].finish()
  await retry
  const late = buffer.seek(11)
  buffer.clear()
  await late
  assert.deepEqual(log.at(-1), [10, '/api/frame/abc/9/'])
  assert.equal(log.length, 6)
})
