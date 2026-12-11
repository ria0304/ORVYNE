/**
 * ORVYNE 3D venues.
 *
 * Every catalogue destination has a real, explorable interior built from
 * procedural geometry: residences, shops, gardens, beaches, a technology lab,
 * a gym, galleries, a theatre and a concert hall. Each blueprint has its own
 * palette, layout, props and interactives rather than reusing one generic
 * room. The same module provides the shared asset factory used by the World
 * Creation Studio, so a saved editor object renders identically during normal
 * venue exploration.
 *
 * Everything here is local geometry/materials - no external asset downloads.
 */

import * as THREE from 'three'
import type { WallCollider } from './collision'
import type { Vec3 } from './editor'

export type VenueStyle = 'gallery' | 'lounge' | 'atelier'

export interface VenueProp {
  assetId: string
  position: Vec3
  rotationY?: number
  scale?: number
}

export interface VenueInteractiveSpec {
  key: string
  kind: 'door' | 'streetlight' | 'bench' | 'info_display' | 'furniture' | 'environmental_control'
  action: string
  label: string
  position: Vec3
  assetId: string
}

export interface VenueBlueprint {
  destinationId: string
  name: string
  style: VenueStyle
  description: string
  size: { width: number; depth: number; height: number }
  palette: { floor: number; wall: number; ceiling: number; accent: number; light: number }
  props: VenueProp[]
  interactives: VenueInteractiveSpec[]
  spawn: Vec3
}

export interface CustomVenueObject {
  id: string
  assetId: string
  position: Vec3
  rotation: Vec3
  scale: Vec3
  group?: string | null
  label?: string
}

const prop = (assetId: string, x: number, z: number, rotationY = 0, scale = 1): VenueProp => ({
  assetId, position: { x, y: 0, z }, rotationY, scale,
})

