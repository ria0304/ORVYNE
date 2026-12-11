import { useEffect, useMemo, useRef, useState, type DragEvent, type MutableRefObject } from 'react'
import type { WallCollider } from '../lib/collision'
import type { Weather } from '../lib/environment'
import { explorationProgress, isRoomDiscovered } from '../lib/exploration'
import {
  interactionLabelForFurniture, nearestFurniture, nearestStation, stationForFurniture, STATION_DEFINITIONS,
  type FurnitureItem, type StationTarget,
} from '../lib/furniture'
import {
  catalogItems, HOTBAR_SIZE, INVENTORY_CATEGORIES, matchesInventoryFilter,
  STORAGE_SIZE, type InventoryCategory, type InventorySlot,
} from '../lib/inventory'
import { roomAtPolygon, type SpatialRoom } from '../lib/portal'
import type { PlayerState } from '../lib/player'
import { describeVehicleSpeed } from '../lib/vehicleHud'
import { functionIcon, functionLabel, ROOM_FUNCTIONS, type RoomAssignments } from '../lib/roomFunctions'
import { nearestCraftingStation, nearestResourceNode, resourceLabel, type CraftingStation, type ResourceNode } from '../lib/crafting'
import { formatWorldHour, simulationForRoom, weatherIcon } from '../lib/worldSimulation'
import { formatCommissionReward, type Commission } from '../lib/commissions'
import { auraStarsCount, CRUISER_DOCK_POSITION, DISTRICT_VENUES, nearestVenue, type DistrictVenue, type VenueId } from '../lib/district'
import { harmonyBadge, harmonyForRoom, type WorldHarmonyState } from '../lib/harmony'
import { type WorldSettings } from './useHUD'
import { useFocusTrap } from './useFocusTrap'
import { nearestNpc, type NpcDialogueEntry, type NpcNavigationSnapshot, type NpcPresence } from '../lib/npcs'

export type WorldSeason = 'spring' | 'summer' | 'autumn' | 'winter'

export interface MasteryPillar {
  xp: number
  level: number
  next_level_xp: number
}

export interface MasteryState {
  global_xp: number
  global_level: number
  next_level_xp: number
  active_title: string
  unlocked_titles: string[]
  unlocked_cosmetics: string[]
  unlocked_blueprints: string[]
  pillars: Record<string, MasteryPillar>
}

export interface IdentityProgress {
  counts: Record<string, number>
  achievements: Array<{ id: string; label: string; unlocked: boolean }>
  mastery?: MasteryState
  activity: Array<{ kind: string; detail: Record<string, unknown>; created_at: string | null }>
}

export type HudRoom = SpatialRoom

export interface NpcOverviewItem {
  npc_id: string
  name: string
  role: string
  activity: string
  enabled: boolean
  history?: NpcDialogueEntry[]
  destination_id?: VenueId
  navigation?: NpcNavigationSnapshot
}

const panel = {
  background: 'var(--ory-glass-strong)', border: '1px solid var(--ory-line-strong)', borderRadius: 10, color: 'var(--ory-text)',
  boxShadow: 'var(--ory-shadow-lg)', zIndex: 20,
} as const

/** The room the player is standing in, by BATISSE polygon with a bounding-box fallback. */
export function roomAt(rooms: HudRoom[], x: number, z: number): HudRoom | undefined {
  return roomAtPolygon(rooms, x, z)
}

const roomBounds = (room: HudRoom) => {
  if (room.polygon?.length) {
    const xs = room.polygon.map(p => p[0]), zs = room.polygon.map(p => p[1])
    return { minX: Math.min(...xs), maxX: Math.max(...xs), minZ: Math.min(...zs), maxZ: Math.max(...zs) }
  }
  const cx = room.center?.x ?? 0, cz = room.center?.z ?? 0
  return {
    minX: cx - (room.width ?? 0) / 2, maxX: cx + (room.width ?? 0) / 2,
    minZ: cz - (room.depth ?? 0) / 2, maxZ: cz + (room.depth ?? 0) / 2,
  }
}

const traceRoom = (ctx: CanvasRenderingContext2D, room: HudRoom, layout: MapLayout) => {
  ctx.beginPath()
  if (room.polygon?.length) {
    room.polygon.forEach(([x, z], i) => {
      if (i === 0) ctx.moveTo(layout.tx(x), layout.tz(z))
      else ctx.lineTo(layout.tx(x), layout.tz(z))
    })
    ctx.closePath()
    return
  }
  const b = roomBounds(room)
  ctx.rect(layout.tx(b.minX), layout.tz(b.minZ), (b.maxX - b.minX) * layout.scale, (b.maxZ - b.minZ) * layout.scale)
}

const MAP_SIZE = 190
const MAP_PAD = 14
const roomLabel = (r: HudRoom, i: number) => r.room_name || r.room_function || `Room ${r.room_id || i + 1}`

interface MapLayout {
  scale: number
  tx: (x: number) => number
  tz: (z: number) => number
}

function mapLayout(colliders: readonly WallCollider[], rooms: HudRoom[]): MapLayout | null {
  const xs: number[] = []
  const zs: number[] = []
  for (const c of colliders) {
    if (c.r < 0.06) continue // furniture-front colliders are not walls
    xs.push(c.ax, c.bx)
    zs.push(c.az, c.bz)
  }
  rooms.forEach(r => {
    const b = roomBounds(r)
    xs.push(b.minX, b.maxX)
    zs.push(b.minZ, b.maxZ)
  })
  if (!xs.length || !zs.length) return null
  const minX = Math.min(...xs), maxX = Math.max(...xs)
  const minZ = Math.min(...zs), maxZ = Math.max(...zs)
  const scale = (MAP_SIZE - MAP_PAD * 2) / Math.max(maxX - minX, maxZ - minZ, 1)
  return {
    scale,
    tx: (x: number) => MAP_PAD + (x - minX) * scale,
    tz: (z: number) => MAP_PAD + (z - minZ) * scale,
  }
}

