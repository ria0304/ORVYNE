/**
 * Typed client for the Phase 6 creator, marketplace, story and album APIs.
 * All calls go through the authenticated gateway wrapper in `api.ts`.
 */

import { api } from './api'
import type { SceneDocument } from './editor'

export interface CreationSummary {
  creation_id: string
  creator_id: string
  venue_id: string | null
  kind: string
  title: string
  description: string
  visibility: 'private' | 'unlisted' | 'public'
  moderation_status: string
  current_version: number
  attribution: string
  license: string
  created_at: string | null
  updated_at: string | null
  listing_ids: string[]
  /** The signed-in user's role on this creation, when returned by the list endpoint. */
  role?: 'owner' | 'editor' | 'viewer' | null
  data?: SceneDocument
}

export interface CreationVersion { version: number; note: string; created_by: string; created_at: string | null }

export interface Listing {
  listing_id: string
  creation_id: string
  seller_id: string
  category: string
  title: string
  description: string
  price_credits: number
  currency: string
  status: string
  preview: Record<string, unknown>
  version: number
  purchase_count: number
  rating: number | null
  review_count: number
  wishlisted: boolean
  purchased: boolean
  created_at: string | null
  reviews?: Array<{ reviewer_id: string; rating: number; body: string; created_at: string | null }>
}

export interface MarketSearch { listings: Listing[]; total: number; categories: Record<string, string> }

export interface StoryChoice { choice_id: string; label: string }

export interface StoryObjective {
  objective_id: string
  label: string
  activity: string
  target: string
  chapter_id: string
  chapter_title: string
  hint?: string | null
  choices?: StoryChoice[]
}

export interface StoryChapter { chapter_id: string; title: string; narration?: string | null; objectives: StoryObjective[] }

export interface StoryProgress {
  story_id: string
  title: string
  kind: string
  location_id: string
  summary: string
  optional: boolean
  total_objectives: number
  objective_index: number
  completed_objectives: string[]
  current_objective: StoryObjective | null
  current_chapter?: StoryChapter | null
  status: 'available' | 'active' | 'completed'
  started_at: string | null
  completed_at: string | null
  last_played_at: string | null
  replayable: boolean
  chapters?: StoryChapter[]
}

export interface AlbumItem {
  capture_id: string
  caption: string
  location_tag: string
  added_at: string | null
  name: string
  room_id: string | null
  image_url: string
}

export interface Album {
  album_id: string
  owner_id: string
  title: string
  description: string
  visibility: 'private' | 'friends' | 'public'
  cover_capture_id: string | null
  item_count: number
  is_owner: boolean
  created_at: string | null
  updated_at: string | null
  items?: AlbumItem[]
}

export interface CreatorProfile {
  user_id: string
  display_name: string
  bio: string
  attribution_name: string
  creation_count: number
  sales: number
}

export interface DestinationVisit { destination_id: string; category: string; visit_count: number; first_visited_at: string | null; last_visited_at: string | null }

export interface InteractiveObjectState {
  object_key: string
  location_id: string
  kind: string
  state: Record<string, string | number | boolean | null>
  interaction_count: number
  last_interacted_at: string | null
  available_actions?: string[]
}

// ── World ────────────────────────────────────────────────────────────────────

export const listDestinationVisits = () => api<{ visits: DestinationVisit[] }>('/api/world/destinations/visits')
export const visitDestination = (destinationId: string, category = 'recreational') =>
  api<DestinationVisit>(`/api/world/destinations/${encodeURIComponent(destinationId)}/visit`, {
    method: 'POST',
    body: JSON.stringify({ destination_id: destinationId, category }),
  })
export const listInteractiveObjects = (locationId?: string) =>
  api<{ objects: InteractiveObjectState[] }>(`/api/world/objects${locationId ? `?location_id=${encodeURIComponent(locationId)}` : ''}`)
export const interactWithObject = (objectKey: string, kind: string, action: string, locationId = 'home', payload: Record<string, unknown> = {}) =>
  api<InteractiveObjectState & { action: string; wallet?: unknown; note?: string }>('/api/world/objects/interact', {
    method: 'POST',
    body: JSON.stringify({ object_key: objectKey, kind, action, location_id: locationId, payload }),
  })

// ── Creations ────────────────────────────────────────────────────────────────

export const listCreations = (kind?: string, includePublic = false, venueId?: string) =>
  api<{ creations: CreationSummary[] }>(`/api/creations?${new URLSearchParams({
    ...(kind ? { kind } : {}),
    ...(venueId ? { venue_id: venueId } : {}),
    include_public: String(includePublic),
  }).toString()}`)