export const VENUE_BLUEPRINTS: readonly VenueBlueprint[] = [
  {
    destinationId: 'orvyne-museum',
    name: 'ORVYNE Museum',
    style: 'gallery',
    description: 'A marble gallery of light, paintings and quiet benches. The first fully explorable venue.',
    size: { width: 18, depth: 24, height: 6 },
    palette: { floor: 0xd8d2c6, wall: 0xe9e3d8, ceiling: 0xf2eee7, accent: 0xb08d57, light: 0xfff2d8 },
    props: [
      prop('column-marble', -6, -8), prop('column-marble', 6, -8),
      prop('column-marble', -6, -1), prop('column-marble', 6, -1),
      prop('column-marble', -6, 6), prop('column-marble', 6, 6),
      prop('wall-art-frame', -5.5, -11.5, Math.PI / 2), prop('wall-art-frame', 0, -11.5, Math.PI / 2),
      prop('wall-art-frame', 5.5, -11.5, Math.PI / 2),
      prop('wall-art-frame', -11.5, -4, 0), prop('wall-art-frame', -11.5, 2, 0),
      prop('wall-art-frame', 11.5, -4, Math.PI), prop('wall-art-frame', 11.5, 2, Math.PI),
      prop('pedestal-marble', -3, -5), prop('sculpture-orb', -3, -5),
      prop('pedestal-marble', 3, -5), prop('sculpture-orb', 3, -5),
      prop('planter-tall', -8, 10), prop('planter-tall', 8, 10),
      prop('planter-tall', -8, -11), prop('planter-tall', 8, -11),
      prop('reception-desk', 6.5, 10, Math.PI),
      prop('velvet-rope', -2.5, -5), prop('velvet-rope', 2.5, -5),
      prop('rug-wool', 0, 1, 0, 2.2),
      prop('bench-park', -3.5, 2, Math.PI / 2), prop('bench-park', 3.5, 2, -Math.PI / 2),
      prop('lamp-pendant', 0, -5), prop('lamp-pendant', 0, 4),
    ],
    interactives: [
      { key: 'museum:entrance-door', kind: 'door', action: 'open', label: 'Entrance doors', position: { x: 0, y: 0, z: 11.7 }, assetId: 'door-oak' },
      { key: 'museum:collection-plaque', kind: 'info_display', action: 'read', label: 'Collection plaque', position: { x: -6, y: 0, z: 9 }, assetId: 'kiosk-display' },
      { key: 'museum:rest-bench', kind: 'bench', action: 'sit', label: 'Gallery bench', position: { x: 0, y: 0, z: 7 }, assetId: 'bench-park' },
      { key: 'museum:gallery-light', kind: 'streetlight', action: 'toggle', label: 'Gallery lamp', position: { x: -8, y: 0, z: 4 }, assetId: 'lamp-floor' },
    ],
    spawn: { x: 0, y: 1.6, z: 8.5 },
  },
  {
    destinationId: 'wellness-centre',
    name: 'Wellness Centre',
    style: 'lounge',
    description: 'Thermal pool, tea lounge and a quiet room in warm stone. A social lounge to slow down in.',
    size: { width: 16, depth: 20, height: 5 },
    palette: { floor: 0xa8a29a, wall: 0xd8d4ca, ceiling: 0xdedbd3, accent: 0x5f8f86, light: 0xffe9cf },
    props: [
      prop('pool-water', 0, -4, 0, 1),
      prop('lounger', -4.5, -1, Math.PI / 2), prop('lounger', -3, -1, Math.PI / 2), prop('lounger', 3, -1, -Math.PI / 2),
      prop('plant-palm', -6.5, 7), prop('plant-palm', 6.5, 7), prop('plant-fern', -6.5, -7), prop('plant-fern', 6.5, -7),
      prop('counter-marble', 4.5, 7.5, Math.PI / 2),
      prop('candle-cluster', -5.5, 3), prop('candle-cluster', 5.5, 3),
      prop('rug-wool', 0, 4, 0, 1.8),
      prop('armchair-linen', -2.5, 4.5, Math.PI), prop('armchair-linen', 2.5, 4.5, Math.PI),
      prop('lamp-pendant', 0, 4), prop('lamp-pendant', 0, -4),
      prop('screen-display', 0, 9.4, Math.PI),
    ],
    interactives: [
      { key: 'wellness:entrance-door', kind: 'door', action: 'open', label: 'Entrance doors', position: { x: 0, y: 0, z: 9.7 }, assetId: 'door-oak' },
      { key: 'wellness:tea-counter', kind: 'info_display', action: 'read', label: 'Tea menu', position: { x: 5.5, y: 0, z: 6 }, assetId: 'kiosk-display' },
      { key: 'wellness:pool-bench', kind: 'bench', action: 'sit', label: 'Poolside bench', position: { x: 0, y: 0, z: 0.5 }, assetId: 'bench-park' },
      { key: 'wellness:climate-control', kind: 'environmental_control', action: 'cycle', label: 'Climate controls', position: { x: -5, y: 0, z: 9 }, assetId: 'kiosk-display' },
    ],
    spawn: { x: 0, y: 1.6, z: 7 },
  },
  {
    destinationId: 'furniture-market',
    name: 'Furniture Market Atelier',
    style: 'atelier',
    description: 'A timber workshop and showroom where furniture can be tried, compared and collected.',
    size: { width: 20, depth: 22, height: 5.5 },
    palette: { floor: 0x8a6b4d, wall: 0xcfc3b2, ceiling: 0xb9ac9a, accent: 0x9c6b3f, light: 0xffe3b8 },
    props: [
      prop('workbench-atelier', -5, -6), prop('workbench-atelier', 5, -6),
      prop('shelf-books', -9.2, -2, Math.PI / 2), prop('shelf-books', 9.2, -2, -Math.PI / 2),
      prop('sofa-modern', -4, 3, Math.PI), prop('sofa-modern', 4, 3, Math.PI),
      prop('dining-table-oak', 0, -1), prop('stool-round', 0, -3), prop('stool-round', -1.4, -1), prop('stool-round', 1.4, -1),
      prop('fabric-roll', -8.5, 6), prop('fabric-roll', -7, 6.4), prop('fabric-roll', -5.5, 6),
      prop('lamp-pendant', -4, 3), prop('lamp-pendant', 4, 3), prop('lamp-pendant', 0, -1),
      prop('plant-fern', -9, 9), prop('plant-fern', 9, 9),
      prop('bed-platform', 6.5, 7.5, -Math.PI / 2),
    ],
    interactives: [
      { key: 'atelier:entrance-door', kind: 'door', action: 'open', label: 'Workshop doors', position: { x: 0, y: 0, z: 10.7 }, assetId: 'door-oak' },
      { key: 'atelier:price-book', kind: 'info_display', action: 'read', label: 'Collection catalogue', position: { x: 8, y: 0, z: 8 }, assetId: 'kiosk-display' },
      { key: 'atelier:try-chair', kind: 'furniture', action: 'sit', label: 'Try the armchair', position: { x: 0, y: 0, z: 5.5 }, assetId: 'armchair-linen' },
      { key: 'atelier:showroom-light', kind: 'streetlight', action: 'toggle', label: 'Showroom light', position: { x: -8, y: 0, z: 8 }, assetId: 'lamp-floor' },
    ],
    spawn: { x: 0, y: 1.6, z: 8.5 },
  },
  {
    destinationId: 'luxury-shopping-avenue',
    name: 'Luxury Shopping Avenue',
    style: 'gallery',
    description: 'A brass-and-marble boutique promenade with window displays, a lounge and a personal shopping counter.',
    size: { width: 20, depth: 26, height: 5.5 },
    palette: { floor: 0xcfc6b8, wall: 0xe6dfd4, ceiling: 0xf0ebe2, accent: 0xb08d57, light: 0xfff0d0 },
    props: [
      prop('column-marble', -7, -8), prop('column-marble', 7, -8), prop('column-marble', -7, 0), prop('column-marble', 7, 0),
      prop('display-vitrine', -8, -4), prop('display-vitrine', 8, -4), prop('display-vitrine', -8, 4), prop('display-vitrine', 8, 4),
      prop('wall-art-frame', -11.4, -6, 0), prop('wall-art-frame', -11.4, -2, 0), prop('wall-art-frame', 11.4, -6, Math.PI),
      prop('counter-marble', 5, 9, Math.PI / 2), prop('sofa-modern', -4, 8, Math.PI), prop('armchair-linen', 0, 8.5, Math.PI),
      prop('rug-wool', 0, 8, 0, 1.6), prop('plant-palm', -8, 11), prop('plant-palm', 8, 11),
      prop('lamp-pendant', -4, -4), prop('lamp-pendant', 4, -4), prop('lamp-pendant', 0, 8),
      prop('fountain-stone', 0, -9, 0, 0.8),
    ],
    interactives: [
      { key: 'avenue:entrance-door', kind: 'door', action: 'open', label: 'Boutique doors', position: { x: 0, y: 0, z: 12.7 }, assetId: 'door-oak' },
      { key: 'avenue:lookbook', kind: 'info_display', action: 'read', label: 'Seasonal lookbook', position: { x: -5, y: 0, z: 10 }, assetId: 'kiosk-display' },
      { key: 'avenue:lounge-bench', kind: 'bench', action: 'sit', label: 'Lounge seat', position: { x: 2, y: 0, z: 8 }, assetId: 'bench-park' },
      { key: 'avenue:window-light', kind: 'streetlight', action: 'toggle', label: 'Window lighting', position: { x: 8, y: 0, z: 8 }, assetId: 'lamp-floor' },
    ],
    spawn: { x: 0, y: 1.6, z: 10.5 },
  },
  {
    destinationId: 'jewellery-district',
    name: 'Jewellery District',
    style: 'gallery',
    description: 'Vitrines of light and velvet, a gem counter and the VELARIS exhibition wall.',
    size: { width: 16, depth: 20, height: 5 },
    palette: { floor: 0x4a4038, wall: 0x6b5a4a, ceiling: 0x3c332b, accent: 0xd8b98a, light: 0xffe6b8 },
    props: [
      prop('display-vitrine', -5, -6), prop('display-vitrine', 0, -6), prop('display-vitrine', 5, -6),
      prop('pedestal-marble', -4, 0), prop('sculpture-orb', -4, 0), prop('pedestal-marble', 4, 0), prop('sculpture-orb', 4, 0),
      prop('velvet-rope', -6, -3), prop('velvet-rope', 6, -3),
      prop('counter-marble', 0, 7, 0), prop('wall-art-frame', -8.4, -2, 0), prop('wall-art-frame', 8.4, -2, Math.PI),
      prop('armchair-linen', -5, 7, Math.PI / 2), prop('armchair-linen', 5, 7, -Math.PI / 2),
      prop('lamp-pendant', 0, -6), prop('lamp-pendant', 0, 3), prop('plant-fern', -7, 8), prop('plant-fern', 7, 8),
    ],
    interactives: [
      { key: 'jewellery:entrance-door', kind: 'door', action: 'open', label: 'Atelier doors', position: { x: 0, y: 0, z: 9.7 }, assetId: 'door-oak' },
      { key: 'jewellery:gem-counter', kind: 'info_display', action: 'read', label: 'Gem counter', position: { x: 0, y: 0, z: 6 }, assetId: 'kiosk-display' },
      { key: 'jewellery:consult-chair', kind: 'furniture', action: 'sit', label: 'Consultation chair', position: { x: 0, y: 0, z: 3 }, assetId: 'armchair-linen' },
      { key: 'jewellery:vitrine-light', kind: 'streetlight', action: 'toggle', label: 'Vitrine lighting', position: { x: -6, y: 0, z: 2 }, assetId: 'lamp-floor' },
    ],
    spawn: { x: 0, y: 1.6, z: 8 },
  },
  {
    destinationId: 'libraries-bookstores',
    name: 'Libraries & Bookstores',
    style: 'lounge',
    description: 'A warm reading room of tall shelves, long tables and quiet corners.',
    size: { width: 18, depth: 22, height: 5.5 },
    palette: { floor: 0x6b4f32, wall: 0x8a6f52, ceiling: 0x5a4632, accent: 0xd8b98a, light: 0xffe2b8 },
    props: [
      prop('shelf-books', -8.4, -8, Math.PI / 2), prop('shelf-books', -8.4, -5, Math.PI / 2), prop('shelf-books', -8.4, -2, Math.PI / 2),
      prop('shelf-books', 8.4, -8, -Math.PI / 2), prop('shelf-books', 8.4, -5, -Math.PI / 2), prop('shelf-books', 8.4, -2, -Math.PI / 2),
      prop('dining-table-oak', 0, -2), prop('dining-table-oak', 0, 3),
      prop('stool-round', -2.5, -2), prop('stool-round', 2.5, -2), prop('stool-round', -2.5, 3), prop('stool-round', 2.5, 3),
      prop('armchair-linen', -5, 7, Math.PI / 2), prop('armchair-linen', 5, 7, -Math.PI / 2),
      prop('rug-wool', 0, 6, 0, 1.8), prop('book-stack', 0, 1), prop('book-stack', -1.5, -1), prop('book-stack', 1.5, 4),
      prop('plant-fern', -7, 9), prop('plant-fern', 7, 9), prop('lamp-pendant', 0, -2), prop('lamp-pendant', 0, 3),
    ],
    interactives: [
      { key: 'library:entrance-door', kind: 'door', action: 'open', label: 'Reading-room doors', position: { x: 0, y: 0, z: 10.7 }, assetId: 'door-oak' },
      { key: 'library:catalogue', kind: 'info_display', action: 'read', label: 'Card catalogue', position: { x: -4, y: 0, z: 8 }, assetId: 'kiosk-display' },
      { key: 'library:reading-bench', kind: 'bench', action: 'sit', label: 'Reading bench', position: { x: 0, y: 0, z: 6 }, assetId: 'bench-park' },
      { key: 'library:reading-chair', kind: 'furniture', action: 'sit', label: 'Reading chair', position: { x: 4, y: 0, z: 7 }, assetId: 'armchair-linen' },
    ],
    spawn: { x: 0, y: 1.6, z: 9 },
  },
  {
    destinationId: 'botanical-gardens',
    name: 'Botanical Gardens Glasshouse',
    style: 'lounge',
    description: 'A high glasshouse of palms, fern beds and a central fountain.',
    size: { width: 20, depth: 24, height: 7 },
    palette: { floor: 0x8f8a80, wall: 0xb9c4b4, ceiling: 0xcfe0d8, accent: 0x4f7a45, light: 0xf2ffd8 },
    props: [
      prop('fountain-stone', 0, -2, 0, 1.2),
      prop('glasshouse-bed', -6, -6), prop('glasshouse-bed', 6, -6), prop('glasshouse-bed', -6, 2), prop('glasshouse-bed', 6, 2),
      prop('plant-palm', -8, -9), prop('plant-palm', 8, -9), prop('plant-palm', -8, 7), prop('plant-palm', 8, 7),
      prop('plant-fern', -3, -8), prop('plant-fern', 3, -8), prop('plant-fern', -3, 6), prop('plant-fern', 3, 6),
      prop('bench-park', -5, 8, Math.PI / 2), prop('bench-park', 5, 8, -Math.PI / 2),
      prop('lamp-pendant', 0, -6), prop('lamp-pendant', 0, 4), prop('rug-wool', 0, 8, 0, 1.5),
    ],
    interactives: [
      { key: 'gardens:entrance-door', kind: 'door', action: 'open', label: 'Glasshouse doors', position: { x: 0, y: 0, z: 11.7 }, assetId: 'door-oak' },
      { key: 'gardens:plant-label', kind: 'info_display', action: 'read', label: 'Species labels', position: { x: -4, y: 0, z: 9 }, assetId: 'kiosk-display' },
      { key: 'gardens:fountain-bench', kind: 'bench', action: 'sit', label: 'Fountain bench', position: { x: 0, y: 0, z: 1 }, assetId: 'bench-park' },
      { key: 'gardens:climate-control', kind: 'environmental_control', action: 'cycle', label: 'Glasshouse climate', position: { x: 4, y: 0, z: 9 }, assetId: 'kiosk-display' },
    ],
    spawn: { x: 0, y: 1.6, z: 10 },
  },
  {
    destinationId: 'entertainment-complex',
    name: 'Entertainment Complex',
    style: 'atelier',
    description: 'Arcade cabinets, a ticket kiosk and a lounge under midnight lights.',
    size: { width: 20, depth: 24, height: 6 },
    palette: { floor: 0x2a2733, wall: 0x3a3447, ceiling: 0x1f1c28, accent: 0x7d5fff, light: 0xa88bff },
    props: [
      prop('arcade-cabinet', -7, -8, 0), prop('arcade-cabinet', -4, -8, 0), prop('arcade-cabinet', -1, -8, 0),
      prop('arcade-cabinet', 2, -8, 0), prop('arcade-cabinet', 5, -8, 0),
      prop('screen-display', 0, -11, Math.PI / 2),
      prop('counter-marble', 6, 6, Math.PI / 2), prop('sofa-modern', -4, 7, Math.PI), prop('armchair-linen', 0, 7.5, Math.PI),
      prop('stool-round', 3, 4), prop('stool-round', 4.5, 4),
      prop('lamp-pendant', -5, -2), prop('lamp-pendant', 0, -2), prop('lamp-pendant', 5, -2),
      prop('plant-palm', -8, 9), prop('plant-palm', 8, 9), prop('rug-wool', 0, 7, 0, 1.8),
    ],
    interactives: [
      { key: 'entertainment:entrance-door', kind: 'door', action: 'open', label: 'Complex doors', position: { x: 0, y: 0, z: 11.7 }, assetId: 'door-oak' },
      { key: 'entertainment:ticket-kiosk', kind: 'info_display', action: 'read', label: 'Ticket kiosk', position: { x: -5, y: 0, z: 9 }, assetId: 'kiosk-display' },
      { key: 'entertainment:lounge-seat', kind: 'bench', action: 'sit', label: 'Lounge seat', position: { x: 2, y: 0, z: 7 }, assetId: 'bench-park' },
      { key: 'entertainment:arcade-light', kind: 'streetlight', action: 'toggle', label: 'Arcade lights', position: { x: 5, y: 0, z: 9 }, assetId: 'lamp-floor' },
    ],
    spawn: { x: 0, y: 1.6, z: 9.5 },
  },
]

