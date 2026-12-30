import type { Point, Scope } from './tracks'
import { inScope } from './tracks'

export interface View {
  scale:number; cx:number; cy:number
  scope:Scope; selected:number|null
  dots:boolean; trails:boolean; ids:boolean; length:number
}
export interface Target {
  p:Point; x:number; y:number; label?:{x:number; y:number; w:number}
}

export function position(canvas: HTMLCanvasElement, event: MouseEvent) {
  const r=canvas.getBoundingClientRect()
  const s=Math.min(r.width/canvas.width,r.height/canvas.height)
  return {x:(event.clientX-r.left-r.width/2)/s+canvas.width/2,
          y:(event.clientY-r.top-r.height/2)/s+canvas.height/2}
}

export function nearest(points:Target[],x:number,y:number) {
  let best:Point | undefined, dist=38
  for(const t of points){
    const a=t.label
    if(a && x>=a.x && x<=a.x+a.w && y>=a.y && y<=a.y+24)return t.p
    const d=Math.hypot(t.x-x,t.y-y)
    if(d<dist){dist=d;best=t.p}
  }
  return best
}

function color(p:Point,focus:boolean){
  return focus?'#fff177':p.included?'#19ffe0':'#ffb229'
}

function labelLayer(ctx:CanvasRenderingContext2D,points:Target[],view:View,sy:number){
  ctx.font='bold 19px Segoe UI, Arial'
  const {width,height}=ctx.canvas
  for(const t of points){
    const {p,x,y}=t
    const w=ctx.measureText(String(p.id)).width+10
    const gap=view.dots?11:Math.min(56,p.h*sy/2)
    // Try the sides of the box before displacing a label. Never drop an ID.
    let u=0,v=0
    search: for(let d=0;d<=420;d+=27){
      for(const dy of [-gap-24-d,gap+d,-12-d,-12+d]){
        for(const dx of [0,-w*.65,w*.65,-w-d,w+d]){
          u=Math.min(width-w,Math.max(0,x-w/2+dx))
          v=Math.max(0,Math.min(height-24,y+dy))
          if(!points.some(c=>{
            const a=c.label
            return (a && u<a.x+a.w+3 && u+w>a.x-3 && v<a.y+27 && v+27>a.y)
              || (c.x>u-6 && c.x<u+w+6 && c.y>v-6 && c.y<v+30)
          })) break search
        }
      }
    }
    t.label={x:u,y:v,w}
    const tx=Math.max(u,Math.min(u+w,x)),ty=Math.max(v,Math.min(v+24,y))
    if(Math.abs(x-tx)>1||Math.abs(ty-y)>gap+2){
      ctx.beginPath();ctx.moveTo(x,y);ctx.lineTo(tx,ty)
      ctx.lineWidth=3;ctx.strokeStyle='#132837aa';ctx.stroke()
      ctx.lineWidth=1.3;ctx.strokeStyle=color(p,view.selected!==null);ctx.stroke()
    }
  }
  for(const {label,p} of points){
    if(!label) continue
    ctx.fillStyle='#0a1d30e0';ctx.fillRect(label.x,label.y,label.w,24)
    ctx.fillStyle=color(p,view.selected!==null)
    ctx.fillText(String(p.id),label.x+5,label.y+19)
  }
}

export function draw(canvas:HTMLCanvasElement,image:HTMLImageElement,view:View,row?:Point[]){
  const w=image.naturalWidth,h=image.naturalHeight
  const ratio=1500/Math.max(w,h)
  const width=Math.round(w*ratio),height=Math.round(h*ratio)
  if(canvas.width!==width) canvas.width=width
  if(canvas.height!==height) canvas.height=height
  const ctx=canvas.getContext('2d')!
  const {scale,cx,cy,selected}=view
  ctx.drawImage(image,w*(cx-.5/scale),h*(cy-.5/scale),w/scale,h/scale,0,0,width,height)
  const sx=width*scale/w, sy=height*scale/h
  const px=(p:Point)=>(p.x-cx*w)*sx+width/2
  const py=(p:Point)=>(p.y-cy*h)*sy+height/2
  const hits:Target[]=[]
  let count=0
  for(const p of row??[]){
    if(selected!==null?p.id!==selected:!inScope(p,view.scope)) continue
    count++
    const x=px(p),y=py(p),bw=p.w*sx,bh=p.h*sy
    if(x>=0&&x<=width&&y>=0&&y<=height)hits.push({x,y,p})
    ctx.save()
    const ink=color(p,selected!==null)
    const line=()=>{
      ctx.strokeStyle='#012231b0';ctx.lineWidth=4.4;ctx.stroke()
      ctx.strokeStyle=ink;ctx.lineWidth=2.2;ctx.stroke()
    }
    if(view.trails){
      ctx.beginPath();ctx.moveTo(x,y)
      let prev=p.previous
      while(prev && p.f-prev.f<view.length){
        ctx.lineTo(px(prev),py(prev));prev=prev.previous
      }
      line()
    }
    if(!view.dots){
      ctx.beginPath()
      if(!p.included){
        ctx.setLineDash([7,5])
        ctx.rect(x-bw/2,y-bh/2,bw,bh)
      }else{
        const len=Math.min(bw*.28,bh*.28,18)
        for(const a of [-1,1])for(const b of [-1,1]){
          const u=x+a*bw/2,v=y+b*bh/2
          ctx.moveTo(u-a*len,v);ctx.lineTo(u,v);ctx.lineTo(u,v-b*len)
        }
      }
      line()
      ctx.setLineDash([])
    }
    ctx.beginPath()
    const r=view.dots?6:3.5
    if(p.included)ctx.arc(x,y,r,0,Math.PI*2)
    else{
      ctx.moveTo(x,y-r);ctx.lineTo(x+r,y);ctx.lineTo(x,y+r);ctx.lineTo(x-r,y);ctx.closePath()
    }
    ctx.fillStyle=ink;ctx.fill();ctx.strokeStyle='#003132';ctx.lineWidth=1.8;ctx.stroke()
    ctx.restore()
  }
  if(view.ids||selected!==null) labelLayer(ctx,hits,view,sy)
  return {hits,count}
}
