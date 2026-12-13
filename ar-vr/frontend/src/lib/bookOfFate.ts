/**
 * The Book of Fate: the player's life story in ORVYNE, told as an open book.
 *
 * A chapter is only ever "written" because the player actually did the thing
 * — walked their home, shaped an avatar, stepped into the Galleria, entered a
 * destination, drove the cruiser, talked to a neighbour, kept a memory. The
 * book never inflates progress: unwritten chapters say exactly what turns
 * the page. Evaluation is pure and derives everything from the journey state
 * the world already records plus a few live signals (home, outfit, venues,
 * memories), so the book is identical in the home, on the street and inside
 * venues.
 */

import type { JourneyState } from './journey'

export type BookChapterId =
  | 'prologue'
  | 'threshold'
  | 'mirror'
  | 'galleria'
  | 'wider-world'
  | 'open-road'
  | 'neighbours'
  | 'chronicle'
  | 'epilogue'

export type BookChapterStatus = 'written' | 'current' | 'unwritten'

export interface BookSignals {
  journey: JourneyState
  /** A home exists (generated from a plan, or the starter home). */
  hasHome: boolean
  /** An avatar has been shaped (model spec) or clothing is being worn. */
  styled: boolean
  /** Distinct catalogue destinations entered, in this life so far. */
  venuesVisited: number
  /** A look worth keeping has been saved, or a memory kept. */
  keepsake: boolean
}

export interface BookChapter {
  id: BookChapterId
  title: string
  /** Short line on the contents page. */
  subtitle: string
  /** The prose read on the right-hand page once the chapter is reached. */
  narration: string[]
  /** Placed on the page while the chapter is still unwritten. */
  hint: string
  status: BookChapterStatus
  complete: boolean
}

export const BOOK_CHAPTER_ORDER: readonly BookChapterId[] = [
  'prologue',
  'threshold',
  'mirror',
  'galleria',
  'wider-world',
  'open-road',
  'neighbours',
  'chronicle',
  'epilogue',
]

interface ChapterText {
  title: string
  subtitle: string
  narration: string[]
  hint: string
}