const VENUE_INDEX = new Map(VENUE_BLUEPRINTS.map(venue => [venue.destinationId, venue]))

export function getVenueBlueprint(destinationId: string): VenueBlueprint | undefined {
  return VENUE_INDEX.get(destinationId)
}

export function venueDestinationIds(): string[] {
  return VENUE_BLUEPRINTS.map(venue => venue.destinationId)
}

// ── Shared procedural asset factory ─────────────────────────────────────────

const material = (color: number, options: THREE.MeshStandardMaterialParameters = {}) =>
  new THREE.MeshStandardMaterial({ color, roughness: 0.78, metalness: 0.04, ...options })

function boxMesh(width: number, height: number, depth: number, mat: THREE.Material, x = 0, y = 0, z = 0): THREE.Mesh {
  const mesh = new THREE.Mesh(new THREE.BoxGeometry(width, height, depth), mat)
  mesh.position.set(x, y, z)
  mesh.castShadow = true
  mesh.receiveShadow = true
  return mesh
}

function cylinderMesh(radius: number, height: number, mat: THREE.Material, x = 0, y = 0, z = 0, segments = 16): THREE.Mesh {
  const mesh = new THREE.Mesh(new THREE.CylinderGeometry(radius, radius, height, segments), mat)
  mesh.position.set(x, y, z)
  mesh.castShadow = true
  return mesh
}

