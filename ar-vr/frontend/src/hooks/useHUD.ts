import { useCallback, useState } from 'react'
import type { FurnitureType, StationKind } from '../lib/furniture'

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
  const [activeStation, setActiveStation] = useState<StationKind | null>(null)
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

  const returnItemToInventory = useCallback((type: FurnitureType) => {
    setInventory(prev => {
      const slot = prev.indexOf(null)
      if (slot === -1) return prev
      const next = [...prev]
      next[slot] = type
      return next
    })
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
    setActiveStation(null)
    setIsPaused(false)
    setPanel(prev => (prev === name ? null : name))
  }, [])

  const closePanel = useCallback(() => setPanel(null), [])
  const pause = useCallback(() => {
    setActiveStation(null)
    setPanel(null)
    setIsPaused(true)
  }, [])
  const resume = useCallback(() => setIsPaused(false), [])
  const togglePause = useCallback(() => {
    setActiveStation(null)
    setIsPaused(p => !p)
  }, [])

  const openStation = useCallback((kind: StationKind) => {
    setPanel(null)
    setIsPaused(false)
    setActiveStation(kind)
  }, [])
  const closeStation = useCallback(() => setActiveStation(null), [])
  const toggleMinimap = useCallback(() => setSettings(s => ({ ...s, showMinimap: !s.showMinimap })), [])
  const toggleCoords = useCallback(() => setSettings(s => ({ ...s, showCoords: !s.showCoords })), [])

  return {
    selectedSlot,
    setSelectedSlot,
    inventory,
    setInventory,
    assignToSlot,
    clearSlot,
    returnItemToInventory,
    moveSlot,
    panel,
    togglePanel,
    closePanel,
    activeStation,
    openStation,
    closeStation,
    isPaused,
    pause,
    resume,
    togglePause,
    settings,
    setSettings,
    toggleMinimap,
    toggleCoords,
    isBlocked: isPaused || panel !== null || activeStation !== null,
  }
}
