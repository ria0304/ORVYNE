import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { AuthProvider, useAuth } from '../lib/auth'
import { ApiError } from '../lib/api'
import { playChime } from '../lib/audio'
import type { AvatarOutfitItem } from '../lib/avatarOutfit'
import type { AvatarProps } from './avatar/types'
import { WorldCanvas, type LaneTimeInfo, type NearTarget, type NpcNear } from './world/WorldCanvas'
import { SideBar } from './ui/SideBar'
import { Hud } from './ui/Hud'
import { Drawers } from './ui/Drawers'
import { TitleScreen, AvatarScreen } from './screens/Screens'
import {
  acceptMission, loadAvatar, loadGameState, loadOutfit, profileToAvatar, saveAvatar, saveOutfit, submitLook,
} from './net/gameApi'
import { objectiveFor, metersBetween, STARTER_LOOKS } from './state/mission'
import type { DrawerId, GameState, Look, LookItem, RewardResult, Screen } from './state/types'

const STUDIO = { x: 0, z: -22 }
const hex = (value: number) => `#${value.toString(16).padStart(6, '0')}`
const DEFAULT_AVATAR: AvatarProps = { type: 'human', primary: 0x6c5ce7, secondary: 0xa29bfe }

function outfitToLook(items: AvatarOutfitItem[]): Look | null {
  if (!items.length) return null
  return {
    id: 'worn',
    name: 'Saved look',
    note: 'The look your avatar is wearing.',
    items: items.flatMap(item => {
      const slot = item.slot
      if (!slot) return []
      return [{
        slot,
        category: item.category || slot,
        item_id: item.item_id,
        name: item.name || slot,
        color: item.color || '#C68B59',
      }]
    }),
  }
}

function LoginPanel() {
  const { login, register } = useAuth()
  const [mode, setMode] = useState<'login' | 'register'>('login')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [fullName, setFullName] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const submit = async () => {
    setBusy(true)
    setError('')
    try {
      if (mode === 'login') await login(email, password)
      else await register(email, password, fullName || email.split('@')[0])
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Could not sign in.')
    } finally {
      setBusy(false)
    }
  }
  return (
    <main className="ory-login">
      <div className="ory-login-card">
        <p className="ory-eyebrow">One login · one avatar · one world</p>
        <h1>ORVYNE</h1>
        <p>{mode === 'login' ? 'Return to your Lane.' : 'Create one ORVYNE account and keep everything in the world.'}</p>
        <label><span>Email</span><input type="email" value={email} onChange={e => setEmail(e.target.value)} autoComplete="email" /></label>
        {mode === 'register' && <label><span>Name</span><input value={fullName} onChange={e => setFullName(e.target.value)} autoComplete="name" /></label>}
        <label><span>Password</span><input type="password" value={password} onChange={e => setPassword(e.target.value)} autoComplete={mode === 'login' ? 'current-password' : 'new-password'} /></label>
        {error && <p className="ory-error" role="alert">{error}</p>}
        <button type="button" className="ory-btn ory-btn--primary" disabled={busy || !email || !password} onClick={() => void submit()}>
          {busy ? 'Connecting…' : mode === 'login' ? 'Sign in' : 'Create account'}
        </button>
        <button type="button" className="ory-btn ory-btn--ghost" onClick={() => { setMode(mode === 'login' ? 'register' : 'login'); setError('') }}>
          {mode === 'login' ? 'Create an account' : 'I already have an account'}
        </button>
        <p className="ory-note">No service logins, no embedded service frontends. ORVYNE talks to its gateway only.</p>
      </div>
    </main>
  )
}

function Gate() {
  const { user, checking, restoreError, retryRestore, logout } = useAuth()
  if (checking) return <main className="ory-boot"><p className="ory-eyebrow">Entering ORVYNE…</p></main>
  if (restoreError) {
    return (
      <main className="ory-boot">
        <div className="ory-login-card">
          <p className="ory-error" role="alert">{restoreError}</p>
          <div className="ory-row">
            <button type="button" className="ory-btn" onClick={retryRestore}>Retry</button>
            <button type="button" className="ory-btn ory-btn--ghost" onClick={() => void logout()}>Use another account</button>
          </div>
        </div>
      </main>
    )
  }
  return user ? <GameShell onLogout={() => void logout()} /> : <LoginPanel />
}

