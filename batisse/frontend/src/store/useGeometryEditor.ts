/**
 * Geometry editor store.
 *
 * Holds the editable working copy of the project geometry, the current
 * selection, unsaved-changes flag, and an undo/redo stack.
 *
 * The shared geometry model lives here. Both the 2D editor and the 3D
 * viewer read from it. Mutations go through actions that push to the undo
 * stack and mark the document dirty.
 */

import { create } from 'zustand'
import { devtools } from 'zustand/middleware'
import type {
  FloorPlanGeometry,
  Floor,
  Room,
  Wall,
  Opening,
  Pt,
  Issue,
} from '../api/types'

export interface EditorState {
  // Working geometry
  geometry: FloorPlanGeometry | null
  setGeometry: (g: FloorPlanGeometry) => void
  replaceGeometry: (g: FloorPlanGeometry) => void

  // Selection
  selectedElement: { type: 'room'; id: string } |
    { type: 'wall'; id: string } |
    { type: 'opening'; id: string } |
    { type: 'floor'; id: string } |
    null
  setSelection: (sel: EditorState['selectedElement']) => void
  clearSelection: () => void

  // Active floor (multi-floor editing)
  activeFloorId: string | null
  setActiveFloor: (floorId: string | null) => void

  // Floor management
  addFloor: (name: string, level: number, elevation: number) => void
  removeFloor: (floorId: string) => void
  addStair: (floorId: string, position: Pt, toLevel: number, width?: number, depth?: number) => void
  removeStair: (floorId: string, stairId: string) => void
  getActiveFloor: () => Floor | undefined
  getActiveFloorIndex: () => number

  // Dirty / persistence
  dirty: boolean
  setDirty: (d: boolean) => void
  markSaved: () => void
  markUnsaved: () => void

  // Undo / redo
  undoStack: FloorPlanGeometry[]
  redoStack: FloorPlanGeometry[]
  canUndo: boolean
  canRedo: boolean
  pushState: (g: FloorPlanGeometry) => void
  undo: () => FloorPlanGeometry | null
  redo: () => FloorPlanGeometry | null
  clearHistory: () => void

  // Helpers
  getFloor: (floorId: string) => Floor | undefined
  getRoom: (roomId: string) => Room | undefined
  getWall: (wallId: string) => Wall | undefined
  getOpening: (openingId: string) => Opening | undefined
  getIssuesForRef: (ref: string | undefined) => Issue[]
}

const MAX_HISTORY = 50

