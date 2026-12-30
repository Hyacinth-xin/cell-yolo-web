// Offline preview of the three local HT22 samples. From the repository root:
// node frontend/prototypes/build-workbench.mjs <peroxide-split.json> <arsenic-split.json> <peroxide-origin.json>
// Only use local, trusted project outputs. Pass FFMPEG in the environment if needed.
import fs from 'node:fs'
import path from 'node:path'
import { execFileSync } from 'node:child_process'
import { h } from 'vue'
import { renderToString } from 'vue/server-renderer'
import * as icons from 'lucide-vue-next'

const files = process.argv.slice(2)
if (files.length !== 3) throw Error('请依次传入过氧化氢 split、砷 split、过氧化氢 origin 三份 result.json。')
const clips = []
const jobs = []
const source = []
for (const [i, file] of files.entries()) {
  const record = JSON.parse(fs.readFileSync(file, 'utf8'))
  const clip = i % 2
  const n = record.total_frames
  const model = path.basename(record.model_name)
  if (n !== [50, 80, 50][i] || n !== record.video_duration * 10 ||
      model !== (i === 2 ? 'best_origin.pt' : 'best_split.pt')) throw Error('样例或顺序错误')
  const video = fs.realpathSync(record.original_video_path)
  if (source[clip] && video !== source[clip]) throw Error('过氧化氢两组分析应对应同一视频')
  if (!clips[clip]) {
    source[clip] = video
    const stream = execFileSync(process.env.FFMPEG || 'ffmpeg', [
      '-v','error','-protocol_whitelist','file','-i',video,'-vf','scale=960:720',
      '-q:v','3','-f','image2pipe','-vcodec','mjpeg','-'
    ], { windowsHide: true, maxBuffer: 64 * 1024 * 1024 })
    clips[clip] = []
    let start = 0
    while (start < stream.length) {
      const end = stream.indexOf(Buffer.from([0xff, 0xd9]), start)
      if (end < 0) throw Error('帧不完整')
      clips[clip].push(stream.toString('base64',start,end + 2))
      start = end + 2
    }
    if (clips[clip].length !== n) throw Error('原视频与结果帧数不符')
  }
  const points = record.tracking_data.map(r => [
    r.frame, r.track_id, Math.round(r.bb_left + r.bb_width / 2), Math.round(r.bb_top + r.bb_height / 2),
    Math.round(r.bb_width), Math.round(r.bb_height)
  ])
  const date = record.created_at.slice(0,10)
  if (!/^\d{4}-\d\d-\d\d$/.test(date) || points.some(row => !row.every(Number.isFinite))) {
    throw Error('样例格式错误')
  }
  jobs.push({clip,model,date,n,points})
}

const template = fs.readFileSync(new URL('./workbench.html', import.meta.url), 'utf8')
const license = fs.readFileSync(new URL('../node_modules/lucide-vue-next/LICENSE', import.meta.url), 'utf8')
const names = new Set([...template.matchAll(/data-i="(\w+)"|'([A-Z][a-zA-Z0-9]+)'/g)]
  .map(m => m[1] || m[2]).filter(k => Object.hasOwn(icons, k)))
const symbols = await Promise.all([...names].map(async name => {
  const svg = await renderToString(h(icons[name]))
  return `<symbol id="i${name}" viewBox="0 0 24 24">${svg.slice(svg.indexOf('>')+1,svg.lastIndexOf('</svg>'))}</symbol>`
}))
const html = template.replace('<!--icons-->', () => '<!--'+license+'-->'+symbols.join(''))
  .replace('/*localData*/null', () => JSON.stringify({jobs,clips}))
const out = new URL('../../build/工作台预览/', import.meta.url)
fs.mkdirSync(out, {recursive:true})
fs.writeFileSync(new URL('慧眼识胞 · 分析工作台.html', out), html)
