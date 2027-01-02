import { useEffect, useRef, useState } from 'react'
import { createAvatar } from '../../lib/avatar'
import {
  adjustAvatarPhoto, deleteRetainedAvatarPhoto, reconstructAvatarPhoto, resetAvatarToPhoto,
  withManualAvatarSpec, type AvatarModelSpec, type ManualAvatarPatch, type PhotoQualityReport, type ReconstructionResult,
} from '../../lib/avatarModel'
import { assessPhotoDataUrl, captureVideoFrame, readFileAsDataUrl } from '../../lib/avatarCapture'

const hexNum = (value: string | undefined, fallback: number) => {
  const parsed = Number.parseInt((value ?? '').replace('#', ''), 16)
  return Number.isFinite(parsed) ? parsed : fallback
}

function AvatarTurntable({ spec }: { spec: AvatarModelSpec }) {
  const hostRef = useRef<HTMLDivElement | null>(null)
  useEffect(() => {
    const host = hostRef.current
    if (!host) return
    let cleaned = false
    let dispose: (() => void) | null = null
    void import('three').then(THREE => {
      if (cleaned) return
      try {
        const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true })
        renderer.setPixelRatio(Math.min(2, globalThis.devicePixelRatio || 1))
        const width = Math.max(220, host.clientWidth || 260)
        const height = 360
        renderer.setSize(width, height)
        host.replaceChildren(renderer.domElement)
        renderer.domElement.setAttribute('aria-label', 'Photo-replica 3D preview')
        const scene = new THREE.Scene()
        const camera = new THREE.PerspectiveCamera(32, width / height, 0.1, 20)
        camera.position.set(0, 1.05, 2.85)
        camera.lookAt(0, 0.82, 0)
        scene.add(new THREE.HemisphereLight(0xffffff, 0x445566, 1.5))
        const sun = new THREE.DirectionalLight(0xffffff, 1.4)
        sun.position.set(1.5, 2.5, 2.5)
        scene.add(sun)
        const presence = createAvatar({
          type: 'human', primary: hexNum(spec.palette.top, 0x6c5ce7),
          secondary: hexNum(spec.palette.accent, 0xa29bfe), modelSpec: spec,
        })
        scene.add(presence.mesh)
        let raf = 0
        let last = performance.now()
        const loop = (now: number) => {
          const dt = Math.min(0.05, (now - last) / 1000)
          last = now
          presence.mesh.rotation.y += dt * 0.55
          presence.animate(dt, { speed: 0, moving: false })
          renderer.render(scene, camera)
          raf = requestAnimationFrame(loop)
        }
        raf = requestAnimationFrame(loop)
        dispose = () => {
          cancelAnimationFrame(raf)
          presence.dispose()
          renderer.dispose()
          renderer.domElement.remove()
        }
      } catch {
        host.textContent = '3D preview is unavailable in this browser — your saved avatar will still render in the Lane.'
      }
    })
    return () => {
      cleaned = true
      dispose?.()
    }
  }, [spec])
  return <div ref={hostRef} className="ory-avatar-turntable" data-testid="photo-avatar-turntable" />
}

function metricNumber(value: unknown): string {
  return typeof value === 'number' && Number.isFinite(value) ? value.toFixed(2) : '—'
}

