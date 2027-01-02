/**
 * ORVYNE world editor core.
 *
 * Pure, framework-free editing operations over a scene document: selection,
 * translation/rotation/scaling, grid snapping, undo/redo, copy/paste, grouping
 * and hierarchy. The Studio UI and the 3D preview both consume this module, and
 * the exported document matches the gateway's validated creation schema.
 */

export interface Vec3 { x: number; y: number; z: number }

export interface SceneObject {
  id: string
  assetId: string
  name: string
  position: Vec3
  rotation: Vec3
  scale: Vec3
  groupId: string | null
  parentId: string | null
  visible: boolean
  locked: boolean
  snap: boolean
}

export interface SceneGroup { id: string; name: string; parentId: string | null }

export interface EditorSnapshot {
  objects: SceneObject[]
  groups: SceneGroup[]
  selection: string[]
}

export interface EditorState extends EditorSnapshot {
  clipboard: SceneObject[]
  past: EditorSnapshot[]
  future: EditorSnapshot[]
  preview: boolean
  grid: number
}

export interface SceneDocument {
  theme?: string
  lighting?: { preset: string; intensity: number }
  objects: Array<{
    asset_id: string
    position: Vec3
    rotation: Vec3
    scale: Vec3
    group?: string
    label?: string
    snap?: boolean
  }>
}

export const MAX_HISTORY = 50

let idCounter = 0
export function nextObjectId(): string {
  idCounter += 1
  return `obj-${idCounter}`
}
export function nextGroupId(): string {
  idCounter += 1
  return `grp-${idCounter}`
}

const clone = <T>(value: T): T => JSON.parse(JSON.stringify(value)) as T

export function createEditorState(objects: SceneObject[] = [], groups: SceneGroup[] = [], grid = 0.25): EditorState {
  return {
    objects: clone(objects),
    groups: clone(groups),
    selection: [],
    clipboard: [],
    past: [],
    future: [],
    preview: false,
    grid,
  }
}

export function makeObject(assetId: string, name = assetId, position: Vec3 = { x: 0, y: 0, z: 0 }): SceneObject {
  return {
    id: nextObjectId(),
    assetId,
    name,
    position,
    rotation: { x: 0, y: 0, z: 0 },
    scale: { x: 1, y: 1, z: 1 },
    groupId: null,
    parentId: null,
    visible: true,
    locked: false,
    snap: true,
  }
}

function snapshot(state: EditorState): EditorSnapshot {
  return clone({ objects: state.objects, groups: state.groups, selection: state.selection })
}

function commit(state: EditorState, mutate: (next: EditorState) => void): EditorState {
  const next = clone(state)
  next.past = [...next.past, snapshot(state)].slice(-MAX_HISTORY)
  next.future = []
  mutate(next)
  return next
}

export function snapValue(value: number, grid: number): number {
  if (!Number.isFinite(value) || grid <= 0) return value
  return Math.round(value / grid) * grid
}

export function snapVec3(value: Vec3, grid: number): Vec3 {
  return { x: snapValue(value.x, grid), y: snapValue(value.y, grid), z: snapValue(value.z, grid) }
}

export function selectObject(state: EditorState, id: string, additive = false): EditorState {
  if (!state.objects.some(object => object.id === id)) return state
  const selected = state.selection.includes(id)
  const selection = additive
    ? (selected ? state.selection.filter(item => item !== id) : [...state.selection, id])
    : [id]
  return { ...state, selection }
}

export function selectInBounds(state: EditorState, min: Vec3, max: Vec3, additive = false): EditorState {
  const inside = state.objects
    .filter(object => object.position.x >= min.x && object.position.x <= max.x
      && object.position.y >= min.y && object.position.y <= max.y
      && object.position.z >= min.z && object.position.z <= max.z)
    .map(object => object.id)
  const selection = additive ? [...new Set([...state.selection, ...inside])] : inside
  return { ...state, selection }
}

export function clearSelection(state: EditorState): EditorState {
  return { ...state, selection: [] }
}

export type TransformKind = 'position' | 'rotation' | 'scale'

