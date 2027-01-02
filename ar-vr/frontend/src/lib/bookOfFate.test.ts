import { describe, expect, it } from 'vitest'
import { emptyJourney } from './journey'
import { BOOK_CHAPTER_ORDER, distinctSessionVenueIds, evaluateBook, loadBookPage, loadVisitedVenues, nearestUnvisitedDestination, saveBookPage, saveVisitedVenues, type BookSignals } from './bookOfFate'

const fresh: BookSignals = {
  journey: emptyJourney(),
  hasHome: false,
  styled: false,
  venuesVisited: 0,
  keepsake: false,
}

describe('evaluateBook', () => {
  it('opens on the prologue with the threshold being lived', () => {
    const book = evaluateBook(fresh)
    expect(book.chapters.map(chapter => chapter.id)).toEqual([...BOOK_CHAPTER_ORDER])
    expect(book.chapters[0].status).toBe('written')
    expect(book.currentId).toBe('threshold')
    expect(book.chapters.find(chapter => chapter.id === 'threshold')?.status).toBe('current')
    expect(book.chapters.find(chapter => chapter.id === 'epilogue')?.status).toBe('unwritten')
    expect(book.written).toBe(1)
  })

  it('writes chapters from real signals only', () => {
    const book = evaluateBook({
      ...fresh,
      hasHome: true,
      journey: { ...emptyJourney(), home: true, style: true },
      styled: true,
    })
    expect(book.chapters.find(chapter => chapter.id === 'threshold')?.complete).toBe(true)
    expect(book.chapters.find(chapter => chapter.id === 'mirror')?.complete).toBe(true)
    expect(book.currentId).toBe('galleria')
  })

  it('counts a destination visit toward the wider world', () => {
    const book = evaluateBook({ ...fresh, venuesVisited: 2 })
    expect(book.chapters.find(chapter => chapter.id === 'wider-world')?.complete).toBe(true)
  })

  it('counts a keepsake toward the chronicle chapter', () => {
    const book = evaluateBook({ ...fresh, keepsake: true })
    expect(book.chapters.find(chapter => chapter.id === 'chronicle')?.complete).toBe(true)
  })

  it('opens the epilogue when the whole journey is lived', () => {
    const full = {
      ...fresh,
      hasHome: true,
      styled: true,
      venuesVisited: 3,
      keepsake: true,
      journey: { home: true, style: true, shop: true, discover: true, drive: true, belong: true },
    }
    const book = evaluateBook(full)
    expect(book.written).toBe(book.total)
    expect(book.chapters[book.chapters.length - 1].status).toBe('current')
    expect(book.currentId).toBe('epilogue')
  })

  it('reports earned depth and progress from real counts', () => {
    const book = evaluateBook({
      ...fresh,
      venuesVisited: 6,
      wears: 4,
      npcConversations: 3,
      keepsakes: 2,
    })
    const wider = book.chapters.find(chapter => chapter.id === 'wider-world')!
    expect(wider.depth).toBeCloseTo(6 / 24)
    expect(wider.progress).toBe('6 of 24 doors opened — 18 still closed.')
    const mirror = book.chapters.find(chapter => chapter.id === 'mirror')!
    expect(mirror.progress).toBe('You have worn what you chose ×4.')
    expect(mirror.depth).toBeGreaterThan(0)
    const neighbours = book.chapters.find(chapter => chapter.id === 'neighbours')!
    expect(neighbours.complete).toBe(true)
    expect(neighbours.progress).toBe('You have talked with your neighbours ×3.')
    const chronicle = book.chapters.find(chapter => chapter.id === 'chronicle')!
    expect(chronicle.complete).toBe(true)
    expect(chronicle.progress).toBe('2 keepsakes kept.')
    // Companions adopted are part of what the chronicle chapter keeps.
    const withPets = evaluateBook({ ...fresh, keepsakes: 2, pets: 1 })
    expect(withPets.chapters.find(chapter => chapter.id === 'chronicle')?.progress)
      .toBe('2 keepsakes kept, 1 companion at your side.')
    const allDoors = evaluateBook({ ...fresh, venuesVisited: 24 })
    expect(allDoors.chapters.find(chapter => chapter.id === 'wider-world')?.progress).toBe('All 24 doors opened.')
    // No deeds yet: no fabricated progress lines.
    const freshBook = evaluateBook(fresh)
    expect(freshBook.chapters.every(chapter => chapter.progress === '')).toBe(true)
  })

  it('extracts distinct known venues from a gateway sessions payload', () => {
    const payload = {
      sessions: [
        { destination_id: 'orvyne-museum' },
        { destination_id: 'orvyne-museum' },
        { destination_id: 'orvyne-beach' },
        { destination_id: 'gone' },
        'junk',
        { no_id: true },
      ],
    }
    expect(distinctSessionVenueIds(payload)).toEqual(['orvyne-museum', 'orvyne-beach'])
    expect(distinctSessionVenueIds(null)).toEqual([])
    expect(distinctSessionVenueIds({})).toEqual([])
  })

  it('persists visited venues per user and drops unknown ids', () => {
    const data = new Map<string, string>()
    const storage = {
      getItem: (key: string) => data.get(key) ?? null,
      setItem: (key: string, value: string) => { data.set(key, value) },
    }
    saveVisitedVenues('user-a', ['orvyne-museum', 'orvyne-museum', 'gone'], storage)
    expect(loadVisitedVenues('user-a', storage)).toEqual(['orvyne-museum'])
    expect(loadVisitedVenues('user-b', storage)).toEqual([])
    expect(loadVisitedVenues('', storage)).toEqual([])
  })

  it('counts completed activities alongside opened doors', () => {
    const book = evaluateBook({ ...fresh, venuesVisited: 2, activitiesCompleted: 3 })
    expect(book.chapters.find(chapter => chapter.id === 'wider-world')?.progress)
      .toBe('2 of 24 doors opened — 22 still closed · 3 activities completed.')
    const all = evaluateBook({ ...fresh, venuesVisited: 24, activitiesCompleted: 1 })
    expect(all.chapters.find(chapter => chapter.id === 'wider-world')?.progress)
      .toBe('All 24 doors opened · 1 activity completed.')
  })

  it('finds the nearest unvisited destination entrance', () => {
    const entrances = [
      { destinationId: 'far', position: { x: 100, z: 0 } },
      { destinationId: 'near-done', position: { x: 3, z: 4 } },
      { destinationId: 'near-open', position: { x: 6, z: 8 } },
    ]
    expect(nearestUnvisitedDestination(entrances, ['near-done'], { x: 0, z: 0 })).toBe('near-open')
    expect(nearestUnvisitedDestination(entrances, ['far', 'near-done', 'near-open'], { x: 0, z: 0 })).toBeNull()
    expect(nearestUnvisitedDestination([], [], { x: 0, z: 0 })).toBeNull()
  })

  it('reports stories lived to their end in the epilogue', () => {
    const book = evaluateBook({ ...fresh, storiesLived: 2, storiesTotal: 4 })
    const epilogue = book.chapters.find(chapter => chapter.id === 'epilogue')!
    expect(epilogue.progress).toBe('You have lived 2 of 4 stories to their end.')
    expect(epilogue.depth).toBeCloseTo(0.5)
    // No catalogue known: still reports the lived count honestly.
    const unnamed = evaluateBook({ ...fresh, storiesLived: 1 })
    expect(unnamed.chapters.find(chapter => chapter.id === 'epilogue')?.progress)
      .toBe('You have lived 1 story to their end.')
    // Stories alone never complete the epilogue — the journey still gates it.
    expect(book.chapters.find(chapter => chapter.id === 'epilogue')?.complete).toBe(false)
  })

  it('persists the last-read page per user and rejects unknown chapters', () => {
    const data = new Map<string, string>()
    const storage = {
      getItem: (key: string) => data.get(key) ?? null,
      setItem: (key: string, value: string) => { data.set(key, value) },
    }
    expect(loadBookPage('user-a', storage)).toBeNull()
    saveBookPage('user-a', 'wider-world', storage)
    expect(loadBookPage('user-a', storage)).toBe('wider-world')
    expect(loadBookPage('user-b', storage)).toBeNull()
    data.set('orvyne.book-page.v1.user-a', 'not-a-chapter')
    expect(loadBookPage('user-a', storage)).toBeNull()
  })

  it('every chapter carries narration and an honest hint', () => {
    const book = evaluateBook(fresh)
    for (const chapter of book.chapters) {
      expect(chapter.narration.length).toBeGreaterThanOrEqual(2)
      expect(chapter.hint.length).toBeGreaterThan(10)
      expect(chapter.title).toContain(chapter.id === 'prologue' ? 'Prologue' : chapter.id === 'epilogue' ? 'Epilogue' : 'Chapter')
    }
  })
})
