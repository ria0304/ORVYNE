import * as THREE from 'three'

export type FurnitureType =
  | 'sofa' | 'coffee table' | 'bed' | 'nightstand' | 'counter' | 'vanity' | 'wardrobe'
  | 'fitting-room' | 'lamp' | 'plant' | 'rug' | 'table' | 'painting' | 'display case'
  | 'workbench' | 'decorative workshop'
  | 'outfit mannequin' | 'atelier pedestal' | 'atrium planter' | 'framed memory' | 'luna dock'
  | 'armchair' | 'dining table' | 'bookshelf' | 'desk' | 'dresser' | 'chair'
  | 'bathtub' | 'shower' | 'toilet' | 'sink' | 'wardrobe closet'
  | 'pet bed' | 'pet bowl'

export interface FurnitureItem {
  id: string
  type: FurnitureType
  mesh: THREE.Mesh
  roomId: string
  rotatable: boolean
  worldState?: Record<string, unknown>
}

export type StationKind = 'wardrobe' | 'fitting-room' | 'display case' | 'workbench' | 'decorative workshop'

export function isStationKind(value: unknown): value is StationKind {
  return typeof value === 'string' && value in STATION_DEFINITIONS
}

export interface StationInfo {
  kind: StationKind
  label: string
}

export interface StationTarget {
  item: FurnitureItem
  station: StationInfo
  distance: number
}

export const STATION_DEFINITIONS: Record<StationKind, StationInfo> = {
  wardrobe: { kind: 'wardrobe', label: 'WYA Wardrobe' },
  'fitting-room': { kind: 'fitting-room', label: 'TryOn Fitting Room' },
  'display case': { kind: 'display case', label: 'VELARIS Jewellery Display' },
  workbench: { kind: 'workbench', label: 'Crafting Workbench' },
  'decorative workshop': { kind: 'decorative workshop', label: 'Decorative Workshop' },
}

export const CRAFTING_STATION_KINDS: StationKind[] = ['workbench', 'decorative workshop']

export function isCraftingStationType(type: FurnitureType): boolean {
  return CRAFTING_STATION_KINDS.includes(type as StationKind)
}

export function stationForFurniture(item: FurnitureItem): StationInfo | null {
  return STATION_DEFINITIONS[item.type as StationKind] ?? null
}

type Spec =
  | { shape: 'box'; size: [number, number, number]; color: number; rotatable?: boolean }
  | { shape: 'sphere'; radius: number; color: number; rotatable?: boolean }
  | { shape: 'plane'; size: [number, number]; color: number; flat?: boolean; rotatable?: boolean }

export const FURNITURE_SPECS: Record<FurnitureType, Spec> = {
  sofa: { shape: 'box', size: [4, 1, 2], color: 0x4a4e69 },
  'coffee table': { shape: 'box', size: [1.5, 0.5, 1.5], color: 0x7a8ba0 },
  bed: { shape: 'box', size: [4, 2, 2], color: 0x5a3e4f },
  nightstand: { shape: 'box', size: [1.5, 1.5, 1.5], color: 0x5a3e4f },
  counter: { shape: 'box', size: [3, 0.5, 0.5], color: 0x6b5b96 },
  vanity: { shape: 'box', size: [2, 0.8, 0.5], color: 0x7a8b9e },
  wardrobe: { shape: 'box', size: [2, 2.5, 0.5], color: 0x4a3b5e },
  'fitting-room': { shape: 'box', size: [2, 2.5, 0.5], color: 0xfab1a0 },
  lamp: { shape: 'box', size: [0.5, 1.5, 0.5], color: 0xffa500, rotatable: true },
  plant: { shape: 'sphere', radius: 0.3, color: 0x228b22 },
  rug: { shape: 'plane', size: [3, 2], color: 0xdc143c, flat: true },
  table: { shape: 'box', size: [1.5, 0.5, 1.5], color: 0x8b4513, rotatable: true },
  painting: { shape: 'plane', size: [1, 1.5], color: 0x2f4f4f },
  'display case': { shape: 'box', size: [2, 1, 1], color: 0xd4af37 },
  workbench: { shape: 'box', size: [2.5, 0.9, 1.2], color: 0x8b5a2b, rotatable: true },
  'decorative workshop': { shape: 'box', size: [2.2, 1.1, 1.4], color: 0x6d7f65, rotatable: true },
  'outfit mannequin': { shape: 'box', size: [0.7, 1.8, 0.7], color: 0xc084fc, rotatable: true },
  'atelier pedestal': { shape: 'box', size: [0.8, 1.1, 0.8], color: 0xfbbf24, rotatable: true },
  'atrium planter': { shape: 'sphere', radius: 0.45, color: 0x16a34a },
  'framed memory': { shape: 'plane', size: [1.2, 0.9], color: 0x1e293b, rotatable: true },
  'luna dock': { shape: 'box', size: [0.9, 0.25, 0.9], color: 0x38bdf8, rotatable: true },
  armchair: { shape: 'box', size: [2, 0.8, 2], color: 0x8b5a6b, rotatable: true },
  'dining table': { shape: 'box', size: [4, 0.7, 2], color: 0xdeb887, rotatable: true },
  bookshelf: { shape: 'box', size: [2, 2.5, 0.3], color: 0x5d4037, rotatable: true },
  desk: { shape: 'box', size: [2.5, 0.75, 1.2], color: 0x8b5a2b, rotatable: true },
  dresser: { shape: 'box', size: [1.8, 1.1, 0.5], color: 0x8b5a6b, rotatable: true },
  chair: { shape: 'box', size: [0.6, 0.5, 0.6], color: 0x8b5a6b },
  bathtub: { shape: 'box', size: [2, 0.6, 1], color: 0x5d4037 },
  shower: { shape: 'box', size: [1, 2, 1], color: 0x5d4037 },
  toilet: { shape: 'box', size: [1.5, 0.5, 1], color: 0x5d4037 },
  sink: { shape: 'box', size: [0.8, 0.3, 0.5], color: 0x8b5a6b },
  'wardrobe closet': { shape: 'box', size: [1.5, 2.5, 0.5], color: 0x4a3b5e },
  'pet bed': { shape: 'box', size: [1.1, 0.22, 0.9], color: 0xb7798b, rotatable: true },
  'pet bowl': { shape: 'sphere', radius: 0.18, color: 0x8fb3c9 },
}