function sphereMesh(radius: number, mat: THREE.Material, x = 0, y = 0, z = 0, detail = 16): THREE.Mesh {
  const mesh = new THREE.Mesh(new THREE.SphereGeometry(radius, detail, detail), mat)
  mesh.position.set(x, y, z)
  return mesh
}

/** Footprint radius used for walk collision. */
export const ASSET_COLLISION_RADIUS: Record<string, number> = {
  'sofa-modern': 0.9, 'armchair-linen': 0.5, 'dining-table-oak': 0.9, 'bed-platform': 1.1,
  'lamp-floor': 0.25, 'lamp-pendant': 0, 'rug-wool': 0, 'plant-palm': 0.4, 'plant-fern': 0.35,
  'wall-art-frame': 0, 'shelf-books': 0.5, 'counter-marble': 0.8, 'window-tall': 0, 'door-oak': 0,
  'fountain-stone': 1.1, 'bench-park': 0.6, 'column-marble': 0.5, 'pedestal-marble': 0.4,
  'sculpture-orb': 0, 'planter-tall': 0.5, 'reception-desk': 1.0, 'velvet-rope': 0.5,
  'pool-water': 0, 'lounger': 0.7, 'candle-cluster': 0.3, 'workbench-atelier': 0.9,
  'fabric-roll': 0.4, 'stool-round': 0.3, 'screen-display': 0.4, 'kiosk-display': 0.4,
  'display-vitrine': 0.5, 'book-stack': 0.25, 'arcade-cabinet': 0.5, 'glasshouse-bed': 1.0,
  'harbor-boat': 1.0, 'fireplace-stone': 1.1, 'tech-terminal': 0.4, 'market-stall': 1.0,
  'beach-umbrella': 0.3, 'carousel-horse': 0.5, 'gym-equipment': 0.8, 'piano-grand': 1.1,
  'theatre-stage': 2.2, 'festival-lantern': 0.25,
}

