import type { ActivityMechanic } from './destinationActivities'
import { activitiesForDestination } from './destinationActivities'
import type { VenueBlueprint, VenueInteractiveSpec, VenueProp } from './venues3d'

/**
 * The 24 catalogue venue blueprints and their activity stations. Pure data
 * plus the deterministic station placement - extracted from venues3d so the
 * shell/builder code stays readable.
 */

const prop = (assetId: string, x: number, z: number, rotationY = 0, scale = 1): VenueProp => ({
  assetId, position: { x, y: 0, z }, rotationY, scale,
})

const BASE_VENUE_BLUEPRINTS: readonly VenueBlueprint[] = [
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
      { key: 'wellness:luna-lounge', kind: 'service', action: 'enter', label: 'Luna lounge', position: { x: 4, y: 0, z: 6 }, assetId: 'reception-desk', service: 'luna' },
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
      { key: 'avenue:wya-wardrobe', kind: 'service', action: 'enter', label: 'WYA wardrobe', position: { x: -7, y: 0, z: 6 }, assetId: 'display-vitrine', service: 'wya' },
      { key: 'avenue:tryon-fitting', kind: 'service', action: 'enter', label: 'TryOn fitting room', position: { x: 7, y: 0, z: 6 }, assetId: 'display-vitrine', service: 'tryon' },
    ],
    spawn: { x: 0, y: 1.6, z: 10.5 },
  },
  {
    destinationId: 'jewellery-district',
    name: 'Jewellery District',
    style: 'gallery',
    description: 'The Velaris boutique: vitrines of light and velvet, a gem counter and the VELARIS exhibition wall.',
    size: { width: 16, depth: 20, height: 5 },
    palette: { floor: 0x4a4038, wall: 0x6b5a4a, ceiling: 0x3c332b, accent: 0xd8b98a, light: 0xffe6b8 },
    props: [
      prop('display-vitrine', -6, -6), prop('display-vitrine', -3, -6), prop('display-vitrine', 0, -6), prop('display-vitrine', 3, -6), prop('display-vitrine', 6, -6),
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
      { key: 'jewellery:velaris-atelier', kind: 'service', action: 'enter', label: 'VELARIS atelier', position: { x: 6, y: 0, z: 4 }, assetId: 'display-vitrine', service: 'velaris' },
      { key: 'jewellery:vitrine-rings', kind: 'service', action: 'enter', label: 'Velaris display case · rings', position: { x: -6, y: 0, z: -6 }, assetId: 'display-vitrine', service: 'velaris' },
      { key: 'jewellery:vitrine-necklaces', kind: 'service', action: 'enter', label: 'Velaris display case · necklaces', position: { x: -3, y: 0, z: -6 }, assetId: 'display-vitrine', service: 'velaris' },
      { key: 'jewellery:vitrine-bracelets', kind: 'service', action: 'enter', label: 'Velaris display case · bracelets', position: { x: 0, y: 0, z: -6 }, assetId: 'display-vitrine', service: 'velaris' },
      { key: 'jewellery:vitrine-earrings', kind: 'service', action: 'enter', label: 'Velaris display case · earrings', position: { x: 3, y: 0, z: -6 }, assetId: 'display-vitrine', service: 'velaris' },
      { key: 'jewellery:vitrine-watches', kind: 'service', action: 'enter', label: 'Velaris display case · watches', position: { x: 6, y: 0, z: -6 }, assetId: 'display-vitrine', service: 'velaris' },
    ],
    spawn: { x: 0, y: 1.6, z: 9 },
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
  {
    destinationId: 'luxury-residences',
    name: 'Luxury Residential District',
    style: 'gallery',
    description: 'A marble courtyard with a fountain, concierge desk and private residence doors.',
    size: { width: 20, depth: 22, height: 5.5 },
    palette: { floor: 0xd8d2c6, wall: 0xe9e3d8, ceiling: 0xf2eee7, accent: 0xb08d57, light: 0xfff2d8 },
    props: [
      prop('column-marble', -7, -7), prop('column-marble', 7, -7), prop('column-marble', -7, 0), prop('column-marble', 7, 0),
      prop('fountain-stone', 0, -5, 0, 1.2),
      prop('reception-desk', -6, 8, Math.PI / 2),
      prop('plant-palm', -8, 7), prop('plant-palm', 8, 7), prop('plant-fern', -8, -8), prop('plant-fern', 8, -8),
      prop('rug-wool', 0, 2, 0, 2.2), prop('bench-park', -4, 2, Math.PI / 2), prop('bench-park', 4, 2, -Math.PI / 2),
      prop('lamp-pendant', 0, -5), prop('lamp-pendant', 0, 4),
    ],
    interactives: [
      { key: 'residences:gate', kind: 'door', action: 'open', label: 'District gate', position: { x: 0, y: 0, z: 10.7 }, assetId: 'door-oak' },
      { key: 'residences:concierge', kind: 'info_display', action: 'read', label: 'Concierge directory', position: { x: -5, y: 0, z: 7 }, assetId: 'kiosk-display' },
      { key: 'residences:courtyard-bench', kind: 'bench', action: 'sit', label: 'Courtyard bench', position: { x: 0, y: 0, z: 2 }, assetId: 'bench-park' },
      { key: 'residences:courtyard-light', kind: 'streetlight', action: 'toggle', label: 'Courtyard lighting', position: { x: 8, y: 0, z: 4 }, assetId: 'lamp-floor' },
    ],
    spawn: { x: 0, y: 1.6, z: 8.5 },
  },
  {
    destinationId: 'apartment-towers',
    name: 'Modern Apartment Complex',
    style: 'atelier',
    description: 'A glass lobby with an elevator bank, resident lounge and rooftop access.',
    size: { width: 16, depth: 20, height: 5.5 },
    palette: { floor: 0xb9bdc2, wall: 0xdfe3e6, ceiling: 0xeef1f3, accent: 0x5f7d8a, light: 0xf2f6ff },
    props: [
      prop('counter-marble', -4, -4, Math.PI / 2), prop('sofa-modern', 3, -3, Math.PI),
      prop('window-tall', -7.7, -5), prop('window-tall', -7.7, 0), prop('window-tall', 7.7, -5), prop('window-tall', 7.7, 0),
      prop('plant-fern', -6, 6), prop('plant-fern', 6, 6), prop('rug-wool', 0, 3, 0, 1.8),
      prop('armchair-linen', -3, 3, Math.PI), prop('shelf-books', 6.5, -6, -Math.PI / 2),
      prop('lamp-pendant', 0, -4), prop('lamp-pendant', 0, 3),
    ],
    interactives: [
      { key: 'apartments:lobby-door', kind: 'door', action: 'open', label: 'Lobby doors', position: { x: 0, y: 0, z: 9.7 }, assetId: 'door-oak' },
      { key: 'apartments:elevator', kind: 'door', action: 'open', label: 'Elevator doors', position: { x: 5, y: 0, z: -8 }, assetId: 'door-oak' },
      { key: 'apartments:directory', kind: 'info_display', action: 'read', label: 'Floor directory', position: { x: -5, y: 0, z: 7 }, assetId: 'kiosk-display' },
      { key: 'apartments:lounge-bench', kind: 'bench', action: 'sit', label: 'Resident lounge seat', position: { x: 2, y: 0, z: 4 }, assetId: 'bench-park' },
    ],
    spawn: { x: 0, y: 1.6, z: 8 },
  },
  {
    destinationId: 'waterfront-residences',
    name: 'Waterfront Residences',
    style: 'lounge',
    description: 'A harbour room with a moored boat, boardwalk benches and the Harbour Ledger archive.',
    size: { width: 20, depth: 24, height: 5.5 },
    palette: { floor: 0x9a8f7d, wall: 0xd6d2c4, ceiling: 0xe4e0d6, accent: 0x4f7f8a, light: 0xfff0d8 },
    props: [
      prop('harbor-boat', -4, -6, Math.PI / 2),
      prop('pool-water', 3, -6, 0, 1.2),
      prop('bench-park', -5, 4, Math.PI / 2), prop('bench-park', 5, 4, -Math.PI / 2),
      prop('plant-palm', -8, 8), prop('plant-palm', 8, 8),
      prop('shelf-books', -8.4, -2, Math.PI / 2), prop('shelf-books', 8.4, -2, -Math.PI / 2),
      prop('counter-marble', 0, 8, 0), prop('rug-wool', 0, 4, 0, 1.8),
      prop('lamp-pendant', 0, -4), prop('lamp-pendant', 0, 5),
    ],
    interactives: [
      { key: 'waterfront:boardwalk-door', kind: 'door', action: 'open', label: 'Boardwalk doors', position: { x: 0, y: 0, z: 11.7 }, assetId: 'door-oak' },
      { key: 'waterfront:archive', kind: 'info_display', action: 'read', label: 'Harbour Ledger archive', position: { x: -4, y: 0, z: 9 }, assetId: 'kiosk-display' },
      { key: 'waterfront:desk', kind: 'info_display', action: 'read', label: 'Archivist desk', position: { x: 4, y: 0, z: 7 }, assetId: 'kiosk-display' },
      { key: 'waterfront:hidden-ledger', kind: 'info_display', action: 'read', label: 'Hidden ledger page', position: { x: -6, y: 0, z: 3 }, assetId: 'kiosk-display' },
      { key: 'waterfront:boardwalk-bench', kind: 'bench', action: 'sit', label: 'Boardwalk bench', position: { x: 0, y: 0, z: 2 }, assetId: 'bench-park' },
      { key: 'waterfront:harbour-light', kind: 'streetlight', action: 'toggle', label: 'Harbour lamp', position: { x: 8, y: 0, z: 3 }, assetId: 'lamp-floor' },
    ],
    spawn: { x: 0, y: 1.6, z: 10 },
  },
  {
    destinationId: 'mountain-retreats',
    name: 'Mountain Retreats',
    style: 'atelier',
    description: 'A timber cabin with a stone fireplace, trail board and warm reading corners.',
    size: { width: 18, depth: 20, height: 5 },
    palette: { floor: 0x6b4f32, wall: 0x8a6f52, ceiling: 0x5a4632, accent: 0x9c6b3f, light: 0xffd9a8 },
    props: [
      prop('fireplace-stone', 0, -7),
      prop('sofa-modern', -4, 0, Math.PI), prop('armchair-linen', 4, 0, Math.PI),
      prop('rug-wool', 0, 1, 0, 2), prop('shelf-books', -7.7, 2, Math.PI / 2), prop('shelf-books', 7.7, 2, -Math.PI / 2),
      prop('dining-table-oak', 0, 6), prop('stool-round', -2, 6), prop('stool-round', 2, 6),
      prop('plant-fern', -6, 8), prop('plant-fern', 6, 8), prop('lamp-pendant', 0, 2),
    ],
    interactives: [
      { key: 'mountain:cabin-door', kind: 'door', action: 'open', label: 'Cabin doors', position: { x: 0, y: 0, z: 9.7 }, assetId: 'door-oak' },
      { key: 'mountain:trail-board', kind: 'info_display', action: 'read', label: 'Trail board', position: { x: -5, y: 0, z: 7 }, assetId: 'kiosk-display' },
      { key: 'mountain:summit-bench', kind: 'bench', action: 'sit', label: 'Summit bench', position: { x: -5, y: 0, z: 4 }, assetId: 'bench-park' },
      { key: 'mountain:fireside-chair', kind: 'furniture', action: 'sit', label: 'Fireside chair', position: { x: 3, y: 0, z: 0 }, assetId: 'armchair-linen' },
      { key: 'mountain:cabin-climate', kind: 'environmental_control', action: 'cycle', label: 'Cabin climate', position: { x: 5, y: 0, z: 7 }, assetId: 'kiosk-display' },
    ],
    spawn: { x: 0, y: 1.6, z: 8.5 },
  },
  {
    destinationId: 'countryside-villas',
    name: 'Countryside Villas',
    style: 'lounge',
    description: 'An orchard greenhouse with long garden paths, planting beds and a villa gate.',
    size: { width: 20, depth: 24, height: 6 },
    palette: { floor: 0x9fae8a, wall: 0xd8e0c8, ceiling: 0xe8f0d8, accent: 0x6f8a4f, light: 0xfff4c8 },
    props: [
      prop('glasshouse-bed', -6, -5), prop('glasshouse-bed', 6, -5), prop('glasshouse-bed', -6, 2), prop('glasshouse-bed', 6, 2),
      prop('fountain-stone', 0, -2, 0, 1.1),
      prop('plant-palm', -8, 8), prop('plant-palm', 8, 8), prop('plant-fern', -3, -8), prop('plant-fern', 3, -8),
      prop('dining-table-oak', 0, 6), prop('bench-park', 4, 9, Math.PI), prop('lamp-pendant', 0, -2), prop('rug-wool', 0, 6, 0, 1.6),
    ],
    interactives: [
      { key: 'villas:gate', kind: 'door', action: 'open', label: 'Villa gate', position: { x: 0, y: 0, z: 11.7 }, assetId: 'door-oak' },
      { key: 'villas:orchard-sign', kind: 'info_display', action: 'read', label: 'Orchard guide', position: { x: -5, y: 0, z: 9 }, assetId: 'kiosk-display' },
      { key: 'villas:garden-bench', kind: 'bench', action: 'sit', label: 'Garden bench', position: { x: 4, y: 0, z: 4 }, assetId: 'bench-park' },
      { key: 'villas:greenhouse-climate', kind: 'environmental_control', action: 'cycle', label: 'Greenhouse climate', position: { x: 5, y: 0, z: 9 }, assetId: 'kiosk-display' },
    ],
    spawn: { x: 0, y: 1.6, z: 9.5 },
  },
  {
    destinationId: 'technology-centre',
    name: 'Technology Centre',
    style: 'atelier',
    description: 'A neon demo hall of terminals, media walls and an avatar testing pod.',
    size: { width: 20, depth: 22, height: 6 },
    palette: { floor: 0x22262e, wall: 0x2f3540, ceiling: 0x1a1e25, accent: 0x2fb8d8, light: 0x9fe8ff },
    props: [
      prop('tech-terminal', -6, -6), prop('tech-terminal', 0, -6), prop('tech-terminal', 6, -6),
      prop('screen-display', 0, -10.4, Math.PI / 2), prop('screen-display', -9.4, 0, Math.PI / 2),
      prop('arcade-cabinet', -7, 4), prop('arcade-cabinet', 7, 4),
      prop('counter-marble', 5, 8, Math.PI / 2), prop('sofa-modern', -4, 7, Math.PI),
      prop('plant-fern', -8, 9), prop('lamp-pendant', 0, -2), prop('lamp-pendant', 0, 5),
    ],
    interactives: [
      { key: 'tech:lab-door', kind: 'door', action: 'open', label: 'Demo hall doors', position: { x: 0, y: 0, z: 10.7 }, assetId: 'door-oak' },
      { key: 'tech:demo-terminal', kind: 'info_display', action: 'read', label: 'Demo terminal', position: { x: -4, y: 0, z: 5 }, assetId: 'kiosk-display' },
      { key: 'tech:avatar-pod', kind: 'furniture', action: 'sit', label: 'Avatar test pod', position: { x: 3, y: 0, z: 2 }, assetId: 'armchair-linen' },
      { key: 'tech:media-wall-light', kind: 'streetlight', action: 'toggle', label: 'Media wall lighting', position: { x: 8, y: 0, z: -2 }, assetId: 'lamp-floor' },
    ],
    spawn: { x: 0, y: 1.6, z: 9 },
  },
  {
    destinationId: 'food-markets',
    name: 'Food Markets',
    style: 'atelier',
    description: 'A spice market of canopied stalls, tasting counters and long communal tables.',
    size: { width: 20, depth: 22, height: 5 },
    palette: { floor: 0x8a6b4d, wall: 0xc8b497, ceiling: 0xb8a184, accent: 0xc0503a, light: 0xffe0b0 },
    props: [
      prop('market-stall', -6, -5), prop('market-stall', 0, -5), prop('market-stall', 6, -5),
      prop('dining-table-oak', -4, 5), prop('dining-table-oak', 4, 5),
      prop('stool-round', -6, 5), prop('stool-round', -2, 5), prop('stool-round', 2, 5), prop('stool-round', 6, 5),
      prop('counter-marble', 7, 8, Math.PI), prop('plant-fern', -8, 8), prop('lamp-pendant', 0, -5), prop('lamp-pendant', 0, 5),
    ],
    interactives: [
      { key: 'markets:gate', kind: 'door', action: 'open', label: 'Market gate', position: { x: 0, y: 0, z: 10.7 }, assetId: 'door-oak' },
      { key: 'markets:menu-board', kind: 'info_display', action: 'read', label: 'Stall menu board', position: { x: -4, y: 0, z: 8 }, assetId: 'kiosk-display' },
      { key: 'markets:tasting-counter', kind: 'furniture', action: 'sit', label: 'Tasting counter', position: { x: 0, y: 0, z: 7.5 }, assetId: 'armchair-linen' },
      { key: 'markets:cooking-stall', kind: 'info_display', action: 'read', label: 'Cooking stall', position: { x: -5, y: 0, z: 3 }, assetId: 'kiosk-display' },
      { key: 'markets:market-lights', kind: 'streetlight', action: 'toggle', label: 'Market string lights', position: { x: 8, y: 0, z: -1 }, assetId: 'lamp-floor' },
    ],
    spawn: { x: 0, y: 1.6, z: 9 },
  },
  {
    destinationId: 'orvyne-beach',
    name: 'ORVYNE Beach',
    style: 'lounge',
    description: 'A sunlit shore with umbrellas, loungers, a boardwalk and the sea at your back.',
    size: { width: 24, depth: 22, height: 4.5 },
    palette: { floor: 0xe0cfa8, wall: 0xbfe0e8, ceiling: 0xd8f0f8, accent: 0x3f8f9f, light: 0xfff2c8 },
    props: [
      prop('pool-water', 0, -7, 0, 1.8),
      prop('beach-umbrella', -7, -2), prop('beach-umbrella', 0, -2), prop('beach-umbrella', 7, -2),
      prop('lounger', -5, 0), prop('lounger', 5, 0),
      prop('plant-palm', -10, 6), prop('plant-palm', 10, 6), prop('bench-park', -4, 6, Math.PI), prop('bench-park', 4, 6, Math.PI),
      prop('lamp-pendant', 0, 2), prop('rug-wool', 0, 4, 0, 1.8),
    ],
    interactives: [
      { key: 'beach:boardwalk-door', kind: 'door', action: 'open', label: 'Boardwalk gate', position: { x: 0, y: 0, z: 10.2 }, assetId: 'door-oak' },
      { key: 'beach:shore-sign', kind: 'info_display', action: 'read', label: 'Shore safety board', position: { x: -6, y: 0, z: 8 }, assetId: 'kiosk-display' },
      { key: 'beach:lounger', kind: 'bench', action: 'sit', label: 'Sun lounger', position: { x: 3, y: 0, z: 2 }, assetId: 'bench-park' },
      { key: 'beach:boardwalk-light', kind: 'streetlight', action: 'toggle', label: 'Boardwalk lamp', position: { x: 8, y: 0, z: 7 }, assetId: 'lamp-floor' },
    ],
    spawn: { x: 0, y: 1.6, z: 8.5 },
  },
  {
    destinationId: 'island-getaway',
    name: 'Island Getaway',
    style: 'lounge',
    description: 'A palm-lagoon pavilion with a diving deck, ferry schedule and picnic corner.',
    size: { width: 20, depth: 22, height: 5 },
    palette: { floor: 0xc8b892, wall: 0xbfe0d0, ceiling: 0xd8f0e4, accent: 0x3f7f6f, light: 0xfff0c8 },
    props: [
      prop('pool-water', 0, -4, 0, 1.5),
      prop('plant-palm', -8, -8), prop('plant-palm', 8, -8), prop('plant-palm', -8, 6), prop('plant-palm', 8, 6),
      prop('lounger', -4, 1), prop('lounger', 4, 1),
      prop('bench-park', 0, 7, Math.PI), prop('fountain-stone', 0, -8, 0, 0.8),
      prop('dining-table-oak', 0, 4), prop('lamp-pendant', 0, -4), prop('lamp-pendant', 0, 4),
    ],
    interactives: [
      { key: 'island:ferry-door', kind: 'door', action: 'open', label: 'Ferry dock doors', position: { x: 0, y: 0, z: 10.2 }, assetId: 'door-oak' },
      { key: 'island:ferry-schedule', kind: 'info_display', action: 'read', label: 'Ferry schedule', position: { x: -6, y: 0, z: 8 }, assetId: 'kiosk-display' },
      { key: 'island:picnic-bench', kind: 'bench', action: 'sit', label: 'Picnic bench', position: { x: 0, y: 0, z: 6.5 }, assetId: 'bench-park' },
      { key: 'island:lagoon-climate', kind: 'environmental_control', action: 'cycle', label: 'Lagoon weather', position: { x: 6, y: 0, z: 8 }, assetId: 'kiosk-display' },
    ],
    spawn: { x: 0, y: 1.6, z: 8.5 },
  },
  {
    destinationId: 'theme-parks',
    name: 'Theme & Amusement Parks',
    style: 'atelier',
    description: 'A candy-lit midway with a carousel, arcade booths and a parade bench.',
    size: { width: 22, depth: 24, height: 7 },
    palette: { floor: 0x6a4f6f, wall: 0x8a5f8f, ceiling: 0x4a3550, accent: 0xff8fb0, light: 0xffd8f0 },
    props: [
      prop('carousel-horse', -6, -6), prop('carousel-horse', -2, -6), prop('carousel-horse', 2, -6), prop('carousel-horse', 6, -6),
      prop('arcade-cabinet', -8, 2), prop('arcade-cabinet', 8, 2),
      prop('bench-park', -5, 5, Math.PI), prop('bench-park', 5, 5, Math.PI),
      prop('counter-marble', 6, 9, Math.PI / 2), prop('plant-palm', -9, 8), prop('plant-palm', 9, 8),
      prop('lamp-pendant', -3, -2), prop('lamp-pendant', 3, -2), prop('lamp-pendant', 0, 6),
    ],
    interactives: [
      { key: 'parks:gate', kind: 'door', action: 'open', label: 'Park gates', position: { x: 0, y: 0, z: 11.7 }, assetId: 'door-oak' },
      { key: 'parks:ticket-kiosk', kind: 'info_display', action: 'read', label: 'Ride tickets', position: { x: -5, y: 0, z: 9 }, assetId: 'kiosk-display' },
      { key: 'parks:parade-bench', kind: 'bench', action: 'sit', label: 'Parade bench', position: { x: 0, y: 0, z: 4 }, assetId: 'bench-park' },
      { key: 'parks:ride-lights', kind: 'streetlight', action: 'toggle', label: 'Midway lights', position: { x: 7, y: 0, z: 6 }, assetId: 'lamp-floor' },
    ],
    spawn: { x: 0, y: 1.6, z: 9.5 },
  },
  {
    destinationId: 'sports-complex',
    name: 'Sports Complex',
    style: 'atelier',
    description: 'A training hall with racks, spectator seating and a live scoreboard.',
    size: { width: 22, depth: 24, height: 7 },
    palette: { floor: 0x5f7f5a, wall: 0xc8d8c0, ceiling: 0xd8e8d0, accent: 0x3f6f3f, light: 0xf0ffe0 },
    props: [
      prop('gym-equipment', -6, -5), prop('gym-equipment', -2, -5), prop('gym-equipment', 2, -5),
      prop('screen-display', 0, -10.4, Math.PI / 2),
      prop('bench-park', -6, 4, Math.PI), prop('bench-park', 0, 4, Math.PI), prop('bench-park', 6, 4, Math.PI),
      prop('counter-marble', 8, 8, Math.PI / 2), prop('plant-fern', -9, 8), prop('plant-fern', 9, -8),
      prop('lamp-pendant', -4, 0), prop('lamp-pendant', 4, 0), prop('rug-wool', 0, 7, 0, 2),
    ],
    interactives: [
      { key: 'sports:gym-door', kind: 'door', action: 'open', label: 'Training hall doors', position: { x: 0, y: 0, z: 11.7 }, assetId: 'door-oak' },
      { key: 'sports:scoreboard', kind: 'info_display', action: 'read', label: 'Live scoreboard', position: { x: -5, y: 0, z: 9 }, assetId: 'kiosk-display' },
      { key: 'sports:spectator-bench', kind: 'bench', action: 'sit', label: 'Spectator seat', position: { x: 0, y: 0, z: 5 }, assetId: 'bench-park' },
      { key: 'sports:hall-climate', kind: 'environmental_control', action: 'cycle', label: 'Hall climate', position: { x: 6, y: 0, z: 9 }, assetId: 'kiosk-display' },
    ],
    spawn: { x: 0, y: 1.6, z: 9.5 },
  },
  {
    destinationId: 'art-galleries',
    name: 'Art Galleries',
    style: 'gallery',
    description: 'A white-cube gallery of changing shows, sculpture plinths and a guestbook bench.',
    size: { width: 16, depth: 20, height: 5.5 },
    palette: { floor: 0xe8e6e2, wall: 0xf4f2ee, ceiling: 0xfaf8f4, accent: 0x333333, light: 0xffffff },
    props: [
      prop('wall-art-frame', -5, -8.6, 0), prop('wall-art-frame', 0, -8.6, 0), prop('wall-art-frame', 5, -8.6, 0),
      prop('wall-art-frame', -6.9, -2, Math.PI / 2), prop('wall-art-frame', 6.9, -2, -Math.PI / 2),
      prop('pedestal-marble', -3, 0), prop('sculpture-orb', -3, 0), prop('pedestal-marble', 3, 0), prop('sculpture-orb', 3, 0),
      prop('bench-park', 0, 4, Math.PI), prop('plant-fern', -6, 7), prop('plant-fern', 6, 7),
      prop('lamp-pendant', 0, -4), prop('lamp-pendant', 0, 3), prop('rug-wool', 0, 4, 0, 1.5),
    ],
    interactives: [
      { key: 'galleries:door', kind: 'door', action: 'open', label: 'Gallery doors', position: { x: 0, y: 0, z: 9.7 }, assetId: 'door-oak' },
      { key: 'galleries:exhibition-plaque', kind: 'info_display', action: 'read', label: 'Exhibition plaque', position: { x: -4, y: 0, z: 7 }, assetId: 'kiosk-display' },
      { key: 'galleries:triptych', kind: 'info_display', action: 'read', label: 'Three-panel triptych', position: { x: -5, y: 0, z: 4 }, assetId: 'kiosk-display' },
      { key: 'galleries:portrait', kind: 'info_display', action: 'read', label: 'Founder portrait', position: { x: 5, y: 0, z: 4 }, assetId: 'kiosk-display' },
      { key: 'galleries:viewing-bench', kind: 'bench', action: 'sit', label: 'Viewing bench', position: { x: 0, y: 0, z: 3 }, assetId: 'bench-park' },
      { key: 'galleries:gallery-light', kind: 'streetlight', action: 'toggle', label: 'Gallery lighting', position: { x: 5, y: 0, z: 6 }, assetId: 'lamp-floor' },
    ],
    spawn: { x: 0, y: 1.6, z: 8 },
  },
  {
    destinationId: 'historical-quarter',
    name: 'Historical Quarter',
    style: 'gallery',
    description: 'Cobblestone streets around a lamplit square with plaques and an old fountain.',
    size: { width: 22, depth: 24, height: 6 },
    palette: { floor: 0x7a7268, wall: 0xb8a890, ceiling: 0x9a8f80, accent: 0x8a6f52, light: 0xffd8a0 },
    props: [
      prop('column-marble', -8, -8), prop('column-marble', 8, -8), prop('column-marble', -8, 2), prop('column-marble', 8, 2),
      prop('fountain-stone', 0, -4, 0, 1.3),
      prop('bench-park', -5, 4, Math.PI / 2), prop('bench-park', 5, 4, -Math.PI / 2),
      prop('wall-art-frame', -10.4, -2, Math.PI / 2), prop('wall-art-frame', 10.4, -2, -Math.PI / 2),
      prop('lamp-floor', -7, 7), prop('lamp-floor', 7, 7),
      prop('plant-fern', -9, 9), prop('plant-fern', 9, 9), prop('rug-wool', 0, 5, 0, 1.6),
    ],
    interactives: [
      { key: 'quarter:gate', kind: 'door', action: 'open', label: 'Quarter gate', position: { x: 0, y: 0, z: 11.7 }, assetId: 'door-oak' },
      { key: 'quarter:plaque-stand', kind: 'info_display', action: 'read', label: 'Heritage plaque', position: { x: -6, y: 0, z: 8 }, assetId: 'kiosk-display' },
      { key: 'quarter:square-bench', kind: 'bench', action: 'sit', label: 'Square bench', position: { x: 0, y: 0, z: 6 }, assetId: 'bench-park' },
      { key: 'quarter:lamplight', kind: 'streetlight', action: 'toggle', label: 'Square lamplight', position: { x: 8, y: 0, z: 0 }, assetId: 'lamp-floor' },
    ],
    spawn: { x: 0, y: 1.6, z: 9.5 },
  },
  {
    destinationId: 'concert-venues',
    name: 'Concert Venues',
    style: 'atelier',
    description: 'A stage hall with a grand piano, lighting desk and a listening lounge.',
    size: { width: 20, depth: 24, height: 7 },
    palette: { floor: 0x2a2433, wall: 0x3a3447, ceiling: 0x1f1c28, accent: 0x7d5fff, light: 0xb89fff },
    props: [
      prop('theatre-stage', 0, -7),
      prop('piano-grand', -6, -3),
      prop('screen-display', 8, -8, Math.PI / 2),
      prop('stool-round', -4, 4), prop('stool-round', 0, 4), prop('stool-round', 4, 4),
      prop('counter-marble', 7, 8, Math.PI / 2),
      prop('plant-palm', -8, 9), prop('plant-palm', 8, 9),
      prop('lamp-pendant', -4, -2), prop('lamp-pendant', 4, -2), prop('lamp-pendant', 0, 5),
    ],
    interactives: [
      { key: 'concert:hall-door', kind: 'door', action: 'open', label: 'Concert hall doors', position: { x: 0, y: 0, z: 11.7 }, assetId: 'door-oak' },
      { key: 'concert:box-office', kind: 'info_display', action: 'read', label: 'Box office', position: { x: -5, y: 0, z: 9 }, assetId: 'kiosk-display' },
      { key: 'concert:listening-bench', kind: 'bench', action: 'sit', label: 'Listening seat', position: { x: 0, y: 0, z: 2 }, assetId: 'bench-park' },
      { key: 'concert:stage-lights', kind: 'streetlight', action: 'toggle', label: 'Stage lighting', position: { x: 6, y: 0, z: 4 }, assetId: 'lamp-floor' },
    ],
    spawn: { x: 0, y: 1.6, z: 9.5 },
  },
  {
    destinationId: 'theatres',
    name: 'Theatres',
    style: 'gallery',
    description: 'A velvet theatre with a foyer box office, programme stands and orchestra seats.',
    size: { width: 18, depth: 22, height: 6.5 },
    palette: { floor: 0x4a2a2a, wall: 0x6a3a3a, ceiling: 0x3a2020, accent: 0xd8b98a, light: 0xffd8b0 },
    props: [
      prop('theatre-stage', 0, -7),
      prop('armchair-linen', -4, 2, 0), prop('armchair-linen', 0, 2, 0), prop('armchair-linen', 4, 2, 0),
      prop('wall-art-frame', -8.4, -2, Math.PI / 2), prop('wall-art-frame', 8.4, -2, -Math.PI / 2),
      prop('counter-marble', -5, 8, Math.PI / 2),
      prop('plant-fern', -7, 9), prop('plant-fern', 7, 9),
      prop('lamp-pendant', 0, -2), prop('lamp-pendant', 0, 4), prop('rug-wool', 0, 2, 0, 2),
    ],
    interactives: [
      { key: 'theatres:foyer-door', kind: 'door', action: 'open', label: 'Foyer doors', position: { x: 0, y: 0, z: 10.7 }, assetId: 'door-oak' },
      { key: 'theatres:programme-stand', kind: 'info_display', action: 'read', label: 'Programme stand', position: { x: 5, y: 0, z: 7 }, assetId: 'kiosk-display' },
      { key: 'theatres:orchestra-seat', kind: 'bench', action: 'sit', label: 'Orchestra seat', position: { x: 2, y: 0, z: 3 }, assetId: 'bench-park' },
      { key: 'theatres:stage-light', kind: 'streetlight', action: 'toggle', label: 'Stage lighting', position: { x: -6, y: 0, z: 5 }, assetId: 'lamp-floor' },
    ],
    spawn: { x: 0, y: 1.6, z: 9 },
  },
  {
    destinationId: 'cultural-festivals',
    name: 'Cultural Festivals',
    style: 'lounge',
    description: 'A lantern-lit festival ground with food stalls, picnic tables and a programme kiosk.',
    size: { width: 22, depth: 24, height: 6 },
    palette: { floor: 0x8a6f52, wall: 0xd8b98a, ceiling: 0xc8a878, accent: 0xe86a5a, light: 0xffe0b0 },
    props: [
      prop('festival-lantern', -7, -6), prop('festival-lantern', 0, -6), prop('festival-lantern', 7, -6),
      prop('festival-lantern', -7, 4), prop('festival-lantern', 7, 4),
      prop('market-stall', -5, 0), prop('market-stall', 5, 0),
      prop('dining-table-oak', 0, 6), prop('stool-round', -2, 6), prop('stool-round', 2, 6),
      prop('bench-park', -4, 9, Math.PI), prop('rug-wool', 0, 6, 0, 1.8), prop('plant-palm', -9, 9), prop('plant-palm', 9, 9),
    ],
    interactives: [
      { key: 'festival:entrance-door', kind: 'door', action: 'open', label: 'Festival gates', position: { x: 0, y: 0, z: 11.7 }, assetId: 'door-oak' },
      { key: 'festival:programme-kiosk', kind: 'info_display', action: 'read', label: 'Festival programme', position: { x: -5, y: 0, z: 9 }, assetId: 'kiosk-display' },
      { key: 'festival:picnic-bench', kind: 'bench', action: 'sit', label: 'Picnic bench', position: { x: 0, y: 0, z: 7 }, assetId: 'bench-park' },
      { key: 'festival:lantern-light', kind: 'streetlight', action: 'toggle', label: 'Lantern strings', position: { x: 7, y: 0, z: 6 }, assetId: 'lamp-floor' },
    ],
    spawn: { x: 0, y: 1.6, z: 9 },
  },
]