export function transformSelection(state: EditorState, kind: TransformKind, delta: Partial<Vec3>): EditorState {
  if (!state.selection.length) return state
  return commit(state, next => {
    const selected = new Set(next.selection)
    next.objects = next.objects.map(object => {
      if (!selected.has(object.id) || object.locked) return object
      const moved = {
        x: object[kind].x + (delta.x ?? 0),
        y: object[kind].y + (delta.y ?? 0),
        z: object[kind].z + (delta.z ?? 0),
      }
      if (kind === 'scale') {
        moved.x = Math.max(0.05, moved.x)
        moved.y = Math.max(0.05, moved.y)
        moved.z = Math.max(0.05, moved.z)
      }
      const value = object.snap && kind === 'position' ? snapVec3(moved, state.grid) : moved
      return { ...object, [kind]: value }
    })
  })
}

export interface ObjectTransform {
  position?: Vec3
  rotation?: Vec3
  scale?: Vec3
}

/** Commit one or more objects' final gizmo transforms as a single undo step. */
export function applyObjectTransforms(state: EditorState, transforms: Record<string, ObjectTransform>): EditorState {
  const ids = Object.keys(transforms)
  if (!ids.length) return state
  return commit(state, next => {
    next.objects = next.objects.map(object => {
      const transform = transforms[object.id]
      if (!transform || object.locked) return object
      return {
        ...object,
        ...(transform.position ? { position: { ...transform.position } } : {}),
        ...(transform.rotation ? { rotation: { ...transform.rotation } } : {}),
        ...(transform.scale ? { scale: { ...transform.scale } } : {}),
      }
    })
  })
}

export function setObjectField<K extends keyof SceneObject>(state: EditorState, id: string, key: K, value: SceneObject[K]): EditorState {
  return commit(state, next => {
    next.objects = next.objects.map(object => (object.id === id ? { ...object, [key]: value } : object))
  })
}

export function toggleLock(state: EditorState, id: string): EditorState {
  return commit(state, next => {
    next.objects = next.objects.map(object => (object.id === id ? { ...object, locked: !object.locked } : object))
  })
}

export function toggleVisibility(state: EditorState, id: string): EditorState {
  return commit(state, next => {
    next.objects = next.objects.map(object => (object.id === id ? { ...object, visible: !object.visible } : object))
  })
}

export function deleteSelection(state: EditorState): EditorState {
  const selected = new Set(state.selection)
  if (!selected.size) return state
  return commit(state, next => {
    next.objects = next.objects.filter(object => !selected.has(object.id) || object.locked)
    next.selection = next.selection.filter(id => next.objects.some(object => object.id === id))
    const usedGroups = new Set(next.objects.map(object => object.groupId).filter(Boolean))
    next.groups = next.groups.filter(group => usedGroups.has(group.id) || next.groups.some(child => child.parentId === group.id && usedGroups.has(child.id)))
  })
}

export function copySelection(state: EditorState): EditorState {
  const selected = new Set(state.selection)
  return { ...state, clipboard: clone(state.objects.filter(object => selected.has(object.id))) }
}

export function pasteClipboard(state: EditorState): EditorState {
  if (!state.clipboard.length) return state
  return commit(state, next => {
    const pasted = state.clipboard.map(source => ({
      ...clone(source),
      id: nextObjectId(),
      position: { x: source.position.x + 1, y: source.position.y, z: source.position.z + 1 },
    }))
    next.objects = [...next.objects, ...pasted]
    next.selection = pasted.map(object => object.id)
  })
}

export function duplicateSelection(state: EditorState): EditorState {
  const copied = copySelection(state)
  return pasteClipboard(copied)
}

export function groupSelection(state: EditorState, name = 'Group'): EditorState {
  if (state.selection.length < 2) return state
  return commit(state, next => {
    const group: SceneGroup = { id: nextGroupId(), name, parentId: null }
    const selected = new Set(next.selection)
    next.groups = [...next.groups, group]
    next.objects = next.objects.map(object => (selected.has(object.id) ? { ...object, groupId: group.id } : object))
  })
}

export function ungroupSelection(state: EditorState): EditorState {
  const groups = new Set(state.objects.filter(object => state.selection.includes(object.id)).map(object => object.groupId).filter(Boolean))
  if (!groups.size) return state
  return commit(state, next => {
    next.objects = next.objects.map(object => (object.groupId && groups.has(object.groupId) ? { ...object, groupId: null } : object))
    next.groups = next.groups.filter(group => !groups.has(group.id))
  })
}

export function setParent(state: EditorState, id: string, parentId: string | null): EditorState {
  if (id === parentId) return state
  return commit(state, next => {
    next.objects = next.objects.map(object => (object.id === id ? { ...object, parentId } : object))
  })
}

