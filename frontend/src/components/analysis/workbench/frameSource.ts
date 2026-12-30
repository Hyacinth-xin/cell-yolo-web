export type Source = 'original' | 'annotated'
type Entry = { controller: AbortController; ready: Promise<HTMLImageElement | null> }

async function decode(blob: Blob, signal: AbortSignal) {
  const url = URL.createObjectURL(blob)
  try {
    const image = new Image()
    image.src = url
    await image.decode()
    return signal.aborted ? null : image
  } finally {
    URL.revokeObjectURL(url)
  }
}

// Compact jobs can return up to four consecutive PNGs from a single video seek.
// Validate the complete byte layout before associating an image with a frame.
export function splitFrames(blob: Blob, header: string | null) {
  if (!header) return [blob]
  const sizes = header.split(',').map(Number)
  if (sizes.length > 4 || sizes.some(n => !Number.isSafeInteger(n) || n < 1) ||
      sizes.reduce((sum,n) => sum+n, 0) !== blob.size) throw Error('预读数据不完整')
  let offset = 0
  return sizes.map(size => {
    const start = offset
    offset += size
    return blob.slice(start, offset, 'image/png')
  })
}

// One viewer, one task. Keep a small decoded window, with at most two
// compressed runs per source. No persistent cache or server-side video handles.
export function frameSource(task: string, total: number) {
  const entries = new Map<string, Entry>()
  const pending = new Map<Source, {start:number; controller:AbortController; ready:Promise<void>}>()
  const compressed = new Map<string, Blob>()
  let generation = 0
  let compact = false

  async function load(n:number, source:Source, signal:AbortSignal, prefetch=false) {
    const url = '/api/frame/' + encodeURIComponent(task) + '/' + (n-1) + '/?source=' + source
    const response = await fetch(url + (prefetch ? '&prefetch=1' : ''), {signal, cache:'no-store'})
    // Old servers may ignore the source and send a rendered image for an original.
    if (!response.ok || response.headers.get('X-CellTrack-Source') !== source) return []
    const blob = await response.blob()
    if (signal.aborted) return []
    compact = response.headers.get('X-CellTrack-Compact') === '1'
    return prefetch ? splitFrames(blob, response.headers.get('X-CellTrack-Png-Lengths')) : [blob]
  }

  function ahead(n:number, source:Source) {
    if (pending.has(source)) return
    let start = n+1
    while (compressed.has(source+start)) start++
    if (start > total || start > n+4) return
    const controller = new AbortController()
    const ready = load(start,source,controller.signal,true).then(parts => {
      if (!controller.signal.aborted) parts.forEach((part,i) => compressed.set(source+(start+i),part))
    }).catch(() => {}).finally(() => {
      if (pending.get(source)?.controller === controller) pending.delete(source)
    })
    pending.set(source,{start,controller,ready})
  }

  async function read(n:number, source:Source, signal:AbortSignal) {
    const batch = pending.get(source)
    if (batch && n >= batch.start && n < batch.start+4) await batch.ready
    if (signal.aborted) return null
    // A shortened batch, failed prefetch or jump falls back to the exact requested frame.
    const part = compressed.get(source+n) ?? (await load(n,source,signal))[0]
    return part && !signal.aborted ? decode(part,signal) : null
  }

  function request(n:number, source:Source) {
    const key = source + n
    let item = entries.get(key)
    if (!item) {
      const controller = new AbortController()
      const ready = read(n,source,controller.signal).catch(()=>null)
      item = {controller,ready}
      entries.set(key,item)
      void ready.then(image=>{
        if(!image && entries.get(key)?.controller===controller) entries.delete(key)
      })
    }
    return item.ready
  }

  function clear() {
    generation++
    entries.forEach(e=>e.controller.abort())
    pending.forEach(e=>e.controller.abort())
    pending.clear()
    entries.clear()
    compressed.clear()
  }

  async function get(n:number, sources:Source[]) {
    const id = ++generation
    const distinct = [...new Set(sources)]
    const keep = new Set(distinct.flatMap(s=>[s+(n-1),s+n,s+(n+1),s+(n+2)]))
    for (const [key,item] of entries) {
      if (keep.has(key)) continue
      item.controller.abort()
      entries.delete(key)
    }
    for (const [source,item] of pending) {
      if (distinct.includes(source) && n >= item.start-4 && n < item.start+4) continue
      item.controller.abort()
      pending.delete(source)
    }
    for (const s of distinct) for (let i=3;i<=7;i++) keep.add(s+(n+i))
    for (const key of compressed.keys()) if (!keep.has(key)) compressed.delete(key)
    const images = await Promise.all(sources.map(s=>request(n,s)))
    if (id !== generation) return
    if (images.some(i=>!i)) return null
    const pixels = [...new Set(images)].reduce((sum,img)=>sum+img!.naturalWidth*img!.naturalHeight,0)
    for (const s of distinct) {
      if (compact) ahead(n,s)
      if (n < total) void request(n+1,s)
      if (!compact && pixels <= 6000000 && n+2 <= total) void request(n+2,s)
    }
    return images as HTMLImageElement[]
  }
  return {get,clear}
}
