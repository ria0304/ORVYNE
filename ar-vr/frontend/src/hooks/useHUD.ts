import { useCallback, useState } from 'react'
import type { FurnitureType } from '../lib/furniture'

export type InventorySlot = FurnitureType | null
export const HOTBAR_SIZE = 9

export type WorldPanel = 'inventory' | 'luna' | null

export interface WorldSettings {
  showMinimap: boolean
  showCoords: boolean
  /** Multiplier on the default mouse-look sensitivity. */
  sensitivity: number
}

const STARTER: InventorySlot[] = ['lamp', 'table', 'plant', 'painting', 'sofa', 'rug', null, null, null]

/** One place for every world-UI control, so no two overlays own the same state. */
export function useHUD() {
  const [selectedSlot, setSelectedSlotRaw] = useState(0)
  const [inventory, setInventory] = useState<InventorySlot[]>(STARTER)
  const [panel, setPanel] = useState<WorldPanel>(null)
  const [isPaused, setIsPaused] = useState(false)
  const [settings, setSettings] = useState<WorldSettings>({
    showMinimap: true,
    showCoords: false,
    sensitivity: 1,
  })

  const setSelectedSlot = useCallback((slot: number) => {
    setSelectedSlotRaw(Math.max(0, Math.min(HOTBAR_SIZE - 1, Math.floor(slot))))
  }, [])

  const assignToSlot = useCallback((type: FurnitureType, slot?: number) => {
    const target = slot ?? selectedSlot
    setInventory(prev => prev.map((item, i) => (i === target ? type : item)))
    setSelectedSlot(target)
  }, [selectedSlot, setSelectedSlot])

  const clearSlot = useCallback((slot: number) => {
    setInventory(prev => prev.map((item, i) => (i === slot ? null : item)))
  }, [])

  const moveSlot = useCallback((from: number, to: number) => {
    if (from === to || from < 0 || to < 0 || from >= HOTBAR_SIZE || to >= HOTBAR_SIZE) return
    setInventory(prev => {
      const next = [...prev]
      const held = next[to]
      next[to] = next[from]
      next[from] = held
      return next
    })
    setSelectedSlot(to)
  }, [setSelectedSlot])

  const togglePanel = useCallback((name: Exclude<WorldPanel, null>) => {
    setIsPaused(false)
    setPanel(prev => (prev === name ? null : name))
  }, [])

  const closePanel = useCallback(() => setPanel(null), [])
  const pause = useCallback(() => {
    setPanel(null)
    setIsPaused(true)
  }, [])
  const resume = useCallback(() => setIsPaused(false), [])
  const togglePause = useCallback(() => setIsPaused(p => !p), [])
  const toggleMinimap = useCallback(() => setSettings(s => ({ ...s, showMinimap: !s.showMinimap })), [])
  const toggleCoords = useCallback(() => setSettings(s => ({ ...s, showCoords: !s.showCoords })), [])

  return {
    selectedSlot,
    setSelectedSlot,
    inventory,
    setInventory,
    assignToSlot,
    clearSlot,
    moveSlot,
    panel,
    togglePanel,
    closePanel,
    isPaused,
    pause,
    resume,
    togglePause,
    settings,
    setSettings,
    toggleMinimap,
    toggleCoords,
    isBlocked: isPaused || panel !== null,
  }
}
