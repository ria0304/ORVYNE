import { describe, expect, it } from 'vitest'
import {
  BUILD_DRAFT_STORAGE_KEY, BUILD_DRAFT_TTL_MS, buildDraftStorageKey, clearBuildDraft, isDraft, loadBuildDraft,
  saveBuildDraft, type Draft, type DraftStorage,
} from './buildDraft'

const OWNER = 'user-a:self'

const memoryStorage = (): DraftStorage & { data: Map<string, string> } => {
  const data = new Map<string, string>()
  return {
    data,
    getItem: key => data.get(key) ?? null,
    setItem: (key, value) => { data.set(key, value) },
    removeItem: key => { data.delete(key) },
  }
}

const draft = (overrides: Partial<Draft> = {}): Draft => ({
  rooms: [{ id: 'living', label: 'Living room', x: 0, z: 0, w: 4, d: 3, function: 'lounge', wallColor: '#5b4c63' }],
  furniture: [{ id: 'sofa-1', kind: 'sofa', room_id: 'living', x: 1, z: 1, rotation: 0, color: '#333' }],
  wallColors: { living: '#5b4c63' },
  floorStyle: 'wood',
  lighting: 'warm',
  roomFunctions: { living: 'lounge' },
  roomLighting: {},
  palette: ['#5b4c63'],
  ...overrides,
})

const ownerKey = (owner = OWNER) => buildDraftStorageKey(owner)!

describe('build draft recovery', () => {
  it('round-trips a draft through storage', () => {
    const storage = memoryStorage()
    saveBuildDraft(draft(), OWNER, 1000, storage)
    expect(loadBuildDraft(OWNER, 2000, BUILD_DRAFT_TTL_MS, storage)).toEqual(draft())
  })

  it('expires drafts past the TTL and removes them', () => {
    const storage = memoryStorage()
    saveBuildDraft(draft(), OWNER, 1000, storage)
    expect(loadBuildDraft(OWNER, 1000 + BUILD_DRAFT_TTL_MS + 1, BUILD_DRAFT_TTL_MS, storage)).toBeNull()
    expect(storage.data.has(ownerKey())).toBe(false)
  })

  it('discards malformed JSON and wrong versions', () => {
    const storage = memoryStorage()
    storage.setItem(ownerKey(), '{not json')
    expect(loadBuildDraft(OWNER, 2000, BUILD_DRAFT_TTL_MS, storage)).toBeNull()
    storage.setItem(ownerKey(), JSON.stringify({ version: 2, savedAt: 1000, draft: draft() }))
    expect(loadBuildDraft(OWNER, 2000, BUILD_DRAFT_TTL_MS, storage)).toBeNull()
  })

  it('rejects a draft with the wrong shape', () => {
    const storage = memoryStorage()
    storage.setItem(ownerKey(), JSON.stringify({ version: 1, savedAt: 1000, draft: { rooms: 'nope' } }))
    expect(loadBuildDraft(OWNER, 2000, BUILD_DRAFT_TTL_MS, storage)).toBeNull()
  })

  it('clears on demand and tolerates a missing storage', () => {
    const storage = memoryStorage()
    saveBuildDraft(draft(), OWNER, 1000, storage)
    clearBuildDraft(OWNER, storage)
    expect(storage.data.size).toBe(0)
    expect(() => saveBuildDraft(draft(), OWNER, 1000, null)).not.toThrow()
    expect(loadBuildDraft(OWNER, 2000, BUILD_DRAFT_TTL_MS, null)).toBeNull()
  })

  it('guards the draft shape directly', () => {
    expect(isDraft(draft())).toBe(true)
    expect(isDraft({ ...draft(), furniture: [{ id: 'x' }] })).toBe(false)
    expect(isDraft(null)).toBe(false)
  })

  it('isolates drafts by account and target home', () => {
    const storage = memoryStorage()
    const ownDraft = draft({ lighting: 'warm' })
    const hostDraft = draft({ lighting: 'studio' })
    const otherAccountDraft = draft({ lighting: 'bright' })
    saveBuildDraft(ownDraft, 'alice:self', 1000, storage)
    saveBuildDraft(hostDraft, 'alice:host-1', 1000, storage)
    expect(loadBuildDraft('alice:self', 2000, BUILD_DRAFT_TTL_MS, storage)).toEqual(ownDraft)
    expect(loadBuildDraft('alice:host-1', 2000, BUILD_DRAFT_TTL_MS, storage)).toEqual(hostDraft)
    expect(loadBuildDraft('bob:self', 2000, BUILD_DRAFT_TTL_MS, storage)).toBeNull()
    saveBuildDraft(otherAccountDraft, 'bob:self', 1000, storage)
    expect(loadBuildDraft('alice:self', 2000, BUILD_DRAFT_TTL_MS, storage)).toEqual(ownDraft)
    expect(loadBuildDraft('bob:self', 2000, BUILD_DRAFT_TTL_MS, storage)).toEqual(otherAccountDraft)
  })

  it('ignores the old unscoped global key and blank scopes', () => {
    const storage = memoryStorage()
    storage.setItem(BUILD_DRAFT_STORAGE_KEY, JSON.stringify({ version: 1, savedAt: 1000, draft: draft() }))
    expect(loadBuildDraft(OWNER, 2000, BUILD_DRAFT_TTL_MS, storage)).toBeNull()
    expect(buildDraftStorageKey('   ')).toBeNull()
    saveBuildDraft(draft(), '   ', 1000, storage)
    expect(storage.data.has(BUILD_DRAFT_STORAGE_KEY)).toBe(true)
    expect(storage.data.size).toBe(1)
  })
})
