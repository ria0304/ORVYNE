import { useEffect, useState } from 'react'
import type { DrawerId, GameState } from '../state/types'

export interface NavItem {
  id: Exclude<DrawerId, null>
  label: string
  icon: string
  accent: string
}

export const NAV_ITEMS: NavItem[] = [
  { id: 'missions', label: 'Missions', icon: '▣', accent: 'var(--ory-gold)' },
  { id: 'map', label: 'Map', icon: '◈', accent: 'var(--ory-gold)' },
  { id: 'wardrobe', label: 'Wardrobe', icon: '⌂', accent: 'var(--ory-wya)' },
  { id: 'style', label: 'Style Passport', icon: '✧', accent: 'var(--ory-gold)' },
  { id: 'fitting', label: 'Fitting Room', icon: '✦', accent: 'var(--ory-tryon)' },
  { id: 'jewellery', label: 'Jewellery', icon: '◇', accent: 'var(--ory-velaris)' },
  { id: 'home', label: 'Home Build', icon: '▤', accent: 'var(--ory-gold)' },
  { id: 'shop', label: 'Shop & Inventory', icon: '▦', accent: 'var(--ory-gold)' },
  { id: 'crafting', label: 'Crafting', icon: '🛠', accent: 'var(--ory-gold)' },
  { id: 'friends', label: 'Friends', icon: '♡', accent: 'var(--ory-luna)' },
  { id: 'stories', label: 'Stories', icon: '❖', accent: 'var(--ory-gold)' },
  { id: 'memories', label: 'Memories', icon: '▧', accent: 'var(--ory-gold)' },
  { id: 'events', label: 'Events', icon: '✿', accent: 'var(--ory-gold)' },
  { id: 'studio', label: 'Studio', icon: '⌘', accent: 'var(--ory-gold)' },
  { id: 'luna', label: 'Luna', icon: '❋', accent: 'var(--ory-luna)' },
  { id: 'agents', label: 'Agents', icon: '◎', accent: 'var(--ory-gold)' },
  { id: 'settings', label: 'Settings', icon: '⚙', accent: 'var(--ory-muted)' },
  { id: 'phone', label: 'Phone', icon: '▣', accent: 'var(--ory-luna)' },
]

const MOBILE_MAIN = NAV_ITEMS.slice(0, 5)

interface Props {
  state: GameState | null
  active: DrawerId
  onOpen: (id: Exclude<DrawerId, null>) => void
}

export function SideBar({ state, active, onOpen }: Props) {
  const xp = state?.player.style_xp ?? 0
  const next = state?.player.next_level_xp ?? 0
  const base = state?.player.level_base_xp ?? 0
  const progress = next > base ? Math.min(100, Math.max(0, Math.round(((xp - base) / (next - base)) * 100))) : 0
  const name = state?.player.display_name || 'Newcomer'
  const level = state?.player.style_level ?? 1
  const rank = state?.player.rank ?? 'Newcomer'
  const coins = state?.wallet.credits ?? 0
  // Pack 4 count-up: the wallet number ticks toward the server total.
  const [shownCoins, setShownCoins] = useState(coins)
  useEffect(() => {
    if (shownCoins === coins) return
    if (typeof globalThis.matchMedia === 'function'
      && globalThis.matchMedia('(prefers-reduced-motion: reduce)').matches) {
      setShownCoins(coins)
      return
    }
    const id = globalThis.setInterval(() => {
      setShownCoins(current => {
        if (current === coins) return current
        const diff = coins - current
        return current + Math.sign(diff) * Math.max(1, Math.ceil(Math.abs(diff) * 0.22))
      })
    }, 30)
    return () => globalThis.clearInterval(id)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [coins])

  return (
    <>
      <nav className="ory-side ory-side--desktop" aria-label="ORVYNE game menu">
        <div className="ory-side-profile">
          <div className="ory-side-portrait" aria-hidden>{name.slice(0, 1).toUpperCase()}</div>
          <div className="ory-side-meta">
            <strong>{name}</strong>
            <span>Lv {level} · {rank}</span>
          </div>
        </div>
        <div className="ory-side-xp" aria-label={`${xp} of ${next} style XP`}>
          <div><span style={{ width: `${progress}%` }} /></div>
          <small>{xp} / {next} XP</small>
        </div>
        <div className="ory-side-coins"><span aria-hidden>⛁</span> {shownCoins} ORV</div>
        <div className="ory-side-items">
          {NAV_ITEMS.map(item => (
            <button
              key={item.id}
              type="button"
              className={active === item.id ? 'active' : ''}
              onClick={() => onOpen(item.id)}
              style={{ '--ory-link-accent': item.accent } as React.CSSProperties}
              title={item.label}
            >
              <span aria-hidden>{item.icon}</span>
              <em>{item.label}</em>
            </button>
          ))}
        </div>
      </nav>

      <nav className="ory-side-bottom" aria-label="ORVYNE phone menu">
        {MOBILE_MAIN.map(item => (
          <button
            key={item.id}
            type="button"
            className={active === item.id ? 'active' : ''}
            onClick={() => onOpen(item.id)}
            aria-label={item.label}
          >
            <span aria-hidden>{item.icon}</span>
            <small>{item.label.split(' ')[0]}</small>
          </button>
        ))}
        <button type="button" className={active === 'more' ? 'active' : ''} onClick={() => onOpen('more')} aria-label="More menu">
          <span aria-hidden>⋯</span>
          <small>More</small>
        </button>
      </nav>
    </>
  )
}