/** Build one ORVYNE asset from primitive geometry. Unknown ids get a labelled stand-in. */
export function createAssetMesh(assetId: string): THREE.Object3D {
  const group = new THREE.Group()
  group.name = assetId
  switch (assetId) {
    case 'sofa-modern': {
      const fabric = material(0x6f7f8f)
      group.add(boxMesh(2.2, 0.35, 0.9, fabric, 0, 0.28, 0))
      group.add(boxMesh(2.2, 0.45, 0.22, fabric, 0, 0.55, -0.36))
      group.add(boxMesh(0.22, 0.45, 0.9, fabric, -1.0, 0.45, 0))
      group.add(boxMesh(0.22, 0.45, 0.9, fabric, 1.0, 0.45, 0))
      group.add(boxMesh(0.9, 0.14, 0.78, material(0x8596a6), -0.5, 0.5, 0.02))
      group.add(boxMesh(0.9, 0.14, 0.78, material(0x8596a6), 0.5, 0.5, 0.02))
      break
    }
    case 'armchair-linen': {
      const linen = material(0xcbb9a0)
      group.add(boxMesh(0.85, 0.3, 0.8, linen, 0, 0.32, 0))
      group.add(boxMesh(0.85, 0.55, 0.16, linen, 0, 0.62, -0.32))
      group.add(boxMesh(0.14, 0.4, 0.8, linen, -0.36, 0.45, 0))
      group.add(boxMesh(0.14, 0.4, 0.8, linen, 0.36, 0.45, 0))
      break
    }
    case 'dining-table-oak': {
      const oak = material(0x8a5a2b)
      group.add(boxMesh(1.6, 0.09, 0.9, oak, 0, 0.75, 0))
      for (const x of [-0.68, 0.68]) for (const z of [-0.34, 0.34]) group.add(boxMesh(0.09, 0.72, 0.09, oak, x, 0.36, z))
      break
    }
    case 'bed-platform': {
      group.add(boxMesh(1.8, 0.3, 2.1, material(0x6d5b4b), 0, 0.2, 0))
      group.add(boxMesh(1.7, 0.22, 2.0, material(0xd8d4cc), 0, 0.46, 0))
      group.add(boxMesh(1.7, 0.12, 1.3, material(0x7f8fa6), 0, 0.6, 0.3))
      group.add(boxMesh(1.8, 0.75, 0.12, material(0x6d5b4b), 0, 0.6, -1.0))
      break
    }
    case 'lamp-floor': {
      const metal = material(0x9c8a6a, { metalness: 0.5, roughness: 0.4 })
      group.add(cylinderMesh(0.22, 0.05, metal, 0, 0.03, 0))
      group.add(cylinderMesh(0.035, 1.6, metal, 0, 0.82, 0))
      const shade = new THREE.Mesh(new THREE.ConeGeometry(0.3, 0.35, 20, 1, true), material(0xf0e0b8, { emissive: 0xffdda0, emissiveIntensity: 0.6, side: THREE.DoubleSide }))
      shade.position.set(0, 1.68, 0)
      group.add(shade)
      break
    }
    case 'lamp-pendant': {
      group.add(cylinderMesh(0.02, 0.8, material(0x3a3a3a), 0, 2.4, 0))
      const shade = new THREE.Mesh(new THREE.ConeGeometry(0.36, 0.32, 20, 1, true), material(0xf6e7c8, { emissive: 0xffdda0, emissiveIntensity: 0.7, side: THREE.DoubleSide }))
      shade.position.set(0, 1.95, 0)
      group.add(shade)
      break
    }
    case 'rug-wool': {
      const rug = new THREE.Mesh(new THREE.PlaneGeometry(3, 2.2), material(0x9b7e6a, { roughness: 1 }))
      rug.rotation.x = -Math.PI / 2
      rug.position.y = 0.012
      group.add(rug)
      break
    }
    case 'plant-palm': {
      group.add(cylinderMesh(0.3, 0.5, material(0x8a6f52), 0, 0.25, 0))
      for (let i = 0; i < 6; i += 1) {
        const leaf = boxMesh(0.1, 1.1, 0.36, material(0x4f7a45), 0, 1.0, 0)
        leaf.rotation.z = Math.PI / 3.2
        leaf.rotation.y = (i / 6) * Math.PI * 2
        group.add(leaf)
      }
      break
    }
    case 'plant-fern': {
      group.add(cylinderMesh(0.24, 0.35, material(0x8a6f52), 0, 0.17, 0))
      for (let i = 0; i < 7; i += 1) {
        const leaf = boxMesh(0.08, 0.55, 0.22, material(0x5d8a4f), 0, 0.55, 0)
        leaf.rotation.z = Math.PI / 3.4
        leaf.rotation.y = (i / 7) * Math.PI * 2
        group.add(leaf)
      }
      break
    }
    case 'wall-art-frame': {
      const frame = boxMesh(1.5, 1.0, 0.08, material(0x6b4f32), 0, 1.7, 0)
      group.add(frame)
      group.add(boxMesh(1.3, 0.82, 0.02, material(0x7d8fa1), 0, 1.7, 0.05))
      group.add(boxMesh(0.5, 0.3, 0.015, material(0xd8b98a), -0.2, 1.7, 0.07))
      break
    }
    case 'shelf-books': {
      const wood = material(0x6b4f32)
      group.add(boxMesh(1.4, 2.0, 0.35, wood, 0, 1.0, 0))
      for (let i = 0; i < 4; i += 1) group.add(boxMesh(1.24, 0.36, 0.3, material([0x7d5a50, 0x4f6d7a, 0x8a7a4f, 0x5f7a63][i]), 0, 0.3 + i * 0.46, 0.04))
      break
    }
    case 'counter-marble': {
      group.add(boxMesh(2.0, 0.9, 0.6, material(0x7a6a58), 0, 0.45, 0))
      group.add(boxMesh(2.1, 0.08, 0.7, material(0xe4e2dc, { roughness: 0.3 }), 0, 0.94, 0))
      break
    }
    case 'window-tall': {
      group.add(boxMesh(1.2, 2.4, 0.08, material(0xcfd8dc, { transparent: true, opacity: 0.45 }), 0, 1.3, 0))
      group.add(boxMesh(1.35, 0.1, 0.12, material(0x6b5a42), 0, 2.55, 0))
      group.add(boxMesh(1.35, 0.1, 0.12, material(0x6b5a42), 0, 0.1, 0))
      break
    }
    case 'door-oak': {
      const pivot = new THREE.Group()
      pivot.name = 'door-pivot'
      const panel = boxMesh(1.5, 2.4, 0.1, material(0x7a5433), 0.75, 1.2, 0)
      pivot.add(panel)
      pivot.add(sphereMesh(0.05, material(0xd4af37, { metalness: 0.8, roughness: 0.2 }), 1.32, 1.15, 0.08))
      group.add(boxMesh(1.9, 2.6, 0.18, material(0x5c4028), 0, 1.3, -0.05))
      group.add(pivot)
      break
    }
    case 'fountain-stone': {
      const stone = material(0x9a9a94, { roughness: 0.95 })
      group.add(cylinderMesh(1.0, 0.35, stone, 0, 0.17, 0, 24))
      group.add(cylinderMesh(0.16, 0.9, stone, 0, 0.6, 0))
      group.add(sphereMesh(0.3, material(0x6fa8b8, { transparent: true, opacity: 0.7 }), 0, 1.1, 0))
      break
    }
    case 'bench-park': {
      const wood = material(0x7a5a3a)
      group.add(boxMesh(1.6, 0.08, 0.42, wood, 0, 0.45, 0))
      group.add(boxMesh(1.6, 0.38, 0.06, wood, 0, 0.72, -0.18))
      group.add(boxMesh(0.08, 0.45, 0.4, material(0x3f3f3f), -0.65, 0.22, 0))
      group.add(boxMesh(0.08, 0.45, 0.4, material(0x3f3f3f), 0.65, 0.22, 0))
      break
    }
    case 'column-marble': {
      const marble = material(0xe6e1d6, { roughness: 0.4 })
      group.add(cylinderMesh(0.42, 4.6, marble, 0, 2.3, 0, 20))
      group.add(boxMesh(0.95, 0.2, 0.95, marble, 0, 0.1, 0))
      group.add(boxMesh(0.95, 0.2, 0.95, marble, 0, 4.7, 0))
      break
    }
    case 'pedestal-marble': {
      group.add(boxMesh(0.6, 1.1, 0.6, material(0xded9cf, { roughness: 0.45 }), 0, 0.55, 0))
      break
    }
    case 'sculpture-orb': {
      group.add(sphereMesh(0.3, material(0xb08d57, { metalness: 0.7, roughness: 0.25 }), 0, 1.35, 0, 24))
      break
    }
    case 'planter-tall': {
      group.add(cylinderMesh(0.4, 0.7, material(0x6d6a62), 0, 0.35, 0))
      group.add(sphereMesh(0.5, material(0x4f7a45), 0, 1.15, 0))
      group.add(sphereMesh(0.34, material(0x5d8a4f), 0.2, 1.5, 0.1))
      break
    }
    case 'reception-desk': {
      group.add(boxMesh(2.4, 1.0, 0.8, material(0x5a4a3a), 0, 0.5, 0))
      group.add(boxMesh(2.5, 0.08, 0.9, material(0xe4e2dc, { roughness: 0.3 }), 0, 1.04, 0))
      group.add(boxMesh(0.4, 0.3, 0.05, material(0x8ab8c8, { emissive: 0x224455 }), 0.6, 0.7, 0.43))
      break
    }
    case 'velvet-rope': {
      group.add(cylinderMesh(0.04, 1.0, material(0xc9a227, { metalness: 0.8, roughness: 0.2 }), -0.6, 0.5, 0))
      group.add(cylinderMesh(0.04, 1.0, material(0xc9a227, { metalness: 0.8, roughness: 0.2 }), 0.6, 0.5, 0))
      const rope = new THREE.Mesh(new THREE.TorusGeometry(0.6, 0.025, 8, 24, Math.PI), material(0x6a1f2a))
      rope.rotation.z = Math.PI
      rope.position.y = 0.95
      group.add(rope)
      break
    }
    case 'pool-water': {
      const water = new THREE.Mesh(new THREE.PlaneGeometry(7, 5, 1, 1), material(0x3f7f8f, { transparent: true, opacity: 0.72, roughness: 0.15, metalness: 0.25 }))
      water.rotation.x = -Math.PI / 2
      water.position.y = 0.06
      group.add(water)
      group.add(boxMesh(7.4, 0.18, 5.4, material(0x8f8a80), 0, 0.02, 0))
      break
    }
    case 'lounger': {
      group.add(boxMesh(0.7, 0.12, 1.8, material(0xd8d4cc), 0, 0.35, 0))
      group.add(boxMesh(0.7, 0.5, 0.1, material(0xd8d4cc), 0, 0.6, -0.82))
      for (const x of [-0.28, 0.28]) for (const z of [-0.7, 0.7]) group.add(boxMesh(0.05, 0.32, 0.05, material(0x6b5a42), x, 0.16, z))
      break
    }
    case 'candle-cluster': {
      for (const [x, z, h] of [[0, 0, 0.5], [0.18, 0.12, 0.34], [-0.16, 0.1, 0.42]] as const) {
        group.add(cylinderMesh(0.05, h, material(0xf1e6cf), x, h / 2, z))
        group.add(sphereMesh(0.035, material(0xffb84d, { emissive: 0xff9a2d, emissiveIntensity: 1.2 }), x, h + 0.04, z, 8))
      }
      break
    }
    case 'workbench-atelier': {
      group.add(boxMesh(2.2, 0.12, 0.9, material(0x6b4a2b), 0, 0.95, 0))
      for (const x of [-0.95, 0.95]) for (const z of [-0.35, 0.35]) group.add(boxMesh(0.1, 0.9, 0.1, material(0x5a3f26), x, 0.45, z))
      group.add(boxMesh(0.4, 0.08, 0.3, material(0x9aa0a6, { metalness: 0.5 }), -0.5, 1.05, 0))
      break
    }
    case 'fabric-roll': {
      const colors = [0x9b6a4f, 0x5f7a63, 0x7d6a8a]
      colors.forEach((color, index) => {
        group.add(cylinderMesh(0.12, 0.8, material(color), index * 0.26 - 0.26, 0.4, 0, 12))
      })
      break
    }
    case 'stool-round': {
      group.add(cylinderMesh(0.28, 0.07, material(0x8a5a2b), 0, 0.55, 0))
      group.add(cylinderMesh(0.05, 0.55, material(0x5a3f26), 0, 0.28, 0))
      group.add(cylinderMesh(0.2, 0.04, material(0x5a3f26), 0, 0.02, 0))
      break
    }
    case 'screen-display': {
      group.add(boxMesh(1.8, 0.9, 0.08, material(0x1d2733), 0, 1.6, 0))
      group.add(boxMesh(1.7, 0.8, 0.02, material(0x3f7f8f, { emissive: 0x1f5f6f, emissiveIntensity: 0.8 }), 0, 1.6, 0.06))
      group.add(boxMesh(0.12, 1.2, 0.12, material(0x333333), 0, 0.7, 0))
      break
    }
    case 'kiosk-display': {
      group.add(boxMesh(0.6, 1.1, 0.45, material(0x3a3f45), 0, 0.55, 0))
      group.add(boxMesh(0.54, 0.4, 0.02, material(0x9ad1e0, { emissive: 0x2f6f7f, emissiveIntensity: 0.9 }), 0, 1.05, 0.24))
      break
    }
    case 'display-vitrine': {
      group.add(boxMesh(0.9, 1.0, 0.5, material(0x3a332c), 0, 0.5, 0))
      group.add(boxMesh(0.82, 0.7, 0.04, material(0xcfe8f0, { transparent: true, opacity: 0.35 }), 0, 1.25, 0.24))
      group.add(boxMesh(0.82, 0.7, 0.04, material(0xcfe8f0, { transparent: true, opacity: 0.35 }), 0, 1.25, -0.24))
      group.add(boxMesh(0.06, 0.7, 0.5, material(0xcfe8f0, { transparent: true, opacity: 0.35 }), -0.4, 1.25, 0))
      group.add(boxMesh(0.06, 0.7, 0.5, material(0xcfe8f0, { transparent: true, opacity: 0.35 }), 0.4, 1.25, 0))
      group.add(sphereMesh(0.1, material(0xd8b98a, { metalness: 0.8, roughness: 0.2 }), 0, 1.2, 0, 12))
      break
    }
    case 'book-stack': {
      const colors = [0x7d5a50, 0x4f6d7a, 0x8a7a4f, 0x5f7a63]
      colors.forEach((color, index) => group.add(boxMesh(0.44 - index * 0.03, 0.1, 0.32, material(color), 0, 0.06 + index * 0.11, 0)))
      break
    }
    case 'arcade-cabinet': {
      group.add(boxMesh(0.8, 1.8, 0.6, material(0x2b2536), 0, 0.9, 0))
      group.add(boxMesh(0.66, 0.5, 0.04, material(0x8f7bff, { emissive: 0x5f3fdf, emissiveIntensity: 1.0 }), 0, 1.35, 0.32))
      group.add(boxMesh(0.66, 0.16, 0.3, material(0x1d1926), 0, 0.95, 0.36))
      group.add(sphereMesh(0.05, material(0xff5f8f), -0.12, 0.99, 0.46, 8))
      group.add(sphereMesh(0.05, material(0x5fffd0), 0.12, 0.99, 0.46, 8))
      break
    }
    case 'glasshouse-bed': {
      group.add(boxMesh(2.2, 0.35, 1.2, material(0x6d6a62), 0, 0.18, 0))
      for (let i = 0; i < 5; i += 1) {
        const plant = createAssetMesh(i % 2 ? 'plant-fern' : 'plant-palm')
        plant.position.set(-0.8 + i * 0.4, 0.3, (i % 2 ? 0.2 : -0.2))
        plant.scale.setScalar(0.55)
        group.add(plant)
      }
      break
    }
    case 'harbor-boat': {
      const hull = material(0x7a4a2b)
      group.add(boxMesh(2.4, 0.5, 0.9, hull, 0, 0.35, 0))
      group.add(boxMesh(2.0, 0.22, 0.7, material(0xcfc6b0), 0, 0.62, 0))
      group.add(cylinderMesh(0.06, 2.2, material(0x6b4a2b), 0, 1.6, 0))
      const sail = new THREE.Mesh(new THREE.PlaneGeometry(1.4, 1.6), material(0xf0ece0, { side: THREE.DoubleSide }))
      sail.position.set(0.55, 1.9, 0)
      sail.rotation.y = Math.PI / 2
      group.add(sail)
      break
    }
    case 'fireplace-stone': {
      const stone = material(0x8a8580, { roughness: 0.95 })
      group.add(boxMesh(2.2, 0.9, 0.6, stone, 0, 0.45, 0))
      group.add(boxMesh(2.4, 0.12, 0.7, material(0x6d6862), 0, 0.94, 0))
      group.add(boxMesh(1.4, 2.4, 0.5, stone, 0, 2.0, 0))
      group.add(boxMesh(1.1, 0.5, 0.2, material(0x2a1f18, { emissive: 0xff7a2d, emissiveIntensity: 1.1 }), 0, 0.35, 0.24))
      break
    }
    case 'tech-terminal': {
      group.add(boxMesh(0.8, 1.0, 0.4, material(0x22262e), 0, 0.5, 0))
      group.add(boxMesh(0.72, 0.5, 0.03, material(0x2f6f8f, { emissive: 0x2fb8d8, emissiveIntensity: 1.0 }), 0, 1.15, 0.2))
      group.add(boxMesh(0.5, 0.05, 0.24, material(0x3a3f45), 0, 0.98, 0.24))
      group.add(sphereMesh(0.03, material(0xff5f8f, { emissive: 0xff2f6f }), -0.15, 0.94, 0.3, 8))
      group.add(sphereMesh(0.03, material(0x5fffd0, { emissive: 0x2fd8a8 }), 0.15, 0.94, 0.3, 8))
      break
    }
    case 'market-stall': {
      group.add(boxMesh(2.0, 0.9, 0.8, material(0x8a5a2b), 0, 0.45, 0))
      for (const x of [-0.85, 0.85]) group.add(cylinderMesh(0.04, 2.0, material(0x6b4a2b), x, 1.9, -0.3))
      const canopy = new THREE.Mesh(new THREE.ConeGeometry(1.7, 0.7, 4), material(0xc0503a))
      canopy.position.set(0, 2.4, 0)
      canopy.rotation.y = Math.PI / 4
      group.add(canopy)
      group.add(boxMesh(0.4, 0.3, 0.3, material(0xd8b98a), -0.55, 1.05, 0))
      group.add(sphereMesh(0.16, material(0xc0503a), 0.2, 1.06, 0))
      group.add(sphereMesh(0.16, material(0xe0a030), 0.55, 1.06, 0))
      break
    }
    case 'beach-umbrella': {
      group.add(cylinderMesh(0.05, 2.2, material(0xe8e2d4), 0, 1.1, 0))
      const canopy = new THREE.Mesh(new THREE.ConeGeometry(1.5, 0.6, 10, 1, true), material(0xe86a5a, { side: THREE.DoubleSide }))
      canopy.position.set(0, 2.2, 0)
      group.add(canopy)
      group.add(cylinderMesh(0.3, 0.14, material(0xcfc6b0), 0, 0.07, 0, 12))
      break
    }
    case 'carousel-horse': {
      group.add(cylinderMesh(0.05, 2.6, material(0xd8b98a, { metalness: 0.6 }), 0, 1.3, 0))
      group.add(boxMesh(0.7, 0.4, 0.3, material(0xf0e6d8), 0, 1.05, 0))
      group.add(boxMesh(0.3, 0.5, 0.24, material(0xf0e6d8), 0.45, 1.35, 0))
      group.add(boxMesh(0.24, 0.6, 0.2, material(0xd8b98a), -0.3, 0.7, 0.08))
      group.add(boxMesh(0.24, 0.6, 0.2, material(0xd8b98a), 0.2, 0.7, -0.08))
      group.add(boxMesh(0.4, 0.1, 0.28, material(0xc0503a), 0, 1.2, 0))
      break
    }
    case 'gym-equipment': {
      const metal = material(0x3a3f45, { metalness: 0.6, roughness: 0.35 })
      for (const x of [-0.6, 0.6]) group.add(cylinderMesh(0.05, 2.0, metal, x, 1.0, 0))
      group.add(cylinderMesh(0.05, 1.4, metal, 0, 2.0, 0))
      group.add(boxMesh(1.2, 0.1, 0.3, material(0x2a2d33), 0, 0.45, 0.5))
      for (const x of [-0.5, 0.5]) group.add(cylinderMesh(0.18, 0.1, material(0x22262e), x, 1.95, 0))
      break
    }
    case 'piano-grand': {
      const black = material(0x141414, { roughness: 0.25, metalness: 0.2 })
      group.add(boxMesh(1.8, 0.28, 1.0, black, 0, 0.8, 0))
      group.add(boxMesh(1.7, 0.06, 0.9, material(0xf2f0ea), 0, 0.95, 0))
      const lid = boxMesh(1.7, 0.04, 0.9, black, 0, 1.02, -0.1)
      lid.rotation.x = -0.28
      group.add(lid)
      group.add(boxMesh(1.5, 0.08, 0.24, material(0xf2f0ea), 0, 0.86, 0.62))
      for (const [x, z] of [[-0.7, -0.35], [0.7, -0.35], [0, 0.4]] as const) group.add(cylinderMesh(0.05, 0.7, black, x, 0.35, z))
      break
    }
    case 'theatre-stage': {
      group.add(boxMesh(6, 0.6, 3, material(0x5a3a2a), 0, 0.3, 0))
      group.add(boxMesh(6, 0.08, 3, material(0x7a5433), 0, 0.64, 0))
      const curtain = boxMesh(6, 3.4, 0.1, material(0x6a1f2a), 0, 2.3, -1.4)
      group.add(curtain)
      for (const x of [-2.7, 2.7]) group.add(boxMesh(0.6, 3.4, 0.2, material(0x561822), x, 2.3, -1.3))
      group.add(boxMesh(6.4, 0.3, 0.3, material(0xd8b98a, { metalness: 0.5 }), 0, 4.1, -1.3))
      break
    }
    case 'festival-lantern': {
      group.add(cylinderMesh(0.05, 3.0, material(0x6b4a2b), 0, 1.5, 0))
      for (const [y, color] of [[2.8, 0xe86a5a], [2.2, 0xe0a030], [1.6, 0x7d5fff]] as const) {
        const lantern = sphereMesh(0.26, material(color, { emissive: color, emissiveIntensity: 0.9 }), 0.3, y, 0, 12)
        lantern.scale.y = 1.2
        group.add(lantern)
        group.add(boxMesh(0.4, 0.03, 0.03, material(0x3a2a1a), 0.15, y + 0.28, 0))
      }
      break
    }
    default: {
      const stand = boxMesh(0.7, 0.7, 0.7, material(0x8a8f98), 0, 0.35, 0)
      group.add(stand)
      break
    }
  }
  group.traverse(child => {
    if ((child as THREE.Mesh).isMesh) {
      child.castShadow = true
      child.receiveShadow = true
    }
  })
  return group
}

