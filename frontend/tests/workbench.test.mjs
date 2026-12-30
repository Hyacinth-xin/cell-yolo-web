import assert from 'node:assert/strict'
import { test } from 'node:test'
import { createJiti } from 'jiti'

const jiti=createJiti(import.meta.url)
const { taskRecord }=jiti('../src/lib/analysisData.ts')
const { indexTracks, inScope }=jiti('../src/components/analysis/workbench/tracks.ts')
const { frameSource, splitFrames }=jiti('../src/components/analysis/workbench/frameSource.ts')
const { draw, nearest }=jiti('../src/components/analysis/workbench/draw.ts')
const sample=(id,frame,left=1)=>({track_id:id,frame,bb_left:left,bb_top:0,bb_width:5,bb_height:6})
const rows=[sample(1,4),sample(1,1),sample(1,2,2.25),sample(2,1),sample(2,2)]
const record={task_id:'task',status:'completed',total_frames:4,video_duration:.4,cell_count:2,cells:[{cell_id:'1'},{cell_id:'2'}],tracking_data:rows}

test('compact frame boundaries are exact and truncated batches are rejected',async ()=>{
  const bytes=new Blob(['abbcccdddd'])
  const frames=splitFrames(bytes,'1,2,3,4')
  assert.deepEqual(await Promise.all(frames.map(b=>b.text())),['a','bb','ccc','dddd'])
  for (const invalid of ['1,2,3','0,10','10,-1,1','1,2,3,2,2']) {
    assert.throws(()=>splitFrames(bytes,invalid))
  }
})

test('old task preview counts actual observations, keeps precision and never bridges a gap',()=>{
  const before=JSON.stringify(record)
  const item=taskRecord({...record,result:record})
  const view=indexTracks(item.result)
  assert.equal(view.old,true)
  assert.equal(view.kept,1)
  assert.equal(view.keptRows,3)
  assert.deepEqual(view.stats(2),{total:2,kept:1,short:1,seen:1,delta:1.25})
  assert.equal(view.stats(4).delta,null)
  assert.equal(view.tracks.get(1)[0].x,3.5)
  assert.equal(JSON.stringify(record),before)
})
test('versioned task uses saved IDs rather than assuming today’s threshold',()=>{
  const view=indexTracks({...record,metrics_version:3,cells:[{cell_id:'2'}],cell_count:1})
  assert.deepEqual(view.frames.get(1).filter(p=>inScope(p,'kept')).map(p=>p.id),[2])
  assert.deepEqual(view.frames.get(1).filter(p=>inScope(p,'short')).map(p=>p.id),[1])
  assert.equal(view.keptRows,2)
})
test('missing raw data, empty jobs and invalid geometry remain distinct',()=>{
  const cells=[{cell_id:'9',frames:[{frame_number:2,bounding_box:{x:2,y:3,width:4,height:5}}]}]
  const legacy=indexTracks({...record,cells,cell_count:1,tracking_data:undefined})
  assert.equal(legacy.fromCells,true)
  assert.equal(legacy.first,2)
  assert.equal(legacy.kept,1)
  const zero=indexTracks({...record,tracking_data:[],cell_count:0,cells:[]})
  assert.equal(zero.tracks.size,0)
  for(const invalid of [[...rows,rows[0]],[sample(0,0)],[sample(0,5)],[sample(1,2,NaN)]]){
    assert.throws(()=>indexTracks({...record,tracking_data:invalid}))
  }
})
test('overlays scale with the actual video dimensions; no hard-coded cap on density',()=>{
  const input=Array.from({length:123},(_,i)=>sample(i,1,Math.floor(i/10)*50))
  input.forEach((r,i)=>r.bb_top=i%10*40)
  const index=indexTracks({...record,tracking_data:input})
  const ctx=new Proxy({measureText:()=>({width:20})},{get:(obj,k)=>obj[k]??(()=>{})})
  const canvas={getContext:()=>ctx}
  ctx.canvas=canvas
  const image={naturalWidth:750,naturalHeight:450}
  const view={scale:1,cx:.5,cy:.5,dots:false,ids:true,scope:'all',selected:null}
  const {hits,count}=draw(canvas,image,view,index.frames.get(1))
  assert.equal(count,123)
  assert.equal(hits.length,count)
  assert.equal(hits[0].x,5)
  assert.equal(hits[0].y,6)
  assert.equal(nearest(hits,hits[75].label.x+1,hits[75].label.y+1).id,75)
  assert.equal(draw(canvas,image,{...view,selected:0},index.frames.get(1)).count,1)
})
test('rapid seeks ignore superseded images; untagged old server responses cannot masquerade as originals',async t=>{
  const oldFetch=globalThis.fetch,oldImage=globalThis.Image
  t.after(()=>{globalThis.fetch=oldFetch;globalThis.Image=oldImage})
  globalThis.Image=class {async decode(){}}
  const requests=[]
  globalThis.fetch=(url,{signal})=>new Promise(resolve=>{
    requests.push({url,signal,finish:source=>resolve({ok:true,headers:{get:()=>source},blob:async()=>new Blob(['png'])})})
  })
  const source=frameSource('job',10)
  const first=source.get(1,['original'])
  const last=source.get(10,['original','annotated'])
  assert.equal(requests[0].signal.aborted,true)
  assert.equal(requests[1].url,'/api/frame/job/9/?source=original')
  requests[1].finish('original')
  requests[2].finish('annotated')
  assert.equal((await last).length,2)
  requests[0].finish('original')
  assert.equal(await first,undefined)
  source.clear()
  const old=source.get(1,['original'])
  requests.at(-1).finish(null)
  assert.equal(await old,null)
})