function GameShell({ onLogout }: { onLogout: () => void }) {
  const [screen, setScreen] = useState<Screen>('title')
  const [drawer, setDrawer] = useState<DrawerId>(null)
  const [state, setState] = useState<GameState | null>(null)
  const [avatar, setAvatar] = useState<AvatarProps>(DEFAULT_AVATAR)
  const [avatarName, setAvatarName] = useState('')
  const [savedAvatar, setSavedAvatar] = useState(false)
  const [look, setLook] = useState<Look | null>(null)
  const [draftLook, setDraftLook] = useState<Look | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [result, setResult] = useState<{ rating: GameState['missions'][number]['score']; rewards: RewardResult } | null>(null)
  const [near, setNear] = useState<NearTarget>(null)
  const [previewLook, setPreviewLook] = useState<Look | null>(null)
  const [seatPrompt, setSeatPrompt] = useState<string | null>(null)
  const [seatToggle, setSeatToggle] = useState(0)
  const [carToggle, setCarToggle] = useState(0)
  const [npcNear, setNpcNear] = useState<NpcNear | null>(null)
  const [laneTime, setLaneTime] = useState<LaneTimeInfo | null>(null)
  const [soundOn, setSoundOn] = useState<boolean>(() => {
    try {
      return globalThis.localStorage?.getItem('ory-sound-on') !== '0'
    } catch {
      return true
    }
  })
  const [player, setPlayer] = useState({ x: 0, z: 9, yaw: 0 })
  const [wardrobeVersion, setWardrobeVersion] = useState(0)
  const [briefing, setBriefing] = useState(false)
  const [luna, setLuna] = useState('Welcome home. The mirror is on your left; we have a neighbour to impress.')
  const accepted = useRef(false)
  const loaded = useRef(false)

  const refresh = useCallback(async () => {
    const next = await loadGameState()
    setState(next)
    return next
  }, [])

  useEffect(() => {
    if (loaded.current) return
    loaded.current = true
    const hydrate = async () => {
      try {
        const [profile, outfit, game] = await Promise.all([loadAvatar(), loadOutfit(), loadGameState()])
        const props = profileToAvatar(profile)
        setAvatar(props)
        setAvatarName(profile.display_name || '')
        setSavedAvatar(Boolean(profile.saved && profile.display_name))
        setState(game)
        const worn = outfitToLook(outfit.items)
        if (worn) {
          setLook(worn)
          setDraftLook(worn)
        }
        setLuna('Welcome home. The mirror is on your left; we have a neighbour to impress.')
      } catch (err) {
        setError(err instanceof Error ? err.message : 'Could not load your ORVYNE state.')
      }
    }
    void hydrate()
  }, [])

  const mission = state?.missions.find(item => item.id === 'lane-welcome') ?? null
  const completed = mission?.status === 'completed'
  const hasLook = Boolean(look)
  const objective = objectiveFor(mission, hasLook)
  const distance = metersBetween(player.x, player.z, STUDIO.x, STUDIO.z)

  useEffect(() => {
    if (screen !== 'play' || !mission || mission.status !== 'available' || accepted.current) return
    accepted.current = true
    setBusy(true)
    acceptMission(mission.id)
      .then(() => refresh())
      .catch(err => setError(err instanceof Error ? err.message : 'Luna could not start the mission.'))
      .finally(() => setBusy(false))
  }, [screen, mission, refresh])

  useEffect(() => {
    if (completed) setLuna('That was the first impression. The Lane will remember it; the next chapter is not in this slice.')
    else if (mission?.status === 'accepted' && !hasLook) setLuna('The mirror is on your left. Pick a look for Studio 12 — warm neutrals, smart casual.')
    else if (mission?.status === 'accepted' && hasLook) setLuna('Studio 12 is straight down the Lane. Follow the amber ring.')
  }, [completed, mission?.status, hasLook])

  const enterPlay = () => {
    setScreen('play')
    setDrawer(null)
    setBriefing(!completed)
    setLuna('Welcome to ORVYNE Lane. Start at the mirror, then head down the street to Studio 12.')
  }

  const onSaveAvatar = async (input: { name: string; type: AvatarProps['type']; primary: string; secondary: string }) => {
    const profile = await saveAvatar({
      display_name: input.name,
      avatar_type: input.type,
      primary_color: input.primary,
      secondary_color: input.secondary,
    })
    setAvatar(profileToAvatar({ ...profile, saved: true }))
    setAvatarName(input.name)
    setSavedAvatar(true)
    setLuna(`Welcome home, ${input.name}. The mirror is on your left; Luna has a first mission for you.`)
    setScreen('arrive')
    void refresh().catch(() => undefined)
  }

  const open = (id: Exclude<DrawerId, null>) => {
    setError('')
    if (id === 'mirror') setDraftLook(look ?? STARTER_LOOKS[0])
    setDrawer(id)
  }

  const onPickLook = (picked: Look) => {
    setDraftLook(picked)
    if (drawer === 'wardrobe') setDrawer('mirror')
  }

  const toggleSound = (on: boolean) => {
    setSoundOn(on)
    try {
      globalThis.localStorage?.setItem('ory-sound-on', on ? '1' : '0')
    } catch {
      /* storage unavailable: the toggle still applies this session */
    }
    if (on) playChime('interact', false)
  }

  const confirmLook = async () => {
    if (!draftLook) return
    setBusy(true)
    setError('')
    try {
      await saveOutfit(draftLook)
      setLook(draftLook)
      setWardrobeVersion(v => v + 1)
      setDrawer(null)
      playChime('interact', !soundOn)
      setLuna('Good. Studio 12 is straight down the Lane. Ines is waiting by the amber ring.')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'The look could not be saved.')
    } finally {
      setBusy(false)
    }
  }

  const wearFromWardrobe = async (next: Look) => {
    setBusy(true)
    setError('')
    try {
      await saveOutfit(next)
      setLook(next)
      setDraftLook(next)
      setWardrobeVersion(v => v + 1)
      playChime('interact', !soundOn)
      setLuna(`Wearing ${next.items.map(item => item.name).slice(0, 3).join(', ')}. The mirror agrees.`)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'That piece could not be worn.')
    } finally {
      setBusy(false)
    }
  }

  const fashionChanged = () => {
    setWardrobeVersion(v => v + 1)
    void refresh().catch(() => undefined)
    playChime('mission', !soundOn)
    setLuna('Bought and delivered to your WYA wardrobe. Try it on at the mirror.')
  }

  const submit = async () => {
    if (!mission || !look) return
    setBusy(true)
    setError('')
    try {
      const response = await submitLook(mission.id, look)
      setResult({ rating: response.rating, rewards: response.rewards })
      await refresh()
      playChime(response.replayed ? 'interact' : 'mission', !soundOn)
      setLuna(response.replayed ? 'Ines already rated this look. The reward stays paid once.' : 'Ines loved it. The stars, coins, XP and unlock are saved.')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Ines could not rate the look.')
    } finally {
      setBusy(false)
    }
  }

  const talkToNpc = () => {
    if (!npcNear) return
    playChime('interact', !soundOn, 0.6)
    setLuna(`${npcNear.name}: “${npcNear.line}”`)
  }

  const bumpLines = [
    'Oof — mind the furniture.',
    "That's solid, by the way.",
    'Careful — the furniture bites back.',
    'Ouch. Walls: undefeated.',
  ]
  const bumpCount = useRef(0)
  const bumpInto = () => {
    playChime('interact', !soundOn, 0.4)
    setLuna(bumpLines[bumpCount.current++ % bumpLines.length])
  }

  const tryOnPiece = (piece: LookItem) => {
    const base = previewLook ?? look ?? { id: 'preview', name: 'Try-on preview', note: 'Virtual fitting (TryOn).', items: [] }
    let items = base.items.filter(item => item.slot !== piece.slot)
    if (piece.slot === 'dress') items = items.filter(item => item.slot !== 'top' && item.slot !== 'bottom')
    else if (piece.slot === 'top' || piece.slot === 'bottom') items = items.filter(item => item.slot !== 'dress')
    setPreviewLook({ ...base, id: 'preview', name: 'Try-on preview', items: [...items, piece] })
    playChime('interact', !soundOn, 0.6)
    setLuna(`Trying on the ${piece.name}. Check the fit in the mirror — nothing saves from a preview.`)
  }

  const wearPreview = async () => {
    if (!previewLook) return
    const next = previewLook
    setPreviewLook(null)
    await wearFromWardrobe(next)
  }

  const interact = (target: NearTarget) => {
    if (!target) {
      talkToNpc()
      return
    }
    if (target === 'seat') {
      playChime('interact', !soundOn, 0.6)
      setSeatToggle(v => v + 1)
      return
    }
    if (target === 'boutique') {
      playChime('interact', !soundOn, 0.6)
      open('shop')
      return
    }
    if (target === 'trial') {
      playChime('interact', !soundOn, 0.6)
      open('fitting')
      return
    }
    if (target === 'cafe') {
      playChime('interact', !soundOn, 0.6)
      open('friends')
      return
    }
    if (target === 'car') {
      playChime('interact', !soundOn, 0.6)
      setCarToggle(v => v + 1)
      return
    }
    playChime('interact', !soundOn)
    if (target === 'mirror') open('mirror')
    else if (target === 'studio') open('challenge')
  }

  const sidebarOpen = (id: Exclude<DrawerId, null>) => {
    if (['fitting', 'jewellery', 'home', 'friends', 'stories', 'memories', 'studio', 'luna', 'settings'].includes(id)) {
      open(id)
      return
    }
    open(id)
  }

  const avatarHex = useMemo(() => ({
    type: avatar.type,
    primary: avatar.primary,
    secondary: avatar.secondary,
    modelSpec: avatar.modelSpec,
    fullBodyImage: avatar.fullBodyImage,
  }), [avatar])

  const drawerActive = drawer !== null
  const paused = screen !== 'play' || drawerActive

  return (
    <div className="ory-game">
      {screen === 'play' && (
        <>
          <WorldCanvas
            avatar={avatarHex}
            look={previewLook ?? look}
            paused={paused}
            onNear={setNear}
            onInteract={interact}
            onPosition={(x, z, yaw) => setPlayer({ x, z, yaw })}
            onClock={setLaneTime}
            onNpcNear={setNpcNear}
            onTalkNpc={talkToNpc}
            onSeatPrompt={setSeatPrompt}
            carToggle={carToggle}
            onBump={bumpInto}
            seatToggle={seatToggle}
          />
          <SideBar state={state} active={drawer} onOpen={sidebarOpen} />
          <Hud
            objective={objective}
            luna={luna}
            near={near}
            player={player}
            distance={completed ? 0 : distance}
            completed={completed}
            onInteract={() => interact(near)}
            laneTime={laneTime}
            npcPrompt={npcNear && !near ? npcNear.name : null}
            seatPrompt={seatPrompt}
          />
          <div className="ory-game-top">
            <span className="ory-brand">ORVYNE</span>
            <button type="button" className="ory-signout-mini" onClick={onLogout}>Sign out</button>
          </div>
        </>
      )}

      {screen === 'title' && (
        <TitleScreen
          savedName={savedAvatar ? avatarName : ''}
          onNew={() => setScreen('avatar')}
          onContinue={() => setScreen(savedAvatar ? 'arrive' : 'avatar')}
          onSettings={() => open('settings')}
        />
      )}
      {screen === 'avatar' && (
        <AvatarScreen
          initialName={avatarName}
          initialType={avatar.type}
          initialPrimary={hex(avatar.primary)}
          initialSecondary={hex(avatar.secondary)}
          onSave={onSaveAvatar}
          onBack={() => setScreen('title')}
        />
      )}
      {screen === 'arrive' && (
        <div className="ory-arrival">
          <div className="ory-arrival-card">
            <p className="ory-eyebrow">Home · ORVYNE Lane</p>
            <h2>You made it.</h2>
            <p>Your suitcase is by the door. Luna settles onto your shoulder and the mirror catches the morning light.</p>
            <div className="ory-luna-card"><span aria-hidden>❋</span><p>Welcome home. Pick a look at the mirror — Ines at Studio 12 asked for warm neutrals, smart casual.</p></div>
            <button type="button" className="ory-btn ory-btn--primary" onClick={enterPlay}>Step inside</button>
          </div>
        </div>
      )}

      {screen === 'play' && briefing && mission && !completed && (
        <div className="ory-briefing" role="dialog" aria-label="New mission">
          <div className="ory-briefing-card">
            <p className="ory-eyebrow">New mission · {mission.giver}</p>
            <h2>{mission.title}</h2>
            <p>{mission.description}</p>
            <div className="ory-code">Dress code · {mission.dress_code}</div>
            <div className="ory-briefing-rewards">
              <span>★ Stars</span><span>⛁ Coins</span><span>✧ Style XP</span><span>▤ Amber floor lamp</span>
            </div>
            <div className="ory-row">
              <button type="button" className="ory-btn ory-btn--primary" onClick={() => { setBriefing(false); open('missions') }}>Open mission</button>
              <button type="button" className="ory-btn ory-btn--ghost" onClick={() => setBriefing(false)}>Explore first</button>
            </div>
          </div>
        </div>
      )}

      <Drawers
        drawer={drawer}
        state={state}
        look={drawer === 'mirror' ? draftLook : drawer === 'fitting' ? (previewLook ?? look) : look}
        busy={busy}
        error={error}
        result={result}
        onClose={() => { setDrawer(null); if (drawer === 'fitting') setPreviewLook(null) }}
        onOpen={open}
        onPickLook={onPickLook}
        onConfirmLook={() => void confirmLook()}
        onSubmit={() => void submit()}
        soundOn={soundOn}
        onToggleSound={toggleSound}
        wardrobeVersion={wardrobeVersion}
        onWearWardrobe={next => void wearFromWardrobe(next)}
        previewLook={previewLook}
        onTryPiece={tryOnPiece}
        onClearPreview={() => setPreviewLook(null)}
        onWearPreview={() => void wearPreview()}
        onFashionChanged={fashionChanged}
        laneHour={laneTime?.hour ?? 12}
        onSay={setLuna}
      />

      {error && screen === 'play' && !drawerActive && (
        <div className="ory-toast ory-toast--error" role="alert">{error}</div>
      )}
      {busy && screen === 'play' && !drawerActive && (
        <div className="ory-toast" role="status">Talking to the gateway…</div>
      )}
    </div>
  )
}

export default function OrvyneGame() {
  return (
    <AuthProvider>
      <Gate />
    </AuthProvider>
  )
}