// ── Venue shell and interactive handles ─────────────────────────────────────

export interface VenueInteractiveHandle {
  key: string
  kind: string
  action: string
  label: string
  object: THREE.Object3D
  applyState(state: Record<string, unknown>): void
}

export interface VenueBuild {
  group: THREE.Group
  colliders: WallCollider[]
  interactives: VenueInteractiveHandle[]
  customGroup: THREE.Group
  customMeshes: THREE.Object3D[]
  dispose(): void
}

function wallSegment(colliders: WallCollider[], x1: number, z1: number, x2: number, z2: number) {
  colliders.push({ ax: x1, az: z1, bx: x2, bz: z2, r: 0.16 })
}

function buildShell(blueprint: VenueBlueprint): { group: THREE.Group; colliders: WallCollider[] } {
  const group = new THREE.Group()
  group.name = 'venue-shell'
  const { width, depth, height } = blueprint.size
  const colliders: WallCollider[] = []

  const floor = boxMesh(width, 0.2, depth, material(blueprint.palette.floor, { roughness: 0.9 }), 0, -0.1, 0)
  const ceiling = boxMesh(width, 0.2, depth, material(blueprint.palette.ceiling, { roughness: 0.95 }), 0, height, 0)
  group.add(floor, ceiling)

  const wallMat = material(blueprint.palette.wall, { roughness: 0.92 })
  const thickness = 0.3
  const back = boxMesh(width, height, thickness, wallMat, 0, height / 2, -depth / 2)
  const left = boxMesh(thickness, height, depth, wallMat, -width / 2, height / 2, 0)
  const right = boxMesh(thickness, height, depth, wallMat, width / 2, height / 2, 0)
  const entranceWidth = 3.6
  const frontSide = (width - entranceWidth) / 2
  const frontLeft = boxMesh(frontSide, height, thickness, wallMat, -(entranceWidth / 2 + frontSide / 2), height / 2, depth / 2)
  const frontRight = boxMesh(frontSide, height, thickness, wallMat, entranceWidth / 2 + frontSide / 2, height / 2, depth / 2)
  const lintel = boxMesh(entranceWidth, height - 2.9, thickness, wallMat, 0, 2.9 + (height - 2.9) / 2, depth / 2)
  group.add(back, left, right, frontLeft, frontRight, lintel)

  wallSegment(colliders, -width / 2, -depth / 2, width / 2, -depth / 2)
  wallSegment(colliders, -width / 2, -depth / 2, -width / 2, depth / 2)
  wallSegment(colliders, width / 2, -depth / 2, width / 2, depth / 2)
  wallSegment(colliders, -width / 2, depth / 2, -entranceWidth / 2, depth / 2)
  wallSegment(colliders, entranceWidth / 2, depth / 2, width / 2, depth / 2)

  // Skirting and cornice give the room architectural depth.
  const trim = material(blueprint.palette.accent, { metalness: 0.25, roughness: 0.6 })
  group.add(boxMesh(width - 0.4, 0.12, depth - 0.4, trim, 0, 0.06, 0).translateY(0.01))
  group.add(boxMesh(width - 0.6, 0.1, 0.1, trim, 0, height - 0.2, -depth / 2 + 0.15))
  group.add(boxMesh(0.1, 0.1, depth - 0.6, trim, -width / 2 + 0.15, height - 0.2, 0))
  group.add(boxMesh(0.1, 0.1, depth - 0.6, trim, width / 2 - 0.15, height - 0.2, 0))

  return { group, colliders }
}

