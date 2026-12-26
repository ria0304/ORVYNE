import type { PhotoQualityIssue, PhotoQualityReport } from './avatarModel'

export const MIN_PHOTO_WIDTH = 256
export const MIN_PHOTO_HEIGHT = 480
export const MIN_PORTRAIT_RATIO = 1.15
export const MIN_BRIGHTNESS = 35
export const MAX_BRIGHTNESS = 235
export const MIN_BLUR_VARIANCE = 30

export interface PhotoMetrics {
  width: number
  height: number
  brightness: number
  blurVariance: number
}

/** Pure checks shared with the gateway quality gate (same thresholds, same messages). */
export function assessPhotoMetrics(metrics: PhotoMetrics): PhotoQualityReport {
  const issues: PhotoQualityIssue[] = []
  if (!Number.isFinite(metrics.width) || !Number.isFinite(metrics.height) || metrics.width <= 0 || metrics.height <= 0) {
    issues.push({ code: 'unreadable', message: 'That image could not be read. Try another photo.' })
    return { ok: false, issues }
  }
  if (metrics.width < MIN_PHOTO_WIDTH || metrics.height < MIN_PHOTO_HEIGHT) {
    issues.push({ code: 'too_small', message: `Photo is too small (${metrics.width}×${metrics.height}). Use at least ${MIN_PHOTO_WIDTH}×${MIN_PHOTO_HEIGHT} — a full-length portrait is best.` })
  }
  if (metrics.height / Math.max(1, metrics.width) < MIN_PORTRAIT_RATIO) {
    issues.push({ code: 'not_portrait', message: 'Use a portrait full-body photo with the whole person visible head to feet.' })
  }
  if (metrics.brightness < MIN_BRIGHTNESS) {
    issues.push({ code: 'too_dark', message: 'The photo is too dark. Stand in even light and retake.' })
  }
  if (metrics.brightness > MAX_BRIGHTNESS) {
    issues.push({ code: 'too_bright', message: 'The photo is overexposed. Reduce backlight or bright light and retake.' })
  }
  if (metrics.blurVariance < MIN_BLUR_VARIANCE) {
    issues.push({ code: 'blurry', message: 'The photo is too blurry. Hold the camera steady, focus and retake.' })
  }
  return { ok: issues.length === 0, issues, metrics: { ...metrics } }
}

/** Brightness and Laplacian variance on RGBA bytes (no DOM), usable in tests. */
export function metricsFromRgba(data: Uint8ClampedArray, width: number, height: number): PhotoMetrics {
  const gray = new Float32Array(width * height)
  let sum = 0
  for (let i = 0, p = 0; i < data.length; i += 4, p += 1) {
    const value = 0.299 * data[i] + 0.587 * data[i + 1] + 0.114 * data[i + 2]
    gray[p] = value
    sum += value
  }
  const brightness = gray.length ? sum / gray.length : 0
  let lapSum = 0
  let lapSq = 0
  let count = 0
  for (let y = 1; y < height - 1; y += 1) {
    for (let x = 1; x < width - 1; x += 1) {
      const p = y * width + x
      const lap = 4 * gray[p] - gray[p - 1] - gray[p + 1] - gray[p - width] - gray[p + width]
      lapSum += lap
      lapSq += lap * lap
      count += 1
    }
  }
  const meanLap = count ? lapSum / count : 0
  const blurVariance = count ? lapSq / count - meanLap * meanLap : 0
  return { width, height, brightness, blurVariance }
}

export function readFileAsDataUrl(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => resolve(String(reader.result ?? ''))
    reader.onerror = () => reject(new Error('That photo could not be read.'))
    reader.readAsDataURL(file)
  })
}

function loadImage(dataUrl: string): Promise<HTMLImageElement> {
  return new Promise((resolve, reject) => {
    const img = new Image()
    img.onload = () => resolve(img)
    img.onerror = () => reject(new Error('That image could not be decoded.'))
    img.src = dataUrl
  })
}

/** Measure a data URL in the browser and apply the client-side quality gate. */
export async function assessPhotoDataUrl(dataUrl: string, maxSide = 1024): Promise<PhotoQualityReport> {
  const img = await loadImage(dataUrl)
  const scale = Math.min(1, maxSide / Math.max(img.naturalWidth || img.width, img.naturalHeight || img.height))
  const width = Math.max(1, Math.round((img.naturalWidth || img.width) * scale))
  const height = Math.max(1, Math.round((img.naturalHeight || img.height) * scale))
  const canvas = document.createElement('canvas')
  canvas.width = width
  canvas.height = height
  const ctx = canvas.getContext('2d', { willReadFrequently: true })
  if (!ctx) throw new Error('Image analysis is unavailable in this browser.')
  ctx.drawImage(img, 0, 0, width, height)
  const pixels = ctx.getImageData(0, 0, width, height).data
  // report the original dimensions even when analysed at lower resolution
  const metrics = metricsFromRgba(pixels, width, height)
  metrics.width = img.naturalWidth || img.width
  metrics.height = img.naturalHeight || img.height
  return assessPhotoMetrics(metrics)
}

/** Capture a still frame from an active camera stream preview. */
export function captureVideoFrame(video: HTMLVideoElement): string | null {
  if (!video.videoWidth || !video.videoHeight) return null
  const canvas = document.createElement('canvas')
  canvas.width = video.videoWidth
  canvas.height = video.videoHeight
  const ctx = canvas.getContext('2d')
  if (!ctx) return null
  ctx.drawImage(video, 0, 0, canvas.width, canvas.height)
  return canvas.toDataURL('image/jpeg', 0.92)
}
