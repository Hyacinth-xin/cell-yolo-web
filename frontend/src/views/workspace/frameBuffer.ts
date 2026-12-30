// Each open review owns a sliding window. Keep the decoded image on screen
// until its replacement is ready, even when a seek skips many frames.
export function frameBuffer(taskId: string, display: (image: HTMLImageElement, frame: number) => void,
                            failed: () => void) {
  const pending = new Map<number, { image: HTMLImageElement; ready: Promise<boolean> }>()
  let request = 0

  function load(frame: number) {
    const cached = pending.get(frame)
    if (cached) return cached
    const image = new Image()
    image.alt = `第 ${frame} 帧`
    image.src = `/api/frame/${taskId}/${frame - 1}/`
    const ready = image.decode().then(() => true, () => {
      if (pending.get(frame)?.image === image) pending.delete(frame)
      return false
    })
    const entry = { image, ready }
    pending.set(frame, entry)
    return entry
  }

  function trim(center?: number) {
    for (const [frame, { image }] of pending) {
      if (center !== undefined && Math.abs(frame - center) <= 1) continue
      pending.delete(frame)
      if (!image.complete) image.removeAttribute('src')
    }
  }

  return {
    async seek(frame: number) {
      const id = ++request
      if (!Number.isSafeInteger(frame) || frame < 1) {
        trim()
        failed()
        return
      }
      trim(frame)
      const { image, ready } = load(frame)
      const ok = await ready
      if (id !== request) return
      if (!ok) {
        trim()
        failed()
        return
      }
      display(image, frame)
      if (frame > 1) load(frame - 1)
      load(frame + 1)
    },
    clear() {
      ++request
      trim()
    },
  }
}
