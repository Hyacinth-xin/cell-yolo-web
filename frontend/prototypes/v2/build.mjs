// HT22 preview only. From the project root pass the three local result.json files
// (peroxide split, arsenic split, peroxide origin) and the original project logo.
// FFMPEG can point at the existing executable. No data is served or uploaded.
import fs from 'node:fs'
import path from 'node:path'
import { execFileSync } from 'node:child_process'
import assert from 'node:assert/strict'
import { h } from 'vue'
import { renderToString } from 'vue/server-renderer'
import * as icons from 'lucide-vue-next'

const files = process.argv.slice(2)
assert.equal(files.length,4,'需要三组任务和原始 Logo')
const jobs = [], clips = [], sources = []
const read = file => fs.readFileSync(new URL(file,import.meta.url),'utf8')
function frames(file,n) {
  const bytes = execFileSync(process.env.FFMPEG || 'ffmpeg', [
    '-v','error','-protocol_whitelist','file','-i',fs.realpathSync(file),
    '-vsync','0','-vf','scale=1294:972','-q:v','3','-f','image2pipe','-vcodec','mjpeg','-'
  ],{windowsHide:true,maxBuffer:96*1024*1024})
  const result = []
  for(let start=0; start<bytes.length;){
    const end=bytes.indexOf(Buffer.from([255,217]),start)
    assert(end>start && bytes[start]===255 && bytes[start+1]===216)
    result.push(bytes.toString('base64',start,end+2))
    start=end+2
  }
  assert.equal(result.length,n)
  return result
}
for(const [i,file] of files.slice(0,3).entries()){
  const r=JSON.parse(fs.readFileSync(file,'utf8'))
  const n=r.total_frames, model=path.basename(r.model_name), clip=i%2
  assert.equal(n,[50,80,50][i])
  assert.equal(n,r.video_duration*10)
  assert.equal(model,i===2?'best_origin.pt':'best_split.pt')
  const dir=path.join(path.dirname(file),'output')
  const video=fs.realpathSync(r.original_video_path)
  if(sources[clip]) assert.equal(video,sources[clip])
  else { sources.push(video); clips.push(frames(video,n)) }
  const points=r.tracking_data.map(p=>[p.frame,p.track_id,p.bb_left+p.bb_width/2,
      p.bb_top+p.bb_height/2,p.bb_width,p.bb_height])
  const index=new Map()
  for(const [f,id,...box] of points){
    assert(Number.isInteger(f) && f>=1 && f<=n && Number.isSafeInteger(id))
    assert(box.every(Number.isFinite) && box[2]>0 && box[3]>0)
    const key=f+':'+id
    assert(!index.has(key))
    index.set(key,box)
  }
  // Independent check against the offline per-frame labels (zero-based filenames).
  for(let k=0;k<n;k++){
    const labels=fs.readFileSync(path.join(dir,'labels','t'+String(k).padStart(4,'0')+'.txt'),'utf8')
    for(const line of labels.split(/\r?\n/).filter(s=>s.trim())){
      const [id,,...coords]=line.trim().split(/\s+/).map(Number)
      const key=(k+1)+':'+id, box=index.get(key)
      assert(box && coords.length===4)
      coords.forEach((v,j)=>assert(Math.abs(v*(j%2?1942:2588)-box[j])<0.002,key))
      index.delete(key)
    }
  }
  assert.equal(index.size,0)
  const date=r.created_at.slice(0,10)
  assert(/^\d{4}-\d\d-\d\d$/.test(date))
  jobs.push({clip,model,date,n,points,baked:frames(path.join(dir,'tracking_result.mp4'),n)})
  console.log(model,n,points.length)
}
const template=read('index.html'), js=read('workbench.js')
const license=read('../../node_modules/lucide-vue-next/LICENSE')
const names=new Set([...(template+js).matchAll(/data-i="(\w+)"|'([A-Z][a-zA-Z0-9]+)'/g)]
  .map(m=>m[1]||m[2]).filter(k=>Object.hasOwn(icons,k)))
const symbols=await Promise.all([...names].map(async name=>{
  const svg=await renderToString(h(icons[name]))
  return '<symbol id="i'+name+'" viewBox="0 0 24 24">'+svg.slice(svg.indexOf('>')+1,svg.lastIndexOf('</svg>'))+'</symbol>'
}))
const html=template.replace('<!--icons-->',()=>'<'+ '!--'+license+'-->'+symbols.join(''))
  .replace('/*styles*/',()=>read('style.css'))
  .replace('LOGO_DATA',()=>fs.readFileSync(files[3],'base64'))
  .replace('/*app*/',()=>js)
  .replace('/*localData*/null',()=>JSON.stringify({jobs,clips}))
const out=new URL('../../../build/工作台预览/',import.meta.url)
fs.mkdirSync(out,{recursive:true})
fs.writeFileSync(new URL('慧眼识胞 · 分析工作台 V2.html',out),html)
console.log('V2',html.length)
