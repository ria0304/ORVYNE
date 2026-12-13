import { STARTER_LOOKS } from '../state/mission'
import type { DrawerId, GameState, Look, RewardResult } from '../state/types'
import { SettingsPanel } from '../screens/Screens'
import { NAV_ITEMS } from './SideBar'

interface Props {
  drawer: DrawerId
  state: GameState | null
  look: Look | null
  busy: boolean
  error: string
  result: { rating: GameState['missions'][number]['score']; rewards: RewardResult } | null
  onClose: () => void
  onOpen: (id: Exclude<DrawerId, null>) => void
  onPickLook: (look: Look) => void
  onConfirmLook: () => void
  onSubmit: () => void
  soundOn?: boolean
  onToggleSound?: (on: boolean) => void
}

const TITLES: Record<string, string> = {
  missions: 'Missions',
  map: 'Lane map',
  wardrobe: 'Wardrobe',
  fitting: 'Fitting room',
  jewellery: 'Jewellery boutique',
  home: 'Home build',
  shop: 'Shop & inventory',
  friends: 'Friends',
  stories: 'Stories',
  memories: 'Memories',
  studio: 'Studio',
  luna: 'Luna',
  settings: 'Settings',
  phone: 'Phone',
  more: 'More',
  mirror: 'The mirror',
  challenge: 'Studio 12',
}

function Placeholder({ title, body, onClose }: { title: string; body: string; onClose: () => void }) {
  return (
    <>
      <p>{body}</p>
      <div className="ory-drawer-actions">
        <button type="button" className="ory-btn ory-btn--ghost" onClick={onClose}>Back to the Lane</button>
      </div>
      <p className="ory-note">{title} is not simulated in this slice; nothing here pretends to be live.</p>
    </>
  )
}

function LookList({ look, onPick }: { look: Look | null; onPick: (look: Look) => void }) {
  return (
    <div className="ory-looks">
      {STARTER_LOOKS.map(item => (
        <button key={item.id} type="button" className={look?.id === item.id ? 'active' : ''} onClick={() => onPick(item)}>
          <strong>{item.name}</strong>
          <span>{item.note}</span>
          <i>
            {item.items.map(piece => <b key={`${item.id}-${piece.item_id}`} style={{ background: piece.color }} title={piece.name} />)}
          </i>
        </button>
      ))}
    </div>
  )
}

function Mirror({ look, busy, onPick, onConfirm, onClose }: {
  look: Look | null
  busy: boolean
  onPick: (look: Look) => void
  onConfirm: () => void
  onClose: () => void
}) {
  return (
    <>
      <p className="ory-lead">Choose the look you want to walk into Studio 12 wearing. You can change it here again.</p>
      <LookList look={look} onPick={onPick} />
      <div className="ory-drawer-actions">
        <button type="button" className="ory-btn ory-btn--ghost" onClick={onClose}>Not yet</button>
        <button type="button" className="ory-btn ory-btn--primary" disabled={!look || busy} onClick={onConfirm}>
          {busy ? 'Saving…' : 'Wear this look'}
        </button>
      </div>
      <p className="ory-note">Starter capsule · authored slice pieces. The WYA wardrobe and saved outfits arrive with their own system.</p>
    </>
  )
}

function Challenge({ state, look, busy, error, result, onSubmit, onClose }: {
  state: GameState | null
  look: Look | null
  busy: boolean
  error: string
  result: Props['result']
  onSubmit: () => void
  onClose: () => void
}) {
  const mission = state?.missions.find(item => item.id === 'lane-welcome') ?? null
  if (result?.rating) {
    return (
      <div className="ory-result">
        <p className="ory-eyebrow">Ines has rated the look</p>
        <div className="ory-stars" aria-label={`${result.rating.stars} out of 3 stars`}>
          {'★'.repeat(result.rating.stars)}{'☆'.repeat(3 - result.rating.stars)}
        </div>
        <strong>{result.rating.total} / 100</strong>
        <ul className="ory-breakdown">
          <li>Theme <b>{result.rating.breakdown.theme}</b></li>
          <li>Harmony <b>{result.rating.breakdown.harmony}</b></li>
          <li>Occasion <b>{result.rating.breakdown.occasion}</b></li>
          <li>Originality <b>{result.rating.breakdown.originality}</b></li>
        </ul>
        <div className="ory-rewards">
          <span>⛁ +{result.rewards.coins} ORV</span>
          <span>✧ +{result.rewards.xp} XP</span>
          <span>▤ {result.rewards.unlock_label ?? result.rewards.unlock}</span>
        </div>
        <p className="ory-note">Judged locally and deterministically for this slice. WYA scoring is not claimed.</p>
        <div className="ory-drawer-actions">
          <button type="button" className="ory-btn ory-btn--primary" onClick={onClose}>Back to the Lane</button>
        </div>
      </div>
    )
  }
  return (
    <>
      <p className="ory-lead">{mission?.description ?? 'Show Ines what you brought to the Lane.'}</p>
      <div className="ory-code">Dress code · {mission?.dress_code ?? 'Warm neutrals, smart casual'}</div>
      {look ? <LookList look={look} onPick={() => {}} /> : <p className="ory-error">Pick a look at home first.</p>}
      {error && <p className="ory-error" role="alert">{error}</p>}
      <div className="ory-drawer-actions">
        <button type="button" className="ory-btn ory-btn--ghost" onClick={onClose}>Step outside</button>
        <button type="button" className="ory-btn ory-btn--primary" disabled={!look || busy} onClick={onSubmit}>
          {busy ? 'Ines is looking…' : 'Show Ines the look'}
        </button>
      </div>
    </>
  )
}

