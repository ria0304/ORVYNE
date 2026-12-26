import { api, apiBlob } from '../../lib/api'
import type { Look, LookItem } from '../state/types'

/** Typed gateway wrappers for the style-life features (/api/style/*). */

export interface PassportTopLook {
  mission_id: string
  title: string
  total: number
  stars: number
  items: LookItem[]
}

export interface Passport {
  success: boolean
  display_name: string
  avatar_type: string
  avatar_initial: string
  primary_color: string
  secondary_color: string
  rank: string
  rank_index: number
  style_level: number
  style_xp: number
  title: string
  colour_season: string | null
  colour_season_label: string | null
  favourite_colours: { color: string; count: number }[]
  top_looks: PassportTopLook[]
  green_score: number
  thrift_buys: number
  missions_completed: number
  share_text: string
}

export interface QuizOption { id: string; label: string; swatches: string[]; scores: Record<string, number> }
export interface QuizQuestion { id: string; question: string; options: QuizOption[] }

export interface SeasonResult {
  success: boolean
  season: string | null
  label?: string
  scores?: Record<string, number>
  palette: string[]
  tags?: string[]
  tagline?: string
  description?: string
  avoid?: string
  luna_tip?: string
  luna_line?: string
  suggested_looks?: { id: string; name: string; note: string; palette_match: number; items: LookItem[] }[]
  xp_awarded?: number
}

export interface Forecast {
  success: boolean
  day_index: number
  day_label: string
  weather: string
  season: string
  colour_season: string | null
  headline: string
  wear_today: string[]
  luna_line: string
  palette_hint: string[]
  palette_label: string | null
}

export interface ForecastRating {
  total: number
  stars: number
  weather: string
  follows_forecast: boolean
  breakdown: { weather_fit: number; completeness: number; colour_season: number }
  luna_line: string
}

export interface ThriftItem {
  listing_id: string
  item_id: string
  name: string
  slot: string
  category: string
  color: string
  condition: string
  sustainability_score: number
  original_price: number
  price: number
  green_gain: number
  seller: string
  story: string
  owned?: boolean
  affordable?: boolean
}

export interface ThriftMarket {
  success: boolean
  day_index: number
  week_index: number
  is_open: boolean
  next_market_day: number
  green_score: number
  thrift_buys: number
  wallet_credits: number
  stalls: { seller: string; items: ThriftItem[] }[]
  luna_line: string
}

export interface MagazineCoverData {
  cover_id: string
  masthead: string
  season_label: string
  season_word: string
  issue: string
  headline: string
  cover_lines: string[]
  display_name: string
  palette_items: LookItem[]
  palette: string[]
  avatar_initial: string
  avatar_primary: string
  luna_line: string
}

export interface DanceNote { index: number; beat: number; lane: number; lane_name: string; key: string; label: string; time_ms: number }
export interface DanceChart { bpm: number; notes: DanceNote[]; duration_beats: number; duration_ms: number }
export interface DanceGrade {
  percent: number
  score: number
  grade: string
  counts: { perfect: number; good: number; ok: number; miss: number }
  max_combo: number
  total_notes: number
  windows_ms: Record<string, number>
  rewards?: { coins: number; xp: number }
  luna_line?: string
  /** R2 D2: true when tonight's reward was already paid by an earlier set. */
  night_replay?: boolean
}

export interface CostumeBrief {
  id: string
  title: string
  client: string
  client_id: string
  story: string
  tags: string[]
  required: string[]
  keywords: string[]
  quote_good: string
  my_best_total: number | null
  my_best_stars: number | null
  attempts: number
}

export interface CostumeRating {
  total: number
  stars: number
  breakdown: { brief_fit: number; completeness: number; harmony: number; originality: number; story_details: number; sustainability?: number }
  keyword_hits: string[]
  items: LookItem[]
}