/** M: top-down radar of walls, rooms, district venues, and active mission GPS waypoint. */
export function Minimap({ colliders, rooms, playerRef, currentRoomId, visitedRooms = [], venues = [], waypoint = null }: {
  colliders: readonly WallCollider[]
  rooms: HudRoom[]
  playerRef: MutableRefObject<PlayerState>
  currentRoomId?: string | null
  visitedRooms?: readonly string[]
  venues?: readonly DistrictVenue[]
  waypoint?: { x: number; z: number; label: string } | null
}) {
  const canvasRef = useRef<HTMLCanvasElement>(null)
  const positionRef = useRef<HTMLSpanElement>(null)
  const staticLayer = useRef<HTMLCanvasElement | null>(null)
  const layout = useMemo(() => mapLayout(colliders, rooms), [colliders, rooms])

  // The layout only changes when home geometry changes; redraw it once, not per frame.
  useEffect(() => {
    if (!layout) {
      staticLayer.current = null
      return
    }
    const off = document.createElement('canvas')
    off.width = MAP_SIZE
    off.height = MAP_SIZE
    const ctx = off.getContext('2d')
    if (!ctx) return
    ctx.fillStyle = 'var(--ory-panel)'
    ctx.fillRect(0, 0, MAP_SIZE, MAP_SIZE)
    ctx.lineJoin = 'round'
    rooms.forEach((r, i) => {
      const b = roomBounds(r)
      const discovered = isRoomDiscovered(visitedRooms, r.room_id, currentRoomId)
      ctx.fillStyle = discovered ? 'rgba(96, 165, 250, 0.10)' : 'rgba(71, 85, 105, 0.10)'
      traceRoom(ctx, r, layout)
      ctx.fill()
      ctx.strokeStyle = discovered ? 'rgba(148, 163, 184, 0.45)' : 'rgba(100, 116, 139, 0.22)'
      ctx.lineWidth = 1
      ctx.stroke()
      ctx.fillStyle = discovered ? 'var(--ory-muted)' : '#6b665d'
      ctx.font = '9px system-ui, sans-serif'
      ctx.textAlign = 'center'
      ctx.fillText(discovered ? roomLabel(r, i) : '?', layout.tx((b.minX + b.maxX) / 2), layout.tz((b.minZ + b.maxZ) / 2))
    })
    ctx.lineCap = 'round'
    ctx.strokeStyle = 'var(--ory-muted)'
    for (const c of colliders) {
      if (c.r < 0.06) continue
      ctx.lineWidth = Math.max(2, c.r * 2 * layout.scale)
      ctx.beginPath()
      ctx.moveTo(layout.tx(c.ax), layout.tz(c.az))
      ctx.lineTo(layout.tx(c.bx), layout.tz(c.bz))
      ctx.stroke()
    }
    staticLayer.current = off
  }, [colliders, rooms, layout, visitedRooms, currentRoomId])

  // Only the player marker, GPS waypoint, and status text change per frame.
  useEffect(() => {
    const canvas = canvasRef.current
    const ctx = canvas?.getContext('2d')
    if (!canvas || !ctx || !layout) return
    let raf = 0
    let lastText = 0
    const draw = (now: number) => {
      ctx.clearRect(0, 0, MAP_SIZE, MAP_SIZE)
      if (staticLayer.current) ctx.drawImage(staticLayer.current, 0, 0)
      const p = playerRef.current
      const room = rooms.find(r => r.room_id === currentRoomId) ?? roomAt(rooms, p.position.x, p.position.z)
      if (room) {
        ctx.fillStyle = 'rgba(59, 130, 246, 0.18)'
        traceRoom(ctx, room, layout)
        ctx.fill()
      }
      for (const v of venues) {
        const vx = Math.max(4, Math.min(MAP_SIZE - 4, layout.tx(v.position.x)))
        const vz = Math.max(4, Math.min(MAP_SIZE - 4, layout.tz(v.position.z)))
        ctx.fillStyle = `#${v.accent.toString(16).padStart(6, '0')}`
        ctx.fillRect(vx - 3, vz - 3, 6, 6)
      }
      const px = Math.max(0, Math.min(MAP_SIZE, layout.tx(p.position.x)))
      const pz = Math.max(0, Math.min(MAP_SIZE, layout.tz(p.position.z)))
      if (waypoint) {
        const wx = Math.max(5, Math.min(MAP_SIZE - 5, layout.tx(waypoint.x)))
        const wz = Math.max(5, Math.min(MAP_SIZE - 5, layout.tz(waypoint.z)))
        ctx.save()
        ctx.setLineDash([4, 3])
        ctx.strokeStyle = '#d8b98a'
        ctx.lineWidth = 1.5
        ctx.beginPath()
        ctx.moveTo(px, pz)
        ctx.lineTo(wx, wz)
        ctx.stroke()
        ctx.restore()
        ctx.fillStyle = '#d8b98a'
        ctx.beginPath()
        ctx.arc(wx, wz, 4 + Math.sin(now / 250) * 1.2, 0, Math.PI * 2)
        ctx.fill()
      }
      const fx = -Math.sin(p.yaw), fz = -Math.cos(p.yaw) // yaw 0 looks down -Z
      ctx.strokeStyle = '#b86f6f'
      ctx.lineWidth = 2
      ctx.beginPath()
      ctx.moveTo(px, pz)
      ctx.lineTo(Math.max(0, Math.min(MAP_SIZE, px + fx * 12)), Math.max(0, Math.min(MAP_SIZE, pz + fz * 12)))
      ctx.stroke()
      ctx.fillStyle = '#c75c5c'
      ctx.beginPath()
      ctx.arc(px, pz, 4, 0, Math.PI * 2)
      ctx.fill()
      if (now - lastText > 150 && positionRef.current) {
        const name = room ? roomLabel(room, rooms.indexOf(room)) : 'District'
        positionRef.current.textContent = `X ${p.position.x.toFixed(1)} · Z ${p.position.z.toFixed(1)} · ${name}`
        lastText = now
      }
      raf = requestAnimationFrame(draw)
    }
    raf = requestAnimationFrame(draw)
    return () => cancelAnimationFrame(raf)
  }, [colliders, rooms, playerRef, layout, currentRoomId, venues, waypoint])

  const discoveredCount = rooms.filter(room => isRoomDiscovered(visitedRooms, room.room_id, currentRoomId)).length
  return (
    <div role="region" aria-label="Minimap" style={{ ...panel, position: 'absolute', top: 12, right: 12, padding: 4 }}>
      <canvas ref={canvasRef} width={MAP_SIZE} height={MAP_SIZE} role="img"
        aria-label={`Minimap: ${discoveredCount} of ${rooms.length} rooms discovered`} />
      {!layout && <div style={{ position: 'absolute', inset: 4, display: 'grid', placeItems: 'center', fontSize: '0.75rem', textAlign: 'center' }}>
        No rooms detected yet
      </div>}
      <span ref={positionRef} role="status" aria-label="Player position"
        style={{ display: 'block', padding: '2px 4px', fontFamily: 'ui-monospace, monospace', fontSize: '0.68rem' }}>
        X 0.0 · Z 0.0 · outside
      </span>
    </div>
  )
}

/** F3: coordinates, room, perspective and movement mode. */
export function CoordsOverlay({ playerRef, rooms, perspective, blocked }: {
  playerRef: MutableRefObject<PlayerState>
  rooms: HudRoom[]
  perspective: 'first' | 'third'
  blocked: boolean
}) {
  const [text, setText] = useState('')
  useEffect(() => {
    const tick = () => {
      const p = playerRef.current
      const room = roomAt(rooms, p.position.x, p.position.z)
      const yaw = ((((-p.yaw * 180) / Math.PI) % 360) + 360) % 360
      const movement = p.crouching ? 'crouching' : p.sprinting ? 'sprinting' : !p.onGround ? 'airborne' : 'walking'
      setText(`XYZ ${p.position.x.toFixed(2)} / ${p.position.y.toFixed(2)} / ${p.position.z.toFixed(2)}\n` +
        `Room: ${room ? roomLabel(room, rooms.indexOf(room)) : 'outside'}\n` +
        `View: ${perspective}-person · Mode: ${blocked ? 'paused' : movement} · Facing ${yaw.toFixed(0)}°`)
    }
    tick()
    const id = setInterval(tick, 150)
    return () => clearInterval(id)
  }, [playerRef, rooms, perspective, blocked])
  return (
    <div role="status" aria-label="Coordinates" style={{ ...panel, position: 'absolute', top: 44, left: 12, padding: '0.3rem 0.7rem', fontFamily: 'ui-monospace, monospace', fontSize: '0.75rem', whiteSpace: 'pre-line' }}>
      {text}
    </div>
  )
}

interface InteractionPrompt {
  id: string
  label: string
}

