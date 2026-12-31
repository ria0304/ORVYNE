export interface ScoreBreakdown {
  theme: number
  harmony: number
  occasion: number
  originality: number
}

export interface Rating {
  total: number
  stars: 1 | 2 | 3
  breakdown: ScoreBreakdown
  theme: string
  judge: string
  /** Pack 3: 'local-deterministic' when the gateway judged it; WYA scores are labelled when really used. */
  source?: string
  body_neutral: boolean
  /** Compact submitted look stored by the gateway (Pack 5 timeline). */
  items?: { slot: string; category: string; color: string; name: string }[]
}

export interface MissionObjective {
  id: string
  label: string
  done: boolean
}

export interface Mission {
  id: string
  title: string
  season?: string | null
  giver: string
  giver_id?: string | null
  description: string
  dress_code: string
  theme: string
  theme_tags?: string[]
  location_id: string
  location_label: string
  time_limit_seconds?: number
  requires?: string | null
  min_rank_index?: number
  locked_reason?: string | null
  status: 'available' | 'accepted' | 'completed'
  step: number
  stars: number | null
  score: Rating | null
  objectives: MissionObjective[]
}

export interface NpcFriendshipState {
  npc_id: string
  name: string
  role: string
  points: number
  level: number
  talks: number
  seen_looks: { label: string | null; day: number | null; location: string }[]
  memories?: { kind: string; label: string; day: number | null; location: string }[]
}

export interface AchievementState {
  id: string
  category: string
  label: string
  description: string
  unlocked: boolean
  unlocked_at: string | null
}

export interface GameState {
  success: boolean
  player: {
    display_name: string
    avatar_saved: boolean
    style_level: number
    style_xp: number
    level_base_xp?: number
    next_level_xp: number
    title: string
    rank: string
    rank_index: number
  }
  wallet: { credits: number; currency: string; owned_count: number }
  missions: Mission[]
  active_mission: Mission | null
  npcs?: NpcFriendshipState[]
  achievements?: AchievementState[]
  unlocks: { key: string; kind: string; label: string; source: string }[]
}

export interface LookItem {
  slot: 'top' | 'outer' | 'dress' | 'bottom' | 'shoes' | 'bag' | 'necklace' | 'ring' | 'earrings' | 'bracelet' | 'watch'
  category: string
  item_id: string
  name: string
  color: string
  /** Priority 3 fitting: fabric drives the cloth preset; size/ease drive garment radius. */
  fabric?: string
  size?: string
  ease?: number
  /** Priority 2: garment photo texture + optional 3D asset, drawn on the avatar. */
  image_url?: string
  asset_url?: string
  /** Provenance for the shared-avatar outfit record (wya | tryon | velaris | crafted | custom). */
  source?: 'wya' | 'tryon' | 'velaris' | 'crafted' | 'custom'
  metadata?: Record<string, unknown>
  /** Canonical ownership flags from the appearance resolver. */
  ownership?: 'gateway' | 'external'
  owned?: boolean | null
}

export interface Look {
  id: string
  name: string
  note: string
  items: LookItem[]
}

export interface ClientReaction {
  giver: string
  line: string
  mood: 'delighted' | 'pleased' | 'unsure' | string
  stars: number
}

export interface RewardResult {
  coins: number
  xp: number
  unlock: string | null
  unlock_label?: string
  client_reaction?: ClientReaction | null
}

export type Screen = 'title' | 'avatar' | 'arrive' | 'play'
export type DrawerId =
  | 'missions' | 'map' | 'wardrobe' | 'fitting' | 'jewellery' | 'home' | 'shop' | 'crafting' | 'production'
  | 'friends' | 'stories' | 'memories' | 'studio' | 'luna' | 'settings' | 'phone' | 'agents'
  | 'more' | 'mirror' | 'challenge' | 'style' | 'events' | null

/** Style Daybook tabs (Passport, Colour Season, … Photo Match). */
export type StyleTab =
  | 'passport' | 'season' | 'forecast' | 'thrift'
  | 'magazine' | 'dance' | 'costume' | 'photo' | 'capsule' | 'production'

export interface HomeFurnitureItem {
  id: string
  kind: string
  room_id: string
  /** Floor the piece sits on (multi-floor homes; legacy pieces inherit their room's floor). */
  floor_id?: string
  x: number
  z: number
  rotation: number
  color: string
  /** Uniform furniture scale (default 1, clamped 0.5–2 by the gateway). */
  scale?: number
}

/** One storey of the player's home (single source of truth: gateway plan). */
export interface HomeFloor {
  id: string
  label: string
  elevation: number
  height: number
}

/** Stairs/elevator connecting two adjacent floors inside the plan. */
export interface HomeVerticalLink {
  id: string
  kind: 'stairs' | 'elevator'
  from_floor: string
  to_floor: string
  x: number
  z: number
}

export interface HomeBuildStateData {
  /** Present when this payload was loaded for a home visit (Priority 4). */
  host_user_id?: string
  /** True for a visited host's home: display everything, edit nothing. */
  read_only?: boolean
  /** Collaborator sessions may edit the visited host's build. */
  can_edit?: boolean
  plan: Record<string, unknown>
  /** Multi-floor storeys (absent on legacy saves = single ground floor). */
  floors?: HomeFloor[]
  /** Stair/elevator links between adjacent floors. */
  verticalLinks?: HomeVerticalLink[]
  rooms: { id: string; label: string; x: number; z: number; w: number; d: number; function: string; wallColor: string; floor_id?: string }[]
  furniture: HomeFurnitureItem[]
  wallColors: Record<string, string>
  floorStyle: string
  lighting: string
  roomFunctions: Record<string, string>
  /** Per-room lighting preset overrides (room id -> preset). */
  roomLighting?: Record<string, string>
  /** Server revision used for optimistic-concurrency saves (collaboration). */
  revision?: number
  palette: string[]
  harmony?: { score: number; aspects: Record<string, number>; suggestions: string[] }
}

export interface LunaLine {
  id: number
  text: string
}