export interface PhotoMatchResult {
  success: boolean
  privacy: string
  image: { width: number; height: number }
  extracted: {
    colours: { hex: string; families: string[]; share: number }[]
    bands: { upper: string | null; middle: string | null; lower: string | null }
    mean_luminance: number
    dark_share: number
    pale_share: number
    contrast: string
    mood: string
    silhouette: string
  }
  pool_source: string
  suggested_look: Look
  match_score: number
  luna_line: string
}

export const getPassport = () => api<Passport>('/api/style/passport')
export const getColourQuiz = () => api<{ questions: QuizQuestion[] }>('/api/style/colour-season/quiz')
export const submitColourQuiz = (answers: Record<string, string>) =>
  api<SeasonResult>('/api/style/colour-season/quiz', { method: 'POST', body: JSON.stringify({ answers }) })
export const getColourSeason = () => api<SeasonResult>('/api/style/colour-season')
export const getForecast = (dayIndex: number, weather = '') =>
  api<Forecast>(`/api/style/forecast?day_index=${dayIndex}&weather=${encodeURIComponent(weather)}`)
export const rateForecast = (dayIndex: number, weather: string, items: LookItem[]) =>
  api<{ rating: ForecastRating; rewards: { coins: number; xp: number }; replayed: boolean }>(
    '/api/style/forecast/rate',
    { method: 'POST', body: JSON.stringify({ day_index: dayIndex, weather, items }) },
  )
export const getThriftMarket = (dayIndex: number) =>
  api<ThriftMarket>(`/api/style/thrift/market?day_index=${dayIndex}`)
export const buyThrift = (listingId: string, dayIndex: number) =>
  api<{ item: ThriftItem; green_score: number; thrift_buys: number; wallet_credits: number; upcycle_hint?: string; luna_line?: string; replayed: boolean }>(
    '/api/style/thrift/market/buy',
    { method: 'POST', body: JSON.stringify({ listing_id: listingId, day_index: dayIndex }) },
  )
export const upcycleThrift = (listingId: string) =>
  api<{ green_score: number; luna_line?: string; replayed: boolean }>(
    '/api/style/thrift/upcycle',
    { method: 'POST', body: JSON.stringify({ listing_id: listingId }) },
  )
export const getMagazine = () => api<{ cover: MagazineCoverData | null }>('/api/style/magazine')
export const generateMagazine = (force = false) =>
  api<{ cover: MagazineCoverData; replayed: boolean; xp_awarded?: number }>(
    '/api/style/magazine/generate',
    { method: 'POST', body: JSON.stringify({ force }) },
  )
export const startDance = (dayIndex: number, hour: number) =>
  api<{ session_id: string; chart: DanceChart; is_club_night: boolean; luna_line: string }>(
    '/api/style/dance/session',
    { method: 'POST', body: JSON.stringify({ day_index: dayIndex, hour }) },
  )
export const scoreDance = (sessionId: string, hits: { note_index: number; offset_ms: number }[]) =>
  api<{ grade_result: DanceGrade; rewards: { coins: number; xp: number }; replayed: boolean }>(
    `/api/style/dance/session/${encodeURIComponent(sessionId)}/score`,
    { method: 'POST', body: JSON.stringify({ hits }) },
  )
export const getCostumeBriefs = () => api<{ briefs: CostumeBrief[] }>('/api/style/costume/briefs')
export const submitCostume = (briefId: string, items: LookItem[]) =>
  api<{ rating: CostumeRating; client_quote: string; rewards: { coins: number; xp: number }; first_reward_paid: boolean; my_best_total: number; attempts: number }>(
    `/api/style/costume/briefs/${encodeURIComponent(briefId)}/submit`,
    { method: 'POST', body: JSON.stringify({ items }) },
  )
export interface CapsuleScore {
  success: boolean
  total: number
  breakdown: { versatility: number; climate: number; rewear: number; harmony: number }
  outfits: number
  outfit_examples: string[]
  climates: { warm: boolean; cold: boolean; rain: boolean }
  green_gain: number
  green_awarded: number
  green_score: number
  xp_awarded: number
  replayed: boolean
  luna_line: string
}

