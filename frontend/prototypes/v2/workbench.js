const $=id=>document.getElementById(id), ico=name=>`<svg class="icon" aria-hidden="true"><use href="#i${name}"/></svg>`
document.querySelectorAll('[data-i]').forEach(b=>b.insertAdjacentHTML('afterbegin',ico(b.dataset.i)))
if(!data){$('loading').textContent='请打开已装入样例的离线预览文件。';throw Error('Missing local samples')}
const {jobs,clips}=data
const names=['HT22 细胞迁移分析','HT22 细胞运动追踪','HT22 细胞迁移分析']
const labels=['过氧化氢刺激','砷刺激','过氧化氢刺激']
const fmt=n=>n.toLocaleString('zh-CN'), sec=f=>'00:0'+(f/10).toFixed(1)
const icons=['Crosshair','Waypoints','Activity'], hues=['#078f87','#567ce8','#9664db']
const titles=['当前轨迹','累计轨迹','平均帧间位移'], units=['条','条','px']
const tabs=[...document.querySelectorAll('.tab')]
const stage=$('screen'), dlg=$('dialog'), starred=new Set(), marks=new Set()
let job,idx=0,frame=1,tab=0,timer=0,playing=false,loading=0,repeat=false,filter=false,selection=null,visible=[],notifyTimer

let mode='live',scope='all',style='box',scale=1,cx=.5,cy=.5
let raw=null, baked=null, pending=false, latestDraw=[], labelRects=[], hit=null, compareBaked=false
const width=2588,height=1942,minCount=3
const desk=$('desk'),canvas=$('tracked'),photos=new Map()
const fraction=(a,b)=>(a/b*100).toFixed(2)+'%'
function tell(text){
 $('toast').textContent=text;$('toast').hidden=false;clearTimeout(notifyTimer);notifyTimer=setTimeout(()=>$('toast').hidden=true,2300)
}
function modal(title,html){
 pause();$('caption').textContent=title;$('dialogBody').innerHTML=html;dlg.showModal()
}
$('close').onclick=()=>dlg.close()
dlg.onclick=e=>{if(e.target===dlg&&e.clientX<dlg.getBoundingClientRect().left)dlg.close()}
$('theme').onclick=()=>{$('theme').innerHTML=ico(document.body.classList.toggle('dark')?'Sun':'Moon')}
const small=matchMedia('(max-width:1120px)')
const collapse=()=>document.body.classList.toggle('compact',small.matches)
collapse();small.onchange=collapse
$('menu').onclick=$('mask').onclick=()=>document.body.classList.toggle('compact')
function historyList(){
 $('ns').textContent=starred.size||'';$('nm').textContent=marks.size||''
 $('all').classList.toggle('active',!filter)
 $('stars').classList.toggle('active',filter)
 $('star').classList.toggle('starred',starred.has(idx))
 $('star').title=starred.has(idx)?'取消收藏':'收藏分析'
 $('history').innerHTML=jobs.map((j,i)=>{
 if(filter&&!starred.has(i)||!(names[i]+labels[i]+j.model).toLowerCase().includes($('find').value.toLowerCase()))return ''
 return `<button data-job="${i}" class="${idx===i?'active':''}"><img src="data:image/jpeg;base64,${clips[j.clip][20]}" alt=""><span class="grow">${labels[i]} · HT22<small>${j.model.replace('.pt','')}　·　${j.n} 帧</small></span></button>`
 }).join('')||'<p class="muted" style="padding:12px">'+(filter&&!starred.size?'点击任务右侧的星标即可收藏。':'没有匹配的记录。')+'</p>'
 $('history').querySelectorAll('button').forEach(b=>b.onclick=()=>{switchJob(+b.dataset.job);collapse()})
}
$('star').onclick=()=>{starred.has(idx)?starred.delete(idx):starred.add(idx);historyList()}
$('all').onclick=()=>{filter=false;$('find').value='';historyList();switchTab(0)}
$('stars').onclick=()=>{filter=!filter;historyList()}
$('search').onclick=()=>{$('find').hidden=!$('find').hidden;$('find').value='';historyList();if(!$('find').hidden)$('find').focus()}
$('find').oninput=historyList

