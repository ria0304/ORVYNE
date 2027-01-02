import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import {
  createAlbum, getStory, listAlbums, listInteractiveObjects, listStories,
  startStory, visitDestination,
} from './studio'

const storage = new Map<string, string>()
const jsonResponse = (body: unknown, status = 200, statusText = 'OK') =>
  new Response(JSON.stringify(body), { status, statusText, headers: { 'Content-Type': 'application/json' } })

describe('Phase 6 creative ecosystem clients', () => {
  beforeEach(() => {
    storage.clear()
    vi.stubGlobal('localStorage', {
      getItem: (key: string) => storage.get(key) ?? null,
      setItem: (key: string, value: string) => void storage.set(key, value),
      removeItem: (key: string) => void storage.delete(key),
    })
  })

  afterEach(() => {
    vi.unstubAllGlobals()
    vi.restoreAllMocks()
  })

  it('lists stories and fetches one story', async () => {
    const fetchMock = vi.fn().mockImplementation(async () => jsonResponse({ stories: [{ story_id: 's1', title: 'Tide' }] }))
    vi.stubGlobal('fetch', fetchMock)
    const stories = await listStories()
    expect(fetchMock.mock.calls[0][0]).toContain('/api/stories')
    expect(stories.stories).toHaveLength(1)
    await getStory('s1')
    expect(fetchMock.mock.calls[1][0]).toContain('/api/stories/s1')
  })

  it('starts a story with the replay flag', async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse({ story_id: 's1', status: 'active' }))
    vi.stubGlobal('fetch', fetchMock)
    await startStory('s1', false)
    const init = fetchMock.mock.calls[0][1] as RequestInit
    expect(fetchMock.mock.calls[0][0]).toContain('/api/stories/s1/start')
    expect(init.method).toBe('POST')
    expect(JSON.parse(String(init.body))).toEqual({ replay: false })
  })

  it('lists albums and creates one', async () => {
    const fetchMock = vi.fn()
      .mockResolvedValueOnce(jsonResponse({ albums: [], shared: [], max_albums: 4 }))
      .mockResolvedValueOnce(jsonResponse({ album_id: 'a1', title: 'Night' }))
    vi.stubGlobal('fetch', fetchMock)
    const list = await listAlbums()
    expect(list.max_albums).toBe(4)
    await createAlbum({ title: 'Night' })
    expect(fetchMock.mock.calls[1][0]).toContain('/api/albums')
    const init = fetchMock.mock.calls[1][1] as RequestInit
    expect(init.method).toBe('POST')
    expect(JSON.parse(String(init.body))).toEqual({ title: 'Night' })
  })

  it('lists interactive objects', async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse({ objects: [] }))
    vi.stubGlobal('fetch', fetchMock)
    const objects = await listInteractiveObjects()
    expect(fetchMock.mock.calls[0][0]).toContain('/api/world/objects')
    expect(objects.objects).toEqual([])
  })

  it('records a destination visit with the destination id and category', async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse({ destination_id: 'beach', category: 'recreational', visit_count: 1 }))
    vi.stubGlobal('fetch', fetchMock)
    await visitDestination('beach')
    const init = fetchMock.mock.calls[0][1] as RequestInit
    expect(fetchMock.mock.calls[0][0]).toContain('/api/world/destinations/beach/visit')
    expect(JSON.parse(String(init.body))).toEqual({ destination_id: 'beach', category: 'recreational' })
  })
})
