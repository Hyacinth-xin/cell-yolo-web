<script setup lang="ts">
import { computed, ref, reactive, watch, onBeforeUnmount, onMounted, toRaw, nextTick } from 'vue'
import { Activity, Layers, Scan, Crosshair, ScanSearch, Play, Pause, StepBack, StepForward,
  ZoomIn, ZoomOut, Maximize, Repeat2, Bookmark, ArrowLeftRight, X, ListChecks, Download } from 'lucide-vue-next'
import type { AnalysisRecord } from '@/stores/analysisStore'
import { draw, nearest, position, type Target, type View } from './draw'
import { frameSource, type Source } from './frameSource'
import { indexTracks, type Scope } from './tracks'

const props=defineProps<{record:AnalysisRecord}>()
const emit=defineEmits<{classic:[]}>()
const result=computed(()=>props.record.result!)
const index=computed(()=>{
  try { return indexTracks(toRaw(result.value)) }
  catch { return null }
})
const total=computed(()=>result.value.total_frames)
const fps=computed(()=>result.value.video_duration>0 ? total.value/result.value.video_duration : 0)
const duration=(n:number)=>fps.value ? (n/fps.value).toFixed(2)+' s' : n+' 帧'
const modes={live:'动态标注',raw:'原始影像',baked:'算法画面',pair:'双屏对照'}
type Mode=keyof typeof modes
const mode=ref<Mode>('live')
const reference=ref<Source>('original')
const overlay=computed(()=>mode.value==='live'||mode.value==='pair')
const settings=()=>({cx:.5,cy:.5,scale:1,selected:null,scope:'all',ids:false,trails:true,dots:false,length:12} as View)
const view=reactive(settings())
const frame=ref(1), target=ref(1), rate=ref(.5), repeat=ref(false), playing=ref(false)
const pending=ref(false), failed=ref(false), shown=ref(0), inView=ref(0)
const canvas=ref<HTMLCanvasElement>(), left=ref<HTMLCanvasElement>(), viewer=ref<HTMLElement>()
const report=ref<HTMLDialogElement>()
const stats=computed(()=>index.value?.stats(frame.value))
const marks=ref<number[]>([])
const hover=ref('')
const firstLabel=computed(()=>index.value?.fromCells?'已存轨迹':'全部轨迹')
const filterText=computed(()=>{
  const i=index.value
  if(!i)return ''
  if(i.fromCells)return '只保留了已存结果，无法核对原始短轨迹。'
  if(i.old)return '旧任务 · 本页按至少 3 次观测预览，历史报表不变。'
  return i.threshold ? '按任务记录纳入，至少观测 '+i.threshold+' 次。' : '按任务保存的分析清单统计。'
})
const percent=computed(()=>index.value?.tracks.size ? (index.value.kept/index.value.tracks.size*100).toFixed(2)+'%' : '—')
let buffer=frameSource(props.record.task_id,total.value)
const loaded=ref(false)
let images:HTMLImageElement[]=[]
let hits:Target[]=[]
let drag:{x:number;y:number;cx:number;cy:number;moved:boolean}|undefined
let timer:number|undefined, run=0
function paint(){
  if(!canvas.value || !images[0])return
  if(left.value && images[1])draw(left.value,images[1],view)
  const painted=draw(canvas.value,images[0],view,overlay.value?index.value?.frames.get(frame.value):undefined)
  hits=painted.hits; shown.value=painted.count; inView.value=hits.length
}
watch(view,paint,{flush:'post'})
function pause(){
  playing.value=false
  ++run
  window.clearTimeout(timer)
}
async function seek(n:number){
  if(!Number.isSafeInteger(n)||n<1||n>total.value||!index.value)return
  target.value=n
  pending.value=true
  hover.value=''
  const sources:Source[]=mode.value==='pair'?['original',reference.value]:[mode.value==='baked'?'annotated':'original']
  const next=await buffer.get(n,sources)
  if(next===undefined)return
  pending.value=false
  if(!next){
    pause()
    failed.value=true
    loaded.value=false;images=[];hits=[];shown.value=0
    buffer.clear()
    return
  }
  loaded.value=true;images=next
  frame.value=n
  failed.value=false
  paint()
}
function jump(n:number){
  pause()
  void seek(n)
}
async function play(){
  if(playing.value)return pause()
  if(pending.value||failed.value)return
  playing.value=true
  const token=++run
  if(frame.value===total.value)await seek(1)
  if(token!==run)return
  let due=performance.now()
  const schedule=()=>{
    const interval=1000/((fps.value||10)*rate.value)
    // Compensate for decoding time without skipping observations or accumulating lag.
    due=Math.max(due+interval,performance.now())
    timer=window.setTimeout(async()=>{
      if(token!==run)return
      await seek(frame.value===total.value?1:frame.value+1)
      if(token!==run)return
      if(frame.value===total.value&&!repeat.value)return pause()
      schedule()
    },due-performance.now())
  }
  schedule()
}
function changeMode(next:Mode){
  pause()
  mode.value=next
  loaded.value=false;images=[];hits=[];hover.value=''
  void seek(frame.value)
}
function restoreZoom(){view.scale=1;view.cx=view.cy=.5}
function showScope(s:Scope){
  view.selected=null;view.scope=s;restoreZoom()
}
function peak(short=false){
  if(!index.value)return
  report.value?.close()
  showScope(short?'short':'all')
  mode.value='live'
  loaded.value=false;images=[]
  jump(short?index.value.shortPeak:index.value.peak)
}
function reset(){
  Object.assign(view,settings())
  changeMode('live')
}
function constrain(){
  const padding=.5/view.scale
  view.cx=Math.min(1-padding,Math.max(padding,view.cx))
  view.cy=Math.min(1-padding,Math.max(padding,view.cy))
}
function zoom(factor:number,e?:WheelEvent){
  const c=canvas.value
  if(!c)return
  const p=e?position(c,e):{x:c.width/2,y:c.height/2}
  const prev=view.scale
  view.scale=Math.max(1,Math.min(6,prev*factor))
  view.cx+=(p.x/c.width-.5)*(1/prev-1/view.scale)
  view.cy+=(p.y/c.height-.5)*(1/prev-1/view.scale)
  constrain()
}
function down(e:PointerEvent){
  if(!canvas.value || e.button!==0)return
  canvas.value.setPointerCapture(e.pointerId)
  drag={...position(canvas.value,e),cx:view.cx,cy:view.cy,moved:false}
}
function move(e:PointerEvent){
  const c=canvas.value
  if(!c)return
  const {x,y}=position(c,e)
  if(drag&&view.scale>1){
    if(Math.hypot(x-drag.x,y-drag.y)>5)drag.moved=true
    if(drag.moved){
      view.cx=drag.cx-(x-drag.x)/c.width/view.scale
      view.cy=drag.cy-(y-drag.y)/c.height/view.scale
      constrain()
      hover.value=''
      return
    }
  }
  const p=nearest(hits,x,y)
  hover.value=p?'ID '+p.id+' · '+index.value?.tracks.get(p.id)?.length+' 次观测':''
}
function up(e:PointerEvent){
  if(drag&&!drag.moved&&canvas.value&&!pending.value){
    const {x,y}=position(canvas.value,e)
    const point=nearest(hits,x,y)
    if(point){
      pause()
      view.selected=view.selected===point.id?null:point.id
    }
  }
  drag=undefined;hover.value=''
}
function bookmark(){
  const n=frame.value
  marks.value=marks.value.includes(n)?marks.value.filter(m=>m!==n):[...marks.value,n].sort((a,b)=>a-b)
}
async function full(){
  if(document.fullscreenElement)await document.exitFullscreen()
  else await viewer.value?.requestFullscreen()
}
function keys(e:KeyboardEvent){
  if(e.altKey||e.metaKey||e.ctrlKey||report.value?.open||!viewer.value?.contains(document.activeElement))return
  if((e.target as HTMLElement)?.closest('input,select,textarea')||e.code==='Space'&&(e.target as HTMLElement)?.closest('button'))return
  switch(e.code){
    case 'ArrowLeft': jump(target.value-1);break
    case 'ArrowRight': jump(target.value+1);break
    case 'Space': play();break
    case 'KeyI': view.ids=!view.ids;break
    case 'KeyD': view.dots=!view.dots;break
    case 'KeyF': void full();break
    case 'KeyB': bookmark();break
    default:return
  }
  e.preventDefault()
}
function exportQuality(){
  const i=index.value
  if(!i)return
  const summary={task_id:props.record.task_id,metrics_version:result.value.metrics_version??null,
    source:i.fromCells?'saved_cells':i.old?'preview_only':'saved_inclusion',min_observations:i.threshold??null,
    raw_tracks:i.fromCells?null:i.tracks.size,included_tracks:i.kept,
    raw_rows:i.fromCells?null:i.rows,included_rows:i.keptRows,
    excluded_ids:i.fromCells?null:[...i.tracks].filter(([,list])=>!list[0]?.included).map(([id])=>id)}
  const a=document.createElement('a')
  a.href=URL.createObjectURL(new Blob([JSON.stringify(summary,null,2)],{type:'application/json'}))
  a.download='quality_'+props.record.task_id+'.json'
  a.click()
  window.setTimeout(()=>URL.revokeObjectURL(a.href),10000)
}
function clear(){
  pause();buffer.clear();loaded.value=false;images=[];hits=[]
}
async function init(){
  clear()
  buffer=frameSource(props.record.task_id,total.value)
  if(index.value){
    await nextTick()
    jump(Math.min(total.value,frame.value===1?index.value?.first??1:frame.value))
  }
}
onMounted(init)
watch(result,init)
onBeforeUnmount(clear)
</script>
<template>
  <div v-if="!index || !stats" class="fallback">
    <h3>此任务缺少可核对的动态标注数据</h3>
    <p>仍可查看原有视频、详情和图表。</p>
    <button @click="emit('classic')">打开原视频对比</button>
  </div>
  <div v-else class="workbench">
    <section ref="viewer" class="viewer" tabindex="0" @keydown="keys" aria-label="影像工作台">
      <div class="top">
        <button v-for="(text,key) in modes" :key="key" :aria-pressed="mode===key" @click="changeMode(key)">{{text}}</button>
        <span class="grow"/>
        <button title="缩小" :disabled="view.scale<=1" @click="zoom(1/1.5)"><ZoomOut/></button>
        <button title="复位" @click="restoreZoom">{{Math.round(view.scale*100)}}%</button>
        <button title="放大" :disabled="view.scale>=6" @click="zoom(1.5)"><ZoomIn/></button>
      </div>
      <div class="pictures" :class="{dual:mode==='pair'}">
        <div v-if="mode==='pair'" class="picture">
          <canvas ref="left" aria-label="参考画面"/>
          <button class="reference" title="切换参考影像" @click="reference=reference==='original'?'annotated':'original';changeMode('pair')">
            <ArrowLeftRight/>{{reference==='original'?'原始影像':'算法画面'}}
          </button>
        </div>
        <div class="picture">
          <canvas ref="canvas" aria-label="追踪结果" @wheel.prevent="zoom($event.deltaY>0 ? .8:1.25,$event)"
            @pointerdown="down" @pointermove="move" @pointerup="up" @pointercancel="drag=undefined"
            @pointerleave="hover=''" />
          <span v-if="!pending&&!failed&&overlay&&!shown" class="empty">
            {{view.selected!=null?'该轨迹在此帧未被观测':'本帧没有符合条件的轨迹'}}
          </span>
        </div>
        <div v-if="failed||pending&&!loaded" class="problem" role="status">
          <template v-if="failed">
            <span>无法读取第 {{target}} 帧，请检查源文件或访问权限。</span>
            <div><button @click="jump(target)">重试</button><button @click="emit('classic')">原视频对比</button></div>
          </template>
          <template v-else>正在读取第 {{target}} 帧…</template>
        </div>
      </div>
      <div class="caption">
        <span v-if="failed">未载入画面</span>
        <span v-else-if="pending && frame!==target">显示第 {{frame}} 帧 · 正在载入第 {{target}} 帧</span>
        <span v-else-if="overlay">已标注 <b>{{shown}}</b> / {{stats.total}} 条{{view.scale>1?' · 视野内 '+inView:''}}</span>
        <span v-else>{{mode==='raw'?'原始影像':'算法输出 · 固定标注'}}</span>
        <button v-if="view.selected!==null && overlay" @click="view.selected=null">ID {{view.selected}} · 取消聚焦 ×</button>
        <span class="grow"/>
        <span class="hint">{{hover || (mode==='pair'?'左上角切换参考影像':overlay?'点击细胞聚焦 · 滚轮缩放':'滚轮缩放 · 拖动平移')}}</span>
      </div>
      <div class="timeline">
        {{duration(frame-1)}}
        <input type="range" min="1" :max="total" :value="target" aria-label="定位到帧"
          @input="jump(+($event.target as HTMLInputElement).value)" />
        {{duration(total)}}
      </div>
      <div class="transport">
        <button class="play" :disabled="failed||pending&&!playing" :title="playing?'暂停':'播放'" @click="play">
          <Pause v-if="playing"/><Play v-else/>
        </button>
        <button title="上一帧" :disabled="target<=1" @click="jump(target-1)"><StepBack/></button>
        <button title="下一帧" :disabled="target>=total" @click="jump(target+1)"><StepForward/></button>
        <input class="frame-number" type="number" min="1" :max="total" :value="target" aria-label="帧号"
          @change="jump(+($event.target as HTMLInputElement).value);($event.target as HTMLInputElement).value=String(target)"/> / {{total}} 帧
        <span class="grow"/>
        <button title="标记本帧（当前工作台内有效）" :aria-pressed="marks.includes(frame)" :disabled="pending||failed" @click="bookmark"><Bookmark/></button>
        <select v-if="marks.length" aria-label="跳转至标记帧" @change="jump(+($event.target as HTMLSelectElement).value);($event.target as HTMLSelectElement).value=''">
          <option value="" disabled selected>标记</option><option v-for="n in marks" :key="n">{{n}}</option>
        </select>
        <select v-model.number="rate" aria-label="播放速度" title="默认 0.5 倍速，按原视频时长估算，慢加载时保持逐帧顺序">
          <option v-for="speed in [.25,.5,1,2]" :value="speed" :key="speed">{{speed}}×{{speed===.5?' 默认':''}}</option>
        </select>
        <button title="循环播放" :aria-pressed="repeat" @click="repeat=!repeat"><Repeat2/></button>
        <button title="全屏" @click="full"><Maximize/></button>
      </div>
    </section>
    <div class="instruments">
      <section class="pane">
        <header><h3><Layers/>标注图层</h3><button @click="reset">重置</button></header>
        <template v-if="overlay">
          <div class="scopes">
            <button v-for="s in (['all','kept','short'] as const)" :key="s" :class="s"
              :aria-pressed="view.selected===null&&view.scope===s" :disabled="index.fromCells&&s!=='all'" @click="showScope(s)">
              <i/>{{s==='all'?firstLabel:s==='kept'?'纳入分析':'短轨迹（已排除）'}}
              <b>{{s==='all'?stats.total:s==='kept'?stats.kept:index.fromCells?'—':stats.short}}</b>
            </button>
          </div>
          <div class="segment">
            <button :aria-pressed="!view.dots" @click="view.dots=false"><Scan/>检测框</button>
            <button :aria-pressed="view.dots" @click="view.dots=true"><Crosshair/>中心点</button>
          </div>
          <label>轨迹编号<input type="checkbox" v-model="view.ids"/></label>
          <label>运动轨迹<input type="checkbox" v-model="view.trails"/></label>
          <label>轨迹长度<input type="range" min="2" max="50" v-model.number="view.length" :disabled="!view.trails"/>{{view.length}} 帧</label>
        </template>
        <p v-else>{{mode==='raw'?'原始画面没有标注。':'算法标注已写入画面。'}} 切换到“动态标注”可以调整图层。</p>
      </section>
      <section class="pane metrics">
        <header><h3><Activity/>帧统计</h3><small>{{index.old?'三次观测预览':'仅纳入分析'}}</small></header>
        <div>当前轨迹 <b>{{stats.kept}} <small>条</small></b></div>
        <div>累计轨迹 <b>{{stats.seen}} <small>条</small></b></div>
        <div>平均帧间位移 <b>{{stats.delta?.toFixed(2)??'—'}} <small>px</small></b></div>
      </section>
      <section class="pane summary">
        <header><h3>整项任务</h3><button @click="report?.showModal()"><ListChecks/>数据质量</button></header>
        <template v-if="!index.fromCells">
          <div>纳入 {{index.kept}} / {{index.tracks.size}} 条 <strong>{{percent}}</strong></div>
          <div v-if="index.tracks.size" class="meter"><i :style="{width:percent}"/></div>
        </template>
        <small v-if="index.old||index.fromCells">{{filterText}}</small>
        <button v-if="index.tracks.size" @click="peak()"><ScanSearch/>跳到最密集帧</button>
      </section>
    </div>
    <dialog ref="report">
      <header><h3>数据质量</h3><button title="关闭" @click="report?.close()"><X/></button></header>
      <p>{{filterText}} 标注图层不改变统计范围。</p>
      <table><thead><tr><th>筛选范围</th><th>轨迹数</th><th>观测记录</th></tr></thead><tbody>
        <tr v-if="!index.fromCells"><td>原始</td><td>{{index.tracks.size}}</td><td>{{index.rows}}</td></tr>
        <tr><td>纳入</td><td>{{index.kept}}</td><td>{{index.keptRows}}</td></tr>
        <tr v-if="!index.fromCells"><td>排除</td><td>{{index.tracks.size-index.kept}}</td><td>{{index.rows-index.keptRows}}</td></tr>
      </tbody></table>
      <p>累计轨迹按已出现的编号去重。平均帧间位移仅计算前后两帧均有观测的检测框中心距离。轨迹数不能直接等同于细胞数，保留率也不代表识别准确率。</p>
      <header><button @click="exportQuality"><Download/>导出质量摘要</button>
        <button v-if="index.kept<index.tracks.size" @click="peak(true)">查看短轨迹集中帧</button></header>
    </dialog>
  </div>
</template>
<style scoped src="./workbench.css"></style>