/** Emoji used by the hotbar. */
export const FURNITURE_ICONS: Record<FurnitureType, string> = {
  sofa: '🛋️', 'coffee table': '☕', bed: '🛏️', nightstand: '🗄️', counter: '🍳', vanity: '🪞',
  wardrobe: '👗', 'fitting-room': '🚪', lamp: '💡', plant: '🪴', rug: '🟥', table: '🪑',
  painting: '🖼️', 'display case': '💎', workbench: '🛠️', 'decorative workshop': '🧰',
  'outfit mannequin': '👗', 'atelier pedestal': '💍', 'atrium planter': '🌿', 'framed memory': '🖼️', 'luna dock': '🔋',
  armchair: '🪑', 'dining table': '🍽️', bookshelf: '📚', desk: '✏️', dresser: '💄', chair: '💺',
  bathtub: '🛁', shower: '🚿', toilet: '🚰', sink: '🚰', 'wardrobe closet': '👗',
  'pet bed': '🛏️', 'pet bowl': '🥣',
}

let nextId = 0

export function createFurniture(
  type: FurnitureType,
  position: [number, number, number],
  roomId = 'free',
  id?: string,
  rotationY = 0,
): FurnitureItem {
  const spec = FURNITURE_SPECS[type]
  const material = new THREE.MeshStandardMaterial({
    color: spec.color,
    side: spec.shape === 'plane' ? THREE.DoubleSide : THREE.FrontSide,
  })
  let geometry: THREE.BufferGeometry
  if (spec.shape === 'box') geometry = new THREE.BoxGeometry(...spec.size)
  else if (spec.shape === 'sphere') geometry = new THREE.SphereGeometry(spec.radius, 16, 16)
  else geometry = new THREE.PlaneGeometry(...spec.size)
  const furnitureId = id ?? `furn-${nextId++}`
  const mesh = new THREE.Mesh(geometry, material)
  mesh.position.set(...position)
  mesh.castShadow = spec.shape !== 'plane'
  mesh.receiveShadow = true
  if (spec.shape === 'plane' && spec.flat) mesh.rotation.x = -Math.PI / 2
  mesh.rotation.y = rotationY
  mesh.userData.furnitureType = type
  mesh.userData.furnitureId = furnitureId
  return { id: furnitureId, type, mesh, roomId, rotatable: !!spec.rotatable }
}

interface RoomRule {
  keywords: string[]
  items: Array<[FurnitureType, [number, number, number]]>
}