export const scoreCapsule = (items: unknown[]) =>
  api<CapsuleScore>('/api/style/capsule/score', {
    method: 'POST',
    body: JSON.stringify({ items }),
  })

/** On-device tags only (R2 D7): colours/bands extracted in the browser —
 *  the photo itself is never uploaded. */
export interface PhotoTagsPayload {
  colours: { hex: string; share: number }[]
  bands: { upper: string | null; middle: string | null; lower: string | null }
  contrast: string
  dark_share: number
  pale_share: number
  mean_luminance: number
}

export const photoMatchTags = (tags: PhotoTagsPayload, wardrobeItems: unknown[]) =>
  api<PhotoMatchResult>('/api/style/photo-match/tags', {
    method: 'POST',
    body: JSON.stringify({ ...tags, wardrobe_items: wardrobeItems }),
  })

export const listStyleLooks = () =>
  api<{ success: boolean; looks: Array<{ look_id: string }> }>('/api/integrate/looks')

/** Save any style-feature look (photo recreation, costume, …) to the lookbook. */
export const saveStyleLook = (name: string, items: LookItem[]) =>
  api<{ success: boolean; look_id: string; note: string }>('/api/integrate/save-look', {
    method: 'POST',
    body: JSON.stringify({
      name,
      garment_type: 'outfit',
      items: items.map(item => ({
        kind: 'avatar_outfit',
        slot: item.slot,
        category: item.category || item.slot,
        item_id: item.item_id,
        name: item.name,
        color: item.color,
      })),
    }),
  })

function saveBlob(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  document.body.appendChild(link)
  link.click()
  link.remove()
  URL.revokeObjectURL(url)
}

/** Download an authenticated SVG (passport / magazine) as a file. */
export async function downloadStyleSvg(path: string, filename: string): Promise<void> {
  saveBlob(await apiBlob(path), filename)
}

/**
 * Download an authenticated SVG rendered to a PNG. The SVG carries explicit
 * width/height, so we rasterise it through an <img> + canvas with a 2× scale
 * for crisp sharing on socials. Falls back to the SVG file if the browser
 * cannot draw it.
 */
export async function downloadStylePng(path: string, filename: string, scale = 2): Promise<void> {
  const svgBlob = await apiBlob(path)
  const svgUrl = URL.createObjectURL(svgBlob)
  try {
    const image = await new Promise<HTMLImageElement>((resolve, reject) => {
      const img = new Image()
      img.onload = () => resolve(img)
      img.onerror = () => reject(new Error('Could not rasterise the card image.'))
      img.src = svgUrl
    })
    const width = image.naturalWidth || image.width || 1200
    const height = image.naturalHeight || image.height || 630
    const canvas = document.createElement('canvas')
    canvas.width = Math.round(width * scale)
    canvas.height = Math.round(height * scale)
    const ctx = canvas.getContext('2d')
    if (!ctx) throw new Error('Canvas unavailable.')
    ctx.fillStyle = '#14121c'
    ctx.fillRect(0, 0, canvas.width, canvas.height)
    ctx.drawImage(image, 0, 0, canvas.width, canvas.height)
    const png = await new Promise<Blob | null>(resolve => canvas.toBlob(resolve, 'image/png'))
    if (!png) throw new Error('Could not export the PNG.')
    saveBlob(png, filename)
  } catch (err) {
    saveBlob(svgBlob, filename.replace(/\.png$/i, '.svg'))
    throw err
  } finally {
    URL.revokeObjectURL(svgUrl)
  }
}

export function itemsToLook(id: string, name: string, note: string, items: LookItem[]): Look {
  return {
    id, name, note,
    items: items.map(item => ({
      slot: item.slot, category: item.category || item.slot,
      item_id: item.item_id, name: item.name, color: item.color,
    })),
  }
}