function Missions({ state, onOpen }: { state: GameState | null; onOpen: (id: Exclude<DrawerId, null>) => void }) {
  const mission = state?.missions[0]
  if (!mission) return <p>No missions loaded.</p>
  return (
    <div className="ory-mission-card">
      <p className="ory-eyebrow">{mission.giver} · {mission.status}</p>
      <h3>{mission.title}</h3>
      <p>{mission.description}</p>
      <div className="ory-code">Dress code · {mission.dress_code}</div>
      <ul className="ory-objectives">
        {mission.objectives.map(item => (
          <li key={item.id} className={item.done ? 'done' : ''}><span aria-hidden>{item.done ? '✓' : '○'}</span>{item.label}</li>
        ))}
      </ul>
      {mission.stars && <div className="ory-stars">{'★'.repeat(mission.stars)}{'☆'.repeat(3 - mission.stars)}</div>}
      {mission.status === 'accepted' && <button type="button" className="ory-btn" onClick={() => onOpen('map')}>Open the Lane map</button>}
    </div>
  )
}

function Shop({ state }: { state: GameState | null }) {
  return (
    <>
      <div className="ory-wallet-big"><span>⛁</span><strong>{state?.wallet.credits ?? 0}</strong><small>{state?.wallet.currency ?? 'ORV'}</small></div>
      <p className="ory-lead">The mall clothing purchase path is wired: try on, buy, the item is added to your WYA wardrobe, and the wallet is charged once.</p>
      <p className="ory-note">The walkable Galleria shopfront is not in this slice, so there is no buy button here yet.</p>
    </>
  )
}

function Phone({ onOpen }: { onOpen: (id: Exclude<DrawerId, null>) => void }) {
  return (
    <div className="ory-phone-apps">
      {NAV_ITEMS.filter(item => !['missions', 'map', 'wardrobe', 'shop'].includes(item.id)).map(item => (
        <button key={item.id} type="button" onClick={() => onOpen(item.id)}>
          <span aria-hidden>{item.icon}</span><strong>{item.label}</strong>
        </button>
      ))}
    </div>
  )
}

export function Drawers(props: Props) {
  const { drawer, state, look, busy, error, result, onClose, onOpen, onPickLook, onConfirmLook, onSubmit, soundOn, onToggleSound } = props
  if (!drawer) return null
  const title = TITLES[drawer] ?? 'ORVYNE'
  const wide = drawer === 'mirror' || drawer === 'challenge'
  return (
    <aside className={`ory-drawer${wide ? ' ory-drawer--wide' : ''}`} aria-label={title}>
      <header>
        <div><p className="ory-eyebrow">ORVYNE</p><h2>{title}</h2></div>
        <button type="button" onClick={onClose} aria-label="Close">×</button>
      </header>
      <div className="ory-drawer-body">
        {drawer === 'mirror' && <Mirror look={look} busy={busy} onPick={onPickLook} onConfirm={onConfirmLook} onClose={onClose} />}
        {drawer === 'challenge' && <Challenge state={state} look={look} busy={busy} error={error} result={result} onSubmit={onSubmit} onClose={onClose} />}
        {drawer === 'missions' && <Missions state={state} onOpen={onOpen} />}
        {drawer === 'map' && (
          <>
            <div className="ory-map-card">
              <span className="ory-map-home">⌂ Home</span>
              <span className="ory-map-line" aria-hidden />
              <span className="ory-map-target">◉ Studio 12</span>
            </div>
            <p>Walk straight down the Lane. The amber ring marks Studio 12.</p>
            <p className="ory-note">No fast travel in this slice; the mission requires actual travel.</p>
          </>
        )}
        {drawer === 'wardrobe' && (
          <>
            <p className="ory-lead">Your current look is saved on your avatar. Starter capsule first; the full WYA wardrobe arrives with its own system.</p>
            <LookList look={look} onPick={onPickLook} />
            <p className="ory-note">WYA is the only wardrobe and outfit store. TryOn is fitting/preview only.</p>
          </>
        )}
        {drawer === 'shop' && <Shop state={state} />}
        {drawer === 'phone' && <Phone onOpen={onOpen} />}
        {drawer === 'more' && <Phone onOpen={onOpen} />}
        {drawer === 'settings' && <SettingsPanel soundOn={soundOn} onToggleSound={onToggleSound} />}
        {drawer === 'luna' && (
          <>
            <p className="ory-lead">“I’m right here. The mirror first, then Studio 12 down the Lane. I’ll keep the objective visible.”</p>
            <p className="ory-note">Luna’s full chat, memory and navigation systems arrive after the slice.</p>
          </>
        )}
        {drawer === 'fitting' && <Placeholder title="Fitting room" body="The fitting room is a place you walk to in the Galleria. TryOn only fits and previews; it never stores garments or outfits." onClose={onClose} />}
        {drawer === 'jewellery' && <Placeholder title="Jewellery boutique" body="VELARIS has no real priced catalogue yet. The boutique cannot honestly sell pieces until an authored catalogue with prices and stock exists." onClose={onClose} />}
        {drawer === 'home' && <Placeholder title="Home build" body="Your starter home is walkable. Structural editing and furniture placement arrive with the home-build system." onClose={onClose} />}
        {drawer === 'friends' && <Placeholder title="Friends" body="Friend visits and presence are not in this slice." onClose={onClose} />}
        {drawer === 'stories' && <Placeholder title="Stories" body="The Book of Fate continues after the first mission." onClose={onClose} />}
        {drawer === 'memories' && <Placeholder title="Memories" body="Worn looks, photos and moments will collect here." onClose={onClose} />}
        {drawer === 'studio' && <Placeholder title="Studio" body="Creation tools arrive after the core slice." onClose={onClose} />}
      </div>
    </aside>
  )
}