// Keep unrounded source coordinates. Classification uses total observed
// frames for the ID across the whole task, never the visible time range.
function prepare(j) {
  const tracks=new Map(), frames=Array.from({length:j.n+1},()=>[])
  for(const [f,id,x,y,w,h] of j.points) {
    if(!tracks.has(id)) tracks.set(id,[])
    const p={f,id,x,y,w,h,d:null}
    tracks.get(id).push(p)
    frames[f].push(p)
  }
  let kept=0, rows=0
  for(const points of tracks.values()) {
    points.sort((a,b)=>a.f-b.f)
    const ok=points.length>=minCount
    if(ok){kept++;rows+=points.length}
    points.forEach((p,k)=>{
      p.ok=ok
      const prev=points[k-1]
      if(prev && p.f===prev.f+1) p.d=Math.hypot(p.x-prev.x,p.y-prev.y)
    })
  }
  const seen=new Set(),series=[[],[],[]]
  for(const row of frames.slice(1)){
    const valid=row.filter(p=>p.ok)
    valid.forEach(p=>seen.add(p.id))
    const steps=valid.filter(p=>p.d!==null)
    series[0].push(valid.length)
    series[1].push(seen.size)
    series[2].push(steps.length?steps.reduce((sum,p)=>sum+p.d,0)/steps.length:null)
  }
  Object.assign(j,{tracks,frames,series,kept,rows})
}
jobs.forEach(prepare)
function choose(selector,key,value) {
  document.querySelectorAll(selector).forEach(b=>{
    const yes=b.dataset[key]===value
    b.classList.toggle('active',yes)
    b.setAttribute('aria-pressed',String(yes))
  })
}
function switchJob(i,f=31,target=0) {
  pause()
  idx=i;job=jobs[idx]; selection=null; scope='all'
  raw=baked=null
  frame=f; mode='live'
  photos.clear()
  resetZoom()
  $('title').textContent=names[i]
  $('meta').innerHTML=`<span class="row">${ico('Microscope')}${labels[i]}</span><i></i>${job.model}<i></i>${job.n} 帧<i></i>10 fps<i></i><time>${job.date}</time>`
  $('rate').value='.5'; $('seek').max=job.n; $('duration').textContent=sec(job.n)
  $('summary').innerHTML=`<div class="between"><span>纳入 ${job.kept} / ${job.tracks.size} 条</span><b>${fraction(job.kept,job.tracks.size)}</b></div>
    <div class="meter"><i style="width:${fraction(job.kept,job.tracks.size)}"></i></div>`
  historyList()
  return switchTab(target)
}
function getPhoto(n,isBaked){
  const key=[idx,n,isBaked].join(':')
  if(!photos.has(key)){
    const image=new Image()
    image.src='data:image/jpeg;base64,'+(isBaked?job.baked:clips[job.clip])[n-1]
    const promise=image.decode().then(()=>image,()=>null)
    photos.set(key,promise)
    if(photos.size>8)photos.delete(photos.keys().next().value)
  }
  return photos.get(key)
}
async function seek(n) {
  const id=++loading
  n=Math.max(1,Math.min(job.n,Math.round(n)||1))
  pending=true
  $('loading').hidden=!!raw
  const needBaked=mode==='baked'||(mode==='pair'&&compareBaked)
  const [a,b]=await Promise.all([getPhoto(n,false),needBaked?getPhoto(n,true):null])
  if(id!==loading)return
  if(!a || (needBaked&&!b)){
    pause(); photos.clear();raw=null;pending=false
    $('loading').hidden=false;$('loading').textContent='帧未能载入，点击重试'
    $('loading').onclick=()=>seek(n)
    return
  }
  raw=a;baked=b;frame=n;pending=false
  $('loading').hidden=true
  hit=null; $('hover').hidden=true
  draw()
  for(const f of [n+1,n-1])if(f>=1&&f<=job.n){
    getPhoto(f,false)
    if(needBaked)getPhoto(f,true)
  }
}
function resetZoom(){scale=1;cx=cy=.5}
function project(p){return [((p.x/width-cx)*scale+.5)*1294,((p.y/height-cy)*scale+.5)*971]}
const toWorld=([x,y])=>[(x/1294-.5)/scale+cx,(y/971-.5)/scale+cy]
function limitPan(){
  const pad=.5/scale
  cx=Math.max(pad,Math.min(1-pad,cx));cy=Math.max(pad,Math.min(1-pad,cy))
}
function zoom(factor,pos=[647,485.5]){
  const [x,y]=toWorld(pos)
  scale=Math.min(6,Math.max(1,scale*factor))
  cx=x-(pos[0]/1294-.5)/scale; cy=y-(pos[1]/971-.5)/scale
  limitPan();paint()
}
function base(canvas,pic){
  const ctx=canvas.getContext('2d')
  const w=pic.naturalWidth,h=pic.naturalHeight
  ctx.drawImage(pic,w*(cx-.5/scale),h*(cy-.5/scale),w/scale,h/scale,0,0,1294,971)
  return ctx
}
function annotate(ctx,p,x,y){
  const color=selection!==null?'#fff177':p.ok?'#19ffe0':'#ffb229'
  const w=p.w*1294/width*scale, h=p.h*971/height*scale
  const dot=style==='dot'
  ctx.save()
  ctx.strokeStyle=color;ctx.fillStyle=color
  if($('trails').checked){
    const line=job.tracks.get(p.id)
    ctx.beginPath()
    let lastFrame=-1
    for(const v of line){
      if(v.f>frame)break
      if(v.f<=frame-Number($('length').value))continue
      const [u,vv]=project(v)
      if(v.f===lastFrame+1)ctx.lineTo(u,vv)
      else ctx.moveTo(u,vv)
      lastFrame=v.f
    }
    ctx.lineJoin='round'
    ctx.lineWidth=4.4;ctx.strokeStyle='#06243599';ctx.stroke()
    ctx.lineWidth=2.2;ctx.strokeStyle=color;ctx.stroke()
  }
  if(!dot){
    ctx.beginPath()
    if(!p.ok) {
      ctx.setLineDash([7,5])
      ctx.rect(x-w/2,y-h/2,w,h)
    }else{
      const len=Math.min(w*.28,h*.28,18)
      for(const a of [-1,1])for(const b of [-1,1]){
        const u=x+a*w/2,v=y+b*h/2
        ctx.moveTo(u-a*len,v);ctx.lineTo(u,v);ctx.lineTo(u,v-b*len)
      }
    }
    ctx.lineWidth=4.4;ctx.strokeStyle='#012231b0';ctx.stroke()
    ctx.lineWidth=2.1;ctx.strokeStyle=color;ctx.stroke()
    ctx.setLineDash([])
  }
  ctx.beginPath()
  if(!p.ok){
    const r=dot?8:5
    ctx.moveTo(x,y-r);ctx.lineTo(x+r,y);ctx.lineTo(x,y+r);ctx.lineTo(x-r,y);ctx.closePath()
  }else ctx.arc(x,y,dot?5.6:3.4,0,Math.PI*2)
  ctx.lineWidth=2;ctx.strokeStyle='#003132';ctx.fill();ctx.stroke()
  ctx.restore()
}
// Place labels after the boxes. Reject collisions with other labels and
// center markers. Keep all IDs and draw a leader when an ID needs moving.
function labelLayer(ctx) {
  ctx.save()
  ctx.font='bold 19px Segoe UI, Arial'
  const occupied=[]
  for(const {p,x,y} of visible){
    const text=String(p.id)
    const size=ctx.measureText(text).width+10
    const gap=style==='dot'?11:Math.min(56,p.h*971/height*scale/2)
    const free=(u,v)=>!occupied.some(r=>u<r.right+3&&u+size>r.left-3&&v<r.bottom+3&&v+24>r.top-3)
      && !visible.some(c=>c.x>u-6&&c.x<u+size+6&&c.y>v-6&&c.y<v+30)
    let u,v
    search: for(let d=0;d<=420;d+=27){
      for(const dy of [-gap-24-d,gap+d,-12-d,-12+d]){
        for(const dx of [0,-size*.65,size*.65,-size-d,size+d]){
          u=Math.min(1294-size,Math.max(0,x-size/2+dx))
          v=Math.max(0,Math.min(947,y+dy))
          if(free(u,v))break search
        }
      }
    }
    occupied.push({left:u,right:u+size,top:v,bottom:v+24})
    const color=selection!==null?'#fff177':p.ok?'#19ffe0':'#ffb229'
    const tx=Math.max(u,Math.min(u+size,x)),ty=Math.max(v,Math.min(v+24,y))
    if(Math.abs(x-tx)>1||Math.abs(ty-y)>gap+2) {
      ctx.beginPath();ctx.moveTo(x,y);ctx.lineTo(tx,ty)
      ctx.lineWidth=3;ctx.strokeStyle='#132837aa';ctx.stroke()
      ctx.lineWidth=1.3;ctx.strokeStyle=color;ctx.stroke()
    }
  }
  occupied.forEach(({left:u,top:v,right},i)=>{
    const p=visible[i].p, size=right-u, text=String(p.id)
    const color=selection!==null?'#fff177':p.ok?'#19ffe0':'#ffb229'
    ctx.fillStyle='#0a1d30e0';ctx.fillRect(u,v,size,24)
    ctx.fillStyle=color;ctx.fillText(text,u+5,v+19)
  })
  ctx.restore()
  return occupied
}
function paint() {
  if(!raw || tab===1 || tab===2 || (mode==='baked'&&!baked))return
  const ctx=base(canvas,mode==='baked'?baked:raw)
  if(mode==='pair'&&(!compareBaked||baked))base($('raw'),compareBaked?baked:raw)
  const live=mode==='live'||mode==='pair'
  const row=job.frames[frame]
  visible=[];latestDraw=[]
  if(live)for(const p of row){
    if(selection!==null ? p.id!==selection : scope==='kept'?!p.ok:scope==='short'?p.ok:false)continue
    const [x,y]=project(p)
    annotate(ctx,p,x,y)
    latestDraw.push(p.id)
    if(x>=0&&x<=1294&&y>=0&&y<=971)visible.push({x,y,p})
  }
  labelRects=live&&($('ids').checked||selection!==null)?labelLayer(ctx):[]
  $('zoom').textContent=Math.round(scale*100)+'%'
  $('minus').disabled=scale<=1;$('plus').disabled=scale>=6
  $('clear').hidden=selection===null||!live
  $('empty').hidden=!live||latestDraw.length>0
  $('empty').textContent=selection!==null?'ID '+selection+' 在当前帧未被观测':scope==='short'?'本帧没有短轨迹':'本帧无对应追踪记录'
  $('shown').innerHTML=live?(selection!==null?'聚焦 ID '+selection+' · ':'')+`已标注 <b>${latestDraw.length}</b> / ${row.length} 条`+(scale>1?' · 视野内 '+visible.length:''):mode==='raw'?'原始视频 · 无叠加标注':'算法输出视频 · 固定标注'
  $('hint').textContent=scale>1?'拖动平移 · 点击百分比复位':mode==='pair'?'点击左上角切换原始影像与算法视频':live?'点击细胞聚焦 · 滚轮缩放':'滚轮缩放'
  canvas.style.cursor=scale>1?'grab':live?'crosshair':'default'
}
function local(e){
  const r=canvas.getBoundingClientRect(),s=Math.min(r.width/1294,r.height/971)
  return [(e.clientX-r.left-r.width/2)/s+647,(e.clientY-r.top-r.height/2)/s+485.5]
}
let drag=null
canvas.onwheel=e=>{e.preventDefault();zoom(e.deltaY>0?.8:1.25,local(e))}
canvas.onpointerdown=e=>{
  canvas.setPointerCapture(e.pointerId)
  drag={point:local(e),cx,cy,moved:false}
}
canvas.onpointermove=e=>{
  const [x,y]=local(e)
  if(drag && scale>1){
    const dx=x-drag.point[0],dy=y-drag.point[1]
    if(Math.hypot(dx,dy)>5)drag.moved=true
    if(drag.moved){cx=drag.cx-dx/1294/scale;cy=drag.cy-dy/971/scale;limitPan();paint();$('hover').hidden=true;return}
  }
  hit=nearest(x,y)
  $('hover').hidden=!hit
  if(hit){
    const box=$('field').getBoundingClientRect()
    $('hover').textContent='ID '+hit.id+' · '+job.tracks.get(hit.id).length+' 次观测 · '+(hit.ok?'纳入':'排除')
    $('hover').style.left=Math.max(0,Math.min(e.clientX-box.left+12,box.width-212))+'px'
    $('hover').style.top=Math.max(0,e.clientY-box.top-43)+'px'
  }
}
function nearest(x,y){
  const label=labelRects.findIndex(r=>x>=r.left&&x<=r.right&&y>=r.top&&y<=r.bottom)
  if(label>=0)return visible[label].p
  let best=null,dist=44
  for(const v of visible){
    const d=Math.hypot(v.x-x,v.y-y)
    if(d<dist){dist=d;best=v.p}
  }
  return best
}
canvas.onpointerup=e=>{
  const p=nearest(...local(e))
  if(drag&&!drag.moved&&p&&!pending){
    pause();selection=selection===p.id?null:p.id;paint();scopeUI()
  }
  drag=null;$('hover').hidden=true
}
canvas.onpointercancel=()=>{drag=null}
canvas.onpointerleave=()=>{$('hover').hidden=true}
$('minus').onclick=()=>zoom(1/1.5)
$('plus').onclick=()=>zoom(1.5)
$('zoom').onclick=()=>{resetZoom();paint()}
function spark(series,i,large=false){
 const a=series,hi=Math.max(...a,1),lo=Math.min(...a.filter(v=>v!=null)),color=hues[i],id='g'+i+(large?'l':'s')
 const width=large?620:130,height=large?170:48
 const x=f=>(width-8)*f/(a.length-1)+4,y=v=>height-5-((v??lo)-lo)/(hi-lo||1)*(height-11)
 const line=a.map((v,k)=>v==null?'':(a[k-1]==null?'M':'L')+x(k)+','+y(v)).join(' ')
 const k=frame-1
 return `<svg class="${large?'graph':'spark'}" viewBox="0 0 ${width} ${height}" preserveAspectRatio="none" width="100%" height="${height}"><defs><linearGradient id="${id}" x2="0%" y2="100%"><stop stop-color="${color}" stop-opacity=".24"/><stop offset="100%" stop-color="${color}" stop-opacity=".01"/></linearGradient></defs>
 <path d="${line}" fill="none" stroke="${color}" stroke-linejoin="round" stroke-width="2"/>
 ${large?`<path d="M${x(k)},0 V${height}" stroke="${color}" stroke-dasharray="4 4"/>`:''}
 ${a[k]==null?'':'<circle cx="'+x(k)+'" cy="'+y(a[k])+'" r="3.4" fill="'+color+'" stroke="white"/>'}</svg>`
}
const val=i=>job.series[i][frame-1]?.toFixed(i===2?2:0)??'—'

