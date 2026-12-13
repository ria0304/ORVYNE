/**
 * The Book of Fate: an open book bound to the life being lived in ORVYNE.
 *
 * The left page is the contents — every chapter of the story so far, marked
 * written, being lived, or still unwritten. The right page is the chapter
 * itself: honest prose about what the player actually did, or a promise of
 * what would turn the page. Chapters are written by deeds (walking home,
 * shaping an avatar, entering destinations, driving, talking, keeping
 * memories), never by clicking the book.
 */
import { useEffect, useMemo, useState, type CSSProperties } from 'react'
import { evaluateBook, type BookChapterId, type BookSignals } from '../lib/bookOfFate'

const ACTION_LABELS: Partial<Record<BookChapterId, string>> = {
  threshold: 'Step inside',
  mirror: 'Open my wardrobe',
  galleria: 'Head to the Galleria',
  'wider-world': 'Find a destination',
  'open-road': 'Find my cruiser',
  neighbours: 'Find my neighbours',
  chronicle: 'Open my memories',
}

const backdropStyle: CSSProperties = {
  position: 'fixed', inset: 0, zIndex: 90, display: 'grid', placeItems: 'center',
  background: 'rgba(10, 8, 14, 0.72)', padding: 16, overflowY: 'auto',
}
const bookStyle: CSSProperties = {
  width: 'min(920px, 100%)', borderRadius: 10, overflow: 'hidden',
  background: 'linear-gradient(100deg, #f3e9d2 0%, #efe3c8 47%, #d9c9a3 50%, #efe3c8 53%, #f6eeda 100%)',
  color: '#3a2c1c', boxShadow: '0 24px 60px rgba(0,0,0,0.55), inset 0 0 0 1px rgba(120,90,40,0.35)',
  fontFamily: 'Georgia, "Times New Roman", serif', animation: 'ory-fade-up 0.35s ease both',
}
const spreadStyle: CSSProperties = { display: 'grid', gridTemplateColumns: 'minmax(220px, 0.9fr) 1.4fr', minHeight: 420 }
const leftPageStyle: CSSProperties = { padding: '22px 18px 18px 26px', borderRight: '1px solid rgba(120,90,40,0.35)' }
const rightPageStyle: CSSProperties = { padding: '26px 30px 22px 24px' }
const eyebrowStyle: CSSProperties = { fontSize: '0.68rem', letterSpacing: '0.22em', textTransform: 'uppercase', color: '#8a6d3b', margin: '0 0 6px' }
const titleStyle: CSSProperties = { fontFamily: 'var(--ory-font-display), Georgia, serif', fontSize: '1.5rem', lineHeight: 1.2, margin: '0 0 0.6rem', color: '#43311d' }
const bodyStyle: CSSProperties = { fontSize: '0.98rem', lineHeight: 1.65, margin: '0 0 0.8rem' }
const hintStyle: CSSProperties = { ...bodyStyle, fontStyle: 'italic', color: '#6b5322', borderTop: '1px solid rgba(120,90,40,0.3)', paddingTop: '0.7rem' }
const progressStyle: CSSProperties = { ...bodyStyle, fontSize: '0.9rem', color: '#6b5322', marginTop: '-0.2rem' }
const chapterButtonStyle = (active: boolean, status: string): CSSProperties => ({
  display: 'flex', width: '100%', alignItems: 'baseline', gap: 8, textAlign: 'left',
  background: active ? 'rgba(150,110,50,0.16)' : 'transparent', border: 'none', borderRadius: 6,
  padding: '0.45rem 0.5rem', cursor: 'pointer', color: status === 'unwritten' ? '#9a8663' : '#43311d',
  fontFamily: 'inherit', fontSize: '0.92rem',
})
const pageButtonStyle: CSSProperties = {
  background: 'rgba(120,90,40,0.12)', color: '#43311d', border: '1px solid rgba(120,90,40,0.4)',
  borderRadius: 999, padding: '0.4rem 0.9rem', cursor: 'pointer', fontFamily: 'inherit', fontSize: '0.85rem',
}
const actionButtonStyle: CSSProperties = {
  background: '#6d5227', color: '#f7efdb', border: 'none', borderRadius: 999,
  padding: '0.55rem 1.1rem', cursor: 'pointer', fontFamily: 'inherit', fontSize: '0.9rem', marginTop: '0.4rem',
}
const statusMark: Record<string, string> = { written: '✒', current: '❧', unwritten: '·' }

