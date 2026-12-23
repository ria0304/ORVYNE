import { useEffect, useMemo, useRef, useState } from 'react'
import type { HomeBuildHistoryRow, HomeTemplateRow, MoodboardProposal } from '../net/homeApi'
import { useGameRuntime } from '../runtime/useGameRuntime'
import type { HomeBuildStateData, HomeFurnitureItem } from '../state/types'
import {
  FURNITURE_CATALOGUE, PAINT_SWATCHES, ZONE_LABELS, extractImageColours, roomAtPoint, nextBuildId,
  addRoom as addPlanRoom, moveRoom, removeRoom, resizeRoom, roomConnections, roomsOverlap, type PlanRoom,
} from './buildMath'
import { emptyHistory, recordStep, redoStep, undoStep, type BuildHistory } from '../../lib/buildHistory'
import { clearBuildDraft, loadBuildDraft, saveBuildDraft, toDraft, type Draft } from './buildDraft'
import { useAuth } from '../../lib/auth'
import { lightingForTimeOfDay } from '../world/homeAppearance'
import { MAX_HOME_FLOORS, normalizeFloors } from '../world/homeFloors'

/**
 * Home Build mode (Pack 6): a full-height drawer over the live 3D house.
 * Plan editor (SVG), furniture placement that appears in the world, wall
 * paint + floors + lighting presets, room functions, floor-plan upload via
 * BATISSE, a local mood-board decorator, and housewarming evenings.
 * Everything persists through the gateway (`/api/game/home/build`).
 */

const FLOOR_STYLES = ['wood', 'tile', 'carpet'] as const
const LIGHTING = ['warm', 'bright', 'romantic', 'studio'] as const
const ROOM_LIGHTING = ['warm', 'bright', 'romantic', 'studio', 'off'] as const
const TIME_OF_DAY = ['day', 'dusk', 'night'] as const
const FUNCTIONS = ['lounge', 'bedroom', 'kitchen', 'studio', 'wardrobe', 'bathroom'] as const