function scopeUI(){
  choose('[data-s]','s',selection===null?scope:'none')
  choose('[data-style]','style',style)
  $('len').textContent=$('length').value+' 帧'
  $('length').style.setProperty('--at',(($('length').value-2)/48*100)+'%')
  $('length').disabled=!$('trails').checked
}
function draw(){
  paint()
  scopeUI()
  const total=job.frames[frame].length,k=job.series[0][frame-1]
  $('total').textContent=total;$('kept').textContent=k;$('short').textContent=total-k
  $('values').innerHTML=titles.map((name,i)=>`<div class="metric">${name}<b>${val(i)} <small>${units[i]}</small></b></div>`).join('')
 $('seek').value=frame;$('seek').style.setProperty('--at',(frame-1)*100/(job.n-1)+'%')
 $('counter').innerHTML=`<b>${frame}</b> / ${job.n} 帧`
 $('elapsed').textContent=sec(frame-1)
 $('prev').disabled=frame===1;$('next').disabled=frame===job.n
 $('mark').classList.toggle('active',marks.has(idx+':'+frame))
 $('mark').title=marks.has(idx+':'+frame)?'取消帧标记':'标记当前帧'
 $('ticks').innerHTML=[...marks].filter(k=>k.startsWith(idx+':')).map(k=>`<i style="left:${(+k.split(':')[1]-1)*100/(job.n-1)}%"></i>`).join('')

  if(tab===3)reviewPanel()
}
function showMode(next){
  mode=next;desk.className=mode
  choose('[data-mode]','mode',mode)
  $('pair').classList.toggle('single',mode!=='pair')
  $('originalPane').hidden=mode!=='pair'
  $('modeNotice').hidden=mode==='pair'||mode==='live'
  $('modeNotice').textContent=mode==='raw'?'原始影像不含标注。切换到动态标注即可调整图层。':'正在显示算法原视频中的固定标注，包含原有的分割效果。切换到动态标注可调整显示范围。'
  return seek(frame)
}
document.querySelectorAll('[data-mode]').forEach(b=>b.onclick=()=>{pause();showMode(b.dataset.mode)})
$('reference').onclick=()=>{
  pause();compareBaked=!compareBaked
  $('reference').innerHTML=ico('ArrowLeftRight')+(compareBaked?'算法视频':'原始影像')
  seek(frame)
}
$('peak').onclick=()=>{
  const counts=job.frames.map(row=>row.length)
  frame=counts.indexOf(Math.max(...counts))
  selection=null;scope='all';mode='live';resetZoom();switchTab(0)
}
document.querySelectorAll('[data-s]').forEach(b=>b.onclick=()=>{
  scope=b.dataset.s;selection=null;resetZoom();draw()
})
document.querySelectorAll('[data-style]').forEach(b=>b.onclick=()=>{
  style=b.dataset.style;draw()
})
$('ids').onchange=$('trails').onchange=$('length').oninput=draw
$('clear').onclick=()=>{selection=null;scope='all';draw()}
$('reset').onclick=()=>{
  scope='all';style='box';selection=null;resetZoom()
  $('ids').checked=false;$('length').value='12';$('trails').checked=true
  pause();showMode('live')
}
function pause(){
  playing=false;clearTimeout(timer)
  $('play').innerHTML=ico('Play');$('play').title='播放'
}
function play(){
  if(playing)return pause()
  if(desk.hidden||pending)return
  playing=true;$('play').innerHTML=ico('Pause');$('play').title='暂停'
  let due=performance.now()+100/Number($('rate').value)
  async function tick(){
    if(!playing)return
    due+=100/Number($('rate').value)
    await seek(frame===job.n?1:frame+1)
    if(!playing)return
    if(frame===job.n&&!repeat)return pause()
    timer=setTimeout(tick,Math.max(0,due-performance.now()))
  }
  timer=setTimeout(tick,100/Number($('rate').value))
}
$('play').onclick=play
$('prev').onclick=()=>{pause();seek(frame-1)}
$('next').onclick=()=>{pause();seek(frame+1)}
$('seek').oninput=e=>{pause();seek(+e.target.value)}
$('loop').onclick=()=>{$('loop').classList.toggle('active',repeat=!repeat)}
$('full').onclick=async()=>{try{if(document.fullscreenElement)await document.exitFullscreen();else await stage.requestFullscreen()}catch{tell('当前浏览器未允许全屏。')}}
document.onfullscreenchange=()=>{$('full').innerHTML=ico(document.fullscreenElement?'Minimize':'Maximize')}
function reviewPanel(){
 $('extra').innerHTML=`<div class="panel between" style="margin-top:16px"><label>定位到第 <input type="number" style="width:80px" value="${frame}" min="1" max="${job.n}" id="jump"> 帧</label><span>${job.frames[frame].length} 条轨迹</span><button class="btn" id="tag">${marks.has(idx+':'+frame)?'取消标记':'标记这一帧'}</button></div>`
 $('jump').onchange=e=>{pause();seek(+e.target.value)}
 $('tag').onclick=()=>$('mark').click()
}
function tracksPanel(){
 $('extra').innerHTML='<div class="panel"><div class="between"><h2>细胞轨迹 · '+job.tracks.size+'</h2><input type="search" id="idfilter" placeholder="搜索轨迹编号" aria-label="搜索轨迹编号"></div><p class="muted" style="margin:6px 0 18px">点选轨迹可返回视频定位，金色标注为所选细胞。</p><div style="overflow:auto;max-height:52vh" id="table"></div></div>'
 const render=()=>{
 const rows=[...job.tracks].filter(([k])=>String(k).includes($('idfilter').value)).sort(([a],[b])=>(b===selection)-(a===selection))
 $('table').innerHTML=rows.length?`<table><thead><tr><th>轨迹编号</th><th>筛选结果</th><th>起止帧</th><th>记录数</th><th>连续帧累计路程</th><th>操作</th></tr></thead><tbody>${rows.map(([id,list])=>`<tr style="${id===selection?'background:var(--wash)':''}"><td>ID ${id}</td><td>${list[0].ok?'纳入分析':'排除短轨迹'}</td><td>${list[0].f} – ${list.at(-1).f}</td><td>${list.length}</td><td>${list.reduce((s,p)=>s+(p.d||0),0).toFixed(1)} px</td><td><button data-locate="${id}">定位轨迹 ${ico('ArrowRight')}</button></td></tr>`).join('')}</tbody></table>`:'没有匹配的轨迹。'
 }
 $('idfilter').oninput=render;render()
 $('table').onclick=e=>{const btn=e.target.closest('[data-locate]');if(!btn)return;selection=+btn.dataset.locate;resetZoom();mode='live'
 const list=job.tracks.get(selection)
 frame=list.find(p=>p.f===frame)?.f??list[Math.floor(list.length/2)].f;switchTab(0);tell('已定位 ID '+selection+' · 第 '+frame+' 帧')}
}
function chartsPanel(){
 $('extra').innerHTML='<div class="grid">'+titles.map((name,i)=>`<div class="panel"><div class="between"><h3>${name}</h3><b>${val(i)} ${units[i]}</b></div><p class="muted" style="margin:12px 0">峰值 ${Math.max(...job.series[i]).toFixed(i===2?2:0)} ${units[i]} · 点击曲线定位原帧</p>${spark(job.series[i],i,true)}<div class="between muted"><span>第 1 帧</span><span>第 ${frame} 帧</span><span>第 ${job.n} 帧</span></div></div>`).join('')+`<div class="panel"><h3>统计口径</h3><p style="line-height:2;margin-top:14px">仅统计纳入分析的 ${fmt(job.rows)} 条检测记录，涉及 ${job.kept} 条轨迹。累计轨迹数按出现过的编号去重。平均帧间位移取相邻两帧同一编号中心点之间的距离均值，单位为像素。无连续记录的帧以短横线显示。</p></div></div>`
 document.querySelectorAll('.graph').forEach(svg=>{svg.style.cursor='crosshair';svg.onclick=e=>{const r=svg.getBoundingClientRect();mode='live';scope='kept';selection=null;resetZoom();frame=1+Math.round((e.clientX-r.left)/r.width*(job.n-1));switchTab(3)}})
}

