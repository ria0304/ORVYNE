/**
 * Reusable interactive-object behaviour for the 3D client.
 *
 * Mirrors the gateway's `world_objects` state machine so the UI can respond
 * immediately while the server remains authoritative. Each object *kind*
 * declares its actions and defaults; no object needs a bespoke handler.
 */

export type WorldObjectKind =
  | 'door' | 'elevator' | 'escalator' | 'furniture' | 'info_display'
  | 'vending_machine' | 'atm' | 'bench' | 'sign' | 'streetlight'
  | 'decoration' | 'transit_interface' | 'environmental_control'
  | 'bookshelf' | 'stage' | 'photospot' | 'crafting_table'

export interface InteractionDefinition {
  kind: WorldObjectKind
  label: string
  actions: readonly string[]
  defaults: Record<string, string | number | boolean>
}

export const OBJECT_INTERACTIONS: Record<WorldObjectKind, InteractionDefinition> = {
  door: { kind: 'door', label: 'Door', actions: ['open', 'close', 'lock', 'unlock', 'inspect'], defaults: { open: false, locked: false } },
  elevator: { kind: 'elevator', label: 'Elevator', actions: ['call', 'ride_up', 'ride_down', 'open_doors', 'close_doors', 'inspect'], defaults: { floor: 0, max_floor: 3, doors_open: false } },
  escalator: { kind: 'escalator', label: 'Escalator', actions: ['ride_up', 'ride_down', 'inspect'], defaults: { direction: 'up' } },
  furniture: { kind: 'furniture', label: 'Furniture', actions: ['sit', 'stand', 'inspect'], defaults: { occupied: false, mode: 'idle' } },
  info_display: { kind: 'info_display', label: 'Information display', actions: ['read', 'next', 'inspect'], defaults: { page: 0 } },
  vending_machine: { kind: 'vending_machine', label: 'Vending machine', actions: ['browse', 'dispense', 'inspect'], defaults: { dispensed: 0, last_item: null as unknown as string } },
  atm: { kind: 'atm', label: 'Virtual-credit ATM', actions: ['balance', 'inspect'], defaults: { last_action: null as unknown as string } },
  bench: { kind: 'bench', label: 'Bench', actions: ['sit', 'stand', 'inspect'], defaults: { occupied: false } },
  sign: { kind: 'sign', label: 'Sign', actions: ['read', 'inspect'], defaults: { reads: 0 } },
  streetlight: { kind: 'streetlight', label: 'Streetlight', actions: ['toggle', 'inspect'], defaults: { on: true } },
  decoration: { kind: 'decoration', label: 'Decoration', actions: ['rotate', 'inspect'], defaults: { rotation: 0 } },
  transit_interface: { kind: 'transit_interface', label: 'Transit interface', actions: ['routes', 'depart', 'inspect'], defaults: { route: 'orvyne-loop' } },
  environmental_control: { kind: 'environmental_control', label: 'Environmental controls', actions: ['cycle', 'inspect'], defaults: { preset: 'day' } },
  bookshelf: { kind: 'bookshelf', label: 'Bookshelf', actions: ['read', 'collect', 'inspect'], defaults: { reads: 0 as number, collected: 0 as number } },
  stage: { kind: 'stage', label: 'Stage', actions: ['dance', 'perform', 'inspect'], defaults: { occupied: false as boolean } },
  photospot: { kind: 'photospot', label: 'Photography spot', actions: ['capture', 'challenge', 'inspect'], defaults: { captures: 0 as number } },
  crafting_table: { kind: 'crafting_table', label: 'Crafting table', actions: ['craft', 'inspect'], defaults: { progress: 0 as number } },
}

export const ENVIRONMENT_PRESETS = ['day', 'evening', 'night', 'rain', 'clear'] as const

export interface InteractionResult {
  state: Record<string, string | number | boolean | null>
  message: string
  changed: boolean
}

export function defaultObjectState(kind: WorldObjectKind): Record<string, string | number | boolean | null> {
  return { ...OBJECT_INTERACTIONS[kind].defaults }
}

/**
 * Apply one action locally. The result is optimistic UI only; the gateway
 * response replaces it after `/api/world/objects/interact` completes.
 */
export function applyInteraction(
  kind: WorldObjectKind,
  state: Readonly<Record<string, string | number | boolean | null>>,
  action: string,
  payload: { item?: string } = {},
): InteractionResult {
  const definition = OBJECT_INTERACTIONS[kind]
  if (!definition.actions.includes(action)) {
    return { state: { ...state }, message: `Unsupported action: ${action}`, changed: false }
  }
  const next: Record<string, string | number | boolean | null> = { ...definition.defaults, ...state }
  switch (kind) {
    case 'door':
      if (action === 'open') {
        if (next.locked) return { state: next, message: 'The door is locked', changed: false }
        next.open = true
      } else if (action === 'close') next.open = false
      else if (action === 'lock') { next.locked = true; next.open = false }
      else if (action === 'unlock') next.locked = false
      break
    case 'elevator': {
      const floor = Number(next.floor ?? 0)
      const top = Number(next.max_floor ?? 3)
      if (action === 'call' || action === 'open_doors') next.doors_open = true
      else if (action === 'close_doors') next.doors_open = false
      else if (action === 'ride_up') next.floor = Math.min(top, floor + 1)
      else if (action === 'ride_down') next.floor = Math.max(0, floor - 1)
      break
    }
    case 'escalator':
      next.direction = action === 'ride_up' ? 'up' : 'down'
      break
    case 'furniture':
      next.occupied = action === 'sit'
      next.mode = action === 'sit' ? 'seated' : 'idle'
      break
    case 'bench':
      next.occupied = action === 'sit'
      break
    case 'info_display':
      if (action === 'next') next.page = Number(next.page ?? 0) + 1
      break
    case 'vending_machine':
      if (action === 'dispense') {
        if (!payload.item) return { state: next, message: 'Choose an item to dispense', changed: false }
        next.dispensed = Number(next.dispensed ?? 0) + 1
        next.last_item = payload.item
      }
      break
    case 'atm':
      if (action === 'balance') next.last_action = 'balance'
      break
    case 'sign':
      next.reads = Number(next.reads ?? 0) + 1
      break
    case 'streetlight':
      next.on = !next.on
      break
    case 'decoration':
      next.rotation = (Number(next.rotation ?? 0) + 90) % 360
      break
    case 'environmental_control': {
      const index = ENVIRONMENT_PRESETS.indexOf(String(next.preset) as typeof ENVIRONMENT_PRESETS[number])
      next.preset = ENVIRONMENT_PRESETS[(index + 1) % ENVIRONMENT_PRESETS.length]
      break
    }
    case 'transit_interface':
      if (action === 'depart') next.last_departure = Date.now()
      break
  }
  return { state: next, message: `${definition.label}: ${action}`, changed: true }
}

export function interactionHint(kind: WorldObjectKind): string {
  const definition = OBJECT_INTERACTIONS[kind]
  return `${definition.label} · ${definition.actions.filter(action => action !== 'inspect').join(', ')}`
}
