import type { ProcessResult } from '@/stores/analysisStore'

export interface Point {
  f: number
  id: number
  x: number
  y: number
  w: number
  h: number
  included: boolean
  previous?: Point
}

export type Scope = 'all' | 'kept' | 'short'

export function inScope(p: Point, scope: Scope) {
  return scope === 'all' || p.included === (scope === 'kept')
}

// Source coordinates are never rounded, rescaled or written back to the task.
export function indexTracks(result: ProcessResult) {
  const raw = result.tracking_data
  const fromCells = raw == null
  const old = !result.metrics_version && !fromCells
  const threshold = old ? 3 : result.metrics_definition?.min_track_frames
  const tracks = new Map<number, Point[]>()
  const frames = new Map<number, Point[]>()
  const included = new Set(result.cells.map(cell => Number(cell.cell_id)))
  function add(f:number, id:number, left:number, top:number, w:number, h:number) {
    if (!Number.isSafeInteger(f) || f < 1 || f > result.total_frames ||
        !Number.isSafeInteger(id) || id < 0 || ![left,top,w,h].every(Number.isFinite) ||
        w <= 0 || h <= 0 || !Number.isFinite(left+w) || !Number.isFinite(top+h)) {
      throw Error('轨迹坐标或帧号异常')
    }
    const p:Point = {f,id,x:left+w/2,y:top+h/2,w,h,included:false}
    if (!tracks.has(id)) tracks.set(id, [])
    if (!frames.has(f)) frames.set(f, [])
    tracks.get(id)!.push(p)
    frames.get(f)!.push(p)
  }
  if (fromCells) {
    for (const cell of result.cells) {
      for (const frame of cell.frames) {
        const box = frame.bounding_box
        add(frame.frame_number, Number(cell.cell_id), box.x, box.y, box.width, box.height)
      }
    }
  } else {
    if (!Array.isArray(raw)) throw Error('没有可用的追踪序列')
    for (const r of raw) add(r.frame,r.track_id,r.bb_left,r.bb_top,r.bb_width,r.bb_height)
  }
  if ((!tracks.size && (result.cell_count || result.raw_cell_count)) ||
      (!fromCells && result.raw_cell_count != null && result.raw_cell_count !== tracks.size) ||
      (!old && [...included].some(id => !tracks.has(id)))) throw Error('缺少部分轨迹')
  let kept = 0, rows = 0, keptRows = 0, peak = 1, shortPeak = 1, maxShort = 0
  const starts:number[] = []
  for (const [id,list] of tracks) {
    list.sort((a,b) => a.f-b.f)
    // Versioned tasks use the actual saved inclusion list, even if rules change.
    const ok = old ? list.length >= 3 : included.has(id)
    if (ok) {
      kept++
      starts.push(list[0]!.f)
      keptRows += list.length
    }
    rows += list.length
    for (const [i,p] of list.entries()) {
      const prev = list[i-1]
      if (prev?.f === p.f) throw Error('同一帧存在重复轨迹')
      if (prev && p.f === prev.f+1) p.previous=prev
      p.included=ok
    }
  }
  starts.sort((a,b)=>a-b)
  for(const [f,row] of frames){
    if (row.length > (frames.get(peak)?.length ?? 0)) peak=f
    const short = row.filter(p=>!p.included).length
    if(short > maxShort){shortPeak=f;maxShort=short}
  }
  let first = result.total_frames
  for (const f of frames.keys()) first = Math.min(first, f)
  return {
    tracks,frames,kept,rows,keptRows,peak,shortPeak,threshold,fromCells,old,
    first: frames.size ? first : 1,
    stats(f:number) {
      const row=frames.get(f) ?? []
      let n=0, steps=0, sum=0, lo=0, hi=starts.length
      for(const p of row){
        if(!p.included) continue
        n++
        if(p.previous){
          steps++
          sum+=Math.hypot(p.x-p.previous.x,p.y-p.previous.y)
        }
      }
      while(lo<hi){
        const mid=Math.floor((lo+hi)/2)
        if(starts[mid]!<=f) lo=mid+1
        else hi=mid
      }
      return {total:row.length,kept:n,short:row.length-n,seen:lo,delta:steps?sum/steps:null}
    },
  }
}