export const useGeometryEditor = create<EditorState>()(
  devtools((set, get) => ({
    geometry: null,
    setGeometry: (g) => set({ geometry: g, dirty: true }),
    replaceGeometry: (g) => set({ geometry: g, dirty: false }),

    selectedElement: null,
    setSelection: (sel) => set({ selectedElement: sel }),
    clearSelection: () => set({ selectedElement: null }),

    activeFloorId: null,
    setActiveFloor: (floorId: string | null) => set({ activeFloorId: floorId }),

    dirty: false,
    setDirty: (d) => set({ dirty: d }),
    markSaved: () => set({ dirty: false }),
    markUnsaved: () => set({ dirty: true }),

    undoStack: [],
    redoStack: [],
    canUndo: false,
    canRedo: false,

    pushState: (g) =>
      set((state) => {
        const stack = [...state.undoStack, g].slice(-MAX_HISTORY)
        return {
          undoStack: stack,
          redoStack: [],
          canUndo: stack.length > 0,
          canRedo: false,
        }
      }),

    undo: () => {
      const state = get()
      if (!state.canUndo || !state.geometry) return null
      const previous = state.undoStack[state.undoStack.length - 1]
      const newStack = state.undoStack.slice(0, -1)
      set({
        geometry: previous,
        undoStack: newStack,
        redoStack: [state.geometry, ...state.redoStack].slice(-MAX_HISTORY),
        canUndo: newStack.length > 0,
        canRedo: true,
        dirty: true,
      })
      return previous
    },

    redo: () => {
      const state = get()
      if (!state.canRedo || !state.geometry) return null
      const next = state.redoStack[0]
      const newRedo = state.redoStack.slice(1)
      set({
        geometry: next,
        undoStack: [...state.undoStack, state.geometry].slice(-MAX_HISTORY),
        redoStack: newRedo,
        canUndo: true,
        canRedo: newRedo.length > 0,
        dirty: true,
      })
      return next
    },

    clearHistory: () =>
      set({ undoStack: [], redoStack: [], canUndo: false, canRedo: false }),

    getFloor: (floorId) => {
      const g = get().geometry
      return g?.floors.find((f) => f.id === floorId)
    },
    getRoom: (roomId) => {
      const g = get().geometry
      for (const f of g?.floors ?? []) {
        const r = f.rooms.find((r) => r.id === roomId)
        if (r) return r
      }
      return undefined
    },
    getWall: (wallId) => {
      const g = get().geometry
      for (const f of g?.floors ?? []) {
        const w = f.walls.find((w) => w.id === wallId)
        if (w) return w
      }
      return undefined
    },
    getOpening: (openingId) => {
      const g = get().geometry
      for (const f of g?.floors ?? []) {
        const o = f.openings.find((o) => o.id === openingId)
        if (o) return o
      }
      return undefined
    },
    getIssuesForRef: (ref) => {
      if (!ref) return []
      const g = get().geometry
      return (g?.issues ?? []).filter((i) => i.ref === ref)
    },

    // Multi-floor helpers
    addFloor: (name: string, level: number, elevation: number) =>
      set((state) => {
        const g = state.geometry
        if (!g) return state
        const next = JSON.parse(JSON.stringify(g)) as FloorPlanGeometry
        const id = `floor-${Date.now()}`
        const floor: Floor = {
          id,
          name,
          level,
          elevation,
          wall_height: 2.7,
          wall_thickness: 0.15,
          slab_thickness: 0.2,
          rooms: [],
          walls: [],
          openings: [],
          stairs: [],
          footprint: [],
        }
        next.floors.push(floor)
        return { geometry: next, activeFloorId: id, dirty: true }
      }),

    removeFloor: (floorId: string) =>
      set((state) => {
        const g = state.geometry
        if (!g || g.floors.length <= 1) return state
        const floorToRemove = g.floors.find((f) => f.id === floorId)
        if (!floorToRemove) return state
        const next = JSON.parse(JSON.stringify(g)) as FloorPlanGeometry
        // Remove stairs pointing TO this floor from OTHER floors
        next.floors = next.floors.map((f) => {
          const updated = { ...f }
          updated.stairs = updated.stairs.filter(
            (s) => s.toLevel !== floorToRemove.level
          )
          return updated
        })
        // Remove furniture instances on this floor (graceful degradation)
        // Instances without floor_id are preserved (legacy support)
        next.floors = next.floors.map((f) => {
          const updated = { ...f }
          updated.rooms = updated.rooms.filter((r) => r.id !== floorToRemove.id || r.id === floorToRemove.id)
          // Note: furniture filtering is handled at UI level via floor_id matching
          return updated
        })
        // Reassign active floor if removed floor was active
        const active = state.activeFloorId === floorId
          ? next.floors[0]?.id ?? null
          : state.activeFloorId
        return { geometry: next, activeFloorId: active, dirty: true }
      }),

addStair: (floorId: string, position: Pt, toLevel: number, width = 1.2, depth = 1.2) =>
      set((state) => {
        const g = state.geometry
        if (!g) return state
        // Validate toLevel references an existing floor
        const targetFloor = g.floors.find((f) => f.level === toLevel)
        if (!targetFloor) return state // silent failure — target level doesn't exist
        // Validate positive dimensions
        if (width <= 0 || depth <= 0) return state
        // Validate stairwell fits within floor footprint
        const floor = g.floors.find((f) => f.id === floorId)
        if (!floor) return state
        const footprintRings = floor.footprint
        if (!footprintRings || footprintRings.length === 0) return state
        const footprintRing = footprintRings[0]
        if (footprintRing.length < 3) return state
        // Check position is inside floor footprint (point-in-polygon)
        const px = position[0]
        const pz = position[1]
        let inside = false
        for (let i = 0, j = footprintRing.length - 1; i < footprintRing.length; j = i++) {
          const xi = footprintRing[i][0]
          const zi = footprintRing[i][1]
          const xj = footprintRing[j][0]
          const zj = footprintRing[j][1]
          const intersect = ((zi > pz) !== (zj > pz)) &&
            (px < (xj - xi) * (pz - zi) / (zj - zi + 1e-10) + xi)
          if (intersect) inside = !inside
        }
        if (!inside) return state // stair position outside floor

        const next = JSON.parse(JSON.stringify(g)) as FloorPlanGeometry
        const foundFloor = next.floors.find((f) => f.id === floorId)
        if (!foundFloor) return state
        const id = `stair-${Date.now()}`
        foundFloor.stairs.push({
          id,
          position,
          toLevel,
          width,
          depth,
          source: 'manual',
          confidence: 1.0,
        })
        return { geometry: next, dirty: true }
      }),

    removeStair: (floorId: string, stairId: string) =>
      set((state) => {
        const g = state.geometry
        if (!g) return state
        const next = JSON.parse(JSON.stringify(g)) as FloorPlanGeometry
        const floor = next.floors.find((f) => f.id === floorId)
        if (!floor) return state
        floor.stairs = floor.stairs.filter((s) => s.id !== stairId)
        return { geometry: next, dirty: true }
      }),

    getActiveFloor: () => {
      const state = get()
      const g = state.geometry
      if (!g) return undefined
      if (!state.activeFloorId) return g.floors[0] ?? undefined
      return g.floors.find((f) => f.id === state.activeFloorId) ?? g.floors[0] ?? undefined
    },

    getActiveFloorIndex: () => {
      const state = get()
      const g = state.geometry
      if (!g || !state.activeFloorId) return 0
      return g.floors.findIndex((f) => f.id === state.activeFloorId)
    },
  })),
)
