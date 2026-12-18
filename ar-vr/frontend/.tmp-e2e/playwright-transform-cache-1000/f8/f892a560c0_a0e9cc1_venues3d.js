// 8d93587686f727e91b80acaa9b5c07a9bc9e356e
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

import * as THREE from 'three';
const prop = (assetId, x, z, rotationY = 0, scale = 1) => ({
  assetId,
  position: {
    x,
    y: 0,
    z
  },
  rotationY,
  scale
});
export const VENUE_BLUEPRINTS = [{
  destinationId: 'orvyne-museum',
  name: 'ORVYNE Museum',
  style: 'gallery',
  description: 'A marble gallery of light, paintings and quiet benches. The first fully explorable venue.',
  size: {
    width: 18,
    depth: 24,
    height: 6
  },
  palette: {
    floor: 0xd8d2c6,
    wall: 0xe9e3d8,
    ceiling: 0xf2eee7,
    accent: 0xb08d57,
    light: 0xfff2d8
  },
  props: [prop('column-marble', -6, -8), prop('column-marble', 6, -8), prop('column-marble', -6, -1), prop('column-marble', 6, -1), prop('column-marble', -6, 6), prop('column-marble', 6, 6), prop('wall-art-frame', -5.5, -11.5, Math.PI / 2), prop('wall-art-frame', 0, -11.5, Math.PI / 2), prop('wall-art-frame', 5.5, -11.5, Math.PI / 2), prop('wall-art-frame', -11.5, -4, 0), prop('wall-art-frame', -11.5, 2, 0), prop('wall-art-frame', 11.5, -4, Math.PI), prop('wall-art-frame', 11.5, 2, Math.PI), prop('pedestal-marble', -3, -5), prop('sculpture-orb', -3, -5), prop('pedestal-marble', 3, -5), prop('sculpture-orb', 3, -5), prop('planter-tall', -8, 10), prop('planter-tall', 8, 10), prop('planter-tall', -8, -11), prop('planter-tall', 8, -11), prop('reception-desk', 6.5, 10, Math.PI), prop('velvet-rope', -2.5, -5), prop('velvet-rope', 2.5, -5), prop('rug-wool', 0, 1, 0, 2.2), prop('bench-park', -3.5, 2, Math.PI / 2), prop('bench-park', 3.5, 2, -Math.PI / 2), prop('lamp-pendant', 0, -5), prop('lamp-pendant', 0, 4)],
  interactives: [{
    key: 'museum:entrance-door',
    kind: 'door',
    action: 'open',
    label: 'Entrance doors',
    position: {
      x: 0,
      y: 0,
      z: 11.7
    },
    assetId: 'door-oak'
  }, {
    key: 'museum:collection-plaque',
    kind: 'info_display',
    action: 'read',
    label: 'Collection plaque',
    position: {
      x: -6,
      y: 0,
      z: 9
    },
    assetId: 'kiosk-display'
  }, {
    key: 'museum:rest-bench',
    kind: 'bench',
    action: 'sit',
    label: 'Gallery bench',
    position: {
      x: 0,
      y: 0,
      z: 7
    },
    assetId: 'bench-park'
  }, {
    key: 'museum:gallery-light',
    kind: 'streetlight',
    action: 'toggle',
    label: 'Gallery lamp',
    position: {
      x: -8,
      y: 0,
      z: 4
    },
    assetId: 'lamp-floor'
  }],
  spawn: {
    x: 0,
    y: 1.6,
    z: 8.5
  }
}, {
  destinationId: 'wellness-centre',
  name: 'Wellness Centre',
  style: 'lounge',
  description: 'Thermal pool, tea lounge and a quiet room in warm stone. A social lounge to slow down in.',
  size: {
    width: 16,
    depth: 20,
    height: 5
  },
  palette: {
    floor: 0xa8a29a,
    wall: 0xd8d4ca,
    ceiling: 0xdedbd3,
    accent: 0x5f8f86,
    light: 0xffe9cf
  },
  props: [prop('pool-water', 0, -4, 0, 1), prop('lounger', -4.5, -1, Math.PI / 2), prop('lounger', -3, -1, Math.PI / 2), prop('lounger', 3, -1, -Math.PI / 2), prop('plant-palm', -6.5, 7), prop('plant-palm', 6.5, 7), prop('plant-fern', -6.5, -7), prop('plant-fern', 6.5, -7), prop('counter-marble', 4.5, 7.5, Math.PI / 2), prop('candle-cluster', -5.5, 3), prop('candle-cluster', 5.5, 3), prop('rug-wool', 0, 4, 0, 1.8), prop('armchair-linen', -2.5, 4.5, Math.PI), prop('armchair-linen', 2.5, 4.5, Math.PI), prop('lamp-pendant', 0, 4), prop('lamp-pendant', 0, -4), prop('screen-display', 0, 9.4, Math.PI)],
  interactives: [{
    key: 'wellness:entrance-door',
    kind: 'door',
    action: 'open',
    label: 'Entrance doors',
    position: {
      x: 0,
      y: 0,
      z: 9.7
    },
    assetId: 'door-oak'
  }, {
    key: 'wellness:tea-counter',
    kind: 'info_display',
    action: 'read',
    label: 'Tea menu',
    position: {
      x: 5.5,
      y: 0,
      z: 6
    },
    assetId: 'kiosk-display'
  }, {
    key: 'wellness:pool-bench',
    kind: 'bench',
    action: 'sit',
    label: 'Poolside bench',
    position: {
      x: 0,
      y: 0,
      z: 0.5
    },
    assetId: 'bench-park'
  }, {
    key: 'wellness:climate-control',
    kind: 'environmental_control',
    action: 'cycle',
    label: 'Climate controls',
    position: {
      x: -5,
      y: 0,
      z: 9
    },
    assetId: 'kiosk-display'
  }, {
    key: 'wellness:luna-lounge',
    kind: 'service',
    action: 'enter',
    label: 'Luna lounge',
    position: {
      x: 4,
      y: 0,
      z: 6
    },
    assetId: 'reception-desk',
    service: 'luna'
  }],
  spawn: {
    x: 0,
    y: 1.6,
    z: 7
  }
}, {
  destinationId: 'furniture-market',
  name: 'Furniture Market Atelier',
  style: 'atelier',
  description: 'A timber workshop and showroom where furniture can be tried, compared and collected.',
  size: {
    width: 20,
    depth: 22,
    height: 5.5
  },
  palette: {
    floor: 0x8a6b4d,
    wall: 0xcfc3b2,
    ceiling: 0xb9ac9a,
    accent: 0x9c6b3f,
    light: 0xffe3b8
  },
  props: [prop('workbench-atelier', -5, -6), prop('workbench-atelier', 5, -6), prop('shelf-books', -9.2, -2, Math.PI / 2), prop('shelf-books', 9.2, -2, -Math.PI / 2), prop('sofa-modern', -4, 3, Math.PI), prop('sofa-modern', 4, 3, Math.PI), prop('dining-table-oak', 0, -1), prop('stool-round', 0, -3), prop('stool-round', -1.4, -1), prop('stool-round', 1.4, -1), prop('fabric-roll', -8.5, 6), prop('fabric-roll', -7, 6.4), prop('fabric-roll', -5.5, 6), prop('lamp-pendant', -4, 3), prop('lamp-pendant', 4, 3), prop('lamp-pendant', 0, -1), prop('plant-fern', -9, 9), prop('plant-fern', 9, 9), prop('bed-platform', 6.5, 7.5, -Math.PI / 2)],
  interactives: [{
    key: 'atelier:entrance-door',
    kind: 'door',
    action: 'open',
    label: 'Workshop doors',
    position: {
      x: 0,
      y: 0,
      z: 10.7
    },
    assetId: 'door-oak'
  }, {
    key: 'atelier:price-book',
    kind: 'info_display',
    action: 'read',
    label: 'Collection catalogue',
    position: {
      x: 8,
      y: 0,
      z: 8
    },
    assetId: 'kiosk-display'
  }, {
    key: 'atelier:try-chair',
    kind: 'furniture',
    action: 'sit',
    label: 'Try the armchair',
    position: {
      x: 0,
      y: 0,
      z: 5.5
    },
    assetId: 'armchair-linen'
  }, {
    key: 'atelier:showroom-light',
    kind: 'streetlight',
    action: 'toggle',
    label: 'Showroom light',
    position: {
      x: -8,
      y: 0,
      z: 8
    },
    assetId: 'lamp-floor'
  }],
  spawn: {
    x: 0,
    y: 1.6,
    z: 8.5
  }
}, {
  destinationId: 'luxury-shopping-avenue',
  name: 'Luxury Shopping Avenue',
  style: 'gallery',
  description: 'A brass-and-marble boutique promenade with window displays, a lounge and a personal shopping counter.',
  size: {
    width: 20,
    depth: 26,
    height: 5.5
  },
  palette: {
    floor: 0xcfc6b8,
    wall: 0xe6dfd4,
    ceiling: 0xf0ebe2,
    accent: 0xb08d57,
    light: 0xfff0d0
  },
  props: [prop('column-marble', -7, -8), prop('column-marble', 7, -8), prop('column-marble', -7, 0), prop('column-marble', 7, 0), prop('display-vitrine', -8, -4), prop('display-vitrine', 8, -4), prop('display-vitrine', -8, 4), prop('display-vitrine', 8, 4), prop('wall-art-frame', -11.4, -6, 0), prop('wall-art-frame', -11.4, -2, 0), prop('wall-art-frame', 11.4, -6, Math.PI), prop('counter-marble', 5, 9, Math.PI / 2), prop('sofa-modern', -4, 8, Math.PI), prop('armchair-linen', 0, 8.5, Math.PI), prop('rug-wool', 0, 8, 0, 1.6), prop('plant-palm', -8, 11), prop('plant-palm', 8, 11), prop('lamp-pendant', -4, -4), prop('lamp-pendant', 4, -4), prop('lamp-pendant', 0, 8), prop('fountain-stone', 0, -9, 0, 0.8)],
  interactives: [{
    key: 'avenue:entrance-door',
    kind: 'door',
    action: 'open',
    label: 'Boutique doors',
    position: {
      x: 0,
      y: 0,
      z: 12.7
    },
    assetId: 'door-oak'
  }, {
    key: 'avenue:lookbook',
    kind: 'info_display',
    action: 'read',
    label: 'Seasonal lookbook',
    position: {
      x: -5,
      y: 0,
      z: 10
    },
    assetId: 'kiosk-display'
  }, {
    key: 'avenue:lounge-bench',
    kind: 'bench',
    action: 'sit',
    label: 'Lounge seat',
    position: {
      x: 2,
      y: 0,
      z: 8
    },
    assetId: 'bench-park'
  }, {
    key: 'avenue:window-light',
    kind: 'streetlight',
    action: 'toggle',
    label: 'Window lighting',
    position: {
      x: 8,
      y: 0,
      z: 8
    },
    assetId: 'lamp-floor'
  }, {
    key: 'avenue:wya-wardrobe',
    kind: 'service',
    action: 'enter',
    label: 'WYA wardrobe',
    position: {
      x: -7,
      y: 0,
      z: 6
    },
    assetId: 'display-vitrine',
    service: 'wya'
  }, {
    key: 'avenue:tryon-fitting',
    kind: 'service',
    action: 'enter',
    label: 'TryOn fitting room',
    position: {
      x: 7,
      y: 0,
      z: 6
    },
    assetId: 'display-vitrine',
    service: 'tryon'
  }],
  spawn: {
    x: 0,
    y: 1.6,
    z: 10.5
  }
}, {
  destinationId: 'jewellery-district',
  name: 'Jewellery District',
  style: 'gallery',
  description: 'Vitrines of light and velvet, a gem counter and the VELARIS exhibition wall.',
  size: {
    width: 16,
    depth: 20,
    height: 5
  },
  palette: {
    floor: 0x4a4038,
    wall: 0x6b5a4a,
    ceiling: 0x3c332b,
    accent: 0xd8b98a,
    light: 0xffe6b8
  },
  props: [prop('display-vitrine', -5, -6), prop('display-vitrine', 0, -6), prop('display-vitrine', 5, -6), prop('pedestal-marble', -4, 0), prop('sculpture-orb', -4, 0), prop('pedestal-marble', 4, 0), prop('sculpture-orb', 4, 0), prop('velvet-rope', -6, -3), prop('velvet-rope', 6, -3), prop('counter-marble', 0, 7, 0), prop('wall-art-frame', -8.4, -2, 0), prop('wall-art-frame', 8.4, -2, Math.PI), prop('armchair-linen', -5, 7, Math.PI / 2), prop('armchair-linen', 5, 7, -Math.PI / 2), prop('lamp-pendant', 0, -6), prop('lamp-pendant', 0, 3), prop('plant-fern', -7, 8), prop('plant-fern', 7, 8)],
  interactives: [{
    key: 'jewellery:entrance-door',
    kind: 'door',
    action: 'open',
    label: 'Atelier doors',
    position: {
      x: 0,
      y: 0,
      z: 9.7
    },
    assetId: 'door-oak'
  }, {
    key: 'jewellery:gem-counter',
    kind: 'info_display',
    action: 'read',
    label: 'Gem counter',
    position: {
      x: 0,
      y: 0,
      z: 6
    },
    assetId: 'kiosk-display'
  }, {
    key: 'jewellery:consult-chair',
    kind: 'furniture',
    action: 'sit',
    label: 'Consultation chair',
    position: {
      x: 0,
      y: 0,
      z: 3
    },
    assetId: 'armchair-linen'
  }, {
    key: 'jewellery:vitrine-light',
    kind: 'streetlight',
    action: 'toggle',
    label: 'Vitrine lighting',
    position: {
      x: -6,
      y: 0,
      z: 2
    },
    assetId: 'lamp-floor'
  }, {
    key: 'jewellery:velaris-atelier',
    kind: 'service',
    action: 'enter',
    label: 'VELARIS atelier',
    position: {
      x: 6,
      y: 0,
      z: 4
    },
    assetId: 'display-vitrine',
    service: 'velaris'
  }],
  spawn: {
    x: 0,
    y: 1.6,
    z: 9
  }
}, {
  destinationId: 'libraries-bookstores',
  name: 'Libraries & Bookstores',
  style: 'lounge',
  description: 'A warm reading room of tall shelves, long tables and quiet corners.',
  size: {
    width: 18,
    depth: 22,
    height: 5.5
  },
  palette: {
    floor: 0x6b4f32,
    wall: 0x8a6f52,
    ceiling: 0x5a4632,
    accent: 0xd8b98a,
    light: 0xffe2b8
  },
  props: [prop('shelf-books', -8.4, -8, Math.PI / 2), prop('shelf-books', -8.4, -5, Math.PI / 2), prop('shelf-books', -8.4, -2, Math.PI / 2), prop('shelf-books', 8.4, -8, -Math.PI / 2), prop('shelf-books', 8.4, -5, -Math.PI / 2), prop('shelf-books', 8.4, -2, -Math.PI / 2), prop('dining-table-oak', 0, -2), prop('dining-table-oak', 0, 3), prop('stool-round', -2.5, -2), prop('stool-round', 2.5, -2), prop('stool-round', -2.5, 3), prop('stool-round', 2.5, 3), prop('armchair-linen', -5, 7, Math.PI / 2), prop('armchair-linen', 5, 7, -Math.PI / 2), prop('rug-wool', 0, 6, 0, 1.8), prop('book-stack', 0, 1), prop('book-stack', -1.5, -1), prop('book-stack', 1.5, 4), prop('plant-fern', -7, 9), prop('plant-fern', 7, 9), prop('lamp-pendant', 0, -2), prop('lamp-pendant', 0, 3)],
  interactives: [{
    key: 'library:entrance-door',
    kind: 'door',
    action: 'open',
    label: 'Reading-room doors',
    position: {
      x: 0,
      y: 0,
      z: 10.7
    },
    assetId: 'door-oak'
  }, {
    key: 'library:catalogue',
    kind: 'info_display',
    action: 'read',
    label: 'Card catalogue',
    position: {
      x: -4,
      y: 0,
      z: 8
    },
    assetId: 'kiosk-display'
  }, {
    key: 'library:reading-bench',
    kind: 'bench',
    action: 'sit',
    label: 'Reading bench',
    position: {
      x: 0,
      y: 0,
      z: 6
    },
    assetId: 'bench-park'
  }, {
    key: 'library:reading-chair',
    kind: 'furniture',
    action: 'sit',
    label: 'Reading chair',
    position: {
      x: 4,
      y: 0,
      z: 7
    },
    assetId: 'armchair-linen'
  }],
  spawn: {
    x: 0,
    y: 1.6,
    z: 9
  }
}, {
  destinationId: 'botanical-gardens',
  name: 'Botanical Gardens Glasshouse',
  style: 'lounge',
  description: 'A high glasshouse of palms, fern beds and a central fountain.',
  size: {
    width: 20,
    depth: 24,
    height: 7
  },
  palette: {
    floor: 0x8f8a80,
    wall: 0xb9c4b4,
    ceiling: 0xcfe0d8,
    accent: 0x4f7a45,
    light: 0xf2ffd8
  },
  props: [prop('fountain-stone', 0, -2, 0, 1.2), prop('glasshouse-bed', -6, -6), prop('glasshouse-bed', 6, -6), prop('glasshouse-bed', -6, 2), prop('glasshouse-bed', 6, 2), prop('plant-palm', -8, -9), prop('plant-palm', 8, -9), prop('plant-palm', -8, 7), prop('plant-palm', 8, 7), prop('plant-fern', -3, -8), prop('plant-fern', 3, -8), prop('plant-fern', -3, 6), prop('plant-fern', 3, 6), prop('bench-park', -5, 8, Math.PI / 2), prop('bench-park', 5, 8, -Math.PI / 2), prop('lamp-pendant', 0, -6), prop('lamp-pendant', 0, 4), prop('rug-wool', 0, 8, 0, 1.5)],
  interactives: [{
    key: 'gardens:entrance-door',
    kind: 'door',
    action: 'open',
    label: 'Glasshouse doors',
    position: {
      x: 0,
      y: 0,
      z: 11.7
    },
    assetId: 'door-oak'
  }, {
    key: 'gardens:plant-label',
    kind: 'info_display',
    action: 'read',
    label: 'Species labels',
    position: {
      x: -4,
      y: 0,
      z: 9
    },
    assetId: 'kiosk-display'
  }, {
    key: 'gardens:fountain-bench',
    kind: 'bench',
    action: 'sit',
    label: 'Fountain bench',
    position: {
      x: 0,
      y: 0,
      z: 1
    },
    assetId: 'bench-park'
  }, {
    key: 'gardens:climate-control',
    kind: 'environmental_control',
    action: 'cycle',
    label: 'Glasshouse climate',
    position: {
      x: 4,
      y: 0,
      z: 9
    },
    assetId: 'kiosk-display'
  }],
  spawn: {
    x: 0,
    y: 1.6,
    z: 10
  }
}, {
  destinationId: 'entertainment-complex',
  name: 'Entertainment Complex',
  style: 'atelier',
  description: 'Arcade cabinets, a ticket kiosk and a lounge under midnight lights.',
  size: {
    width: 20,
    depth: 24,
    height: 6
  },
  palette: {
    floor: 0x2a2733,
    wall: 0x3a3447,
    ceiling: 0x1f1c28,
    accent: 0x7d5fff,
    light: 0xa88bff
  },
  props: [prop('arcade-cabinet', -7, -8, 0), prop('arcade-cabinet', -4, -8, 0), prop('arcade-cabinet', -1, -8, 0), prop('arcade-cabinet', 2, -8, 0), prop('arcade-cabinet', 5, -8, 0), prop('screen-display', 0, -11, Math.PI / 2), prop('counter-marble', 6, 6, Math.PI / 2), prop('sofa-modern', -4, 7, Math.PI), prop('armchair-linen', 0, 7.5, Math.PI), prop('stool-round', 3, 4), prop('stool-round', 4.5, 4), prop('lamp-pendant', -5, -2), prop('lamp-pendant', 0, -2), prop('lamp-pendant', 5, -2), prop('plant-palm', -8, 9), prop('plant-palm', 8, 9), prop('rug-wool', 0, 7, 0, 1.8)],
  interactives: [{
    key: 'entertainment:entrance-door',
    kind: 'door',
    action: 'open',
    label: 'Complex doors',
    position: {
      x: 0,
      y: 0,
      z: 11.7
    },
    assetId: 'door-oak'
  }, {
    key: 'entertainment:ticket-kiosk',
    kind: 'info_display',
    action: 'read',
    label: 'Ticket kiosk',
    position: {
      x: -5,
      y: 0,
      z: 9
    },
    assetId: 'kiosk-display'
  }, {
    key: 'entertainment:lounge-seat',
    kind: 'bench',
    action: 'sit',
    label: 'Lounge seat',
    position: {
      x: 2,
      y: 0,
      z: 7
    },
    assetId: 'bench-park'
  }, {
    key: 'entertainment:arcade-light',
    kind: 'streetlight',
    action: 'toggle',
    label: 'Arcade lights',
    position: {
      x: 5,
      y: 0,
      z: 9
    },
    assetId: 'lamp-floor'
  }],
  spawn: {
    x: 0,
    y: 1.6,
    z: 9.5
  }
}, {
  destinationId: 'luxury-residences',
  name: 'Luxury Residential District',
  style: 'gallery',
  description: 'A marble courtyard with a fountain, concierge desk and private residence doors.',
  size: {
    width: 20,
    depth: 22,
    height: 5.5
  },
  palette: {
    floor: 0xd8d2c6,
    wall: 0xe9e3d8,
    ceiling: 0xf2eee7,
    accent: 0xb08d57,
    light: 0xfff2d8
  },
  props: [prop('column-marble', -7, -7), prop('column-marble', 7, -7), prop('column-marble', -7, 0), prop('column-marble', 7, 0), prop('fountain-stone', 0, -5, 0, 1.2), prop('reception-desk', -6, 8, Math.PI / 2), prop('plant-palm', -8, 7), prop('plant-palm', 8, 7), prop('plant-fern', -8, -8), prop('plant-fern', 8, -8), prop('rug-wool', 0, 2, 0, 2.2), prop('bench-park', -4, 2, Math.PI / 2), prop('bench-park', 4, 2, -Math.PI / 2), prop('lamp-pendant', 0, -5), prop('lamp-pendant', 0, 4)],
  interactives: [{
    key: 'residences:gate',
    kind: 'door',
    action: 'open',
    label: 'District gate',
    position: {
      x: 0,
      y: 0,
      z: 10.7
    },
    assetId: 'door-oak'
  }, {
    key: 'residences:concierge',
    kind: 'info_display',
    action: 'read',
    label: 'Concierge directory',
    position: {
      x: -5,
      y: 0,
      z: 7
    },
    assetId: 'kiosk-display'
  }, {
    key: 'residences:courtyard-bench',
    kind: 'bench',
    action: 'sit',
    label: 'Courtyard bench',
    position: {
      x: 0,
      y: 0,
      z: 2
    },
    assetId: 'bench-park'
  }, {
    key: 'residences:courtyard-light',
    kind: 'streetlight',
    action: 'toggle',
    label: 'Courtyard lighting',
    position: {
      x: 8,
      y: 0,
      z: 4
    },
    assetId: 'lamp-floor'
  }],
  spawn: {
    x: 0,
    y: 1.6,
    z: 8.5
  }
}, {
  destinationId: 'apartment-towers',
  name: 'Modern Apartment Complex',
  style: 'atelier',
  description: 'A glass lobby with an elevator bank, resident lounge and rooftop access.',
  size: {
    width: 16,
    depth: 20,
    height: 5.5
  },
  palette: {
    floor: 0xb9bdc2,
    wall: 0xdfe3e6,
    ceiling: 0xeef1f3,
    accent: 0x5f7d8a,
    light: 0xf2f6ff
  },
  props: [prop('counter-marble', -4, -4, Math.PI / 2), prop('sofa-modern', 3, -3, Math.PI), prop('window-tall', -7.7, -5), prop('window-tall', -7.7, 0), prop('window-tall', 7.7, -5), prop('window-tall', 7.7, 0), prop('plant-fern', -6, 6), prop('plant-fern', 6, 6), prop('rug-wool', 0, 3, 0, 1.8), prop('armchair-linen', -3, 3, Math.PI), prop('shelf-books', 6.5, -6, -Math.PI / 2), prop('lamp-pendant', 0, -4), prop('lamp-pendant', 0, 3)],
  interactives: [{
    key: 'apartments:lobby-door',
    kind: 'door',
    action: 'open',
    label: 'Lobby doors',
    position: {
      x: 0,
      y: 0,
      z: 9.7
    },
    assetId: 'door-oak'
  }, {
    key: 'apartments:elevator',
    kind: 'door',
    action: 'open',
    label: 'Elevator doors',
    position: {
      x: 5,
      y: 0,
      z: -8
    },
    assetId: 'door-oak'
  }, {
    key: 'apartments:directory',
    kind: 'info_display',
    action: 'read',
    label: 'Floor directory',
    position: {
      x: -5,
      y: 0,
      z: 7
    },
    assetId: 'kiosk-display'
  }, {
    key: 'apartments:lounge-bench',
    kind: 'bench',
    action: 'sit',
    label: 'Resident lounge seat',
    position: {
      x: 2,
      y: 0,
      z: 4
    },
    assetId: 'bench-park'
  }],
  spawn: {
    x: 0,
    y: 1.6,
    z: 8
  }
}, {
  destinationId: 'waterfront-residences',
  name: 'Waterfront Residences',
  style: 'lounge',
  description: 'A harbour room with a moored boat, boardwalk benches and the Harbour Ledger archive.',
  size: {
    width: 20,
    depth: 24,
    height: 5.5
  },
  palette: {
    floor: 0x9a8f7d,
    wall: 0xd6d2c4,
    ceiling: 0xe4e0d6,
    accent: 0x4f7f8a,
    light: 0xfff0d8
  },
  props: [prop('harbor-boat', -4, -6, Math.PI / 2), prop('pool-water', 3, -6, 0, 1.2), prop('bench-park', -5, 4, Math.PI / 2), prop('bench-park', 5, 4, -Math.PI / 2), prop('plant-palm', -8, 8), prop('plant-palm', 8, 8), prop('shelf-books', -8.4, -2, Math.PI / 2), prop('shelf-books', 8.4, -2, -Math.PI / 2), prop('counter-marble', 0, 8, 0), prop('rug-wool', 0, 4, 0, 1.8), prop('lamp-pendant', 0, -4), prop('lamp-pendant', 0, 5)],
  interactives: [{
    key: 'waterfront:boardwalk-door',
    kind: 'door',
    action: 'open',
    label: 'Boardwalk doors',
    position: {
      x: 0,
      y: 0,
      z: 11.7
    },
    assetId: 'door-oak'
  }, {
    key: 'waterfront:archive',
    kind: 'info_display',
    action: 'read',
    label: 'Harbour Ledger archive',
    position: {
      x: -4,
      y: 0,
      z: 9
    },
    assetId: 'kiosk-display'
  }, {
    key: 'waterfront:boardwalk-bench',
    kind: 'bench',
    action: 'sit',
    label: 'Boardwalk bench',
    position: {
      x: 0,
      y: 0,
      z: 2
    },
    assetId: 'bench-park'
  }, {
    key: 'waterfront:harbour-light',
    kind: 'streetlight',
    action: 'toggle',
    label: 'Harbour lamp',
    position: {
      x: 8,
      y: 0,
      z: 3
    },
    assetId: 'lamp-floor'
  }],
  spawn: {
    x: 0,
    y: 1.6,
    z: 10
  }
}, {
  destinationId: 'mountain-retreats',
  name: 'Mountain Retreats',
  style: 'atelier',
  description: 'A timber cabin with a stone fireplace, trail board and warm reading corners.',
  size: {
    width: 18,
    depth: 20,
    height: 5
  },
  palette: {
    floor: 0x6b4f32,
    wall: 0x8a6f52,
    ceiling: 0x5a4632,
    accent: 0x9c6b3f,
    light: 0xffd9a8
  },
  props: [prop('fireplace-stone', 0, -7), prop('sofa-modern', -4, 0, Math.PI), prop('armchair-linen', 4, 0, Math.PI), prop('rug-wool', 0, 1, 0, 2), prop('shelf-books', -7.7, 2, Math.PI / 2), prop('shelf-books', 7.7, 2, -Math.PI / 2), prop('dining-table-oak', 0, 6), prop('stool-round', -2, 6), prop('stool-round', 2, 6), prop('plant-fern', -6, 8), prop('plant-fern', 6, 8), prop('lamp-pendant', 0, 2)],
  interactives: [{
    key: 'mountain:cabin-door',
    kind: 'door',
    action: 'open',
    label: 'Cabin doors',
    position: {
      x: 0,
      y: 0,
      z: 9.7
    },
    assetId: 'door-oak'
  }, {
    key: 'mountain:trail-board',
    kind: 'info_display',
    action: 'read',
    label: 'Trail board',
    position: {
      x: -5,
      y: 0,
      z: 7
    },
    assetId: 'kiosk-display'
  }, {
    key: 'mountain:fireside-chair',
    kind: 'furniture',
    action: 'sit',
    label: 'Fireside chair',
    position: {
      x: 3,
      y: 0,
      z: 0
    },
    assetId: 'armchair-linen'
  }, {
    key: 'mountain:cabin-climate',
    kind: 'environmental_control',
    action: 'cycle',
    label: 'Cabin climate',
    position: {
      x: 5,
      y: 0,
      z: 7
    },
    assetId: 'kiosk-display'
  }],
  spawn: {
    x: 0,
    y: 1.6,
    z: 8.5
  }
}, {
  destinationId: 'countryside-villas',
  name: 'Countryside Villas',
  style: 'lounge',
  description: 'An orchard greenhouse with long garden paths, planting beds and a villa gate.',
  size: {
    width: 20,
    depth: 24,
    height: 6
  },
  palette: {
    floor: 0x9fae8a,
    wall: 0xd8e0c8,
    ceiling: 0xe8f0d8,
    accent: 0x6f8a4f,
    light: 0xfff4c8
  },
  props: [prop('glasshouse-bed', -6, -5), prop('glasshouse-bed', 6, -5), prop('glasshouse-bed', -6, 2), prop('glasshouse-bed', 6, 2), prop('fountain-stone', 0, -2, 0, 1.1), prop('plant-palm', -8, 8), prop('plant-palm', 8, 8), prop('plant-fern', -3, -8), prop('plant-fern', 3, -8), prop('dining-table-oak', 0, 6), prop('bench-park', 4, 9, Math.PI), prop('lamp-pendant', 0, -2), prop('rug-wool', 0, 6, 0, 1.6)],
  interactives: [{
    key: 'villas:gate',
    kind: 'door',
    action: 'open',
    label: 'Villa gate',
    position: {
      x: 0,
      y: 0,
      z: 11.7
    },
    assetId: 'door-oak'
  }, {
    key: 'villas:orchard-sign',
    kind: 'info_display',
    action: 'read',
    label: 'Orchard guide',
    position: {
      x: -5,
      y: 0,
      z: 9
    },
    assetId: 'kiosk-display'
  }, {
    key: 'villas:garden-bench',
    kind: 'bench',
    action: 'sit',
    label: 'Garden bench',
    position: {
      x: 4,
      y: 0,
      z: 4
    },
    assetId: 'bench-park'
  }, {
    key: 'villas:greenhouse-climate',
    kind: 'environmental_control',
    action: 'cycle',
    label: 'Greenhouse climate',
    position: {
      x: 5,
      y: 0,
      z: 9
    },
    assetId: 'kiosk-display'
  }],
  spawn: {
    x: 0,
    y: 1.6,
    z: 9.5
  }
}, {
  destinationId: 'technology-centre',
  name: 'Technology Centre',
  style: 'atelier',
  description: 'A neon demo hall of terminals, media walls and an avatar testing pod.',
  size: {
    width: 20,
    depth: 22,
    height: 6
  },
  palette: {
    floor: 0x22262e,
    wall: 0x2f3540,
    ceiling: 0x1a1e25,
    accent: 0x2fb8d8,
    light: 0x9fe8ff
  },
  props: [prop('tech-terminal', -6, -6), prop('tech-terminal', 0, -6), prop('tech-terminal', 6, -6), prop('screen-display', 0, -10.4, Math.PI / 2), prop('screen-display', -9.4, 0, Math.PI / 2), prop('arcade-cabinet', -7, 4), prop('arcade-cabinet', 7, 4), prop('counter-marble', 5, 8, Math.PI / 2), prop('sofa-modern', -4, 7, Math.PI), prop('plant-fern', -8, 9), prop('lamp-pendant', 0, -2), prop('lamp-pendant', 0, 5)],
  interactives: [{
    key: 'tech:lab-door',
    kind: 'door',
    action: 'open',
    label: 'Demo hall doors',
    position: {
      x: 0,
      y: 0,
      z: 10.7
    },
    assetId: 'door-oak'
  }, {
    key: 'tech:demo-terminal',
    kind: 'info_display',
    action: 'read',
    label: 'Demo terminal',
    position: {
      x: -4,
      y: 0,
      z: 5
    },
    assetId: 'kiosk-display'
  }, {
    key: 'tech:avatar-pod',
    kind: 'furniture',
    action: 'sit',
    label: 'Avatar test pod',
    position: {
      x: 3,
      y: 0,
      z: 2
    },
    assetId: 'armchair-linen'
  }, {
    key: 'tech:media-wall-light',
    kind: 'streetlight',
    action: 'toggle',
    label: 'Media wall lighting',
    position: {
      x: 8,
      y: 0,
      z: -2
    },
    assetId: 'lamp-floor'
  }],
  spawn: {
    x: 0,
    y: 1.6,
    z: 9
  }
}, {
  destinationId: 'food-markets',
  name: 'Food Markets',
  style: 'atelier',
  description: 'A spice market of canopied stalls, tasting counters and long communal tables.',
  size: {
    width: 20,
    depth: 22,
    height: 5
  },
  palette: {
    floor: 0x8a6b4d,
    wall: 0xc8b497,
    ceiling: 0xb8a184,
    accent: 0xc0503a,
    light: 0xffe0b0
  },
  props: [prop('market-stall', -6, -5), prop('market-stall', 0, -5), prop('market-stall', 6, -5), prop('dining-table-oak', -4, 5), prop('dining-table-oak', 4, 5), prop('stool-round', -6, 5), prop('stool-round', -2, 5), prop('stool-round', 2, 5), prop('stool-round', 6, 5), prop('counter-marble', 7, 8, Math.PI), prop('plant-fern', -8, 8), prop('lamp-pendant', 0, -5), prop('lamp-pendant', 0, 5)],
  interactives: [{
    key: 'markets:gate',
    kind: 'door',
    action: 'open',
    label: 'Market gate',
    position: {
      x: 0,
      y: 0,
      z: 10.7
    },
    assetId: 'door-oak'
  }, {
    key: 'markets:menu-board',
    kind: 'info_display',
    action: 'read',
    label: 'Stall menu board',
    position: {
      x: -4,
      y: 0,
      z: 8
    },
    assetId: 'kiosk-display'
  }, {
    key: 'markets:tasting-counter',
    kind: 'furniture',
    action: 'sit',
    label: 'Tasting counter',
    position: {
      x: 0,
      y: 0,
      z: 7.5
    },
    assetId: 'armchair-linen'
  }, {
    key: 'markets:market-lights',
    kind: 'streetlight',
    action: 'toggle',
    label: 'Market string lights',
    position: {
      x: 8,
      y: 0,
      z: -1
    },
    assetId: 'lamp-floor'
  }],
  spawn: {
    x: 0,
    y: 1.6,
    z: 9
  }
}, {
  destinationId: 'orvyne-beach',
  name: 'ORVYNE Beach',
  style: 'lounge',
  description: 'A sunlit shore with umbrellas, loungers, a boardwalk and the sea at your back.',
  size: {
    width: 24,
    depth: 22,
    height: 4.5
  },
  palette: {
    floor: 0xe0cfa8,
    wall: 0xbfe0e8,
    ceiling: 0xd8f0f8,
    accent: 0x3f8f9f,
    light: 0xfff2c8
  },
  props: [prop('pool-water', 0, -7, 0, 1.8), prop('beach-umbrella', -7, -2), prop('beach-umbrella', 0, -2), prop('beach-umbrella', 7, -2), prop('lounger', -5, 0), prop('lounger', 5, 0), prop('plant-palm', -10, 6), prop('plant-palm', 10, 6), prop('bench-park', -4, 6, Math.PI), prop('bench-park', 4, 6, Math.PI), prop('lamp-pendant', 0, 2), prop('rug-wool', 0, 4, 0, 1.8)],
  interactives: [{
    key: 'beach:boardwalk-door',
    kind: 'door',
    action: 'open',
    label: 'Boardwalk gate',
    position: {
      x: 0,
      y: 0,
      z: 10.2
    },
    assetId: 'door-oak'
  }, {
    key: 'beach:shore-sign',
    kind: 'info_display',
    action: 'read',
    label: 'Shore safety board',
    position: {
      x: -6,
      y: 0,
      z: 8
    },
    assetId: 'kiosk-display'
  }, {
    key: 'beach:lounger',
    kind: 'bench',
    action: 'sit',
    label: 'Sun lounger',
    position: {
      x: 3,
      y: 0,
      z: 2
    },
    assetId: 'bench-park'
  }, {
    key: 'beach:boardwalk-light',
    kind: 'streetlight',
    action: 'toggle',
    label: 'Boardwalk lamp',
    position: {
      x: 8,
      y: 0,
      z: 7
    },
    assetId: 'lamp-floor'
  }],
  spawn: {
    x: 0,
    y: 1.6,
    z: 8.5
  }
}, {
  destinationId: 'island-getaway',
  name: 'Island Getaway',
  style: 'lounge',
  description: 'A palm-lagoon pavilion with a diving deck, ferry schedule and picnic corner.',
  size: {
    width: 20,
    depth: 22,
    height: 5
  },
  palette: {
    floor: 0xc8b892,
    wall: 0xbfe0d0,
    ceiling: 0xd8f0e4,
    accent: 0x3f7f6f,
    light: 0xfff0c8
  },
  props: [prop('pool-water', 0, -4, 0, 1.5), prop('plant-palm', -8, -8), prop('plant-palm', 8, -8), prop('plant-palm', -8, 6), prop('plant-palm', 8, 6), prop('lounger', -4, 1), prop('lounger', 4, 1), prop('bench-park', 0, 7, Math.PI), prop('fountain-stone', 0, -8, 0, 0.8), prop('dining-table-oak', 0, 4), prop('lamp-pendant', 0, -4), prop('lamp-pendant', 0, 4)],
  interactives: [{
    key: 'island:ferry-door',
    kind: 'door',
    action: 'open',
    label: 'Ferry dock doors',
    position: {
      x: 0,
      y: 0,
      z: 10.2
    },
    assetId: 'door-oak'
  }, {
    key: 'island:ferry-schedule',
    kind: 'info_display',
    action: 'read',
    label: 'Ferry schedule',
    position: {
      x: -6,
      y: 0,
      z: 8
    },
    assetId: 'kiosk-display'
  }, {
    key: 'island:picnic-bench',
    kind: 'bench',
    action: 'sit',
    label: 'Picnic bench',
    position: {
      x: 0,
      y: 0,
      z: 6.5
    },
    assetId: 'bench-park'
  }, {
    key: 'island:lagoon-climate',
    kind: 'environmental_control',
    action: 'cycle',
    label: 'Lagoon weather',
    position: {
      x: 6,
      y: 0,
      z: 8
    },
    assetId: 'kiosk-display'
  }],
  spawn: {
    x: 0,
    y: 1.6,
    z: 8.5
  }
}, {
  destinationId: 'theme-parks',
  name: 'Theme & Amusement Parks',
  style: 'atelier',
  description: 'A candy-lit midway with a carousel, arcade booths and a parade bench.',
  size: {
    width: 22,
    depth: 24,
    height: 7
  },
  palette: {
    floor: 0x6a4f6f,
    wall: 0x8a5f8f,
    ceiling: 0x4a3550,
    accent: 0xff8fb0,
    light: 0xffd8f0
  },
  props: [prop('carousel-horse', -6, -6), prop('carousel-horse', -2, -6), prop('carousel-horse', 2, -6), prop('carousel-horse', 6, -6), prop('arcade-cabinet', -8, 2), prop('arcade-cabinet', 8, 2), prop('bench-park', -5, 5, Math.PI), prop('bench-park', 5, 5, Math.PI), prop('counter-marble', 6, 9, Math.PI / 2), prop('plant-palm', -9, 8), prop('plant-palm', 9, 8), prop('lamp-pendant', -3, -2), prop('lamp-pendant', 3, -2), prop('lamp-pendant', 0, 6)],
  interactives: [{
    key: 'parks:gate',
    kind: 'door',
    action: 'open',
    label: 'Park gates',
    position: {
      x: 0,
      y: 0,
      z: 11.7
    },
    assetId: 'door-oak'
  }, {
    key: 'parks:ticket-kiosk',
    kind: 'info_display',
    action: 'read',
    label: 'Ride tickets',
    position: {
      x: -5,
      y: 0,
      z: 9
    },
    assetId: 'kiosk-display'
  }, {
    key: 'parks:parade-bench',
    kind: 'bench',
    action: 'sit',
    label: 'Parade bench',
    position: {
      x: 0,
      y: 0,
      z: 4
    },
    assetId: 'bench-park'
  }, {
    key: 'parks:ride-lights',
    kind: 'streetlight',
    action: 'toggle',
    label: 'Midway lights',
    position: {
      x: 7,
      y: 0,
      z: 6
    },
    assetId: 'lamp-floor'
  }],
  spawn: {
    x: 0,
    y: 1.6,
    z: 9.5
  }
}, {
  destinationId: 'sports-complex',
  name: 'Sports Complex',
  style: 'atelier',
  description: 'A training hall with racks, spectator seating and a live scoreboard.',
  size: {
    width: 22,
    depth: 24,
    height: 7
  },
  palette: {
    floor: 0x5f7f5a,
    wall: 0xc8d8c0,
    ceiling: 0xd8e8d0,
    accent: 0x3f6f3f,
    light: 0xf0ffe0
  },
  props: [prop('gym-equipment', -6, -5), prop('gym-equipment', -2, -5), prop('gym-equipment', 2, -5), prop('screen-display', 0, -10.4, Math.PI / 2), prop('bench-park', -6, 4, Math.PI), prop('bench-park', 0, 4, Math.PI), prop('bench-park', 6, 4, Math.PI), prop('counter-marble', 8, 8, Math.PI / 2), prop('plant-fern', -9, 8), prop('plant-fern', 9, -8), prop('lamp-pendant', -4, 0), prop('lamp-pendant', 4, 0), prop('rug-wool', 0, 7, 0, 2)],
  interactives: [{
    key: 'sports:gym-door',
    kind: 'door',
    action: 'open',
    label: 'Training hall doors',
    position: {
      x: 0,
      y: 0,
      z: 11.7
    },
    assetId: 'door-oak'
  }, {
    key: 'sports:scoreboard',
    kind: 'info_display',
    action: 'read',
    label: 'Live scoreboard',
    position: {
      x: -5,
      y: 0,
      z: 9
    },
    assetId: 'kiosk-display'
  }, {
    key: 'sports:spectator-bench',
    kind: 'bench',
    action: 'sit',
    label: 'Spectator seat',
    position: {
      x: 0,
      y: 0,
      z: 5
    },
    assetId: 'bench-park'
  }, {
    key: 'sports:hall-climate',
    kind: 'environmental_control',
    action: 'cycle',
    label: 'Hall climate',
    position: {
      x: 6,
      y: 0,
      z: 9
    },
    assetId: 'kiosk-display'
  }],
  spawn: {
    x: 0,
    y: 1.6,
    z: 9.5
  }
}, {
  destinationId: 'art-galleries',
  name: 'Art Galleries',
  style: 'gallery',
  description: 'A white-cube gallery of changing shows, sculpture plinths and a guestbook bench.',
  size: {
    width: 16,
    depth: 20,
    height: 5.5
  },
  palette: {
    floor: 0xe8e6e2,
    wall: 0xf4f2ee,
    ceiling: 0xfaf8f4,
    accent: 0x333333,
    light: 0xffffff
  },
  props: [prop('wall-art-frame', -5, -8.6, 0), prop('wall-art-frame', 0, -8.6, 0), prop('wall-art-frame', 5, -8.6, 0), prop('wall-art-frame', -6.9, -2, Math.PI / 2), prop('wall-art-frame', 6.9, -2, -Math.PI / 2), prop('pedestal-marble', -3, 0), prop('sculpture-orb', -3, 0), prop('pedestal-marble', 3, 0), prop('sculpture-orb', 3, 0), prop('bench-park', 0, 4, Math.PI), prop('plant-fern', -6, 7), prop('plant-fern', 6, 7), prop('lamp-pendant', 0, -4), prop('lamp-pendant', 0, 3), prop('rug-wool', 0, 4, 0, 1.5)],
  interactives: [{
    key: 'galleries:door',
    kind: 'door',
    action: 'open',
    label: 'Gallery doors',
    position: {
      x: 0,
      y: 0,
      z: 9.7
    },
    assetId: 'door-oak'
  }, {
    key: 'galleries:exhibition-plaque',
    kind: 'info_display',
    action: 'read',
    label: 'Exhibition plaque',
    position: {
      x: -4,
      y: 0,
      z: 7
    },
    assetId: 'kiosk-display'
  }, {
    key: 'galleries:viewing-bench',
    kind: 'bench',
    action: 'sit',
    label: 'Viewing bench',
    position: {
      x: 0,
      y: 0,
      z: 3
    },
    assetId: 'bench-park'
  }, {
    key: 'galleries:gallery-light',
    kind: 'streetlight',
    action: 'toggle',
    label: 'Gallery lighting',
    position: {
      x: 5,
      y: 0,
      z: 6
    },
    assetId: 'lamp-floor'
  }],
  spawn: {
    x: 0,
    y: 1.6,
    z: 8
  }
}, {
  destinationId: 'historical-quarter',
  name: 'Historical Quarter',
  style: 'gallery',
  description: 'Cobblestone streets around a lamplit square with plaques and an old fountain.',
  size: {
    width: 22,
    depth: 24,
    height: 6
  },
  palette: {
    floor: 0x7a7268,
    wall: 0xb8a890,
    ceiling: 0x9a8f80,
    accent: 0x8a6f52,
    light: 0xffd8a0
  },
  props: [prop('column-marble', -8, -8), prop('column-marble', 8, -8), prop('column-marble', -8, 2), prop('column-marble', 8, 2), prop('fountain-stone', 0, -4, 0, 1.3), prop('bench-park', -5, 4, Math.PI / 2), prop('bench-park', 5, 4, -Math.PI / 2), prop('wall-art-frame', -10.4, -2, Math.PI / 2), prop('wall-art-frame', 10.4, -2, -Math.PI / 2), prop('lamp-floor', -7, 7), prop('lamp-floor', 7, 7), prop('plant-fern', -9, 9), prop('plant-fern', 9, 9), prop('rug-wool', 0, 5, 0, 1.6)],
  interactives: [{
    key: 'quarter:gate',
    kind: 'door',
    action: 'open',
    label: 'Quarter gate',
    position: {
      x: 0,
      y: 0,
      z: 11.7
    },
    assetId: 'door-oak'
  }, {
    key: 'quarter:plaque-stand',
    kind: 'info_display',
    action: 'read',
    label: 'Heritage plaque',
    position: {
      x: -6,
      y: 0,
      z: 8
    },
    assetId: 'kiosk-display'
  }, {
    key: 'quarter:square-bench',
    kind: 'bench',
    action: 'sit',
    label: 'Square bench',
    position: {
      x: 0,
      y: 0,
      z: 6
    },
    assetId: 'bench-park'
  }, {
    key: 'quarter:lamplight',
    kind: 'streetlight',
    action: 'toggle',
    label: 'Square lamplight',
    position: {
      x: 8,
      y: 0,
      z: 0
    },
    assetId: 'lamp-floor'
  }],
  spawn: {
    x: 0,
    y: 1.6,
    z: 9.5
  }
}, {
  destinationId: 'concert-venues',
  name: 'Concert Venues',
  style: 'atelier',
  description: 'A stage hall with a grand piano, lighting desk and a listening lounge.',
  size: {
    width: 20,
    depth: 24,
    height: 7
  },
  palette: {
    floor: 0x2a2433,
    wall: 0x3a3447,
    ceiling: 0x1f1c28,
    accent: 0x7d5fff,
    light: 0xb89fff
  },
  props: [prop('theatre-stage', 0, -7), prop('piano-grand', -6, -3), prop('screen-display', 8, -8, Math.PI / 2), prop('stool-round', -4, 4), prop('stool-round', 0, 4), prop('stool-round', 4, 4), prop('counter-marble', 7, 8, Math.PI / 2), prop('plant-palm', -8, 9), prop('plant-palm', 8, 9), prop('lamp-pendant', -4, -2), prop('lamp-pendant', 4, -2), prop('lamp-pendant', 0, 5)],
  interactives: [{
    key: 'concert:hall-door',
    kind: 'door',
    action: 'open',
    label: 'Concert hall doors',
    position: {
      x: 0,
      y: 0,
      z: 11.7
    },
    assetId: 'door-oak'
  }, {
    key: 'concert:box-office',
    kind: 'info_display',
    action: 'read',
    label: 'Box office',
    position: {
      x: -5,
      y: 0,
      z: 9
    },
    assetId: 'kiosk-display'
  }, {
    key: 'concert:listening-bench',
    kind: 'bench',
    action: 'sit',
    label: 'Listening seat',
    position: {
      x: 0,
      y: 0,
      z: 2
    },
    assetId: 'bench-park'
  }, {
    key: 'concert:stage-lights',
    kind: 'streetlight',
    action: 'toggle',
    label: 'Stage lighting',
    position: {
      x: 6,
      y: 0,
      z: 4
    },
    assetId: 'lamp-floor'
  }],
  spawn: {
    x: 0,
    y: 1.6,
    z: 9.5
  }
}, {
  destinationId: 'theatres',
  name: 'Theatres',
  style: 'gallery',
  description: 'A velvet theatre with a foyer box office, programme stands and orchestra seats.',
  size: {
    width: 18,
    depth: 22,
    height: 6.5
  },
  palette: {
    floor: 0x4a2a2a,
    wall: 0x6a3a3a,
    ceiling: 0x3a2020,
    accent: 0xd8b98a,
    light: 0xffd8b0
  },
  props: [prop('theatre-stage', 0, -7), prop('armchair-linen', -4, 2, 0), prop('armchair-linen', 0, 2, 0), prop('armchair-linen', 4, 2, 0), prop('wall-art-frame', -8.4, -2, Math.PI / 2), prop('wall-art-frame', 8.4, -2, -Math.PI / 2), prop('counter-marble', -5, 8, Math.PI / 2), prop('plant-fern', -7, 9), prop('plant-fern', 7, 9), prop('lamp-pendant', 0, -2), prop('lamp-pendant', 0, 4), prop('rug-wool', 0, 2, 0, 2)],
  interactives: [{
    key: 'theatres:foyer-door',
    kind: 'door',
    action: 'open',
    label: 'Foyer doors',
    position: {
      x: 0,
      y: 0,
      z: 10.7
    },
    assetId: 'door-oak'
  }, {
    key: 'theatres:programme-stand',
    kind: 'info_display',
    action: 'read',
    label: 'Programme stand',
    position: {
      x: 5,
      y: 0,
      z: 7
    },
    assetId: 'kiosk-display'
  }, {
    key: 'theatres:orchestra-seat',
    kind: 'bench',
    action: 'sit',
    label: 'Orchestra seat',
    position: {
      x: 2,
      y: 0,
      z: 3
    },
    assetId: 'bench-park'
  }, {
    key: 'theatres:stage-light',
    kind: 'streetlight',
    action: 'toggle',
    label: 'Stage lighting',
    position: {
      x: -6,
      y: 0,
      z: 5
    },
    assetId: 'lamp-floor'
  }],
  spawn: {
    x: 0,
    y: 1.6,
    z: 9
  }
}, {
  destinationId: 'cultural-festivals',
  name: 'Cultural Festivals',
  style: 'lounge',
  description: 'A lantern-lit festival ground with food stalls, picnic tables and a programme kiosk.',
  size: {
    width: 22,
    depth: 24,
    height: 6
  },
  palette: {
    floor: 0x8a6f52,
    wall: 0xd8b98a,
    ceiling: 0xc8a878,
    accent: 0xe86a5a,
    light: 0xffe0b0
  },
  props: [prop('festival-lantern', -7, -6), prop('festival-lantern', 0, -6), prop('festival-lantern', 7, -6), prop('festival-lantern', -7, 4), prop('festival-lantern', 7, 4), prop('market-stall', -5, 0), prop('market-stall', 5, 0), prop('dining-table-oak', 0, 6), prop('stool-round', -2, 6), prop('stool-round', 2, 6), prop('bench-park', -4, 9, Math.PI), prop('rug-wool', 0, 6, 0, 1.8), prop('plant-palm', -9, 9), prop('plant-palm', 9, 9)],
  interactives: [{
    key: 'atelier:entrance-door',
    kind: 'door',
    action: 'open',
    label: 'Workshop doors',
    position: {
      x: 0,
      y: 0,
      z: 10.7
    },
    assetId: 'door-oak'
  }, {
    key: 'atelier:price-book',
    kind: 'info_display',
    action: 'read',
    label: 'Collection catalogue',
    position: {
      x: 8,
      y: 0,
      z: 8
    },
    assetId: 'kiosk-display'
  }, {
    key: 'atelier:try-chair',
    kind: 'furniture',
    action: 'sit',
    label: 'Try the armchair',
    position: {
      x: 0,
      y: 0,
      z: 5.5
    },
    assetId: 'armchair-linen'
  }, {
    key: 'atelier:showroom-light',
    kind: 'streetlight',
    action: 'toggle',
    label: 'Showroom light',
    position: {
      x: -8,
      y: 0,
      z: 8
    },
    assetId: 'lamp-floor'
  }],
  spawn: {
    x: 0,
    y: 1.6,
    z: 8.5
  }
}];
const VENUE_INDEX = new Map(VENUE_BLUEPRINTS.map(venue => [venue.destinationId, venue]));

/** Creator-published venues registered at runtime (session-scoped). */
const DYNAMIC_BLUEPRINTS = new Map();
export function registerDynamicBlueprint(blueprint) {
  DYNAMIC_BLUEPRINTS.set(blueprint.destinationId, blueprint);
}
/**
 * Synthesize an explorable blueprint from a Studio creation scene: objects
 * become props (centred on their bounds, clamped inside the room), with a
 * standard entrance door and spawn. Unknown asset ids get the labelled
 * stand-in from createAssetMesh, matching editor rendering.
 */
export function blueprintFromCreationScene(destinationId, name, data) {
  const objects = Array.isArray(data === null || data === void 0 ? void 0 : data.objects) ? data.objects : [];
  const num = (v, fallback = 0) => typeof v === 'number' && Number.isFinite(v) ? v : fallback;
  const xs = objects.map(o => {
    var _o$position;
    return num((_o$position = o.position) === null || _o$position === void 0 ? void 0 : _o$position.x);
  });
  const zs = objects.map(o => {
    var _o$position2;
    return num((_o$position2 = o.position) === null || _o$position2 === void 0 ? void 0 : _o$position2.z);
  });
  const width = objects.length ? Math.max(10, Math.min(24, Math.ceil(Math.max(...xs) - Math.min(...xs) + 8))) : 14;
  const depth = objects.length ? Math.max(10, Math.min(24, Math.ceil(Math.max(...zs) - Math.min(...zs) + 8))) : 16;
  const cx = objects.length ? (Math.max(...xs) + Math.min(...xs)) / 2 : 0;
  const cz = objects.length ? (Math.max(...zs) + Math.min(...zs)) / 2 : 0;
  const clampX = x => Math.max(-width / 2 + 1, Math.min(width / 2 - 1, x));
  const clampZ = z => Math.max(-depth / 2 + 1, Math.min(depth / 2 - 1, z));
  const props = objects.map(o => {
    var _o$position3, _o$position4, _o$rotation, _o$scale;
    return {
      assetId: String(o.asset_id || 'object'),
      position: {
        x: clampX(num((_o$position3 = o.position) === null || _o$position3 === void 0 ? void 0 : _o$position3.x) - cx),
        y: 0,
        z: clampZ(num((_o$position4 = o.position) === null || _o$position4 === void 0 ? void 0 : _o$position4.z) - cz)
      },
      rotationY: num((_o$rotation = o.rotation) === null || _o$rotation === void 0 ? void 0 : _o$rotation.y),
      scale: Math.max(0.4, Math.min(2.5, num((_o$scale = o.scale) === null || _o$scale === void 0 ? void 0 : _o$scale.x, 1) || 1))
    };
  });
  return {
    destinationId,
    name: name || 'Creator venue',
    style: 'gallery',
    description: 'A resident-created space, published from the Studio.',
    size: {
      width,
      depth,
      height: 5.5
    },
    palette: {
      floor: 0xd8d2c6,
      wall: 0xe9e3d8,
      ceiling: 0xf2eee7,
      accent: 0xb08d57,
      light: 0xfff2d8
    },
    props,
    interactives: [{
      key: `${destinationId}:entrance-door`,
      kind: 'door',
      action: 'open',
      label: 'Entrance doors',
      position: {
        x: 0,
        y: 0,
        z: depth / 2 - 0.3
      },
      assetId: 'door-oak'
    }],
    spawn: {
      x: 0,
      y: 1.6,
      z: depth / 2 - 2.5
    }
  };
}
export function getVenueBlueprint(destinationId) {
  var _DYNAMIC_BLUEPRINTS$g;
  return (_DYNAMIC_BLUEPRINTS$g = DYNAMIC_BLUEPRINTS.get(destinationId)) !== null && _DYNAMIC_BLUEPRINTS$g !== void 0 ? _DYNAMIC_BLUEPRINTS$g : VENUE_INDEX.get(destinationId);
}

/**
 * Initial heading at a venue spawn: face the room centre. The explorer's
 * forward vector is (-sin yaw, -cos yaw), so yaw = atan2(-dx, -dz) aims it at
 * (dx, dz) from the spawn — entering feels like stepping in and looking
 * around, not spawning facing a wall.
 */
export function venueSpawnYaw(blueprint) {
  const dx = 0 - blueprint.spawn.x;
  const dz = 0 - blueprint.spawn.z;
  if (dx === 0 && dz === 0) return 0;
  return Math.atan2(-dx, -dz);
}

/**
 * Spawn heading when arriving from the street: mostly facing the room, but
 * keeping a share of the player's approach heading so walking through the
 * doorway does not snap the view. Without an entry heading this is exactly
 * `venueSpawnYaw`.
 */
/**
 * Where a hosted venue cell sits in the city scene for a street entrance.
 *
 * The venue shell's front wall (local +z, with the entrance gap) lands just
 * behind the entrance pad's doorframe, so the spawn — a few metres inside the
 * front wall — is immediately inside the threshold the player walked up to.
 * The cell is lifted slightly so the venue floor (top at local y=0) clears
 * the street slabs (tops at y≈0.12) it now stands on; the entry fade hides
 * the small threshold step. Simulation stays venue-local under the cell root.
 */
export const VENUE_CELL_FRONT_GAP = 1.4;
export const VENUE_CELL_Y = 0.3;
export function venueCellPlacement(entrance, size) {
  return {
    x: entrance.x,
    y: VENUE_CELL_Y,
    z: entrance.z - size.depth / 2 - VENUE_CELL_FRONT_GAP
  };
}

/**
 * Street-space wall colliders for a venue shell at its entrance, so the
 * streamed-in preview building is solid while approaching (the entrance gap
 * stays open). Mirrors the shell's front/back/side wall segments.
 */
export function venueShellWorldColliders(blueprint, entrance) {
  const {
    width,
    depth
  } = blueprint.size;
  const placement = venueCellPlacement(entrance, blueprint.size);
  const halfGap = 1.8;
  const segments = [[-width / 2, -depth / 2, width / 2, -depth / 2], [-width / 2, -depth / 2, -width / 2, depth / 2], [width / 2, -depth / 2, width / 2, depth / 2], [-width / 2, depth / 2, -halfGap, depth / 2], [halfGap, depth / 2, width / 2, depth / 2]];
  return segments.map(([ax, az, bx, bz]) => ({
    ax: placement.x + ax,
    az: placement.z + az,
    bx: placement.x + bx,
    bz: placement.z + bz,
    r: 0.16
  }));
}
export function venueEntryYaw(blueprint, entryYaw) {
  const centre = venueSpawnYaw(blueprint);
  if (entryYaw === undefined || entryYaw === null || !Number.isFinite(entryYaw)) return centre;
  const TWO_PI = Math.PI * 2;
  let delta = (entryYaw - centre) % TWO_PI;
  if (delta > Math.PI) delta -= TWO_PI;
  if (delta < -Math.PI) delta += TWO_PI;
  return centre + delta * 0.35;
}
export function venueDestinationIds() {
  return VENUE_BLUEPRINTS.map(venue => venue.destinationId);
}

// ── Shared procedural asset factory ─────────────────────────────────────────

const material = (color, options = {}) => new THREE.MeshStandardMaterial({
  color,
  roughness: 0.78,
  metalness: 0.04,
  ...options
});
function boxMesh(width, height, depth, mat, x = 0, y = 0, z = 0) {
  const mesh = new THREE.Mesh(new THREE.BoxGeometry(width, height, depth), mat);
  mesh.position.set(x, y, z);
  mesh.castShadow = true;
  mesh.receiveShadow = true;
  return mesh;
}
function cylinderMesh(radius, height, mat, x = 0, y = 0, z = 0, segments = 16) {
  const mesh = new THREE.Mesh(new THREE.CylinderGeometry(radius, radius, height, segments), mat);
  mesh.position.set(x, y, z);
  mesh.castShadow = true;
  return mesh;
}
function sphereMesh(radius, mat, x = 0, y = 0, z = 0, detail = 16) {
  const mesh = new THREE.Mesh(new THREE.SphereGeometry(radius, detail, detail), mat);
  mesh.position.set(x, y, z);
  return mesh;
}

/** Footprint radius used for walk collision. */
export const ASSET_COLLISION_RADIUS = {
  'sofa-modern': 0.9,
  'armchair-linen': 0.5,
  'dining-table-oak': 0.9,
  'bed-platform': 1.1,
  'lamp-floor': 0.25,
  'lamp-pendant': 0,
  'rug-wool': 0,
  'plant-palm': 0.4,
  'plant-fern': 0.35,
  'wall-art-frame': 0,
  'shelf-books': 0.5,
  'counter-marble': 0.8,
  'window-tall': 0,
  'door-oak': 0,
  'fountain-stone': 1.1,
  'bench-park': 0.6,
  'column-marble': 0.5,
  'pedestal-marble': 0.4,
  'sculpture-orb': 0,
  'planter-tall': 0.5,
  'reception-desk': 1.0,
  'velvet-rope': 0.5,
  'pool-water': 0,
  'lounger': 0.7,
  'candle-cluster': 0.3,
  'workbench-atelier': 0.9,
  'fabric-roll': 0.4,
  'stool-round': 0.3,
  'screen-display': 0.4,
  'kiosk-display': 0.4,
  'display-vitrine': 0.5,
  'book-stack': 0.25,
  'arcade-cabinet': 0.5,
  'glasshouse-bed': 1.0,
  'harbor-boat': 1.0,
  'fireplace-stone': 1.1,
  'tech-terminal': 0.4,
  'market-stall': 1.0,
  'beach-umbrella': 0.3,
  'carousel-horse': 0.5,
  'gym-equipment': 0.8,
  'piano-grand': 1.1,
  'theatre-stage': 2.2,
  'festival-lantern': 0.25
};

/** Build one ORVYNE asset from primitive geometry. Unknown ids get a labelled stand-in. */
export function createAssetMesh(assetId) {
  const group = new THREE.Group();
  group.name = assetId;
  switch (assetId) {
    case 'sofa-modern':
      {
        const fabric = material(0x6f7f8f);
        group.add(boxMesh(2.2, 0.35, 0.9, fabric, 0, 0.28, 0));
        group.add(boxMesh(2.2, 0.45, 0.22, fabric, 0, 0.55, -0.36));
        group.add(boxMesh(0.22, 0.45, 0.9, fabric, -1.0, 0.45, 0));
        group.add(boxMesh(0.22, 0.45, 0.9, fabric, 1.0, 0.45, 0));
        group.add(boxMesh(0.9, 0.14, 0.78, material(0x8596a6), -0.5, 0.5, 0.02));
        group.add(boxMesh(0.9, 0.14, 0.78, material(0x8596a6), 0.5, 0.5, 0.02));
        break;
      }
    case 'armchair-linen':
      {
        const linen = material(0xcbb9a0);
        group.add(boxMesh(0.85, 0.3, 0.8, linen, 0, 0.32, 0));
        group.add(boxMesh(0.85, 0.55, 0.16, linen, 0, 0.62, -0.32));
        group.add(boxMesh(0.14, 0.4, 0.8, linen, -0.36, 0.45, 0));
        group.add(boxMesh(0.14, 0.4, 0.8, linen, 0.36, 0.45, 0));
        break;
      }
    case 'dining-table-oak':
      {
        const oak = material(0x8a5a2b);
        group.add(boxMesh(1.6, 0.09, 0.9, oak, 0, 0.75, 0));
        for (const x of [-0.68, 0.68]) for (const z of [-0.34, 0.34]) group.add(boxMesh(0.09, 0.72, 0.09, oak, x, 0.36, z));
        break;
      }
    case 'bed-platform':
      {
        group.add(boxMesh(1.8, 0.3, 2.1, material(0x6d5b4b), 0, 0.2, 0));
        group.add(boxMesh(1.7, 0.22, 2.0, material(0xd8d4cc), 0, 0.46, 0));
        group.add(boxMesh(1.7, 0.12, 1.3, material(0x7f8fa6), 0, 0.6, 0.3));
        group.add(boxMesh(1.8, 0.75, 0.12, material(0x6d5b4b), 0, 0.6, -1.0));
        break;
      }
    case 'lamp-floor':
      {
        const metal = material(0x9c8a6a, {
          metalness: 0.5,
          roughness: 0.4
        });
        group.add(cylinderMesh(0.22, 0.05, metal, 0, 0.03, 0));
        group.add(cylinderMesh(0.035, 1.6, metal, 0, 0.82, 0));
        const shade = new THREE.Mesh(new THREE.ConeGeometry(0.3, 0.35, 20, 1, true), material(0xf0e0b8, {
          emissive: 0xffdda0,
          emissiveIntensity: 0.6,
          side: THREE.DoubleSide
        }));
        shade.position.set(0, 1.68, 0);
        group.add(shade);
        break;
      }
    case 'lamp-pendant':
      {
        group.add(cylinderMesh(0.02, 0.8, material(0x3a3a3a), 0, 2.4, 0));
        const shade = new THREE.Mesh(new THREE.ConeGeometry(0.36, 0.32, 20, 1, true), material(0xf6e7c8, {
          emissive: 0xffdda0,
          emissiveIntensity: 0.7,
          side: THREE.DoubleSide
        }));
        shade.position.set(0, 1.95, 0);
        group.add(shade);
        break;
      }
    case 'rug-wool':
      {
        const rug = new THREE.Mesh(new THREE.PlaneGeometry(3, 2.2), material(0x9b7e6a, {
          roughness: 1
        }));
        rug.rotation.x = -Math.PI / 2;
        rug.position.y = 0.012;
        group.add(rug);
        break;
      }
    case 'plant-palm':
      {
        group.add(cylinderMesh(0.3, 0.5, material(0x8a6f52), 0, 0.25, 0));
        for (let i = 0; i < 6; i += 1) {
          const leaf = boxMesh(0.1, 1.1, 0.36, material(0x4f7a45), 0, 1.0, 0);
          leaf.rotation.z = Math.PI / 3.2;
          leaf.rotation.y = i / 6 * Math.PI * 2;
          group.add(leaf);
        }
        break;
      }
    case 'plant-fern':
      {
        group.add(cylinderMesh(0.24, 0.35, material(0x8a6f52), 0, 0.17, 0));
        for (let i = 0; i < 7; i += 1) {
          const leaf = boxMesh(0.08, 0.55, 0.22, material(0x5d8a4f), 0, 0.55, 0);
          leaf.rotation.z = Math.PI / 3.4;
          leaf.rotation.y = i / 7 * Math.PI * 2;
          group.add(leaf);
        }
        break;
      }
    case 'wall-art-frame':
      {
        const frame = boxMesh(1.5, 1.0, 0.08, material(0x6b4f32), 0, 1.7, 0);
        group.add(frame);
        group.add(boxMesh(1.3, 0.82, 0.02, material(0x7d8fa1), 0, 1.7, 0.05));
        group.add(boxMesh(0.5, 0.3, 0.015, material(0xd8b98a), -0.2, 1.7, 0.07));
        break;
      }
    case 'shelf-books':
      {
        const wood = material(0x6b4f32);
        group.add(boxMesh(1.4, 2.0, 0.35, wood, 0, 1.0, 0));
        for (let i = 0; i < 4; i += 1) group.add(boxMesh(1.24, 0.36, 0.3, material([0x7d5a50, 0x4f6d7a, 0x8a7a4f, 0x5f7a63][i]), 0, 0.3 + i * 0.46, 0.04));
        break;
      }
    case 'counter-marble':
      {
        group.add(boxMesh(2.0, 0.9, 0.6, material(0x7a6a58), 0, 0.45, 0));
        group.add(boxMesh(2.1, 0.08, 0.7, material(0xe4e2dc, {
          roughness: 0.3
        }), 0, 0.94, 0));
        break;
      }
    case 'window-tall':
      {
        group.add(boxMesh(1.2, 2.4, 0.08, material(0xcfd8dc, {
          transparent: true,
          opacity: 0.45
        }), 0, 1.3, 0));
        group.add(boxMesh(1.35, 0.1, 0.12, material(0x6b5a42), 0, 2.55, 0));
        group.add(boxMesh(1.35, 0.1, 0.12, material(0x6b5a42), 0, 0.1, 0));
        break;
      }
    case 'door-oak':
      {
        const pivot = new THREE.Group();
        pivot.name = 'door-pivot';
        const panel = boxMesh(1.5, 2.4, 0.1, material(0x7a5433), 0.75, 1.2, 0);
        pivot.add(panel);
        pivot.add(sphereMesh(0.05, material(0xd4af37, {
          metalness: 0.8,
          roughness: 0.2
        }), 1.32, 1.15, 0.08));
        group.add(boxMesh(1.9, 2.6, 0.18, material(0x5c4028), 0, 1.3, -0.05));
        group.add(pivot);
        break;
      }
    case 'fountain-stone':
      {
        const stone = material(0x9a9a94, {
          roughness: 0.95
        });
        group.add(cylinderMesh(1.0, 0.35, stone, 0, 0.17, 0, 24));
        group.add(cylinderMesh(0.16, 0.9, stone, 0, 0.6, 0));
        group.add(sphereMesh(0.3, material(0x6fa8b8, {
          transparent: true,
          opacity: 0.7
        }), 0, 1.1, 0));
        break;
      }
    case 'bench-park':
      {
        const wood = material(0x7a5a3a);
        group.add(boxMesh(1.6, 0.08, 0.42, wood, 0, 0.45, 0));
        group.add(boxMesh(1.6, 0.38, 0.06, wood, 0, 0.72, -0.18));
        group.add(boxMesh(0.08, 0.45, 0.4, material(0x3f3f3f), -0.65, 0.22, 0));
        group.add(boxMesh(0.08, 0.45, 0.4, material(0x3f3f3f), 0.65, 0.22, 0));
        break;
      }
    case 'column-marble':
      {
        const marble = material(0xe6e1d6, {
          roughness: 0.4
        });
        group.add(cylinderMesh(0.42, 4.6, marble, 0, 2.3, 0, 20));
        group.add(boxMesh(0.95, 0.2, 0.95, marble, 0, 0.1, 0));
        group.add(boxMesh(0.95, 0.2, 0.95, marble, 0, 4.7, 0));
        break;
      }
    case 'pedestal-marble':
      {
        group.add(boxMesh(0.6, 1.1, 0.6, material(0xded9cf, {
          roughness: 0.45
        }), 0, 0.55, 0));
        break;
      }
    case 'sculpture-orb':
      {
        group.add(sphereMesh(0.3, material(0xb08d57, {
          metalness: 0.7,
          roughness: 0.25
        }), 0, 1.35, 0, 24));
        break;
      }
    case 'planter-tall':
      {
        group.add(cylinderMesh(0.4, 0.7, material(0x6d6a62), 0, 0.35, 0));
        group.add(sphereMesh(0.5, material(0x4f7a45), 0, 1.15, 0));
        group.add(sphereMesh(0.34, material(0x5d8a4f), 0.2, 1.5, 0.1));
        break;
      }
    case 'reception-desk':
      {
        group.add(boxMesh(2.4, 1.0, 0.8, material(0x5a4a3a), 0, 0.5, 0));
        group.add(boxMesh(2.5, 0.08, 0.9, material(0xe4e2dc, {
          roughness: 0.3
        }), 0, 1.04, 0));
        group.add(boxMesh(0.4, 0.3, 0.05, material(0x8ab8c8, {
          emissive: 0x224455
        }), 0.6, 0.7, 0.43));
        break;
      }
    case 'velvet-rope':
      {
        group.add(cylinderMesh(0.04, 1.0, material(0xc9a227, {
          metalness: 0.8,
          roughness: 0.2
        }), -0.6, 0.5, 0));
        group.add(cylinderMesh(0.04, 1.0, material(0xc9a227, {
          metalness: 0.8,
          roughness: 0.2
        }), 0.6, 0.5, 0));
        const rope = new THREE.Mesh(new THREE.TorusGeometry(0.6, 0.025, 8, 24, Math.PI), material(0x6a1f2a));
        rope.rotation.z = Math.PI;
        rope.position.y = 0.95;
        group.add(rope);
        break;
      }
    case 'pool-water':
      {
        const water = new THREE.Mesh(new THREE.PlaneGeometry(7, 5, 1, 1), material(0x3f7f8f, {
          transparent: true,
          opacity: 0.72,
          roughness: 0.15,
          metalness: 0.25
        }));
        water.rotation.x = -Math.PI / 2;
        water.position.y = 0.06;
        group.add(water);
        group.add(boxMesh(7.4, 0.18, 5.4, material(0x8f8a80), 0, 0.02, 0));
        break;
      }
    case 'lounger':
      {
        group.add(boxMesh(0.7, 0.12, 1.8, material(0xd8d4cc), 0, 0.35, 0));
        group.add(boxMesh(0.7, 0.5, 0.1, material(0xd8d4cc), 0, 0.6, -0.82));
        for (const x of [-0.28, 0.28]) for (const z of [-0.7, 0.7]) group.add(boxMesh(0.05, 0.32, 0.05, material(0x6b5a42), x, 0.16, z));
        break;
      }
    case 'candle-cluster':
      {
        for (const [x, z, h] of [[0, 0, 0.5], [0.18, 0.12, 0.34], [-0.16, 0.1, 0.42]]) {
          group.add(cylinderMesh(0.05, h, material(0xf1e6cf), x, h / 2, z));
          group.add(sphereMesh(0.035, material(0xffb84d, {
            emissive: 0xff9a2d,
            emissiveIntensity: 1.2
          }), x, h + 0.04, z, 8));
        }
        break;
      }
    case 'workbench-atelier':
      {
        group.add(boxMesh(2.2, 0.12, 0.9, material(0x6b4a2b), 0, 0.95, 0));
        for (const x of [-0.95, 0.95]) for (const z of [-0.35, 0.35]) group.add(boxMesh(0.1, 0.9, 0.1, material(0x5a3f26), x, 0.45, z));
        group.add(boxMesh(0.4, 0.08, 0.3, material(0x9aa0a6, {
          metalness: 0.5
        }), -0.5, 1.05, 0));
        break;
      }
    case 'fabric-roll':
      {
        const colors = [0x9b6a4f, 0x5f7a63, 0x7d6a8a];
        colors.forEach((color, index) => {
          group.add(cylinderMesh(0.12, 0.8, material(color), index * 0.26 - 0.26, 0.4, 0, 12));
        });
        break;
      }
    case 'stool-round':
      {
        group.add(cylinderMesh(0.28, 0.07, material(0x8a5a2b), 0, 0.55, 0));
        group.add(cylinderMesh(0.05, 0.55, material(0x5a3f26), 0, 0.28, 0));
        group.add(cylinderMesh(0.2, 0.04, material(0x5a3f26), 0, 0.02, 0));
        break;
      }
    case 'screen-display':
      {
        group.add(boxMesh(1.8, 0.9, 0.08, material(0x1d2733), 0, 1.6, 0));
        group.add(boxMesh(1.7, 0.8, 0.02, material(0x3f7f8f, {
          emissive: 0x1f5f6f,
          emissiveIntensity: 0.8
        }), 0, 1.6, 0.06));
        group.add(boxMesh(0.12, 1.2, 0.12, material(0x333333), 0, 0.7, 0));
        break;
      }
    case 'kiosk-display':
      {
        group.add(boxMesh(0.6, 1.1, 0.45, material(0x3a3f45), 0, 0.55, 0));
        group.add(boxMesh(0.54, 0.4, 0.02, material(0x9ad1e0, {
          emissive: 0x2f6f7f,
          emissiveIntensity: 0.9
        }), 0, 1.05, 0.24));
        break;
      }
    case 'display-vitrine':
      {
        group.add(boxMesh(0.9, 1.0, 0.5, material(0x3a332c), 0, 0.5, 0));
        group.add(boxMesh(0.82, 0.7, 0.04, material(0xcfe8f0, {
          transparent: true,
          opacity: 0.35
        }), 0, 1.25, 0.24));
        group.add(boxMesh(0.82, 0.7, 0.04, material(0xcfe8f0, {
          transparent: true,
          opacity: 0.35
        }), 0, 1.25, -0.24));
        group.add(boxMesh(0.06, 0.7, 0.5, material(0xcfe8f0, {
          transparent: true,
          opacity: 0.35
        }), -0.4, 1.25, 0));
        group.add(boxMesh(0.06, 0.7, 0.5, material(0xcfe8f0, {
          transparent: true,
          opacity: 0.35
        }), 0.4, 1.25, 0));
        group.add(sphereMesh(0.1, material(0xd8b98a, {
          metalness: 0.8,
          roughness: 0.2
        }), 0, 1.2, 0, 12));
        break;
      }
    case 'book-stack':
      {
        const colors = [0x7d5a50, 0x4f6d7a, 0x8a7a4f, 0x5f7a63];
        colors.forEach((color, index) => group.add(boxMesh(0.44 - index * 0.03, 0.1, 0.32, material(color), 0, 0.06 + index * 0.11, 0)));
        break;
      }
    case 'arcade-cabinet':
      {
        group.add(boxMesh(0.8, 1.8, 0.6, material(0x2b2536), 0, 0.9, 0));
        group.add(boxMesh(0.66, 0.5, 0.04, material(0x8f7bff, {
          emissive: 0x5f3fdf,
          emissiveIntensity: 1.0
        }), 0, 1.35, 0.32));
        group.add(boxMesh(0.66, 0.16, 0.3, material(0x1d1926), 0, 0.95, 0.36));
        group.add(sphereMesh(0.05, material(0xff5f8f), -0.12, 0.99, 0.46, 8));
        group.add(sphereMesh(0.05, material(0x5fffd0), 0.12, 0.99, 0.46, 8));
        break;
      }
    case 'glasshouse-bed':
      {
        group.add(boxMesh(2.2, 0.35, 1.2, material(0x6d6a62), 0, 0.18, 0));
        for (let i = 0; i < 5; i += 1) {
          const plant = createAssetMesh(i % 2 ? 'plant-fern' : 'plant-palm');
          plant.position.set(-0.8 + i * 0.4, 0.3, i % 2 ? 0.2 : -0.2);
          plant.scale.setScalar(0.55);
          group.add(plant);
        }
        break;
      }
    case 'harbor-boat':
      {
        const hull = material(0x7a4a2b);
        group.add(boxMesh(2.4, 0.5, 0.9, hull, 0, 0.35, 0));
        group.add(boxMesh(2.0, 0.22, 0.7, material(0xcfc6b0), 0, 0.62, 0));
        group.add(cylinderMesh(0.06, 2.2, material(0x6b4a2b), 0, 1.6, 0));
        const sail = new THREE.Mesh(new THREE.PlaneGeometry(1.4, 1.6), material(0xf0ece0, {
          side: THREE.DoubleSide
        }));
        sail.position.set(0.55, 1.9, 0);
        sail.rotation.y = Math.PI / 2;
        group.add(sail);
        break;
      }
    case 'fireplace-stone':
      {
        const stone = material(0x8a8580, {
          roughness: 0.95
        });
        group.add(boxMesh(2.2, 0.9, 0.6, stone, 0, 0.45, 0));
        group.add(boxMesh(2.4, 0.12, 0.7, material(0x6d6862), 0, 0.94, 0));
        group.add(boxMesh(1.4, 2.4, 0.5, stone, 0, 2.0, 0));
        group.add(boxMesh(1.1, 0.5, 0.2, material(0x2a1f18, {
          emissive: 0xff7a2d,
          emissiveIntensity: 1.1
        }), 0, 0.35, 0.24));
        break;
      }
    case 'tech-terminal':
      {
        group.add(boxMesh(0.8, 1.0, 0.4, material(0x22262e), 0, 0.5, 0));
        group.add(boxMesh(0.72, 0.5, 0.03, material(0x2f6f8f, {
          emissive: 0x2fb8d8,
          emissiveIntensity: 1.0
        }), 0, 1.15, 0.2));
        group.add(boxMesh(0.5, 0.05, 0.24, material(0x3a3f45), 0, 0.98, 0.24));
        group.add(sphereMesh(0.03, material(0xff5f8f, {
          emissive: 0xff2f6f
        }), -0.15, 0.94, 0.3, 8));
        group.add(sphereMesh(0.03, material(0x5fffd0, {
          emissive: 0x2fd8a8
        }), 0.15, 0.94, 0.3, 8));
        break;
      }
    case 'market-stall':
      {
        group.add(boxMesh(2.0, 0.9, 0.8, material(0x8a5a2b), 0, 0.45, 0));
        for (const x of [-0.85, 0.85]) group.add(cylinderMesh(0.04, 2.0, material(0x6b4a2b), x, 1.9, -0.3));
        const canopy = new THREE.Mesh(new THREE.ConeGeometry(1.7, 0.7, 4), material(0xc0503a));
        canopy.position.set(0, 2.4, 0);
        canopy.rotation.y = Math.PI / 4;
        group.add(canopy);
        group.add(boxMesh(0.4, 0.3, 0.3, material(0xd8b98a), -0.55, 1.05, 0));
        group.add(sphereMesh(0.16, material(0xc0503a), 0.2, 1.06, 0));
        group.add(sphereMesh(0.16, material(0xe0a030), 0.55, 1.06, 0));
        break;
      }
    case 'beach-umbrella':
      {
        group.add(cylinderMesh(0.05, 2.2, material(0xe8e2d4), 0, 1.1, 0));
        const canopy = new THREE.Mesh(new THREE.ConeGeometry(1.5, 0.6, 10, 1, true), material(0xe86a5a, {
          side: THREE.DoubleSide
        }));
        canopy.position.set(0, 2.2, 0);
        group.add(canopy);
        group.add(cylinderMesh(0.3, 0.14, material(0xcfc6b0), 0, 0.07, 0, 12));
        break;
      }
    case 'carousel-horse':
      {
        group.add(cylinderMesh(0.05, 2.6, material(0xd8b98a, {
          metalness: 0.6
        }), 0, 1.3, 0));
        group.add(boxMesh(0.7, 0.4, 0.3, material(0xf0e6d8), 0, 1.05, 0));
        group.add(boxMesh(0.3, 0.5, 0.24, material(0xf0e6d8), 0.45, 1.35, 0));
        group.add(boxMesh(0.24, 0.6, 0.2, material(0xd8b98a), -0.3, 0.7, 0.08));
        group.add(boxMesh(0.24, 0.6, 0.2, material(0xd8b98a), 0.2, 0.7, -0.08));
        group.add(boxMesh(0.4, 0.1, 0.28, material(0xc0503a), 0, 1.2, 0));
        break;
      }
    case 'gym-equipment':
      {
        const metal = material(0x3a3f45, {
          metalness: 0.6,
          roughness: 0.35
        });
        for (const x of [-0.6, 0.6]) group.add(cylinderMesh(0.05, 2.0, metal, x, 1.0, 0));
        group.add(cylinderMesh(0.05, 1.4, metal, 0, 2.0, 0));
        group.add(boxMesh(1.2, 0.1, 0.3, material(0x2a2d33), 0, 0.45, 0.5));
        for (const x of [-0.5, 0.5]) group.add(cylinderMesh(0.18, 0.1, material(0x22262e), x, 1.95, 0));
        break;
      }
    case 'piano-grand':
      {
        const black = material(0x141414, {
          roughness: 0.25,
          metalness: 0.2
        });
        group.add(boxMesh(1.8, 0.28, 1.0, black, 0, 0.8, 0));
        group.add(boxMesh(1.7, 0.06, 0.9, material(0xf2f0ea), 0, 0.95, 0));
        const lid = boxMesh(1.7, 0.04, 0.9, black, 0, 1.02, -0.1);
        lid.rotation.x = -0.28;
        group.add(lid);
        group.add(boxMesh(1.5, 0.08, 0.24, material(0xf2f0ea), 0, 0.86, 0.62));
        for (const [x, z] of [[-0.7, -0.35], [0.7, -0.35], [0, 0.4]]) group.add(cylinderMesh(0.05, 0.7, black, x, 0.35, z));
        break;
      }
    case 'theatre-stage':
      {
        group.add(boxMesh(6, 0.6, 3, material(0x5a3a2a), 0, 0.3, 0));
        group.add(boxMesh(6, 0.08, 3, material(0x7a5433), 0, 0.64, 0));
        const curtain = boxMesh(6, 3.4, 0.1, material(0x6a1f2a), 0, 2.3, -1.4);
        group.add(curtain);
        for (const x of [-2.7, 2.7]) group.add(boxMesh(0.6, 3.4, 0.2, material(0x561822), x, 2.3, -1.3));
        group.add(boxMesh(6.4, 0.3, 0.3, material(0xd8b98a, {
          metalness: 0.5
        }), 0, 4.1, -1.3));
        break;
      }
    case 'festival-lantern':
      {
        group.add(cylinderMesh(0.05, 3.0, material(0x6b4a2b), 0, 1.5, 0));
        for (const [y, color] of [[2.8, 0xe86a5a], [2.2, 0xe0a030], [1.6, 0x7d5fff]]) {
          const lantern = sphereMesh(0.26, material(color, {
            emissive: color,
            emissiveIntensity: 0.9
          }), 0.3, y, 0, 12);
          lantern.scale.y = 1.2;
          group.add(lantern);
          group.add(boxMesh(0.4, 0.03, 0.03, material(0x3a2a1a), 0.15, y + 0.28, 0));
        }
        break;
      }
    default:
      {
        const stand = boxMesh(0.7, 0.7, 0.7, material(0x8a8f98), 0, 0.35, 0);
        group.add(stand);
        break;
      }
  }
  group.traverse(child => {
    if (child.isMesh) {
      child.castShadow = true;
      child.receiveShadow = true;
    }
  });
  return group;
}

// ── Venue shell and interactive handles ─────────────────────────────────────

function wallSegment(colliders, x1, z1, x2, z2) {
  colliders.push({
    ax: x1,
    az: z1,
    bx: x2,
    bz: z2,
    r: 0.16
  });
}
function buildShell(blueprint) {
  const group = new THREE.Group();
  group.name = 'venue-shell';
  const {
    width,
    depth,
    height
  } = blueprint.size;
  const colliders = [];
  const floor = boxMesh(width, 0.2, depth, material(blueprint.palette.floor, {
    roughness: 0.9
  }), 0, -0.1, 0);
  const ceiling = boxMesh(width, 0.2, depth, material(blueprint.palette.ceiling, {
    roughness: 0.95
  }), 0, height, 0);
  group.add(floor, ceiling);
  const wallMat = material(blueprint.palette.wall, {
    roughness: 0.92
  });
  const thickness = 0.3;
  const back = boxMesh(width, height, thickness, wallMat, 0, height / 2, -depth / 2);
  const left = boxMesh(thickness, height, depth, wallMat, -width / 2, height / 2, 0);
  const right = boxMesh(thickness, height, depth, wallMat, width / 2, height / 2, 0);
  const entranceWidth = 3.6;
  const frontSide = (width - entranceWidth) / 2;
  const frontLeft = boxMesh(frontSide, height, thickness, wallMat, -(entranceWidth / 2 + frontSide / 2), height / 2, depth / 2);
  const frontRight = boxMesh(frontSide, height, thickness, wallMat, entranceWidth / 2 + frontSide / 2, height / 2, depth / 2);
  const lintel = boxMesh(entranceWidth, height - 2.9, thickness, wallMat, 0, 2.9 + (height - 2.9) / 2, depth / 2);
  group.add(back, left, right, frontLeft, frontRight, lintel);
  wallSegment(colliders, -width / 2, -depth / 2, width / 2, -depth / 2);
  wallSegment(colliders, -width / 2, -depth / 2, -width / 2, depth / 2);
  wallSegment(colliders, width / 2, -depth / 2, width / 2, depth / 2);
  wallSegment(colliders, -width / 2, depth / 2, -entranceWidth / 2, depth / 2);
  wallSegment(colliders, entranceWidth / 2, depth / 2, width / 2, depth / 2);

  // Skirting and cornice give the room architectural depth.
  const trim = material(blueprint.palette.accent, {
    metalness: 0.25,
    roughness: 0.6
  });
  group.add(boxMesh(width - 0.4, 0.12, depth - 0.4, trim, 0, 0.06, 0).translateY(0.01));
  group.add(boxMesh(width - 0.6, 0.1, 0.1, trim, 0, height - 0.2, -depth / 2 + 0.15));
  group.add(boxMesh(0.1, 0.1, depth - 0.6, trim, -width / 2 + 0.15, height - 0.2, 0));
  group.add(boxMesh(0.1, 0.1, depth - 0.6, trim, width / 2 - 0.15, height - 0.2, 0));
  return {
    group,
    colliders
  };
}

/**
 * Shell-only venue build for approach previews: floor/ceiling/walls with the
 * entrance gap, positioned by the caller at the street entrance. Cheap enough
 * to stream in while the player is still approaching; the full interior
 * (props/interactives/custom objects) only builds on entry.
 */
export function buildVenueShellPreview(blueprint) {
  const {
    group,
    colliders
  } = buildShell(blueprint);
  return {
    group,
    colliders,
    dispose() {
      group.traverse(child => {
        var _mesh$geometry;
        const mesh = child;
        if (!mesh.isMesh) return;
        (_mesh$geometry = mesh.geometry) === null || _mesh$geometry === void 0 || _mesh$geometry.dispose();
        const materials = Array.isArray(mesh.material) ? mesh.material : [mesh.material];
        materials.forEach(entry => entry === null || entry === void 0 ? void 0 : entry.dispose());
      });
      group.clear();
    }
  };
}
function buildInteractive(spec, blueprint) {
  const object = createAssetMesh(spec.assetId);
  object.position.set(spec.position.x, 0, spec.position.z);
  object.userData.interactiveKey = spec.key;
  object.userData.interactiveKind = spec.kind;
  object.userData.interactiveAction = spec.action;
  object.userData.interactiveLabel = spec.label;
  object.userData.interactiveService = spec.service;
  let light = null;
  if (spec.kind === 'streetlight') {
    light = new THREE.PointLight(blueprint.palette.light, 8, 12);
    light.position.set(0, 1.7, 0);
    object.add(light);
  }
  const applyState = state => {
    if (spec.kind === 'door') {
      const pivot = object.getObjectByName('door-pivot');
      if (pivot) pivot.rotation.y = state.open ? Math.PI / 2.2 : 0;
      object.traverse(child => {
        const mesh = child;
        if (mesh.isMesh && mesh.material instanceof THREE.MeshStandardMaterial && state.locked) {
          mesh.material.color.offsetHSL(0, 0.1, -0.08);
        }
      });
    } else if (spec.kind === 'streetlight') {
      const on = state.on !== false;
      if (light) light.intensity = on ? 8 : 0;
      object.traverse(child => {
        const mesh = child;
        if (mesh.isMesh && mesh.material instanceof THREE.MeshStandardMaterial) {
          mesh.material.emissiveIntensity = on ? 0.7 : 0.05;
        }
      });
    } else if (spec.kind === 'bench' || spec.kind === 'furniture') {
      const occupied = Boolean(state.occupied);
      object.position.y = occupied ? -0.05 : 0;
    } else if (spec.kind === 'environmental_control') {
      var _state$preset;
      const preset = String((_state$preset = state.preset) !== null && _state$preset !== void 0 ? _state$preset : 'day');
      const tint = {
        day: 0xfff2d8,
        evening: 0xffb877,
        night: 0x5f7fa8,
        rain: 0x8aa0b0,
        clear: 0xffffff
      };
      object.traverse(child => {
        const mesh = child;
        if (mesh.isMesh && mesh.material instanceof THREE.MeshStandardMaterial) {
          var _tint$preset;
          mesh.material.emissive = new THREE.Color((_tint$preset = tint[preset]) !== null && _tint$preset !== void 0 ? _tint$preset : 0xffffff);
          mesh.material.emissiveIntensity = 0.5;
        }
      });
    }
  };
  return {
    key: spec.key,
    kind: spec.kind,
    action: spec.action,
    label: spec.label,
    service: spec.service,
    object,
    applyState
  };
}
/**
 * Venue-local colliders (shell walls + prop/interactive point radii) without
 * building any meshes — the same set buildVenueScene emits, for consumers
 * (NPC navigation) that need collision data before/without a built venue.
 */
export function venueLocalColliders(blueprint) {
  const {
    width,
    depth
  } = blueprint.size;
  const entranceWidth = 3.6;
  const colliders = [];
  wallSegment(colliders, -width / 2, -depth / 2, width / 2, -depth / 2);
  wallSegment(colliders, -width / 2, -depth / 2, -width / 2, depth / 2);
  wallSegment(colliders, width / 2, -depth / 2, width / 2, depth / 2);
  wallSegment(colliders, -width / 2, depth / 2, -entranceWidth / 2, depth / 2);
  wallSegment(colliders, entranceWidth / 2, depth / 2, width / 2, depth / 2);
  for (const entry of blueprint.props) {
    var _ASSET_COLLISION_RADI;
    const radius = (_ASSET_COLLISION_RADI = ASSET_COLLISION_RADIUS[entry.assetId]) !== null && _ASSET_COLLISION_RADI !== void 0 ? _ASSET_COLLISION_RADI : 0;
    if (radius > 0) colliders.push({
      ax: entry.position.x,
      az: entry.position.z,
      bx: entry.position.x,
      bz: entry.position.z,
      r: radius
    });
  }
  for (const spec of blueprint.interactives) {
    var _ASSET_COLLISION_RADI2;
    const radius = (_ASSET_COLLISION_RADI2 = ASSET_COLLISION_RADIUS[spec.assetId]) !== null && _ASSET_COLLISION_RADI2 !== void 0 ? _ASSET_COLLISION_RADI2 : 0;
    if (radius > 0 && spec.kind !== 'door') {
      colliders.push({
        ax: spec.position.x,
        az: spec.position.z,
        bx: spec.position.x,
        bz: spec.position.z,
        r: radius
      });
    }
  }
  return colliders;
}

/** Build a complete explorable venue: shell, props, interactives and user objects. */
export function buildVenueScene(blueprint, options = {}) {
  const group = new THREE.Group();
  group.name = `venue:${blueprint.destinationId}`;
  const shell = buildShell(blueprint);
  group.add(shell.group);
  const colliders = [...shell.colliders];
  for (const entry of blueprint.props) {
    var _entry$rotationY, _entry$scale, _ASSET_COLLISION_RADI3;
    const mesh = createAssetMesh(entry.assetId);
    mesh.position.set(entry.position.x, entry.position.y, entry.position.z);
    mesh.rotation.y = (_entry$rotationY = entry.rotationY) !== null && _entry$rotationY !== void 0 ? _entry$rotationY : 0;
    mesh.scale.setScalar((_entry$scale = entry.scale) !== null && _entry$scale !== void 0 ? _entry$scale : 1);
    group.add(mesh);
    const radius = (_ASSET_COLLISION_RADI3 = ASSET_COLLISION_RADIUS[entry.assetId]) !== null && _ASSET_COLLISION_RADI3 !== void 0 ? _ASSET_COLLISION_RADI3 : 0;
    if (radius > 0) colliders.push({
      ax: entry.position.x,
      az: entry.position.z,
      bx: entry.position.x,
      bz: entry.position.z,
      r: radius
    });
  }
  const interactives = blueprint.interactives.map(spec => {
    var _ASSET_COLLISION_RADI4;
    const handle = buildInteractive(spec, blueprint);
    group.add(handle.object);
    const radius = (_ASSET_COLLISION_RADI4 = ASSET_COLLISION_RADIUS[spec.assetId]) !== null && _ASSET_COLLISION_RADI4 !== void 0 ? _ASSET_COLLISION_RADI4 : 0;
    if (radius > 0 && spec.kind !== 'door') {
      colliders.push({
        ax: spec.position.x,
        az: spec.position.z,
        bx: spec.position.x,
        bz: spec.position.z,
        r: radius
      });
    }
    return handle;
  });
  const customGroup = new THREE.Group();
  customGroup.name = 'venue-custom-objects';
  group.add(customGroup);
  const customMeshes = [];
  for (const entry of (_options$customObject = options.customObjects) !== null && _options$customObject !== void 0 ? _options$customObject : []) {
    var _options$customObject;
    const mesh = createAssetMesh(entry.assetId);
    mesh.position.set(entry.position.x, entry.position.y, entry.position.z);
    mesh.rotation.set(entry.rotation.x, entry.rotation.y, entry.rotation.z);
    mesh.scale.set(entry.scale.x, entry.scale.y, entry.scale.z);
    mesh.userData.customObjectId = entry.id;
    mesh.userData.selectable = true;
    if (entry.group) mesh.userData.groupId = entry.group;
    customGroup.add(mesh);
    customMeshes.push(mesh);
  }
  return {
    group,
    colliders,
    interactives,
    customGroup,
    customMeshes,
    dispose() {
      group.traverse(child => {
        var _mesh$geometry2;
        const mesh = child;
        if (!mesh.isMesh) return;
        (_mesh$geometry2 = mesh.geometry) === null || _mesh$geometry2 === void 0 || _mesh$geometry2.dispose();
        const materials = Array.isArray(mesh.material) ? mesh.material : [mesh.material];
        materials.forEach(entry => entry === null || entry === void 0 ? void 0 : entry.dispose());
      });
      group.clear();
    }
  };
}

/** A small preview thumbnail mesh for the destination card. */
export function createVenuePreview(blueprint) {
  var _blueprint$props$0$as, _blueprint$props$;
  const group = new THREE.Group();
  const floor = boxMesh(6, 0.1, 4, material(blueprint.palette.floor), 0, -0.05, 0);
  const back = boxMesh(6, 2.4, 0.1, material(blueprint.palette.wall), 0, 1.2, -2);
  group.add(floor, back);
  const accent = createAssetMesh((_blueprint$props$0$as = (_blueprint$props$ = blueprint.props[0]) === null || _blueprint$props$ === void 0 ? void 0 : _blueprint$props$.assetId) !== null && _blueprint$props$0$as !== void 0 ? _blueprint$props$0$as : 'sofa-modern');
  accent.position.set(0, 0, 0);
  accent.scale.setScalar(0.8);
  group.add(accent);
  return group;
}
//# sourceMappingURL=data:application/json;charset=utf-8;base64,eyJ2ZXJzaW9uIjozLCJuYW1lcyI6WyJUSFJFRSIsInByb3AiLCJhc3NldElkIiwieCIsInoiLCJyb3RhdGlvblkiLCJzY2FsZSIsInBvc2l0aW9uIiwieSIsIlZFTlVFX0JMVUVQUklOVFMiLCJkZXN0aW5hdGlvbklkIiwibmFtZSIsInN0eWxlIiwiZGVzY3JpcHRpb24iLCJzaXplIiwid2lkdGgiLCJkZXB0aCIsImhlaWdodCIsInBhbGV0dGUiLCJmbG9vciIsIndhbGwiLCJjZWlsaW5nIiwiYWNjZW50IiwibGlnaHQiLCJwcm9wcyIsIk1hdGgiLCJQSSIsImludGVyYWN0aXZlcyIsImtleSIsImtpbmQiLCJhY3Rpb24iLCJsYWJlbCIsInNwYXduIiwic2VydmljZSIsIlZFTlVFX0lOREVYIiwiTWFwIiwibWFwIiwidmVudWUiLCJEWU5BTUlDX0JMVUVQUklOVFMiLCJyZWdpc3RlckR5bmFtaWNCbHVlcHJpbnQiLCJibHVlcHJpbnQiLCJzZXQiLCJibHVlcHJpbnRGcm9tQ3JlYXRpb25TY2VuZSIsImRhdGEiLCJvYmplY3RzIiwiQXJyYXkiLCJpc0FycmF5IiwibnVtIiwidiIsImZhbGxiYWNrIiwiTnVtYmVyIiwiaXNGaW5pdGUiLCJ4cyIsIm8iLCJfbyRwb3NpdGlvbiIsInpzIiwiX28kcG9zaXRpb24yIiwibGVuZ3RoIiwibWF4IiwibWluIiwiY2VpbCIsImN4IiwiY3oiLCJjbGFtcFgiLCJjbGFtcFoiLCJfbyRwb3NpdGlvbjMiLCJfbyRwb3NpdGlvbjQiLCJfbyRyb3RhdGlvbiIsIl9vJHNjYWxlIiwiU3RyaW5nIiwiYXNzZXRfaWQiLCJyb3RhdGlvbiIsImdldFZlbnVlQmx1ZXByaW50IiwiX0RZTkFNSUNfQkxVRVBSSU5UUyRnIiwiZ2V0IiwidmVudWVTcGF3bllhdyIsImR4IiwiZHoiLCJhdGFuMiIsIlZFTlVFX0NFTExfRlJPTlRfR0FQIiwiVkVOVUVfQ0VMTF9ZIiwidmVudWVDZWxsUGxhY2VtZW50IiwiZW50cmFuY2UiLCJ2ZW51ZVNoZWxsV29ybGRDb2xsaWRlcnMiLCJwbGFjZW1lbnQiLCJoYWxmR2FwIiwic2VnbWVudHMiLCJheCIsImF6IiwiYngiLCJieiIsInIiLCJ2ZW51ZUVudHJ5WWF3IiwiZW50cnlZYXciLCJjZW50cmUiLCJ1bmRlZmluZWQiLCJUV09fUEkiLCJkZWx0YSIsInZlbnVlRGVzdGluYXRpb25JZHMiLCJtYXRlcmlhbCIsImNvbG9yIiwib3B0aW9ucyIsIk1lc2hTdGFuZGFyZE1hdGVyaWFsIiwicm91Z2huZXNzIiwibWV0YWxuZXNzIiwiYm94TWVzaCIsIm1hdCIsIm1lc2giLCJNZXNoIiwiQm94R2VvbWV0cnkiLCJjYXN0U2hhZG93IiwicmVjZWl2ZVNoYWRvdyIsImN5bGluZGVyTWVzaCIsInJhZGl1cyIsIkN5bGluZGVyR2VvbWV0cnkiLCJzcGhlcmVNZXNoIiwiZGV0YWlsIiwiU3BoZXJlR2VvbWV0cnkiLCJBU1NFVF9DT0xMSVNJT05fUkFESVVTIiwiY3JlYXRlQXNzZXRNZXNoIiwiZ3JvdXAiLCJHcm91cCIsImZhYnJpYyIsImFkZCIsImxpbmVuIiwib2FrIiwibWV0YWwiLCJzaGFkZSIsIkNvbmVHZW9tZXRyeSIsImVtaXNzaXZlIiwiZW1pc3NpdmVJbnRlbnNpdHkiLCJzaWRlIiwiRG91YmxlU2lkZSIsInJ1ZyIsIlBsYW5lR2VvbWV0cnkiLCJpIiwibGVhZiIsImZyYW1lIiwid29vZCIsInRyYW5zcGFyZW50Iiwib3BhY2l0eSIsInBpdm90IiwicGFuZWwiLCJzdG9uZSIsIm1hcmJsZSIsInJvcGUiLCJUb3J1c0dlb21ldHJ5Iiwid2F0ZXIiLCJoIiwiY29sb3JzIiwiZm9yRWFjaCIsImluZGV4IiwicGxhbnQiLCJzZXRTY2FsYXIiLCJodWxsIiwic2FpbCIsImNhbm9weSIsImJsYWNrIiwibGlkIiwiY3VydGFpbiIsImxhbnRlcm4iLCJzdGFuZCIsInRyYXZlcnNlIiwiY2hpbGQiLCJpc01lc2giLCJ3YWxsU2VnbWVudCIsImNvbGxpZGVycyIsIngxIiwiejEiLCJ4MiIsInoyIiwicHVzaCIsImJ1aWxkU2hlbGwiLCJ3YWxsTWF0IiwidGhpY2tuZXNzIiwiYmFjayIsImxlZnQiLCJyaWdodCIsImVudHJhbmNlV2lkdGgiLCJmcm9udFNpZGUiLCJmcm9udExlZnQiLCJmcm9udFJpZ2h0IiwibGludGVsIiwidHJpbSIsInRyYW5zbGF0ZVkiLCJidWlsZFZlbnVlU2hlbGxQcmV2aWV3IiwiZGlzcG9zZSIsIl9tZXNoJGdlb21ldHJ5IiwiZ2VvbWV0cnkiLCJtYXRlcmlhbHMiLCJlbnRyeSIsImNsZWFyIiwiYnVpbGRJbnRlcmFjdGl2ZSIsInNwZWMiLCJvYmplY3QiLCJ1c2VyRGF0YSIsImludGVyYWN0aXZlS2V5IiwiaW50ZXJhY3RpdmVLaW5kIiwiaW50ZXJhY3RpdmVBY3Rpb24iLCJpbnRlcmFjdGl2ZUxhYmVsIiwiaW50ZXJhY3RpdmVTZXJ2aWNlIiwiUG9pbnRMaWdodCIsImFwcGx5U3RhdGUiLCJzdGF0ZSIsImdldE9iamVjdEJ5TmFtZSIsIm9wZW4iLCJsb2NrZWQiLCJvZmZzZXRIU0wiLCJvbiIsImludGVuc2l0eSIsIm9jY3VwaWVkIiwiQm9vbGVhbiIsIl9zdGF0ZSRwcmVzZXQiLCJwcmVzZXQiLCJ0aW50IiwiZGF5IiwiZXZlbmluZyIsIm5pZ2h0IiwicmFpbiIsIl90aW50JHByZXNldCIsIkNvbG9yIiwidmVudWVMb2NhbENvbGxpZGVycyIsIl9BU1NFVF9DT0xMSVNJT05fUkFESSIsIl9BU1NFVF9DT0xMSVNJT05fUkFESTIiLCJidWlsZFZlbnVlU2NlbmUiLCJzaGVsbCIsIl9lbnRyeSRyb3RhdGlvblkiLCJfZW50cnkkc2NhbGUiLCJfQVNTRVRfQ09MTElTSU9OX1JBREkzIiwiX0FTU0VUX0NPTExJU0lPTl9SQURJNCIsImhhbmRsZSIsImN1c3RvbUdyb3VwIiwiY3VzdG9tTWVzaGVzIiwiX29wdGlvbnMkY3VzdG9tT2JqZWN0IiwiY3VzdG9tT2JqZWN0cyIsImN1c3RvbU9iamVjdElkIiwiaWQiLCJzZWxlY3RhYmxlIiwiZ3JvdXBJZCIsIl9tZXNoJGdlb21ldHJ5MiIsImNyZWF0ZVZlbnVlUHJldmlldyIsIl9ibHVlcHJpbnQkcHJvcHMkMCRhcyIsIl9ibHVlcHJpbnQkcHJvcHMkIl0sInNvdXJjZXMiOlsidmVudWVzM2QudHMiXSwic291cmNlc0NvbnRlbnQiOlsiLyoqXG4gKiBPUlZZTkUgM0QgdmVudWVzLlxuICpcbiAqIEV2ZXJ5IGNhdGFsb2d1ZSBkZXN0aW5hdGlvbiBoYXMgYSByZWFsLCBleHBsb3JhYmxlIGludGVyaW9yIGJ1aWx0IGZyb21cbiAqIHByb2NlZHVyYWwgZ2VvbWV0cnk6IHJlc2lkZW5jZXMsIHNob3BzLCBnYXJkZW5zLCBiZWFjaGVzLCBhIHRlY2hub2xvZ3kgbGFiLFxuICogYSBneW0sIGdhbGxlcmllcywgYSB0aGVhdHJlIGFuZCBhIGNvbmNlcnQgaGFsbC4gRWFjaCBibHVlcHJpbnQgaGFzIGl0cyBvd25cbiAqIHBhbGV0dGUsIGxheW91dCwgcHJvcHMgYW5kIGludGVyYWN0aXZlcyByYXRoZXIgdGhhbiByZXVzaW5nIG9uZSBnZW5lcmljXG4gKiByb29tLiBUaGUgc2FtZSBtb2R1bGUgcHJvdmlkZXMgdGhlIHNoYXJlZCBhc3NldCBmYWN0b3J5IHVzZWQgYnkgdGhlIFdvcmxkXG4gKiBDcmVhdGlvbiBTdHVkaW8sIHNvIGEgc2F2ZWQgZWRpdG9yIG9iamVjdCByZW5kZXJzIGlkZW50aWNhbGx5IGR1cmluZyBub3JtYWxcbiAqIHZlbnVlIGV4cGxvcmF0aW9uLlxuICpcbiAqIEV2ZXJ5dGhpbmcgaGVyZSBpcyBsb2NhbCBnZW9tZXRyeS9tYXRlcmlhbHMgLSBubyBleHRlcm5hbCBhc3NldCBkb3dubG9hZHMuXG4gKi9cblxuaW1wb3J0ICogYXMgVEhSRUUgZnJvbSAndGhyZWUnXG5pbXBvcnQgdHlwZSB7IFdhbGxDb2xsaWRlciB9IGZyb20gJy4vY29sbGlzaW9uJ1xuaW1wb3J0IHR5cGUgeyBWZWMzIH0gZnJvbSAnLi9lZGl0b3InXG5pbXBvcnQgdHlwZSB7IFdvcmxkU2VydmljZUlkIH0gZnJvbSAnLi93b3JsZFNlcnZpY2VzJ1xuXG5leHBvcnQgdHlwZSBWZW51ZVN0eWxlID0gJ2dhbGxlcnknIHwgJ2xvdW5nZScgfCAnYXRlbGllcidcblxuZXhwb3J0IGludGVyZmFjZSBWZW51ZVByb3Age1xuICBhc3NldElkOiBzdHJpbmdcbiAgcG9zaXRpb246IFZlYzNcbiAgcm90YXRpb25ZPzogbnVtYmVyXG4gIHNjYWxlPzogbnVtYmVyXG59XG5cbmV4cG9ydCBpbnRlcmZhY2UgVmVudWVJbnRlcmFjdGl2ZVNwZWMge1xuICBrZXk6IHN0cmluZ1xuICBraW5kOiAnZG9vcicgfCAnc3RyZWV0bGlnaHQnIHwgJ2JlbmNoJyB8ICdpbmZvX2Rpc3BsYXknIHwgJ2Z1cm5pdHVyZScgfCAnZW52aXJvbm1lbnRhbF9jb250cm9sJyB8ICdzZXJ2aWNlJ1xuICBhY3Rpb246IHN0cmluZ1xuICBsYWJlbDogc3RyaW5nXG4gIHBvc2l0aW9uOiBWZWMzXG4gIGFzc2V0SWQ6IHN0cmluZ1xuICBzZXJ2aWNlPzogV29ybGRTZXJ2aWNlSWRcbn1cblxuZXhwb3J0IGludGVyZmFjZSBWZW51ZUJsdWVwcmludCB7XG4gIGRlc3RpbmF0aW9uSWQ6IHN0cmluZ1xuICBuYW1lOiBzdHJpbmdcbiAgc3R5bGU6IFZlbnVlU3R5bGVcbiAgZGVzY3JpcHRpb246IHN0cmluZ1xuICBzaXplOiB7IHdpZHRoOiBudW1iZXI7IGRlcHRoOiBudW1iZXI7IGhlaWdodDogbnVtYmVyIH1cbiAgcGFsZXR0ZTogeyBmbG9vcjogbnVtYmVyOyB3YWxsOiBudW1iZXI7IGNlaWxpbmc6IG51bWJlcjsgYWNjZW50OiBudW1iZXI7IGxpZ2h0OiBudW1iZXIgfVxuICBwcm9wczogVmVudWVQcm9wW11cbiAgaW50ZXJhY3RpdmVzOiBWZW51ZUludGVyYWN0aXZlU3BlY1tdXG4gIHNwYXduOiBWZWMzXG59XG5cbmV4cG9ydCBpbnRlcmZhY2UgQ3VzdG9tVmVudWVPYmplY3Qge1xuICBpZDogc3RyaW5nXG4gIGFzc2V0SWQ6IHN0cmluZ1xuICBwb3NpdGlvbjogVmVjM1xuICByb3RhdGlvbjogVmVjM1xuICBzY2FsZTogVmVjM1xuICBncm91cD86IHN0cmluZyB8IG51bGxcbiAgbGFiZWw/OiBzdHJpbmdcbn1cblxuY29uc3QgcHJvcCA9IChhc3NldElkOiBzdHJpbmcsIHg6IG51bWJlciwgejogbnVtYmVyLCByb3RhdGlvblkgPSAwLCBzY2FsZSA9IDEpOiBWZW51ZVByb3AgPT4gKHtcbiAgYXNzZXRJZCwgcG9zaXRpb246IHsgeCwgeTogMCwgeiB9LCByb3RhdGlvblksIHNjYWxlLFxufSlcblxuZXhwb3J0IGNvbnN0IFZFTlVFX0JMVUVQUklOVFM6IHJlYWRvbmx5IFZlbnVlQmx1ZXByaW50W10gPSBbXG4gIHtcbiAgICBkZXN0aW5hdGlvbklkOiAnb3J2eW5lLW11c2V1bScsXG4gICAgbmFtZTogJ09SVllORSBNdXNldW0nLFxuICAgIHN0eWxlOiAnZ2FsbGVyeScsXG4gICAgZGVzY3JpcHRpb246ICdBIG1hcmJsZSBnYWxsZXJ5IG9mIGxpZ2h0LCBwYWludGluZ3MgYW5kIHF1aWV0IGJlbmNoZXMuIFRoZSBmaXJzdCBmdWxseSBleHBsb3JhYmxlIHZlbnVlLicsXG4gICAgc2l6ZTogeyB3aWR0aDogMTgsIGRlcHRoOiAyNCwgaGVpZ2h0OiA2IH0sXG4gICAgcGFsZXR0ZTogeyBmbG9vcjogMHhkOGQyYzYsIHdhbGw6IDB4ZTllM2Q4LCBjZWlsaW5nOiAweGYyZWVlNywgYWNjZW50OiAweGIwOGQ1NywgbGlnaHQ6IDB4ZmZmMmQ4IH0sXG4gICAgcHJvcHM6IFtcbiAgICAgIHByb3AoJ2NvbHVtbi1tYXJibGUnLCAtNiwgLTgpLCBwcm9wKCdjb2x1bW4tbWFyYmxlJywgNiwgLTgpLFxuICAgICAgcHJvcCgnY29sdW1uLW1hcmJsZScsIC02LCAtMSksIHByb3AoJ2NvbHVtbi1tYXJibGUnLCA2LCAtMSksXG4gICAgICBwcm9wKCdjb2x1bW4tbWFyYmxlJywgLTYsIDYpLCBwcm9wKCdjb2x1bW4tbWFyYmxlJywgNiwgNiksXG4gICAgICBwcm9wKCd3YWxsLWFydC1mcmFtZScsIC01LjUsIC0xMS41LCBNYXRoLlBJIC8gMiksIHByb3AoJ3dhbGwtYXJ0LWZyYW1lJywgMCwgLTExLjUsIE1hdGguUEkgLyAyKSxcbiAgICAgIHByb3AoJ3dhbGwtYXJ0LWZyYW1lJywgNS41LCAtMTEuNSwgTWF0aC5QSSAvIDIpLFxuICAgICAgcHJvcCgnd2FsbC1hcnQtZnJhbWUnLCAtMTEuNSwgLTQsIDApLCBwcm9wKCd3YWxsLWFydC1mcmFtZScsIC0xMS41LCAyLCAwKSxcbiAgICAgIHByb3AoJ3dhbGwtYXJ0LWZyYW1lJywgMTEuNSwgLTQsIE1hdGguUEkpLCBwcm9wKCd3YWxsLWFydC1mcmFtZScsIDExLjUsIDIsIE1hdGguUEkpLFxuICAgICAgcHJvcCgncGVkZXN0YWwtbWFyYmxlJywgLTMsIC01KSwgcHJvcCgnc2N1bHB0dXJlLW9yYicsIC0zLCAtNSksXG4gICAgICBwcm9wKCdwZWRlc3RhbC1tYXJibGUnLCAzLCAtNSksIHByb3AoJ3NjdWxwdHVyZS1vcmInLCAzLCAtNSksXG4gICAgICBwcm9wKCdwbGFudGVyLXRhbGwnLCAtOCwgMTApLCBwcm9wKCdwbGFudGVyLXRhbGwnLCA4LCAxMCksXG4gICAgICBwcm9wKCdwbGFudGVyLXRhbGwnLCAtOCwgLTExKSwgcHJvcCgncGxhbnRlci10YWxsJywgOCwgLTExKSxcbiAgICAgIHByb3AoJ3JlY2VwdGlvbi1kZXNrJywgNi41LCAxMCwgTWF0aC5QSSksXG4gICAgICBwcm9wKCd2ZWx2ZXQtcm9wZScsIC0yLjUsIC01KSwgcHJvcCgndmVsdmV0LXJvcGUnLCAyLjUsIC01KSxcbiAgICAgIHByb3AoJ3J1Zy13b29sJywgMCwgMSwgMCwgMi4yKSxcbiAgICAgIHByb3AoJ2JlbmNoLXBhcmsnLCAtMy41LCAyLCBNYXRoLlBJIC8gMiksIHByb3AoJ2JlbmNoLXBhcmsnLCAzLjUsIDIsIC1NYXRoLlBJIC8gMiksXG4gICAgICBwcm9wKCdsYW1wLXBlbmRhbnQnLCAwLCAtNSksIHByb3AoJ2xhbXAtcGVuZGFudCcsIDAsIDQpLFxuICAgIF0sXG4gICAgaW50ZXJhY3RpdmVzOiBbXG4gICAgICB7IGtleTogJ211c2V1bTplbnRyYW5jZS1kb29yJywga2luZDogJ2Rvb3InLCBhY3Rpb246ICdvcGVuJywgbGFiZWw6ICdFbnRyYW5jZSBkb29ycycsIHBvc2l0aW9uOiB7IHg6IDAsIHk6IDAsIHo6IDExLjcgfSwgYXNzZXRJZDogJ2Rvb3Itb2FrJyB9LFxuICAgICAgeyBrZXk6ICdtdXNldW06Y29sbGVjdGlvbi1wbGFxdWUnLCBraW5kOiAnaW5mb19kaXNwbGF5JywgYWN0aW9uOiAncmVhZCcsIGxhYmVsOiAnQ29sbGVjdGlvbiBwbGFxdWUnLCBwb3NpdGlvbjogeyB4OiAtNiwgeTogMCwgejogOSB9LCBhc3NldElkOiAna2lvc2stZGlzcGxheScgfSxcbiAgICAgIHsga2V5OiAnbXVzZXVtOnJlc3QtYmVuY2gnLCBraW5kOiAnYmVuY2gnLCBhY3Rpb246ICdzaXQnLCBsYWJlbDogJ0dhbGxlcnkgYmVuY2gnLCBwb3NpdGlvbjogeyB4OiAwLCB5OiAwLCB6OiA3IH0sIGFzc2V0SWQ6ICdiZW5jaC1wYXJrJyB9LFxuICAgICAgeyBrZXk6ICdtdXNldW06Z2FsbGVyeS1saWdodCcsIGtpbmQ6ICdzdHJlZXRsaWdodCcsIGFjdGlvbjogJ3RvZ2dsZScsIGxhYmVsOiAnR2FsbGVyeSBsYW1wJywgcG9zaXRpb246IHsgeDogLTgsIHk6IDAsIHo6IDQgfSwgYXNzZXRJZDogJ2xhbXAtZmxvb3InIH0sXG4gICAgXSxcbiAgICBzcGF3bjogeyB4OiAwLCB5OiAxLjYsIHo6IDguNSB9LFxuICB9LFxuICB7XG4gICAgZGVzdGluYXRpb25JZDogJ3dlbGxuZXNzLWNlbnRyZScsXG4gICAgbmFtZTogJ1dlbGxuZXNzIENlbnRyZScsXG4gICAgc3R5bGU6ICdsb3VuZ2UnLFxuICAgIGRlc2NyaXB0aW9uOiAnVGhlcm1hbCBwb29sLCB0ZWEgbG91bmdlIGFuZCBhIHF1aWV0IHJvb20gaW4gd2FybSBzdG9uZS4gQSBzb2NpYWwgbG91bmdlIHRvIHNsb3cgZG93biBpbi4nLFxuICAgIHNpemU6IHsgd2lkdGg6IDE2LCBkZXB0aDogMjAsIGhlaWdodDogNSB9LFxuICAgIHBhbGV0dGU6IHsgZmxvb3I6IDB4YThhMjlhLCB3YWxsOiAweGQ4ZDRjYSwgY2VpbGluZzogMHhkZWRiZDMsIGFjY2VudDogMHg1ZjhmODYsIGxpZ2h0OiAweGZmZTljZiB9LFxuICAgIHByb3BzOiBbXG4gICAgICBwcm9wKCdwb29sLXdhdGVyJywgMCwgLTQsIDAsIDEpLFxuICAgICAgcHJvcCgnbG91bmdlcicsIC00LjUsIC0xLCBNYXRoLlBJIC8gMiksIHByb3AoJ2xvdW5nZXInLCAtMywgLTEsIE1hdGguUEkgLyAyKSwgcHJvcCgnbG91bmdlcicsIDMsIC0xLCAtTWF0aC5QSSAvIDIpLFxuICAgICAgcHJvcCgncGxhbnQtcGFsbScsIC02LjUsIDcpLCBwcm9wKCdwbGFudC1wYWxtJywgNi41LCA3KSwgcHJvcCgncGxhbnQtZmVybicsIC02LjUsIC03KSwgcHJvcCgncGxhbnQtZmVybicsIDYuNSwgLTcpLFxuICAgICAgcHJvcCgnY291bnRlci1tYXJibGUnLCA0LjUsIDcuNSwgTWF0aC5QSSAvIDIpLFxuICAgICAgcHJvcCgnY2FuZGxlLWNsdXN0ZXInLCAtNS41LCAzKSwgcHJvcCgnY2FuZGxlLWNsdXN0ZXInLCA1LjUsIDMpLFxuICAgICAgcHJvcCgncnVnLXdvb2wnLCAwLCA0LCAwLCAxLjgpLFxuICAgICAgcHJvcCgnYXJtY2hhaXItbGluZW4nLCAtMi41LCA0LjUsIE1hdGguUEkpLCBwcm9wKCdhcm1jaGFpci1saW5lbicsIDIuNSwgNC41LCBNYXRoLlBJKSxcbiAgICAgIHByb3AoJ2xhbXAtcGVuZGFudCcsIDAsIDQpLCBwcm9wKCdsYW1wLXBlbmRhbnQnLCAwLCAtNCksXG4gICAgICBwcm9wKCdzY3JlZW4tZGlzcGxheScsIDAsIDkuNCwgTWF0aC5QSSksXG4gICAgXSxcbiAgICBpbnRlcmFjdGl2ZXM6IFtcbiAgICAgIHsga2V5OiAnd2VsbG5lc3M6ZW50cmFuY2UtZG9vcicsIGtpbmQ6ICdkb29yJywgYWN0aW9uOiAnb3BlbicsIGxhYmVsOiAnRW50cmFuY2UgZG9vcnMnLCBwb3NpdGlvbjogeyB4OiAwLCB5OiAwLCB6OiA5LjcgfSwgYXNzZXRJZDogJ2Rvb3Itb2FrJyB9LFxuICAgICAgeyBrZXk6ICd3ZWxsbmVzczp0ZWEtY291bnRlcicsIGtpbmQ6ICdpbmZvX2Rpc3BsYXknLCBhY3Rpb246ICdyZWFkJywgbGFiZWw6ICdUZWEgbWVudScsIHBvc2l0aW9uOiB7IHg6IDUuNSwgeTogMCwgejogNiB9LCBhc3NldElkOiAna2lvc2stZGlzcGxheScgfSxcbiAgICAgIHsga2V5OiAnd2VsbG5lc3M6cG9vbC1iZW5jaCcsIGtpbmQ6ICdiZW5jaCcsIGFjdGlvbjogJ3NpdCcsIGxhYmVsOiAnUG9vbHNpZGUgYmVuY2gnLCBwb3NpdGlvbjogeyB4OiAwLCB5OiAwLCB6OiAwLjUgfSwgYXNzZXRJZDogJ2JlbmNoLXBhcmsnIH0sXG4gICAgICB7IGtleTogJ3dlbGxuZXNzOmNsaW1hdGUtY29udHJvbCcsIGtpbmQ6ICdlbnZpcm9ubWVudGFsX2NvbnRyb2wnLCBhY3Rpb246ICdjeWNsZScsIGxhYmVsOiAnQ2xpbWF0ZSBjb250cm9scycsIHBvc2l0aW9uOiB7IHg6IC01LCB5OiAwLCB6OiA5IH0sIGFzc2V0SWQ6ICdraW9zay1kaXNwbGF5JyB9LFxuICAgICAgeyBrZXk6ICd3ZWxsbmVzczpsdW5hLWxvdW5nZScsIGtpbmQ6ICdzZXJ2aWNlJywgYWN0aW9uOiAnZW50ZXInLCBsYWJlbDogJ0x1bmEgbG91bmdlJywgcG9zaXRpb246IHsgeDogNCwgeTogMCwgejogNiB9LCBhc3NldElkOiAncmVjZXB0aW9uLWRlc2snLCBzZXJ2aWNlOiAnbHVuYScgfSxcbiAgICBdLFxuICAgIHNwYXduOiB7IHg6IDAsIHk6IDEuNiwgejogNyB9LFxuICB9LFxuICB7XG4gICAgZGVzdGluYXRpb25JZDogJ2Z1cm5pdHVyZS1tYXJrZXQnLFxuICAgIG5hbWU6ICdGdXJuaXR1cmUgTWFya2V0IEF0ZWxpZXInLFxuICAgIHN0eWxlOiAnYXRlbGllcicsXG4gICAgZGVzY3JpcHRpb246ICdBIHRpbWJlciB3b3Jrc2hvcCBhbmQgc2hvd3Jvb20gd2hlcmUgZnVybml0dXJlIGNhbiBiZSB0cmllZCwgY29tcGFyZWQgYW5kIGNvbGxlY3RlZC4nLFxuICAgIHNpemU6IHsgd2lkdGg6IDIwLCBkZXB0aDogMjIsIGhlaWdodDogNS41IH0sXG4gICAgcGFsZXR0ZTogeyBmbG9vcjogMHg4YTZiNGQsIHdhbGw6IDB4Y2ZjM2IyLCBjZWlsaW5nOiAweGI5YWM5YSwgYWNjZW50OiAweDljNmIzZiwgbGlnaHQ6IDB4ZmZlM2I4IH0sXG4gICAgcHJvcHM6IFtcbiAgICAgIHByb3AoJ3dvcmtiZW5jaC1hdGVsaWVyJywgLTUsIC02KSwgcHJvcCgnd29ya2JlbmNoLWF0ZWxpZXInLCA1LCAtNiksXG4gICAgICBwcm9wKCdzaGVsZi1ib29rcycsIC05LjIsIC0yLCBNYXRoLlBJIC8gMiksIHByb3AoJ3NoZWxmLWJvb2tzJywgOS4yLCAtMiwgLU1hdGguUEkgLyAyKSxcbiAgICAgIHByb3AoJ3NvZmEtbW9kZXJuJywgLTQsIDMsIE1hdGguUEkpLCBwcm9wKCdzb2ZhLW1vZGVybicsIDQsIDMsIE1hdGguUEkpLFxuICAgICAgcHJvcCgnZGluaW5nLXRhYmxlLW9haycsIDAsIC0xKSwgcHJvcCgnc3Rvb2wtcm91bmQnLCAwLCAtMyksIHByb3AoJ3N0b29sLXJvdW5kJywgLTEuNCwgLTEpLCBwcm9wKCdzdG9vbC1yb3VuZCcsIDEuNCwgLTEpLFxuICAgICAgcHJvcCgnZmFicmljLXJvbGwnLCAtOC41LCA2KSwgcHJvcCgnZmFicmljLXJvbGwnLCAtNywgNi40KSwgcHJvcCgnZmFicmljLXJvbGwnLCAtNS41LCA2KSxcbiAgICAgIHByb3AoJ2xhbXAtcGVuZGFudCcsIC00LCAzKSwgcHJvcCgnbGFtcC1wZW5kYW50JywgNCwgMyksIHByb3AoJ2xhbXAtcGVuZGFudCcsIDAsIC0xKSxcbiAgICAgIHByb3AoJ3BsYW50LWZlcm4nLCAtOSwgOSksIHByb3AoJ3BsYW50LWZlcm4nLCA5LCA5KSxcbiAgICAgIHByb3AoJ2JlZC1wbGF0Zm9ybScsIDYuNSwgNy41LCAtTWF0aC5QSSAvIDIpLFxuICAgIF0sXG4gICAgaW50ZXJhY3RpdmVzOiBbXG4gICAgICB7IGtleTogJ2F0ZWxpZXI6ZW50cmFuY2UtZG9vcicsIGtpbmQ6ICdkb29yJywgYWN0aW9uOiAnb3BlbicsIGxhYmVsOiAnV29ya3Nob3AgZG9vcnMnLCBwb3NpdGlvbjogeyB4OiAwLCB5OiAwLCB6OiAxMC43IH0sIGFzc2V0SWQ6ICdkb29yLW9haycgfSxcbiAgICAgIHsga2V5OiAnYXRlbGllcjpwcmljZS1ib29rJywga2luZDogJ2luZm9fZGlzcGxheScsIGFjdGlvbjogJ3JlYWQnLCBsYWJlbDogJ0NvbGxlY3Rpb24gY2F0YWxvZ3VlJywgcG9zaXRpb246IHsgeDogOCwgeTogMCwgejogOCB9LCBhc3NldElkOiAna2lvc2stZGlzcGxheScgfSxcbiAgICAgIHsga2V5OiAnYXRlbGllcjp0cnktY2hhaXInLCBraW5kOiAnZnVybml0dXJlJywgYWN0aW9uOiAnc2l0JywgbGFiZWw6ICdUcnkgdGhlIGFybWNoYWlyJywgcG9zaXRpb246IHsgeDogMCwgeTogMCwgejogNS41IH0sIGFzc2V0SWQ6ICdhcm1jaGFpci1saW5lbicgfSxcbiAgICAgIHsga2V5OiAnYXRlbGllcjpzaG93cm9vbS1saWdodCcsIGtpbmQ6ICdzdHJlZXRsaWdodCcsIGFjdGlvbjogJ3RvZ2dsZScsIGxhYmVsOiAnU2hvd3Jvb20gbGlnaHQnLCBwb3NpdGlvbjogeyB4OiAtOCwgeTogMCwgejogOCB9LCBhc3NldElkOiAnbGFtcC1mbG9vcicgfSxcbiAgICBdLFxuICAgIHNwYXduOiB7IHg6IDAsIHk6IDEuNiwgejogOC41IH0sXG4gIH0sXG4gIHtcbiAgICBkZXN0aW5hdGlvbklkOiAnbHV4dXJ5LXNob3BwaW5nLWF2ZW51ZScsXG4gICAgbmFtZTogJ0x1eHVyeSBTaG9wcGluZyBBdmVudWUnLFxuICAgIHN0eWxlOiAnZ2FsbGVyeScsXG4gICAgZGVzY3JpcHRpb246ICdBIGJyYXNzLWFuZC1tYXJibGUgYm91dGlxdWUgcHJvbWVuYWRlIHdpdGggd2luZG93IGRpc3BsYXlzLCBhIGxvdW5nZSBhbmQgYSBwZXJzb25hbCBzaG9wcGluZyBjb3VudGVyLicsXG4gICAgc2l6ZTogeyB3aWR0aDogMjAsIGRlcHRoOiAyNiwgaGVpZ2h0OiA1LjUgfSxcbiAgICBwYWxldHRlOiB7IGZsb29yOiAweGNmYzZiOCwgd2FsbDogMHhlNmRmZDQsIGNlaWxpbmc6IDB4ZjBlYmUyLCBhY2NlbnQ6IDB4YjA4ZDU3LCBsaWdodDogMHhmZmYwZDAgfSxcbiAgICBwcm9wczogW1xuICAgICAgcHJvcCgnY29sdW1uLW1hcmJsZScsIC03LCAtOCksIHByb3AoJ2NvbHVtbi1tYXJibGUnLCA3LCAtOCksIHByb3AoJ2NvbHVtbi1tYXJibGUnLCAtNywgMCksIHByb3AoJ2NvbHVtbi1tYXJibGUnLCA3LCAwKSxcbiAgICAgIHByb3AoJ2Rpc3BsYXktdml0cmluZScsIC04LCAtNCksIHByb3AoJ2Rpc3BsYXktdml0cmluZScsIDgsIC00KSwgcHJvcCgnZGlzcGxheS12aXRyaW5lJywgLTgsIDQpLCBwcm9wKCdkaXNwbGF5LXZpdHJpbmUnLCA4LCA0KSxcbiAgICAgIHByb3AoJ3dhbGwtYXJ0LWZyYW1lJywgLTExLjQsIC02LCAwKSwgcHJvcCgnd2FsbC1hcnQtZnJhbWUnLCAtMTEuNCwgLTIsIDApLCBwcm9wKCd3YWxsLWFydC1mcmFtZScsIDExLjQsIC02LCBNYXRoLlBJKSxcbiAgICAgIHByb3AoJ2NvdW50ZXItbWFyYmxlJywgNSwgOSwgTWF0aC5QSSAvIDIpLCBwcm9wKCdzb2ZhLW1vZGVybicsIC00LCA4LCBNYXRoLlBJKSwgcHJvcCgnYXJtY2hhaXItbGluZW4nLCAwLCA4LjUsIE1hdGguUEkpLFxuICAgICAgcHJvcCgncnVnLXdvb2wnLCAwLCA4LCAwLCAxLjYpLCBwcm9wKCdwbGFudC1wYWxtJywgLTgsIDExKSwgcHJvcCgncGxhbnQtcGFsbScsIDgsIDExKSxcbiAgICAgIHByb3AoJ2xhbXAtcGVuZGFudCcsIC00LCAtNCksIHByb3AoJ2xhbXAtcGVuZGFudCcsIDQsIC00KSwgcHJvcCgnbGFtcC1wZW5kYW50JywgMCwgOCksXG4gICAgICBwcm9wKCdmb3VudGFpbi1zdG9uZScsIDAsIC05LCAwLCAwLjgpLFxuICAgIF0sXG4gICAgaW50ZXJhY3RpdmVzOiBbXG4gICAgICB7IGtleTogJ2F2ZW51ZTplbnRyYW5jZS1kb29yJywga2luZDogJ2Rvb3InLCBhY3Rpb246ICdvcGVuJywgbGFiZWw6ICdCb3V0aXF1ZSBkb29ycycsIHBvc2l0aW9uOiB7IHg6IDAsIHk6IDAsIHo6IDEyLjcgfSwgYXNzZXRJZDogJ2Rvb3Itb2FrJyB9LFxuICAgICAgeyBrZXk6ICdhdmVudWU6bG9va2Jvb2snLCBraW5kOiAnaW5mb19kaXNwbGF5JywgYWN0aW9uOiAncmVhZCcsIGxhYmVsOiAnU2Vhc29uYWwgbG9va2Jvb2snLCBwb3NpdGlvbjogeyB4OiAtNSwgeTogMCwgejogMTAgfSwgYXNzZXRJZDogJ2tpb3NrLWRpc3BsYXknIH0sXG4gICAgICB7IGtleTogJ2F2ZW51ZTpsb3VuZ2UtYmVuY2gnLCBraW5kOiAnYmVuY2gnLCBhY3Rpb246ICdzaXQnLCBsYWJlbDogJ0xvdW5nZSBzZWF0JywgcG9zaXRpb246IHsgeDogMiwgeTogMCwgejogOCB9LCBhc3NldElkOiAnYmVuY2gtcGFyaycgfSxcbiAgICAgIHsga2V5OiAnYXZlbnVlOndpbmRvdy1saWdodCcsIGtpbmQ6ICdzdHJlZXRsaWdodCcsIGFjdGlvbjogJ3RvZ2dsZScsIGxhYmVsOiAnV2luZG93IGxpZ2h0aW5nJywgcG9zaXRpb246IHsgeDogOCwgeTogMCwgejogOCB9LCBhc3NldElkOiAnbGFtcC1mbG9vcicgfSxcbiAgICAgIHsga2V5OiAnYXZlbnVlOnd5YS13YXJkcm9iZScsIGtpbmQ6ICdzZXJ2aWNlJywgYWN0aW9uOiAnZW50ZXInLCBsYWJlbDogJ1dZQSB3YXJkcm9iZScsIHBvc2l0aW9uOiB7IHg6IC03LCB5OiAwLCB6OiA2IH0sIGFzc2V0SWQ6ICdkaXNwbGF5LXZpdHJpbmUnLCBzZXJ2aWNlOiAnd3lhJyB9LFxuICAgICAgeyBrZXk6ICdhdmVudWU6dHJ5b24tZml0dGluZycsIGtpbmQ6ICdzZXJ2aWNlJywgYWN0aW9uOiAnZW50ZXInLCBsYWJlbDogJ1RyeU9uIGZpdHRpbmcgcm9vbScsIHBvc2l0aW9uOiB7IHg6IDcsIHk6IDAsIHo6IDYgfSwgYXNzZXRJZDogJ2Rpc3BsYXktdml0cmluZScsIHNlcnZpY2U6ICd0cnlvbicgfSxcbiAgICBdLFxuICAgIHNwYXduOiB7IHg6IDAsIHk6IDEuNiwgejogMTAuNSB9LFxuICB9LFxuICB7XG4gICAgZGVzdGluYXRpb25JZDogJ2pld2VsbGVyeS1kaXN0cmljdCcsXG4gICAgbmFtZTogJ0pld2VsbGVyeSBEaXN0cmljdCcsXG4gICAgc3R5bGU6ICdnYWxsZXJ5JyxcbiAgICBkZXNjcmlwdGlvbjogJ1ZpdHJpbmVzIG9mIGxpZ2h0IGFuZCB2ZWx2ZXQsIGEgZ2VtIGNvdW50ZXIgYW5kIHRoZSBWRUxBUklTIGV4aGliaXRpb24gd2FsbC4nLFxuICAgIHNpemU6IHsgd2lkdGg6IDE2LCBkZXB0aDogMjAsIGhlaWdodDogNSB9LFxuICAgIHBhbGV0dGU6IHsgZmxvb3I6IDB4NGE0MDM4LCB3YWxsOiAweDZiNWE0YSwgY2VpbGluZzogMHgzYzMzMmIsIGFjY2VudDogMHhkOGI5OGEsIGxpZ2h0OiAweGZmZTZiOCB9LFxuICAgIHByb3BzOiBbXG4gICAgICBwcm9wKCdkaXNwbGF5LXZpdHJpbmUnLCAtNSwgLTYpLCBwcm9wKCdkaXNwbGF5LXZpdHJpbmUnLCAwLCAtNiksIHByb3AoJ2Rpc3BsYXktdml0cmluZScsIDUsIC02KSxcbiAgICAgIHByb3AoJ3BlZGVzdGFsLW1hcmJsZScsIC00LCAwKSwgcHJvcCgnc2N1bHB0dXJlLW9yYicsIC00LCAwKSwgcHJvcCgncGVkZXN0YWwtbWFyYmxlJywgNCwgMCksIHByb3AoJ3NjdWxwdHVyZS1vcmInLCA0LCAwKSxcbiAgICAgIHByb3AoJ3ZlbHZldC1yb3BlJywgLTYsIC0zKSwgcHJvcCgndmVsdmV0LXJvcGUnLCA2LCAtMyksXG4gICAgICBwcm9wKCdjb3VudGVyLW1hcmJsZScsIDAsIDcsIDApLCBwcm9wKCd3YWxsLWFydC1mcmFtZScsIC04LjQsIC0yLCAwKSwgcHJvcCgnd2FsbC1hcnQtZnJhbWUnLCA4LjQsIC0yLCBNYXRoLlBJKSxcbiAgICAgIHByb3AoJ2FybWNoYWlyLWxpbmVuJywgLTUsIDcsIE1hdGguUEkgLyAyKSwgcHJvcCgnYXJtY2hhaXItbGluZW4nLCA1LCA3LCAtTWF0aC5QSSAvIDIpLFxuICAgICAgcHJvcCgnbGFtcC1wZW5kYW50JywgMCwgLTYpLCBwcm9wKCdsYW1wLXBlbmRhbnQnLCAwLCAzKSwgcHJvcCgncGxhbnQtZmVybicsIC03LCA4KSwgcHJvcCgncGxhbnQtZmVybicsIDcsIDgpLFxuICAgIF0sXG4gICAgaW50ZXJhY3RpdmVzOiBbXG4gICAgICB7IGtleTogJ2pld2VsbGVyeTplbnRyYW5jZS1kb29yJywga2luZDogJ2Rvb3InLCBhY3Rpb246ICdvcGVuJywgbGFiZWw6ICdBdGVsaWVyIGRvb3JzJywgcG9zaXRpb246IHsgeDogMCwgeTogMCwgejogOS43IH0sIGFzc2V0SWQ6ICdkb29yLW9haycgfSxcbiAgICAgIHsga2V5OiAnamV3ZWxsZXJ5OmdlbS1jb3VudGVyJywga2luZDogJ2luZm9fZGlzcGxheScsIGFjdGlvbjogJ3JlYWQnLCBsYWJlbDogJ0dlbSBjb3VudGVyJywgcG9zaXRpb246IHsgeDogMCwgeTogMCwgejogNiB9LCBhc3NldElkOiAna2lvc2stZGlzcGxheScgfSxcbiAgICAgIHsga2V5OiAnamV3ZWxsZXJ5OmNvbnN1bHQtY2hhaXInLCBraW5kOiAnZnVybml0dXJlJywgYWN0aW9uOiAnc2l0JywgbGFiZWw6ICdDb25zdWx0YXRpb24gY2hhaXInLCBwb3NpdGlvbjogeyB4OiAwLCB5OiAwLCB6OiAzIH0sIGFzc2V0SWQ6ICdhcm1jaGFpci1saW5lbicgfSxcbiAgICAgIHsga2V5OiAnamV3ZWxsZXJ5OnZpdHJpbmUtbGlnaHQnLCBraW5kOiAnc3RyZWV0bGlnaHQnLCBhY3Rpb246ICd0b2dnbGUnLCBsYWJlbDogJ1ZpdHJpbmUgbGlnaHRpbmcnLCBwb3NpdGlvbjogeyB4OiAtNiwgeTogMCwgejogMiB9LCBhc3NldElkOiAnbGFtcC1mbG9vcicgfSxcbiAgICAgIHsga2V5OiAnamV3ZWxsZXJ5OnZlbGFyaXMtYXRlbGllcicsIGtpbmQ6ICdzZXJ2aWNlJywgYWN0aW9uOiAnZW50ZXInLCBsYWJlbDogJ1ZFTEFSSVMgYXRlbGllcicsIHBvc2l0aW9uOiB7IHg6IDYsIHk6IDAsIHo6IDQgfSwgYXNzZXRJZDogJ2Rpc3BsYXktdml0cmluZScsIHNlcnZpY2U6ICd2ZWxhcmlzJyB9LFxuICAgIF0sXG4gICAgc3Bhd246IHsgeDogMCwgeTogMS42LCB6OiA5IH0sXG4gIH0sXG4gIHtcbiAgICBkZXN0aW5hdGlvbklkOiAnbGlicmFyaWVzLWJvb2tzdG9yZXMnLFxuICAgIG5hbWU6ICdMaWJyYXJpZXMgJiBCb29rc3RvcmVzJyxcbiAgICBzdHlsZTogJ2xvdW5nZScsXG4gICAgZGVzY3JpcHRpb246ICdBIHdhcm0gcmVhZGluZyByb29tIG9mIHRhbGwgc2hlbHZlcywgbG9uZyB0YWJsZXMgYW5kIHF1aWV0IGNvcm5lcnMuJyxcbiAgICBzaXplOiB7IHdpZHRoOiAxOCwgZGVwdGg6IDIyLCBoZWlnaHQ6IDUuNSB9LFxuICAgIHBhbGV0dGU6IHsgZmxvb3I6IDB4NmI0ZjMyLCB3YWxsOiAweDhhNmY1MiwgY2VpbGluZzogMHg1YTQ2MzIsIGFjY2VudDogMHhkOGI5OGEsIGxpZ2h0OiAweGZmZTJiOCB9LFxuICAgIHByb3BzOiBbXG4gICAgICBwcm9wKCdzaGVsZi1ib29rcycsIC04LjQsIC04LCBNYXRoLlBJIC8gMiksIHByb3AoJ3NoZWxmLWJvb2tzJywgLTguNCwgLTUsIE1hdGguUEkgLyAyKSwgcHJvcCgnc2hlbGYtYm9va3MnLCAtOC40LCAtMiwgTWF0aC5QSSAvIDIpLFxuICAgICAgcHJvcCgnc2hlbGYtYm9va3MnLCA4LjQsIC04LCAtTWF0aC5QSSAvIDIpLCBwcm9wKCdzaGVsZi1ib29rcycsIDguNCwgLTUsIC1NYXRoLlBJIC8gMiksIHByb3AoJ3NoZWxmLWJvb2tzJywgOC40LCAtMiwgLU1hdGguUEkgLyAyKSxcbiAgICAgIHByb3AoJ2RpbmluZy10YWJsZS1vYWsnLCAwLCAtMiksIHByb3AoJ2RpbmluZy10YWJsZS1vYWsnLCAwLCAzKSxcbiAgICAgIHByb3AoJ3N0b29sLXJvdW5kJywgLTIuNSwgLTIpLCBwcm9wKCdzdG9vbC1yb3VuZCcsIDIuNSwgLTIpLCBwcm9wKCdzdG9vbC1yb3VuZCcsIC0yLjUsIDMpLCBwcm9wKCdzdG9vbC1yb3VuZCcsIDIuNSwgMyksXG4gICAgICBwcm9wKCdhcm1jaGFpci1saW5lbicsIC01LCA3LCBNYXRoLlBJIC8gMiksIHByb3AoJ2FybWNoYWlyLWxpbmVuJywgNSwgNywgLU1hdGguUEkgLyAyKSxcbiAgICAgIHByb3AoJ3J1Zy13b29sJywgMCwgNiwgMCwgMS44KSwgcHJvcCgnYm9vay1zdGFjaycsIDAsIDEpLCBwcm9wKCdib29rLXN0YWNrJywgLTEuNSwgLTEpLCBwcm9wKCdib29rLXN0YWNrJywgMS41LCA0KSxcbiAgICAgIHByb3AoJ3BsYW50LWZlcm4nLCAtNywgOSksIHByb3AoJ3BsYW50LWZlcm4nLCA3LCA5KSwgcHJvcCgnbGFtcC1wZW5kYW50JywgMCwgLTIpLCBwcm9wKCdsYW1wLXBlbmRhbnQnLCAwLCAzKSxcbiAgICBdLFxuICAgIGludGVyYWN0aXZlczogW1xuICAgICAgeyBrZXk6ICdsaWJyYXJ5OmVudHJhbmNlLWRvb3InLCBraW5kOiAnZG9vcicsIGFjdGlvbjogJ29wZW4nLCBsYWJlbDogJ1JlYWRpbmctcm9vbSBkb29ycycsIHBvc2l0aW9uOiB7IHg6IDAsIHk6IDAsIHo6IDEwLjcgfSwgYXNzZXRJZDogJ2Rvb3Itb2FrJyB9LFxuICAgICAgeyBrZXk6ICdsaWJyYXJ5OmNhdGFsb2d1ZScsIGtpbmQ6ICdpbmZvX2Rpc3BsYXknLCBhY3Rpb246ICdyZWFkJywgbGFiZWw6ICdDYXJkIGNhdGFsb2d1ZScsIHBvc2l0aW9uOiB7IHg6IC00LCB5OiAwLCB6OiA4IH0sIGFzc2V0SWQ6ICdraW9zay1kaXNwbGF5JyB9LFxuICAgICAgeyBrZXk6ICdsaWJyYXJ5OnJlYWRpbmctYmVuY2gnLCBraW5kOiAnYmVuY2gnLCBhY3Rpb246ICdzaXQnLCBsYWJlbDogJ1JlYWRpbmcgYmVuY2gnLCBwb3NpdGlvbjogeyB4OiAwLCB5OiAwLCB6OiA2IH0sIGFzc2V0SWQ6ICdiZW5jaC1wYXJrJyB9LFxuICAgICAgeyBrZXk6ICdsaWJyYXJ5OnJlYWRpbmctY2hhaXInLCBraW5kOiAnZnVybml0dXJlJywgYWN0aW9uOiAnc2l0JywgbGFiZWw6ICdSZWFkaW5nIGNoYWlyJywgcG9zaXRpb246IHsgeDogNCwgeTogMCwgejogNyB9LCBhc3NldElkOiAnYXJtY2hhaXItbGluZW4nIH0sXG4gICAgXSxcbiAgICBzcGF3bjogeyB4OiAwLCB5OiAxLjYsIHo6IDkgfSxcbiAgfSxcbiAge1xuICAgIGRlc3RpbmF0aW9uSWQ6ICdib3RhbmljYWwtZ2FyZGVucycsXG4gICAgbmFtZTogJ0JvdGFuaWNhbCBHYXJkZW5zIEdsYXNzaG91c2UnLFxuICAgIHN0eWxlOiAnbG91bmdlJyxcbiAgICBkZXNjcmlwdGlvbjogJ0EgaGlnaCBnbGFzc2hvdXNlIG9mIHBhbG1zLCBmZXJuIGJlZHMgYW5kIGEgY2VudHJhbCBmb3VudGFpbi4nLFxuICAgIHNpemU6IHsgd2lkdGg6IDIwLCBkZXB0aDogMjQsIGhlaWdodDogNyB9LFxuICAgIHBhbGV0dGU6IHsgZmxvb3I6IDB4OGY4YTgwLCB3YWxsOiAweGI5YzRiNCwgY2VpbGluZzogMHhjZmUwZDgsIGFjY2VudDogMHg0ZjdhNDUsIGxpZ2h0OiAweGYyZmZkOCB9LFxuICAgIHByb3BzOiBbXG4gICAgICBwcm9wKCdmb3VudGFpbi1zdG9uZScsIDAsIC0yLCAwLCAxLjIpLFxuICAgICAgcHJvcCgnZ2xhc3Nob3VzZS1iZWQnLCAtNiwgLTYpLCBwcm9wKCdnbGFzc2hvdXNlLWJlZCcsIDYsIC02KSwgcHJvcCgnZ2xhc3Nob3VzZS1iZWQnLCAtNiwgMiksIHByb3AoJ2dsYXNzaG91c2UtYmVkJywgNiwgMiksXG4gICAgICBwcm9wKCdwbGFudC1wYWxtJywgLTgsIC05KSwgcHJvcCgncGxhbnQtcGFsbScsIDgsIC05KSwgcHJvcCgncGxhbnQtcGFsbScsIC04LCA3KSwgcHJvcCgncGxhbnQtcGFsbScsIDgsIDcpLFxuICAgICAgcHJvcCgncGxhbnQtZmVybicsIC0zLCAtOCksIHByb3AoJ3BsYW50LWZlcm4nLCAzLCAtOCksIHByb3AoJ3BsYW50LWZlcm4nLCAtMywgNiksIHByb3AoJ3BsYW50LWZlcm4nLCAzLCA2KSxcbiAgICAgIHByb3AoJ2JlbmNoLXBhcmsnLCAtNSwgOCwgTWF0aC5QSSAvIDIpLCBwcm9wKCdiZW5jaC1wYXJrJywgNSwgOCwgLU1hdGguUEkgLyAyKSxcbiAgICAgIHByb3AoJ2xhbXAtcGVuZGFudCcsIDAsIC02KSwgcHJvcCgnbGFtcC1wZW5kYW50JywgMCwgNCksIHByb3AoJ3J1Zy13b29sJywgMCwgOCwgMCwgMS41KSxcbiAgICBdLFxuICAgIGludGVyYWN0aXZlczogW1xuICAgICAgeyBrZXk6ICdnYXJkZW5zOmVudHJhbmNlLWRvb3InLCBraW5kOiAnZG9vcicsIGFjdGlvbjogJ29wZW4nLCBsYWJlbDogJ0dsYXNzaG91c2UgZG9vcnMnLCBwb3NpdGlvbjogeyB4OiAwLCB5OiAwLCB6OiAxMS43IH0sIGFzc2V0SWQ6ICdkb29yLW9haycgfSxcbiAgICAgIHsga2V5OiAnZ2FyZGVuczpwbGFudC1sYWJlbCcsIGtpbmQ6ICdpbmZvX2Rpc3BsYXknLCBhY3Rpb246ICdyZWFkJywgbGFiZWw6ICdTcGVjaWVzIGxhYmVscycsIHBvc2l0aW9uOiB7IHg6IC00LCB5OiAwLCB6OiA5IH0sIGFzc2V0SWQ6ICdraW9zay1kaXNwbGF5JyB9LFxuICAgICAgeyBrZXk6ICdnYXJkZW5zOmZvdW50YWluLWJlbmNoJywga2luZDogJ2JlbmNoJywgYWN0aW9uOiAnc2l0JywgbGFiZWw6ICdGb3VudGFpbiBiZW5jaCcsIHBvc2l0aW9uOiB7IHg6IDAsIHk6IDAsIHo6IDEgfSwgYXNzZXRJZDogJ2JlbmNoLXBhcmsnIH0sXG4gICAgICB7IGtleTogJ2dhcmRlbnM6Y2xpbWF0ZS1jb250cm9sJywga2luZDogJ2Vudmlyb25tZW50YWxfY29udHJvbCcsIGFjdGlvbjogJ2N5Y2xlJywgbGFiZWw6ICdHbGFzc2hvdXNlIGNsaW1hdGUnLCBwb3NpdGlvbjogeyB4OiA0LCB5OiAwLCB6OiA5IH0sIGFzc2V0SWQ6ICdraW9zay1kaXNwbGF5JyB9LFxuICAgIF0sXG4gICAgc3Bhd246IHsgeDogMCwgeTogMS42LCB6OiAxMCB9LFxuICB9LFxuICB7XG4gICAgZGVzdGluYXRpb25JZDogJ2VudGVydGFpbm1lbnQtY29tcGxleCcsXG4gICAgbmFtZTogJ0VudGVydGFpbm1lbnQgQ29tcGxleCcsXG4gICAgc3R5bGU6ICdhdGVsaWVyJyxcbiAgICBkZXNjcmlwdGlvbjogJ0FyY2FkZSBjYWJpbmV0cywgYSB0aWNrZXQga2lvc2sgYW5kIGEgbG91bmdlIHVuZGVyIG1pZG5pZ2h0IGxpZ2h0cy4nLFxuICAgIHNpemU6IHsgd2lkdGg6IDIwLCBkZXB0aDogMjQsIGhlaWdodDogNiB9LFxuICAgIHBhbGV0dGU6IHsgZmxvb3I6IDB4MmEyNzMzLCB3YWxsOiAweDNhMzQ0NywgY2VpbGluZzogMHgxZjFjMjgsIGFjY2VudDogMHg3ZDVmZmYsIGxpZ2h0OiAweGE4OGJmZiB9LFxuICAgIHByb3BzOiBbXG4gICAgICBwcm9wKCdhcmNhZGUtY2FiaW5ldCcsIC03LCAtOCwgMCksIHByb3AoJ2FyY2FkZS1jYWJpbmV0JywgLTQsIC04LCAwKSwgcHJvcCgnYXJjYWRlLWNhYmluZXQnLCAtMSwgLTgsIDApLFxuICAgICAgcHJvcCgnYXJjYWRlLWNhYmluZXQnLCAyLCAtOCwgMCksIHByb3AoJ2FyY2FkZS1jYWJpbmV0JywgNSwgLTgsIDApLFxuICAgICAgcHJvcCgnc2NyZWVuLWRpc3BsYXknLCAwLCAtMTEsIE1hdGguUEkgLyAyKSxcbiAgICAgIHByb3AoJ2NvdW50ZXItbWFyYmxlJywgNiwgNiwgTWF0aC5QSSAvIDIpLCBwcm9wKCdzb2ZhLW1vZGVybicsIC00LCA3LCBNYXRoLlBJKSwgcHJvcCgnYXJtY2hhaXItbGluZW4nLCAwLCA3LjUsIE1hdGguUEkpLFxuICAgICAgcHJvcCgnc3Rvb2wtcm91bmQnLCAzLCA0KSwgcHJvcCgnc3Rvb2wtcm91bmQnLCA0LjUsIDQpLFxuICAgICAgcHJvcCgnbGFtcC1wZW5kYW50JywgLTUsIC0yKSwgcHJvcCgnbGFtcC1wZW5kYW50JywgMCwgLTIpLCBwcm9wKCdsYW1wLXBlbmRhbnQnLCA1LCAtMiksXG4gICAgICBwcm9wKCdwbGFudC1wYWxtJywgLTgsIDkpLCBwcm9wKCdwbGFudC1wYWxtJywgOCwgOSksIHByb3AoJ3J1Zy13b29sJywgMCwgNywgMCwgMS44KSxcbiAgICBdLFxuICAgIGludGVyYWN0aXZlczogW1xuICAgICAgeyBrZXk6ICdlbnRlcnRhaW5tZW50OmVudHJhbmNlLWRvb3InLCBraW5kOiAnZG9vcicsIGFjdGlvbjogJ29wZW4nLCBsYWJlbDogJ0NvbXBsZXggZG9vcnMnLCBwb3NpdGlvbjogeyB4OiAwLCB5OiAwLCB6OiAxMS43IH0sIGFzc2V0SWQ6ICdkb29yLW9haycgfSxcbiAgICAgIHsga2V5OiAnZW50ZXJ0YWlubWVudDp0aWNrZXQta2lvc2snLCBraW5kOiAnaW5mb19kaXNwbGF5JywgYWN0aW9uOiAncmVhZCcsIGxhYmVsOiAnVGlja2V0IGtpb3NrJywgcG9zaXRpb246IHsgeDogLTUsIHk6IDAsIHo6IDkgfSwgYXNzZXRJZDogJ2tpb3NrLWRpc3BsYXknIH0sXG4gICAgICB7IGtleTogJ2VudGVydGFpbm1lbnQ6bG91bmdlLXNlYXQnLCBraW5kOiAnYmVuY2gnLCBhY3Rpb246ICdzaXQnLCBsYWJlbDogJ0xvdW5nZSBzZWF0JywgcG9zaXRpb246IHsgeDogMiwgeTogMCwgejogNyB9LCBhc3NldElkOiAnYmVuY2gtcGFyaycgfSxcbiAgICAgIHsga2V5OiAnZW50ZXJ0YWlubWVudDphcmNhZGUtbGlnaHQnLCBraW5kOiAnc3RyZWV0bGlnaHQnLCBhY3Rpb246ICd0b2dnbGUnLCBsYWJlbDogJ0FyY2FkZSBsaWdodHMnLCBwb3NpdGlvbjogeyB4OiA1LCB5OiAwLCB6OiA5IH0sIGFzc2V0SWQ6ICdsYW1wLWZsb29yJyB9LFxuICAgIF0sXG4gICAgc3Bhd246IHsgeDogMCwgeTogMS42LCB6OiA5LjUgfSxcbiAgfSxcbiAge1xuICAgIGRlc3RpbmF0aW9uSWQ6ICdsdXh1cnktcmVzaWRlbmNlcycsXG4gICAgbmFtZTogJ0x1eHVyeSBSZXNpZGVudGlhbCBEaXN0cmljdCcsXG4gICAgc3R5bGU6ICdnYWxsZXJ5JyxcbiAgICBkZXNjcmlwdGlvbjogJ0EgbWFyYmxlIGNvdXJ0eWFyZCB3aXRoIGEgZm91bnRhaW4sIGNvbmNpZXJnZSBkZXNrIGFuZCBwcml2YXRlIHJlc2lkZW5jZSBkb29ycy4nLFxuICAgIHNpemU6IHsgd2lkdGg6IDIwLCBkZXB0aDogMjIsIGhlaWdodDogNS41IH0sXG4gICAgcGFsZXR0ZTogeyBmbG9vcjogMHhkOGQyYzYsIHdhbGw6IDB4ZTllM2Q4LCBjZWlsaW5nOiAweGYyZWVlNywgYWNjZW50OiAweGIwOGQ1NywgbGlnaHQ6IDB4ZmZmMmQ4IH0sXG4gICAgcHJvcHM6IFtcbiAgICAgIHByb3AoJ2NvbHVtbi1tYXJibGUnLCAtNywgLTcpLCBwcm9wKCdjb2x1bW4tbWFyYmxlJywgNywgLTcpLCBwcm9wKCdjb2x1bW4tbWFyYmxlJywgLTcsIDApLCBwcm9wKCdjb2x1bW4tbWFyYmxlJywgNywgMCksXG4gICAgICBwcm9wKCdmb3VudGFpbi1zdG9uZScsIDAsIC01LCAwLCAxLjIpLFxuICAgICAgcHJvcCgncmVjZXB0aW9uLWRlc2snLCAtNiwgOCwgTWF0aC5QSSAvIDIpLFxuICAgICAgcHJvcCgncGxhbnQtcGFsbScsIC04LCA3KSwgcHJvcCgncGxhbnQtcGFsbScsIDgsIDcpLCBwcm9wKCdwbGFudC1mZXJuJywgLTgsIC04KSwgcHJvcCgncGxhbnQtZmVybicsIDgsIC04KSxcbiAgICAgIHByb3AoJ3J1Zy13b29sJywgMCwgMiwgMCwgMi4yKSwgcHJvcCgnYmVuY2gtcGFyaycsIC00LCAyLCBNYXRoLlBJIC8gMiksIHByb3AoJ2JlbmNoLXBhcmsnLCA0LCAyLCAtTWF0aC5QSSAvIDIpLFxuICAgICAgcHJvcCgnbGFtcC1wZW5kYW50JywgMCwgLTUpLCBwcm9wKCdsYW1wLXBlbmRhbnQnLCAwLCA0KSxcbiAgICBdLFxuICAgIGludGVyYWN0aXZlczogW1xuICAgICAgeyBrZXk6ICdyZXNpZGVuY2VzOmdhdGUnLCBraW5kOiAnZG9vcicsIGFjdGlvbjogJ29wZW4nLCBsYWJlbDogJ0Rpc3RyaWN0IGdhdGUnLCBwb3NpdGlvbjogeyB4OiAwLCB5OiAwLCB6OiAxMC43IH0sIGFzc2V0SWQ6ICdkb29yLW9haycgfSxcbiAgICAgIHsga2V5OiAncmVzaWRlbmNlczpjb25jaWVyZ2UnLCBraW5kOiAnaW5mb19kaXNwbGF5JywgYWN0aW9uOiAncmVhZCcsIGxhYmVsOiAnQ29uY2llcmdlIGRpcmVjdG9yeScsIHBvc2l0aW9uOiB7IHg6IC01LCB5OiAwLCB6OiA3IH0sIGFzc2V0SWQ6ICdraW9zay1kaXNwbGF5JyB9LFxuICAgICAgeyBrZXk6ICdyZXNpZGVuY2VzOmNvdXJ0eWFyZC1iZW5jaCcsIGtpbmQ6ICdiZW5jaCcsIGFjdGlvbjogJ3NpdCcsIGxhYmVsOiAnQ291cnR5YXJkIGJlbmNoJywgcG9zaXRpb246IHsgeDogMCwgeTogMCwgejogMiB9LCBhc3NldElkOiAnYmVuY2gtcGFyaycgfSxcbiAgICAgIHsga2V5OiAncmVzaWRlbmNlczpjb3VydHlhcmQtbGlnaHQnLCBraW5kOiAnc3RyZWV0bGlnaHQnLCBhY3Rpb246ICd0b2dnbGUnLCBsYWJlbDogJ0NvdXJ0eWFyZCBsaWdodGluZycsIHBvc2l0aW9uOiB7IHg6IDgsIHk6IDAsIHo6IDQgfSwgYXNzZXRJZDogJ2xhbXAtZmxvb3InIH0sXG4gICAgXSxcbiAgICBzcGF3bjogeyB4OiAwLCB5OiAxLjYsIHo6IDguNSB9LFxuICB9LFxuICB7XG4gICAgZGVzdGluYXRpb25JZDogJ2FwYXJ0bWVudC10b3dlcnMnLFxuICAgIG5hbWU6ICdNb2Rlcm4gQXBhcnRtZW50IENvbXBsZXgnLFxuICAgIHN0eWxlOiAnYXRlbGllcicsXG4gICAgZGVzY3JpcHRpb246ICdBIGdsYXNzIGxvYmJ5IHdpdGggYW4gZWxldmF0b3IgYmFuaywgcmVzaWRlbnQgbG91bmdlIGFuZCByb29mdG9wIGFjY2Vzcy4nLFxuICAgIHNpemU6IHsgd2lkdGg6IDE2LCBkZXB0aDogMjAsIGhlaWdodDogNS41IH0sXG4gICAgcGFsZXR0ZTogeyBmbG9vcjogMHhiOWJkYzIsIHdhbGw6IDB4ZGZlM2U2LCBjZWlsaW5nOiAweGVlZjFmMywgYWNjZW50OiAweDVmN2Q4YSwgbGlnaHQ6IDB4ZjJmNmZmIH0sXG4gICAgcHJvcHM6IFtcbiAgICAgIHByb3AoJ2NvdW50ZXItbWFyYmxlJywgLTQsIC00LCBNYXRoLlBJIC8gMiksIHByb3AoJ3NvZmEtbW9kZXJuJywgMywgLTMsIE1hdGguUEkpLFxuICAgICAgcHJvcCgnd2luZG93LXRhbGwnLCAtNy43LCAtNSksIHByb3AoJ3dpbmRvdy10YWxsJywgLTcuNywgMCksIHByb3AoJ3dpbmRvdy10YWxsJywgNy43LCAtNSksIHByb3AoJ3dpbmRvdy10YWxsJywgNy43LCAwKSxcbiAgICAgIHByb3AoJ3BsYW50LWZlcm4nLCAtNiwgNiksIHByb3AoJ3BsYW50LWZlcm4nLCA2LCA2KSwgcHJvcCgncnVnLXdvb2wnLCAwLCAzLCAwLCAxLjgpLFxuICAgICAgcHJvcCgnYXJtY2hhaXItbGluZW4nLCAtMywgMywgTWF0aC5QSSksIHByb3AoJ3NoZWxmLWJvb2tzJywgNi41LCAtNiwgLU1hdGguUEkgLyAyKSxcbiAgICAgIHByb3AoJ2xhbXAtcGVuZGFudCcsIDAsIC00KSwgcHJvcCgnbGFtcC1wZW5kYW50JywgMCwgMyksXG4gICAgXSxcbiAgICBpbnRlcmFjdGl2ZXM6IFtcbiAgICAgIHsga2V5OiAnYXBhcnRtZW50czpsb2JieS1kb29yJywga2luZDogJ2Rvb3InLCBhY3Rpb246ICdvcGVuJywgbGFiZWw6ICdMb2JieSBkb29ycycsIHBvc2l0aW9uOiB7IHg6IDAsIHk6IDAsIHo6IDkuNyB9LCBhc3NldElkOiAnZG9vci1vYWsnIH0sXG4gICAgICB7IGtleTogJ2FwYXJ0bWVudHM6ZWxldmF0b3InLCBraW5kOiAnZG9vcicsIGFjdGlvbjogJ29wZW4nLCBsYWJlbDogJ0VsZXZhdG9yIGRvb3JzJywgcG9zaXRpb246IHsgeDogNSwgeTogMCwgejogLTggfSwgYXNzZXRJZDogJ2Rvb3Itb2FrJyB9LFxuICAgICAgeyBrZXk6ICdhcGFydG1lbnRzOmRpcmVjdG9yeScsIGtpbmQ6ICdpbmZvX2Rpc3BsYXknLCBhY3Rpb246ICdyZWFkJywgbGFiZWw6ICdGbG9vciBkaXJlY3RvcnknLCBwb3NpdGlvbjogeyB4OiAtNSwgeTogMCwgejogNyB9LCBhc3NldElkOiAna2lvc2stZGlzcGxheScgfSxcbiAgICAgIHsga2V5OiAnYXBhcnRtZW50czpsb3VuZ2UtYmVuY2gnLCBraW5kOiAnYmVuY2gnLCBhY3Rpb246ICdzaXQnLCBsYWJlbDogJ1Jlc2lkZW50IGxvdW5nZSBzZWF0JywgcG9zaXRpb246IHsgeDogMiwgeTogMCwgejogNCB9LCBhc3NldElkOiAnYmVuY2gtcGFyaycgfSxcbiAgICBdLFxuICAgIHNwYXduOiB7IHg6IDAsIHk6IDEuNiwgejogOCB9LFxuICB9LFxuICB7XG4gICAgZGVzdGluYXRpb25JZDogJ3dhdGVyZnJvbnQtcmVzaWRlbmNlcycsXG4gICAgbmFtZTogJ1dhdGVyZnJvbnQgUmVzaWRlbmNlcycsXG4gICAgc3R5bGU6ICdsb3VuZ2UnLFxuICAgIGRlc2NyaXB0aW9uOiAnQSBoYXJib3VyIHJvb20gd2l0aCBhIG1vb3JlZCBib2F0LCBib2FyZHdhbGsgYmVuY2hlcyBhbmQgdGhlIEhhcmJvdXIgTGVkZ2VyIGFyY2hpdmUuJyxcbiAgICBzaXplOiB7IHdpZHRoOiAyMCwgZGVwdGg6IDI0LCBoZWlnaHQ6IDUuNSB9LFxuICAgIHBhbGV0dGU6IHsgZmxvb3I6IDB4OWE4ZjdkLCB3YWxsOiAweGQ2ZDJjNCwgY2VpbGluZzogMHhlNGUwZDYsIGFjY2VudDogMHg0ZjdmOGEsIGxpZ2h0OiAweGZmZjBkOCB9LFxuICAgIHByb3BzOiBbXG4gICAgICBwcm9wKCdoYXJib3ItYm9hdCcsIC00LCAtNiwgTWF0aC5QSSAvIDIpLFxuICAgICAgcHJvcCgncG9vbC13YXRlcicsIDMsIC02LCAwLCAxLjIpLFxuICAgICAgcHJvcCgnYmVuY2gtcGFyaycsIC01LCA0LCBNYXRoLlBJIC8gMiksIHByb3AoJ2JlbmNoLXBhcmsnLCA1LCA0LCAtTWF0aC5QSSAvIDIpLFxuICAgICAgcHJvcCgncGxhbnQtcGFsbScsIC04LCA4KSwgcHJvcCgncGxhbnQtcGFsbScsIDgsIDgpLFxuICAgICAgcHJvcCgnc2hlbGYtYm9va3MnLCAtOC40LCAtMiwgTWF0aC5QSSAvIDIpLCBwcm9wKCdzaGVsZi1ib29rcycsIDguNCwgLTIsIC1NYXRoLlBJIC8gMiksXG4gICAgICBwcm9wKCdjb3VudGVyLW1hcmJsZScsIDAsIDgsIDApLCBwcm9wKCdydWctd29vbCcsIDAsIDQsIDAsIDEuOCksXG4gICAgICBwcm9wKCdsYW1wLXBlbmRhbnQnLCAwLCAtNCksIHByb3AoJ2xhbXAtcGVuZGFudCcsIDAsIDUpLFxuICAgIF0sXG4gICAgaW50ZXJhY3RpdmVzOiBbXG4gICAgICB7IGtleTogJ3dhdGVyZnJvbnQ6Ym9hcmR3YWxrLWRvb3InLCBraW5kOiAnZG9vcicsIGFjdGlvbjogJ29wZW4nLCBsYWJlbDogJ0JvYXJkd2FsayBkb29ycycsIHBvc2l0aW9uOiB7IHg6IDAsIHk6IDAsIHo6IDExLjcgfSwgYXNzZXRJZDogJ2Rvb3Itb2FrJyB9LFxuICAgICAgeyBrZXk6ICd3YXRlcmZyb250OmFyY2hpdmUnLCBraW5kOiAnaW5mb19kaXNwbGF5JywgYWN0aW9uOiAncmVhZCcsIGxhYmVsOiAnSGFyYm91ciBMZWRnZXIgYXJjaGl2ZScsIHBvc2l0aW9uOiB7IHg6IC00LCB5OiAwLCB6OiA5IH0sIGFzc2V0SWQ6ICdraW9zay1kaXNwbGF5JyB9LFxuICAgICAgeyBrZXk6ICd3YXRlcmZyb250OmJvYXJkd2Fsay1iZW5jaCcsIGtpbmQ6ICdiZW5jaCcsIGFjdGlvbjogJ3NpdCcsIGxhYmVsOiAnQm9hcmR3YWxrIGJlbmNoJywgcG9zaXRpb246IHsgeDogMCwgeTogMCwgejogMiB9LCBhc3NldElkOiAnYmVuY2gtcGFyaycgfSxcbiAgICAgIHsga2V5OiAnd2F0ZXJmcm9udDpoYXJib3VyLWxpZ2h0Jywga2luZDogJ3N0cmVldGxpZ2h0JywgYWN0aW9uOiAndG9nZ2xlJywgbGFiZWw6ICdIYXJib3VyIGxhbXAnLCBwb3NpdGlvbjogeyB4OiA4LCB5OiAwLCB6OiAzIH0sIGFzc2V0SWQ6ICdsYW1wLWZsb29yJyB9LFxuICAgIF0sXG4gICAgc3Bhd246IHsgeDogMCwgeTogMS42LCB6OiAxMCB9LFxuICB9LFxuICB7XG4gICAgZGVzdGluYXRpb25JZDogJ21vdW50YWluLXJldHJlYXRzJyxcbiAgICBuYW1lOiAnTW91bnRhaW4gUmV0cmVhdHMnLFxuICAgIHN0eWxlOiAnYXRlbGllcicsXG4gICAgZGVzY3JpcHRpb246ICdBIHRpbWJlciBjYWJpbiB3aXRoIGEgc3RvbmUgZmlyZXBsYWNlLCB0cmFpbCBib2FyZCBhbmQgd2FybSByZWFkaW5nIGNvcm5lcnMuJyxcbiAgICBzaXplOiB7IHdpZHRoOiAxOCwgZGVwdGg6IDIwLCBoZWlnaHQ6IDUgfSxcbiAgICBwYWxldHRlOiB7IGZsb29yOiAweDZiNGYzMiwgd2FsbDogMHg4YTZmNTIsIGNlaWxpbmc6IDB4NWE0NjMyLCBhY2NlbnQ6IDB4OWM2YjNmLCBsaWdodDogMHhmZmQ5YTggfSxcbiAgICBwcm9wczogW1xuICAgICAgcHJvcCgnZmlyZXBsYWNlLXN0b25lJywgMCwgLTcpLFxuICAgICAgcHJvcCgnc29mYS1tb2Rlcm4nLCAtNCwgMCwgTWF0aC5QSSksIHByb3AoJ2FybWNoYWlyLWxpbmVuJywgNCwgMCwgTWF0aC5QSSksXG4gICAgICBwcm9wKCdydWctd29vbCcsIDAsIDEsIDAsIDIpLCBwcm9wKCdzaGVsZi1ib29rcycsIC03LjcsIDIsIE1hdGguUEkgLyAyKSwgcHJvcCgnc2hlbGYtYm9va3MnLCA3LjcsIDIsIC1NYXRoLlBJIC8gMiksXG4gICAgICBwcm9wKCdkaW5pbmctdGFibGUtb2FrJywgMCwgNiksIHByb3AoJ3N0b29sLXJvdW5kJywgLTIsIDYpLCBwcm9wKCdzdG9vbC1yb3VuZCcsIDIsIDYpLFxuICAgICAgcHJvcCgncGxhbnQtZmVybicsIC02LCA4KSwgcHJvcCgncGxhbnQtZmVybicsIDYsIDgpLCBwcm9wKCdsYW1wLXBlbmRhbnQnLCAwLCAyKSxcbiAgICBdLFxuICAgIGludGVyYWN0aXZlczogW1xuICAgICAgeyBrZXk6ICdtb3VudGFpbjpjYWJpbi1kb29yJywga2luZDogJ2Rvb3InLCBhY3Rpb246ICdvcGVuJywgbGFiZWw6ICdDYWJpbiBkb29ycycsIHBvc2l0aW9uOiB7IHg6IDAsIHk6IDAsIHo6IDkuNyB9LCBhc3NldElkOiAnZG9vci1vYWsnIH0sXG4gICAgICB7IGtleTogJ21vdW50YWluOnRyYWlsLWJvYXJkJywga2luZDogJ2luZm9fZGlzcGxheScsIGFjdGlvbjogJ3JlYWQnLCBsYWJlbDogJ1RyYWlsIGJvYXJkJywgcG9zaXRpb246IHsgeDogLTUsIHk6IDAsIHo6IDcgfSwgYXNzZXRJZDogJ2tpb3NrLWRpc3BsYXknIH0sXG4gICAgICB7IGtleTogJ21vdW50YWluOmZpcmVzaWRlLWNoYWlyJywga2luZDogJ2Z1cm5pdHVyZScsIGFjdGlvbjogJ3NpdCcsIGxhYmVsOiAnRmlyZXNpZGUgY2hhaXInLCBwb3NpdGlvbjogeyB4OiAzLCB5OiAwLCB6OiAwIH0sIGFzc2V0SWQ6ICdhcm1jaGFpci1saW5lbicgfSxcbiAgICAgIHsga2V5OiAnbW91bnRhaW46Y2FiaW4tY2xpbWF0ZScsIGtpbmQ6ICdlbnZpcm9ubWVudGFsX2NvbnRyb2wnLCBhY3Rpb246ICdjeWNsZScsIGxhYmVsOiAnQ2FiaW4gY2xpbWF0ZScsIHBvc2l0aW9uOiB7IHg6IDUsIHk6IDAsIHo6IDcgfSwgYXNzZXRJZDogJ2tpb3NrLWRpc3BsYXknIH0sXG4gICAgXSxcbiAgICBzcGF3bjogeyB4OiAwLCB5OiAxLjYsIHo6IDguNSB9LFxuICB9LFxuICB7XG4gICAgZGVzdGluYXRpb25JZDogJ2NvdW50cnlzaWRlLXZpbGxhcycsXG4gICAgbmFtZTogJ0NvdW50cnlzaWRlIFZpbGxhcycsXG4gICAgc3R5bGU6ICdsb3VuZ2UnLFxuICAgIGRlc2NyaXB0aW9uOiAnQW4gb3JjaGFyZCBncmVlbmhvdXNlIHdpdGggbG9uZyBnYXJkZW4gcGF0aHMsIHBsYW50aW5nIGJlZHMgYW5kIGEgdmlsbGEgZ2F0ZS4nLFxuICAgIHNpemU6IHsgd2lkdGg6IDIwLCBkZXB0aDogMjQsIGhlaWdodDogNiB9LFxuICAgIHBhbGV0dGU6IHsgZmxvb3I6IDB4OWZhZThhLCB3YWxsOiAweGQ4ZTBjOCwgY2VpbGluZzogMHhlOGYwZDgsIGFjY2VudDogMHg2ZjhhNGYsIGxpZ2h0OiAweGZmZjRjOCB9LFxuICAgIHByb3BzOiBbXG4gICAgICBwcm9wKCdnbGFzc2hvdXNlLWJlZCcsIC02LCAtNSksIHByb3AoJ2dsYXNzaG91c2UtYmVkJywgNiwgLTUpLCBwcm9wKCdnbGFzc2hvdXNlLWJlZCcsIC02LCAyKSwgcHJvcCgnZ2xhc3Nob3VzZS1iZWQnLCA2LCAyKSxcbiAgICAgIHByb3AoJ2ZvdW50YWluLXN0b25lJywgMCwgLTIsIDAsIDEuMSksXG4gICAgICBwcm9wKCdwbGFudC1wYWxtJywgLTgsIDgpLCBwcm9wKCdwbGFudC1wYWxtJywgOCwgOCksIHByb3AoJ3BsYW50LWZlcm4nLCAtMywgLTgpLCBwcm9wKCdwbGFudC1mZXJuJywgMywgLTgpLFxuICAgICAgcHJvcCgnZGluaW5nLXRhYmxlLW9haycsIDAsIDYpLCBwcm9wKCdiZW5jaC1wYXJrJywgNCwgOSwgTWF0aC5QSSksIHByb3AoJ2xhbXAtcGVuZGFudCcsIDAsIC0yKSwgcHJvcCgncnVnLXdvb2wnLCAwLCA2LCAwLCAxLjYpLFxuICAgIF0sXG4gICAgaW50ZXJhY3RpdmVzOiBbXG4gICAgICB7IGtleTogJ3ZpbGxhczpnYXRlJywga2luZDogJ2Rvb3InLCBhY3Rpb246ICdvcGVuJywgbGFiZWw6ICdWaWxsYSBnYXRlJywgcG9zaXRpb246IHsgeDogMCwgeTogMCwgejogMTEuNyB9LCBhc3NldElkOiAnZG9vci1vYWsnIH0sXG4gICAgICB7IGtleTogJ3ZpbGxhczpvcmNoYXJkLXNpZ24nLCBraW5kOiAnaW5mb19kaXNwbGF5JywgYWN0aW9uOiAncmVhZCcsIGxhYmVsOiAnT3JjaGFyZCBndWlkZScsIHBvc2l0aW9uOiB7IHg6IC01LCB5OiAwLCB6OiA5IH0sIGFzc2V0SWQ6ICdraW9zay1kaXNwbGF5JyB9LFxuICAgICAgeyBrZXk6ICd2aWxsYXM6Z2FyZGVuLWJlbmNoJywga2luZDogJ2JlbmNoJywgYWN0aW9uOiAnc2l0JywgbGFiZWw6ICdHYXJkZW4gYmVuY2gnLCBwb3NpdGlvbjogeyB4OiA0LCB5OiAwLCB6OiA0IH0sIGFzc2V0SWQ6ICdiZW5jaC1wYXJrJyB9LFxuICAgICAgeyBrZXk6ICd2aWxsYXM6Z3JlZW5ob3VzZS1jbGltYXRlJywga2luZDogJ2Vudmlyb25tZW50YWxfY29udHJvbCcsIGFjdGlvbjogJ2N5Y2xlJywgbGFiZWw6ICdHcmVlbmhvdXNlIGNsaW1hdGUnLCBwb3NpdGlvbjogeyB4OiA1LCB5OiAwLCB6OiA5IH0sIGFzc2V0SWQ6ICdraW9zay1kaXNwbGF5JyB9LFxuICAgIF0sXG4gICAgc3Bhd246IHsgeDogMCwgeTogMS42LCB6OiA5LjUgfSxcbiAgfSxcbiAge1xuICAgIGRlc3RpbmF0aW9uSWQ6ICd0ZWNobm9sb2d5LWNlbnRyZScsXG4gICAgbmFtZTogJ1RlY2hub2xvZ3kgQ2VudHJlJyxcbiAgICBzdHlsZTogJ2F0ZWxpZXInLFxuICAgIGRlc2NyaXB0aW9uOiAnQSBuZW9uIGRlbW8gaGFsbCBvZiB0ZXJtaW5hbHMsIG1lZGlhIHdhbGxzIGFuZCBhbiBhdmF0YXIgdGVzdGluZyBwb2QuJyxcbiAgICBzaXplOiB7IHdpZHRoOiAyMCwgZGVwdGg6IDIyLCBoZWlnaHQ6IDYgfSxcbiAgICBwYWxldHRlOiB7IGZsb29yOiAweDIyMjYyZSwgd2FsbDogMHgyZjM1NDAsIGNlaWxpbmc6IDB4MWExZTI1LCBhY2NlbnQ6IDB4MmZiOGQ4LCBsaWdodDogMHg5ZmU4ZmYgfSxcbiAgICBwcm9wczogW1xuICAgICAgcHJvcCgndGVjaC10ZXJtaW5hbCcsIC02LCAtNiksIHByb3AoJ3RlY2gtdGVybWluYWwnLCAwLCAtNiksIHByb3AoJ3RlY2gtdGVybWluYWwnLCA2LCAtNiksXG4gICAgICBwcm9wKCdzY3JlZW4tZGlzcGxheScsIDAsIC0xMC40LCBNYXRoLlBJIC8gMiksIHByb3AoJ3NjcmVlbi1kaXNwbGF5JywgLTkuNCwgMCwgTWF0aC5QSSAvIDIpLFxuICAgICAgcHJvcCgnYXJjYWRlLWNhYmluZXQnLCAtNywgNCksIHByb3AoJ2FyY2FkZS1jYWJpbmV0JywgNywgNCksXG4gICAgICBwcm9wKCdjb3VudGVyLW1hcmJsZScsIDUsIDgsIE1hdGguUEkgLyAyKSwgcHJvcCgnc29mYS1tb2Rlcm4nLCAtNCwgNywgTWF0aC5QSSksXG4gICAgICBwcm9wKCdwbGFudC1mZXJuJywgLTgsIDkpLCBwcm9wKCdsYW1wLXBlbmRhbnQnLCAwLCAtMiksIHByb3AoJ2xhbXAtcGVuZGFudCcsIDAsIDUpLFxuICAgIF0sXG4gICAgaW50ZXJhY3RpdmVzOiBbXG4gICAgICB7IGtleTogJ3RlY2g6bGFiLWRvb3InLCBraW5kOiAnZG9vcicsIGFjdGlvbjogJ29wZW4nLCBsYWJlbDogJ0RlbW8gaGFsbCBkb29ycycsIHBvc2l0aW9uOiB7IHg6IDAsIHk6IDAsIHo6IDEwLjcgfSwgYXNzZXRJZDogJ2Rvb3Itb2FrJyB9LFxuICAgICAgeyBrZXk6ICd0ZWNoOmRlbW8tdGVybWluYWwnLCBraW5kOiAnaW5mb19kaXNwbGF5JywgYWN0aW9uOiAncmVhZCcsIGxhYmVsOiAnRGVtbyB0ZXJtaW5hbCcsIHBvc2l0aW9uOiB7IHg6IC00LCB5OiAwLCB6OiA1IH0sIGFzc2V0SWQ6ICdraW9zay1kaXNwbGF5JyB9LFxuICAgICAgeyBrZXk6ICd0ZWNoOmF2YXRhci1wb2QnLCBraW5kOiAnZnVybml0dXJlJywgYWN0aW9uOiAnc2l0JywgbGFiZWw6ICdBdmF0YXIgdGVzdCBwb2QnLCBwb3NpdGlvbjogeyB4OiAzLCB5OiAwLCB6OiAyIH0sIGFzc2V0SWQ6ICdhcm1jaGFpci1saW5lbicgfSxcbiAgICAgIHsga2V5OiAndGVjaDptZWRpYS13YWxsLWxpZ2h0Jywga2luZDogJ3N0cmVldGxpZ2h0JywgYWN0aW9uOiAndG9nZ2xlJywgbGFiZWw6ICdNZWRpYSB3YWxsIGxpZ2h0aW5nJywgcG9zaXRpb246IHsgeDogOCwgeTogMCwgejogLTIgfSwgYXNzZXRJZDogJ2xhbXAtZmxvb3InIH0sXG4gICAgXSxcbiAgICBzcGF3bjogeyB4OiAwLCB5OiAxLjYsIHo6IDkgfSxcbiAgfSxcbiAge1xuICAgIGRlc3RpbmF0aW9uSWQ6ICdmb29kLW1hcmtldHMnLFxuICAgIG5hbWU6ICdGb29kIE1hcmtldHMnLFxuICAgIHN0eWxlOiAnYXRlbGllcicsXG4gICAgZGVzY3JpcHRpb246ICdBIHNwaWNlIG1hcmtldCBvZiBjYW5vcGllZCBzdGFsbHMsIHRhc3RpbmcgY291bnRlcnMgYW5kIGxvbmcgY29tbXVuYWwgdGFibGVzLicsXG4gICAgc2l6ZTogeyB3aWR0aDogMjAsIGRlcHRoOiAyMiwgaGVpZ2h0OiA1IH0sXG4gICAgcGFsZXR0ZTogeyBmbG9vcjogMHg4YTZiNGQsIHdhbGw6IDB4YzhiNDk3LCBjZWlsaW5nOiAweGI4YTE4NCwgYWNjZW50OiAweGMwNTAzYSwgbGlnaHQ6IDB4ZmZlMGIwIH0sXG4gICAgcHJvcHM6IFtcbiAgICAgIHByb3AoJ21hcmtldC1zdGFsbCcsIC02LCAtNSksIHByb3AoJ21hcmtldC1zdGFsbCcsIDAsIC01KSwgcHJvcCgnbWFya2V0LXN0YWxsJywgNiwgLTUpLFxuICAgICAgcHJvcCgnZGluaW5nLXRhYmxlLW9haycsIC00LCA1KSwgcHJvcCgnZGluaW5nLXRhYmxlLW9haycsIDQsIDUpLFxuICAgICAgcHJvcCgnc3Rvb2wtcm91bmQnLCAtNiwgNSksIHByb3AoJ3N0b29sLXJvdW5kJywgLTIsIDUpLCBwcm9wKCdzdG9vbC1yb3VuZCcsIDIsIDUpLCBwcm9wKCdzdG9vbC1yb3VuZCcsIDYsIDUpLFxuICAgICAgcHJvcCgnY291bnRlci1tYXJibGUnLCA3LCA4LCBNYXRoLlBJKSwgcHJvcCgncGxhbnQtZmVybicsIC04LCA4KSwgcHJvcCgnbGFtcC1wZW5kYW50JywgMCwgLTUpLCBwcm9wKCdsYW1wLXBlbmRhbnQnLCAwLCA1KSxcbiAgICBdLFxuICAgIGludGVyYWN0aXZlczogW1xuICAgICAgeyBrZXk6ICdtYXJrZXRzOmdhdGUnLCBraW5kOiAnZG9vcicsIGFjdGlvbjogJ29wZW4nLCBsYWJlbDogJ01hcmtldCBnYXRlJywgcG9zaXRpb246IHsgeDogMCwgeTogMCwgejogMTAuNyB9LCBhc3NldElkOiAnZG9vci1vYWsnIH0sXG4gICAgICB7IGtleTogJ21hcmtldHM6bWVudS1ib2FyZCcsIGtpbmQ6ICdpbmZvX2Rpc3BsYXknLCBhY3Rpb246ICdyZWFkJywgbGFiZWw6ICdTdGFsbCBtZW51IGJvYXJkJywgcG9zaXRpb246IHsgeDogLTQsIHk6IDAsIHo6IDggfSwgYXNzZXRJZDogJ2tpb3NrLWRpc3BsYXknIH0sXG4gICAgICB7IGtleTogJ21hcmtldHM6dGFzdGluZy1jb3VudGVyJywga2luZDogJ2Z1cm5pdHVyZScsIGFjdGlvbjogJ3NpdCcsIGxhYmVsOiAnVGFzdGluZyBjb3VudGVyJywgcG9zaXRpb246IHsgeDogMCwgeTogMCwgejogNy41IH0sIGFzc2V0SWQ6ICdhcm1jaGFpci1saW5lbicgfSxcbiAgICAgIHsga2V5OiAnbWFya2V0czptYXJrZXQtbGlnaHRzJywga2luZDogJ3N0cmVldGxpZ2h0JywgYWN0aW9uOiAndG9nZ2xlJywgbGFiZWw6ICdNYXJrZXQgc3RyaW5nIGxpZ2h0cycsIHBvc2l0aW9uOiB7IHg6IDgsIHk6IDAsIHo6IC0xIH0sIGFzc2V0SWQ6ICdsYW1wLWZsb29yJyB9LFxuICAgIF0sXG4gICAgc3Bhd246IHsgeDogMCwgeTogMS42LCB6OiA5IH0sXG4gIH0sXG4gIHtcbiAgICBkZXN0aW5hdGlvbklkOiAnb3J2eW5lLWJlYWNoJyxcbiAgICBuYW1lOiAnT1JWWU5FIEJlYWNoJyxcbiAgICBzdHlsZTogJ2xvdW5nZScsXG4gICAgZGVzY3JpcHRpb246ICdBIHN1bmxpdCBzaG9yZSB3aXRoIHVtYnJlbGxhcywgbG91bmdlcnMsIGEgYm9hcmR3YWxrIGFuZCB0aGUgc2VhIGF0IHlvdXIgYmFjay4nLFxuICAgIHNpemU6IHsgd2lkdGg6IDI0LCBkZXB0aDogMjIsIGhlaWdodDogNC41IH0sXG4gICAgcGFsZXR0ZTogeyBmbG9vcjogMHhlMGNmYTgsIHdhbGw6IDB4YmZlMGU4LCBjZWlsaW5nOiAweGQ4ZjBmOCwgYWNjZW50OiAweDNmOGY5ZiwgbGlnaHQ6IDB4ZmZmMmM4IH0sXG4gICAgcHJvcHM6IFtcbiAgICAgIHByb3AoJ3Bvb2wtd2F0ZXInLCAwLCAtNywgMCwgMS44KSxcbiAgICAgIHByb3AoJ2JlYWNoLXVtYnJlbGxhJywgLTcsIC0yKSwgcHJvcCgnYmVhY2gtdW1icmVsbGEnLCAwLCAtMiksIHByb3AoJ2JlYWNoLXVtYnJlbGxhJywgNywgLTIpLFxuICAgICAgcHJvcCgnbG91bmdlcicsIC01LCAwKSwgcHJvcCgnbG91bmdlcicsIDUsIDApLFxuICAgICAgcHJvcCgncGxhbnQtcGFsbScsIC0xMCwgNiksIHByb3AoJ3BsYW50LXBhbG0nLCAxMCwgNiksIHByb3AoJ2JlbmNoLXBhcmsnLCAtNCwgNiwgTWF0aC5QSSksIHByb3AoJ2JlbmNoLXBhcmsnLCA0LCA2LCBNYXRoLlBJKSxcbiAgICAgIHByb3AoJ2xhbXAtcGVuZGFudCcsIDAsIDIpLCBwcm9wKCdydWctd29vbCcsIDAsIDQsIDAsIDEuOCksXG4gICAgXSxcbiAgICBpbnRlcmFjdGl2ZXM6IFtcbiAgICAgIHsga2V5OiAnYmVhY2g6Ym9hcmR3YWxrLWRvb3InLCBraW5kOiAnZG9vcicsIGFjdGlvbjogJ29wZW4nLCBsYWJlbDogJ0JvYXJkd2FsayBnYXRlJywgcG9zaXRpb246IHsgeDogMCwgeTogMCwgejogMTAuMiB9LCBhc3NldElkOiAnZG9vci1vYWsnIH0sXG4gICAgICB7IGtleTogJ2JlYWNoOnNob3JlLXNpZ24nLCBraW5kOiAnaW5mb19kaXNwbGF5JywgYWN0aW9uOiAncmVhZCcsIGxhYmVsOiAnU2hvcmUgc2FmZXR5IGJvYXJkJywgcG9zaXRpb246IHsgeDogLTYsIHk6IDAsIHo6IDggfSwgYXNzZXRJZDogJ2tpb3NrLWRpc3BsYXknIH0sXG4gICAgICB7IGtleTogJ2JlYWNoOmxvdW5nZXInLCBraW5kOiAnYmVuY2gnLCBhY3Rpb246ICdzaXQnLCBsYWJlbDogJ1N1biBsb3VuZ2VyJywgcG9zaXRpb246IHsgeDogMywgeTogMCwgejogMiB9LCBhc3NldElkOiAnYmVuY2gtcGFyaycgfSxcbiAgICAgIHsga2V5OiAnYmVhY2g6Ym9hcmR3YWxrLWxpZ2h0Jywga2luZDogJ3N0cmVldGxpZ2h0JywgYWN0aW9uOiAndG9nZ2xlJywgbGFiZWw6ICdCb2FyZHdhbGsgbGFtcCcsIHBvc2l0aW9uOiB7IHg6IDgsIHk6IDAsIHo6IDcgfSwgYXNzZXRJZDogJ2xhbXAtZmxvb3InIH0sXG4gICAgXSxcbiAgICBzcGF3bjogeyB4OiAwLCB5OiAxLjYsIHo6IDguNSB9LFxuICB9LFxuICB7XG4gICAgZGVzdGluYXRpb25JZDogJ2lzbGFuZC1nZXRhd2F5JyxcbiAgICBuYW1lOiAnSXNsYW5kIEdldGF3YXknLFxuICAgIHN0eWxlOiAnbG91bmdlJyxcbiAgICBkZXNjcmlwdGlvbjogJ0EgcGFsbS1sYWdvb24gcGF2aWxpb24gd2l0aCBhIGRpdmluZyBkZWNrLCBmZXJyeSBzY2hlZHVsZSBhbmQgcGljbmljIGNvcm5lci4nLFxuICAgIHNpemU6IHsgd2lkdGg6IDIwLCBkZXB0aDogMjIsIGhlaWdodDogNSB9LFxuICAgIHBhbGV0dGU6IHsgZmxvb3I6IDB4YzhiODkyLCB3YWxsOiAweGJmZTBkMCwgY2VpbGluZzogMHhkOGYwZTQsIGFjY2VudDogMHgzZjdmNmYsIGxpZ2h0OiAweGZmZjBjOCB9LFxuICAgIHByb3BzOiBbXG4gICAgICBwcm9wKCdwb29sLXdhdGVyJywgMCwgLTQsIDAsIDEuNSksXG4gICAgICBwcm9wKCdwbGFudC1wYWxtJywgLTgsIC04KSwgcHJvcCgncGxhbnQtcGFsbScsIDgsIC04KSwgcHJvcCgncGxhbnQtcGFsbScsIC04LCA2KSwgcHJvcCgncGxhbnQtcGFsbScsIDgsIDYpLFxuICAgICAgcHJvcCgnbG91bmdlcicsIC00LCAxKSwgcHJvcCgnbG91bmdlcicsIDQsIDEpLFxuICAgICAgcHJvcCgnYmVuY2gtcGFyaycsIDAsIDcsIE1hdGguUEkpLCBwcm9wKCdmb3VudGFpbi1zdG9uZScsIDAsIC04LCAwLCAwLjgpLFxuICAgICAgcHJvcCgnZGluaW5nLXRhYmxlLW9haycsIDAsIDQpLCBwcm9wKCdsYW1wLXBlbmRhbnQnLCAwLCAtNCksIHByb3AoJ2xhbXAtcGVuZGFudCcsIDAsIDQpLFxuICAgIF0sXG4gICAgaW50ZXJhY3RpdmVzOiBbXG4gICAgICB7IGtleTogJ2lzbGFuZDpmZXJyeS1kb29yJywga2luZDogJ2Rvb3InLCBhY3Rpb246ICdvcGVuJywgbGFiZWw6ICdGZXJyeSBkb2NrIGRvb3JzJywgcG9zaXRpb246IHsgeDogMCwgeTogMCwgejogMTAuMiB9LCBhc3NldElkOiAnZG9vci1vYWsnIH0sXG4gICAgICB7IGtleTogJ2lzbGFuZDpmZXJyeS1zY2hlZHVsZScsIGtpbmQ6ICdpbmZvX2Rpc3BsYXknLCBhY3Rpb246ICdyZWFkJywgbGFiZWw6ICdGZXJyeSBzY2hlZHVsZScsIHBvc2l0aW9uOiB7IHg6IC02LCB5OiAwLCB6OiA4IH0sIGFzc2V0SWQ6ICdraW9zay1kaXNwbGF5JyB9LFxuICAgICAgeyBrZXk6ICdpc2xhbmQ6cGljbmljLWJlbmNoJywga2luZDogJ2JlbmNoJywgYWN0aW9uOiAnc2l0JywgbGFiZWw6ICdQaWNuaWMgYmVuY2gnLCBwb3NpdGlvbjogeyB4OiAwLCB5OiAwLCB6OiA2LjUgfSwgYXNzZXRJZDogJ2JlbmNoLXBhcmsnIH0sXG4gICAgICB7IGtleTogJ2lzbGFuZDpsYWdvb24tY2xpbWF0ZScsIGtpbmQ6ICdlbnZpcm9ubWVudGFsX2NvbnRyb2wnLCBhY3Rpb246ICdjeWNsZScsIGxhYmVsOiAnTGFnb29uIHdlYXRoZXInLCBwb3NpdGlvbjogeyB4OiA2LCB5OiAwLCB6OiA4IH0sIGFzc2V0SWQ6ICdraW9zay1kaXNwbGF5JyB9LFxuICAgIF0sXG4gICAgc3Bhd246IHsgeDogMCwgeTogMS42LCB6OiA4LjUgfSxcbiAgfSxcbiAge1xuICAgIGRlc3RpbmF0aW9uSWQ6ICd0aGVtZS1wYXJrcycsXG4gICAgbmFtZTogJ1RoZW1lICYgQW11c2VtZW50IFBhcmtzJyxcbiAgICBzdHlsZTogJ2F0ZWxpZXInLFxuICAgIGRlc2NyaXB0aW9uOiAnQSBjYW5keS1saXQgbWlkd2F5IHdpdGggYSBjYXJvdXNlbCwgYXJjYWRlIGJvb3RocyBhbmQgYSBwYXJhZGUgYmVuY2guJyxcbiAgICBzaXplOiB7IHdpZHRoOiAyMiwgZGVwdGg6IDI0LCBoZWlnaHQ6IDcgfSxcbiAgICBwYWxldHRlOiB7IGZsb29yOiAweDZhNGY2Ziwgd2FsbDogMHg4YTVmOGYsIGNlaWxpbmc6IDB4NGEzNTUwLCBhY2NlbnQ6IDB4ZmY4ZmIwLCBsaWdodDogMHhmZmQ4ZjAgfSxcbiAgICBwcm9wczogW1xuICAgICAgcHJvcCgnY2Fyb3VzZWwtaG9yc2UnLCAtNiwgLTYpLCBwcm9wKCdjYXJvdXNlbC1ob3JzZScsIC0yLCAtNiksIHByb3AoJ2Nhcm91c2VsLWhvcnNlJywgMiwgLTYpLCBwcm9wKCdjYXJvdXNlbC1ob3JzZScsIDYsIC02KSxcbiAgICAgIHByb3AoJ2FyY2FkZS1jYWJpbmV0JywgLTgsIDIpLCBwcm9wKCdhcmNhZGUtY2FiaW5ldCcsIDgsIDIpLFxuICAgICAgcHJvcCgnYmVuY2gtcGFyaycsIC01LCA1LCBNYXRoLlBJKSwgcHJvcCgnYmVuY2gtcGFyaycsIDUsIDUsIE1hdGguUEkpLFxuICAgICAgcHJvcCgnY291bnRlci1tYXJibGUnLCA2LCA5LCBNYXRoLlBJIC8gMiksIHByb3AoJ3BsYW50LXBhbG0nLCAtOSwgOCksIHByb3AoJ3BsYW50LXBhbG0nLCA5LCA4KSxcbiAgICAgIHByb3AoJ2xhbXAtcGVuZGFudCcsIC0zLCAtMiksIHByb3AoJ2xhbXAtcGVuZGFudCcsIDMsIC0yKSwgcHJvcCgnbGFtcC1wZW5kYW50JywgMCwgNiksXG4gICAgXSxcbiAgICBpbnRlcmFjdGl2ZXM6IFtcbiAgICAgIHsga2V5OiAncGFya3M6Z2F0ZScsIGtpbmQ6ICdkb29yJywgYWN0aW9uOiAnb3BlbicsIGxhYmVsOiAnUGFyayBnYXRlcycsIHBvc2l0aW9uOiB7IHg6IDAsIHk6IDAsIHo6IDExLjcgfSwgYXNzZXRJZDogJ2Rvb3Itb2FrJyB9LFxuICAgICAgeyBrZXk6ICdwYXJrczp0aWNrZXQta2lvc2snLCBraW5kOiAnaW5mb19kaXNwbGF5JywgYWN0aW9uOiAncmVhZCcsIGxhYmVsOiAnUmlkZSB0aWNrZXRzJywgcG9zaXRpb246IHsgeDogLTUsIHk6IDAsIHo6IDkgfSwgYXNzZXRJZDogJ2tpb3NrLWRpc3BsYXknIH0sXG4gICAgICB7IGtleTogJ3BhcmtzOnBhcmFkZS1iZW5jaCcsIGtpbmQ6ICdiZW5jaCcsIGFjdGlvbjogJ3NpdCcsIGxhYmVsOiAnUGFyYWRlIGJlbmNoJywgcG9zaXRpb246IHsgeDogMCwgeTogMCwgejogNCB9LCBhc3NldElkOiAnYmVuY2gtcGFyaycgfSxcbiAgICAgIHsga2V5OiAncGFya3M6cmlkZS1saWdodHMnLCBraW5kOiAnc3RyZWV0bGlnaHQnLCBhY3Rpb246ICd0b2dnbGUnLCBsYWJlbDogJ01pZHdheSBsaWdodHMnLCBwb3NpdGlvbjogeyB4OiA3LCB5OiAwLCB6OiA2IH0sIGFzc2V0SWQ6ICdsYW1wLWZsb29yJyB9LFxuICAgIF0sXG4gICAgc3Bhd246IHsgeDogMCwgeTogMS42LCB6OiA5LjUgfSxcbiAgfSxcbiAge1xuICAgIGRlc3RpbmF0aW9uSWQ6ICdzcG9ydHMtY29tcGxleCcsXG4gICAgbmFtZTogJ1Nwb3J0cyBDb21wbGV4JyxcbiAgICBzdHlsZTogJ2F0ZWxpZXInLFxuICAgIGRlc2NyaXB0aW9uOiAnQSB0cmFpbmluZyBoYWxsIHdpdGggcmFja3MsIHNwZWN0YXRvciBzZWF0aW5nIGFuZCBhIGxpdmUgc2NvcmVib2FyZC4nLFxuICAgIHNpemU6IHsgd2lkdGg6IDIyLCBkZXB0aDogMjQsIGhlaWdodDogNyB9LFxuICAgIHBhbGV0dGU6IHsgZmxvb3I6IDB4NWY3ZjVhLCB3YWxsOiAweGM4ZDhjMCwgY2VpbGluZzogMHhkOGU4ZDAsIGFjY2VudDogMHgzZjZmM2YsIGxpZ2h0OiAweGYwZmZlMCB9LFxuICAgIHByb3BzOiBbXG4gICAgICBwcm9wKCdneW0tZXF1aXBtZW50JywgLTYsIC01KSwgcHJvcCgnZ3ltLWVxdWlwbWVudCcsIC0yLCAtNSksIHByb3AoJ2d5bS1lcXVpcG1lbnQnLCAyLCAtNSksXG4gICAgICBwcm9wKCdzY3JlZW4tZGlzcGxheScsIDAsIC0xMC40LCBNYXRoLlBJIC8gMiksXG4gICAgICBwcm9wKCdiZW5jaC1wYXJrJywgLTYsIDQsIE1hdGguUEkpLCBwcm9wKCdiZW5jaC1wYXJrJywgMCwgNCwgTWF0aC5QSSksIHByb3AoJ2JlbmNoLXBhcmsnLCA2LCA0LCBNYXRoLlBJKSxcbiAgICAgIHByb3AoJ2NvdW50ZXItbWFyYmxlJywgOCwgOCwgTWF0aC5QSSAvIDIpLCBwcm9wKCdwbGFudC1mZXJuJywgLTksIDgpLCBwcm9wKCdwbGFudC1mZXJuJywgOSwgLTgpLFxuICAgICAgcHJvcCgnbGFtcC1wZW5kYW50JywgLTQsIDApLCBwcm9wKCdsYW1wLXBlbmRhbnQnLCA0LCAwKSwgcHJvcCgncnVnLXdvb2wnLCAwLCA3LCAwLCAyKSxcbiAgICBdLFxuICAgIGludGVyYWN0aXZlczogW1xuICAgICAgeyBrZXk6ICdzcG9ydHM6Z3ltLWRvb3InLCBraW5kOiAnZG9vcicsIGFjdGlvbjogJ29wZW4nLCBsYWJlbDogJ1RyYWluaW5nIGhhbGwgZG9vcnMnLCBwb3NpdGlvbjogeyB4OiAwLCB5OiAwLCB6OiAxMS43IH0sIGFzc2V0SWQ6ICdkb29yLW9haycgfSxcbiAgICAgIHsga2V5OiAnc3BvcnRzOnNjb3JlYm9hcmQnLCBraW5kOiAnaW5mb19kaXNwbGF5JywgYWN0aW9uOiAncmVhZCcsIGxhYmVsOiAnTGl2ZSBzY29yZWJvYXJkJywgcG9zaXRpb246IHsgeDogLTUsIHk6IDAsIHo6IDkgfSwgYXNzZXRJZDogJ2tpb3NrLWRpc3BsYXknIH0sXG4gICAgICB7IGtleTogJ3Nwb3J0czpzcGVjdGF0b3ItYmVuY2gnLCBraW5kOiAnYmVuY2gnLCBhY3Rpb246ICdzaXQnLCBsYWJlbDogJ1NwZWN0YXRvciBzZWF0JywgcG9zaXRpb246IHsgeDogMCwgeTogMCwgejogNSB9LCBhc3NldElkOiAnYmVuY2gtcGFyaycgfSxcbiAgICAgIHsga2V5OiAnc3BvcnRzOmhhbGwtY2xpbWF0ZScsIGtpbmQ6ICdlbnZpcm9ubWVudGFsX2NvbnRyb2wnLCBhY3Rpb246ICdjeWNsZScsIGxhYmVsOiAnSGFsbCBjbGltYXRlJywgcG9zaXRpb246IHsgeDogNiwgeTogMCwgejogOSB9LCBhc3NldElkOiAna2lvc2stZGlzcGxheScgfSxcbiAgICBdLFxuICAgIHNwYXduOiB7IHg6IDAsIHk6IDEuNiwgejogOS41IH0sXG4gIH0sXG4gIHtcbiAgICBkZXN0aW5hdGlvbklkOiAnYXJ0LWdhbGxlcmllcycsXG4gICAgbmFtZTogJ0FydCBHYWxsZXJpZXMnLFxuICAgIHN0eWxlOiAnZ2FsbGVyeScsXG4gICAgZGVzY3JpcHRpb246ICdBIHdoaXRlLWN1YmUgZ2FsbGVyeSBvZiBjaGFuZ2luZyBzaG93cywgc2N1bHB0dXJlIHBsaW50aHMgYW5kIGEgZ3Vlc3Rib29rIGJlbmNoLicsXG4gICAgc2l6ZTogeyB3aWR0aDogMTYsIGRlcHRoOiAyMCwgaGVpZ2h0OiA1LjUgfSxcbiAgICBwYWxldHRlOiB7IGZsb29yOiAweGU4ZTZlMiwgd2FsbDogMHhmNGYyZWUsIGNlaWxpbmc6IDB4ZmFmOGY0LCBhY2NlbnQ6IDB4MzMzMzMzLCBsaWdodDogMHhmZmZmZmYgfSxcbiAgICBwcm9wczogW1xuICAgICAgcHJvcCgnd2FsbC1hcnQtZnJhbWUnLCAtNSwgLTguNiwgMCksIHByb3AoJ3dhbGwtYXJ0LWZyYW1lJywgMCwgLTguNiwgMCksIHByb3AoJ3dhbGwtYXJ0LWZyYW1lJywgNSwgLTguNiwgMCksXG4gICAgICBwcm9wKCd3YWxsLWFydC1mcmFtZScsIC02LjksIC0yLCBNYXRoLlBJIC8gMiksIHByb3AoJ3dhbGwtYXJ0LWZyYW1lJywgNi45LCAtMiwgLU1hdGguUEkgLyAyKSxcbiAgICAgIHByb3AoJ3BlZGVzdGFsLW1hcmJsZScsIC0zLCAwKSwgcHJvcCgnc2N1bHB0dXJlLW9yYicsIC0zLCAwKSwgcHJvcCgncGVkZXN0YWwtbWFyYmxlJywgMywgMCksIHByb3AoJ3NjdWxwdHVyZS1vcmInLCAzLCAwKSxcbiAgICAgIHByb3AoJ2JlbmNoLXBhcmsnLCAwLCA0LCBNYXRoLlBJKSwgcHJvcCgncGxhbnQtZmVybicsIC02LCA3KSwgcHJvcCgncGxhbnQtZmVybicsIDYsIDcpLFxuICAgICAgcHJvcCgnbGFtcC1wZW5kYW50JywgMCwgLTQpLCBwcm9wKCdsYW1wLXBlbmRhbnQnLCAwLCAzKSwgcHJvcCgncnVnLXdvb2wnLCAwLCA0LCAwLCAxLjUpLFxuICAgIF0sXG4gICAgaW50ZXJhY3RpdmVzOiBbXG4gICAgICB7IGtleTogJ2dhbGxlcmllczpkb29yJywga2luZDogJ2Rvb3InLCBhY3Rpb246ICdvcGVuJywgbGFiZWw6ICdHYWxsZXJ5IGRvb3JzJywgcG9zaXRpb246IHsgeDogMCwgeTogMCwgejogOS43IH0sIGFzc2V0SWQ6ICdkb29yLW9haycgfSxcbiAgICAgIHsga2V5OiAnZ2FsbGVyaWVzOmV4aGliaXRpb24tcGxhcXVlJywga2luZDogJ2luZm9fZGlzcGxheScsIGFjdGlvbjogJ3JlYWQnLCBsYWJlbDogJ0V4aGliaXRpb24gcGxhcXVlJywgcG9zaXRpb246IHsgeDogLTQsIHk6IDAsIHo6IDcgfSwgYXNzZXRJZDogJ2tpb3NrLWRpc3BsYXknIH0sXG4gICAgICB7IGtleTogJ2dhbGxlcmllczp2aWV3aW5nLWJlbmNoJywga2luZDogJ2JlbmNoJywgYWN0aW9uOiAnc2l0JywgbGFiZWw6ICdWaWV3aW5nIGJlbmNoJywgcG9zaXRpb246IHsgeDogMCwgeTogMCwgejogMyB9LCBhc3NldElkOiAnYmVuY2gtcGFyaycgfSxcbiAgICAgIHsga2V5OiAnZ2FsbGVyaWVzOmdhbGxlcnktbGlnaHQnLCBraW5kOiAnc3RyZWV0bGlnaHQnLCBhY3Rpb246ICd0b2dnbGUnLCBsYWJlbDogJ0dhbGxlcnkgbGlnaHRpbmcnLCBwb3NpdGlvbjogeyB4OiA1LCB5OiAwLCB6OiA2IH0sIGFzc2V0SWQ6ICdsYW1wLWZsb29yJyB9LFxuICAgIF0sXG4gICAgc3Bhd246IHsgeDogMCwgeTogMS42LCB6OiA4IH0sXG4gIH0sXG4gIHtcbiAgICBkZXN0aW5hdGlvbklkOiAnaGlzdG9yaWNhbC1xdWFydGVyJyxcbiAgICBuYW1lOiAnSGlzdG9yaWNhbCBRdWFydGVyJyxcbiAgICBzdHlsZTogJ2dhbGxlcnknLFxuICAgIGRlc2NyaXB0aW9uOiAnQ29iYmxlc3RvbmUgc3RyZWV0cyBhcm91bmQgYSBsYW1wbGl0IHNxdWFyZSB3aXRoIHBsYXF1ZXMgYW5kIGFuIG9sZCBmb3VudGFpbi4nLFxuICAgIHNpemU6IHsgd2lkdGg6IDIyLCBkZXB0aDogMjQsIGhlaWdodDogNiB9LFxuICAgIHBhbGV0dGU6IHsgZmxvb3I6IDB4N2E3MjY4LCB3YWxsOiAweGI4YTg5MCwgY2VpbGluZzogMHg5YThmODAsIGFjY2VudDogMHg4YTZmNTIsIGxpZ2h0OiAweGZmZDhhMCB9LFxuICAgIHByb3BzOiBbXG4gICAgICBwcm9wKCdjb2x1bW4tbWFyYmxlJywgLTgsIC04KSwgcHJvcCgnY29sdW1uLW1hcmJsZScsIDgsIC04KSwgcHJvcCgnY29sdW1uLW1hcmJsZScsIC04LCAyKSwgcHJvcCgnY29sdW1uLW1hcmJsZScsIDgsIDIpLFxuICAgICAgcHJvcCgnZm91bnRhaW4tc3RvbmUnLCAwLCAtNCwgMCwgMS4zKSxcbiAgICAgIHByb3AoJ2JlbmNoLXBhcmsnLCAtNSwgNCwgTWF0aC5QSSAvIDIpLCBwcm9wKCdiZW5jaC1wYXJrJywgNSwgNCwgLU1hdGguUEkgLyAyKSxcbiAgICAgIHByb3AoJ3dhbGwtYXJ0LWZyYW1lJywgLTEwLjQsIC0yLCBNYXRoLlBJIC8gMiksIHByb3AoJ3dhbGwtYXJ0LWZyYW1lJywgMTAuNCwgLTIsIC1NYXRoLlBJIC8gMiksXG4gICAgICBwcm9wKCdsYW1wLWZsb29yJywgLTcsIDcpLCBwcm9wKCdsYW1wLWZsb29yJywgNywgNyksXG4gICAgICBwcm9wKCdwbGFudC1mZXJuJywgLTksIDkpLCBwcm9wKCdwbGFudC1mZXJuJywgOSwgOSksIHByb3AoJ3J1Zy13b29sJywgMCwgNSwgMCwgMS42KSxcbiAgICBdLFxuICAgIGludGVyYWN0aXZlczogW1xuICAgICAgeyBrZXk6ICdxdWFydGVyOmdhdGUnLCBraW5kOiAnZG9vcicsIGFjdGlvbjogJ29wZW4nLCBsYWJlbDogJ1F1YXJ0ZXIgZ2F0ZScsIHBvc2l0aW9uOiB7IHg6IDAsIHk6IDAsIHo6IDExLjcgfSwgYXNzZXRJZDogJ2Rvb3Itb2FrJyB9LFxuICAgICAgeyBrZXk6ICdxdWFydGVyOnBsYXF1ZS1zdGFuZCcsIGtpbmQ6ICdpbmZvX2Rpc3BsYXknLCBhY3Rpb246ICdyZWFkJywgbGFiZWw6ICdIZXJpdGFnZSBwbGFxdWUnLCBwb3NpdGlvbjogeyB4OiAtNiwgeTogMCwgejogOCB9LCBhc3NldElkOiAna2lvc2stZGlzcGxheScgfSxcbiAgICAgIHsga2V5OiAncXVhcnRlcjpzcXVhcmUtYmVuY2gnLCBraW5kOiAnYmVuY2gnLCBhY3Rpb246ICdzaXQnLCBsYWJlbDogJ1NxdWFyZSBiZW5jaCcsIHBvc2l0aW9uOiB7IHg6IDAsIHk6IDAsIHo6IDYgfSwgYXNzZXRJZDogJ2JlbmNoLXBhcmsnIH0sXG4gICAgICB7IGtleTogJ3F1YXJ0ZXI6bGFtcGxpZ2h0Jywga2luZDogJ3N0cmVldGxpZ2h0JywgYWN0aW9uOiAndG9nZ2xlJywgbGFiZWw6ICdTcXVhcmUgbGFtcGxpZ2h0JywgcG9zaXRpb246IHsgeDogOCwgeTogMCwgejogMCB9LCBhc3NldElkOiAnbGFtcC1mbG9vcicgfSxcbiAgICBdLFxuICAgIHNwYXduOiB7IHg6IDAsIHk6IDEuNiwgejogOS41IH0sXG4gIH0sXG4gIHtcbiAgICBkZXN0aW5hdGlvbklkOiAnY29uY2VydC12ZW51ZXMnLFxuICAgIG5hbWU6ICdDb25jZXJ0IFZlbnVlcycsXG4gICAgc3R5bGU6ICdhdGVsaWVyJyxcbiAgICBkZXNjcmlwdGlvbjogJ0Egc3RhZ2UgaGFsbCB3aXRoIGEgZ3JhbmQgcGlhbm8sIGxpZ2h0aW5nIGRlc2sgYW5kIGEgbGlzdGVuaW5nIGxvdW5nZS4nLFxuICAgIHNpemU6IHsgd2lkdGg6IDIwLCBkZXB0aDogMjQsIGhlaWdodDogNyB9LFxuICAgIHBhbGV0dGU6IHsgZmxvb3I6IDB4MmEyNDMzLCB3YWxsOiAweDNhMzQ0NywgY2VpbGluZzogMHgxZjFjMjgsIGFjY2VudDogMHg3ZDVmZmYsIGxpZ2h0OiAweGI4OWZmZiB9LFxuICAgIHByb3BzOiBbXG4gICAgICBwcm9wKCd0aGVhdHJlLXN0YWdlJywgMCwgLTcpLFxuICAgICAgcHJvcCgncGlhbm8tZ3JhbmQnLCAtNiwgLTMpLFxuICAgICAgcHJvcCgnc2NyZWVuLWRpc3BsYXknLCA4LCAtOCwgTWF0aC5QSSAvIDIpLFxuICAgICAgcHJvcCgnc3Rvb2wtcm91bmQnLCAtNCwgNCksIHByb3AoJ3N0b29sLXJvdW5kJywgMCwgNCksIHByb3AoJ3N0b29sLXJvdW5kJywgNCwgNCksXG4gICAgICBwcm9wKCdjb3VudGVyLW1hcmJsZScsIDcsIDgsIE1hdGguUEkgLyAyKSxcbiAgICAgIHByb3AoJ3BsYW50LXBhbG0nLCAtOCwgOSksIHByb3AoJ3BsYW50LXBhbG0nLCA4LCA5KSxcbiAgICAgIHByb3AoJ2xhbXAtcGVuZGFudCcsIC00LCAtMiksIHByb3AoJ2xhbXAtcGVuZGFudCcsIDQsIC0yKSwgcHJvcCgnbGFtcC1wZW5kYW50JywgMCwgNSksXG4gICAgXSxcbiAgICBpbnRlcmFjdGl2ZXM6IFtcbiAgICAgIHsga2V5OiAnY29uY2VydDpoYWxsLWRvb3InLCBraW5kOiAnZG9vcicsIGFjdGlvbjogJ29wZW4nLCBsYWJlbDogJ0NvbmNlcnQgaGFsbCBkb29ycycsIHBvc2l0aW9uOiB7IHg6IDAsIHk6IDAsIHo6IDExLjcgfSwgYXNzZXRJZDogJ2Rvb3Itb2FrJyB9LFxuICAgICAgeyBrZXk6ICdjb25jZXJ0OmJveC1vZmZpY2UnLCBraW5kOiAnaW5mb19kaXNwbGF5JywgYWN0aW9uOiAncmVhZCcsIGxhYmVsOiAnQm94IG9mZmljZScsIHBvc2l0aW9uOiB7IHg6IC01LCB5OiAwLCB6OiA5IH0sIGFzc2V0SWQ6ICdraW9zay1kaXNwbGF5JyB9LFxuICAgICAgeyBrZXk6ICdjb25jZXJ0Omxpc3RlbmluZy1iZW5jaCcsIGtpbmQ6ICdiZW5jaCcsIGFjdGlvbjogJ3NpdCcsIGxhYmVsOiAnTGlzdGVuaW5nIHNlYXQnLCBwb3NpdGlvbjogeyB4OiAwLCB5OiAwLCB6OiAyIH0sIGFzc2V0SWQ6ICdiZW5jaC1wYXJrJyB9LFxuICAgICAgeyBrZXk6ICdjb25jZXJ0OnN0YWdlLWxpZ2h0cycsIGtpbmQ6ICdzdHJlZXRsaWdodCcsIGFjdGlvbjogJ3RvZ2dsZScsIGxhYmVsOiAnU3RhZ2UgbGlnaHRpbmcnLCBwb3NpdGlvbjogeyB4OiA2LCB5OiAwLCB6OiA0IH0sIGFzc2V0SWQ6ICdsYW1wLWZsb29yJyB9LFxuICAgIF0sXG4gICAgc3Bhd246IHsgeDogMCwgeTogMS42LCB6OiA5LjUgfSxcbiAgfSxcbiAge1xuICAgIGRlc3RpbmF0aW9uSWQ6ICd0aGVhdHJlcycsXG4gICAgbmFtZTogJ1RoZWF0cmVzJyxcbiAgICBzdHlsZTogJ2dhbGxlcnknLFxuICAgIGRlc2NyaXB0aW9uOiAnQSB2ZWx2ZXQgdGhlYXRyZSB3aXRoIGEgZm95ZXIgYm94IG9mZmljZSwgcHJvZ3JhbW1lIHN0YW5kcyBhbmQgb3JjaGVzdHJhIHNlYXRzLicsXG4gICAgc2l6ZTogeyB3aWR0aDogMTgsIGRlcHRoOiAyMiwgaGVpZ2h0OiA2LjUgfSxcbiAgICBwYWxldHRlOiB7IGZsb29yOiAweDRhMmEyYSwgd2FsbDogMHg2YTNhM2EsIGNlaWxpbmc6IDB4M2EyMDIwLCBhY2NlbnQ6IDB4ZDhiOThhLCBsaWdodDogMHhmZmQ4YjAgfSxcbiAgICBwcm9wczogW1xuICAgICAgcHJvcCgndGhlYXRyZS1zdGFnZScsIDAsIC03KSxcbiAgICAgIHByb3AoJ2FybWNoYWlyLWxpbmVuJywgLTQsIDIsIDApLCBwcm9wKCdhcm1jaGFpci1saW5lbicsIDAsIDIsIDApLCBwcm9wKCdhcm1jaGFpci1saW5lbicsIDQsIDIsIDApLFxuICAgICAgcHJvcCgnd2FsbC1hcnQtZnJhbWUnLCAtOC40LCAtMiwgTWF0aC5QSSAvIDIpLCBwcm9wKCd3YWxsLWFydC1mcmFtZScsIDguNCwgLTIsIC1NYXRoLlBJIC8gMiksXG4gICAgICBwcm9wKCdjb3VudGVyLW1hcmJsZScsIC01LCA4LCBNYXRoLlBJIC8gMiksXG4gICAgICBwcm9wKCdwbGFudC1mZXJuJywgLTcsIDkpLCBwcm9wKCdwbGFudC1mZXJuJywgNywgOSksXG4gICAgICBwcm9wKCdsYW1wLXBlbmRhbnQnLCAwLCAtMiksIHByb3AoJ2xhbXAtcGVuZGFudCcsIDAsIDQpLCBwcm9wKCdydWctd29vbCcsIDAsIDIsIDAsIDIpLFxuICAgIF0sXG4gICAgaW50ZXJhY3RpdmVzOiBbXG4gICAgICB7IGtleTogJ3RoZWF0cmVzOmZveWVyLWRvb3InLCBraW5kOiAnZG9vcicsIGFjdGlvbjogJ29wZW4nLCBsYWJlbDogJ0ZveWVyIGRvb3JzJywgcG9zaXRpb246IHsgeDogMCwgeTogMCwgejogMTAuNyB9LCBhc3NldElkOiAnZG9vci1vYWsnIH0sXG4gICAgICB7IGtleTogJ3RoZWF0cmVzOnByb2dyYW1tZS1zdGFuZCcsIGtpbmQ6ICdpbmZvX2Rpc3BsYXknLCBhY3Rpb246ICdyZWFkJywgbGFiZWw6ICdQcm9ncmFtbWUgc3RhbmQnLCBwb3NpdGlvbjogeyB4OiA1LCB5OiAwLCB6OiA3IH0sIGFzc2V0SWQ6ICdraW9zay1kaXNwbGF5JyB9LFxuICAgICAgeyBrZXk6ICd0aGVhdHJlczpvcmNoZXN0cmEtc2VhdCcsIGtpbmQ6ICdiZW5jaCcsIGFjdGlvbjogJ3NpdCcsIGxhYmVsOiAnT3JjaGVzdHJhIHNlYXQnLCBwb3NpdGlvbjogeyB4OiAyLCB5OiAwLCB6OiAzIH0sIGFzc2V0SWQ6ICdiZW5jaC1wYXJrJyB9LFxuICAgICAgeyBrZXk6ICd0aGVhdHJlczpzdGFnZS1saWdodCcsIGtpbmQ6ICdzdHJlZXRsaWdodCcsIGFjdGlvbjogJ3RvZ2dsZScsIGxhYmVsOiAnU3RhZ2UgbGlnaHRpbmcnLCBwb3NpdGlvbjogeyB4OiAtNiwgeTogMCwgejogNSB9LCBhc3NldElkOiAnbGFtcC1mbG9vcicgfSxcbiAgICBdLFxuICAgIHNwYXduOiB7IHg6IDAsIHk6IDEuNiwgejogOSB9LFxuICB9LFxuICB7XG4gICAgZGVzdGluYXRpb25JZDogJ2N1bHR1cmFsLWZlc3RpdmFscycsXG4gICAgbmFtZTogJ0N1bHR1cmFsIEZlc3RpdmFscycsXG4gICAgc3R5bGU6ICdsb3VuZ2UnLFxuICAgIGRlc2NyaXB0aW9uOiAnQSBsYW50ZXJuLWxpdCBmZXN0aXZhbCBncm91bmQgd2l0aCBmb29kIHN0YWxscywgcGljbmljIHRhYmxlcyBhbmQgYSBwcm9ncmFtbWUga2lvc2suJyxcbiAgICBzaXplOiB7IHdpZHRoOiAyMiwgZGVwdGg6IDI0LCBoZWlnaHQ6IDYgfSxcbiAgICBwYWxldHRlOiB7IGZsb29yOiAweDhhNmY1Miwgd2FsbDogMHhkOGI5OGEsIGNlaWxpbmc6IDB4YzhhODc4LCBhY2NlbnQ6IDB4ZTg2YTVhLCBsaWdodDogMHhmZmUwYjAgfSxcbiAgICBwcm9wczogW1xuICAgICAgcHJvcCgnZmVzdGl2YWwtbGFudGVybicsIC03LCAtNiksIHByb3AoJ2Zlc3RpdmFsLWxhbnRlcm4nLCAwLCAtNiksIHByb3AoJ2Zlc3RpdmFsLWxhbnRlcm4nLCA3LCAtNiksXG4gICAgICBwcm9wKCdmZXN0aXZhbC1sYW50ZXJuJywgLTcsIDQpLCBwcm9wKCdmZXN0aXZhbC1sYW50ZXJuJywgNywgNCksXG4gICAgICBwcm9wKCdtYXJrZXQtc3RhbGwnLCAtNSwgMCksIHByb3AoJ21hcmtldC1zdGFsbCcsIDUsIDApLFxuICAgICAgcHJvcCgnZGluaW5nLXRhYmxlLW9haycsIDAsIDYpLCBwcm9wKCdzdG9vbC1yb3VuZCcsIC0yLCA2KSwgcHJvcCgnc3Rvb2wtcm91bmQnLCAyLCA2KSxcbiAgICAgIHByb3AoJ2JlbmNoLXBhcmsnLCAtNCwgOSwgTWF0aC5QSSksIHByb3AoJ3J1Zy13b29sJywgMCwgNiwgMCwgMS44KSwgcHJvcCgncGxhbnQtcGFsbScsIC05LCA5KSwgcHJvcCgncGxhbnQtcGFsbScsIDksIDkpLFxuICAgIF0sXG4gICAgaW50ZXJhY3RpdmVzOiBbXG4gICAgICB7IGtleTogJ2F0ZWxpZXI6ZW50cmFuY2UtZG9vcicsIGtpbmQ6ICdkb29yJywgYWN0aW9uOiAnb3BlbicsIGxhYmVsOiAnV29ya3Nob3AgZG9vcnMnLCBwb3NpdGlvbjogeyB4OiAwLCB5OiAwLCB6OiAxMC43IH0sIGFzc2V0SWQ6ICdkb29yLW9haycgfSxcbiAgICAgIHsga2V5OiAnYXRlbGllcjpwcmljZS1ib29rJywga2luZDogJ2luZm9fZGlzcGxheScsIGFjdGlvbjogJ3JlYWQnLCBsYWJlbDogJ0NvbGxlY3Rpb24gY2F0YWxvZ3VlJywgcG9zaXRpb246IHsgeDogOCwgeTogMCwgejogOCB9LCBhc3NldElkOiAna2lvc2stZGlzcGxheScgfSxcbiAgICAgIHsga2V5OiAnYXRlbGllcjp0cnktY2hhaXInLCBraW5kOiAnZnVybml0dXJlJywgYWN0aW9uOiAnc2l0JywgbGFiZWw6ICdUcnkgdGhlIGFybWNoYWlyJywgcG9zaXRpb246IHsgeDogMCwgeTogMCwgejogNS41IH0sIGFzc2V0SWQ6ICdhcm1jaGFpci1saW5lbicgfSxcbiAgICAgIHsga2V5OiAnYXRlbGllcjpzaG93cm9vbS1saWdodCcsIGtpbmQ6ICdzdHJlZXRsaWdodCcsIGFjdGlvbjogJ3RvZ2dsZScsIGxhYmVsOiAnU2hvd3Jvb20gbGlnaHQnLCBwb3NpdGlvbjogeyB4OiAtOCwgeTogMCwgejogOCB9LCBhc3NldElkOiAnbGFtcC1mbG9vcicgfSxcbiAgICBdLFxuICAgIHNwYXduOiB7IHg6IDAsIHk6IDEuNiwgejogOC41IH0sXG4gIH0sXG5dXG5cbmNvbnN0IFZFTlVFX0lOREVYID0gbmV3IE1hcChWRU5VRV9CTFVFUFJJTlRTLm1hcCh2ZW51ZSA9PiBbdmVudWUuZGVzdGluYXRpb25JZCwgdmVudWVdKSlcblxuLyoqIENyZWF0b3ItcHVibGlzaGVkIHZlbnVlcyByZWdpc3RlcmVkIGF0IHJ1bnRpbWUgKHNlc3Npb24tc2NvcGVkKS4gKi9cbmNvbnN0IERZTkFNSUNfQkxVRVBSSU5UUyA9IG5ldyBNYXA8c3RyaW5nLCBWZW51ZUJsdWVwcmludD4oKVxuXG5leHBvcnQgZnVuY3Rpb24gcmVnaXN0ZXJEeW5hbWljQmx1ZXByaW50KGJsdWVwcmludDogVmVudWVCbHVlcHJpbnQpOiB2b2lkIHtcbiAgRFlOQU1JQ19CTFVFUFJJTlRTLnNldChibHVlcHJpbnQuZGVzdGluYXRpb25JZCwgYmx1ZXByaW50KVxufVxuXG5leHBvcnQgaW50ZXJmYWNlIENyZWF0aW9uU2NlbmVMaWtlIHtcbiAgdGhlbWU/OiBzdHJpbmdcbiAgb2JqZWN0cz86IEFycmF5PHtcbiAgICBhc3NldF9pZD86IHN0cmluZ1xuICAgIHBvc2l0aW9uPzogeyB4PzogbnVtYmVyOyB5PzogbnVtYmVyOyB6PzogbnVtYmVyIH1cbiAgICByb3RhdGlvbj86IHsgeD86IG51bWJlcjsgeT86IG51bWJlcjsgej86IG51bWJlciB9XG4gICAgc2NhbGU/OiB7IHg/OiBudW1iZXI7IHk/OiBudW1iZXI7IHo/OiBudW1iZXIgfVxuICB9PlxufVxuXG4vKipcbiAqIFN5bnRoZXNpemUgYW4gZXhwbG9yYWJsZSBibHVlcHJpbnQgZnJvbSBhIFN0dWRpbyBjcmVhdGlvbiBzY2VuZTogb2JqZWN0c1xuICogYmVjb21lIHByb3BzIChjZW50cmVkIG9uIHRoZWlyIGJvdW5kcywgY2xhbXBlZCBpbnNpZGUgdGhlIHJvb20pLCB3aXRoIGFcbiAqIHN0YW5kYXJkIGVudHJhbmNlIGRvb3IgYW5kIHNwYXduLiBVbmtub3duIGFzc2V0IGlkcyBnZXQgdGhlIGxhYmVsbGVkXG4gKiBzdGFuZC1pbiBmcm9tIGNyZWF0ZUFzc2V0TWVzaCwgbWF0Y2hpbmcgZWRpdG9yIHJlbmRlcmluZy5cbiAqL1xuZXhwb3J0IGZ1bmN0aW9uIGJsdWVwcmludEZyb21DcmVhdGlvblNjZW5lKFxuICBkZXN0aW5hdGlvbklkOiBzdHJpbmcsXG4gIG5hbWU6IHN0cmluZyxcbiAgZGF0YTogQ3JlYXRpb25TY2VuZUxpa2UgfCB1bmRlZmluZWQgfCBudWxsLFxuKTogVmVudWVCbHVlcHJpbnQge1xuICBjb25zdCBvYmplY3RzID0gQXJyYXkuaXNBcnJheShkYXRhPy5vYmplY3RzKSA/IGRhdGEub2JqZWN0cyA6IFtdXG4gIGNvbnN0IG51bSA9ICh2OiB1bmtub3duLCBmYWxsYmFjayA9IDApID0+ICh0eXBlb2YgdiA9PT0gJ251bWJlcicgJiYgTnVtYmVyLmlzRmluaXRlKHYpID8gdiA6IGZhbGxiYWNrKVxuICBjb25zdCB4cyA9IG9iamVjdHMubWFwKG8gPT4gbnVtKG8ucG9zaXRpb24/LngpKVxuICBjb25zdCB6cyA9IG9iamVjdHMubWFwKG8gPT4gbnVtKG8ucG9zaXRpb24/LnopKVxuICBjb25zdCB3aWR0aCA9IG9iamVjdHMubGVuZ3RoXG4gICAgPyBNYXRoLm1heCgxMCwgTWF0aC5taW4oMjQsIE1hdGguY2VpbCgoTWF0aC5tYXgoLi4ueHMpIC0gTWF0aC5taW4oLi4ueHMpKSArIDgpKSlcbiAgICA6IDE0XG4gIGNvbnN0IGRlcHRoID0gb2JqZWN0cy5sZW5ndGhcbiAgICA/IE1hdGgubWF4KDEwLCBNYXRoLm1pbigyNCwgTWF0aC5jZWlsKChNYXRoLm1heCguLi56cykgLSBNYXRoLm1pbiguLi56cykpICsgOCkpKVxuICAgIDogMTZcbiAgY29uc3QgY3ggPSBvYmplY3RzLmxlbmd0aCA/IChNYXRoLm1heCguLi54cykgKyBNYXRoLm1pbiguLi54cykpIC8gMiA6IDBcbiAgY29uc3QgY3ogPSBvYmplY3RzLmxlbmd0aCA/IChNYXRoLm1heCguLi56cykgKyBNYXRoLm1pbiguLi56cykpIC8gMiA6IDBcbiAgY29uc3QgY2xhbXBYID0gKHg6IG51bWJlcikgPT4gTWF0aC5tYXgoLXdpZHRoIC8gMiArIDEsIE1hdGgubWluKHdpZHRoIC8gMiAtIDEsIHgpKVxuICBjb25zdCBjbGFtcFogPSAoejogbnVtYmVyKSA9PiBNYXRoLm1heCgtZGVwdGggLyAyICsgMSwgTWF0aC5taW4oZGVwdGggLyAyIC0gMSwgeikpXG4gIGNvbnN0IHByb3BzOiBWZW51ZVByb3BbXSA9IG9iamVjdHMubWFwKG8gPT4gKHtcbiAgICBhc3NldElkOiBTdHJpbmcoby5hc3NldF9pZCB8fCAnb2JqZWN0JyksXG4gICAgcG9zaXRpb246IHtcbiAgICAgIHg6IGNsYW1wWChudW0oby5wb3NpdGlvbj8ueCkgLSBjeCksXG4gICAgICB5OiAwLFxuICAgICAgejogY2xhbXBaKG51bShvLnBvc2l0aW9uPy56KSAtIGN6KSxcbiAgICB9LFxuICAgIHJvdGF0aW9uWTogbnVtKG8ucm90YXRpb24/LnkpLFxuICAgIHNjYWxlOiBNYXRoLm1heCgwLjQsIE1hdGgubWluKDIuNSwgbnVtKG8uc2NhbGU/LngsIDEpIHx8IDEpKSxcbiAgfSkpXG4gIHJldHVybiB7XG4gICAgZGVzdGluYXRpb25JZCxcbiAgICBuYW1lOiBuYW1lIHx8ICdDcmVhdG9yIHZlbnVlJyxcbiAgICBzdHlsZTogJ2dhbGxlcnknLFxuICAgIGRlc2NyaXB0aW9uOiAnQSByZXNpZGVudC1jcmVhdGVkIHNwYWNlLCBwdWJsaXNoZWQgZnJvbSB0aGUgU3R1ZGlvLicsXG4gICAgc2l6ZTogeyB3aWR0aCwgZGVwdGgsIGhlaWdodDogNS41IH0sXG4gICAgcGFsZXR0ZTogeyBmbG9vcjogMHhkOGQyYzYsIHdhbGw6IDB4ZTllM2Q4LCBjZWlsaW5nOiAweGYyZWVlNywgYWNjZW50OiAweGIwOGQ1NywgbGlnaHQ6IDB4ZmZmMmQ4IH0sXG4gICAgcHJvcHMsXG4gICAgaW50ZXJhY3RpdmVzOiBbXG4gICAgICB7IGtleTogYCR7ZGVzdGluYXRpb25JZH06ZW50cmFuY2UtZG9vcmAsIGtpbmQ6ICdkb29yJywgYWN0aW9uOiAnb3BlbicsIGxhYmVsOiAnRW50cmFuY2UgZG9vcnMnLCBwb3NpdGlvbjogeyB4OiAwLCB5OiAwLCB6OiBkZXB0aCAvIDIgLSAwLjMgfSwgYXNzZXRJZDogJ2Rvb3Itb2FrJyB9LFxuICAgIF0sXG4gICAgc3Bhd246IHsgeDogMCwgeTogMS42LCB6OiBkZXB0aCAvIDIgLSAyLjUgfSxcbiAgfVxufVxuXG5leHBvcnQgZnVuY3Rpb24gZ2V0VmVudWVCbHVlcHJpbnQoZGVzdGluYXRpb25JZDogc3RyaW5nKTogVmVudWVCbHVlcHJpbnQgfCB1bmRlZmluZWQge1xuICByZXR1cm4gRFlOQU1JQ19CTFVFUFJJTlRTLmdldChkZXN0aW5hdGlvbklkKSA/PyBWRU5VRV9JTkRFWC5nZXQoZGVzdGluYXRpb25JZClcbn1cblxuLyoqXG4gKiBJbml0aWFsIGhlYWRpbmcgYXQgYSB2ZW51ZSBzcGF3bjogZmFjZSB0aGUgcm9vbSBjZW50cmUuIFRoZSBleHBsb3JlcidzXG4gKiBmb3J3YXJkIHZlY3RvciBpcyAoLXNpbiB5YXcsIC1jb3MgeWF3KSwgc28geWF3ID0gYXRhbjIoLWR4LCAtZHopIGFpbXMgaXQgYXRcbiAqIChkeCwgZHopIGZyb20gdGhlIHNwYXduIOKAlCBlbnRlcmluZyBmZWVscyBsaWtlIHN0ZXBwaW5nIGluIGFuZCBsb29raW5nXG4gKiBhcm91bmQsIG5vdCBzcGF3bmluZyBmYWNpbmcgYSB3YWxsLlxuICovXG5leHBvcnQgZnVuY3Rpb24gdmVudWVTcGF3bllhdyhibHVlcHJpbnQ6IFBpY2s8VmVudWVCbHVlcHJpbnQsICdzcGF3bic+KTogbnVtYmVyIHtcbiAgY29uc3QgZHggPSAwIC0gYmx1ZXByaW50LnNwYXduLnhcbiAgY29uc3QgZHogPSAwIC0gYmx1ZXByaW50LnNwYXduLnpcbiAgaWYgKGR4ID09PSAwICYmIGR6ID09PSAwKSByZXR1cm4gMFxuICByZXR1cm4gTWF0aC5hdGFuMigtZHgsIC1keilcbn1cblxuLyoqXG4gKiBTcGF3biBoZWFkaW5nIHdoZW4gYXJyaXZpbmcgZnJvbSB0aGUgc3RyZWV0OiBtb3N0bHkgZmFjaW5nIHRoZSByb29tLCBidXRcbiAqIGtlZXBpbmcgYSBzaGFyZSBvZiB0aGUgcGxheWVyJ3MgYXBwcm9hY2ggaGVhZGluZyBzbyB3YWxraW5nIHRocm91Z2ggdGhlXG4gKiBkb29yd2F5IGRvZXMgbm90IHNuYXAgdGhlIHZpZXcuIFdpdGhvdXQgYW4gZW50cnkgaGVhZGluZyB0aGlzIGlzIGV4YWN0bHlcbiAqIGB2ZW51ZVNwYXduWWF3YC5cbiAqL1xuLyoqXG4gKiBXaGVyZSBhIGhvc3RlZCB2ZW51ZSBjZWxsIHNpdHMgaW4gdGhlIGNpdHkgc2NlbmUgZm9yIGEgc3RyZWV0IGVudHJhbmNlLlxuICpcbiAqIFRoZSB2ZW51ZSBzaGVsbCdzIGZyb250IHdhbGwgKGxvY2FsICt6LCB3aXRoIHRoZSBlbnRyYW5jZSBnYXApIGxhbmRzIGp1c3RcbiAqIGJlaGluZCB0aGUgZW50cmFuY2UgcGFkJ3MgZG9vcmZyYW1lLCBzbyB0aGUgc3Bhd24g4oCUIGEgZmV3IG1ldHJlcyBpbnNpZGUgdGhlXG4gKiBmcm9udCB3YWxsIOKAlCBpcyBpbW1lZGlhdGVseSBpbnNpZGUgdGhlIHRocmVzaG9sZCB0aGUgcGxheWVyIHdhbGtlZCB1cCB0by5cbiAqIFRoZSBjZWxsIGlzIGxpZnRlZCBzbGlnaHRseSBzbyB0aGUgdmVudWUgZmxvb3IgKHRvcCBhdCBsb2NhbCB5PTApIGNsZWFyc1xuICogdGhlIHN0cmVldCBzbGFicyAodG9wcyBhdCB54omIMC4xMikgaXQgbm93IHN0YW5kcyBvbjsgdGhlIGVudHJ5IGZhZGUgaGlkZXNcbiAqIHRoZSBzbWFsbCB0aHJlc2hvbGQgc3RlcC4gU2ltdWxhdGlvbiBzdGF5cyB2ZW51ZS1sb2NhbCB1bmRlciB0aGUgY2VsbCByb290LlxuICovXG5leHBvcnQgY29uc3QgVkVOVUVfQ0VMTF9GUk9OVF9HQVAgPSAxLjRcbmV4cG9ydCBjb25zdCBWRU5VRV9DRUxMX1kgPSAwLjNcblxuZXhwb3J0IGZ1bmN0aW9uIHZlbnVlQ2VsbFBsYWNlbWVudChcbiAgZW50cmFuY2U6IHsgeDogbnVtYmVyOyB6OiBudW1iZXIgfSxcbiAgc2l6ZTogUGljazxWZW51ZUJsdWVwcmludFsnc2l6ZSddLCAnZGVwdGgnPixcbik6IHsgeDogbnVtYmVyOyB5OiBudW1iZXI7IHo6IG51bWJlciB9IHtcbiAgcmV0dXJuIHtcbiAgICB4OiBlbnRyYW5jZS54LFxuICAgIHk6IFZFTlVFX0NFTExfWSxcbiAgICB6OiBlbnRyYW5jZS56IC0gc2l6ZS5kZXB0aCAvIDIgLSBWRU5VRV9DRUxMX0ZST05UX0dBUCxcbiAgfVxufVxuXG4vKipcbiAqIFN0cmVldC1zcGFjZSB3YWxsIGNvbGxpZGVycyBmb3IgYSB2ZW51ZSBzaGVsbCBhdCBpdHMgZW50cmFuY2UsIHNvIHRoZVxuICogc3RyZWFtZWQtaW4gcHJldmlldyBidWlsZGluZyBpcyBzb2xpZCB3aGlsZSBhcHByb2FjaGluZyAodGhlIGVudHJhbmNlIGdhcFxuICogc3RheXMgb3BlbikuIE1pcnJvcnMgdGhlIHNoZWxsJ3MgZnJvbnQvYmFjay9zaWRlIHdhbGwgc2VnbWVudHMuXG4gKi9cbmV4cG9ydCBmdW5jdGlvbiB2ZW51ZVNoZWxsV29ybGRDb2xsaWRlcnMoXG4gIGJsdWVwcmludDogVmVudWVCbHVlcHJpbnQsXG4gIGVudHJhbmNlOiB7IHg6IG51bWJlcjsgejogbnVtYmVyIH0sXG4pOiBXYWxsQ29sbGlkZXJbXSB7XG4gIGNvbnN0IHsgd2lkdGgsIGRlcHRoIH0gPSBibHVlcHJpbnQuc2l6ZVxuICBjb25zdCBwbGFjZW1lbnQgPSB2ZW51ZUNlbGxQbGFjZW1lbnQoZW50cmFuY2UsIGJsdWVwcmludC5zaXplKVxuICBjb25zdCBoYWxmR2FwID0gMS44XG4gIGNvbnN0IHNlZ21lbnRzOiBBcnJheTxbbnVtYmVyLCBudW1iZXIsIG51bWJlciwgbnVtYmVyXT4gPSBbXG4gICAgWy13aWR0aCAvIDIsIC1kZXB0aCAvIDIsIHdpZHRoIC8gMiwgLWRlcHRoIC8gMl0sXG4gICAgWy13aWR0aCAvIDIsIC1kZXB0aCAvIDIsIC13aWR0aCAvIDIsIGRlcHRoIC8gMl0sXG4gICAgW3dpZHRoIC8gMiwgLWRlcHRoIC8gMiwgd2lkdGggLyAyLCBkZXB0aCAvIDJdLFxuICAgIFstd2lkdGggLyAyLCBkZXB0aCAvIDIsIC1oYWxmR2FwLCBkZXB0aCAvIDJdLFxuICAgIFtoYWxmR2FwLCBkZXB0aCAvIDIsIHdpZHRoIC8gMiwgZGVwdGggLyAyXSxcbiAgXVxuICByZXR1cm4gc2VnbWVudHMubWFwKChbYXgsIGF6LCBieCwgYnpdKSA9PiAoe1xuICAgIGF4OiBwbGFjZW1lbnQueCArIGF4LCBhejogcGxhY2VtZW50LnogKyBheiwgYng6IHBsYWNlbWVudC54ICsgYngsIGJ6OiBwbGFjZW1lbnQueiArIGJ6LCByOiAwLjE2LFxuICB9KSlcbn1cblxuZXhwb3J0IGZ1bmN0aW9uIHZlbnVlRW50cnlZYXcoYmx1ZXByaW50OiBQaWNrPFZlbnVlQmx1ZXByaW50LCAnc3Bhd24nPiwgZW50cnlZYXc/OiBudW1iZXIgfCBudWxsKTogbnVtYmVyIHtcbiAgY29uc3QgY2VudHJlID0gdmVudWVTcGF3bllhdyhibHVlcHJpbnQpXG4gIGlmIChlbnRyeVlhdyA9PT0gdW5kZWZpbmVkIHx8IGVudHJ5WWF3ID09PSBudWxsIHx8ICFOdW1iZXIuaXNGaW5pdGUoZW50cnlZYXcpKSByZXR1cm4gY2VudHJlXG4gIGNvbnN0IFRXT19QSSA9IE1hdGguUEkgKiAyXG4gIGxldCBkZWx0YSA9IChlbnRyeVlhdyAtIGNlbnRyZSkgJSBUV09fUElcbiAgaWYgKGRlbHRhID4gTWF0aC5QSSkgZGVsdGEgLT0gVFdPX1BJXG4gIGlmIChkZWx0YSA8IC1NYXRoLlBJKSBkZWx0YSArPSBUV09fUElcbiAgcmV0dXJuIGNlbnRyZSArIGRlbHRhICogMC4zNVxufVxuXG5leHBvcnQgZnVuY3Rpb24gdmVudWVEZXN0aW5hdGlvbklkcygpOiBzdHJpbmdbXSB7XG4gIHJldHVybiBWRU5VRV9CTFVFUFJJTlRTLm1hcCh2ZW51ZSA9PiB2ZW51ZS5kZXN0aW5hdGlvbklkKVxufVxuXG4vLyDilIDilIAgU2hhcmVkIHByb2NlZHVyYWwgYXNzZXQgZmFjdG9yeSDilIDilIDilIDilIDilIDilIDilIDilIDilIDilIDilIDilIDilIDilIDilIDilIDilIDilIDilIDilIDilIDilIDilIDilIDilIDilIDilIDilIDilIDilIDilIDilIDilIDilIDilIDilIDilIDilIDilIDilIDilIBcblxuY29uc3QgbWF0ZXJpYWwgPSAoY29sb3I6IG51bWJlciwgb3B0aW9uczogVEhSRUUuTWVzaFN0YW5kYXJkTWF0ZXJpYWxQYXJhbWV0ZXJzID0ge30pID0+XG4gIG5ldyBUSFJFRS5NZXNoU3RhbmRhcmRNYXRlcmlhbCh7IGNvbG9yLCByb3VnaG5lc3M6IDAuNzgsIG1ldGFsbmVzczogMC4wNCwgLi4ub3B0aW9ucyB9KVxuXG5mdW5jdGlvbiBib3hNZXNoKHdpZHRoOiBudW1iZXIsIGhlaWdodDogbnVtYmVyLCBkZXB0aDogbnVtYmVyLCBtYXQ6IFRIUkVFLk1hdGVyaWFsLCB4ID0gMCwgeSA9IDAsIHogPSAwKTogVEhSRUUuTWVzaCB7XG4gIGNvbnN0IG1lc2ggPSBuZXcgVEhSRUUuTWVzaChuZXcgVEhSRUUuQm94R2VvbWV0cnkod2lkdGgsIGhlaWdodCwgZGVwdGgpLCBtYXQpXG4gIG1lc2gucG9zaXRpb24uc2V0KHgsIHksIHopXG4gIG1lc2guY2FzdFNoYWRvdyA9IHRydWVcbiAgbWVzaC5yZWNlaXZlU2hhZG93ID0gdHJ1ZVxuICByZXR1cm4gbWVzaFxufVxuXG5mdW5jdGlvbiBjeWxpbmRlck1lc2gocmFkaXVzOiBudW1iZXIsIGhlaWdodDogbnVtYmVyLCBtYXQ6IFRIUkVFLk1hdGVyaWFsLCB4ID0gMCwgeSA9IDAsIHogPSAwLCBzZWdtZW50cyA9IDE2KTogVEhSRUUuTWVzaCB7XG4gIGNvbnN0IG1lc2ggPSBuZXcgVEhSRUUuTWVzaChuZXcgVEhSRUUuQ3lsaW5kZXJHZW9tZXRyeShyYWRpdXMsIHJhZGl1cywgaGVpZ2h0LCBzZWdtZW50cyksIG1hdClcbiAgbWVzaC5wb3NpdGlvbi5zZXQoeCwgeSwgeilcbiAgbWVzaC5jYXN0U2hhZG93ID0gdHJ1ZVxuICByZXR1cm4gbWVzaFxufVxuXG5mdW5jdGlvbiBzcGhlcmVNZXNoKHJhZGl1czogbnVtYmVyLCBtYXQ6IFRIUkVFLk1hdGVyaWFsLCB4ID0gMCwgeSA9IDAsIHogPSAwLCBkZXRhaWwgPSAxNik6IFRIUkVFLk1lc2gge1xuICBjb25zdCBtZXNoID0gbmV3IFRIUkVFLk1lc2gobmV3IFRIUkVFLlNwaGVyZUdlb21ldHJ5KHJhZGl1cywgZGV0YWlsLCBkZXRhaWwpLCBtYXQpXG4gIG1lc2gucG9zaXRpb24uc2V0KHgsIHksIHopXG4gIHJldHVybiBtZXNoXG59XG5cbi8qKiBGb290cHJpbnQgcmFkaXVzIHVzZWQgZm9yIHdhbGsgY29sbGlzaW9uLiAqL1xuZXhwb3J0IGNvbnN0IEFTU0VUX0NPTExJU0lPTl9SQURJVVM6IFJlY29yZDxzdHJpbmcsIG51bWJlcj4gPSB7XG4gICdzb2ZhLW1vZGVybic6IDAuOSwgJ2FybWNoYWlyLWxpbmVuJzogMC41LCAnZGluaW5nLXRhYmxlLW9hayc6IDAuOSwgJ2JlZC1wbGF0Zm9ybSc6IDEuMSxcbiAgJ2xhbXAtZmxvb3InOiAwLjI1LCAnbGFtcC1wZW5kYW50JzogMCwgJ3J1Zy13b29sJzogMCwgJ3BsYW50LXBhbG0nOiAwLjQsICdwbGFudC1mZXJuJzogMC4zNSxcbiAgJ3dhbGwtYXJ0LWZyYW1lJzogMCwgJ3NoZWxmLWJvb2tzJzogMC41LCAnY291bnRlci1tYXJibGUnOiAwLjgsICd3aW5kb3ctdGFsbCc6IDAsICdkb29yLW9hayc6IDAsXG4gICdmb3VudGFpbi1zdG9uZSc6IDEuMSwgJ2JlbmNoLXBhcmsnOiAwLjYsICdjb2x1bW4tbWFyYmxlJzogMC41LCAncGVkZXN0YWwtbWFyYmxlJzogMC40LFxuICAnc2N1bHB0dXJlLW9yYic6IDAsICdwbGFudGVyLXRhbGwnOiAwLjUsICdyZWNlcHRpb24tZGVzayc6IDEuMCwgJ3ZlbHZldC1yb3BlJzogMC41LFxuICAncG9vbC13YXRlcic6IDAsICdsb3VuZ2VyJzogMC43LCAnY2FuZGxlLWNsdXN0ZXInOiAwLjMsICd3b3JrYmVuY2gtYXRlbGllcic6IDAuOSxcbiAgJ2ZhYnJpYy1yb2xsJzogMC40LCAnc3Rvb2wtcm91bmQnOiAwLjMsICdzY3JlZW4tZGlzcGxheSc6IDAuNCwgJ2tpb3NrLWRpc3BsYXknOiAwLjQsXG4gICdkaXNwbGF5LXZpdHJpbmUnOiAwLjUsICdib29rLXN0YWNrJzogMC4yNSwgJ2FyY2FkZS1jYWJpbmV0JzogMC41LCAnZ2xhc3Nob3VzZS1iZWQnOiAxLjAsXG4gICdoYXJib3ItYm9hdCc6IDEuMCwgJ2ZpcmVwbGFjZS1zdG9uZSc6IDEuMSwgJ3RlY2gtdGVybWluYWwnOiAwLjQsICdtYXJrZXQtc3RhbGwnOiAxLjAsXG4gICdiZWFjaC11bWJyZWxsYSc6IDAuMywgJ2Nhcm91c2VsLWhvcnNlJzogMC41LCAnZ3ltLWVxdWlwbWVudCc6IDAuOCwgJ3BpYW5vLWdyYW5kJzogMS4xLFxuICAndGhlYXRyZS1zdGFnZSc6IDIuMiwgJ2Zlc3RpdmFsLWxhbnRlcm4nOiAwLjI1LFxufVxuXG4vKiogQnVpbGQgb25lIE9SVllORSBhc3NldCBmcm9tIHByaW1pdGl2ZSBnZW9tZXRyeS4gVW5rbm93biBpZHMgZ2V0IGEgbGFiZWxsZWQgc3RhbmQtaW4uICovXG5leHBvcnQgZnVuY3Rpb24gY3JlYXRlQXNzZXRNZXNoKGFzc2V0SWQ6IHN0cmluZyk6IFRIUkVFLk9iamVjdDNEIHtcbiAgY29uc3QgZ3JvdXAgPSBuZXcgVEhSRUUuR3JvdXAoKVxuICBncm91cC5uYW1lID0gYXNzZXRJZFxuICBzd2l0Y2ggKGFzc2V0SWQpIHtcbiAgICBjYXNlICdzb2ZhLW1vZGVybic6IHtcbiAgICAgIGNvbnN0IGZhYnJpYyA9IG1hdGVyaWFsKDB4NmY3ZjhmKVxuICAgICAgZ3JvdXAuYWRkKGJveE1lc2goMi4yLCAwLjM1LCAwLjksIGZhYnJpYywgMCwgMC4yOCwgMCkpXG4gICAgICBncm91cC5hZGQoYm94TWVzaCgyLjIsIDAuNDUsIDAuMjIsIGZhYnJpYywgMCwgMC41NSwgLTAuMzYpKVxuICAgICAgZ3JvdXAuYWRkKGJveE1lc2goMC4yMiwgMC40NSwgMC45LCBmYWJyaWMsIC0xLjAsIDAuNDUsIDApKVxuICAgICAgZ3JvdXAuYWRkKGJveE1lc2goMC4yMiwgMC40NSwgMC45LCBmYWJyaWMsIDEuMCwgMC40NSwgMCkpXG4gICAgICBncm91cC5hZGQoYm94TWVzaCgwLjksIDAuMTQsIDAuNzgsIG1hdGVyaWFsKDB4ODU5NmE2KSwgLTAuNSwgMC41LCAwLjAyKSlcbiAgICAgIGdyb3VwLmFkZChib3hNZXNoKDAuOSwgMC4xNCwgMC43OCwgbWF0ZXJpYWwoMHg4NTk2YTYpLCAwLjUsIDAuNSwgMC4wMikpXG4gICAgICBicmVha1xuICAgIH1cbiAgICBjYXNlICdhcm1jaGFpci1saW5lbic6IHtcbiAgICAgIGNvbnN0IGxpbmVuID0gbWF0ZXJpYWwoMHhjYmI5YTApXG4gICAgICBncm91cC5hZGQoYm94TWVzaCgwLjg1LCAwLjMsIDAuOCwgbGluZW4sIDAsIDAuMzIsIDApKVxuICAgICAgZ3JvdXAuYWRkKGJveE1lc2goMC44NSwgMC41NSwgMC4xNiwgbGluZW4sIDAsIDAuNjIsIC0wLjMyKSlcbiAgICAgIGdyb3VwLmFkZChib3hNZXNoKDAuMTQsIDAuNCwgMC44LCBsaW5lbiwgLTAuMzYsIDAuNDUsIDApKVxuICAgICAgZ3JvdXAuYWRkKGJveE1lc2goMC4xNCwgMC40LCAwLjgsIGxpbmVuLCAwLjM2LCAwLjQ1LCAwKSlcbiAgICAgIGJyZWFrXG4gICAgfVxuICAgIGNhc2UgJ2RpbmluZy10YWJsZS1vYWsnOiB7XG4gICAgICBjb25zdCBvYWsgPSBtYXRlcmlhbCgweDhhNWEyYilcbiAgICAgIGdyb3VwLmFkZChib3hNZXNoKDEuNiwgMC4wOSwgMC45LCBvYWssIDAsIDAuNzUsIDApKVxuICAgICAgZm9yIChjb25zdCB4IG9mIFstMC42OCwgMC42OF0pIGZvciAoY29uc3QgeiBvZiBbLTAuMzQsIDAuMzRdKSBncm91cC5hZGQoYm94TWVzaCgwLjA5LCAwLjcyLCAwLjA5LCBvYWssIHgsIDAuMzYsIHopKVxuICAgICAgYnJlYWtcbiAgICB9XG4gICAgY2FzZSAnYmVkLXBsYXRmb3JtJzoge1xuICAgICAgZ3JvdXAuYWRkKGJveE1lc2goMS44LCAwLjMsIDIuMSwgbWF0ZXJpYWwoMHg2ZDViNGIpLCAwLCAwLjIsIDApKVxuICAgICAgZ3JvdXAuYWRkKGJveE1lc2goMS43LCAwLjIyLCAyLjAsIG1hdGVyaWFsKDB4ZDhkNGNjKSwgMCwgMC40NiwgMCkpXG4gICAgICBncm91cC5hZGQoYm94TWVzaCgxLjcsIDAuMTIsIDEuMywgbWF0ZXJpYWwoMHg3ZjhmYTYpLCAwLCAwLjYsIDAuMykpXG4gICAgICBncm91cC5hZGQoYm94TWVzaCgxLjgsIDAuNzUsIDAuMTIsIG1hdGVyaWFsKDB4NmQ1YjRiKSwgMCwgMC42LCAtMS4wKSlcbiAgICAgIGJyZWFrXG4gICAgfVxuICAgIGNhc2UgJ2xhbXAtZmxvb3InOiB7XG4gICAgICBjb25zdCBtZXRhbCA9IG1hdGVyaWFsKDB4OWM4YTZhLCB7IG1ldGFsbmVzczogMC41LCByb3VnaG5lc3M6IDAuNCB9KVxuICAgICAgZ3JvdXAuYWRkKGN5bGluZGVyTWVzaCgwLjIyLCAwLjA1LCBtZXRhbCwgMCwgMC4wMywgMCkpXG4gICAgICBncm91cC5hZGQoY3lsaW5kZXJNZXNoKDAuMDM1LCAxLjYsIG1ldGFsLCAwLCAwLjgyLCAwKSlcbiAgICAgIGNvbnN0IHNoYWRlID0gbmV3IFRIUkVFLk1lc2gobmV3IFRIUkVFLkNvbmVHZW9tZXRyeSgwLjMsIDAuMzUsIDIwLCAxLCB0cnVlKSwgbWF0ZXJpYWwoMHhmMGUwYjgsIHsgZW1pc3NpdmU6IDB4ZmZkZGEwLCBlbWlzc2l2ZUludGVuc2l0eTogMC42LCBzaWRlOiBUSFJFRS5Eb3VibGVTaWRlIH0pKVxuICAgICAgc2hhZGUucG9zaXRpb24uc2V0KDAsIDEuNjgsIDApXG4gICAgICBncm91cC5hZGQoc2hhZGUpXG4gICAgICBicmVha1xuICAgIH1cbiAgICBjYXNlICdsYW1wLXBlbmRhbnQnOiB7XG4gICAgICBncm91cC5hZGQoY3lsaW5kZXJNZXNoKDAuMDIsIDAuOCwgbWF0ZXJpYWwoMHgzYTNhM2EpLCAwLCAyLjQsIDApKVxuICAgICAgY29uc3Qgc2hhZGUgPSBuZXcgVEhSRUUuTWVzaChuZXcgVEhSRUUuQ29uZUdlb21ldHJ5KDAuMzYsIDAuMzIsIDIwLCAxLCB0cnVlKSwgbWF0ZXJpYWwoMHhmNmU3YzgsIHsgZW1pc3NpdmU6IDB4ZmZkZGEwLCBlbWlzc2l2ZUludGVuc2l0eTogMC43LCBzaWRlOiBUSFJFRS5Eb3VibGVTaWRlIH0pKVxuICAgICAgc2hhZGUucG9zaXRpb24uc2V0KDAsIDEuOTUsIDApXG4gICAgICBncm91cC5hZGQoc2hhZGUpXG4gICAgICBicmVha1xuICAgIH1cbiAgICBjYXNlICdydWctd29vbCc6IHtcbiAgICAgIGNvbnN0IHJ1ZyA9IG5ldyBUSFJFRS5NZXNoKG5ldyBUSFJFRS5QbGFuZUdlb21ldHJ5KDMsIDIuMiksIG1hdGVyaWFsKDB4OWI3ZTZhLCB7IHJvdWdobmVzczogMSB9KSlcbiAgICAgIHJ1Zy5yb3RhdGlvbi54ID0gLU1hdGguUEkgLyAyXG4gICAgICBydWcucG9zaXRpb24ueSA9IDAuMDEyXG4gICAgICBncm91cC5hZGQocnVnKVxuICAgICAgYnJlYWtcbiAgICB9XG4gICAgY2FzZSAncGxhbnQtcGFsbSc6IHtcbiAgICAgIGdyb3VwLmFkZChjeWxpbmRlck1lc2goMC4zLCAwLjUsIG1hdGVyaWFsKDB4OGE2ZjUyKSwgMCwgMC4yNSwgMCkpXG4gICAgICBmb3IgKGxldCBpID0gMDsgaSA8IDY7IGkgKz0gMSkge1xuICAgICAgICBjb25zdCBsZWFmID0gYm94TWVzaCgwLjEsIDEuMSwgMC4zNiwgbWF0ZXJpYWwoMHg0ZjdhNDUpLCAwLCAxLjAsIDApXG4gICAgICAgIGxlYWYucm90YXRpb24ueiA9IE1hdGguUEkgLyAzLjJcbiAgICAgICAgbGVhZi5yb3RhdGlvbi55ID0gKGkgLyA2KSAqIE1hdGguUEkgKiAyXG4gICAgICAgIGdyb3VwLmFkZChsZWFmKVxuICAgICAgfVxuICAgICAgYnJlYWtcbiAgICB9XG4gICAgY2FzZSAncGxhbnQtZmVybic6IHtcbiAgICAgIGdyb3VwLmFkZChjeWxpbmRlck1lc2goMC4yNCwgMC4zNSwgbWF0ZXJpYWwoMHg4YTZmNTIpLCAwLCAwLjE3LCAwKSlcbiAgICAgIGZvciAobGV0IGkgPSAwOyBpIDwgNzsgaSArPSAxKSB7XG4gICAgICAgIGNvbnN0IGxlYWYgPSBib3hNZXNoKDAuMDgsIDAuNTUsIDAuMjIsIG1hdGVyaWFsKDB4NWQ4YTRmKSwgMCwgMC41NSwgMClcbiAgICAgICAgbGVhZi5yb3RhdGlvbi56ID0gTWF0aC5QSSAvIDMuNFxuICAgICAgICBsZWFmLnJvdGF0aW9uLnkgPSAoaSAvIDcpICogTWF0aC5QSSAqIDJcbiAgICAgICAgZ3JvdXAuYWRkKGxlYWYpXG4gICAgICB9XG4gICAgICBicmVha1xuICAgIH1cbiAgICBjYXNlICd3YWxsLWFydC1mcmFtZSc6IHtcbiAgICAgIGNvbnN0IGZyYW1lID0gYm94TWVzaCgxLjUsIDEuMCwgMC4wOCwgbWF0ZXJpYWwoMHg2YjRmMzIpLCAwLCAxLjcsIDApXG4gICAgICBncm91cC5hZGQoZnJhbWUpXG4gICAgICBncm91cC5hZGQoYm94TWVzaCgxLjMsIDAuODIsIDAuMDIsIG1hdGVyaWFsKDB4N2Q4ZmExKSwgMCwgMS43LCAwLjA1KSlcbiAgICAgIGdyb3VwLmFkZChib3hNZXNoKDAuNSwgMC4zLCAwLjAxNSwgbWF0ZXJpYWwoMHhkOGI5OGEpLCAtMC4yLCAxLjcsIDAuMDcpKVxuICAgICAgYnJlYWtcbiAgICB9XG4gICAgY2FzZSAnc2hlbGYtYm9va3MnOiB7XG4gICAgICBjb25zdCB3b29kID0gbWF0ZXJpYWwoMHg2YjRmMzIpXG4gICAgICBncm91cC5hZGQoYm94TWVzaCgxLjQsIDIuMCwgMC4zNSwgd29vZCwgMCwgMS4wLCAwKSlcbiAgICAgIGZvciAobGV0IGkgPSAwOyBpIDwgNDsgaSArPSAxKSBncm91cC5hZGQoYm94TWVzaCgxLjI0LCAwLjM2LCAwLjMsIG1hdGVyaWFsKFsweDdkNWE1MCwgMHg0ZjZkN2EsIDB4OGE3YTRmLCAweDVmN2E2M11baV0pLCAwLCAwLjMgKyBpICogMC40NiwgMC4wNCkpXG4gICAgICBicmVha1xuICAgIH1cbiAgICBjYXNlICdjb3VudGVyLW1hcmJsZSc6IHtcbiAgICAgIGdyb3VwLmFkZChib3hNZXNoKDIuMCwgMC45LCAwLjYsIG1hdGVyaWFsKDB4N2E2YTU4KSwgMCwgMC40NSwgMCkpXG4gICAgICBncm91cC5hZGQoYm94TWVzaCgyLjEsIDAuMDgsIDAuNywgbWF0ZXJpYWwoMHhlNGUyZGMsIHsgcm91Z2huZXNzOiAwLjMgfSksIDAsIDAuOTQsIDApKVxuICAgICAgYnJlYWtcbiAgICB9XG4gICAgY2FzZSAnd2luZG93LXRhbGwnOiB7XG4gICAgICBncm91cC5hZGQoYm94TWVzaCgxLjIsIDIuNCwgMC4wOCwgbWF0ZXJpYWwoMHhjZmQ4ZGMsIHsgdHJhbnNwYXJlbnQ6IHRydWUsIG9wYWNpdHk6IDAuNDUgfSksIDAsIDEuMywgMCkpXG4gICAgICBncm91cC5hZGQoYm94TWVzaCgxLjM1LCAwLjEsIDAuMTIsIG1hdGVyaWFsKDB4NmI1YTQyKSwgMCwgMi41NSwgMCkpXG4gICAgICBncm91cC5hZGQoYm94TWVzaCgxLjM1LCAwLjEsIDAuMTIsIG1hdGVyaWFsKDB4NmI1YTQyKSwgMCwgMC4xLCAwKSlcbiAgICAgIGJyZWFrXG4gICAgfVxuICAgIGNhc2UgJ2Rvb3Itb2FrJzoge1xuICAgICAgY29uc3QgcGl2b3QgPSBuZXcgVEhSRUUuR3JvdXAoKVxuICAgICAgcGl2b3QubmFtZSA9ICdkb29yLXBpdm90J1xuICAgICAgY29uc3QgcGFuZWwgPSBib3hNZXNoKDEuNSwgMi40LCAwLjEsIG1hdGVyaWFsKDB4N2E1NDMzKSwgMC43NSwgMS4yLCAwKVxuICAgICAgcGl2b3QuYWRkKHBhbmVsKVxuICAgICAgcGl2b3QuYWRkKHNwaGVyZU1lc2goMC4wNSwgbWF0ZXJpYWwoMHhkNGFmMzcsIHsgbWV0YWxuZXNzOiAwLjgsIHJvdWdobmVzczogMC4yIH0pLCAxLjMyLCAxLjE1LCAwLjA4KSlcbiAgICAgIGdyb3VwLmFkZChib3hNZXNoKDEuOSwgMi42LCAwLjE4LCBtYXRlcmlhbCgweDVjNDAyOCksIDAsIDEuMywgLTAuMDUpKVxuICAgICAgZ3JvdXAuYWRkKHBpdm90KVxuICAgICAgYnJlYWtcbiAgICB9XG4gICAgY2FzZSAnZm91bnRhaW4tc3RvbmUnOiB7XG4gICAgICBjb25zdCBzdG9uZSA9IG1hdGVyaWFsKDB4OWE5YTk0LCB7IHJvdWdobmVzczogMC45NSB9KVxuICAgICAgZ3JvdXAuYWRkKGN5bGluZGVyTWVzaCgxLjAsIDAuMzUsIHN0b25lLCAwLCAwLjE3LCAwLCAyNCkpXG4gICAgICBncm91cC5hZGQoY3lsaW5kZXJNZXNoKDAuMTYsIDAuOSwgc3RvbmUsIDAsIDAuNiwgMCkpXG4gICAgICBncm91cC5hZGQoc3BoZXJlTWVzaCgwLjMsIG1hdGVyaWFsKDB4NmZhOGI4LCB7IHRyYW5zcGFyZW50OiB0cnVlLCBvcGFjaXR5OiAwLjcgfSksIDAsIDEuMSwgMCkpXG4gICAgICBicmVha1xuICAgIH1cbiAgICBjYXNlICdiZW5jaC1wYXJrJzoge1xuICAgICAgY29uc3Qgd29vZCA9IG1hdGVyaWFsKDB4N2E1YTNhKVxuICAgICAgZ3JvdXAuYWRkKGJveE1lc2goMS42LCAwLjA4LCAwLjQyLCB3b29kLCAwLCAwLjQ1LCAwKSlcbiAgICAgIGdyb3VwLmFkZChib3hNZXNoKDEuNiwgMC4zOCwgMC4wNiwgd29vZCwgMCwgMC43MiwgLTAuMTgpKVxuICAgICAgZ3JvdXAuYWRkKGJveE1lc2goMC4wOCwgMC40NSwgMC40LCBtYXRlcmlhbCgweDNmM2YzZiksIC0wLjY1LCAwLjIyLCAwKSlcbiAgICAgIGdyb3VwLmFkZChib3hNZXNoKDAuMDgsIDAuNDUsIDAuNCwgbWF0ZXJpYWwoMHgzZjNmM2YpLCAwLjY1LCAwLjIyLCAwKSlcbiAgICAgIGJyZWFrXG4gICAgfVxuICAgIGNhc2UgJ2NvbHVtbi1tYXJibGUnOiB7XG4gICAgICBjb25zdCBtYXJibGUgPSBtYXRlcmlhbCgweGU2ZTFkNiwgeyByb3VnaG5lc3M6IDAuNCB9KVxuICAgICAgZ3JvdXAuYWRkKGN5bGluZGVyTWVzaCgwLjQyLCA0LjYsIG1hcmJsZSwgMCwgMi4zLCAwLCAyMCkpXG4gICAgICBncm91cC5hZGQoYm94TWVzaCgwLjk1LCAwLjIsIDAuOTUsIG1hcmJsZSwgMCwgMC4xLCAwKSlcbiAgICAgIGdyb3VwLmFkZChib3hNZXNoKDAuOTUsIDAuMiwgMC45NSwgbWFyYmxlLCAwLCA0LjcsIDApKVxuICAgICAgYnJlYWtcbiAgICB9XG4gICAgY2FzZSAncGVkZXN0YWwtbWFyYmxlJzoge1xuICAgICAgZ3JvdXAuYWRkKGJveE1lc2goMC42LCAxLjEsIDAuNiwgbWF0ZXJpYWwoMHhkZWQ5Y2YsIHsgcm91Z2huZXNzOiAwLjQ1IH0pLCAwLCAwLjU1LCAwKSlcbiAgICAgIGJyZWFrXG4gICAgfVxuICAgIGNhc2UgJ3NjdWxwdHVyZS1vcmInOiB7XG4gICAgICBncm91cC5hZGQoc3BoZXJlTWVzaCgwLjMsIG1hdGVyaWFsKDB4YjA4ZDU3LCB7IG1ldGFsbmVzczogMC43LCByb3VnaG5lc3M6IDAuMjUgfSksIDAsIDEuMzUsIDAsIDI0KSlcbiAgICAgIGJyZWFrXG4gICAgfVxuICAgIGNhc2UgJ3BsYW50ZXItdGFsbCc6IHtcbiAgICAgIGdyb3VwLmFkZChjeWxpbmRlck1lc2goMC40LCAwLjcsIG1hdGVyaWFsKDB4NmQ2YTYyKSwgMCwgMC4zNSwgMCkpXG4gICAgICBncm91cC5hZGQoc3BoZXJlTWVzaCgwLjUsIG1hdGVyaWFsKDB4NGY3YTQ1KSwgMCwgMS4xNSwgMCkpXG4gICAgICBncm91cC5hZGQoc3BoZXJlTWVzaCgwLjM0LCBtYXRlcmlhbCgweDVkOGE0ZiksIDAuMiwgMS41LCAwLjEpKVxuICAgICAgYnJlYWtcbiAgICB9XG4gICAgY2FzZSAncmVjZXB0aW9uLWRlc2snOiB7XG4gICAgICBncm91cC5hZGQoYm94TWVzaCgyLjQsIDEuMCwgMC44LCBtYXRlcmlhbCgweDVhNGEzYSksIDAsIDAuNSwgMCkpXG4gICAgICBncm91cC5hZGQoYm94TWVzaCgyLjUsIDAuMDgsIDAuOSwgbWF0ZXJpYWwoMHhlNGUyZGMsIHsgcm91Z2huZXNzOiAwLjMgfSksIDAsIDEuMDQsIDApKVxuICAgICAgZ3JvdXAuYWRkKGJveE1lc2goMC40LCAwLjMsIDAuMDUsIG1hdGVyaWFsKDB4OGFiOGM4LCB7IGVtaXNzaXZlOiAweDIyNDQ1NSB9KSwgMC42LCAwLjcsIDAuNDMpKVxuICAgICAgYnJlYWtcbiAgICB9XG4gICAgY2FzZSAndmVsdmV0LXJvcGUnOiB7XG4gICAgICBncm91cC5hZGQoY3lsaW5kZXJNZXNoKDAuMDQsIDEuMCwgbWF0ZXJpYWwoMHhjOWEyMjcsIHsgbWV0YWxuZXNzOiAwLjgsIHJvdWdobmVzczogMC4yIH0pLCAtMC42LCAwLjUsIDApKVxuICAgICAgZ3JvdXAuYWRkKGN5bGluZGVyTWVzaCgwLjA0LCAxLjAsIG1hdGVyaWFsKDB4YzlhMjI3LCB7IG1ldGFsbmVzczogMC44LCByb3VnaG5lc3M6IDAuMiB9KSwgMC42LCAwLjUsIDApKVxuICAgICAgY29uc3Qgcm9wZSA9IG5ldyBUSFJFRS5NZXNoKG5ldyBUSFJFRS5Ub3J1c0dlb21ldHJ5KDAuNiwgMC4wMjUsIDgsIDI0LCBNYXRoLlBJKSwgbWF0ZXJpYWwoMHg2YTFmMmEpKVxuICAgICAgcm9wZS5yb3RhdGlvbi56ID0gTWF0aC5QSVxuICAgICAgcm9wZS5wb3NpdGlvbi55ID0gMC45NVxuICAgICAgZ3JvdXAuYWRkKHJvcGUpXG4gICAgICBicmVha1xuICAgIH1cbiAgICBjYXNlICdwb29sLXdhdGVyJzoge1xuICAgICAgY29uc3Qgd2F0ZXIgPSBuZXcgVEhSRUUuTWVzaChuZXcgVEhSRUUuUGxhbmVHZW9tZXRyeSg3LCA1LCAxLCAxKSwgbWF0ZXJpYWwoMHgzZjdmOGYsIHsgdHJhbnNwYXJlbnQ6IHRydWUsIG9wYWNpdHk6IDAuNzIsIHJvdWdobmVzczogMC4xNSwgbWV0YWxuZXNzOiAwLjI1IH0pKVxuICAgICAgd2F0ZXIucm90YXRpb24ueCA9IC1NYXRoLlBJIC8gMlxuICAgICAgd2F0ZXIucG9zaXRpb24ueSA9IDAuMDZcbiAgICAgIGdyb3VwLmFkZCh3YXRlcilcbiAgICAgIGdyb3VwLmFkZChib3hNZXNoKDcuNCwgMC4xOCwgNS40LCBtYXRlcmlhbCgweDhmOGE4MCksIDAsIDAuMDIsIDApKVxuICAgICAgYnJlYWtcbiAgICB9XG4gICAgY2FzZSAnbG91bmdlcic6IHtcbiAgICAgIGdyb3VwLmFkZChib3hNZXNoKDAuNywgMC4xMiwgMS44LCBtYXRlcmlhbCgweGQ4ZDRjYyksIDAsIDAuMzUsIDApKVxuICAgICAgZ3JvdXAuYWRkKGJveE1lc2goMC43LCAwLjUsIDAuMSwgbWF0ZXJpYWwoMHhkOGQ0Y2MpLCAwLCAwLjYsIC0wLjgyKSlcbiAgICAgIGZvciAoY29uc3QgeCBvZiBbLTAuMjgsIDAuMjhdKSBmb3IgKGNvbnN0IHogb2YgWy0wLjcsIDAuN10pIGdyb3VwLmFkZChib3hNZXNoKDAuMDUsIDAuMzIsIDAuMDUsIG1hdGVyaWFsKDB4NmI1YTQyKSwgeCwgMC4xNiwgeikpXG4gICAgICBicmVha1xuICAgIH1cbiAgICBjYXNlICdjYW5kbGUtY2x1c3Rlcic6IHtcbiAgICAgIGZvciAoY29uc3QgW3gsIHosIGhdIG9mIFtbMCwgMCwgMC41XSwgWzAuMTgsIDAuMTIsIDAuMzRdLCBbLTAuMTYsIDAuMSwgMC40Ml1dIGFzIGNvbnN0KSB7XG4gICAgICAgIGdyb3VwLmFkZChjeWxpbmRlck1lc2goMC4wNSwgaCwgbWF0ZXJpYWwoMHhmMWU2Y2YpLCB4LCBoIC8gMiwgeikpXG4gICAgICAgIGdyb3VwLmFkZChzcGhlcmVNZXNoKDAuMDM1LCBtYXRlcmlhbCgweGZmYjg0ZCwgeyBlbWlzc2l2ZTogMHhmZjlhMmQsIGVtaXNzaXZlSW50ZW5zaXR5OiAxLjIgfSksIHgsIGggKyAwLjA0LCB6LCA4KSlcbiAgICAgIH1cbiAgICAgIGJyZWFrXG4gICAgfVxuICAgIGNhc2UgJ3dvcmtiZW5jaC1hdGVsaWVyJzoge1xuICAgICAgZ3JvdXAuYWRkKGJveE1lc2goMi4yLCAwLjEyLCAwLjksIG1hdGVyaWFsKDB4NmI0YTJiKSwgMCwgMC45NSwgMCkpXG4gICAgICBmb3IgKGNvbnN0IHggb2YgWy0wLjk1LCAwLjk1XSkgZm9yIChjb25zdCB6IG9mIFstMC4zNSwgMC4zNV0pIGdyb3VwLmFkZChib3hNZXNoKDAuMSwgMC45LCAwLjEsIG1hdGVyaWFsKDB4NWEzZjI2KSwgeCwgMC40NSwgeikpXG4gICAgICBncm91cC5hZGQoYm94TWVzaCgwLjQsIDAuMDgsIDAuMywgbWF0ZXJpYWwoMHg5YWEwYTYsIHsgbWV0YWxuZXNzOiAwLjUgfSksIC0wLjUsIDEuMDUsIDApKVxuICAgICAgYnJlYWtcbiAgICB9XG4gICAgY2FzZSAnZmFicmljLXJvbGwnOiB7XG4gICAgICBjb25zdCBjb2xvcnMgPSBbMHg5YjZhNGYsIDB4NWY3YTYzLCAweDdkNmE4YV1cbiAgICAgIGNvbG9ycy5mb3JFYWNoKChjb2xvciwgaW5kZXgpID0+IHtcbiAgICAgICAgZ3JvdXAuYWRkKGN5bGluZGVyTWVzaCgwLjEyLCAwLjgsIG1hdGVyaWFsKGNvbG9yKSwgaW5kZXggKiAwLjI2IC0gMC4yNiwgMC40LCAwLCAxMikpXG4gICAgICB9KVxuICAgICAgYnJlYWtcbiAgICB9XG4gICAgY2FzZSAnc3Rvb2wtcm91bmQnOiB7XG4gICAgICBncm91cC5hZGQoY3lsaW5kZXJNZXNoKDAuMjgsIDAuMDcsIG1hdGVyaWFsKDB4OGE1YTJiKSwgMCwgMC41NSwgMCkpXG4gICAgICBncm91cC5hZGQoY3lsaW5kZXJNZXNoKDAuMDUsIDAuNTUsIG1hdGVyaWFsKDB4NWEzZjI2KSwgMCwgMC4yOCwgMCkpXG4gICAgICBncm91cC5hZGQoY3lsaW5kZXJNZXNoKDAuMiwgMC4wNCwgbWF0ZXJpYWwoMHg1YTNmMjYpLCAwLCAwLjAyLCAwKSlcbiAgICAgIGJyZWFrXG4gICAgfVxuICAgIGNhc2UgJ3NjcmVlbi1kaXNwbGF5Jzoge1xuICAgICAgZ3JvdXAuYWRkKGJveE1lc2goMS44LCAwLjksIDAuMDgsIG1hdGVyaWFsKDB4MWQyNzMzKSwgMCwgMS42LCAwKSlcbiAgICAgIGdyb3VwLmFkZChib3hNZXNoKDEuNywgMC44LCAwLjAyLCBtYXRlcmlhbCgweDNmN2Y4ZiwgeyBlbWlzc2l2ZTogMHgxZjVmNmYsIGVtaXNzaXZlSW50ZW5zaXR5OiAwLjggfSksIDAsIDEuNiwgMC4wNikpXG4gICAgICBncm91cC5hZGQoYm94TWVzaCgwLjEyLCAxLjIsIDAuMTIsIG1hdGVyaWFsKDB4MzMzMzMzKSwgMCwgMC43LCAwKSlcbiAgICAgIGJyZWFrXG4gICAgfVxuICAgIGNhc2UgJ2tpb3NrLWRpc3BsYXknOiB7XG4gICAgICBncm91cC5hZGQoYm94TWVzaCgwLjYsIDEuMSwgMC40NSwgbWF0ZXJpYWwoMHgzYTNmNDUpLCAwLCAwLjU1LCAwKSlcbiAgICAgIGdyb3VwLmFkZChib3hNZXNoKDAuNTQsIDAuNCwgMC4wMiwgbWF0ZXJpYWwoMHg5YWQxZTAsIHsgZW1pc3NpdmU6IDB4MmY2ZjdmLCBlbWlzc2l2ZUludGVuc2l0eTogMC45IH0pLCAwLCAxLjA1LCAwLjI0KSlcbiAgICAgIGJyZWFrXG4gICAgfVxuICAgIGNhc2UgJ2Rpc3BsYXktdml0cmluZSc6IHtcbiAgICAgIGdyb3VwLmFkZChib3hNZXNoKDAuOSwgMS4wLCAwLjUsIG1hdGVyaWFsKDB4M2EzMzJjKSwgMCwgMC41LCAwKSlcbiAgICAgIGdyb3VwLmFkZChib3hNZXNoKDAuODIsIDAuNywgMC4wNCwgbWF0ZXJpYWwoMHhjZmU4ZjAsIHsgdHJhbnNwYXJlbnQ6IHRydWUsIG9wYWNpdHk6IDAuMzUgfSksIDAsIDEuMjUsIDAuMjQpKVxuICAgICAgZ3JvdXAuYWRkKGJveE1lc2goMC44MiwgMC43LCAwLjA0LCBtYXRlcmlhbCgweGNmZThmMCwgeyB0cmFuc3BhcmVudDogdHJ1ZSwgb3BhY2l0eTogMC4zNSB9KSwgMCwgMS4yNSwgLTAuMjQpKVxuICAgICAgZ3JvdXAuYWRkKGJveE1lc2goMC4wNiwgMC43LCAwLjUsIG1hdGVyaWFsKDB4Y2ZlOGYwLCB7IHRyYW5zcGFyZW50OiB0cnVlLCBvcGFjaXR5OiAwLjM1IH0pLCAtMC40LCAxLjI1LCAwKSlcbiAgICAgIGdyb3VwLmFkZChib3hNZXNoKDAuMDYsIDAuNywgMC41LCBtYXRlcmlhbCgweGNmZThmMCwgeyB0cmFuc3BhcmVudDogdHJ1ZSwgb3BhY2l0eTogMC4zNSB9KSwgMC40LCAxLjI1LCAwKSlcbiAgICAgIGdyb3VwLmFkZChzcGhlcmVNZXNoKDAuMSwgbWF0ZXJpYWwoMHhkOGI5OGEsIHsgbWV0YWxuZXNzOiAwLjgsIHJvdWdobmVzczogMC4yIH0pLCAwLCAxLjIsIDAsIDEyKSlcbiAgICAgIGJyZWFrXG4gICAgfVxuICAgIGNhc2UgJ2Jvb2stc3RhY2snOiB7XG4gICAgICBjb25zdCBjb2xvcnMgPSBbMHg3ZDVhNTAsIDB4NGY2ZDdhLCAweDhhN2E0ZiwgMHg1ZjdhNjNdXG4gICAgICBjb2xvcnMuZm9yRWFjaCgoY29sb3IsIGluZGV4KSA9PiBncm91cC5hZGQoYm94TWVzaCgwLjQ0IC0gaW5kZXggKiAwLjAzLCAwLjEsIDAuMzIsIG1hdGVyaWFsKGNvbG9yKSwgMCwgMC4wNiArIGluZGV4ICogMC4xMSwgMCkpKVxuICAgICAgYnJlYWtcbiAgICB9XG4gICAgY2FzZSAnYXJjYWRlLWNhYmluZXQnOiB7XG4gICAgICBncm91cC5hZGQoYm94TWVzaCgwLjgsIDEuOCwgMC42LCBtYXRlcmlhbCgweDJiMjUzNiksIDAsIDAuOSwgMCkpXG4gICAgICBncm91cC5hZGQoYm94TWVzaCgwLjY2LCAwLjUsIDAuMDQsIG1hdGVyaWFsKDB4OGY3YmZmLCB7IGVtaXNzaXZlOiAweDVmM2ZkZiwgZW1pc3NpdmVJbnRlbnNpdHk6IDEuMCB9KSwgMCwgMS4zNSwgMC4zMikpXG4gICAgICBncm91cC5hZGQoYm94TWVzaCgwLjY2LCAwLjE2LCAwLjMsIG1hdGVyaWFsKDB4MWQxOTI2KSwgMCwgMC45NSwgMC4zNikpXG4gICAgICBncm91cC5hZGQoc3BoZXJlTWVzaCgwLjA1LCBtYXRlcmlhbCgweGZmNWY4ZiksIC0wLjEyLCAwLjk5LCAwLjQ2LCA4KSlcbiAgICAgIGdyb3VwLmFkZChzcGhlcmVNZXNoKDAuMDUsIG1hdGVyaWFsKDB4NWZmZmQwKSwgMC4xMiwgMC45OSwgMC40NiwgOCkpXG4gICAgICBicmVha1xuICAgIH1cbiAgICBjYXNlICdnbGFzc2hvdXNlLWJlZCc6IHtcbiAgICAgIGdyb3VwLmFkZChib3hNZXNoKDIuMiwgMC4zNSwgMS4yLCBtYXRlcmlhbCgweDZkNmE2MiksIDAsIDAuMTgsIDApKVxuICAgICAgZm9yIChsZXQgaSA9IDA7IGkgPCA1OyBpICs9IDEpIHtcbiAgICAgICAgY29uc3QgcGxhbnQgPSBjcmVhdGVBc3NldE1lc2goaSAlIDIgPyAncGxhbnQtZmVybicgOiAncGxhbnQtcGFsbScpXG4gICAgICAgIHBsYW50LnBvc2l0aW9uLnNldCgtMC44ICsgaSAqIDAuNCwgMC4zLCAoaSAlIDIgPyAwLjIgOiAtMC4yKSlcbiAgICAgICAgcGxhbnQuc2NhbGUuc2V0U2NhbGFyKDAuNTUpXG4gICAgICAgIGdyb3VwLmFkZChwbGFudClcbiAgICAgIH1cbiAgICAgIGJyZWFrXG4gICAgfVxuICAgIGNhc2UgJ2hhcmJvci1ib2F0Jzoge1xuICAgICAgY29uc3QgaHVsbCA9IG1hdGVyaWFsKDB4N2E0YTJiKVxuICAgICAgZ3JvdXAuYWRkKGJveE1lc2goMi40LCAwLjUsIDAuOSwgaHVsbCwgMCwgMC4zNSwgMCkpXG4gICAgICBncm91cC5hZGQoYm94TWVzaCgyLjAsIDAuMjIsIDAuNywgbWF0ZXJpYWwoMHhjZmM2YjApLCAwLCAwLjYyLCAwKSlcbiAgICAgIGdyb3VwLmFkZChjeWxpbmRlck1lc2goMC4wNiwgMi4yLCBtYXRlcmlhbCgweDZiNGEyYiksIDAsIDEuNiwgMCkpXG4gICAgICBjb25zdCBzYWlsID0gbmV3IFRIUkVFLk1lc2gobmV3IFRIUkVFLlBsYW5lR2VvbWV0cnkoMS40LCAxLjYpLCBtYXRlcmlhbCgweGYwZWNlMCwgeyBzaWRlOiBUSFJFRS5Eb3VibGVTaWRlIH0pKVxuICAgICAgc2FpbC5wb3NpdGlvbi5zZXQoMC41NSwgMS45LCAwKVxuICAgICAgc2FpbC5yb3RhdGlvbi55ID0gTWF0aC5QSSAvIDJcbiAgICAgIGdyb3VwLmFkZChzYWlsKVxuICAgICAgYnJlYWtcbiAgICB9XG4gICAgY2FzZSAnZmlyZXBsYWNlLXN0b25lJzoge1xuICAgICAgY29uc3Qgc3RvbmUgPSBtYXRlcmlhbCgweDhhODU4MCwgeyByb3VnaG5lc3M6IDAuOTUgfSlcbiAgICAgIGdyb3VwLmFkZChib3hNZXNoKDIuMiwgMC45LCAwLjYsIHN0b25lLCAwLCAwLjQ1LCAwKSlcbiAgICAgIGdyb3VwLmFkZChib3hNZXNoKDIuNCwgMC4xMiwgMC43LCBtYXRlcmlhbCgweDZkNjg2MiksIDAsIDAuOTQsIDApKVxuICAgICAgZ3JvdXAuYWRkKGJveE1lc2goMS40LCAyLjQsIDAuNSwgc3RvbmUsIDAsIDIuMCwgMCkpXG4gICAgICBncm91cC5hZGQoYm94TWVzaCgxLjEsIDAuNSwgMC4yLCBtYXRlcmlhbCgweDJhMWYxOCwgeyBlbWlzc2l2ZTogMHhmZjdhMmQsIGVtaXNzaXZlSW50ZW5zaXR5OiAxLjEgfSksIDAsIDAuMzUsIDAuMjQpKVxuICAgICAgYnJlYWtcbiAgICB9XG4gICAgY2FzZSAndGVjaC10ZXJtaW5hbCc6IHtcbiAgICAgIGdyb3VwLmFkZChib3hNZXNoKDAuOCwgMS4wLCAwLjQsIG1hdGVyaWFsKDB4MjIyNjJlKSwgMCwgMC41LCAwKSlcbiAgICAgIGdyb3VwLmFkZChib3hNZXNoKDAuNzIsIDAuNSwgMC4wMywgbWF0ZXJpYWwoMHgyZjZmOGYsIHsgZW1pc3NpdmU6IDB4MmZiOGQ4LCBlbWlzc2l2ZUludGVuc2l0eTogMS4wIH0pLCAwLCAxLjE1LCAwLjIpKVxuICAgICAgZ3JvdXAuYWRkKGJveE1lc2goMC41LCAwLjA1LCAwLjI0LCBtYXRlcmlhbCgweDNhM2Y0NSksIDAsIDAuOTgsIDAuMjQpKVxuICAgICAgZ3JvdXAuYWRkKHNwaGVyZU1lc2goMC4wMywgbWF0ZXJpYWwoMHhmZjVmOGYsIHsgZW1pc3NpdmU6IDB4ZmYyZjZmIH0pLCAtMC4xNSwgMC45NCwgMC4zLCA4KSlcbiAgICAgIGdyb3VwLmFkZChzcGhlcmVNZXNoKDAuMDMsIG1hdGVyaWFsKDB4NWZmZmQwLCB7IGVtaXNzaXZlOiAweDJmZDhhOCB9KSwgMC4xNSwgMC45NCwgMC4zLCA4KSlcbiAgICAgIGJyZWFrXG4gICAgfVxuICAgIGNhc2UgJ21hcmtldC1zdGFsbCc6IHtcbiAgICAgIGdyb3VwLmFkZChib3hNZXNoKDIuMCwgMC45LCAwLjgsIG1hdGVyaWFsKDB4OGE1YTJiKSwgMCwgMC40NSwgMCkpXG4gICAgICBmb3IgKGNvbnN0IHggb2YgWy0wLjg1LCAwLjg1XSkgZ3JvdXAuYWRkKGN5bGluZGVyTWVzaCgwLjA0LCAyLjAsIG1hdGVyaWFsKDB4NmI0YTJiKSwgeCwgMS45LCAtMC4zKSlcbiAgICAgIGNvbnN0IGNhbm9weSA9IG5ldyBUSFJFRS5NZXNoKG5ldyBUSFJFRS5Db25lR2VvbWV0cnkoMS43LCAwLjcsIDQpLCBtYXRlcmlhbCgweGMwNTAzYSkpXG4gICAgICBjYW5vcHkucG9zaXRpb24uc2V0KDAsIDIuNCwgMClcbiAgICAgIGNhbm9weS5yb3RhdGlvbi55ID0gTWF0aC5QSSAvIDRcbiAgICAgIGdyb3VwLmFkZChjYW5vcHkpXG4gICAgICBncm91cC5hZGQoYm94TWVzaCgwLjQsIDAuMywgMC4zLCBtYXRlcmlhbCgweGQ4Yjk4YSksIC0wLjU1LCAxLjA1LCAwKSlcbiAgICAgIGdyb3VwLmFkZChzcGhlcmVNZXNoKDAuMTYsIG1hdGVyaWFsKDB4YzA1MDNhKSwgMC4yLCAxLjA2LCAwKSlcbiAgICAgIGdyb3VwLmFkZChzcGhlcmVNZXNoKDAuMTYsIG1hdGVyaWFsKDB4ZTBhMDMwKSwgMC41NSwgMS4wNiwgMCkpXG4gICAgICBicmVha1xuICAgIH1cbiAgICBjYXNlICdiZWFjaC11bWJyZWxsYSc6IHtcbiAgICAgIGdyb3VwLmFkZChjeWxpbmRlck1lc2goMC4wNSwgMi4yLCBtYXRlcmlhbCgweGU4ZTJkNCksIDAsIDEuMSwgMCkpXG4gICAgICBjb25zdCBjYW5vcHkgPSBuZXcgVEhSRUUuTWVzaChuZXcgVEhSRUUuQ29uZUdlb21ldHJ5KDEuNSwgMC42LCAxMCwgMSwgdHJ1ZSksIG1hdGVyaWFsKDB4ZTg2YTVhLCB7IHNpZGU6IFRIUkVFLkRvdWJsZVNpZGUgfSkpXG4gICAgICBjYW5vcHkucG9zaXRpb24uc2V0KDAsIDIuMiwgMClcbiAgICAgIGdyb3VwLmFkZChjYW5vcHkpXG4gICAgICBncm91cC5hZGQoY3lsaW5kZXJNZXNoKDAuMywgMC4xNCwgbWF0ZXJpYWwoMHhjZmM2YjApLCAwLCAwLjA3LCAwLCAxMikpXG4gICAgICBicmVha1xuICAgIH1cbiAgICBjYXNlICdjYXJvdXNlbC1ob3JzZSc6IHtcbiAgICAgIGdyb3VwLmFkZChjeWxpbmRlck1lc2goMC4wNSwgMi42LCBtYXRlcmlhbCgweGQ4Yjk4YSwgeyBtZXRhbG5lc3M6IDAuNiB9KSwgMCwgMS4zLCAwKSlcbiAgICAgIGdyb3VwLmFkZChib3hNZXNoKDAuNywgMC40LCAwLjMsIG1hdGVyaWFsKDB4ZjBlNmQ4KSwgMCwgMS4wNSwgMCkpXG4gICAgICBncm91cC5hZGQoYm94TWVzaCgwLjMsIDAuNSwgMC4yNCwgbWF0ZXJpYWwoMHhmMGU2ZDgpLCAwLjQ1LCAxLjM1LCAwKSlcbiAgICAgIGdyb3VwLmFkZChib3hNZXNoKDAuMjQsIDAuNiwgMC4yLCBtYXRlcmlhbCgweGQ4Yjk4YSksIC0wLjMsIDAuNywgMC4wOCkpXG4gICAgICBncm91cC5hZGQoYm94TWVzaCgwLjI0LCAwLjYsIDAuMiwgbWF0ZXJpYWwoMHhkOGI5OGEpLCAwLjIsIDAuNywgLTAuMDgpKVxuICAgICAgZ3JvdXAuYWRkKGJveE1lc2goMC40LCAwLjEsIDAuMjgsIG1hdGVyaWFsKDB4YzA1MDNhKSwgMCwgMS4yLCAwKSlcbiAgICAgIGJyZWFrXG4gICAgfVxuICAgIGNhc2UgJ2d5bS1lcXVpcG1lbnQnOiB7XG4gICAgICBjb25zdCBtZXRhbCA9IG1hdGVyaWFsKDB4M2EzZjQ1LCB7IG1ldGFsbmVzczogMC42LCByb3VnaG5lc3M6IDAuMzUgfSlcbiAgICAgIGZvciAoY29uc3QgeCBvZiBbLTAuNiwgMC42XSkgZ3JvdXAuYWRkKGN5bGluZGVyTWVzaCgwLjA1LCAyLjAsIG1ldGFsLCB4LCAxLjAsIDApKVxuICAgICAgZ3JvdXAuYWRkKGN5bGluZGVyTWVzaCgwLjA1LCAxLjQsIG1ldGFsLCAwLCAyLjAsIDApKVxuICAgICAgZ3JvdXAuYWRkKGJveE1lc2goMS4yLCAwLjEsIDAuMywgbWF0ZXJpYWwoMHgyYTJkMzMpLCAwLCAwLjQ1LCAwLjUpKVxuICAgICAgZm9yIChjb25zdCB4IG9mIFstMC41LCAwLjVdKSBncm91cC5hZGQoY3lsaW5kZXJNZXNoKDAuMTgsIDAuMSwgbWF0ZXJpYWwoMHgyMjI2MmUpLCB4LCAxLjk1LCAwKSlcbiAgICAgIGJyZWFrXG4gICAgfVxuICAgIGNhc2UgJ3BpYW5vLWdyYW5kJzoge1xuICAgICAgY29uc3QgYmxhY2sgPSBtYXRlcmlhbCgweDE0MTQxNCwgeyByb3VnaG5lc3M6IDAuMjUsIG1ldGFsbmVzczogMC4yIH0pXG4gICAgICBncm91cC5hZGQoYm94TWVzaCgxLjgsIDAuMjgsIDEuMCwgYmxhY2ssIDAsIDAuOCwgMCkpXG4gICAgICBncm91cC5hZGQoYm94TWVzaCgxLjcsIDAuMDYsIDAuOSwgbWF0ZXJpYWwoMHhmMmYwZWEpLCAwLCAwLjk1LCAwKSlcbiAgICAgIGNvbnN0IGxpZCA9IGJveE1lc2goMS43LCAwLjA0LCAwLjksIGJsYWNrLCAwLCAxLjAyLCAtMC4xKVxuICAgICAgbGlkLnJvdGF0aW9uLnggPSAtMC4yOFxuICAgICAgZ3JvdXAuYWRkKGxpZClcbiAgICAgIGdyb3VwLmFkZChib3hNZXNoKDEuNSwgMC4wOCwgMC4yNCwgbWF0ZXJpYWwoMHhmMmYwZWEpLCAwLCAwLjg2LCAwLjYyKSlcbiAgICAgIGZvciAoY29uc3QgW3gsIHpdIG9mIFtbLTAuNywgLTAuMzVdLCBbMC43LCAtMC4zNV0sIFswLCAwLjRdXSBhcyBjb25zdCkgZ3JvdXAuYWRkKGN5bGluZGVyTWVzaCgwLjA1LCAwLjcsIGJsYWNrLCB4LCAwLjM1LCB6KSlcbiAgICAgIGJyZWFrXG4gICAgfVxuICAgIGNhc2UgJ3RoZWF0cmUtc3RhZ2UnOiB7XG4gICAgICBncm91cC5hZGQoYm94TWVzaCg2LCAwLjYsIDMsIG1hdGVyaWFsKDB4NWEzYTJhKSwgMCwgMC4zLCAwKSlcbiAgICAgIGdyb3VwLmFkZChib3hNZXNoKDYsIDAuMDgsIDMsIG1hdGVyaWFsKDB4N2E1NDMzKSwgMCwgMC42NCwgMCkpXG4gICAgICBjb25zdCBjdXJ0YWluID0gYm94TWVzaCg2LCAzLjQsIDAuMSwgbWF0ZXJpYWwoMHg2YTFmMmEpLCAwLCAyLjMsIC0xLjQpXG4gICAgICBncm91cC5hZGQoY3VydGFpbilcbiAgICAgIGZvciAoY29uc3QgeCBvZiBbLTIuNywgMi43XSkgZ3JvdXAuYWRkKGJveE1lc2goMC42LCAzLjQsIDAuMiwgbWF0ZXJpYWwoMHg1NjE4MjIpLCB4LCAyLjMsIC0xLjMpKVxuICAgICAgZ3JvdXAuYWRkKGJveE1lc2goNi40LCAwLjMsIDAuMywgbWF0ZXJpYWwoMHhkOGI5OGEsIHsgbWV0YWxuZXNzOiAwLjUgfSksIDAsIDQuMSwgLTEuMykpXG4gICAgICBicmVha1xuICAgIH1cbiAgICBjYXNlICdmZXN0aXZhbC1sYW50ZXJuJzoge1xuICAgICAgZ3JvdXAuYWRkKGN5bGluZGVyTWVzaCgwLjA1LCAzLjAsIG1hdGVyaWFsKDB4NmI0YTJiKSwgMCwgMS41LCAwKSlcbiAgICAgIGZvciAoY29uc3QgW3ksIGNvbG9yXSBvZiBbWzIuOCwgMHhlODZhNWFdLCBbMi4yLCAweGUwYTAzMF0sIFsxLjYsIDB4N2Q1ZmZmXV0gYXMgY29uc3QpIHtcbiAgICAgICAgY29uc3QgbGFudGVybiA9IHNwaGVyZU1lc2goMC4yNiwgbWF0ZXJpYWwoY29sb3IsIHsgZW1pc3NpdmU6IGNvbG9yLCBlbWlzc2l2ZUludGVuc2l0eTogMC45IH0pLCAwLjMsIHksIDAsIDEyKVxuICAgICAgICBsYW50ZXJuLnNjYWxlLnkgPSAxLjJcbiAgICAgICAgZ3JvdXAuYWRkKGxhbnRlcm4pXG4gICAgICAgIGdyb3VwLmFkZChib3hNZXNoKDAuNCwgMC4wMywgMC4wMywgbWF0ZXJpYWwoMHgzYTJhMWEpLCAwLjE1LCB5ICsgMC4yOCwgMCkpXG4gICAgICB9XG4gICAgICBicmVha1xuICAgIH1cbiAgICBkZWZhdWx0OiB7XG4gICAgICBjb25zdCBzdGFuZCA9IGJveE1lc2goMC43LCAwLjcsIDAuNywgbWF0ZXJpYWwoMHg4YThmOTgpLCAwLCAwLjM1LCAwKVxuICAgICAgZ3JvdXAuYWRkKHN0YW5kKVxuICAgICAgYnJlYWtcbiAgICB9XG4gIH1cbiAgZ3JvdXAudHJhdmVyc2UoY2hpbGQgPT4ge1xuICAgIGlmICgoY2hpbGQgYXMgVEhSRUUuTWVzaCkuaXNNZXNoKSB7XG4gICAgICBjaGlsZC5jYXN0U2hhZG93ID0gdHJ1ZVxuICAgICAgY2hpbGQucmVjZWl2ZVNoYWRvdyA9IHRydWVcbiAgICB9XG4gIH0pXG4gIHJldHVybiBncm91cFxufVxuXG4vLyDilIDilIAgVmVudWUgc2hlbGwgYW5kIGludGVyYWN0aXZlIGhhbmRsZXMg4pSA4pSA4pSA4pSA4pSA4pSA4pSA4pSA4pSA4pSA4pSA4pSA4pSA4pSA4pSA4pSA4pSA4pSA4pSA4pSA4pSA4pSA4pSA4pSA4pSA4pSA4pSA4pSA4pSA4pSA4pSA4pSA4pSA4pSA4pSA4pSA4pSAXG5cbmV4cG9ydCBpbnRlcmZhY2UgVmVudWVJbnRlcmFjdGl2ZUhhbmRsZSB7XG4gIGtleTogc3RyaW5nXG4gIGtpbmQ6IHN0cmluZ1xuICBhY3Rpb246IHN0cmluZ1xuICBsYWJlbDogc3RyaW5nXG4gIHNlcnZpY2U/OiBXb3JsZFNlcnZpY2VJZFxuICBvYmplY3Q6IFRIUkVFLk9iamVjdDNEXG4gIGFwcGx5U3RhdGUoc3RhdGU6IFJlY29yZDxzdHJpbmcsIHVua25vd24+KTogdm9pZFxufVxuXG5leHBvcnQgaW50ZXJmYWNlIFZlbnVlQnVpbGQge1xuICBncm91cDogVEhSRUUuR3JvdXBcbiAgY29sbGlkZXJzOiBXYWxsQ29sbGlkZXJbXVxuICBpbnRlcmFjdGl2ZXM6IFZlbnVlSW50ZXJhY3RpdmVIYW5kbGVbXVxuICBjdXN0b21Hcm91cDogVEhSRUUuR3JvdXBcbiAgY3VzdG9tTWVzaGVzOiBUSFJFRS5PYmplY3QzRFtdXG4gIGRpc3Bvc2UoKTogdm9pZFxufVxuXG5mdW5jdGlvbiB3YWxsU2VnbWVudChjb2xsaWRlcnM6IFdhbGxDb2xsaWRlcltdLCB4MTogbnVtYmVyLCB6MTogbnVtYmVyLCB4MjogbnVtYmVyLCB6MjogbnVtYmVyKSB7XG4gIGNvbGxpZGVycy5wdXNoKHsgYXg6IHgxLCBhejogejEsIGJ4OiB4MiwgYno6IHoyLCByOiAwLjE2IH0pXG59XG5cbmZ1bmN0aW9uIGJ1aWxkU2hlbGwoYmx1ZXByaW50OiBWZW51ZUJsdWVwcmludCk6IHsgZ3JvdXA6IFRIUkVFLkdyb3VwOyBjb2xsaWRlcnM6IFdhbGxDb2xsaWRlcltdIH0ge1xuICBjb25zdCBncm91cCA9IG5ldyBUSFJFRS5Hcm91cCgpXG4gIGdyb3VwLm5hbWUgPSAndmVudWUtc2hlbGwnXG4gIGNvbnN0IHsgd2lkdGgsIGRlcHRoLCBoZWlnaHQgfSA9IGJsdWVwcmludC5zaXplXG4gIGNvbnN0IGNvbGxpZGVyczogV2FsbENvbGxpZGVyW10gPSBbXVxuXG4gIGNvbnN0IGZsb29yID0gYm94TWVzaCh3aWR0aCwgMC4yLCBkZXB0aCwgbWF0ZXJpYWwoYmx1ZXByaW50LnBhbGV0dGUuZmxvb3IsIHsgcm91Z2huZXNzOiAwLjkgfSksIDAsIC0wLjEsIDApXG4gIGNvbnN0IGNlaWxpbmcgPSBib3hNZXNoKHdpZHRoLCAwLjIsIGRlcHRoLCBtYXRlcmlhbChibHVlcHJpbnQucGFsZXR0ZS5jZWlsaW5nLCB7IHJvdWdobmVzczogMC45NSB9KSwgMCwgaGVpZ2h0LCAwKVxuICBncm91cC5hZGQoZmxvb3IsIGNlaWxpbmcpXG5cbiAgY29uc3Qgd2FsbE1hdCA9IG1hdGVyaWFsKGJsdWVwcmludC5wYWxldHRlLndhbGwsIHsgcm91Z2huZXNzOiAwLjkyIH0pXG4gIGNvbnN0IHRoaWNrbmVzcyA9IDAuM1xuICBjb25zdCBiYWNrID0gYm94TWVzaCh3aWR0aCwgaGVpZ2h0LCB0aGlja25lc3MsIHdhbGxNYXQsIDAsIGhlaWdodCAvIDIsIC1kZXB0aCAvIDIpXG4gIGNvbnN0IGxlZnQgPSBib3hNZXNoKHRoaWNrbmVzcywgaGVpZ2h0LCBkZXB0aCwgd2FsbE1hdCwgLXdpZHRoIC8gMiwgaGVpZ2h0IC8gMiwgMClcbiAgY29uc3QgcmlnaHQgPSBib3hNZXNoKHRoaWNrbmVzcywgaGVpZ2h0LCBkZXB0aCwgd2FsbE1hdCwgd2lkdGggLyAyLCBoZWlnaHQgLyAyLCAwKVxuICBjb25zdCBlbnRyYW5jZVdpZHRoID0gMy42XG4gIGNvbnN0IGZyb250U2lkZSA9ICh3aWR0aCAtIGVudHJhbmNlV2lkdGgpIC8gMlxuICBjb25zdCBmcm9udExlZnQgPSBib3hNZXNoKGZyb250U2lkZSwgaGVpZ2h0LCB0aGlja25lc3MsIHdhbGxNYXQsIC0oZW50cmFuY2VXaWR0aCAvIDIgKyBmcm9udFNpZGUgLyAyKSwgaGVpZ2h0IC8gMiwgZGVwdGggLyAyKVxuICBjb25zdCBmcm9udFJpZ2h0ID0gYm94TWVzaChmcm9udFNpZGUsIGhlaWdodCwgdGhpY2tuZXNzLCB3YWxsTWF0LCBlbnRyYW5jZVdpZHRoIC8gMiArIGZyb250U2lkZSAvIDIsIGhlaWdodCAvIDIsIGRlcHRoIC8gMilcbiAgY29uc3QgbGludGVsID0gYm94TWVzaChlbnRyYW5jZVdpZHRoLCBoZWlnaHQgLSAyLjksIHRoaWNrbmVzcywgd2FsbE1hdCwgMCwgMi45ICsgKGhlaWdodCAtIDIuOSkgLyAyLCBkZXB0aCAvIDIpXG4gIGdyb3VwLmFkZChiYWNrLCBsZWZ0LCByaWdodCwgZnJvbnRMZWZ0LCBmcm9udFJpZ2h0LCBsaW50ZWwpXG5cbiAgd2FsbFNlZ21lbnQoY29sbGlkZXJzLCAtd2lkdGggLyAyLCAtZGVwdGggLyAyLCB3aWR0aCAvIDIsIC1kZXB0aCAvIDIpXG4gIHdhbGxTZWdtZW50KGNvbGxpZGVycywgLXdpZHRoIC8gMiwgLWRlcHRoIC8gMiwgLXdpZHRoIC8gMiwgZGVwdGggLyAyKVxuICB3YWxsU2VnbWVudChjb2xsaWRlcnMsIHdpZHRoIC8gMiwgLWRlcHRoIC8gMiwgd2lkdGggLyAyLCBkZXB0aCAvIDIpXG4gIHdhbGxTZWdtZW50KGNvbGxpZGVycywgLXdpZHRoIC8gMiwgZGVwdGggLyAyLCAtZW50cmFuY2VXaWR0aCAvIDIsIGRlcHRoIC8gMilcbiAgd2FsbFNlZ21lbnQoY29sbGlkZXJzLCBlbnRyYW5jZVdpZHRoIC8gMiwgZGVwdGggLyAyLCB3aWR0aCAvIDIsIGRlcHRoIC8gMilcblxuICAvLyBTa2lydGluZyBhbmQgY29ybmljZSBnaXZlIHRoZSByb29tIGFyY2hpdGVjdHVyYWwgZGVwdGguXG4gIGNvbnN0IHRyaW0gPSBtYXRlcmlhbChibHVlcHJpbnQucGFsZXR0ZS5hY2NlbnQsIHsgbWV0YWxuZXNzOiAwLjI1LCByb3VnaG5lc3M6IDAuNiB9KVxuICBncm91cC5hZGQoYm94TWVzaCh3aWR0aCAtIDAuNCwgMC4xMiwgZGVwdGggLSAwLjQsIHRyaW0sIDAsIDAuMDYsIDApLnRyYW5zbGF0ZVkoMC4wMSkpXG4gIGdyb3VwLmFkZChib3hNZXNoKHdpZHRoIC0gMC42LCAwLjEsIDAuMSwgdHJpbSwgMCwgaGVpZ2h0IC0gMC4yLCAtZGVwdGggLyAyICsgMC4xNSkpXG4gIGdyb3VwLmFkZChib3hNZXNoKDAuMSwgMC4xLCBkZXB0aCAtIDAuNiwgdHJpbSwgLXdpZHRoIC8gMiArIDAuMTUsIGhlaWdodCAtIDAuMiwgMCkpXG4gIGdyb3VwLmFkZChib3hNZXNoKDAuMSwgMC4xLCBkZXB0aCAtIDAuNiwgdHJpbSwgd2lkdGggLyAyIC0gMC4xNSwgaGVpZ2h0IC0gMC4yLCAwKSlcblxuICByZXR1cm4geyBncm91cCwgY29sbGlkZXJzIH1cbn1cblxuLyoqXG4gKiBTaGVsbC1vbmx5IHZlbnVlIGJ1aWxkIGZvciBhcHByb2FjaCBwcmV2aWV3czogZmxvb3IvY2VpbGluZy93YWxscyB3aXRoIHRoZVxuICogZW50cmFuY2UgZ2FwLCBwb3NpdGlvbmVkIGJ5IHRoZSBjYWxsZXIgYXQgdGhlIHN0cmVldCBlbnRyYW5jZS4gQ2hlYXAgZW5vdWdoXG4gKiB0byBzdHJlYW0gaW4gd2hpbGUgdGhlIHBsYXllciBpcyBzdGlsbCBhcHByb2FjaGluZzsgdGhlIGZ1bGwgaW50ZXJpb3JcbiAqIChwcm9wcy9pbnRlcmFjdGl2ZXMvY3VzdG9tIG9iamVjdHMpIG9ubHkgYnVpbGRzIG9uIGVudHJ5LlxuICovXG5leHBvcnQgZnVuY3Rpb24gYnVpbGRWZW51ZVNoZWxsUHJldmlldyhibHVlcHJpbnQ6IFZlbnVlQmx1ZXByaW50KTogeyBncm91cDogVEhSRUUuR3JvdXA7IGNvbGxpZGVyczogV2FsbENvbGxpZGVyW107IGRpc3Bvc2UoKTogdm9pZCB9IHtcbiAgY29uc3QgeyBncm91cCwgY29sbGlkZXJzIH0gPSBidWlsZFNoZWxsKGJsdWVwcmludClcbiAgcmV0dXJuIHtcbiAgICBncm91cCxcbiAgICBjb2xsaWRlcnMsXG4gICAgZGlzcG9zZSgpIHtcbiAgICAgIGdyb3VwLnRyYXZlcnNlKGNoaWxkID0+IHtcbiAgICAgICAgY29uc3QgbWVzaCA9IGNoaWxkIGFzIFRIUkVFLk1lc2hcbiAgICAgICAgaWYgKCFtZXNoLmlzTWVzaCkgcmV0dXJuXG4gICAgICAgIG1lc2guZ2VvbWV0cnk/LmRpc3Bvc2UoKVxuICAgICAgICBjb25zdCBtYXRlcmlhbHMgPSBBcnJheS5pc0FycmF5KG1lc2gubWF0ZXJpYWwpID8gbWVzaC5tYXRlcmlhbCA6IFttZXNoLm1hdGVyaWFsXVxuICAgICAgICBtYXRlcmlhbHMuZm9yRWFjaChlbnRyeSA9PiBlbnRyeT8uZGlzcG9zZSgpKVxuICAgICAgfSlcbiAgICAgIGdyb3VwLmNsZWFyKClcbiAgICB9LFxuICB9XG59XG5cbmZ1bmN0aW9uIGJ1aWxkSW50ZXJhY3RpdmUoc3BlYzogVmVudWVJbnRlcmFjdGl2ZVNwZWMsIGJsdWVwcmludDogVmVudWVCbHVlcHJpbnQpOiBWZW51ZUludGVyYWN0aXZlSGFuZGxlIHtcbiAgY29uc3Qgb2JqZWN0ID0gY3JlYXRlQXNzZXRNZXNoKHNwZWMuYXNzZXRJZClcbiAgb2JqZWN0LnBvc2l0aW9uLnNldChzcGVjLnBvc2l0aW9uLngsIDAsIHNwZWMucG9zaXRpb24ueilcbiAgb2JqZWN0LnVzZXJEYXRhLmludGVyYWN0aXZlS2V5ID0gc3BlYy5rZXlcbiAgb2JqZWN0LnVzZXJEYXRhLmludGVyYWN0aXZlS2luZCA9IHNwZWMua2luZFxuICBvYmplY3QudXNlckRhdGEuaW50ZXJhY3RpdmVBY3Rpb24gPSBzcGVjLmFjdGlvblxuICBvYmplY3QudXNlckRhdGEuaW50ZXJhY3RpdmVMYWJlbCA9IHNwZWMubGFiZWxcbiAgb2JqZWN0LnVzZXJEYXRhLmludGVyYWN0aXZlU2VydmljZSA9IHNwZWMuc2VydmljZVxuXG4gIGxldCBsaWdodDogVEhSRUUuUG9pbnRMaWdodCB8IG51bGwgPSBudWxsXG4gIGlmIChzcGVjLmtpbmQgPT09ICdzdHJlZXRsaWdodCcpIHtcbiAgICBsaWdodCA9IG5ldyBUSFJFRS5Qb2ludExpZ2h0KGJsdWVwcmludC5wYWxldHRlLmxpZ2h0LCA4LCAxMilcbiAgICBsaWdodC5wb3NpdGlvbi5zZXQoMCwgMS43LCAwKVxuICAgIG9iamVjdC5hZGQobGlnaHQpXG4gIH1cblxuICBjb25zdCBhcHBseVN0YXRlID0gKHN0YXRlOiBSZWNvcmQ8c3RyaW5nLCB1bmtub3duPikgPT4ge1xuICAgIGlmIChzcGVjLmtpbmQgPT09ICdkb29yJykge1xuICAgICAgY29uc3QgcGl2b3QgPSBvYmplY3QuZ2V0T2JqZWN0QnlOYW1lKCdkb29yLXBpdm90JylcbiAgICAgIGlmIChwaXZvdCkgcGl2b3Qucm90YXRpb24ueSA9IHN0YXRlLm9wZW4gPyBNYXRoLlBJIC8gMi4yIDogMFxuICAgICAgb2JqZWN0LnRyYXZlcnNlKGNoaWxkID0+IHtcbiAgICAgICAgY29uc3QgbWVzaCA9IGNoaWxkIGFzIFRIUkVFLk1lc2hcbiAgICAgICAgaWYgKG1lc2guaXNNZXNoICYmIG1lc2gubWF0ZXJpYWwgaW5zdGFuY2VvZiBUSFJFRS5NZXNoU3RhbmRhcmRNYXRlcmlhbCAmJiBzdGF0ZS5sb2NrZWQpIHtcbiAgICAgICAgICBtZXNoLm1hdGVyaWFsLmNvbG9yLm9mZnNldEhTTCgwLCAwLjEsIC0wLjA4KVxuICAgICAgICB9XG4gICAgICB9KVxuICAgIH0gZWxzZSBpZiAoc3BlYy5raW5kID09PSAnc3RyZWV0bGlnaHQnKSB7XG4gICAgICBjb25zdCBvbiA9IHN0YXRlLm9uICE9PSBmYWxzZVxuICAgICAgaWYgKGxpZ2h0KSBsaWdodC5pbnRlbnNpdHkgPSBvbiA/IDggOiAwXG4gICAgICBvYmplY3QudHJhdmVyc2UoY2hpbGQgPT4ge1xuICAgICAgICBjb25zdCBtZXNoID0gY2hpbGQgYXMgVEhSRUUuTWVzaFxuICAgICAgICBpZiAobWVzaC5pc01lc2ggJiYgbWVzaC5tYXRlcmlhbCBpbnN0YW5jZW9mIFRIUkVFLk1lc2hTdGFuZGFyZE1hdGVyaWFsKSB7XG4gICAgICAgICAgbWVzaC5tYXRlcmlhbC5lbWlzc2l2ZUludGVuc2l0eSA9IG9uID8gMC43IDogMC4wNVxuICAgICAgICB9XG4gICAgICB9KVxuICAgIH0gZWxzZSBpZiAoc3BlYy5raW5kID09PSAnYmVuY2gnIHx8IHNwZWMua2luZCA9PT0gJ2Z1cm5pdHVyZScpIHtcbiAgICAgIGNvbnN0IG9jY3VwaWVkID0gQm9vbGVhbihzdGF0ZS5vY2N1cGllZClcbiAgICAgIG9iamVjdC5wb3NpdGlvbi55ID0gb2NjdXBpZWQgPyAtMC4wNSA6IDBcbiAgICB9IGVsc2UgaWYgKHNwZWMua2luZCA9PT0gJ2Vudmlyb25tZW50YWxfY29udHJvbCcpIHtcbiAgICAgIGNvbnN0IHByZXNldCA9IFN0cmluZyhzdGF0ZS5wcmVzZXQgPz8gJ2RheScpXG4gICAgICBjb25zdCB0aW50OiBSZWNvcmQ8c3RyaW5nLCBudW1iZXI+ID0geyBkYXk6IDB4ZmZmMmQ4LCBldmVuaW5nOiAweGZmYjg3NywgbmlnaHQ6IDB4NWY3ZmE4LCByYWluOiAweDhhYTBiMCwgY2xlYXI6IDB4ZmZmZmZmIH1cbiAgICAgIG9iamVjdC50cmF2ZXJzZShjaGlsZCA9PiB7XG4gICAgICAgIGNvbnN0IG1lc2ggPSBjaGlsZCBhcyBUSFJFRS5NZXNoXG4gICAgICAgIGlmIChtZXNoLmlzTWVzaCAmJiBtZXNoLm1hdGVyaWFsIGluc3RhbmNlb2YgVEhSRUUuTWVzaFN0YW5kYXJkTWF0ZXJpYWwpIHtcbiAgICAgICAgICBtZXNoLm1hdGVyaWFsLmVtaXNzaXZlID0gbmV3IFRIUkVFLkNvbG9yKHRpbnRbcHJlc2V0XSA/PyAweGZmZmZmZilcbiAgICAgICAgICBtZXNoLm1hdGVyaWFsLmVtaXNzaXZlSW50ZW5zaXR5ID0gMC41XG4gICAgICAgIH1cbiAgICAgIH0pXG4gICAgfVxuICB9XG4gIHJldHVybiB7IGtleTogc3BlYy5rZXksIGtpbmQ6IHNwZWMua2luZCwgYWN0aW9uOiBzcGVjLmFjdGlvbiwgbGFiZWw6IHNwZWMubGFiZWwsIHNlcnZpY2U6IHNwZWMuc2VydmljZSwgb2JqZWN0LCBhcHBseVN0YXRlIH1cbn1cblxuZXhwb3J0IGludGVyZmFjZSBCdWlsZFZlbnVlT3B0aW9ucyB7XG4gIGN1c3RvbU9iamVjdHM/OiBDdXN0b21WZW51ZU9iamVjdFtdXG59XG5cbi8qKlxuICogVmVudWUtbG9jYWwgY29sbGlkZXJzIChzaGVsbCB3YWxscyArIHByb3AvaW50ZXJhY3RpdmUgcG9pbnQgcmFkaWkpIHdpdGhvdXRcbiAqIGJ1aWxkaW5nIGFueSBtZXNoZXMg4oCUIHRoZSBzYW1lIHNldCBidWlsZFZlbnVlU2NlbmUgZW1pdHMsIGZvciBjb25zdW1lcnNcbiAqIChOUEMgbmF2aWdhdGlvbikgdGhhdCBuZWVkIGNvbGxpc2lvbiBkYXRhIGJlZm9yZS93aXRob3V0IGEgYnVpbHQgdmVudWUuXG4gKi9cbmV4cG9ydCBmdW5jdGlvbiB2ZW51ZUxvY2FsQ29sbGlkZXJzKGJsdWVwcmludDogVmVudWVCbHVlcHJpbnQpOiBXYWxsQ29sbGlkZXJbXSB7XG4gIGNvbnN0IHsgd2lkdGgsIGRlcHRoIH0gPSBibHVlcHJpbnQuc2l6ZVxuICBjb25zdCBlbnRyYW5jZVdpZHRoID0gMy42XG4gIGNvbnN0IGNvbGxpZGVyczogV2FsbENvbGxpZGVyW10gPSBbXVxuICB3YWxsU2VnbWVudChjb2xsaWRlcnMsIC13aWR0aCAvIDIsIC1kZXB0aCAvIDIsIHdpZHRoIC8gMiwgLWRlcHRoIC8gMilcbiAgd2FsbFNlZ21lbnQoY29sbGlkZXJzLCAtd2lkdGggLyAyLCAtZGVwdGggLyAyLCAtd2lkdGggLyAyLCBkZXB0aCAvIDIpXG4gIHdhbGxTZWdtZW50KGNvbGxpZGVycywgd2lkdGggLyAyLCAtZGVwdGggLyAyLCB3aWR0aCAvIDIsIGRlcHRoIC8gMilcbiAgd2FsbFNlZ21lbnQoY29sbGlkZXJzLCAtd2lkdGggLyAyLCBkZXB0aCAvIDIsIC1lbnRyYW5jZVdpZHRoIC8gMiwgZGVwdGggLyAyKVxuICB3YWxsU2VnbWVudChjb2xsaWRlcnMsIGVudHJhbmNlV2lkdGggLyAyLCBkZXB0aCAvIDIsIHdpZHRoIC8gMiwgZGVwdGggLyAyKVxuICBmb3IgKGNvbnN0IGVudHJ5IG9mIGJsdWVwcmludC5wcm9wcykge1xuICAgIGNvbnN0IHJhZGl1cyA9IEFTU0VUX0NPTExJU0lPTl9SQURJVVNbZW50cnkuYXNzZXRJZF0gPz8gMFxuICAgIGlmIChyYWRpdXMgPiAwKSBjb2xsaWRlcnMucHVzaCh7IGF4OiBlbnRyeS5wb3NpdGlvbi54LCBhejogZW50cnkucG9zaXRpb24ueiwgYng6IGVudHJ5LnBvc2l0aW9uLngsIGJ6OiBlbnRyeS5wb3NpdGlvbi56LCByOiByYWRpdXMgfSlcbiAgfVxuICBmb3IgKGNvbnN0IHNwZWMgb2YgYmx1ZXByaW50LmludGVyYWN0aXZlcykge1xuICAgIGNvbnN0IHJhZGl1cyA9IEFTU0VUX0NPTExJU0lPTl9SQURJVVNbc3BlYy5hc3NldElkXSA/PyAwXG4gICAgaWYgKHJhZGl1cyA+IDAgJiYgc3BlYy5raW5kICE9PSAnZG9vcicpIHtcbiAgICAgIGNvbGxpZGVycy5wdXNoKHsgYXg6IHNwZWMucG9zaXRpb24ueCwgYXo6IHNwZWMucG9zaXRpb24ueiwgYng6IHNwZWMucG9zaXRpb24ueCwgYno6IHNwZWMucG9zaXRpb24ueiwgcjogcmFkaXVzIH0pXG4gICAgfVxuICB9XG4gIHJldHVybiBjb2xsaWRlcnNcbn1cblxuLyoqIEJ1aWxkIGEgY29tcGxldGUgZXhwbG9yYWJsZSB2ZW51ZTogc2hlbGwsIHByb3BzLCBpbnRlcmFjdGl2ZXMgYW5kIHVzZXIgb2JqZWN0cy4gKi9cbmV4cG9ydCBmdW5jdGlvbiBidWlsZFZlbnVlU2NlbmUoYmx1ZXByaW50OiBWZW51ZUJsdWVwcmludCwgb3B0aW9uczogQnVpbGRWZW51ZU9wdGlvbnMgPSB7fSk6IFZlbnVlQnVpbGQge1xuICBjb25zdCBncm91cCA9IG5ldyBUSFJFRS5Hcm91cCgpXG4gIGdyb3VwLm5hbWUgPSBgdmVudWU6JHtibHVlcHJpbnQuZGVzdGluYXRpb25JZH1gXG4gIGNvbnN0IHNoZWxsID0gYnVpbGRTaGVsbChibHVlcHJpbnQpXG4gIGdyb3VwLmFkZChzaGVsbC5ncm91cClcbiAgY29uc3QgY29sbGlkZXJzID0gWy4uLnNoZWxsLmNvbGxpZGVyc11cblxuICBmb3IgKGNvbnN0IGVudHJ5IG9mIGJsdWVwcmludC5wcm9wcykge1xuICAgIGNvbnN0IG1lc2ggPSBjcmVhdGVBc3NldE1lc2goZW50cnkuYXNzZXRJZClcbiAgICBtZXNoLnBvc2l0aW9uLnNldChlbnRyeS5wb3NpdGlvbi54LCBlbnRyeS5wb3NpdGlvbi55LCBlbnRyeS5wb3NpdGlvbi56KVxuICAgIG1lc2gucm90YXRpb24ueSA9IGVudHJ5LnJvdGF0aW9uWSA/PyAwXG4gICAgbWVzaC5zY2FsZS5zZXRTY2FsYXIoZW50cnkuc2NhbGUgPz8gMSlcbiAgICBncm91cC5hZGQobWVzaClcbiAgICBjb25zdCByYWRpdXMgPSBBU1NFVF9DT0xMSVNJT05fUkFESVVTW2VudHJ5LmFzc2V0SWRdID8/IDBcbiAgICBpZiAocmFkaXVzID4gMCkgY29sbGlkZXJzLnB1c2goeyBheDogZW50cnkucG9zaXRpb24ueCwgYXo6IGVudHJ5LnBvc2l0aW9uLnosIGJ4OiBlbnRyeS5wb3NpdGlvbi54LCBiejogZW50cnkucG9zaXRpb24ueiwgcjogcmFkaXVzIH0pXG4gIH1cblxuICBjb25zdCBpbnRlcmFjdGl2ZXMgPSBibHVlcHJpbnQuaW50ZXJhY3RpdmVzLm1hcChzcGVjID0+IHtcbiAgICBjb25zdCBoYW5kbGUgPSBidWlsZEludGVyYWN0aXZlKHNwZWMsIGJsdWVwcmludClcbiAgICBncm91cC5hZGQoaGFuZGxlLm9iamVjdClcbiAgICBjb25zdCByYWRpdXMgPSBBU1NFVF9DT0xMSVNJT05fUkFESVVTW3NwZWMuYXNzZXRJZF0gPz8gMFxuICAgIGlmIChyYWRpdXMgPiAwICYmIHNwZWMua2luZCAhPT0gJ2Rvb3InKSB7XG4gICAgICBjb2xsaWRlcnMucHVzaCh7IGF4OiBzcGVjLnBvc2l0aW9uLngsIGF6OiBzcGVjLnBvc2l0aW9uLnosIGJ4OiBzcGVjLnBvc2l0aW9uLngsIGJ6OiBzcGVjLnBvc2l0aW9uLnosIHI6IHJhZGl1cyB9KVxuICAgIH1cbiAgICByZXR1cm4gaGFuZGxlXG4gIH0pXG5cbiAgY29uc3QgY3VzdG9tR3JvdXAgPSBuZXcgVEhSRUUuR3JvdXAoKVxuICBjdXN0b21Hcm91cC5uYW1lID0gJ3ZlbnVlLWN1c3RvbS1vYmplY3RzJ1xuICBncm91cC5hZGQoY3VzdG9tR3JvdXApXG4gIGNvbnN0IGN1c3RvbU1lc2hlczogVEhSRUUuT2JqZWN0M0RbXSA9IFtdXG4gIGZvciAoY29uc3QgZW50cnkgb2Ygb3B0aW9ucy5jdXN0b21PYmplY3RzID8/IFtdKSB7XG4gICAgY29uc3QgbWVzaCA9IGNyZWF0ZUFzc2V0TWVzaChlbnRyeS5hc3NldElkKVxuICAgIG1lc2gucG9zaXRpb24uc2V0KGVudHJ5LnBvc2l0aW9uLngsIGVudHJ5LnBvc2l0aW9uLnksIGVudHJ5LnBvc2l0aW9uLnopXG4gICAgbWVzaC5yb3RhdGlvbi5zZXQoZW50cnkucm90YXRpb24ueCwgZW50cnkucm90YXRpb24ueSwgZW50cnkucm90YXRpb24ueilcbiAgICBtZXNoLnNjYWxlLnNldChlbnRyeS5zY2FsZS54LCBlbnRyeS5zY2FsZS55LCBlbnRyeS5zY2FsZS56KVxuICAgIG1lc2gudXNlckRhdGEuY3VzdG9tT2JqZWN0SWQgPSBlbnRyeS5pZFxuICAgIG1lc2gudXNlckRhdGEuc2VsZWN0YWJsZSA9IHRydWVcbiAgICBpZiAoZW50cnkuZ3JvdXApIG1lc2gudXNlckRhdGEuZ3JvdXBJZCA9IGVudHJ5Lmdyb3VwXG4gICAgY3VzdG9tR3JvdXAuYWRkKG1lc2gpXG4gICAgY3VzdG9tTWVzaGVzLnB1c2gobWVzaClcbiAgfVxuXG4gIHJldHVybiB7XG4gICAgZ3JvdXAsXG4gICAgY29sbGlkZXJzLFxuICAgIGludGVyYWN0aXZlcyxcbiAgICBjdXN0b21Hcm91cCxcbiAgICBjdXN0b21NZXNoZXMsXG4gICAgZGlzcG9zZSgpIHtcbiAgICAgIGdyb3VwLnRyYXZlcnNlKGNoaWxkID0+IHtcbiAgICAgICAgY29uc3QgbWVzaCA9IGNoaWxkIGFzIFRIUkVFLk1lc2hcbiAgICAgICAgaWYgKCFtZXNoLmlzTWVzaCkgcmV0dXJuXG4gICAgICAgIG1lc2guZ2VvbWV0cnk/LmRpc3Bvc2UoKVxuICAgICAgICBjb25zdCBtYXRlcmlhbHMgPSBBcnJheS5pc0FycmF5KG1lc2gubWF0ZXJpYWwpID8gbWVzaC5tYXRlcmlhbCA6IFttZXNoLm1hdGVyaWFsXVxuICAgICAgICBtYXRlcmlhbHMuZm9yRWFjaChlbnRyeSA9PiBlbnRyeT8uZGlzcG9zZSgpKVxuICAgICAgfSlcbiAgICAgIGdyb3VwLmNsZWFyKClcbiAgICB9LFxuICB9XG59XG5cbi8qKiBBIHNtYWxsIHByZXZpZXcgdGh1bWJuYWlsIG1lc2ggZm9yIHRoZSBkZXN0aW5hdGlvbiBjYXJkLiAqL1xuZXhwb3J0IGZ1bmN0aW9uIGNyZWF0ZVZlbnVlUHJldmlldyhibHVlcHJpbnQ6IFZlbnVlQmx1ZXByaW50KTogVEhSRUUuR3JvdXAge1xuICBjb25zdCBncm91cCA9IG5ldyBUSFJFRS5Hcm91cCgpXG4gIGNvbnN0IGZsb29yID0gYm94TWVzaCg2LCAwLjEsIDQsIG1hdGVyaWFsKGJsdWVwcmludC5wYWxldHRlLmZsb29yKSwgMCwgLTAuMDUsIDApXG4gIGNvbnN0IGJhY2sgPSBib3hNZXNoKDYsIDIuNCwgMC4xLCBtYXRlcmlhbChibHVlcHJpbnQucGFsZXR0ZS53YWxsKSwgMCwgMS4yLCAtMilcbiAgZ3JvdXAuYWRkKGZsb29yLCBiYWNrKVxuICBjb25zdCBhY2NlbnQgPSBjcmVhdGVBc3NldE1lc2goYmx1ZXByaW50LnByb3BzWzBdPy5hc3NldElkID8/ICdzb2ZhLW1vZGVybicpXG4gIGFjY2VudC5wb3NpdGlvbi5zZXQoMCwgMCwgMClcbiAgYWNjZW50LnNjYWxlLnNldFNjYWxhcigwLjgpXG4gIGdyb3VwLmFkZChhY2NlbnQpXG4gIHJldHVybiBncm91cFxufVxuIl0sIm1hcHBpbmdzIjoiQUFBQTtBQUNBO0FBQ0E7QUFDQTtBQUNBO0FBQ0E7QUFDQTtBQUNBO0FBQ0E7QUFDQTtBQUNBO0FBQ0E7QUFDQTs7QUFFQSxPQUFPLEtBQUtBLEtBQUssTUFBTSxPQUFPO0FBOEM5QixNQUFNQyxJQUFJLEdBQUdBLENBQUNDLE9BQWUsRUFBRUMsQ0FBUyxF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RSxDQUNMdkIsSUFBSSxDQUFDLFlBQVksRUFBRSxDQUFDLEVBQUUsQ0FBQyxDQUFDLEVBQUUsQ0FBQyxFQUFFLENBQUMsQ0FBQyxFQUMvQkEsSUFBSSxDQUFDLFNBQVMsRUFBRSxDQUFDLEdBQUcsRUFBRSxDQUFDLENBQUMsRUFBRXdCLElBQUksQ0FBQ0MsRUFBRSxHQUFHLENBQUMsQ0FBQyxFQUFFekIsSUFBSSxDQUFDLFNBQVMsRUFBRSxDQUFDLENBQUMsRUFBRSxDQUFDLENBQUMsRUFBRXdCLElBQUksQ0FBQ0MsRUFBRSxHQUFHLENBQUMsQ0FBQyxFQUFFekIsSUFBSSxDQUFDLFNBQVMsRUFBRSxDQUFDLEVBQUUsQ0FBQyxDQUFDLEVBQUUsQ0FBQ3dCLElBQUksQ0FBQ0MsRUFBRSxHQUFHLENBQUMsQ0FBQyxFQUNsSHpCLElBQUksQ0FBQyxZQUFZLEVBQUUsQ0FBQyxHQUFHLEVBQUUsQ0FBQyxDQUFDLEVBQUVBLElBQUksQ0FBQyxZQUFZLEVBQUUsR0FBRyxFQUFFLENBQUMsQ0FBQyxFQUFFQSxJQUFJLENBQUMsWUFBWSxFQUFFLENBQUMsR0FBRyxFQUFFLENBQUMsQ0FBQyxDQUFDLEVBQUVBLElBQUksQ0FBQyxZQUFZLEVBQUUsR0FBRyxFQUFFLENBQUMsQ0FBQyxDQUFDLEVBQ2xIQSxJQUFJLENBQUMsZ0JBQWdCLEVBQUUsR0FBRyxFQUFFLEdBQUcsRUFBRXdCLElBQUksQ0FBQ0MsRUFBRSxHQUFHLENBQUMsQ0FBQyxFQUM3Q3pCLElBQUksQ0FBQyxnQkFBZ0IsRUFBRSxDQUFDLEdBQUcsRUFBRSxDQUFDLENBQUMsRUFBRUEsSUFBSSxDQUFDLGdCQUFnQixFQUFFLEdBQUcsRUFBRSxDQUFDLENBQUMsRUFDL0RBLElBQUksQ0FBQyxVQUFVLEVBQUUsQ0FBQyxFQUFFLENBQUMsRUFBRSxDQUFDLEVBQUUsR0FBRyxDQUFDLEVBQzlCQSxJQUFJLENBQUMsZ0JBQWdCLEVBQUUsQ0FBQyxHQUFHLEVBQUUsR0FBRyxFQUFFd0IsSUFBSSxDQUFDQyxFQUFFLENBQUMsRUFBRXpCLElBQUksQ0FBQyxnQkFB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bUJBQW1CLEVBQUUsQ0FBQyxFQUFFLENBQUMsQ0FBQyxDQUFDLEVBQ25FQSxJQUFJLENBQUMsYUFBYSxFQUFFLENBQUMsR0FBRyxFQUFFLENBQUMsQ0FBQyxFQUFFd0IsSUFBSSxDQUFDQyxFQUFFLEdBQUcsQ0FBQyxDQUFDLEVBQUV6QixJQUFJLENBQUMsYUFBYSxFQUFFLEdBQUcsRUFBRSxDQUFDLENBQUMsRUFBRSxDQUFDd0IsSUFBSSxDQUFDQyxFQUFFLEdBQUcsQ0FBQyxDQUFDLEVBQ3RGekIsSUFBSSxDQUFDLGFBQWEsRUFBRSxDQUFDLENBQUMsRUFBRSxDQUFDLEVBQUV3QixJQUFJLENBQUNDLEVBQUUsQ0FBQyxFQUFFekIsSUFBSSxDQUFDLGFBQWEsRUFBRSxDQUFDLEVBQUUsQ0FBQyxFQUFFd0IsSUFBSSxDQUFDQyxFQUFFLENBQUMsRUFDdkV6QixJQUFJLENBQUMsa0JBQWtCLEVBQUUsQ0FBQyxFQUFFLENBQUMsQ0FBQyxDQUFDLEVBQUVBLElBQUksQ0FBQyxhQUFhLEVBQUUsQ0FBQyxFQUFFLENBQUMsQ0FBQyxDQUFDLEVBQUVBLElBQUksQ0FBQyxhQUFhLEVBQUUsQ0FBQyxHQUFHLEVBQUUsQ0FBQyxDQUFDLENBQUMsRUFBRUEsSUFBSSxDQUFDLGFBQWEsRUFBRSxHQUFHLEVBQUUsQ0FBQyxDQUFDLENBQUMsRUFDeEhBLElBQUksQ0FBQyxhQUFhLEVBQUUsQ0FBQyxHQUFHLEVBQUUsQ0FBQyxDQUFDLEVBQUVBLElBQUksQ0FBQyxhQUFhLEVBQUUsQ0FBQyxDQUFDLEVBQUUsR0FBRyxDQUFDLEVBQUVBLElBQUksQ0FBQyxhQUFhLEVBQUUsQ0FBQyxHQUFHLEVBQUUsQ0FBQyxDQUFDLEVBQ3hGQSxJQUFJLENBQUMsY0FBYyxFQUFFLENBQUMsQ0FBQyxFQUFFLENBQUMsQ0FBQyxFQUFFQSxJQUFJLENBQUMsY0FBYyxFQUFFLENBQUMsRUFBRSxDQUFDLENBQUMsRUFBRUEsSUFBSSxDQUFDLGNBQWMsRUFBRSxDQUFDLEVBQUUsQ0FBQyxDQUFDLENBQUMsRUFDcEZBLElBQUksQ0FBQyxZQUFZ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QUMsQ0FBQyxFQUFFQSxJQUFJLENBQUMsaUJBQWlCLEVBQUUsQ0FBQyxFQUFFLENBQUMsQ0FBQyxFQUM5SEEsSUFBSSxDQUFDLGdCQUFnQixFQUFFLENBQUMsSUFBSSxFQUFFLENBQUMsQ0FBQyxFQUFFLENBQUMsQ0FBQyxFQUFFQSxJQUFJLENBQUMsZ0JBQWdCLEVBQUUsQ0FBQyxJQUFJLEVBQUUsQ0FBQyxDQUFDLEVBQUUsQ0FBQyxDQUFDLEVBQUVBLElBQUksQ0FBQyxnQkFBZ0IsRUFBRSxJQUFJLEVBQUUsQ0FBQyxDQUFDLEVBQUV3QixJQUFJLENBQUNDLEVBQUUsQ0FBQyxFQUNySHpCLElBQUksQ0FBQyxnQkFBZ0IsRUFBRSxDQUFDLEVBQUUsQ0FBQyxFQUFFd0IsSUFBSSxDQUFDQyxFQUFFLEdBQUcsQ0FBQyxDQUFDLEVBQUV6QixJQUFJLENBQUMsYUFBYSxFQUFFLENBQUMsQ0FBQyxFQUFFLENBQUMsRUFBRXdCLElBQUksQ0FBQ0MsRUFBRSxDQUFDLEVBQUV6QixJQUFJLENBQUMsZ0JBQWdCLEVBQUUsQ0FBQyxFQUFFLEdBQUcsRUFBRXdCLElBQUksQ0FBQ0MsRUFBRSxDQUFDLEVBQ3ZIekIsSUFBSSxDQUFDLFVBQVUsRUFBRSxDQUFDLEVBQUUsQ0FBQyxFQUFFLENBQUMsRUFBRSxHQUFHLENBQUMsRUFBRUEsSUFBSSxDQUFDLFlBQVksRUFBRSxDQUFDLENBQUMsRUFBRSxFQUFFLENBQUMsRUFBRUEsSUFBSSxDQUFDLFlBQVksRUFBRSxDQUFDLEVBQUUsRUFBRSxDQUFDLEVBQ3JGQSxJQUFJLENBQUMsY0FBYyxFQUFFLENBQUMsQ0FBQyxFQUFFLENBQUMsQ0FBQyxDQUFDLEVBQUVBLElBQUksQ0FBQyxjQUFjLEVBQUUsQ0FBQyxFQUFFLENBQUMsQ0FBQyxDQUFDLEVBQUVBLElBQUksQ0FBQyxjQUFjLEVBQUUsQ0FBQyxFQUFFLENBQUMsQ0FBQyxFQUNyRkEsSUFBSSxDQUFDLGdCQUFnQixFQUFFLENBQUMsRUFBRSxDQUFDLENBQUMsRUFBRSxDQUFDLEVBQUUsR0FBRyxDQUFDLENBQ3RDO0VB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QyxpQkFBaUIsRUFBRSxDQUFDLEVBQUUsQ0FBQyxDQUFDLENBQUMsRUFBRUEsSUFBSSxDQUFDLGlCQUFpQixFQUFFLENBQUMsRUFBRSxDQUFDLENBQUMsQ0FBQyxFQUMvRkEsSUFBSSxDQUFDLGlCQUFpQixFQUFFLENBQUMsQ0FBQyxFQUFFLENBQUMsQ0FBQyxFQUFFQSxJQUFJLENBQUMsZUFBZSxFQUFFLENBQUMsQ0FBQyxFQUFFLENBQUMsQ0FBQyxFQUFFQSxJQUFJLENBQUMsaUJBQWlCLEVBQUUsQ0FBQyxFQUFFLENBQUMsQ0FBQyxFQUFFQSxJQUFJLENBQUMsZUFBZSxFQUFFLENBQUMsRUFBRSxDQUFDLENBQUMsRUFDeEhBLElBQUksQ0FBQyxhQUFhLEVBQUUsQ0FBQyxDQUFDLEVBQUUsQ0FBQyxDQUFDLENBQUMsRUFBRUEsSUFBSSxDQUFDLGFBQWEsRUFBRSxDQUFDLEVBQUUsQ0FBQyxDQUFDLENBQUMsRUFDdkRBLElBQUksQ0FBQyxnQkFBZ0IsRUFBRSxDQUFDLEVBQUUsQ0FBQyxFQUFFLENBQUMsQ0FBQyxFQUFFQSxJQUFJLENBQUMsZ0JBQWdCLEVBQUUsQ0FBQyxHQUFHLEVBQUUsQ0FBQyxDQUFDLEVBQUUsQ0FBQyxDQUFDLEVBQUVBLElBQUksQ0FBQyxnQkFBZ0IsRUFBRSxHQUFHLEVBQUUsQ0FBQyxDQUFDLEVBQUV3QixJQUFJLENBQUNDLEVBQUUsQ0FBQyxFQUM5R3pCLElBQUksQ0FBQyxnQkFBZ0IsRUFBRSxDQUFDLENBQUMsRUFBRSxDQUFDLEVBQUV3QixJQUFJLENBQUNDLEVBQUUsR0FBRyxDQUFDLENBQUMsRUFBRXpCLElBQUksQ0FBQyxnQkFBZ0IsRUFBRSxDQUFDLEVBQUUsQ0FBQyxFQUFFLENBQUN3QixJQUFJLENBQUNDLEVBQUUsR0FBRyxDQUFDLENBQUMsRUFDdEZ6QixJQUFJLENBQUMsY0FBYyxFQUFFLENBQUMsRUFBRSxDQUFDLENBQUMsQ0FBQyxFQUFFQSxJQUFJLENBQUMsY0FBYyxFQUFFLENBQUMsRUFBRSxDQUFDLENBQUMsRUFBRUEsSUFBSSxDQUFDLFlBQVksRUFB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