export const ACTIVITY_STATION_ASSETS: Record<ActivityMechanic, string> = {
  explore: 'kiosk-display',
  collect: 'display-vitrine',
  skill: 'arcade-cabinet',
  timed: 'screen-display',
  social: 'kiosk-display',
  relax: 'candle-cluster',
}

export function activityStationKey(activityId: string): string {
  return `activity:${activityId}`
}

/** Place activity stations on a clear ring inside the room, away from existing interactives and the spawn. */
function withActivityStations(blueprint: VenueBlueprint): VenueBlueprint {
  const activities = activitiesForDestination(blueprint.destinationId)
  if (!activities.length) return blueprint
  const { width, depth } = blueprint.size
  const radius = Math.max(1.5, Math.min(width, depth) * 0.24)
  const margin = 1.2
  const clampX = (value: number) => Math.max(-width / 2 + margin, Math.min(width / 2 - margin, value))
  const clampZ = (value: number) => Math.max(-depth / 2 + margin, Math.min(depth / 2 - margin, value))
  const centerX = Math.max(-width / 2 + 1.5, Math.min(width / 2 - 1.5, blueprint.spawn.x))
  const centerZ = Math.max(-depth / 2 + 1.5, Math.min(depth / 2 - 1.5, blueprint.spawn.z - radius * 0.4))
  const occupied = [
    ...blueprint.interactives.map(entry => entry.position),
    ...blueprint.props.map(entry => entry.position),
  ]
  const placed: Array<{ x: number; z: number }> = []
  const stations: VenueInteractiveSpec[] = activities.map((activity, index) => {
    let best = { x: clampX(centerX), z: clampZ(centerZ) }
    let bestScore = -Infinity
    const baseAngle = (Math.PI * 2 * index) / activities.length + Math.PI / 6
    for (const factor of [1, 0.82, 0.64]) {
      for (let step = 0; step < 16; step += 1) {
        const offset = step === 0 ? 0 : (step % 2 ? 1 : -1) * Math.ceil(step / 2) * (Math.PI / 16)
        const angle = baseAngle + offset
        const x = clampX(centerX + Math.cos(angle) * radius * factor)
        const z = clampZ(centerZ + Math.sin(angle) * radius * factor)
        const minOccupied = Math.min(
          ...occupied.map(point => Math.hypot(point.x - x, point.z - z)),
          ...placed.map(point => Math.hypot(point.x - x, point.z - z)),
          Math.hypot(blueprint.spawn.x - x, blueprint.spawn.z - z),
        )
        // Prefer positions clear of every other interactive, prop and the spawn.
        const score = Math.min(minOccupied, 3.2)
        if (score > bestScore) {
          bestScore = score
          best = { x, z }
        }
      }
    }
    const anchor = { x: Number(best.x.toFixed(3)), z: Number(best.z.toFixed(3)) }
    placed.push(anchor)
    return {
      key: activityStationKey(activity.id),
      kind: 'activity',
      action: 'start',
      label: activity.label,
      position: { x: anchor.x, y: 0, z: anchor.z },
      assetId: ACTIVITY_STATION_ASSETS[activity.mechanic] ?? 'kiosk-display',
      activityId: activity.id,
    }
  })
  return { ...blueprint, interactives: [...blueprint.interactives, ...stations] }
}

export const VENUE_BLUEPRINTS: readonly VenueBlueprint[] = BASE_VENUE_BLUEPRINTS.map(withActivityStations)


const VENUE_INDEX = new Map(VENUE_BLUEPRINTS.map(venue => [venue.destinationId, venue]))

export { VENUE_INDEX }