export const createCreation = (body: { kind: string; title: string; description?: string; data: SceneDocument; visibility?: string; venue_id?: string }) =>
  api<CreationSummary>('/api/creations', { method: 'POST', body: JSON.stringify(body) })
export const getCreation = (creationId: string) => api<CreationSummary>(`/api/creations/${encodeURIComponent(creationId)}`)
export const updateCreation = (creationId: string, body: { title?: string; description?: string; data?: SceneDocument; visibility?: string; note?: string; venue_id?: string; base_version?: number }) =>
  api<CreationSummary>(`/api/creations/${encodeURIComponent(creationId)}`, { method: 'PUT', body: JSON.stringify(body) })
export const deleteCreation = (creationId: string) =>
  api<{ deleted: boolean }>(`/api/creations/${encodeURIComponent(creationId)}`, { method: 'DELETE' })
export const listCreationVersions = (creationId: string) =>
  api<{ versions: CreationVersion[] }>(`/api/creations/${encodeURIComponent(creationId)}/versions`)
export const restoreCreationVersion = (creationId: string, version: number) =>
  api<CreationSummary>(`/api/creations/${encodeURIComponent(creationId)}/versions/${version}/restore`, { method: 'POST' })
export const addCollaborator = (creationId: string, userId: string, role: 'viewer' | 'editor' = 'editor') =>
  api<{ user_id: string; role: string }>(`/api/creations/${encodeURIComponent(creationId)}/collaborators`, {
    method: 'POST', body: JSON.stringify({ user_id: userId, role }),
  })
export interface CollabEditor { user_id: string; label: string; color: string; cursor?: { x: number; y: number; z: number } | null; selection?: string[] }
export const joinCollabSession = (creationId: string, body: { label?: string; cursor?: { x: number; y: number; z: number }; selection?: string[] } = {}) =>
  api<{ creation_id: string; self: string; peers: CollabEditor[]; active_editors: CollabEditor[] }>(`/api/creations/${encodeURIComponent(creationId)}/collab/join`, { method: 'POST', body: JSON.stringify(body) })
export const heartbeatCollab = (creationId: string, body: { cursor?: { x: number; y: number; z: number }; selection?: string[] } = {}) =>
  api<{ creation_id: string; peers: CollabEditor[]; active_editors: CollabEditor[] }>(`/api/creations/${encodeURIComponent(creationId)}/collab/heartbeat`, { method: 'POST', body: JSON.stringify(body) })
export const leaveCollab = (creationId: string) =>
  api<{ left: boolean }>(`/api/creations/${encodeURIComponent(creationId)}/collab`, { method: 'DELETE' })
export const mergeCreationDocuments = (creationId: string, base: SceneDocument, local: SceneDocument, remote: SceneDocument) =>
  api<{ data: SceneDocument; conflicts: string[] }>(`/api/creations/${encodeURIComponent(creationId)}/merge`, { method: 'POST', body: JSON.stringify({ base, local, remote }) })
export const getCreatorProfile = () => api<CreatorProfile>('/api/creators/me')
export const updateCreatorProfile = (body: { display_name?: string; bio?: string; attribution_name?: string }) =>
  api<CreatorProfile>('/api/creators/me', { method: 'PUT', body: JSON.stringify(body) })

// ── Marketplace ──────────────────────────────────────────────────────────────

export const searchMarketplace = (params: { q?: string; category?: string; min_price?: number; max_price?: number; sort?: string; limit?: number; offset?: number } = {}) => {
  const query = new URLSearchParams()
  Object.entries(params).forEach(([key, value]) => { if (value !== undefined && value !== '') query.set(key, String(value)) })
  return api<MarketSearch>(`/api/marketplace/listings?${query.toString()}`)
}
export const publishListing = (body: { creation_id: string; category: string; title?: string; description?: string; price_credits: number }) =>
  api<Listing>('/api/marketplace/listings', { method: 'POST', body: JSON.stringify(body) })
export const getListing = (listingId: string) => api<Listing>(`/api/marketplace/listings/${encodeURIComponent(listingId)}`)
export const buyListing = (listingId: string) =>
  api<{ purchase_id: string; price_credits: number; currency: string }>(`/api/marketplace/listings/${encodeURIComponent(listingId)}/purchase`, { method: 'POST' })