export function undo(state: EditorState): EditorState {
  if (!state.past.length) return state
  const previous = state.past[state.past.length - 1]
  return {
    ...state,
    ...clone(previous),
    past: state.past.slice(0, -1),
    future: [snapshot(state), ...state.future].slice(0, MAX_HISTORY),
  }
}

export function redo(state: EditorState): EditorState {
  if (!state.future.length) return state
  const [next, ...rest] = state.future
  return {
    ...state,
    ...clone(next),
    past: [...state.past, snapshot(state)].slice(-MAX_HISTORY),
    future: rest,
  }
}

export function togglePreview(state: EditorState): EditorState {
  return { ...state, preview: !state.preview, selection: state.preview ? state.selection : [] }
}

export function hierarchy(state: EditorState): Array<{ id: string; name: string; children: string[]; groupId: string | null; parentId: string | null }> {
  return state.objects.map(object => ({
    id: object.id,
    name: object.name,
    children: state.objects.filter(child => child.parentId === object.id).map(child => child.id),
    groupId: object.groupId,
    parentId: object.parentId,
  }))
}

export function toSceneDocument(state: EditorState, theme = 'orvyne-studio'): SceneDocument {
  return {
    theme,
    lighting: { preset: 'day', intensity: 1 },
    objects: state.objects.filter(object => object.visible).map(object => ({
      asset_id: object.assetId,
      position: roundVec(object.position),
      rotation: roundVec(object.rotation),
      scale: roundVec(object.scale),
      ...(object.groupId ? { group: object.groupId } : {}),
      label: object.name.slice(0, 80),
      snap: object.snap,
    })),
  }
}

export function fromSceneDocument(document: SceneDocument): EditorState {
  const groups = new Map<string, SceneGroup>()
  const objects = (document.objects ?? []).map(entry => {
    if (entry.group && !groups.has(entry.group)) {
      groups.set(entry.group, { id: entry.group, name: entry.group, parentId: null })
    }
    return {
      id: nextObjectId(),
      assetId: entry.asset_id,
      name: entry.label ?? entry.asset_id,
      position: { ...entry.position },
      rotation: { ...entry.rotation },
      scale: { ...entry.scale },
      groupId: entry.group ?? null,
      parentId: null,
      visible: true,
      locked: false,
      snap: entry.snap ?? true,
    }
  })
  return createEditorState(objects, [...groups.values()])
}

function roundVec(value: Vec3): Vec3 {
  const round = (n: number) => Math.round(n * 1000) / 1000
  return { x: round(value.x), y: round(value.y), z: round(value.z) }
}

/** Asset catalogue available to the editor (predefined ORVYNE assets only). */
export const EDITOR_ASSETS = [
  { id: 'sofa-modern', name: 'Modern sofa', category: 'furniture' },
  { id: 'armchair-linen', name: 'Linen armchair', category: 'furniture' },
  { id: 'dining-table-oak', name: 'Oak dining table', category: 'furniture' },
  { id: 'bed-platform', name: 'Platform bed', category: 'furniture' },
  { id: 'lamp-floor', name: 'Floor lamp', category: 'lighting' },
  { id: 'lamp-pendant', name: 'Pendant lamp', category: 'lighting' },
  { id: 'rug-wool', name: 'Wool rug', category: 'decor' },
  { id: 'plant-palm', name: 'Palm', category: 'vegetation' },
  { id: 'plant-fern', name: 'Fern', category: 'vegetation' },
  { id: 'wall-art-frame', name: 'Framed art', category: 'decor' },
  { id: 'shelf-books', name: 'Bookshelf', category: 'furniture' },
  { id: 'counter-marble', name: 'Marble counter', category: 'kitchen' },
  { id: 'window-tall', name: 'Tall window', category: 'building' },
  { id: 'door-oak', name: 'Oak door', category: 'building' },
  { id: 'fountain-stone', name: 'Stone fountain', category: 'outdoor' },
  { id: 'bench-park', name: 'Park bench', category: 'outdoor' },
  { id: 'display-vitrine', name: 'Display vitrine', category: 'decor' },
  { id: 'arcade-cabinet', name: 'Arcade cabinet', category: 'entertainment' },
  { id: 'book-stack', name: 'Book stack', category: 'decor' },
  { id: 'glasshouse-bed', name: 'Glasshouse bed', category: 'vegetation' },
] as const