export function StationPrompt({ playerRef, furniture, selectedFurnitureId, resourceNodes = [], craftingStations = [], venues = [], ridingCruiser = false, npcs = [], onNpcHint }: {
  playerRef: MutableRefObject<PlayerState>
  furniture: FurnitureItem[]
  selectedFurnitureId: string | null
  resourceNodes?: ResourceNode[]
  craftingStations?: CraftingStation[]
  venues?: readonly DistrictVenue[]
  ridingCruiser?: boolean
  npcs?: readonly NpcPresence[]
  onNpcHint?: (npcId: string | null) => void
}) {
  const [prompt, setPrompt] = useState<InteractionPrompt | null>(null)

  useEffect(() => {
    const tick = () => {
      const position = playerRef.current.position
      const resource = nearestResourceNode(position, resourceNodes)
      const station: StationTarget | null = nearestStation(position, furniture)
      const near = nearestFurniture(position, furniture)
      const candidates: Array<InteractionPrompt & { distance: number }> = []
      if (resource) {
        candidates.push({
          id: `resource:${resource.node_id}`,
          label: `Collect ${resourceLabel(resource.resource_id)}`,
          distance: Math.hypot(resource.position.x - position.x, resource.position.z - position.z),
        })
      }
      const stationIds = new Set<string>()
      if (station) {
        stationIds.add(station.item.id)
        candidates.push({
          id: `station:${station.item.id}:${station.station.kind}`,
          label: station.station.label,
          distance: station.distance,
        })
      }
      // The explicitly selected item must be interactable even when another
      // station is nearer: otherwise placing a wardrobe next to a starter lamp
      // silently loses the wardrobe prompt. Keep it within a reachable radius.
      if (selectedFurnitureId && !stationIds.has(selectedFurnitureId)) {
        const selectedItem = furniture.find(item => item.id === selectedFurnitureId)
        const selectedStation = selectedItem ? stationForFurniture(selectedItem) : null
        const distance = selectedItem
          ? Math.hypot(selectedItem.mesh.position.x - position.x, selectedItem.mesh.position.z - position.z)
          : Number.POSITIVE_INFINITY
        if (selectedItem && selectedStation && distance <= 4) {
          candidates.push({
            id: `station:${selectedItem.id}:${selectedStation.kind}`,
            label: selectedStation.label,
            distance,
          })
        }
      }
      const craftingStation = nearestCraftingStation(position, craftingStations)
      if (craftingStation) {
        candidates.push({
          id: `crafting-station:${craftingStation.station.station_id}`,
          label: STATION_DEFINITIONS[craftingStation.station.station]?.label ?? craftingStation.station.station,
          distance: craftingStation.distance,
        })
      }
      if (near) {
        candidates.push({
          id: `furniture:${near.item.id}`,
          label: interactionLabelForFurniture(near.item, selectedFurnitureId),
          distance: near.distance,
        })
      }
      const venue = nearestVenue(position, venues, 5.2)
      if (venue) {
        candidates.push({
          id: `venue:${venue.venue.id}`,
          label: `Visit ${venue.venue.label}`,
          distance: venue.distance,
        })
      }
      const cruiserDist = Math.hypot(CRUISER_DOCK_POSITION.x - position.x, CRUISER_DOCK_POSITION.z - position.z)
      if (!ridingCruiser && cruiserDist <= 3.5) {
        candidates.push({
          id: 'cruiser:dock',
          label: 'Ride Personal Cruiser',
          distance: cruiserDist,
        })
      }
      const npc = nearestNpc(position, npcs, 2.4)
      if (npc) {
        candidates.push({
          id: `npc:${npc.npc_id}`,
          label: `Talk to ${npc.name}`,
          distance: Math.hypot(npc.target[0] - position.x, npc.target[2] - position.z),
        })
        onNpcHint?.(npc.npc_id)
      } else {
        onNpcHint?.(null)
      }
      // An explicitly selected furniture item wins over incidental proximity:
      // after placing a wardrobe, its station must be the prompt even when a
      // starter object is closer. Otherwise nearest-in-world order applies.
      const selectedRank = (candidate: InteractionPrompt) =>
        selectedFurnitureId && candidate.id.includes(selectedFurnitureId) ? 0 : 1
      candidates.sort((a, b) => selectedRank(a) - selectedRank(b) || a.distance - b.distance)
      const next: InteractionPrompt | null = candidates[0]
        ? { id: candidates[0].id, label: candidates[0].label }
        : null
      setPrompt(prev => {
        if (!next && !prev) return prev
        if (next && prev && next.id === prev.id && next.label === prev.label) return prev
        return next
      })
    }
    tick()
    const id = setInterval(tick, 150)
    return () => clearInterval(id)
  }, [craftingStations, furniture, playerRef, resourceNodes, selectedFurnitureId, venues, ridingCruiser, npcs, onNpcHint])

  if (!prompt) return null
  return (
    <div role="status" aria-label="Station prompt"
      style={{ ...panel, position: 'absolute', bottom: 96, left: '50%', transform: 'translateX(-50%)', padding: '0.35rem 0.8rem', fontSize: '0.8rem' }}>
      <strong>E</strong> · {prompt.label}
    </div>
  )
}

