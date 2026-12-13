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
  body_neutral: boolean
}

export interface MissionObjective {
  id: string
  label: string
  done: boolean
}

export interface Mission {
  id: string
  title: string
  giver: string
  description: string
  dress_code: string
  theme: string
  location_id: string
  location_label: string
  status: 'available' | 'accepted' | 'completed'
  step: number
  stars: number | null
  score: Rating | null
  objectives: MissionObjective[]
}

export interface GameState {
  success: boolean
  player: {
    display_name: string
    avatar_saved: boolean
    style_level: number
    style_xp: number
    next_level_xp: number
    title: string
    rank: string
    rank_index: number
  }
  wallet: { credits: number; currency: string; owned_count: number }
  missions: Mission[]
  active_mission: Mission | null
  unlocks: { key: string; kind: string; label: string; source: string }[]
}

export interface LookItem {
  slot: 'top' | 'outer' | 'dress' | 'bottom' | 'shoes' | 'bag' | 'necklace' | 'ring' | 'earrings' | 'bracelet'
  category: string
  item_id: string
  name: string
  color: string
}

export interface Look {
  id: string
  name: string
  note: string
  items: LookItem[]
}

export interface RewardResult {
  coins: number
  xp: number
  unlock: string | null
  unlock_label?: string
}

export type Screen = 'title' | 'avatar' | 'arrive' | 'play'
export type DrawerId =
  | 'missions' | 'map' | 'wardrobe' | 'fitting' | 'jewellery' | 'home' | 'shop'
  | 'friends' | 'stories' | 'memories' | 'studio' | 'luna' | 'settings' | 'phone'
  | 'more' | 'mirror' | 'challenge' | null

export interface LunaLine {
  id: number
  text: string
}