const TEXT: Record<BookChapterId, ChapterText> = {
  prologue: {
    title: 'Prologue — The Stranger at the Door',
    subtitle: 'Where every story begins',
    narration: [
      'Every life story begins with a door. Yours began with your own.',
      'You arrived in ORVYNE carrying nothing but a floor plan, a face you had not quite chosen yet, and a companion made of light who insisted on walking beside you. The city did not know your name. It would learn it the way a book learns its reader — page by ordinary, wonderful page.',
    ],
    hint: 'Your story is already open. Turn the page.',
  },
  threshold: {
    title: 'Chapter One — The Threshold',
    subtitle: 'Home, at last',
    narration: [
      'A house is geography; a home is the first sentence of a life. You crossed your own threshold and the rooms arranged themselves around you like the opening lines of a familiar song.',
      'Somewhere between the doorway and the window light, the stranger became a resident. The story had begun — indoors, where all stories begin.',
    ],
    hint: 'Walk around your home to write this chapter.',
  },
  mirror: {
    title: 'Chapter Two — The Mirror',
    subtitle: 'A face of your own',
    narration: [
      'No one walks through a life in someone else’s face. Before the mirror you considered who you intended to be — the cut of a shoulder, the colour of an eye, the way cloth should fall — and chose.',
      'It is a small rebellion, this shaping of oneself. But every hero must look back at them from the page, and now it could.',
    ],
    hint: 'Shape your avatar, or open your wardrobe / fitting room and wear something you chose.',
  },
  galleria: {
    title: 'Chapter Three — The Galleria',
    subtitle: 'Window shopping, world edition',
    narration: [
      'Beyond your front gate the Lane ran bright and curious, and at its heart the Galleria opened like a paragraph that refused to end — shopfront after shopfront, each one humming with the day’s intentions.',
      'You stepped inside not to buy, necessarily, but to browse the possible. Desire, every storyteller knows, is a plot engine.',
    ],
    hint: 'Step inside the Orvyne Galleria to write this chapter.',
  },
  'wider-world': {
    title: 'Chapter Four — The Wider World',
    subtitle: 'Twenty-four doors, one city',
    narration: [
      'A neighbourhood is a promise that life is larger than your street. Museum, beach, atelier, hall — each door you opened let a little weather from that place into your story.',
      'You learned the city the way readers learn a beloved book: by returning, by wandering, by taking the long way home on purpose.',
    ],
    hint: 'Enter a destination through its street entrance — the museum, the beach, VELARIS… any door will do.',
  },
  'open-road': {
    title: 'Chapter Five — The Open Road',
    subtitle: 'Your cruiser, your tempo',
    narration: [
      'Walking teaches you a place. Driving teaches you what it wants to become. The cruiser waited where you left it, patient as a kept promise, engine ticking in the quiet between errands.',
      'When you finally turned the key, every street you had only admired became a route — and every route, a reason to go out again.',
    ],
    hint: 'Ride your personal cruiser to write this chapter.',
  },
  neighbours: {
    title: 'Chapter Six — Among Neighbours',
    subtitle: 'No life is lived alone',
    narration: [
      'Stories are only half-told in the first person. Somewhere along the Lane a neighbour looked up from their errand, and a single conversation did what a hundred solitary walks could not: it made the city mutual.',
      'Names were exchanged. Errands paused. The book acquired its first other voices — and a story with other voices is never quite the same again.',
    ],
    hint: 'Talk to someone in your neighbourhood to write this chapter.',
  },
  chronicle: {
    title: 'Chapter Seven — What You Keep',
    subtitle: 'Looks, keepsakes, proof',
    narration: [
      'A life worth reading is also a life worth keeping. The look you saved because it felt like you. The photograph of a room at dusk. Small, deliberate acts of preservation, filed like pressed flowers between pages.',
      'Years from now, this is the chapter you will reread — not the destinations, but what you chose to carry out of them.',
    ],
    hint: 'Save a look or capture a memory to write this chapter.',
  },
  epilogue: {
    title: 'Epilogue — To Be Continued',
    subtitle: 'The book stays open',
    narration: [
      'Fate, it turns out, is not a destination. It is the habit of turning pages — through your own doorway, into twenty-four other lives, and home again by a longer road.',
      'The Lane is still lit. Luna is still humming at your shoulder. Whatever happens next, happen it in the world.',
    ],
    hint: 'The best pages are the ones still unwritten. Go and live them.',
  },
}

/** Which life-chapters the signals have already written. */
function completionFor(signals: BookSignals): Record<BookChapterId, boolean> {
  const { journey } = signals
  return {
    prologue: true,
    threshold: signals.hasHome || journey.home,
    mirror: signals.styled || journey.style,
    galleria: journey.shop,
    'wider-world': journey.discover || signals.venuesVisited > 0,
    'open-road': journey.drive,
    neighbours: journey.belong,
    chronicle: signals.keepsake,
    epilogue: journey.home && journey.style && journey.shop && journey.discover && journey.drive && journey.belong,
  }
}

export interface BookEvaluation {
  chapters: BookChapter[]
  /** Id of the chapter being lived right now (first unwritten chapter). */
  currentId: BookChapterId
  written: number
  total: number
}

/** Evaluate the book from live signals. Pure: same signals, same story. */
export function evaluateBook(signals: BookSignals): BookEvaluation {
  const complete = completionFor(signals)
  const chapters = BOOK_CHAPTER_ORDER.map(id => ({
    id,
    title: TEXT[id].title,
    subtitle: TEXT[id].subtitle,
    narration: TEXT[id].narration,
    hint: TEXT[id].hint,
    complete: complete[id],
    status: 'unwritten' as BookChapterStatus,
  }))
  const currentIndex = chapters.findIndex(chapter => !chapter.complete)
  const currentId = currentIndex >= 0 ? chapters[currentIndex].id : 'epilogue'
  for (const chapter of chapters) {
    chapter.status = chapter.complete ? 'written' : chapter.id === currentId && currentIndex >= 0 ? 'current' : 'unwritten'
  }
  // Once every chapter is written the epilogue itself is the open page.
  if (currentIndex < 0) {
    const epilogue = chapters[chapters.length - 1]
    epilogue.status = 'current'
  }
  return {
    chapters,
    currentId,
    written: chapters.filter(chapter => chapter.complete).length,
    total: chapters.length,
  }
}