/** I: assign, filter, transfer, clear, move and place items. Mouse and keyboard both work here. */
export function InventoryPanel({ selectedSlot, inventory, storage, ownedMallItems, onAssign, onAssignItem, onSelectSlot, onClearSlot, onClearStorageSlot, onRemoveOne, onMoveSlot, onMoveStorageSlot, onTransferToStorage, onTransferToHotbar, onPlace, onBuild, onClose, saveStatus, inventoryReady = true }: {
  selectedSlot: number
  inventory: InventorySlot[]
  storage: InventorySlot[]
  ownedMallItems?: Array<{ id: string; name: string; image?: string; category?: string; subcategory?: string; destination?: string; owned_qty: number; price: number; storeId: string }>
  onAssign: (id: string) => void
  onAssignItem?: (item: any) => void
  onSelectSlot: (slot: number) => void
  onClearSlot: (slot: number) => void
  onClearStorageSlot: (slot: number) => void
  onRemoveOne: (slot: number) => void
  onMoveSlot: (from: number, to: number) => void
  onMoveStorageSlot: (from: number, to: number) => void
  onTransferToStorage: (from: number, to: number) => void
  onTransferToHotbar: (from: number, to: number) => void
  onPlace: () => void
  onBuild: () => void
  onClose: () => void
  saveStatus?: string
  /** False until the saved inventory has loaded; catalogue edits are disabled. */
  inventoryReady?: boolean
}) {
  const [query, setQuery] = useState('')
  const [category, setCategory] = useState<InventoryCategory | 'all'>('all')
  const [selectedStorageSlot, setSelectedStorageSlot] = useState(0)
  const btn = (active: boolean) => ({
    padding: '0.5rem', borderRadius: 8, border: `1px solid ${active ? 'var(--ory-gold)' : 'var(--ory-line-strong)'}`,
    background: active ? 'rgba(216, 185, 138, 0.28)' : 'rgba(255,255,255,0.05)',
    color: 'var(--ory-text)', cursor: 'pointer',
  } as const)
  const entries = useMemo(
    () => catalogItems().filter(entry => matchesInventoryFilter({
      id: entry.id, label: entry.label, icon: entry.icon, category: entry.category,
      quantity: 1, placeable: entry.placeable, source: entry.source, metadata: {},
    }, category, query)),
    [category, query],
  )
  const selected = inventory[selectedSlot]
  const stored = storage[selectedStorageSlot]
  const ref = useRef<HTMLDivElement>(null)
  useFocusTrap(ref)

  const readDrop = (event: DragEvent) => {
    const raw = event.dataTransfer.getData('text/plain')
    const [area, index] = raw.split(':')
    return { area, index: Number(index) }
  }

  return (
    <div ref={ref} role="dialog" aria-modal="true" aria-label="Inventory" tabIndex={-1}
      onKeyDown={e => {
        if (e.target instanceof HTMLInputElement || e.target instanceof HTMLSelectElement || e.target instanceof HTMLTextAreaElement) return
        if (e.key === 'ArrowLeft') { e.preventDefault(); onSelectSlot(selectedSlot - 1) }
        else if (e.key === 'ArrowRight') { e.preventDefault(); onSelectSlot(selectedSlot + 1) }
        else if (e.key === 'Delete' || e.key === 'Backspace') { e.preventDefault(); onClearSlot(selectedSlot) }
      }}
      style={{ ...panel, position: 'absolute', top: '50%', left: '50%', transform: 'translate(-50%, -50%)', padding: '1rem', width: 'min(780px, 94%)', maxHeight: '88vh', overflow: 'auto' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
        <strong>Inventory</strong>
        <button onClick={onClose} style={{ background: 'none', border: 'none', color: 'var(--ory-muted)', cursor: 'pointer' }} aria-label="Close inventory">✕</button>
      </div>
      <p role="status" aria-label="Selected item" style={{ color: 'var(--ory-muted)', fontSize: '0.8rem', margin: '4px 0 10px' }}>
        Selected: {selected?.id ?? 'empty'} · slot {selectedSlot + 1}
        {selected ? ` · ${selected.label} ×${selected.quantity} · ${selected.category}${selected.source ? ` · from ${selected.source}` : ''}` : ''}
        {saveStatus ? ` · ${saveStatus}` : ''}
      </p>
      {selected && Object.keys(selected.metadata).length > 0 && (
        <p style={{ color: 'var(--ory-dim)', fontSize: '0.7rem', margin: '-4px 0 8px' }}>
          {Object.entries(selected.metadata).slice(0, 3).map(([key, value]) => `${key}: ${value}`).join(' · ')}
        </p>
      )}
      <div style={{ display: 'grid', gridTemplateColumns: 'minmax(220px, 0.85fr) minmax(360px, 1.15fr)', gap: 12 }}>
        <section aria-label="Item catalogue">
          {!inventoryReady && <p role="status" style={{ color: 'var(--ory-warn)', fontSize: '0.75rem' }}>Loading your inventory…</p>}
          <input aria-label="Search items" value={query} onChange={e => setQuery(e.target.value)} placeholder="Search items"
            style={{ width: '100%', boxSizing: 'border-box', padding: '0.4rem 0.6rem', borderRadius: 6, border: '1px solid var(--ory-line-strong)', background: 'var(--ory-panel)', color: 'var(--ory-text)' }} />
          <select aria-label="Item category" value={category} onChange={e => setCategory(e.target.value as InventoryCategory | 'all')}
            style={{ width: '100%', marginTop: 6, padding: '0.4rem 0.6rem', borderRadius: 6, border: '1px solid var(--ory-line-strong)', background: 'var(--ory-panel)', color: 'var(--ory-text)' }}>
            <option value="all">All categories</option>
            {INVENTORY_CATEGORIES.map(value => <option key={value} value={value}>{value}</option>)}
          </select>
          <div role="region" aria-label="Catalogue items" style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(96px, 1fr))', gap: 6, maxHeight: 260, overflow: 'auto', marginTop: 8 }}>
            {entries.map(entry => (
              <button key={entry.id} onClick={() => onAssign(entry.id)} title={entry.label} aria-label={`Add ${entry.id} to slot`}
                disabled={!inventoryReady}
                aria-pressed={selected?.id === entry.id} style={btn(selected?.id === entry.id)}>
                <div style={{ fontSize: '1.3rem' }}>{entry.icon}</div>
                <div style={{ fontSize: '0.68rem' }}>{entry.label}</div>
                <div style={{ fontSize: '0.6rem', color: 'var(--ory-dim)' }}>{entry.category}</div>
              </button>
            ))}
            {entries.length === 0 && <p style={{ color: 'var(--ory-muted)', fontSize: '0.75rem', gridColumn: '1 / -1' }}>No items match this filter.</p>}
          </div>
          {ownedMallItems && ownedMallItems.length > 0 && (
            <div style={{ marginTop: 10 }}>
              <div style={{ color: 'var(--ory-muted)', fontSize: '0.72rem', marginBottom: 4 }}>Owned mall purchases ({ownedMallItems.length})</div>
              <div role="region" aria-label="Owned mall purchases" style={{ display: 'grid', gap: 6, maxHeight: 180, overflow: 'auto' }}>
                {ownedMallItems.map(item => (
                  <div key={item.id} style={{ display: 'grid', gridTemplateColumns: '44px 1fr auto', gap: 8, alignItems: 'center', border: '1px solid rgba(255,255,255,0.08)', borderRadius: 8, padding: 6 }}>
                    {item.image ? <img src={item.image} alt={item.name} style={{ width: 44, height: 44, objectFit: 'cover', borderRadius: 6 }} /> : <div style={{ width: 44, height: 44, borderRadius: 6, background: '#222' }} />}
                    <div style={{ minWidth: 0 }}>
                      <div style={{ fontSize: '0.78rem', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>{item.name}</div>
                      <div style={{ fontSize: '0.64rem', color: 'var(--ory-muted)' }}>{item.destination || item.category} · owned {item.owned_qty}</div>
                    </div>
                    {onAssignItem && item.destination === 'batisse' && (
                      <button style={btn(false)} onClick={() => onAssignItem(item)} aria-label={`Add ${item.name} to inventory`}>Add</button>
                    )}
                  </div>
                ))}
              </div>
            </div>
          )}
        </section>
        <section aria-label="Owned items">
          <div style={{ color: 'var(--ory-muted)', fontSize: '0.72rem', marginBottom: 4 }}>
            Hotbar (arrows move slots, Delete clears, 1–9 select; placing consumes one):
          </div>
          <div role="region" aria-label="Hotbar slots" style={{ display: 'grid', gridTemplateColumns: 'repeat(9, 1fr)', gap: 4 }}>
            {inventory.slice(0, HOTBAR_SIZE).map((item, i) => (
              <button key={i} aria-label={`Inventory slot ${i + 1}${item ? `: ${item.id}` : ': empty'}`} title={item ? `${item.label} ×${item.quantity}` : 'empty'}
                onClick={() => onSelectSlot(i)}
                onContextMenu={e => { e.preventDefault(); onClearSlot(i) }}
                draggable
                onDragStart={e => e.dataTransfer.setData('text/plain', `hotbar:${i}`)}
                onDragOver={e => e.preventDefault()}
                onDrop={e => {
                  e.preventDefault()
                  const { area, index } = readDrop(e)
                  if (area === 'storage') onTransferToHotbar(index, i)
                  else if (area === 'hotbar') onMoveSlot(index, i)
                }}
                style={{ ...btn(i === selectedSlot), position: 'relative', fontSize: '1rem', padding: '0.35rem 0' }}>
                {item ? item.icon : '·'}
                {item && item.quantity > 1 && <sup style={{ position: 'absolute', top: 0, right: 2, fontSize: '0.6rem' }}>×{item.quantity}</sup>}
                <span style={{ display: 'block', fontSize: '0.6rem' }}>{i + 1}</span>
              </button>
            ))}
          </div>
          <div style={{ color: 'var(--ory-muted)', fontSize: '0.72rem', margin: '10px 0 4px' }}>
            Storage ({storage.filter(Boolean).length}/{STORAGE_SIZE}):
          </div>
          <div role="region" aria-label="Storage slots" style={{ display: 'grid', gridTemplateColumns: 'repeat(8, 1fr)', gap: 4 }}>
            {storage.slice(0, STORAGE_SIZE).map((item, i) => (
              <button key={i} aria-label={`Storage slot ${i + 1}${item ? `: ${item.id}` : ': empty'}`} title={item ? `${item.label} ×${item.quantity}` : 'empty'}
                onClick={() => setSelectedStorageSlot(i)}
                onContextMenu={e => { e.preventDefault(); onClearStorageSlot(i) }}
                draggable
                onDragStart={e => e.dataTransfer.setData('text/plain', `storage:${i}`)}
                onDragOver={e => e.preventDefault()}
                onDrop={e => {
                  e.preventDefault()
                  const { area, index } = readDrop(e)
                  if (area === 'hotbar') onTransferToStorage(index, i)
                  else if (area === 'storage') onMoveStorageSlot(index, i)
                }}
                style={{ ...btn(i === selectedStorageSlot), position: 'relative', fontSize: '0.9rem', padding: '0.3rem 0' }}>
                {item ? item.icon : '·'}
                {item && item.quantity > 1 && <sup style={{ position: 'absolute', top: 0, right: 2, fontSize: '0.55rem' }}>×{item.quantity}</sup>}
              </button>
            ))}
          </div>
          <div style={{ display: 'flex', gap: 6, marginTop: 8, flexWrap: 'wrap' }}>
            <button onClick={() => onTransferToStorage(selectedSlot, selectedStorageSlot)} style={btn(false)} disabled={!selected}>Move to storage</button>
            <button onClick={() => onTransferToHotbar(selectedStorageSlot, selectedSlot)} style={btn(false)} disabled={!stored}>Take from storage</button>
            <button onClick={() => onRemoveOne(selectedSlot)} style={btn(false)} disabled={!selected}>Remove one</button>
            <button onClick={() => onPlace()} style={btn(false)} disabled={!selected?.placeable}>Quick place (F)</button>
            <button onClick={onBuild} style={btn(false)} disabled={!selected?.placeable}>Build preview (B)</button>
            <button onClick={() => onClearSlot(selectedSlot)} style={btn(false)} disabled={!selected}>Clear slot</button>
          </div>
          {!selected && <p style={{ color: 'var(--ory-dim)', fontSize: '0.72rem', marginTop: 8 }}>Select a catalogue item to add it to the current slot.</p>}
        </section>
      </div>
    </div>
  )
}

/** O: room functions, exploration progress and world simulation. */
export function WorldOverview({ rooms, currentRoomId, visitedRooms, assignments, weather, hour, nextRoomId, season, wind, doorStates, windowStates, npcs, npcDialogue, identityProgress, harmony, commissions, onSelectTitle, onAcceptCommission, onClaimCommission, onDismissCommission, onAssignFunction, onWeather, onSeason, onWind, onDoor, onWindow, onNpcTalk, onNpcEnabled, onNpcDestination, onClose }: {
  rooms: HudRoom[]
  currentRoomId?: string | null
  visitedRooms: readonly string[]
  assignments: RoomAssignments
  weather: Weather
  hour: number
  nextRoomId: string | null
  season: WorldSeason
  wind: number
  doorStates: Record<string, boolean>
  windowStates: Record<string, boolean>
  npcs: readonly NpcOverviewItem[]
  npcDialogue: string | null
  identityProgress: IdentityProgress | null
  harmony?: WorldHarmonyState | null
  commissions?: readonly Commission[]
  onSelectTitle?: (title: string) => void
  onAcceptCommission?: (commissionId: string) => void
  onClaimCommission?: (commissionId: string) => void
  onDismissCommission?: (commissionId: string) => void
  onAssignFunction: (roomId: string, fn: string | null) => void
  onWeather: (weather: Weather) => void
  onSeason: (season: WorldSeason) => void
  onWind: (wind: number) => void
  onDoor: (roomId: string, open: boolean) => void
  onWindow: (roomId: string) => void
  onNpcTalk: (npcId: string) => void
  onNpcEnabled: (npcId: string, enabled: boolean) => void
  onNpcDestination: (npcId: string, destinationId: VenueId | null) => void
  onClose: () => void
}) {
  const btn = (active: boolean) => ({
    padding: '0.4rem 0.7rem', borderRadius: 8, border: `1px solid ${active ? 'var(--ory-gold)' : 'var(--ory-line-strong)'}`,
    background: active ? 'rgba(216, 185, 138, 0.28)' : 'rgba(255,255,255,0.05)',
    color: 'var(--ory-text)', cursor: 'pointer',
  } as const)
  const progress = explorationProgress(rooms.map(room => room.room_id), visitedRooms)
  const current = rooms.find(room => room.room_id === currentRoomId) ?? null
  const next = rooms.find(room => room.room_id === nextRoomId) ?? null
  const summary = simulationForRoom(current?.room_function, hour)
  const ref = useRef<HTMLDivElement>(null)
  useFocusTrap(ref)
  return (
    <div ref={ref} role="dialog" aria-modal="true" aria-label="World overview" tabIndex={-1}
      style={{ ...panel, position: 'absolute', top: '50%', left: '50%', transform: 'translate(-50%, -50%)', padding: '1rem', width: 'min(720px, 94%)', maxHeight: '88vh', overflow: 'auto' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
        <strong>World overview</strong>
        <button onClick={onClose} style={{ background: 'none', border: 'none', color: 'var(--ory-muted)', cursor: 'pointer' }} aria-label="Close world overview">✕</button>
      </div>
      <section aria-label="Exploration progress" style={{ marginTop: 10 }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '0.78rem', color: 'var(--ory-muted)' }}>
          <span>Rooms discovered: {progress.visited}/{progress.total}</span>
          <span>{progress.percent}%</span>
        </div>
        <div role="progressbar" aria-label="Rooms discovered" aria-valuenow={progress.percent} aria-valuemin={0} aria-valuemax={100}
          style={{ height: 8, borderRadius: 4, marginTop: 4, background: 'rgba(255,255,255,0.08)', overflow: 'hidden' }}>
          <div style={{ height: '100%', width: `${progress.percent}%`, background: 'var(--ory-gold)' }} />
        </div>
        <p role="status" aria-label="Next room" style={{ color: 'var(--ory-muted)', fontSize: '0.75rem', margin: '8px 0 0' }}>
          {next ? `Suggested next: ${next.room_name || functionLabel(next.room_function) || next.room_id}` : 'Every reachable room has been discovered.'}
        </p>
      </section>
      <section aria-label="World simulation" style={{ marginTop: 12, padding: 10, background: 'var(--ory-panel)', borderRadius: 8 }}>
        <strong>{summary.icon} {current ? current.room_name || functionLabel(current.room_function) : 'Outside'} · {formatWorldHour(hour)}</strong>
        <div style={{ color: 'var(--ory-muted)', fontSize: '0.78rem', marginTop: 4 }}>
          {summary.label} · {summary.activity} · {weatherIcon(weather)} {weather}
        </div>
        <label style={{ display: 'flex', gap: 8, alignItems: 'center', marginTop: 8, fontSize: '0.78rem' }}>
          Weather
          <select aria-label="World weather" value={weather} onChange={e => onWeather(e.target.value as Weather)}
            style={{ padding: '0.3rem 0.6rem', borderRadius: 6, border: '1px solid var(--ory-line-strong)', background: 'var(--ory-panel)', color: 'var(--ory-text)' }}>
            <option value="clear">Clear</option>
            <option value="cloudy">Cloudy</option>
            <option value="rain">Rain</option>
          </select>
          <select aria-label="World season" value={season} onChange={e => onSeason(e.target.value as WorldSeason)}
            style={{ padding: '0.3rem 0.6rem', borderRadius: 6, border: '1px solid var(--ory-line-strong)', background: 'var(--ory-panel)', color: 'var(--ory-text)' }}>
            <option value="spring">Spring</option>
            <option value="summer">Summer</option>
            <option value="autumn">Autumn</option>
            <option value="winter">Winter</option>
          </select>
        </label>
        <label style={{ display: 'flex', gap: 8, alignItems: 'center', marginTop: 8, fontSize: '0.78rem' }}>
          Wind {Math.round(wind * 100)}%
          <input aria-label="World wind" type="range" min={0} max={1} step={0.05} value={wind} onChange={e => onWind(Number(e.target.value))} />
        </label>
      </section>
      <section aria-label="Room openings" style={{ marginTop: 12 }}>
        <div style={{ color: 'var(--ory-muted)', fontSize: '0.75rem', marginBottom: 6 }}>Doors and windows persist with your world.</div>
        {rooms.length === 0 && <p style={{ color: 'var(--ory-muted)', fontSize: '0.75rem' }}>Build a home to manage its openings.</p>}
        {rooms.slice(0, 8).map(room => (
          <div key={room.room_id} role="group" aria-label={`Openings for ${roomLabel(room, rooms.indexOf(room))}`}
            style={{ display: 'flex', flexWrap: 'wrap', gap: 6, alignItems: 'center', padding: '0.3rem 0', borderBottom: '1px solid var(--ory-line)', fontSize: '0.78rem' }}>
            <span style={{ minWidth: 140 }}>{roomLabel(room, rooms.indexOf(room))}{room.room_id === currentRoomId ? ' · here' : ''}</span>
            <button style={btn(doorStates[room.room_id] === false)} onClick={() => onDoor(room.room_id, doorStates[room.room_id] === false)}
              aria-label={`${doorStates[room.room_id] === false ? 'Open' : 'Close'} door for ${roomLabel(room, rooms.indexOf(room))}`}>
              Door {doorStates[room.room_id] === false ? 'closed' : 'open'}
            </button>
            <button style={btn(windowStates[room.room_id] === true)} onClick={() => onWindow(room.room_id)}
              aria-label={`${windowStates[room.room_id] === true ? 'Close' : 'Open'} window for ${roomLabel(room, rooms.indexOf(room))}`}>
              Window {windowStates[room.room_id] === true ? 'open' : 'closed'}
            </button>
          </div>
        ))}
      </section>
      <section aria-label="World inhabitants" style={{ marginTop: 12 }}>
        <div style={{ color: 'var(--ory-muted)', fontSize: '0.75rem', marginBottom: 6 }}>Inhabitants follow hourly schedules and remember conversations.</div>
        {npcs.map(npc => (
          <div key={npc.npc_id} role="group" aria-label={`Inhabitant ${npc.name}`}
            style={{ display: 'flex', flexWrap: 'wrap', gap: 8, alignItems: 'center', padding: '0.35rem 0', borderBottom: '1px solid var(--ory-line)', fontSize: '0.78rem' }}>
            <label style={{ display: 'flex', gap: 5, alignItems: 'center' }}>
              <input type="checkbox" aria-label={`${npc.name} present`} checked={npc.enabled}
                onChange={e => onNpcEnabled(npc.npc_id, e.target.checked)} />
              <span><strong>{npc.name}</strong> · {npc.role} · {npc.activity}</span>
            </label>
            <button disabled={!npc.enabled}
              style={{ ...btn(false), cursor: npc.enabled ? 'pointer' : 'not-allowed', opacity: npc.enabled ? 1 : 0.5 }}
              onClick={() => onNpcTalk(npc.npc_id)} aria-label={`Talk to ${npc.name}`}>Talk</button>
            <label style={{ color: 'var(--ory-muted)' }}>Destination
              <select aria-label={`${npc.name} destination`} value={npc.destination_id ?? ''}
                disabled={!npc.enabled} onChange={event => onNpcDestination(npc.npc_id, (event.target.value || null) as VenueId | null)}
                style={{ marginLeft: 6, padding: '0.25rem', background: 'var(--ory-panel)', color: 'var(--ory-text)', border: '1px solid var(--ory-line-strong)', borderRadius: 6 }}>
                <option value="">Scheduled room</option>
                {DISTRICT_VENUES.map(venue => <option key={venue.id} value={venue.id}>{venue.label}</option>)}
              </select>
            </label>
            {npc.navigation && <span role="status" aria-label={`${npc.name} navigation`}
              data-state={npc.navigation.state} data-location={npc.navigation.locationId}
              data-position={npc.navigation.position.map(value => value.toFixed(1)).join(',')}>
              {npc.navigation.state} · {npc.navigation.locationId} → {npc.navigation.destinationId}
            </span>}
            {npc.history?.length ? (
              <span style={{ color: 'var(--ory-dim)', fontSize: '0.72rem', flexBasis: '100%' }}>
                Last: {npc.history[npc.history.length - 1].reply}
              </span>
            ) : null}
          </div>
        ))}
        {npcDialogue && <p role="status" aria-label="Conversation reply" style={{ marginTop: 8, color: 'var(--ory-text)', fontSize: '0.78rem' }}>{npcDialogue}</p>}
      </section>
      <section aria-label="Creativity progress" style={{ marginTop: 12 }}>
        <strong>Creativity progress</strong>
        {!identityProgress && <p style={{ color: 'var(--ory-muted)', fontSize: '0.75rem' }}>Progress could not be loaded.</p>}
        {identityProgress && (
          <>
            <div style={{ color: 'var(--ory-muted)', fontSize: '0.75rem', marginTop: 4 }}>
              {Object.entries(identityProgress.counts).map(([key, value]) => `${key.replaceAll('_', ' ')}: ${value}`).join(' · ')}
            </div>
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, marginTop: 6 }}>
              {identityProgress.achievements.map(achievement => (
                <span key={achievement.id} aria-label={`Achievement ${achievement.label}`}
                  style={{ padding: '0.2rem 0.5rem', borderRadius: 999, fontSize: '0.7rem', border: `1px solid ${achievement.unlocked ? 'var(--ory-success)' : 'var(--ory-line-strong)'}`, color: achievement.unlocked ? 'var(--ory-success)' : 'var(--ory-dim)' }}>
                  {achievement.unlocked ? '✓ ' : ''}{achievement.label}
                </span>
              ))}
            </div>
            {identityProgress.mastery && (
              <div style={{ marginTop: 10, padding: 10, borderRadius: 8, background: 'var(--ory-panel)', border: '1px solid var(--ory-line)' }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                  <strong style={{ fontSize: '0.82rem' }}>
                    Lifestyle Mastery · Lv {identityProgress.mastery.global_level} ({identityProgress.mastery.global_xp} XP)
                  </strong>
                  {onSelectTitle && identityProgress.mastery.unlocked_titles.length > 0 && (
                    <select aria-label="Active mastery title" value={identityProgress.mastery.active_title}
                      onChange={e => onSelectTitle(e.target.value)}
                      style={{ padding: '0.25rem 0.5rem', borderRadius: 6, border: '1px solid var(--ory-line-strong)', background: 'var(--ory-panel)', color: 'var(--ory-text)', fontSize: '0.74rem' }}>
                      {identityProgress.mastery.unlocked_titles.map(title => (
                        <option key={title} value={title}>{title}</option>
                      ))}
                    </select>
                  )}
                </div>
                <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(120px, 1fr))', gap: 6, marginTop: 8 }}>
                  {Object.entries(identityProgress.mastery.pillars).map(([pillar, stats]) => (
                    <div key={pillar} style={{ padding: '0.35rem 0.5rem', borderRadius: 6, background: 'var(--ory-panel)', border: '1px solid var(--ory-line)', fontSize: '0.72rem' }}>
                      <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                        <span style={{ textTransform: 'capitalize' }}>{pillar}</span>
                        <span>Lv {stats.level}</span>
                      </div>
                      <div style={{ color: 'var(--ory-muted)', fontSize: '0.68rem' }}>{stats.xp}/{stats.next_level_xp} XP</div>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </>
        )}
      </section>
      {commissions && commissions.length > 0 && (
        <section aria-label="Commissions" style={{ marginTop: 12 }}>
          <strong>Luna & Inhabitant Commissions</strong>
          <div style={{ display: 'grid', gap: 6, marginTop: 6 }}>
            {commissions.map(item => (
              <div key={item.commission_id} style={{ padding: 8, borderRadius: 8, background: 'var(--ory-panel)', border: '1px solid var(--ory-line)', fontSize: '0.76rem' }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', gap: 8, alignItems: 'center' }}>
                  <span><strong>{item.title}</strong> · {item.giver_id}</span>
                  <span style={{ color: item.status === 'ready' ? 'var(--ory-success)' : 'var(--ory-muted)' }}>{item.status}</span>
                </div>
                <div style={{ color: 'var(--ory-text)', marginTop: 4 }}>{item.prompt}</div>
                <div style={{ color: 'var(--ory-muted)', fontSize: '0.7rem', marginTop: 4 }}>{formatCommissionReward(item.rewards)}</div>
                <div style={{ display: 'flex', gap: 6, marginTop: 6 }}>
                  {item.status === 'offered' && onAcceptCommission && (
                    <button style={btn(true)} onClick={() => onAcceptCommission(item.commission_id)}>Accept</button>
                  )}
                  {item.status === 'ready' && onClaimCommission && (
                    <button style={btn(true)} onClick={() => onClaimCommission(item.commission_id)}>Claim reward</button>
                  )}
                  {(item.status === 'offered' || item.status === 'active') && onDismissCommission && (
                    <button style={btn(false)} onClick={() => onDismissCommission(item.commission_id)}>Dismiss</button>
                  )}
                </div>
              </div>
            ))}
          </div>
        </section>
      )}
      <section aria-label="Room functions" style={{ marginTop: 12 }}>
        <div style={{ color: 'var(--ory-muted)', fontSize: '0.75rem', marginBottom: 6 }}>
          Saved functions replace the geometry-derived room label and guide generated furniture.
          {harmony ? ` Home Harmony avg: ${harmony.home_harmony_avg}/100.` : ''}
        </div>
        <div style={{ display: 'grid', gap: 6 }}>
          {rooms.map((room, i) => {
            const roomHarmony = harmonyForRoom(harmony, room.room_id)
            const badge = roomHarmony ? harmonyBadge(roomHarmony.tier) : null
            return (
              <div key={room.room_id} role="group" aria-label={`Room function for ${roomLabel(room, i)}`}
                style={{ display: 'grid', gridTemplateColumns: '1fr 180px auto', gap: 8, alignItems: 'center', padding: '0.35rem 0', borderBottom: '1px solid var(--ory-line)' }}>
                <span>
                  {functionIcon(room.room_function)} {roomLabel(room, i)}
                  {isRoomDiscovered(visitedRooms, room.room_id, currentRoomId) ? '' : ' · undiscovered'}
                  {badge && roomHarmony && (
                    <span style={{ marginLeft: 8, padding: '0.1rem 0.4rem', borderRadius: 999, fontSize: '0.68rem', border: `1px solid ${badge.color}`, color: badge.color }}>
                      {badge.label} ({roomHarmony.score})
                    </span>
                  )}
                </span>
                <select aria-label={`Room function for ${roomLabel(room, i)}`} value={normalizeFunction(assignments[room.room_id] ?? room.room_function)}
                  onChange={e => onAssignFunction(room.room_id, e.target.value || null)}
                  style={{ padding: '0.3rem 0.5rem', borderRadius: 6, border: '1px solid var(--ory-line-strong)', background: 'var(--ory-panel)', color: 'var(--ory-text)' }}>
                  <option value="">Unassigned</option>
                  {ROOM_FUNCTIONS.map(option => <option key={option.id} value={option.id}>{option.icon} {option.label}</option>)}
                </select>
                <button style={btn(false)} onClick={() => onAssignFunction(room.room_id, null)}>Clear</button>
              </div>
            )
          })}
          {rooms.length === 0 && <p style={{ color: 'var(--ory-muted)', fontSize: '0.75rem' }}>Build a home from a floor plan to assign rooms.</p>}
        </div>
      </section>
    </div>
  )
}

/** Cruiser speedometer. Reads speedRef each animation frame and writes the DOM directly, so it never re-renders React per frame. */
export function VehicleSpeedometer({ speedRef }: { speedRef: MutableRefObject<number> }) {
  const kmhRef = useRef<HTMLSpanElement>(null)
  const gearRef = useRef<HTMLSpanElement>(null)
  const barRef = useRef<HTMLDivElement>(null)
  useEffect(() => {
    let raf = 0
    const tick = () => {
      const r = describeVehicleSpeed(speedRef.current)
      if (kmhRef.current) kmhRef.current.textContent = String(r.kmh)
      if (gearRef.current) { gearRef.current.textContent = r.boost ? `${r.gear} · BOOST` : r.gear }
      if (barRef.current) {
        barRef.current.style.width = `${Math.round(r.fraction * 100)}%`
        barRef.current.style.background = r.boost ? 'var(--ory-gold-bright)' : r.gear === 'R' ? 'var(--ory-muted)' : 'var(--ory-gold)'
      }
      raf = requestAnimationFrame(tick)
    }
    raf = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(raf)
  }, [speedRef])
  return (
    <div
      role="status"
      aria-label="Cruiser speed"
      style={{
        position: 'absolute', bottom: 64, right: 16, zIndex: 10, minWidth: 128, padding: '0.5rem 0.8rem',
        background: 'var(--ory-glass-strong)', border: '1px solid var(--ory-gold)', borderRadius: 10, color: 'var(--ory-text)',
        fontVariantNumeric: 'tabular-nums', pointerEvents: 'none',
      }}
    >
      <div style={{ display: 'flex', alignItems: 'baseline', gap: 6 }}>
        <span ref={kmhRef} style={{ fontSize: '1.9rem', fontWeight: 700, lineHeight: 1 }}>0</span>
        <span style={{ fontSize: '0.7rem', opacity: 0.7 }}>km/h</span>
        <span ref={gearRef} style={{ marginLeft: 'auto', fontSize: '0.75rem', fontWeight: 600 }}>N</span>
      </div>
      <div style={{ height: 4, marginTop: 6, background: 'rgba(148, 163, 184, 0.25)', borderRadius: 2, overflow: 'hidden' }}>
        <div ref={barRef} style={{ height: '100%', width: '0%', background: 'var(--ory-gold)' }} />
      </div>
    </div>
  )
}

export function GtaStatusHud({
  hour, weather, identityProgress, harmony, equippedCount, activeMission, ridingCruiser,
}: {
  hour: number
  weather: Weather
  identityProgress: IdentityProgress | null
  harmony: WorldHarmonyState | null
  equippedCount: number
  activeMission: Commission | null
  ridingCruiser: boolean
}) {
  const mastery = identityProgress?.mastery
  const stars = auraStarsCount({
    homeHarmonyAvg: harmony?.home_harmony_avg ?? 0,
    equippedCount,
    globalLevel: mastery?.global_level ?? 1,
  })
  const stepLabel = activeMission?.steps?.length
    ? `Step ${Math.min((activeMission.current_step ?? 0) + 1, activeMission.steps.length)}/${activeMission.steps.length}: ${activeMission.steps[activeMission.current_step ?? 0]?.label ?? activeMission.title}`
    : activeMission?.prompt
  return (
    <div role="status" aria-label="World status HUD" style={{
      position: 'absolute', top: 12, left: 12, zIndex: 18, pointerEvents: 'none',
      display: 'flex', flexDirection: 'column', gap: 4, maxWidth: 280,
    }}>
      <div style={{
        background: 'var(--ory-glass-strong)', border: '1px solid var(--ory-line-strong)', borderRadius: 8,
        padding: '6px 10px', color: 'var(--ory-text)', fontSize: '0.74rem',
      }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 10 }}>
          <span aria-label={`Aura stars: ${stars} of 5`} style={{ color: 'var(--ory-gold)', letterSpacing: 2 }}>
            {'★'.repeat(stars)}{'☆'.repeat(5 - stars)}
          </span>
          <span>{formatWorldHour(hour)} · {weatherIcon(weather)}</span>
        </div>
        <div style={{ marginTop: 2, color: 'var(--ory-text)', fontSize: '0.7rem' }}>
          {mastery ? `${mastery.active_title} · Lv ${mastery.global_level}` : 'ORVYNE World'}
          {ridingCruiser ? ' · 🚗 Cruiser (W accelerate · S brake/reverse · A/D steer · Shift boost · E exit · Q reset via wheel)' : ''}
        </div>
      </div>
      {activeMission && (
        <div style={{
          background: 'var(--ory-glass-strong)',
          border: `1px solid ${activeMission.status === 'ready' ? 'var(--ory-success)' : 'var(--ory-gold)'}`,
          borderRadius: 8, padding: '6px 10px', color: 'var(--ory-ivory)', fontSize: '0.72rem',
        }}>
          <div style={{ fontWeight: 700, color: activeMission.status === 'ready' ? 'var(--ory-success)' : 'var(--ory-gold)' }}>
            {activeMission.status === 'ready' ? 'MISSION READY (O to Claim)' : activeMission.title}
          </div>
          {activeMission.status !== 'ready' && stepLabel && (
            <div style={{ color: 'var(--ory-text)', marginTop: 2 }}>{stepLabel}</div>
          )}
        </div>
      )}
    </div>
  )
}

export function ActionWheel({
  looks, ridingCruiser, lunaFollowing, onEquipLook, onToggleCruiser, onResetCruiser, onToggleLuna, onToggleCamera, onOpenGallery, onOpenWorld, onOpenSocial, onClose,
}: {
  looks: Array<{ look_id: string; name: string }>
  ridingCruiser: boolean
  lunaFollowing: boolean
  onEquipLook: (lookId: string) => void
  onToggleCruiser: () => void
  onResetCruiser: () => void
  onToggleLuna: () => void
  onToggleCamera: () => void
  onOpenGallery: () => void
  onOpenWorld: () => void
  onOpenSocial?: () => void
  onClose: () => void
}) {
  const ref = useRef<HTMLDivElement>(null)
  useFocusTrap(ref)
  const btnStyle = {
    padding: '0.5rem 0.75rem', borderRadius: 8, border: '1px solid var(--ory-line-strong)',
    background: 'var(--ory-panel)', color: 'var(--ory-text)', cursor: 'pointer', fontSize: '0.78rem', textAlign: 'left',
  } as const
  return (
    <div ref={ref} role="dialog" aria-modal="true" aria-label="Lifestyle Action Wheel" tabIndex={-1}
      style={{ ...panel, position: 'absolute', top: '50%', left: '50%', transform: 'translate(-50%, -50%)', padding: '1rem', width: 'min(420px, 92%)' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 8 }}>
        <strong>Quick Action Wheel (Q)</strong>
        <button onClick={onClose} aria-label="Close action wheel" style={{ background: 'none', border: 'none', color: 'var(--ory-muted)', cursor: 'pointer' }}>✕</button>
      </div>
      <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 8 }}>
        <button style={btnStyle} onClick={() => { onToggleCruiser(); onClose() }}>{ridingCruiser ? '🚶 Exit Cruiser' : '🚗 Enter Cruiser'}</button>
        <button style={btnStyle} onClick={() => { onResetCruiser(); onClose() }}>🅿️ Reset Cruiser</button>
        <button style={btnStyle} onClick={() => { onToggleLuna(); onClose() }}>{lunaFollowing ? '🔋 Dock / Stay Luna' : '🤖 Summon Luna'}</button>
        <button style={btnStyle} onClick={() => { onToggleCamera(); onClose() }}>🎥 Switch Camera (F5)</button>
        <button style={btnStyle} onClick={() => { onClose(); onOpenGallery() }}>📸 Lookbook Gallery (G)</button>
        <button style={btnStyle} onClick={() => { onClose(); onOpenWorld() }}>🗺️ Missions & World (O)</button>
        {onOpenSocial && <button style={btnStyle} onClick={() => { onClose(); onOpenSocial() }}>👥 Social</button>}
      </div>
      {looks.length > 0 && (
        <div style={{ marginTop: 10 }}>
          <div style={{ fontSize: '0.72rem', color: 'var(--ory-muted)', marginBottom: 4 }}>Quick-Equip Saved Looks</div>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
            {looks.slice(0, 4).map(look => (
              <button key={look.look_id} style={{ ...btnStyle, padding: '0.35rem 0.6rem', fontSize: '0.72rem' }}
                onClick={() => { onEquipLook(look.look_id); onClose() }}>
                👗 {look.name}
              </button>
            ))}
          </div>
        </div>
      )}
    </div>
  )
}

export function MissionPassedBanner({ banner }: { banner: { title: string; reward: string } | null }) {
  if (!banner) return null
  return (
    <div role="status" aria-live="polite" aria-label="Mission Passed" style={{
      position: 'absolute', top: 64, left: '50%', transform: 'translateX(-50%)', zIndex: 35,
      padding: '0.75rem 1.4rem', borderRadius: 10, background: 'var(--ory-glass-strong)',
      border: '2px solid var(--ory-gold)', boxShadow: 'var(--ory-shadow-lg)', textAlign: 'center', pointerEvents: 'none',
    }}>
      <div style={{ color: 'var(--ory-gold)', fontWeight: 800, fontSize: '1rem', letterSpacing: 1 }}>MISSION PASSED!</div>
      <div style={{ color: 'var(--ory-ivory)', fontSize: '0.84rem', marginTop: 2 }}>{banner.title}</div>
      <div style={{ color: 'var(--ory-success)', fontSize: '0.75rem', marginTop: 2 }}>{banner.reward}</div>
    </div>
  )
}

function normalizeFunction(value: string | null | undefined): string {
  const clean = value?.trim().toLowerCase()
  if (!clean) return ''
  const alias: Record<string, string> = { fitting_room: 'fitting-room', living_room: 'living', jewellery_studio: 'jewellery studio' }
  return alias[clean] ?? clean
}

/** Esc: pause the world (movement stops) and adjust settings. */
export function PauseMenu({ settings, onChange, onResume, onExitWalk, onReturnHome, onResetPosition }: {
  settings: WorldSettings
  onChange: (next: WorldSettings) => void
  onResume: () => void
  onExitWalk: () => void
  onReturnHome?: () => void
  onResetPosition?: () => void
}) {
  const row = { display: 'flex', justifyContent: 'space-between', alignItems: 'center', margin: '0.45rem 0', gap: 12 } as const
  const btn = { padding: '0.5rem 1rem', borderRadius: 8, border: '1px solid var(--ory-line-strong)', background: 'rgba(216,185,138,0.28)', color: 'var(--ory-ivory)', cursor: 'pointer' } as const
  const ref = useRef<HTMLDivElement>(null)
  useFocusTrap(ref)
  return (
    <div ref={ref} role="dialog" aria-modal="true" aria-label="Paused" tabIndex={-1} style={{ ...panel, position: 'absolute', inset: 0, borderRadius: 8, background: 'rgba(10,14,23,0.82)', display: 'grid', placeItems: 'center', overflowY: 'auto' }}>
      <div style={{ width: 'min(420px, 92%)', padding: '1rem', maxHeight: 'calc(100% - 2rem)' }}>
        <h3 style={{ margin: 0 }}>Paused</h3>
        <p style={{ color: 'var(--ory-muted)', fontSize: '0.72rem', margin: '4px 0 10px' }}>Settings are saved on this device.</p>

        <div style={{ fontSize: '0.68rem', color: 'var(--ory-gold)', textTransform: 'uppercase', letterSpacing: '0.08em', marginTop: 8 }}>Display</div>
        <label style={row}><span>Minimap</span><input type="checkbox" checked={settings.showMinimap} onChange={e => onChange({ ...settings, showMinimap: e.target.checked })} /></label>
        <label style={row}><span>Coordinates</span><input type="checkbox" checked={settings.showCoords} onChange={e => onChange({ ...settings, showCoords: e.target.checked })} /></label>
        <label style={row}><span>Reduced motion</span><input type="checkbox" checked={settings.reducedMotion} onChange={e => onChange({ ...settings, reducedMotion: e.target.checked })} /></label>
        <label style={row}>
          <span>Graphics quality</span>
          <select value={settings.graphicsQuality} onChange={e => onChange({ ...settings, graphicsQuality: e.target.value as WorldSettings['graphicsQuality'] })}
            style={{ background: 'var(--ory-panel)', color: 'var(--ory-text)', border: '1px solid var(--ory-line-strong)', borderRadius: 6, padding: '4px 6px' }}>
            <option value="high">High</option>
            <option value="balanced">Balanced</option>
            <option value="low">Low</option>
          </select>
        </label>
        <label style={row}>
          <span>Mouse sensitivity ×{settings.sensitivity.toFixed(1)}</span>
          <input type="range" min={0.3} max={3} step={0.1} value={settings.sensitivity} aria-label="Mouse sensitivity"
            onChange={e => onChange({ ...settings, sensitivity: Number(e.target.value) })} />
        </label>

        <div style={{ fontSize: '0.68rem', color: 'var(--ory-gold)', textTransform: 'uppercase', letterSpacing: '0.08em', marginTop: 10 }}>Audio</div>
        <label style={row}><span>Sound effects</span><input type="checkbox" checked={settings.audioEnabled} onChange={e => onChange({ ...settings, audioEnabled: e.target.checked })} /></label>
        <label style={row}>
          <span>Master volume {Math.round(settings.masterVolume * 100)}%</span>
          <input type="range" min={0} max={1} step={0.05} value={settings.masterVolume} aria-label="Master volume"
            onChange={e => onChange({ ...settings, masterVolume: Number(e.target.value) })} />
        </label>
        <label style={row}>
          <span>Ambient volume {Math.round(settings.ambientVolume * 100)}%</span>
          <input type="range" min={0} max={1} step={0.05} value={settings.ambientVolume} aria-label="Ambient volume"
            onChange={e => onChange({ ...settings, ambientVolume: Number(e.target.value) })} />
        </label>

        <div style={{ fontSize: '0.68rem', color: 'var(--ory-gold)', textTransform: 'uppercase', letterSpacing: '0.08em', marginTop: 10 }}>Comfort</div>
        <label style={row}><span>In-world notifications</span><input type="checkbox" checked={settings.notifications} onChange={e => onChange({ ...settings, notifications: e.target.checked })} /></label>

        <details style={{ marginTop: 10, fontSize: '0.74rem' }}>
          <summary style={{ cursor: 'pointer', color: 'var(--ory-ivory)' }}>Controls & help</summary>
          <p style={{ color: 'var(--ory-muted)', fontSize: '0.72rem', lineHeight: 1.5, marginTop: 6 }}>
            WASD move · Space jump · Shift sprint · Ctrl crouch · E interact · F place · R rotate · Delete remove ·
            I inventory · M map · L Luna · O world · P creations · G gallery · F3 coordinates · V/F5 perspective · Esc pause.
            Click the world to look around. Press Esc to release the cursor.
          </p>
        </details>

        <div style={{ display: 'flex', gap: 8, marginTop: 12, flexWrap: 'wrap' }}>
          <button style={btn} onClick={onResume}>Resume</button>
          {onReturnHome && <button style={{ ...btn, background: 'transparent' }} onClick={onReturnHome}>Return home</button>}
          {onResetPosition && <button style={{ ...btn, background: 'transparent' }} onClick={onResetPosition}>Reset position</button>}
          <button style={{ ...btn, background: 'transparent' }} onClick={onExitWalk}>Exit walk mode</button>
        </div>
      </div>
    </div>
  )
}

/** L: send a command to Luna, or use one of the quick commands. */
export function LunaPrompt({ onSend, onClose, feedback, busy = false }: {
  onSend: (text: string) => void
  onClose: () => void
  feedback?: string
  busy?: boolean
}) {
  const [text, setText] = useState('')
  const inputRef = useRef<HTMLInputElement>(null)
  const dialogRef = useRef<HTMLFormElement>(null)
  useFocusTrap(dialogRef)
  useEffect(() => inputRef.current?.focus(), [])
  return (
    <form ref={dialogRef} role="dialog" aria-modal="true" aria-busy={busy} aria-label="Talk to Luna" tabIndex={-1} style={{ ...panel, position: 'absolute', bottom: 70, left: '50%', transform: 'translateX(-50%)', padding: '0.6rem', width: 'min(420px, 92%)' }}
      onSubmit={e => { e.preventDefault(); if (!busy && text.trim()) { onSend(text.trim()); setText(''); onClose() } }}>
      <label htmlFor="luna-command" style={{ fontSize: '0.75rem', color: 'var(--ory-muted)' }}>Luna: try follow, stay, come closer, status, help, or “remind me to…”</label>
      <input id="luna-command" ref={inputRef} value={text} disabled={busy} onChange={e => setText(e.target.value)} placeholder="Ask or tell Luna"
        style={{ width: '100%', boxSizing: 'border-box', marginTop: 4, padding: '0.5rem', borderRadius: 6, border: '1px solid var(--ory-line-strong)', background: 'var(--ory-panel)', color: 'var(--ory-text)' }} />
      <div style={{ display: 'flex', gap: 6, marginTop: 6, flexWrap: 'wrap' }}>
        {(['follow', 'stay', 'status', 'help'] as const).map(cmd => (
          <button key={cmd} type="button" disabled={busy} onClick={() => onSend(cmd)}
            style={{ padding: '0.25rem 0.6rem', borderRadius: 6, border: '1px solid var(--ory-line-strong)', background: 'rgba(255,255,255,0.05)', color: 'var(--ory-text)', cursor: busy ? 'wait' : 'pointer', opacity: busy ? 0.6 : 1, fontSize: '0.7rem' }}>
            {cmd}
          </button>
        ))}
      </div>
      {feedback && <p role="status" aria-label="Luna feedback" style={{ fontSize: '0.72rem', margin: '6px 0 0' }}>{feedback}</p>}
    </form>
  )
}