export function PhotoAvatarFlow({
  initialSpec = null, onApply,
}: {
  initialSpec?: AvatarModelSpec | null
  onApply: (spec: AvatarModelSpec) => void
}) {
  const [phase, setPhase] = useState<'capture' | 'consent' | 'result'>('capture')
  const [photo, setPhoto] = useState<string | null>(null)
  const [report, setReport] = useState<PhotoQualityReport | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [consent, setConsent] = useState(false)
  const [keepRaw, setKeepRaw] = useState(false)
  const [result, setResult] = useState<ReconstructionResult | null>(null)
  const [activeSpec, setActiveSpec] = useState<AvatarModelSpec | null>(initialSpec)
  const [dirty, setDirty] = useState(false)
  const [cameraOn, setCameraOn] = useState(false)
  const [cameraError, setCameraError] = useState('')
  const videoRef = useRef<HTMLVideoElement | null>(null)
  const streamRef = useRef<MediaStream | null>(null)

  useEffect(() => () => {
    streamRef.current?.getTracks().forEach(track => track.stop())
  }, [])

  const analyse = async (dataUrl: string) => {
    setBusy(true)
    setError('')
    setResult(null)
    try {
      const quality = await assessPhotoDataUrl(dataUrl)
      if (!quality.ok) {
        setPhoto(null)
        setReport(quality)
        setPhase('capture')
        setError(quality.issues.map(issue => issue.message).join(' '))
        return
      }
      setPhoto(dataUrl)
      setReport(quality)
      setPhase('consent')
    } catch (err) {
      setPhoto(null)
      setError(err instanceof Error ? err.message : 'That photo could not be read.')
    } finally {
      setBusy(false)
    }
  }

  const onFile = async (file: File | undefined) => {
    if (!file) return
    try {
      await analyse(await readFileAsDataUrl(file))
    } catch (err) {
      setError(err instanceof Error ? err.message : 'That photo could not be read.')
    }
  }

  const startCamera = async () => {
    setCameraError('')
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: 'environment', width: { ideal: 720 }, height: { ideal: 1280 } },
        audio: false,
      })
      streamRef.current = stream
      if (videoRef.current) {
        videoRef.current.srcObject = stream
        await videoRef.current.play().catch(() => undefined)
      }
      setCameraOn(true)
    } catch {
      setCameraError('Camera access was not granted. Upload a full-body photo instead.')
    }
  }

  const stopCamera = () => {
    streamRef.current?.getTracks().forEach(track => track.stop())
    streamRef.current = null
    setCameraOn(false)
  }

  const snap = async () => {
    if (!videoRef.current) return
    const frame = captureVideoFrame(videoRef.current)
    if (!frame) {
      setCameraError('The camera is not ready yet. Try again in a moment.')
      return
    }
    stopCamera()
    await analyse(frame)
  }

  const build = async () => {
    if (!photo || consent !== true) return
    setBusy(true)
    setError('')
    try {
      const outcome = await reconstructAvatarPhoto(photo, true, keepRaw, '')
      if (!outcome.model_spec || outcome.available === false) {
        setError(outcome.message ?? 'Avatar reconstruction is unavailable right now. Your starter avatar can still be used.')
        return
      }
      setResult(outcome)
      setActiveSpec(outcome.model_spec)
      setDirty(false)
      setPhase('result')
      onApply(outcome.model_spec)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Avatar reconstruction failed. Your photo was not saved.')
    } finally {
      setBusy(false)
    }
  }

  const patchSpec = (patch: ManualAvatarPatch) => {
    if (!activeSpec) return
    setActiveSpec(withManualAvatarSpec(activeSpec, patch))
    setDirty(true)
  }

  const saveFineTune = async () => {
    if (!activeSpec) return
    setBusy(true)
    setError('')
    try {
      const saved = await adjustAvatarPhoto(activeSpec)
      const next = saved ?? activeSpec
      setActiveSpec(next)
      setDirty(false)
      onApply(next)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not save the fine-tuning.')
    } finally {
      setBusy(false)
    }
  }

  const resetPhoto = async () => {
    setBusy(true)
    setError('')
    try {
      const restored = await resetAvatarToPhoto()
      if (restored) {
        setActiveSpec(restored)
        setDirty(false)
        onApply(restored)
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not reset to the photo replica.')
    } finally {
      setBusy(false)
    }
  }

  const retake = () => {
    stopCamera()
    setPhoto(null); setReport(null); setResult(null); setConsent(false); setError('')
    setPhase('capture')
  }

  const fidelity = (result?.fidelity ?? activeSpec?.fidelity) as Record<string, any> | undefined
  const estimated: string[] = (result?.estimated_regions ?? activeSpec?.estimated_regions ?? []) as string[]
  const warnings: string[] = Array.isArray(fidelity?.warnings)
    ? (fidelity!.warnings as unknown[]).filter((w): w is string => typeof w === 'string') : []

  return (
    <section className="ory-photo-flow" aria-label="Photo-replica avatar" style={{ marginBottom: 18 }}>
      <p className="ory-eyebrow">Photo-replica avatar</p>
      <h3>Build your avatar from your photo</h3>
      <p className="ory-note">
        Upload or capture one clear full-body photo of yourself. ORVYNE fits proportions, palette, face and hair
        on CPU and builds a rigged 3D avatar. Back and sides are estimated — they are never invented as observed data.
      </p>

      {phase === 'capture' && (
        <div className="ory-photo-capture">
          <div className="ory-row" style={{ gap: 10, flexWrap: 'wrap' }}>
            <label className="ory-btn ory-btn--ghost">
              Choose a full-body photo
              <input
                type="file" accept="image/png,image/jpeg,image/webp" aria-label="Photo-replica avatar photo"
                style={{ position: 'absolute', width: 1, height: 1, opacity: 0 }}
                onChange={event => void onFile(event.target.files?.[0])}
              />
            </label>
            {!cameraOn
              ? <button type="button" className="ory-btn ory-btn--ghost" onClick={() => void startCamera()}>Use camera</button>
              : <button type="button" className="ory-btn ory-btn--ghost" onClick={stopCamera}>Close camera</button>}
          </div>
          {cameraOn && (
            <div style={{ position: 'relative', maxWidth: 300, marginTop: 10 }}>
              <video ref={videoRef} playsInline muted style={{ width: '100%', borderRadius: 12 }} />
              <div aria-hidden style={{
                position: 'absolute', inset: '6% 28% 6% 28%', border: '2px dashed rgba(255,255,255,0.65)',
                borderRadius: '45% 45% 30% 30%', pointerEvents: 'none',
              }} />
              <p className="ory-note">Fit your whole body inside the outline, head to feet.</p>
              <button type="button" className="ory-btn ory-btn--primary" onClick={() => void snap()}>Capture photo</button>
            </div>
          )}
          {cameraError && <p className="ory-error" role="alert">{cameraError}</p>}
          {report && report.issues.length > 0 && (
            <ul className="ory-note" role="alert">
              {report.issues.map(issue => <li key={issue.code}>{issue.message}</li>)}
            </ul>
          )}
          <p className="ory-note">
            Prefer a starter avatar? Use the manual controls and Enter ORVYNE below — that is a starter avatar, not a replica of you.
          </p>
        </div>
      )}

      {phase === 'consent' && photo && (
        <div className="ory-photo-consent" style={{ display: 'grid', gap: 10 }}>
          <img src={photo} alt="Your selected full-body photo" style={{ maxWidth: 180, maxHeight: 300, objectFit: 'contain', borderRadius: 10 }} />
          <label className="ory-settings-row" style={{ alignItems: 'flex-start' }}>
            <input type="checkbox" checked={consent} onChange={event => setConsent(event.target.checked)} />
            <span>I confirm this is a photo of me and I consent to ORVYNE processing it to build my avatar.</span>
          </label>
          <label className="ory-settings-row" style={{ alignItems: 'flex-start' }}>
            <input type="checkbox" checked={keepRaw} onChange={event => setKeepRaw(event.target.checked)} />
            <span>Also keep my source photo on my account (off by default — the raw photo is deleted after building).</span>
          </label>
          <div className="ory-row">
            <button type="button" className="ory-btn ory-btn--ghost" onClick={retake}>Choose another photo</button>
            <button type="button" className="ory-btn ory-btn--primary" disabled={!consent || busy} onClick={() => void build()}>
              {busy ? 'Building your avatar…' : 'Build my avatar'}
            </button>
          </div>
        </div>
      )}

      {phase === 'result' && activeSpec && (
        <div className="ory-photo-result">
          <div className="ory-photo-compare" style={{ display: 'flex', gap: 14, flexWrap: 'wrap', alignItems: 'flex-start' }}>
            <figure style={{ margin: 0 }}>
              <img src={photo ?? ''} alt="Your uploaded photo" style={{ maxWidth: 200, maxHeight: 360, borderRadius: 10, objectFit: 'contain' }} />
              <figcaption className="ory-note">Your photo</figcaption>
            </figure>
            <figure style={{ margin: 0 }}>
              <AvatarTurntable spec={activeSpec} />
              <figcaption className="ory-note">Photo-replica preview · turning</figcaption>
            </figure>
          </div>
          <div className="ory-note" data-testid="photo-fidelity-summary">
            <strong>Fidelity:</strong> silhouette {metricNumber(fidelity?.silhouette_iou)},
            {' '}proportions error {metricNumber(fidelity?.proportion_error)},
            {' '}skin ΔE {metricNumber(fidelity?.color_delta_e?.skin)},
            {' '}hair ΔE {metricNumber(fidelity?.color_delta_e?.hair)},
            {' '}outfit ΔE {metricNumber(fidelity?.color_delta_e?.outfit_max)}.
            {' '}Face-embedding likeness: {String(fidelity?.face_likeness?.status ?? 'NOT TESTED')}.
          </div>
          {estimated.length > 0 && (
            <p className="ory-note" role="note">Back and sides are estimated from your photo: {estimated.join(', ')}.</p>
          )}
          {warnings.map(warning => <p key={warning} className="ory-error" role="alert">{warning}</p>)}
          <fieldset>
            <legend>Fine-tune (keeps your photo replica base)</legend>
            <label className="ory-settings-row"><span>Height · {activeSpec.body.height_m.toFixed(2)} m</span>
              <input type="range" min={1.4} max={2.1} step={0.01} value={activeSpec.body.height_m} aria-label="Fine-tune height"
                onChange={event => patchSpec({ height_m: Number(event.target.value) })} /></label>
            <label className="ory-settings-row"><span>Build · {activeSpec.body.build.toFixed(2)}</span>
              <input type="range" min={0.8} max={1.25} step={0.01} value={activeSpec.body.build} aria-label="Fine-tune build"
                onChange={event => patchSpec({ build: Number(event.target.value) })} /></label>
            <label className="ory-settings-row"><span>Shoulders · {activeSpec.body.shoulder_width.toFixed(2)}</span>
              <input type="range" min={0.8} max={1.25} step={0.01} value={activeSpec.body.shoulder_width} aria-label="Fine-tune shoulders"
                onChange={event => patchSpec({ shoulderWidth: Number(event.target.value) })} /></label>
            <label className="ory-settings-row"><span>Head · {activeSpec.body.head_scale.toFixed(2)}</span>
              <input type="range" min={0.85} max={1.2} step={0.01} value={activeSpec.body.head_scale} aria-label="Fine-tune head size"
                onChange={event => patchSpec({ headScale: Number(event.target.value) })} /></label>
            <label className="ory-settings-row"><span>Legs · {activeSpec.body.leg_length.toFixed(2)}</span>
              <input type="range" min={0.85} max={1.2} step={0.01} value={activeSpec.body.leg_length} aria-label="Fine-tune leg length"
                onChange={event => patchSpec({ legLength: Number(event.target.value) })} /></label>
            <label className="ory-settings-row"><span>Top colour</span>
              <input type="color" value={activeSpec.palette.top} aria-label="Fine-tune top colour"
                onChange={event => patchSpec({ top: event.target.value })} /></label>
            <label className="ory-settings-row"><span>Skin tone</span>
              <input type="color" value={activeSpec.palette.skin} aria-label="Fine-tune skin tone"
                onChange={event => patchSpec({ skin: event.target.value })} /></label>
          </fieldset>
          {error && <p className="ory-error" role="alert">{error}</p>}
          <div className="ory-row" style={{ flexWrap: 'wrap', gap: 8 }}>
            <button type="button" className="ory-btn ory-btn--ghost" onClick={retake}>Retake photo</button>
            <button type="button" className="ory-btn ory-btn--ghost" disabled={busy} onClick={() => void resetPhoto()}>Reset to photo</button>
            {result?.raw_photo_retained && (
              <button type="button" className="ory-btn ory-btn--ghost" onClick={() => void deleteRetainedAvatarPhoto()}>Delete my source photo</button>
            )}
            <button type="button" className="ory-btn ory-btn--primary" disabled={busy} onClick={() => void saveFineTune()}>
              {dirty ? 'Save fine-tune & use this avatar' : 'Use this avatar'}
            </button>
          </div>
        </div>
      )}

      {error && phase !== 'result' && <p className="ory-error" role="alert">{error}</p>}
    </section>
  )
}