const ROOM_RULES: RoomRule[] = [
  { keywords: ['living', 'sitting'], items: [['sofa', [-2, 0.5, -2]], ['coffee table', [0, 0.25, 0]], ['rug', [0, 0.01, 0]], ['table', [2.5, 0.25, 2]]] },
  { keywords: ['bed'], items: [['bed', [0, 1, 0]], ['nightstand', [-3, 0.75, 2]], ['lamp', [0.5, 1.75, 0.5]], ['plant', [-0.5, 0.3, -0.5]], ['painting', [0, 1.5, 0.5]]] },
  { keywords: ['kitchen', 'cook'], items: [['counter', [0, 0.25, -3]]] },
  { keywords: ['bath'], items: [['vanity', [0, 0.4, -2]], ['bathtub', [0, 0, -1]], ['shower', [0, 0, -2]], ['toilet', [0.5, 0, -1]], ['sink', [-0.5, 0, -1]]] },
  { keywords: ['wardrobe', 'closet'], items: [['wardrobe', [-3, 1.25, 0]], ['wardrobe closet', [-3, 1.25, 0]]] },
  { keywords: ['fitting', 'tryon', 'try-on'], items: [['fitting-room', [0, 1.25, 0]]] },
  { keywords: ['jewel', 'studio', 'boutique'], items: [['display case', [0, 0.5, 0]]] },
  { keywords: ['kitchen', 'cook', 'studio', 'office', 'study', 'boutique'], items: [['workbench', [2.5, 0.45, -2]], ['sink', [1, 0.25, -3]]] },
  { keywords: ['living', 'sitting', 'bed', 'wardrobe', 'closet'], items: [['decorative workshop', [3, 0.55, 2]], ['armchair', [1, 0, -2]], ['bookshelf', [-1, 0, -2]]] },
  { keywords: ['dining'], items: [['dining table', [0, 0.35, 0]], ['chair', [-2, 0, 0]], ['chair', [2, 0, 0]]] },
]

/** Build furniture for each room from its name/function. */
export function buildFurnitureForRooms(rooms: any[]): FurnitureItem[] {
  const out: FurnitureItem[] = []
  const n = rooms.length
  rooms.forEach((room, i) => {
    const roomId = String(room?.room_id ?? i)
    const name = `${room?.room_name ?? ''} ${room?.room_function ?? ''}`.toLowerCase()
    const angle = (i / Math.max(n, 1)) * Math.PI * 2
    const c = room?.center
    const [ox, oz] = c ? [c.x, c.z] : n > 1 ? [Math.cos(angle) * 2.5, Math.sin(angle) * 2.5] : [0, 0]
    for (const rule of ROOM_RULES) {
      if (!rule.keywords.some(k => name.includes(k))) continue
      for (const [type, [x, y, z]] of rule.items) {
        const id = isCraftingStationType(type) ? `station-${roomId}-${type}` : undefined
        out.push(createFurniture(type, [x + ox, y, z + oz], roomId, id, 0))
      }
    }
  })
  return out
}

export function nearestFurniture(
  position: THREE.Vector3,
  items: FurnitureItem[],
  maxDistance = 3,
): { item: FurnitureItem; distance: number } | null {
  let best: { item: FurnitureItem; distance: number } | null = null
  for (const item of items) {
    const d = Math.hypot(item.mesh.position.x - position.x, item.mesh.position.z - position.z)
    if (d <= maxDistance && (!best || d < best.distance)) best = { item, distance: d }
  }
  return best
}

export function nearestStation(
  position: THREE.Vector3,
  items: FurnitureItem[],
  maxDistance = 3,
): StationTarget | null {
  const stations = items.filter(item => stationForFurniture(item))
  const near = nearestFurniture(position, stations, maxDistance)
  if (!near) return null
  const station = stationForFurniture(near.item)
  return station ? { item: near.item, station, distance: near.distance } : null
}

export function interactionLabelForFurniture(item: FurnitureItem, selectedId: string | null): string {
  if (item.type === 'framed memory') return 'Bind gallery capture'
  if (item.type === 'outfit mannequin') return 'Bind saved look'
  if (item.type === 'atelier pedestal') return 'Display VELARIS design'
  if (item.type === 'luna dock') return 'Dock Luna here'
  if (item.id.startsWith('user-') || item.type === 'lamp' || item.type === 'table') {
    return selectedId === item.id ? `Deselect ${item.type}` : `Select ${item.type}`
  }
  switch (item.type) {
    case 'sofa': return 'Sit'
    case 'bed': return 'Rest'
    case 'counter': return 'Inspect counter'
    case 'plant': return 'Water plant'
    case 'painting': return 'Admire artwork'
    case 'workbench': return 'Craft at workbench'
    case 'decorative workshop': return 'Craft at workshop'
    default: return 'Interact with object'
  }
}

export function disposeFurniture(items: FurnitureItem[]) {
  for (const { mesh } of items) {
    mesh.geometry.dispose()
    ;(mesh.material as THREE.Material).dispose()
  }
}

/** Y coordinate that rests a freshly placed item on the floor (paintings hang at eye level). */
export function restingY(type: FurnitureType): number {
  const spec = FURNITURE_SPECS[type]
  if (spec.shape === 'box') return spec.size[1] / 2
  if (spec.shape === 'sphere') return spec.radius
  return spec.flat ? 0.01 : 1.5
}
