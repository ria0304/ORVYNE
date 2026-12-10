import { describe, expect, it } from 'vitest'
import {
  formatCooldown, moodLabel, mostUrgentNeed, needTone, normalizePet, normalizePets,
  petPresence, remainingCooldown, type Pet,
} from './pets'

const rawPet = {
  pet_id: 'pet_abc',
  species: 'dog',
  name: 'Biscuit',
  coat_color: '#C9A96E',
  accessory: 'collar',
  needs: { fullness: 61.4, happiness: -4, energy: 999, hygiene: 'bad', bond: 12 },
  mood: 'happy',
  cooldowns: { feed: 42, play: -3, groom: 'x' },
  adopted_at: '2026-12-10T10:00:00',
}

describe('normalizePet', () => {
  it('accepts a valid API payload and clamps unsafe values', () => {
    const pet = normalizePet(rawPet)!
    expect(pet.petId).toBe('pet_abc')
    expect(pet.name).toBe('Biscuit')
    expect(pet.coatColor).toBe('#c9a96e')
    expect(pet.needs.fullness).toBe(61)
    expect(pet.needs.happiness).toBe(0)
    expect(pet.needs.energy).toBe(100)
    expect(pet.needs.hygiene).toBe(50) // non-numeric falls back to a neutral value
    expect(pet.cooldowns.feed).toBe(42)
    expect(pet.cooldowns.play).toBeUndefined()
    expect(pet.cooldowns.groom).toBeUndefined()
  })

  it('rejects malformed identity instead of rendering a broken pet', () => {
    expect(normalizePet(null)).toBeNull()
    expect(normalizePet({ ...rawPet, pet_id: '' })).toBeNull()
    expect(normalizePet({ ...rawPet, name: '  ' })).toBeNull()
    expect(normalizePet({ ...rawPet, species: 'dragon' })).toBeNull()
  })

  it('falls back to the species coat and a safe accessory', () => {
    const pet = normalizePet({ ...rawPet, coat_color: 'brown', accessory: 'jetpack' })!
    expect(pet.coatColor).toBe('#c9a96e')
    expect(pet.accessory).toBe('none')
    expect(pet.mood).toBe('happy')
  })

  it('deduplicates and drops invalid entries in a list', () => {
    const pets = normalizePets([rawPet, rawPet, { ...rawPet, pet_id: 'pet_two' }, { nope: true }])
    expect(pets.map(p => p.petId)).toEqual(['pet_abc', 'pet_two'])
    expect(normalizePets('not a list')).toEqual([])
  })
})

describe('pet helpers', () => {
  const pet: Pet = normalizePet(rawPet)!

  it('keeps only 3D-relevant fields in a presence snapshot', () => {
    const presence = petPresence(pet)
    expect(presence).toEqual({
      petId: 'pet_abc', species: 'dog', name: 'Biscuit', coatColor: '#c9a96e', accessory: 'collar', mood: 'happy',
    })
  })

  it('reports the most urgent need and its tone', () => {
    expect(mostUrgentNeed({ fullness: 50, happiness: 10, energy: 80, hygiene: 70, bond: 30 })).toEqual({ key: 'happiness', value: 10 })
    expect(needTone(10)).toBe('low')
    expect(needTone(40)).toBe('medium')
    expect(needTone(90)).toBe('high')
  })

  it('formats moods and cooldowns for humans', () => {
    expect(moodLabel('hungry')).toBe('Hungry')
    expect(formatCooldown(0)).toBe('')
    expect(formatCooldown(42)).toBe('42s')
    expect(formatCooldown(125)).toBe('2m 5s')
    expect(formatCooldown(120)).toBe('2m')
  })

  it('counts cooldowns down from the moment the list was fetched', () => {
    expect(remainingCooldown(pet, 'feed', 0)).toBe(42)
    expect(remainingCooldown(pet, 'feed', 10)).toBe(32)
    expect(remainingCooldown(pet, 'feed', 100)).toBe(0)
    expect(remainingCooldown(pet, 'rest', 0)).toBe(0)
  })
})
