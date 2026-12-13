import { describe, expect, it } from 'vitest'
import { emptyJourney } from './journey'
import { BOOK_CHAPTER_ORDER, evaluateBook, type BookSignals } from './bookOfFate'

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

  it('every chapter carries narration and an honest hint', () => {
    const book = evaluateBook(fresh)
    for (const chapter of book.chapters) {
      expect(chapter.narration.length).toBeGreaterThanOrEqual(2)
      expect(chapter.hint.length).toBeGreaterThan(10)
      expect(chapter.title).toContain(chapter.id === 'prologue' ? 'Prologue' : chapter.id === 'epilogue' ? 'Epilogue' : 'Chapter')
    }
  })
})
