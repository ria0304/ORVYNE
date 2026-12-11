import { useCallback, useState, type Dispatch, type SetStateAction } from 'react'
import {
  clearInventorySlot, consumeSlot as consumeInventorySlot, createInventoryItem, emptySlots,
  HOTBAR_SIZE, normalizeInventorySlots, returnItemToSlots, starterInventory,
  STORAGE_SIZE, swapSlots, transferSlot,
  type InventoryItem, type InventorySlot,
} from '../lib/inventory'
import type { StationKind } from '../lib/furniture'

export { HOTBAR_SIZE, STORAGE_SIZE }
export type { InventoryItem, InventorySlot }

export type WorldPanel = 'inventory' | 'luna' | 'world' | 'creations' | 'gallery' | 'wheel' | 'social' | 'pets' | 'memories' | 'agents' | 'communities' | 'careers' | 'objects' | null

export type GraphicsQuality = 'high' | 'balanced' | 'low'

export interface WorldSettings {
  showMinimap: boolean
  showCoords: boolean
  sensitivity: number
  audioEnabled: boolean
  masterVolume: number
  ambientVolume: number
  graphicsQuality: GraphicsQuality
  reducedMotion: boolean
  notifications: boolean
}

export const DEFAULT_WORLD_SETTINGS: WorldSettings = {
  showMinimap: true,
  showCoords: false,
  sensitivity: 1,
  audioEnabled: true,
  masterVolume: 0.7,
  ambientVolume: 0.35,
  graphicsQuality: 'high',
  reducedMotion: false,
  notifications: true,
}

export function loadWorldSettings(storage: Pick<Storage, 'getItem'> | null | undefined = typeof localStorage !== 'undefined' ? localStorage : null): WorldSettings {
  const defaults = {
    ...DEFAULT_WORLD_SETTINGS,
    reducedMotion: typeof window !== 'undefined' && window.matchMedia?.('(prefers-reduced-motion: reduce)').matches,
  }
  try {
    const raw = storage?.getItem('orvyne_settings_v1')
    if (!raw) return defaults
    const parsed = JSON.parse(raw) as Partial<WorldSettings>
    const quality = parsed.graphicsQuality === 'low' || parsed.graphicsQuality === 'balanced' || parsed.graphicsQuality === 'high'
      ? parsed.graphicsQuality : defaults.graphicsQuality
    return {
      ...defaults,
      ...parsed,
      graphicsQuality: quality,
      sensitivity: Math.min(3, Math.max(0.3, Number(parsed.sensitivity ?? defaults.sensitivity))),
      masterVolume: Math.min(1, Math.max(0, Number(parsed.masterVolume ?? defaults.masterVolume))),
      ambientVolume: Math.min(1, Math.max(0, Number(parsed.ambientVolume ?? defaults.ambientVolume))),
    }
  } catch {
    return defaults
  }
}

interface InventoryState {
  hotbar: InventorySlot[]
  storage: InventorySlot[]
}