export const reviewListing = (listingId: string, rating: number, body = '') =>
  api<{ rating: number; review_count: number }>(`/api/marketplace/listings/${encodeURIComponent(listingId)}/reviews`, {
    method: 'POST', body: JSON.stringify({ rating, body }),
  })
export const wishlistListing = (listingId: string) =>
  api<{ wishlisted: boolean }>(`/api/marketplace/listings/${encodeURIComponent(listingId)}/wishlist`, { method: 'POST' })
export const unwishlistListing = (listingId: string) =>
  api<{ wishlisted: boolean }>(`/api/marketplace/listings/${encodeURIComponent(listingId)}/wishlist`, { method: 'DELETE' })
export const reportListing = (listingId: string, category = 'inappropriate', reason = '') =>
  api<{ report_id: string; status: string }>(`/api/marketplace/listings/${encodeURIComponent(listingId)}/report`, {
    method: 'POST', body: JSON.stringify({ category, reason }),
  })
export const listWishlist = () => api<{ listings: Listing[] }>('/api/marketplace/wishlist')
export const listOwned = () => api<{ owned: Array<{ purchase_id: string; listing_id: string; creation_id: string; price_credits: number }> }>('/api/marketplace/owned')

// ── Stories ──────────────────────────────────────────────────────────────────

export const listStories = () => api<{ stories: StoryProgress[] }>('/api/stories')
export const getStory = (storyId: string) => api<StoryProgress>(`/api/stories/${encodeURIComponent(storyId)}`)
export const startStory = (storyId: string, replay = false) =>
  api<StoryProgress>(`/api/stories/${encodeURIComponent(storyId)}/start`, { method: 'POST', body: JSON.stringify({ replay }) })
export const advanceStory = (storyId: string, objectiveId: string, detail: Record<string, unknown> = {}) =>
  api<StoryProgress>(`/api/stories/${encodeURIComponent(storyId)}/advance`, { method: 'POST', body: JSON.stringify({ objective_id: objectiveId, detail }) })
export const resetStory = (storyId: string) =>
  api<StoryProgress>(`/api/stories/${encodeURIComponent(storyId)}/reset`, { method: 'POST' })
export const listStoryAchievements = () =>
  api<{ achievements: Array<{ achievement_id: string; title: string; kind: string; earned_at: string | null }> }>('/api/stories/achievements')

// ── Albums ───────────────────────────────────────────────────────────────────

export const listAlbums = () => api<{ albums: Album[]; shared: Album[]; max_albums: number }>('/api/albums')
export const createAlbum = (body: { title: string; description?: string; visibility?: string }) =>
  api<Album>('/api/albums', { method: 'POST', body: JSON.stringify(body) })
export const getAlbum = (albumId: string) => api<Album>(`/api/albums/${encodeURIComponent(albumId)}`)
export const updateAlbum = (albumId: string, body: { title?: string; description?: string; visibility?: string; cover_capture_id?: string | null }) =>
  api<Album>(`/api/albums/${encodeURIComponent(albumId)}`, { method: 'PUT', body: JSON.stringify(body) })
export const deleteAlbum = (albumId: string) =>
  api<{ deleted: boolean }>(`/api/albums/${encodeURIComponent(albumId)}`, { method: 'DELETE' })
export const addAlbumItem = (albumId: string, body: { capture_id: string; caption?: string; location_tag?: string }) =>
  api<Album>(`/api/albums/${encodeURIComponent(albumId)}/items`, { method: 'POST', body: JSON.stringify(body) })
export const removeAlbumItem = (albumId: string, captureId: string) =>
  api<Album>(`/api/albums/${encodeURIComponent(albumId)}/items/${encodeURIComponent(captureId)}`, { method: 'DELETE' })
export const exportAlbum = (albumId: string) =>
  api<{ album_id: string; title: string; exported_items: AlbumItem[] }>(`/api/albums/${encodeURIComponent(albumId)}/export`)

// ── AI experiences ──────────────────────────────────────────────────────────

export interface AiCapabilities { mode: string; provider: string; available: boolean; blocker: string | null; kinds: Array<{ kind: string; label: string }> }
export const getAiCapabilities = () => api<AiCapabilities>('/api/experiences/ai/capabilities')
export const generateAiExperience = (kind: string, prompt: string, context: Record<string, string> = {}) =>
  api<{ kind: string; content: string; mode: string; provider: string }>('/api/experiences/ai/generate', {
    method: 'POST', body: JSON.stringify({ kind, prompt, context }),
  })
