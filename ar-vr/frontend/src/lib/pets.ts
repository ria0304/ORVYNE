/** Shared types and pure helpers for the virtual pet ecosystem. */

export type PetSpecies = 'dog' | 'cat' | 'bird'
export type PetMood = 'happy' | 'content' | 'sad' | 'sleepy' | 'hungry'
export type PetAccessory = 'none' | 'collar' | 'bandana' | 'hat'
export type PetNeedKey = 'fullness' | 'happiness' | 'energy' | 'hygiene' | 'bond'
export type PetCareAction = 'feed' | 'play' | 'groom' | 'rest' | 'walk' | 'train'

export interface Pet {
  petId: string
  species: PetSpecies
  name: string
  coatColor: string
  accessory: PetAccessory
  needs: Record<PetNeedKey, number>
  mood: PetMood
  cooldowns: Partial<Record<PetCareAction, number>>
  adoptedAt: string | null
}

/** The subset the 3D world needs; keeps the scene layer free of UI state. */
export interface PetPresence {
  petId: string
  species: PetSpecies
  name: string
  coatColor: string
  accessory: PetAccessory
  mood: PetMood
}

export const PET_SPECIES: Record<PetSpecies, { label: string; icon: string; defaultCoat: string; blurb: string }> = {
  dog: { label: 'Dog', icon: '🐕', defaultCoat: '#c9a96e', blurb: 'Loyal, playful and always at the door.' },
  cat: { label: 'Cat', icon: '🐈', defaultCoat: '#8d99ae', blurb: 'Independent, curious and fond of sunny spots.' },
  bird: { label: 'Bird', icon: '🐦', defaultCoat: '#7fbfa8', blurb: 'Chatty, bright and happiest perched nearby.' },
}

export const PET_SPECIES_LIST: PetSpecies[] = ['dog', 'cat', 'bird']

export const PET_NEEDS: Array<{ key: PetNeedKey; label: string; icon: string }> = [
  { key: 'fullness', label: 'Fed', icon: '🍖' },
  { key: 'happiness', label: 'Happy', icon: '💛' },
  { key: 'energy', label: 'Energy', icon: '⚡' },
  { key: 'hygiene', label: 'Clean', icon: '🫧' },
  { key: 'bond', label: 'Bond', icon: '🤝' },
]

export const PET_CARE: Record<PetCareAction, { label: string; icon: string; description: string }> = {
  feed: { label: 'Feed', icon: '🍖', description: 'Restores fullness' },
  play: { label: 'Play', icon: '🎾', description: 'Raises happiness and bond, costs energy' },
  groom: { label: 'Groom', icon: '🫧', description: 'Restores cleanliness' },
  rest: { label: 'Rest', icon: '😴', description: 'Restores energy' },
  walk: { label: 'Walk', icon: '🐾', description: 'Raises happiness and bond, costs energy' },
  train: { label: 'Train', icon: '🎓', description: 'Strengthens your bond' },
}

export const PET_CARE_LIST: PetCareAction[] = ['feed', 'play', 'groom', 'rest', 'walk', 'train']
export const PET_ACCESSORIES: PetAccessory[] = ['none', 'collar', 'bandana', 'hat']
export const PET_COAT_SWATCHES = ['#c9a96e', '#8d99ae', '#7fbfa8', '#e2b8b0', '#6b5b7b', '#f1e6cf']

const SPECIES = new Set<string>(PET_SPECIES_LIST)
const ACCESSORIES = new Set<string>(PET_ACCESSORIES)
const NEED_KEYS: PetNeedKey[] = ['fullness', 'happiness', 'energy', 'hygiene', 'bond']
const MOODS = new Set<string>(['happy', 'content', 'sad', 'sleepy', 'hungry'])
const HEX = /^#[0-9a-fA-F]{6}$/

const clampNeed = (value: unknown): number => {
  const number = Number(value)
  if (!Number.isFinite(number)) return 50
  return Math.round(Math.max(0, Math.min(100, number)))
}