function switchTab(n){
  pause();tab=n
  tabs.forEach((b,i)=>{b.classList.toggle('active',i===n);b.setAttribute('aria-pressed',String(i===n))})
  desk.hidden=n===1||n===2
  $('extra').innerHTML=''
  if(n===1)tracksPanel()
  else if(n===2)chartsPanel()
  else return showMode(mode)
}
tabs.forEach((b,i)=>b.onclick=()=>switchTab(i))
$('mark').onclick=()=>{
 const k=idx+':'+frame
 if(marks.has(k))marks.delete(k);else marks.add(k)
 historyList();draw()
 if(!document.fullscreenElement)tell((marks.has(k)?'已标记':'已取消标记')+' · 第 '+frame+' 帧')
}
$('marks').onclick=()=>{
 collapse()
 modal('帧标记','<p>标记仅保留在本次预览中。</p>'+([...marks].map(k=>{const [i,f]=k.split(':');return `<button class="entry" data-key="${k}">${labels[i]} · ${jobs[i].model} <b>第 ${f} 帧 →</b></button>`}).join('')||'播放时按 B 即可标记当前帧。'))
 document.querySelectorAll('[data-key]').forEach(b=>b.onclick=()=>{const [i,f]=b.dataset.key.split(':').map(Number);dlg.close();switchJob(i,f,3)})
}