function buildInteractive(spec: VenueInteractiveSpec, blueprint: VenueBlueprint): VenueInteractiveHandle {
  const object = createAssetMesh(spec.assetId)
  object.position.set(spec.position.x, 0, spec.position.z)
  object.userData.interactiveKey = spec.key
  object.userData.interactiveKind = spec.kind
  object.userData.interactiveAction = spec.action
  object.userData.interactiveLabel = spec.label

  let light: THREE.PointLight | null = null
  if (spec.kind === 'streetlight') {
    light = new THREE.PointLight(blueprint.palette.light, 8, 12)
    light.position.set(0, 1.7, 0)
    object.add(light)
  }

  const applyState = (state: Record<string, unknown>) => {
    if (spec.kind === 'door') {
      const pivot = object.getObjectByName('door-pivot')
      if (pivot) pivot.rotation.y = state.open ? Math.PI / 2.2 : 0
      object.traverse(child => {
        const mesh = child as THREE.Mesh
        if (mesh.isMesh && mesh.material instanceof THREE.MeshStandardMaterial && state.locked) {
          mesh.material.color.offsetHSL(0, 0.1, -0.08)
        }
      })
    } else if (spec.kind === 'streetlight') {
      const on = state.on !== false
      if (light) light.intensity = on ? 8 : 0
      object.traverse(child => {
        const mesh = child as THREE.Mesh
        if (mesh.isMesh && mesh.material instanceof THREE.MeshStandardMaterial) {
          mesh.material.emissiveIntensity = on ? 0.7 : 0.05
        }
      })
    } else if (spec.kind === 'bench' || spec.kind === 'furniture') {
      const occupied = Boolean(state.occupied)
      object.position.y = occupied ? -0.05 : 0
    } else if (spec.kind === 'environmental_control') {
      const preset = String(state.preset ?? 'day')
      const tint: Record<string, number> = { day: 0xfff2d8, evening: 0xffb877, night: 0x5f7fa8, rain: 0x8aa0b0, clear: 0xffffff }
      object.traverse(child => {
        const mesh = child as THREE.Mesh
        if (mesh.isMesh && mesh.material instanceof THREE.MeshStandardMaterial) {
          mesh.material.emissive = new THREE.Color(tint[preset] ?? 0xffffff)
          mesh.material.emissiveIntensity = 0.5
        }
      })
    }
  }
  return { key: spec.key, kind: spec.kind, action: spec.action, label: spec.label, object, applyState }
}