export function BookOfFate({ open, onClose, signals, onAction, lastReadChapterId = null, onChapterChange }: {
  open: boolean
  onClose: () => void
  signals: BookSignals
  /** Carry the reader to where the unwritten chapter is waiting. */
  onAction?: (chapterId: BookChapterId) => void
  /** Page the reader left open at last time; takes precedence over the current chapter. */
  lastReadChapterId?: BookChapterId | null
  /** Reported on every page turn so the host can persist the reading place. */
  onChapterChange?: (chapterId: BookChapterId) => void
}) {
  const book = useMemo(() => evaluateBook(signals), [signals])
  const [selectedId, setSelectedId] = useState<BookChapterId>(book.currentId)

  const goTo = (chapterId: BookChapterId) => {
    setSelectedId(chapterId)
    onChapterChange?.(chapterId)
  }

  useEffect(() => {
    if (open) setSelectedId(lastReadChapterId ?? book.currentId)
    // Only re-seat the reader when the book is opened, not on every signal.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open])

  useEffect(() => {
    if (!open) return
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') { onClose(); return }
      if (event.key !== 'ArrowRight' && event.key !== 'ArrowLeft') return
      const index = book.chapters.findIndex(chapter => chapter.id === selectedId)
      const nextIndex = event.key === 'ArrowRight'
        ? Math.min(book.chapters.length - 1, index + 1)
        : Math.max(0, index - 1)
      const next = book.chapters[nextIndex]
      if (next && next.id !== selectedId) goTo(next.id)
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [open, onClose, book, selectedId, onChapterChange])

  if (!open) return null
  const selectedIndex = Math.max(0, book.chapters.findIndex(chapter => chapter.id === selectedId))
  const selected = book.chapters[selectedIndex]
  const actionLabel = ACTION_LABELS[selected.id]

  return (
    <div style={backdropStyle} onClick={onClose}>
      <div
        role="dialog"
        aria-modal="true"
        aria-label="Book of Fate"
        style={bookStyle}
        onClick={event => event.stopPropagation()}
      >
        <div style={spreadStyle}>
          <div style={leftPageStyle}>
            <p style={eyebrowStyle}>The Book of Fate</p>
            <h2 style={{ ...titleStyle, fontSize: '1.25rem' }}>Contents</h2>
            <nav aria-label="Chapters">
              {book.chapters.map((chapter, index) => (
                <button
                  key={chapter.id}
                  type="button"
                  style={chapterButtonStyle(chapter.id === selected.id, chapter.status)}
                  aria-current={chapter.id === selected.id ? 'page' : undefined}
                  onClick={() => setSelectedId(chapter.id)}
                >
                  <span aria-hidden="true">{statusMark[chapter.status]}</span>
                  <span>
                    <strong style={{ fontWeight: chapter.id === selected.id ? 700 : 500 }}>{chapter.title}</strong>
                    <span style={{ display: 'block', fontSize: '0.78rem', fontStyle: 'italic', opacity: 0.8 }}>{chapter.subtitle}</span>
                    {chapter.progress && (
                      <span style={{ display: 'block', fontSize: '0.72rem', color: '#8a6d3b' }}>{chapter.progress}</span>
                    )}
                    <span
                      aria-hidden="true"
                      style={{ display: 'block', height: 3, borderRadius: 2, background: 'rgba(120,90,40,0.22)', marginTop: 4, overflow: 'hidden' }}
                    >
                      <span style={{ display: 'block', height: '100%', width: `${Math.round(chapter.depth * 100)}%`, background: '#a8834a' }} />
                    </span>
                  </span>
                  <span style={{ marginLeft: 'auto', fontSize: '0.75rem', opacity: 0.75 }}>{index + 1}</span>
                </button>
              ))}
            </nav>
            <p style={{ fontSize: '0.8rem', fontStyle: 'italic', color: '#8a6d3b', marginTop: '1rem' }}>
              {book.written} of {book.total} pages written. ✒ written · ❧ being lived · · unwritten
            </p>
          </div>
          <div style={rightPageStyle}>
            <p style={eyebrowStyle}>{selected.status === 'written' ? 'Written' : selected.status === 'current' ? 'Being lived' : 'Unwritten'}</p>
            <h3 style={titleStyle}>{selected.title}</h3>
            {selected.narration.map((paragraph, index) => (
              <p key={index} style={bodyStyle}>{paragraph}</p>
            ))}
            {selected.progress && <p style={progressStyle}>{selected.progress}</p>}
            {!selected.complete && selected.status === 'current' && (
              <>
                <p style={hintStyle}>{selected.hint}</p>
                {actionLabel && onAction && (
                  <button type="button" style={actionButtonStyle} onClick={() => onAction(selected.id)}>
                    {actionLabel} →
                  </button>
                )}
              </>
            )}
            {!selected.complete && selected.status === 'unwritten' && (
              <p style={hintStyle}>{selected.hint}</p>
            )}
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginTop: '1.2rem' }}>
              <button
                type="button"
                style={{ ...pageButtonStyle, opacity: selectedIndex === 0 ? 0.4 : 1 }}
                disabled={selectedIndex === 0}
                onClick={() => setSelectedId(book.chapters[selectedIndex - 1].id)}
              >
                ← Prev page
              </button>
              <button type="button" style={pageButtonStyle} onClick={onClose}>Close the book</button>
              <button
                type="button"
                style={{ ...pageButtonStyle, opacity: selectedIndex === book.chapters.length - 1 ? 0.4 : 1 }}
                disabled={selectedIndex === book.chapters.length - 1}
                onClick={() => setSelectedId(book.chapters[selectedIndex + 1].id)}
              >
                Next page →
              </button>
            </div>
          </div>
        </div>
      </div>
    </div>
  )
}