/** Validate one API pet payload; returns null instead of throwing on bad data. */
export function normalizePet(raw: unknown): Pet | null {
  if (!raw || typeof raw !== 'object') return null
  const value = raw as Record<string, unknown>
  const petId = typeof value.pet_id === 'string' ? value.pet_id.trim() : ''
  const species = typeof value.species === 'string' ? value.species : ''
  const name = typeof value.name === 'string' ? value.name.trim() : ''
  if (!petId || !name || !SPECIES.has(species)) return null
  const rawNeeds = (value.needs && typeof value.needs === 'object' ? value.needs : {}) as Record<string, unknown>
  const needs = Object.fromEntries(NEED_KEYS.map(key => [key, clampNeed(rawNeeds[key])])) as Record<PetNeedKey, number>
  const rawCooldowns = (value.cooldowns && typeof value.cooldowns === 'object' ? value.cooldowns : {}) as Record<string, unknown>
  const cooldowns: Partial<Record<PetCareAction, number>> = {}
  for (const action of PET_CARE_LIST) {
    const remaining = Number(rawCooldowns[action])
    if (Number.isFinite(remaining) && remaining > 0) cooldowns[action] = Math.round(remaining)
  }
  const accessory = typeof value.accessory === 'string' && ACCESSORIES.has(value.accessory) ? value.accessory as PetAccessory : 'none'
  const coatColor = typeof value.coat_color === 'string' && HEX.test(value.coat_color) ? value.coat_color.toLowerCase() : PET_SPECIES[species as PetSpecies].defaultCoat
  const mood = typeof value.mood === 'string' && MOODS.has(value.mood) ? value.mood as PetMood : 'content'
  return {
    petId,
    species: species as PetSpecies,
    name: name.slice(0, 40),
    coatColor,
    accessory,
    needs,
    mood,
    cooldowns,
    adoptedAt: typeof value.adopted_at === 'string' ? value.adopted_at : null,
  }
}

export function normalizePets(raw: unknown): Pet[] {
  if (!Array.isArray(raw)) return []
  const seen = new Set<string>()
  const pets: Pet[] = []
  for (const entry of raw) {
    const pet = normalizePet(entry)
    if (!pet || seen.has(pet.petId)) continue
    seen.add(pet.petId)
    pets.push(pet)
  }
  return pets
}

export function petPresence(pet: Pet): PetPresence {
  return {
    petId: pet.petId,
    species: pet.species,
    name: pet.name,
    coatColor: pet.coatColor,
    accessory: pet.accessory,
    mood: pet.mood,
  }
}

export function moodLabel(mood: PetMood): string {
  switch (mood) {
    case 'happy': return 'Happy'
    case 'sleepy': return 'Sleepy'
    case 'hungry': return 'Hungry'
    case 'sad': return 'Needs attention'
    default: return 'Content'
  }
}

/** Lowest need drives the hint shown on the pet card. */
export function mostUrgentNeed(needs: Record<PetNeedKey, number>): { key: PetNeedKey; value: number } {
  let best: { key: PetNeedKey; value: number } = { key: 'fullness', value: needs.fullness }
  for (const key of NEED_KEYS) if (needs[key] < best.value) best = { key, value: needs[key] }
  return best
}

export function needTone(value: number): 'low' | 'medium' | 'high' {
  if (value <= 25) return 'low'
  if (value <= 55) return 'medium'
  return 'high'
}

export function formatCooldown(seconds: number): string {
  const value = Math.max(0, Math.round(seconds))
  if (value <= 0) return ''
  if (value < 60) return `${value}s`
  const minutes = Math.floor(value / 60)
  const rest = value % 60
  return rest ? `${minutes}m ${rest}s` : `${minutes}m`
}

export function remainingCooldown(pet: Pet, action: PetCareAction, secondsSinceFetch: number): number {
  const base = pet.cooldowns[action] ?? 0
  return Math.max(0, base - Math.max(0, secondsSinceFetch))
}