/** One place for every world-UI control, so no two overlays own the same state. */
export function useHUD() {
  const [selectedSlot, setSelectedSlotRaw] = useState(0)
  const [items, setItems] = useState<InventoryState>(() => ({
    hotbar: starterInventory(),
    storage: emptySlots(STORAGE_SIZE),
  }))
  const [inventoryLoaded, setInventoryLoaded] = useState(false)
  const [panel, setPanel] = useState<WorldPanel>(null)
  const [activeStation, setActiveStation] = useState<StationKind | null>(null)
  const [activeStationId, setActiveStationId] = useState<string | null>(null)
  const [isPaused, setIsPaused] = useState(false)
  const [settings, setSettings] = useState<WorldSettings>(() => loadWorldSettings())

  const inventory = items.hotbar
  const storage = items.storage

  const setSelectedSlot = useCallback((slot: number) => {
    setSelectedSlotRaw(Math.max(0, Math.min(HOTBAR_SIZE - 1, Math.floor(slot))))
  }, [])

  const setInventory: Dispatch<SetStateAction<InventorySlot[]>> = useCallback(action => {
    setItems(prev => ({
      ...prev,
      hotbar: typeof action === 'function' ? action(prev.hotbar) : action,
    }))
  }, [])

  const assignToSlot = useCallback((id: string, slot?: number) => {
    const target = slot ?? selectedSlot
    setItems(prev => ({
      ...prev,
      hotbar: assignItem(prev.hotbar, target, createInventoryItem(id)),
    }))
    setSelectedSlot(target)
  }, [selectedSlot, setSelectedSlot])

  const clearSlot = useCallback((slot: number) => {
    setItems(prev => ({ ...prev, hotbar: clearInventorySlot(prev.hotbar, slot) }))
  }, [])

  const consumeSlot = useCallback((slot: number) => {
    setItems(prev => ({ ...prev, hotbar: consumeInventorySlot(prev.hotbar, slot) }))
  }, [])

  const removeOne = useCallback((slot: number) => {
    setItems(prev => ({ ...prev, hotbar: consumeInventorySlot(prev.hotbar, slot) }))
  }, [])

  /** Put an optimistically consumed stack back after a failed save. */
  const restoreSlot = useCallback((slot: number, item: InventoryItem) => {
    setItems(prev => {
      if (prev.hotbar[slot]) {
        const result = returnItemToSlots(prev.hotbar, item)
        return result.success ? { ...prev, hotbar: result.slots } : prev
      }
      const hotbar = [...prev.hotbar]
      hotbar[slot] = item
      return { ...prev, hotbar }
    })
  }, [])

  const returnItemToInventory = useCallback((item: InventoryItem) => {
    const result = returnItemToSlots(inventory, item)
    setItems(prev => (result.success ? { ...prev, hotbar: result.slots } : prev))
    return result.success ? result.slot : -1
  }, [inventory])

  const moveSlot = useCallback((from: number, to: number) => {
    setItems(prev => ({ ...prev, hotbar: swapSlots(prev.hotbar, from, to) }))
    setSelectedSlot(to)
  }, [setSelectedSlot])

  const moveStorageSlot = useCallback((from: number, to: number) => {
    setItems(prev => ({ ...prev, storage: swapSlots(prev.storage, from, to) }))
  }, [])

  const clearStorageSlot = useCallback((slot: number) => {
    setItems(prev => ({ ...prev, storage: clearInventorySlot(prev.storage, slot) }))
  }, [])

  const transferToStorage = useCallback((from: number, to: number) => {
    setItems(prev => {
      const result = transferSlot(prev.hotbar, from, prev.storage, to)
      return { hotbar: result.from, storage: result.to }
    })
  }, [])

  const transferToHotbar = useCallback((from: number, to: number) => {
    setItems(prev => {
      const result = transferSlot(prev.storage, from, prev.hotbar, to)
      return { hotbar: result.to, storage: result.from }
    })
  }, [])

  const replaceInventory = useCallback((slots: unknown, nextStorage: unknown) => {
    setItems({
      hotbar: normalizeInventorySlots(slots, HOTBAR_SIZE),
      storage: normalizeInventorySlots(nextStorage, STORAGE_SIZE),
    })
    setInventoryLoaded(true)
  }, [])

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
    setActiveStationId(null)
    setIsPaused(p => !p)
  }, [])

  const openStation = useCallback((kind: StationKind, stationId?: string | null) => {
    setPanel(null)
    setIsPaused(false)
    setActiveStation(kind)
    setActiveStationId(stationId ?? null)
  }, [])
  const closeStation = useCallback(() => {
    setActiveStation(null)
    setActiveStationId(null)
  }, [])
  const updateSettings = useCallback((next: WorldSettings | ((prev: WorldSettings) => WorldSettings)) => {
    setSettings(prev => {
      const value = typeof next === 'function' ? (next as (p: WorldSettings) => WorldSettings)(prev) : next
      try { localStorage.setItem('orvyne_settings_v1', JSON.stringify(value)) } catch { /* ignore */ }
      return value
    })
  }, [])

  const toggleMinimap = useCallback(() => updateSettings(s => ({ ...s, showMinimap: !s.showMinimap })), [updateSettings])
  const toggleCoords = useCallback(() => updateSettings(s => ({ ...s, showCoords: !s.showCoords })), [updateSettings])

  return {
    selectedSlot,
    setSelectedSlot,
    inventory,
    setInventory,
    storage,
    inventoryLoaded,
    replaceInventory,
    assignToSlot,
    clearSlot,
    consumeSlot,
    removeOne,
    restoreSlot,
    returnItemToInventory,
    moveSlot,
    moveStorageSlot,
    clearStorageSlot,
    transferToStorage,
    transferToHotbar,
    panel,
    togglePanel,
    closePanel,
    activeStation,
    activeStationId,
    openStation,
    closeStation,
    isPaused,
    pause,
    resume,
    togglePause,
    settings,
    setSettings: updateSettings,
    toggleMinimap,
    toggleCoords,
    isBlocked: isPaused || panel !== null || activeStation !== null,
  }
}

function assignItem(slots: InventorySlot[], slot: number, item: InventoryItem): InventorySlot[] {
  const next = [...slots]
  const existing = next[slot]
  if (existing?.id === item.id) {
    next[slot] = { ...existing, quantity: Math.min(999, existing.quantity + item.quantity) }
    return next
  }
  next[slot] = item
  return next
}