function quality(j){
  return {model:j.model,frames:j.n,raw_tracks:j.tracks.size,included_tracks:j.kept,
    excluded_tracks:j.tracks.size-j.kept,minimum_observations:minCount,
    raw_records:j.points.length,included_records:j.rows,excluded_records:j.points.length-j.rows}
}
function download(name,content,type='application/json'){
  const a=document.createElement('a')
  a.href=URL.createObjectURL(new Blob([content],{type}))
  a.download='HT22_'+labels[idx]+'_'+job.model+'_'+name;a.click()
  setTimeout(()=>URL.revokeObjectURL(a.href),10000)
  dlg.close();tell('已发起下载')
}
$('qc').onclick=$('report').onclick=()=>{
  const j=job,counts=[...j.tracks.values()].map(a=>a.length)
  modal('数据质量 · '+j.model,`
  <div id="reportQ">
  <p>同一轨迹在整项任务中至少观测 3 次才纳入分析。显示设置不会改变统计结果。</p>
  <div class="between"><b>轨迹保留率</b><b>${fraction(j.kept,j.tracks.size)}</b></div>
  <div class="meter"><i style="width:${fraction(j.kept,j.tracks.size)}"></i></div>
  <table><tr><th>范围</th><th>轨迹数</th><th>观测记录</th></tr>
  <tr><td>原始</td><td>${j.tracks.size}</td><td>${fmt(j.points.length)}</td></tr>
  <tr><td>纳入</td><td>${j.kept}</td><td>${fmt(j.rows)}</td></tr>
  <tr><td>排除</td><td>${j.tracks.size-j.kept}</td><td>${j.points.length-j.rows}</td></tr></table>
  <p>排除项中，仅观测 1 次的有 ${counts.filter(n=>n===1).length} 条，观测 2 次的有 ${counts.filter(n=>n===2).length} 条。保留率不代表识别准确率，轨迹编号也不能直接等同于细胞个数。</p>
  <div class="between"><button class="btn" id="downloadQ">导出质量摘要</button><button class="btn primary" id="inspect">查看短轨迹集中帧</button></div>
  </div>`)
  $('downloadQ').onclick=()=>download('质量摘要.json',JSON.stringify(quality(job),null,2))
  $('inspect').onclick=()=>{
    const counts=job.frames.map(row=>row.filter(p=>!p.ok).length)
    frame=Math.max(1,counts.indexOf(Math.max(...counts)))
    scope='short';mode='live';selection=null;resetZoom();dlg.close();switchTab(3)
  }
}
$('export').onclick=()=>{
  modal('导出轨迹数据',`<p>导出整项任务的原图坐标，单位为像素。当前缩放、帧号与图层设置不影响导出。</p>
  <label class="entry">数据范围<select id="dataScope" class="btn"><option value="kept">纳入分析 · ${job.kept} 条</option><option value="all">原始轨迹 · ${job.tracks.size} 条</option><option value="short">排除短轨迹 · ${job.tracks.size-job.kept} 条</option></select></label>
  <button class="entry" id="csv">${ico('FileSpreadsheet')}CSV 表格 ${ico('Download')}</button>
  <button class="entry" id="json">${ico('FileJson')}JSON 数据 ${ico('Download')}</button>`)
  for(const ext of ['csv','json'])$(ext).onclick=()=>{
    const range=$('dataScope').value
    const columns=['frame','track_id','center_x','center_y','width','height','observations','included','min_observations']
    const rows=job.frames.flat().filter(p=>range==='all'||p.ok===(range==='kept')).map(p=>
      [p.f,p.id,p.x,p.y,p.w,p.h,job.tracks.get(p.id).length,Number(p.ok),minCount])
    if(ext==='csv')download(range+'.csv',[columns,...rows].map(r=>r.join(',')).join('\r\n'),'text/csv')
    else download(range+'.json',JSON.stringify({quality:quality(job),range,columns,rows}))
  }
}
function samples(title,text){
  modal(title,'<p>'+text+'</p>'+jobs.map((j,k)=>`<button class="entry" data-j="${k}">${labels[k]} · ${j.model}<b>${j.n} 帧 →</b></button>`).join(''))
  document.querySelectorAll('[data-j]').forEach(b=>b.onclick=()=>{dlg.close();switchJob(+b.dataset.j);collapse()})
}
$('projects').onclick=()=>samples('科研项目 · HT22','离线样例项目 · 2 段原始影像，3 次分析。点击记录打开工作台。')
$('assets').onclick=()=>samples('资源管理','样例视频与模型名称来自历史任务。原型只提供浏览，不包含模型权重。')
$('compare').onclick=()=>modal('任务对比 · 筛选概览','<p>同一筛选规则下的原始与纳入轨迹数。</p><div style="overflow:auto"><table><tr><th>任务</th><th>原始</th><th>纳入</th><th>保留率</th></tr>'+jobs.map((j,i)=>`<tr><td>${labels[i]}<br>${j.model}</td><td>${j.tracks.size}</td><td>${j.kept}</td><td>${fraction(j.kept,j.tracks.size)}</td></tr>`).join('')+'</table></div>')
$('storage').onclick=()=>modal('存储与回收站','<p>当前使用 HTML 内嵌的两份影像和三组结果。离线原型不访问工作目录，也没有可清理的历史任务。</p>')
$('lab').onclick=()=>modal('实验室管理','<p>此处仅预览导航位置。正式版按实验室开关和账号权限显示，离线原型不连接成员或资源库。</p>')
$('open').onclick=()=>{
  samples('新建分析','离线原型可打开历史样例或预览本地视频，不运行新的模型推理。')
  $('dialogBody').insertAdjacentHTML('afterbegin','<button id="preview" class="btn primary">打开本地视频</button>')
  $('preview').onclick=()=>{dlg.close();$('file').click()}
}
$('info').onclick=()=>modal('慧眼识胞 · 第二版','<p>本机离线预览，展示 HT22 历史影像与追踪坐标。图像经缩小、转码，坐标保留原始精度。动态标注重绘外接框、中心和运动路径，分割掩膜请查看算法视频。</p><p>首帧为第 1 帧，时间轴以 10 fps 回放。帧标记、收藏和界面设置仅保留至关闭页面。</p>')
$('help').onclick=()=>{
  modal('设置与快捷键',`<label class="entry">预览实验室管理入口<input id="labSwitch" type="checkbox" ${$('lab').hidden?'':'checked'}></label><p>只影响本次预览。滚轮缩放，拖动平移，点击缩放百分比复位。点击细胞聚焦。</p>`+
    [['播放或暂停','空格'],['上一帧 / 下一帧','← / →'],['标记帧','B'],['全屏','F'],['全部编号','I'],['切换中心点与检测框','D']].map(([a,b])=>`<div class="entry">${a}<b>${b}</b></div>`).join(''))
  $('labSwitch').onchange=e=>{$('lab').hidden=!e.target.checked}
}
$('file').onchange=()=>{
 const file=$('file').files[0];if(!file)return
 const url=URL.createObjectURL(file)
 modal('本地视频预览','<p>仅在本机播放，原型不会运行分析。</p><video controls style="width:100%;max-height:55vh"></video><p id="error"></p>')
 const video=dlg.querySelector('video')
 video.onerror=()=>$('error').textContent='此浏览器无法播放该文件，请尝试 H.264 编码的 MP4 视频。'
 video.src=url;video.defaultPlaybackRate=video.playbackRate=.5
 dlg.addEventListener('close',()=>{video.pause();video.remove();URL.revokeObjectURL(url);$('file').value=''},{once:true})
}
document.addEventListener('keydown',e=>{
 if(e.ctrlKey||e.altKey||e.metaKey||dlg.open||desk.hidden||e.target.matches('input,select,textarea'))return
 if(e.code==='Space'&&e.target.matches('button:focus-visible'))return
 if(e.code==='KeyI')$('ids').click()
 if(e.code==='KeyD'){style=style==='dot'?'box':'dot';draw()}
 const key={ArrowLeft:'prev',ArrowRight:'next',Space:'play',KeyF:'full',KeyB:'mark'}[e.code]
 if(key){e.preventDefault();$(key).click()}
})
switchJob(0)