export interface BuildVenueOptions {
  customObjects?: CustomVenueObject[]
}

/** Build a complete explorable venue: shell, props, interactives and user objects. */
export function buildVenueScene(blueprint: VenueBlueprint, options: BuildVenueOptions = {}): VenueBuild {
  const group = new THREE.Group()
  group.name = `venue:${blueprint.destinationId}`
  const shell = buildShell(blueprint)
  group.add(shell.group)
  const colliders = [...shell.colliders]

  for (const entry of blueprint.props) {
    const mesh = createAssetMesh(entry.assetId)
    mesh.position.set(entry.position.x, entry.position.y, entry.position.z)
    mesh.rotation.y = entry.rotationY ?? 0
    mesh.scale.setScalar(entry.scale ?? 1)
    group.add(mesh)
    const radius = ASSET_COLLISION_RADIUS[entry.assetId] ?? 0
    if (radius > 0) colliders.push({ ax: entry.position.x, az: entry.position.z, bx: entry.position.x, bz: entry.position.z, r: radius })
  }

  const interactives = blueprint.interactives.map(spec => {
    const handle = buildInteractive(spec, blueprint)
    group.add(handle.object)
    const radius = ASSET_COLLISION_RADIUS[spec.assetId] ?? 0
    if (radius > 0 && spec.kind !== 'door') {
      colliders.push({ ax: spec.position.x, az: spec.position.z, bx: spec.position.x, bz: spec.position.z, r: radius })
    }
    return handle
  })

  const customGroup = new THREE.Group()
  customGroup.name = 'venue-custom-objects'
  group.add(customGroup)
  const customMeshes: THREE.Object3D[] = []
  for (const entry of options.customObjects ?? []) {
    const mesh = createAssetMesh(entry.assetId)
    mesh.position.set(entry.position.x, entry.position.y, entry.position.z)
    mesh.rotation.set(entry.rotation.x, entry.rotation.y, entry.rotation.z)
    mesh.scale.set(entry.scale.x, entry.scale.y, entry.scale.z)
    mesh.userData.customObjectId = entry.id
    mesh.userData.selectable = true
    if (entry.group) mesh.userData.groupId = entry.group
    customGroup.add(mesh)
    customMeshes.push(mesh)
  }

  return {
    group,
    colliders,
    interactives,
    customGroup,
    customMeshes,
    dispose() {
      group.traverse(child => {
        const mesh = child as THREE.Mesh
        if (!mesh.isMesh) return
        mesh.geometry?.dispose()
        const materials = Array.isArray(mesh.material) ? mesh.material : [mesh.material]
        materials.forEach(entry => entry?.dispose())
      })
      group.clear()
    },
  }
}

/** A small preview thumbnail mesh for the destination card. */
export function createVenuePreview(blueprint: VenueBlueprint): THREE.Group {
  const group = new THREE.Group()
  const floor = boxMesh(6, 0.1, 4, material(blueprint.palette.floor), 0, -0.05, 0)
  const back = boxMesh(6, 2.4, 0.1, material(blueprint.palette.wall), 0, 1.2, -2)
  group.add(floor, back)
  const accent = createAssetMesh(blueprint.props[0]?.assetId ?? 'sofa-modern')
  accent.position.set(0, 0, 0)
  accent.scale.setScalar(0.8)
  group.add(accent)
  return group
}