export function BuildPanel({ build, dayIndex, onSay, onChanged, readOnly = false, hostName }: {
  build: HomeBuildStateData | null
  dayIndex: number
  onSay?: (line: string) => void
  onChanged?: (build: HomeBuildStateData) => void
  /** Visiting someone else's home (Priority 4): show their saved rooms,
   * furniture, paint and floors, but every edit path is inert — the
   * gateway would only ever write the visitor's own home anyway. */
  readOnly?: boolean
  hostName?: string
}) {
  const runtime = useGameRuntime()
  const { user } = useAuth()
  // Recovery is scoped per signed-in account and target home; visited/read-only
  // homes never read or write the visitor's own draft.
  const draftScope = user?.id ? `${user.id}:${build?.host_user_id ?? 'self'}` : ''
  // Edit recovery: a draft saved in this browser is offered back when the
  // drawer reopens, and the build prop must not clobber it.
  const recoveredRef = useRef<Draft | null>(null)
  const [draft, setDraft] = useState<Draft | null>(() => {
    const saved = build ? toDraft(build) : null
    const stored = readOnly ? null : loadBuildDraft(draftScope)
    if (!stored) return saved
    if (saved && JSON.stringify(stored) === JSON.stringify(saved)) return saved
    recoveredRef.current = stored
    return stored
  })
  const [recovered, setRecovered] = useState(Boolean(recoveredRef.current))
  const [starterRooms] = useState(() => build?.rooms ?? [])
  const [selectedKind, setSelectedKind] = useState(FURNITURE_CATALOGUE[0])
  const [selectedItemId, setSelectedItemId] = useState<string | null>(null)
  const [selectedRoomId, setSelectedRoomId] = useState<string | null>(null)
  const [saving, setSaving] = useState(false)
  const [note, setNote] = useState('')
  const [planBusy, setPlanBusy] = useState(false)
  const [proposal, setProposal] = useState<MoodboardProposal | null>(null)
  const [boardBusy, setBoardBusy] = useState(false)
  const [guests, setGuests] = useState<{ name: string; line: string; kind: string }[]>([])
  const [lotAddress, setLotAddress] = useState('')
  useEffect(() => {
    if (hostName) return
    let active = true
    runtime.services.batisse.loadAssignment()
      .then(assignment => { if (active && assignment?.address) setLotAddress(assignment.address) })
      .catch(() => undefined)
    return () => { active = false }
  }, [hostName, runtime])
  const [partyBusy, setPartyBusy] = useState(false)
  const [buildHistory, setBuildHistory] = useState<HomeBuildHistoryRow[]>([])
  const [templates, setTemplates] = useState<HomeTemplateRow[]>([])
  const [tplName, setTplName] = useState('')
  const [tplBusy, setTplBusy] = useState(false)
  const hostId = build?.host_user_id
  useEffect(() => {
    let active = true
    runtime.gateway.home.loadBuildHistory(hostId)
      .then(res => { if (active) setBuildHistory(res.history ?? []) })
      .catch(() => undefined)
    if (!readOnly) {
      runtime.gateway.home.listTemplates()
        .then(res => { if (active) setTemplates(res.templates ?? []) })
        .catch(() => undefined)
    }
    return () => { active = false }
  }, [hostId, readOnly, build?.revision, runtime])
  // Time-of-day preview: changes the live lighting only, never the saved draft.
  const [timeOfDay, setTimeOfDay] = useState<'day' | 'dusk' | 'night' | 'live'>('live')
  const svgRef = useRef<SVGSVGElement>(null)
  const dragRef = useRef<{ id: string; startX: number; startY: number; itemX: number; itemZ: number; moved: boolean } | null>(null)
  const suppressClickRef = useRef(false)
  // Undo/redo for the draft: bounded snapshots, redo cleared by a new edit,
  // and a whole furniture drag counts as one step.
  const historyRef = useRef<BuildHistory<Draft>>(emptyHistory())
  const [historyDepth, setHistoryDepth] = useState({ past: 0, future: 0 })
  const syncHistoryDepth = () => setHistoryDepth({ past: historyRef.current.past.length, future: historyRef.current.future.length })
  const rememberDraft = (previous: Draft) => {
    historyRef.current = recordStep(historyRef.current, previous)
    syncHistoryDepth()
  }
  const commitDraft = (next: Draft) => {
    if (readOnly || !draft || next === draft) return
    rememberDraft(draft)
    setDraft(next)
  }
  const undo = () => {
    if (readOnly || !draft) return
    const result = undoStep(historyRef.current, draft)
    if (!result) return
    historyRef.current = result.history
    setDraft(result.present)
    syncHistoryDepth()
  }
  const redo = () => {
    if (readOnly || !draft) return
    const result = redoStep(historyRef.current, draft)
    if (!result) return
    historyRef.current = result.history
    setDraft(result.present)
    syncHistoryDepth()
  }
  const discardRecovered = () => {
    clearBuildDraft(draftScope)
    recoveredRef.current = null
    setRecovered(false)
    historyRef.current = emptyHistory()
    syncHistoryDepth()
    setSelectedItemId(null)
    setSelectedRoomId(null)
    setDraft(build ? toDraft(build) : null)
    setNote('Recovered edits discarded — back to your saved home.')
  }
  // Live 2D→3D preview: draft edits render in the house immediately via
  // home.previewChanged (no progression event, nothing persists until Save).
  // Signature guards keep the build→draft sync from fighting the preview.
  const previewSigOf = (value: Draft) => JSON.stringify([
    value.rooms, value.furniture, value.wallColors, value.floorStyle, value.lighting, value.roomFunctions, value.roomLighting, value.palette, value.floors, value.verticalLinks,
  ])
  const lastPreviewSigRef = useRef('')
  const savedBuildRef = useRef<HomeBuildStateData | null>(build)

  useEffect(() => {
    if (!build || recoveredRef.current) return
    const next = toDraft(build)
    const sig = previewSigOf(next)
    if (sig !== lastPreviewSigRef.current) {
      lastPreviewSigRef.current = sig
      historyRef.current = emptyHistory()
      syncHistoryDepth()
      setDraft(next)
    }
  }, [build])

  useEffect(() => {
    if (readOnly || !draft || !build) return
    const sig = previewSigOf(draft)
    if (sig === lastPreviewSigRef.current) return
    lastPreviewSigRef.current = sig
    runtime.dispatch({
      type: 'home.previewChanged',
      build: {
        ...build,
        rooms: draft.rooms,
        floors: draft.floors,
        verticalLinks: draft.verticalLinks,
        furniture: draft.furniture,
        wallColors: draft.wallColors,
        floorStyle: draft.floorStyle,
        lighting: timeOfDay === 'live' ? draft.lighting : lightingForTimeOfDay(timeOfDay),
        roomFunctions: draft.roomFunctions,
        roomLighting: draft.roomLighting,
        palette: draft.palette,
      },
    })
  }, [draft, build, readOnly, runtime, timeOfDay])

  // Mirror the draft locally so a closed drawer does not lose unsaved edits.
  // Compare with the last SAVED build (savedBuildRef), not the build prop:
  // live previews also flow through that prop.
  useEffect(() => {
    if (readOnly || !draft) return
    const saved = savedBuildRef.current
    if (saved && JSON.stringify(draft) === JSON.stringify(toDraft(saved))) clearBuildDraft(draftScope)
    else saveBuildDraft(draft, draftScope)
  }, [draft, draftScope, readOnly])

  // Closing the drawer without saving restores the last saved build in the world.
  useEffect(() => () => {
    const restore = savedBuildRef.current
    if (!readOnly && restore) runtime.dispatch({ type: 'home.previewChanged', build: restore })
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const harmony = build?.harmony
  const selectedItem = draft?.furniture.find(item => item.id === selectedItemId) ?? null
  const selectedRoom = draft?.rooms.find(room => room.id === selectedRoomId) ?? null
  const connections = useMemo(() => roomConnections(draft?.rooms ?? []), [draft?.rooms])
  const selectedRoomConnections = selectedRoom
    ? connections.filter(c => c.a === selectedRoom.id || c.b === selectedRoom.id)
      .map(c => draft?.rooms.find(r => r.id === (c.a === selectedRoom.id ? c.b : c.a))?.label ?? '')
      .filter(Boolean)
    : []

  const patch = (next: Partial<Draft>) => {
    if (readOnly || !draft) return
    commitDraft({ ...draft, ...next })
  }

  // Multi-floor editing: every change goes through `patch`, so floor add/
  // delete/height edits are single undoable steps like any other draft edit.
  const draftFloors = draft ? normalizeFloors(draft.floors) : []
  const addFloor = () => {
    if (!draft || draftFloors.length >= MAX_HOME_FLOORS) return
    const top = draftFloors[draftFloors.length - 1]
    const id = `floor-${draftFloors.length}`
    const floors = [...draftFloors, { id, label: `Floor ${draftFloors.length + 1}`, elevation: top.elevation + top.height, height: 3 }]
    const link = { id: `stairs-${top.id}-${id}`, kind: 'stairs' as const, from_floor: top.id, to_floor: id, x: 7.2, z: 1 }
    patch({ floors, verticalLinks: [...(draft.verticalLinks ?? []), link] })
    setNote(`Added ${id} with stairs from ${top.label} — assign rooms to it below, then Save.`)
  }
  const deleteTopFloor = () => {
    if (!draft || draftFloors.length <= 1) return
    const top = draftFloors[draftFloors.length - 1]
    const floors = draftFloors.slice(0, -1)
    const rooms = draft.rooms.filter(room => (room.floor_id ?? 'floor-0') !== top.id)
    const roomIds = new Set(rooms.map(room => room.id))
    patch({
      floors,
      rooms: rooms.length ? rooms : draft.rooms.filter(room => (room.floor_id ?? 'floor-0') === 'floor-0'),
      furniture: draft.furniture.filter(item => roomIds.has(item.room_id) && (item.floor_id ?? 'floor-0') !== top.id),
      verticalLinks: (draft.verticalLinks ?? []).filter(link => link.to_floor !== top.id && link.from_floor !== top.id),
    })
    setSelectedRoomId(rooms[0]?.id ?? null)
    setNote(`${top.label} removed with its rooms and furniture — Undo brings it back.`)
  }
  const adjustFloor = (floorId: string, field: 'elevation' | 'height', delta: number) => {
    if (!draft) return
    const index = draftFloors.findIndex(floor => floor.id === floorId)
    if (index <= 0 && field === 'elevation') return
    const floors = draftFloors.map((floor, i) => {
      if (i !== index) return floor
      if (field === 'height') return { ...floor, height: Math.round(Math.max(2.4, Math.min(4.5, floor.height + delta)) * 10) / 10 }
      const below = draftFloors[i - 1].elevation + 2.4
      const above = draftFloors[i + 1] ? draftFloors[i + 1].elevation - 2.4 : Number.POSITIVE_INFINITY
      return { ...floor, elevation: Math.round(Math.max(below, Math.min(above, floor.elevation + delta)) * 10) / 10 }
    })
    patch({ floors })
  }
  const addElevator = () => {
    if (!draft || draftFloors.length < 2) return
    const from = draftFloors[draftFloors.length - 2]
    const to = draftFloors[draftFloors.length - 1]
    const links = draft.verticalLinks ?? []
    if (links.some(link => link.kind === 'elevator' && link.from_floor === from.id && link.to_floor === to.id)) {
      setNote('This pair of floors already has an elevator.')
      return
    }
    patch({
      verticalLinks: [...links, { id: `elevator-${from.id}-${to.id}`, kind: 'elevator', from_floor: from.id, to_floor: to.id, x: 0.9, z: 6.8 }],
    })
    setNote(`Elevator added between ${from.label} and ${to.label}.`)
  }

  // Ctrl/Cmd+Z undoes, Shift+Ctrl/Cmd+Z or Ctrl+Y redoes (ignored while typing).
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (!(event.ctrlKey || event.metaKey)) return
      const target = event.target as HTMLElement | null
      if (target && (target.tagName === 'INPUT' || target.tagName === 'TEXTAREA' || target.tagName === 'SELECT' || target.isContentEditable)) return
      const key = event.key.toLowerCase()
      if (key === 'z') {
        event.preventDefault()
        if (event.shiftKey) redo()
        else undo()
      } else if (key === 'y') {
        event.preventDefault()
        redo()
      }
    }
    globalThis.addEventListener('keydown', onKey)
    return () => globalThis.removeEventListener('keydown', onKey)
  })

  const save = async () => {
    if (!draft || readOnly) return
    setSaving(true)
    setNote('')
    try {
      const saved = await runtime.services.batisse.saveBuild({
        rooms: draft.rooms,
        floors: draft.floors,
        verticalLinks: draft.verticalLinks,
        furniture: draft.furniture,
        wallColors: draft.wallColors,
        floorStyle: draft.floorStyle,
        lighting: draft.lighting,
        roomFunctions: draft.roomFunctions,
        roomLighting: draft.roomLighting,
        revision: build?.revision,
        palette: draft.palette,
      })
      savedBuildRef.current = saved
      clearBuildDraft(draftScope)
      recoveredRef.current = null
      setRecovered(false)
      onChanged?.(saved)
      setNote('Home saved — look around the room, it is already decorated.')
      onSay?.('Luna: “Home, organised. The light in here is doing half the work.”')
    } catch (err) {
      setNote(err instanceof Error ? err.message : 'The home could not be saved right now.')
    } finally {
      setSaving(false)
    }
  }

  const placeAt = (event: React.MouseEvent<SVGSVGElement>) => {
    if (suppressClickRef.current) {
      suppressClickRef.current = false
      return
    }
    if (!draft || !svgRef.current) return
    const rect = svgRef.current.getBoundingClientRect()
    const x = Math.round(Math.min(9.7, Math.max(0.3, ((event.clientX - rect.left) / rect.width) * 10)) * 100) / 100
    const z = Math.round(Math.min(7.7, Math.max(0.3, ((event.clientY - rect.top) / rect.height) * 8)) * 100) / 100
    const roomId = roomAtPoint(draft.rooms, x, z) ?? 'living'
    const item: HomeFurnitureItem = {
      id: nextBuildId(selectedKind.kind),
      kind: selectedKind.kind,
      room_id: roomId,
      floor_id: draft.rooms.find(room => room.id === roomId)?.floor_id ?? draftFloors[0]?.id ?? 'floor-0',
      x, z, rotation: 0, color: selectedKind.color,
    }
    patch({ furniture: [...draft.furniture, item] })
    setSelectedItemId(item.id)
  }

  /** Drag a placed piece on the plan; its room assignment follows the drop point. */
  const onFurniturePointerDown = (event: React.PointerEvent, item: HomeFurnitureItem) => {
    if (readOnly || event.button !== 0 || !svgRef.current) return
    setSelectedItemId(item.id)
    dragRef.current = {
      id: item.id, startX: event.clientX, startY: event.clientY,
      itemX: item.x, itemZ: item.z, moved: false,
    }
    const svg = svgRef.current
    const startDraft = draft
    const move = (ev: PointerEvent) => {
      const drag = dragRef.current
      if (!drag || drag.id !== item.id) return
      if (Math.hypot(ev.clientX - drag.startX, ev.clientY - drag.startY) > 3) drag.moved = true
      if (!drag.moved) return
      const rect = svg.getBoundingClientRect()
      const x = Math.round(Math.min(9.7, Math.max(0.3, drag.itemX + ((ev.clientX - drag.startX) / rect.width) * 10)) * 100) / 100
      const z = Math.round(Math.min(7.7, Math.max(0.3, drag.itemZ + ((ev.clientY - drag.startY) / rect.height) * 8)) * 100) / 100
      setDraft(prev => (prev ? {
        ...prev,
        furniture: prev.furniture.map(entry => (entry.id === drag.id
          ? (() => { const roomId = roomAtPoint(prev.rooms, x, z) ?? entry.room_id; return { ...entry, x, z, room_id: roomId, floor_id: prev.rooms.find(room => room.id === roomId)?.floor_id ?? entry.floor_id } })()
          : entry)),
      } : prev))
    }
    const up = () => {
      globalThis.removeEventListener('pointermove', move)
      globalThis.removeEventListener('pointerup', up)
      globalThis.removeEventListener('pointercancel', up)
      suppressClickRef.current = dragRef.current?.moved ?? false
      if (dragRef.current?.moved && startDraft) rememberDraft(startDraft)
      dragRef.current = null
    }
    globalThis.addEventListener('pointermove', move)
    globalThis.addEventListener('pointerup', up)
    globalThis.addEventListener('pointercancel', up)
  }

  const rotateSelected = () => {
    if (!draft || !selectedItem) return
    patch({
      furniture: draft.furniture.map(item =>
        item.id === selectedItem.id ? { ...item, rotation: (item.rotation + 45) % 360 } : item),
    })
  }

  const scaleSelected = (delta: number) => {
    if (!draft || !selectedItem) return
    const current = selectedItem.scale ?? 1
    const next = Math.max(0.5, Math.min(2, Math.round((current + delta) * 100) / 100))
    patch({
      furniture: draft.furniture.map(item =>
        item.id === selectedItem.id ? { ...item, scale: next } : item),
    })
  }

  const deleteSelected = () => {
    if (!draft || !selectedItem) return
    patch({ furniture: draft.furniture.filter(item => item.id !== selectedItem.id) })
    setSelectedItemId(null)
  }

  /** Structural edits (Priority 2): move/resize a room without overlapping another. */
  const patchRoom = (next: PlanRoom) => {
    if (!draft) return
    if (draft.rooms.some(room => room.id !== next.id && roomsOverlap(room, next))) {
      setNote('Rooms cannot overlap — shared walls are fine, double-booked floor is not.')
      return
    }
    patch({ rooms: draft.rooms.map(room => (room.id === next.id ? next : room)) })
  }

  const addRoom = () => {
    if (!draft || readOnly) return
    const base: PlanRoom = {
      id: nextBuildId('room'), label: 'New room', x: 0, z: 0, w: 2.4, d: 2.4,
      function: 'lounge', wallColor: '#5b4c63',
    }
    // Find the first free corner for the new room on a coarse grid.
    let placed: PlanRoom[] | null = null
    for (let z = 0; z <= 5.6 && !placed; z += 0.8) {
      for (let x = 0; x <= 7.6; x += 0.8) {
        const candidate = addPlanRoom(draft.rooms, { ...base, x, z })
        if (candidate.length > draft.rooms.length) { placed = candidate; break }
      }
    }
    if (!placed) {
      setNote('No free floor for a new room right now — shrink a room first.')
      return
    }
    patch({ rooms: placed })
    setSelectedRoomId(base.id)
    setNote('Room added to the draft — press Save to keep it.')
  }

  const deleteSelectedRoom = () => {
    if (!draft || !selectedRoom) return
    const next = removeRoom(draft.rooms, draft.furniture, selectedRoom.id)
    if (next.rooms.length === draft.rooms.length) {
      setNote('The last room cannot be removed.')
      return
    }
    patch({ rooms: next.rooms, furniture: next.furniture })
    setSelectedRoomId(next.rooms[0]?.id ?? null)
    setNote('Room removed — its furniture moved to the rooms that remain.')
  }

  const onPlanFile = async (file: File | undefined) => {
    if (!file || !draft) return
    setPlanBusy(true)
    setNote('')
    try {
      const rooms = await runtime.services.batisse.uploadFloorPlan(file)
      patch({ rooms })
      setNote(`Plan applied — ${rooms.length} rooms. Press Save to keep it.`)
      onSay?.('Luna: “New walls! I will learn the shortcuts by lunchtime.”')
    } catch (err) {
      setNote(err instanceof Error ? err.message : 'That plan could not be applied.')
    } finally {
      setPlanBusy(false)
    }
  }

  const onMoodFiles = async (files: FileList | null) => {
    if (!files || !files.length) return
    setBoardBusy(true)
    setNote('')
    try {
      const palette: string[] = []
      for (const file of [...files].slice(0, 3)) {
        palette.push(...await extractImageColours(file, 3))
      }
      const unique = [...new Set(palette)].slice(0, 5)
      if (!unique.length) {
        setNote('No colours could be read from those images — try brighter photos.')
        return
      }
      const response = await runtime.services.batisse.proposeMoodboard(unique)
      setProposal(response.proposal)
    } catch (err) {
      setNote(err instanceof Error ? err.message : 'The mood-board proposal is unavailable right now.')
    } finally {
      setBoardBusy(false)
    }
  }

  const acceptProposal = () => {
    if (!draft || !proposal) return
    const wallColors = { ...draft.wallColors }
    const added: HomeFurnitureItem[] = []
    for (const entry of proposal.layout) {
      const zone = entry.room_id === 'living' ? 'living' : entry.room_id === 'bedroom' ? 'bedroom'
        : entry.room_id === 'kitchen' ? 'kitchen' : entry.room_id === 'bath' ? 'bath' : entry.room_id
      wallColors[zone] = entry.wallColor
      const room = draft.rooms.find(r => r.id === entry.room_id)
      entry.furniture.forEach((kind, i) => {
        const catalogue = FURNITURE_CATALOGUE.find(f => f.kind === kind)
        if (!catalogue) return
        added.push({
          id: nextBuildId(`mood-${kind}`),
          kind,
          room_id: entry.room_id,
          x: (room?.x ?? 1) + 1 + i * 1.4,
          z: (room?.z ?? 1) + 1,
          rotation: 0,
          color: catalogue.color,
        })
      })
    }
    patch({ wallColors, furniture: [...draft.furniture, ...added], palette: proposal.palette })
    setProposal(null)
    setNote('Mood-board applied to the draft — press Save to keep it in the house.')
  }

  const hostParty = async () => {
    if (readOnly) return
    setPartyBusy(true)
    setNote('')
    try {
      const result = await runtime.services.batisse.hostHousewarming(dayIndex)
      setGuests(result.guests)
      setNote(result.replayed
        ? 'The neighbours still loved it — the welcome bonus for today is already counted once.'
        : `Housewarming warm (+${result.xp_awarded} XP). Harmony ${result.harmony.score}/100.`)
      onSay?.('Luna: “Guests, compliments, warm light. A successful evening.”')
    } catch (err) {
      setNote(err instanceof Error ? err.message : 'The housewarming could not be hosted right now.')
    } finally {
      setPartyBusy(false)
    }
  }

  const boardColours = useMemo(() => proposal?.palette ?? [], [proposal])

  if (!draft) {
    return <p className="ory-note">Home build is loading… if this stays blank, reopen Home Build in a moment.</p>
  }

  return (
    <div className="ory-build">
      {readOnly && (
        <p className="ory-note" role="status">
          You are visiting {hostName ? <strong>{hostName}</strong> : 'a neighbour'}&rsquo;s home — exactly as they saved it.
          This view is read-only; end the visit from Friends to go back to editing your own home.
        </p>
      )}
      {!readOnly && hostName && (
        <p className="ory-note" role="status">
          You are helping edit <strong>{hostName}</strong>&rsquo;s home as a collaborator — saves go to their plan.
        </p>
      )}
      {recovered && !readOnly && (
        <p className="ory-note" role="status">
          Unsaved edits from your last visit were restored ({draft?.furniture.length ?? 0} furniture pieces).
          {' '}
          <button type="button" className="ory-btn ory-btn--ghost" onClick={discardRecovered}>Discard them</button>
        </p>
      )}
      <p className="ory-lead">
        Your home, planned. Place or drag furniture on the plan and watch it appear in the rooms
        live; paint, floors and lighting preview the same way. Nothing persists until you press Save home.
      </p>
      {!hostName && lotAddress && (
        <p className="ory-note" role="status">Your lot — {lotAddress}</p>
      )}
      {harmony && (
        <p className="ory-note" role="status">
          Interior harmony <strong>{harmony.score}/100</strong>
          {harmony.suggestions[0] ? ` — Luna: “${harmony.suggestions[0]}”` : ''}
        </p>
      )}

      <svg
        ref={svgRef}
        className="ory-plan-svg"
        viewBox="0 0 10 8"
        role="img"
        aria-label="Floor plan — click to place the selected furniture"
        onClick={placeAt}
      >
        {/* Room clicks intentionally do NOT stop propagation (R2 A4): rooms
            tile the whole plan, so stopping here made svg furniture placement
            unreachable. A room click selects the room AND places the armed
            furniture kind there. */}
        {draft.rooms.map(room => (
          <g key={room.id} onClick={() => setSelectedRoomId(room.id)}>
            <rect
              x={room.x} y={room.z} width={room.w} height={room.d}
              fill={draft.wallColors[room.id] ?? room.wallColor ?? '#5b4c63'}
              fillOpacity={0.55}
              stroke={room.id === selectedRoomId ? '#f0d9b5' : 'rgba(244,239,231,0.5)'} strokeWidth={room.id === selectedRoomId ? 0.09 : 0.04}
            />
            <text x={room.x + 0.15} y={room.z + 0.35} fontSize={0.32} fill="#f4efe7">{room.label}</text>
          </g>
        ))}
        {draft.furniture.map(item => {
          const scale = Math.max(0.5, Math.min(2, item.scale ?? 1))
          return (
            <g key={item.id} transform={`rotate(${item.rotation} ${item.x} ${item.z})`}
              style={{ touchAction: 'none', cursor: readOnly ? undefined : 'grab' }}
              onPointerDown={event => onFurniturePointerDown(event, item)}
              onClick={event => { event.stopPropagation(); setSelectedItemId(item.id) }}>
              <rect
                x={item.x - 0.3 * scale} y={item.z - 0.22 * scale} width={0.6 * scale} height={0.44 * scale}
                fill={item.color}
                stroke={item.id === selectedItemId ? '#f0d9b5' : 'rgba(0,0,0,0.4)'}
                strokeWidth={item.id === selectedItemId ? 0.06 : 0.03}
              />
              <text x={item.x} y={item.z + 0.08} fontSize={0.24} textAnchor="middle" fill="#fff">{item.kind.slice(0, 3)}</text>
            </g>
          )
        })}
      </svg>

      <div className="ory-chip-row" aria-label="Furniture palette">
        {FURNITURE_CATALOGUE.map(entry => (
          <button
            key={entry.kind} type="button"
            className={selectedKind.kind === entry.kind ? 'active' : ''}
            onClick={() => setSelectedKind(entry)}
            aria-label={`Place ${entry.label}`}
          >
            <i className="ory-swatch-dot" style={{ background: entry.color }} aria-hidden /> {entry.label}
          </button>
        ))}
      </div>
      {selectedItem && (
        <div className="ory-row">
          <span className="ory-note">Selected: {selectedItem.kind} in {selectedItem.room_id} · ×{(selectedItem.scale ?? 1).toFixed(2)} — drag it on the plan to move it</span>
          <button type="button" className="ory-btn ory-btn--ghost" disabled={readOnly || (selectedItem.scale ?? 1) <= 0.5} onClick={() => scaleSelected(-0.25)} aria-label="Make smaller">Smaller</button>
          <button type="button" className="ory-btn ory-btn--ghost" disabled={readOnly || (selectedItem.scale ?? 1) >= 2} onClick={() => scaleSelected(0.25)} aria-label="Make bigger">Bigger</button>
          <button type="button" className="ory-btn ory-btn--ghost" onClick={rotateSelected}>Rotate 45°</button>
          <button type="button" className="ory-btn ory-btn--ghost" onClick={deleteSelected}>Remove</button>
        </div>
      )}
      <div className="ory-row">
        <span className="ory-note">Rooms are structural: click one to select it.</span>
        <button type="button" className="ory-btn ory-btn--ghost" disabled={readOnly} onClick={addRoom}>Add room</button>
      </div>
      {selectedRoom && (
        <div className="ory-row" aria-label={`Edit ${selectedRoom.label}`}>
          <span className="ory-note">Room: {selectedRoom.label} ({selectedRoom.w.toFixed(1)}×{selectedRoom.d.toFixed(1)} m)
            {selectedRoomConnections.length ? ` · connects to ${selectedRoomConnections.join(', ')}` : ' · no shared walls'}</span>
          <button type="button" className="ory-btn ory-btn--ghost" disabled={readOnly} onClick={() => patchRoom(resizeRoom(selectedRoom, 0.4, 0))}>Wider</button>
          <button type="button" className="ory-btn ory-btn--ghost" disabled={readOnly} onClick={() => patchRoom(resizeRoom(selectedRoom, -0.4, 0))}>Narrower</button>
          <button type="button" className="ory-btn ory-btn--ghost" disabled={readOnly} onClick={() => patchRoom(resizeRoom(selectedRoom, 0, 0.4))}>Deeper</button>
          <button type="button" className="ory-btn ory-btn--ghost" disabled={readOnly} onClick={() => patchRoom(resizeRoom(selectedRoom, 0, -0.4))}>Shallower</button>
          <button type="button" className="ory-btn ory-btn--ghost" disabled={readOnly} aria-label="Move room north" onClick={() => patchRoom(moveRoom(selectedRoom, 0, -0.4))}>↑</button>
          <button type="button" className="ory-btn ory-btn--ghost" disabled={readOnly} aria-label="Move room south" onClick={() => patchRoom(moveRoom(selectedRoom, 0, 0.4))}>↓</button>
          <button type="button" className="ory-btn ory-btn--ghost" disabled={readOnly} aria-label="Move room west" onClick={() => patchRoom(moveRoom(selectedRoom, -0.4, 0))}>←</button>
          <button type="button" className="ory-btn ory-btn--ghost" disabled={readOnly} aria-label="Move room east" onClick={() => patchRoom(moveRoom(selectedRoom, 0.4, 0))}>→</button>
          <button type="button" className="ory-btn ory-btn--ghost" disabled={readOnly} onClick={deleteSelectedRoom}>Delete room</button>
        </div>
      )}

      <h3 className="ory-mission-season">Walls, floors, light</h3>
      {Object.entries(ZONE_LABELS).map(([zone, label]) => (
        <div key={zone} className="ory-row">
          <span>{label}</span>
          {PAINT_SWATCHES.map(color => (
            <button
              key={color} type="button" disabled={readOnly} className={`ory-paint-swatch${(draft.wallColors[zone] ?? '') === color ? ' active' : ''}`}
              style={{ background: color }} aria-label={`Paint ${label} ${color}`}
              onClick={() => patch({ wallColors: { ...draft.wallColors, [zone]: color } })}
            />
          ))}
        </div>
      ))}
      <label className="ory-settings-row">
        <span>Floor</span>
        <select value={draft.floorStyle} aria-label="Floor style" disabled={readOnly}
          onChange={event => patch({ floorStyle: event.target.value })}>
          {FLOOR_STYLES.map(style => <option key={style} value={style}>{style}</option>)}
        </select>
      </label>
      <label className="ory-settings-row">
        <span>Lighting</span>
        <select value={draft.lighting} aria-label="Lighting preset" disabled={readOnly}
          onChange={event => patch({ lighting: event.target.value })}>
          {LIGHTING.map(preset => <option key={preset} value={preset}>{preset}</option>)}
        </select>
      </label>
      <label className="ory-settings-row">
        <span>Time of day (preview)</span>
        <select value={timeOfDay} aria-label="Time of day preview"
          onChange={event => setTimeOfDay(event.target.value as typeof timeOfDay)}>
          <option value="live">live clock</option>
          {TIME_OF_DAY.map(phase => <option key={phase} value={phase}>{phase}</option>)}
        </select>
      </label>

      <h3 className="ory-mission-season">Room functions</h3>
      <p className="ory-note">A studio room unlocks the photo-mode studio light. Wardrobe rooms keep the rail company.</p>
      {draft.rooms.map(room => (
        <label key={room.id} className="ory-settings-row">
          <span>{room.label}</span>
          <select
            value={draft.roomFunctions[room.id] ?? room.function} disabled={readOnly}
            aria-label={`Function for ${room.label}`}
            onChange={event => patch({
              roomFunctions: { ...draft.roomFunctions, [room.id]: event.target.value },
            })}
          >
            {FUNCTIONS.map(fn => <option key={fn} value={fn}>{fn}</option>)}
          </select>
          <select
            value={draft.roomLighting[room.id] ?? 'warm'} disabled={readOnly}
            aria-label={`Lighting for ${room.label}`}
            onChange={event => patch({
              roomLighting: { ...draft.roomLighting, [room.id]: event.target.value },
            })}
          >
            {ROOM_LIGHTING.map(preset => <option key={preset} value={preset}>{preset} light</option>)}
          </select>
          <select
            value={room.floor_id ?? draftFloors[0]?.id ?? 'floor-0'} disabled={readOnly}
            aria-label={`Floor for ${room.label}`}
            onChange={event => {
              const floorId = event.target.value
              patch({
                rooms: draft.rooms.map(entry => entry.id === room.id ? { ...entry, floor_id: floorId } : entry),
                furniture: draft.furniture.map(item => item.room_id === room.id ? { ...item, floor_id: floorId } : item),
              })
            }}
          >
            {draftFloors.map(floor => <option key={floor.id} value={floor.id}>{floor.label}</option>)}
          </select>
        </label>
      ))}

      <h3 className="ory-mission-season">Storeys</h3>
      <p className="ory-note">Add floors above the ground floor: stairs are laid in automatically and the saved plan rebuilds slabs, stairs and furniture heights in the house you walk through. Ultra floors stack on the same 10×8 plan.</p>
      {draftFloors.map((floor, index) => (
        <div key={floor.id} className="ory-settings-row" aria-label={`Storey ${floor.label}`}>
          <span>{floor.label} · +{floor.elevation.toFixed(1)} m · ceiling {floor.height.toFixed(1)} m</span>
          {index > 0 && (
            <>
              <button type="button" className="ory-btn ory-btn--ghost" disabled={readOnly} aria-label={`Raise ${floor.label}`} onClick={() => adjustFloor(floor.id, 'elevation', 0.3)}>Raise</button>
              <button type="button" className="ory-btn ory-btn--ghost" disabled={readOnly} aria-label={`Lower ${floor.label}`} onClick={() => adjustFloor(floor.id, 'elevation', -0.3)}>Lower</button>
            </>
          )}
          <button type="button" className="ory-btn ory-btn--ghost" disabled={readOnly} aria-label={`Taller ceiling for ${floor.label}`} onClick={() => adjustFloor(floor.id, 'height', 0.3)}>Ceiling +</button>
          <button type="button" className="ory-btn ory-btn--ghost" disabled={readOnly} aria-label={`Lower ceiling for ${floor.label}`} onClick={() => adjustFloor(floor.id, 'height', -0.3)}>Ceiling −</button>
          {index === draftFloors.length - 1 && index > 0 && (
            <button type="button" className="ory-btn ory-btn--ghost" disabled={readOnly} aria-label={`Delete ${floor.label}`} onClick={deleteTopFloor}>Delete floor</button>
          )}
        </div>
      ))}
      <div className="ory-row">
        <button type="button" className="ory-btn ory-btn--ghost" disabled={readOnly || draftFloors.length >= MAX_HOME_FLOORS} aria-label="Add a floor" onClick={addFloor}>Add floor</button>
        <button type="button" className="ory-btn ory-btn--ghost" disabled={readOnly || draftFloors.length < 2} aria-label="Add an elevator between the top two floors" onClick={addElevator}>Add elevator</button>
      </div>

      <h3 className="ory-mission-season">Floor plan</h3>
      <div className="ory-row">
        <label className="ory-btn ory-btn--ghost">
          {planBusy ? 'Processing…' : 'Upload floor plan'}
          <input
            type="file" accept="image/*,.pdf" hidden aria-label="Upload floor plan" disabled={readOnly}
            onChange={event => { void onPlanFile(event.target.files?.[0]); event.target.value = '' }}
          />
        </label>
        <button type="button" className="ory-btn ory-btn--ghost" disabled={readOnly}
          onClick={() => { patch({ rooms: starterRooms }); setNote('Starter plan restored to the draft — press Save to keep it.') }}>
          Use starter plan
        </button>
      </div>
      <p className="ory-note">Uploads go to BATISSE for room detection. If it is unavailable, the starter plan still builds.</p>

      <h3 className="ory-mission-season">Mood-board decorator</h3>
      <p className="ory-note">Drop up to 3 inspiration images — Luna reads their colours locally and sketches a palette + layout. Accept, tweak, or reject below.</p>
      <label className="ory-btn ory-btn--ghost">
        {boardBusy ? 'Reading colours…' : 'Choose inspiration images'}
        <input
          type="file" accept="image/*" multiple hidden aria-label="Mood-board inspiration images" disabled={readOnly}
          onChange={event => { void onMoodFiles(event.target.files); event.target.value = '' }}
        />
      </label>
      {proposal && (
        <div className="ory-moodboard-proposal">
          <p>{proposal.summary}</p>
          <div className="ory-row">
            {boardColours.map(color => (
              <i key={color} className="ory-swatch-dot" style={{ background: color }} title={color} aria-label={color} />
            ))}
          </div>
          <ul>
            {proposal.layout.map(entry => (
              <li key={entry.room_id}>{entry.room_id}: {entry.wallColor} walls, {entry.furniture.join(', ') || 'breathing room'}</li>
            ))}
          </ul>
          <div className="ory-row">
            <button type="button" className="ory-btn ory-btn--primary" onClick={acceptProposal}>Accept proposal</button>
            <button type="button" className="ory-btn ory-btn--ghost" onClick={() => setProposal(null)}>Reject</button>
          </div>
        </div>
      )}
      <h3 className="ory-mission-season">Housewarming</h3>
      <p className="ory-note">Invite the neighbours in. Their reactions follow your harmony score — and everyone leaves a little fonder.</p>
      <button type="button" className="ory-btn ory-btn--primary" disabled={partyBusy || readOnly} onClick={() => void hostParty()}>
        {partyBusy ? 'Inviting…' : 'Invite the neighbours'}
      </button>
      {guests.map(guest => (
        <p key={guest.name} className="ory-note"><strong>{guest.name}:</strong> “{guest.line}”</p>
      ))}

      {!readOnly && (
        <>
          <h3 className="ory-mission-season">Building templates</h3>
          <div className="ory-row">
            <input
              type="text"
              value={tplName}
              onChange={event => setTplName(event.target.value)}
              placeholder="Save current layout as…"
              aria-label="Template name"
            />
            <button
              type="button"
              className="ory-btn ory-btn--ghost"
              disabled={tplBusy || tplName.trim().length < 2}
              onClick={() => {
                setTplBusy(true)
                void runtime.gateway.home.saveTemplate({ name: tplName.trim() })
                  .then(res => {
                    setTemplates(prev => [res.template, ...prev])
                    setTplName('')
                    setNote(`Template "${res.template.name}" saved.`)
                  })
                  .catch(err => setNote(err instanceof Error ? err.message : 'Could not save template.'))
                  .finally(() => setTplBusy(false))
              }}
            >
              Save template
            </button>
          </div>
          {templates.map(tpl => (
            <div key={tpl.template_id} className="ory-row">
              <span><strong>{tpl.name}</strong>{tpl.builtin ? ' (Starter)' : ''} — {tpl.description || `${tpl.rooms.length} rooms`}</span>
              <button
                type="button"
                className="ory-btn ory-btn--ghost"
                disabled={tplBusy}
                onClick={() => {
                  setTplBusy(true)
                  void runtime.gateway.home.applyTemplate(tpl.template_id)
                    .then(updated => {
                      setDraft(toDraft(updated))
                      onChanged?.(updated)
                      setNote(`Applied template "${tpl.name}".`)
                    })
                    .catch(err => setNote(err instanceof Error ? err.message : 'Could not apply template.'))
                    .finally(() => setTplBusy(false))
                }}
              >
                Apply
              </button>
            </div>
          ))}
        </>
      )}

      {buildHistory.length > 0 && (
        <>
          <h3 className="ory-mission-season">Construction history</h3>
          {buildHistory.slice(0, 6).map(entry => (
            <div key={entry.revision} className="ory-row">
              <span className="ory-note">
                <strong>rev {entry.revision}</strong> · {entry.summary} ({entry.editor_user_id})
              </span>
              {!readOnly && (
                <button
                  type="button"
                  className="ory-btn ory-btn--ghost"
                  disabled={saving}
                  onClick={() => {
                    setSaving(true)
                    void runtime.gateway.home.restoreBuildRevision(entry.revision, hostId)
                      .then(updated => {
                        setDraft(toDraft(updated))
                        onChanged?.(updated)
                        setNote(`Restored home layout from revision ${entry.revision}.`)
                      })
                      .catch(err => setNote(err instanceof Error ? err.message : 'Could not restore revision.'))
                      .finally(() => setSaving(false))
                  }}
                >
                  Restore
                </button>
              )}
            </div>
          ))}
        </>
      )}

      {note && <p className="ory-note" role="status">{note}</p>}
      <div className="ory-drawer-actions">
        <button type="button" className="ory-btn ory-btn--ghost" disabled={readOnly || historyDepth.past === 0} onClick={undo} aria-label="Undo last edit">Undo</button>
        <button type="button" className="ory-btn ory-btn--ghost" disabled={readOnly || historyDepth.future === 0} onClick={redo} aria-label="Redo edit">Redo</button>
        <button type="button" className="ory-btn ory-btn--primary" disabled={saving || readOnly} onClick={() => void save()}>
          {saving ? 'Saving…' : readOnly ? 'Visiting — read-only' : 'Save home'}
        </button>
      </div>
    </div>
  )
}
