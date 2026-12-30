import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'
import { fileURLToPath } from 'node:url'
import { createJiti } from 'jiti'
import { createRenderer, h, nextTick, ref } from 'vue'
import { compileScript, parse } from 'vue/compiler-sfc'

// Render the actual Vue component without loading a browser, video or stylesheet.
const file = fileURLToPath(new URL('../src/components/analysis/video-comparison/VideoComparison.vue', import.meta.url))
const source = readFileSync(file, 'utf8').replace("import '@/assets/styles/colors.css'", '')
const { descriptor } = parse(source, { filename: file })
const { content } = compileScript(descriptor, { id: 'test', inlineTemplate: true })
const Player = createJiti(import.meta.url).evalModule(content, { filename: file + '.ts', async: false }).default

function player() {
  const node = tag => ({ tag, children: [], text: '', playbackRate: 1, defaultPlaybackRate: 1 })
  const renderer = createRenderer({
    createElement: node, createText: node, createComment: node,
    setText: (el, text) => { el.text = text },
    setElementText: (el, text) => { el.text = text },
    patchProp: (el, key, _, value) => { el[key.replace(/^\./, '')] = value },
    insert(el, parent) { el.parent = parent; parent.children.push(el) },
    remove(el) { el.parent.children.splice(el.parent.children.indexOf(el), 1) },
    parentNode: el => el.parent, nextSibling: () => null,
  })
  const root = node('root')
  const task = ref('first')
  const all = el => [el, ...el.children.flatMap(all)]
  const videos = () => all(root).filter(el => el.tag === 'video')
  const app = renderer.createApp({
    render: () => h(Player, {
      record: { task_id: task.value, video_path: 'a', result: { output_video_path: 'b' } },
    }),
  })
  app.mount(root)
  const choose = async rate => {
    all(root).find(el => el.onClick && el.parent.class === 'rate-control-wrapper').onClick()
    await nextTick()
    const choice = all(root).find(el => el.class?.includes('rate-option') && parseFloat(el.text) === rate)
    assert.ok(choice, 'missing rate ' + rate)
    choice.onClick()
    await nextTick()
  }
  return { videos, choose, task, app }
}

test('both videos open at half speed and a new task resets speed', async t => {
  const { videos, choose, task, app } = player()
  t.after(() => app.unmount())
  assert.deepEqual(videos().map(v => v.playbackRate), [0.5, 0.5])
  await choose(2)
  task.value = 'second'
  await nextTick()
  assert.deepEqual(videos().map(v => v.defaultPlaybackRate), [0.5, 0.5])
  assert.deepEqual(videos().map(v => v.playbackRate), [0.5, 0.5])
})

test('a native rate change also controls the other video', async t => {
  const { videos, app } = player()
  t.after(() => app.unmount())
  const [first, second] = videos()
  first.playbackRate = 1.5
  first.onRatechange({ currentTarget: first })
  await nextTick()
  assert.equal(second.playbackRate, 1.5)
})

test('every menu label is the actual rate on both videos', async t => {
  const { videos, choose, app } = player()
  t.after(() => app.unmount())
  for (const rate of [1, 0.25, 2, 0.5]) {
    await choose(rate)
    assert.deepEqual(videos().map(v => v.playbackRate), [rate, rate])
  }
})
