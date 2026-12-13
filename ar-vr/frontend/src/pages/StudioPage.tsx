import { useEffect, useMemo, useRef, useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { api } from '../lib/api'
import type { CaptureSummary } from '../lib/captures'
import {
  applyObjectTransforms, copySelection, createEditorState, deleteSelection, duplicateSelection, EDITOR_ASSETS,
  fromSceneDocument, groupSelection, makeObject, pasteClipboard, redo, selectObject,
  toSceneDocument, togglePreview, transformSelection, undo, ungroupSelection, type EditorState,
} from '../lib/editor'
import { EditorViewport, type GizmoMode } from '../components/EditorViewport'
import { editorBadge } from '../lib/collab'
import { applyLiveTransforms, studioCursors } from '../lib/studioCollab'
import { useStudioCollab } from '../hooks/useStudioCollab'
import { createStudioVisits } from '../world/studioVisits'
import { worldSession } from '../world/worldSession'
import { VenueExplorer } from '../components/VenueExplorer'
import type { AvatarProps } from '../components/AvatarCustomisation'
import { getVenueBlueprint, type CustomVenueObject } from '../lib/venues3d'
import {
  DESTINATIONS, DESTINATION_CATEGORIES, discoveryProgress, suggestDestinations,
  type DestinationCategory, type DestinationVisit,
} from '../lib/worldDestinations'
import {
  addAlbumItem, advanceStory, buyListing, createAlbum, createCreation, deleteAlbum,
  deleteCreation, getAiCapabilities, getAlbum, getCreation, generateAiExperience, listAlbums,
  listCreations, listDestinationVisits, listOwned, listStories, listStoryAchievements, publishListing, removeAlbumItem,
  heartbeatCollab, joinCollabSession, leaveCollab, mergeCreationDocuments, reportListing, reviewListing, searchMarketplace, startStory, unwishlistListing, updateCreation,
  visitDestination, wishlistListing, type AiCapabilities, type Album, type CollabEditor, type CreationSummary,
  type Listing, type StoryProgress,
} from '../lib/studio'

type Tab = 'explore' | 'editor' | 'creations' | 'marketplace' | 'stories' | 'albums'

const TABS: Array<{ id: Tab; label: string; icon: string }> = [
  { id: 'explore', label: 'Explore', icon: '◈' },
  { id: 'editor', label: 'World editor', icon: '⌘' },
  { id: 'creations', label: 'My creations', icon: '✦' },
  { id: 'marketplace', label: 'Marketplace', icon: '◇' },
  { id: 'stories', label: 'Stories', icon: '❋' },
  { id: 'albums', label: 'Albums', icon: '▣' },
]

const CREATION_KINDS = ['environment', 'building', 'object', 'home-design', 'fashion-collection', 'jewellery', 'artwork', 'photography', 'experience']

/** Canonical scene snapshot so server data and the editor compare equal. */
const sceneSnapshot = (data: unknown): string => {
  const document = (data && typeof data === 'object' ? data : { objects: [] }) as Parameters<typeof fromSceneDocument>[0]
  return JSON.stringify(toSceneDocument(fromSceneDocument(document)))
}
const MARKET_CATEGORIES = ['home-designs', 'interior-design', 'fashion', 'jewellery', 'furniture', 'decorations', 'public-environments', 'event-experiences', 'photography', 'artwork', 'accessories']

export function StudioPage({ toast, avatarProps, displayName }: { toast: (message: string) => void; avatarProps?: AvatarProps; displayName?: string }) {
  const location = useLocation()
  const navigate = useNavigate()
  const [tab, setTab] = useState<Tab>('explore')
  const [collabPeers, setCollabPeers] = useState<CollabEditor[]>([])
  const [studioVisits] = useState(() => createStudioVisits())
  useEffect(() => () => { void studioVisits.leave() }, [studioVisits])
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  const [visits, setVisits] = useState<DestinationVisit[]>([])
  const [creations, setCreations] = useState<CreationSummary[]>([])
  const [listings, setListings] = useState<Listing[]>([])
  const [owned, setOwned] = useState<Array<{ purchase_id: string; listing_id: string; creation_id: string; price_credits: number }>>([])
  const [stories, setStories] = useState<StoryProgress[]>([])
  const [achievements, setAchievements] = useState<Array<{ achievement_id: string; title: string }>>([])
  const [albums, setAlbums] = useState<{ albums: Album[]; shared: Album[] }>({ albums: [], shared: [] })
  const [captures, setCaptures] = useState<CaptureSummary[]>([])
  const [ai, setAi] = useState<AiCapabilities | null>(null)

  const [editor, setEditor] = useState<EditorState>(() => createEditorState())
  const [gizmo, setGizmo] = useState<GizmoMode>('translate')
  const [gizmoSpace, setGizmoSpace] = useState<'world' | 'local'>('world')
  const [venueId, setVenueId] = useState<string | null>(null)
  const [venueReload, setVenueReload] = useState(0)
  const [venueEditing, setVenueEditing] = useState(false)
  const [venueCustomObjects, setVenueCustomObjects] = useState<CustomVenueObject[]>([])
  const [venueLayout, setVenueLayout] = useState<{ title: string; role: 'owner' | 'editor' | 'viewer' } | null>(null)
  const [marqueeMode, setMarqueeMode] = useState(false)
  const [editingCreationId, setEditingCreationId] = useState<string | null>(null)
  // Real-time channel: cursors, selections and live transforms over one socket.
  const studioCollab = useStudioCollab(editingCreationId, tab === 'editor')
  const [editingVersion, setEditingVersion] = useState<number | null>(null)
  const [creationTitle, setCreationTitle] = useState('My ORVYNE space')
  const [creationKind, setCreationKind] = useState('environment')
  const [savedSnapshot, setSavedSnapshot] = useState(() => JSON.stringify(toSceneDocument(createEditorState())))
  const [savedTitle, setSavedTitle] = useState('My ORVYNE space')
  const [remoteEdit, setRemoteEdit] = useState<{ version: number; title: string } | null>(null)
  const dirtyRef = useRef(false)
  const currentSnapshot = useMemo(() => JSON.stringify(toSceneDocument(editor)), [editor])
  dirtyRef.current = currentSnapshot !== savedSnapshot || creationTitle !== savedTitle
  const [assetId, setAssetId] = useState<string>(EDITOR_ASSETS[0].id)
  const [aiKind, setAiKind] = useState('home-design')
  const [aiPrompt, setAiPrompt] = useState('')
  const [aiResult, setAiResult] = useState('')

  const [marketQuery, setMarketQuery] = useState('')
  const [marketCategory, setMarketCategory] = useState('')
  const [marketSort, setMarketSort] = useState('newest')
  const [sellCreationId, setSellCreationId] = useState('')
  const [sellCategory, setSellCategory] = useState(MARKET_CATEGORIES[0])
  const [sellPrice, setSellPrice] = useState(25)
  const [reviewRating, setReviewRating] = useState(5)

  const [albumTitle, setAlbumTitle] = useState('My memories')
  const [albumVisibility, setAlbumVisibility] = useState<'private' | 'friends' | 'public'>('private')
  const [openAlbum, setOpenAlbum] = useState<Album | null>(null)
  const [captureToAdd, setCaptureToAdd] = useState('')
  const [captureCaption, setCaptureCaption] = useState('')
  const [captureLocation, setCaptureLocation] = useState('')

  const run = async (work: () => Promise<void>) => {
    setBusy(true)
    setError(null)
    try {
      await work()
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Something went wrong')
    } finally {
      setBusy(false)
    }
  }

  useEffect(() => {
    void run(async () => {
      const [visitData, creationData, marketData, ownedData, storyData, albumData, captureData, aiData, achievementData] = await Promise.all([
        listDestinationVisits(),
        listCreations(),
        searchMarketplace({ limit: 20 }),
        listOwned().catch(() => ({ owned: [] })),
        listStories(),
        listAlbums(),
        api<{ captures: CaptureSummary[] }>('/api/captures'),
        getAiCapabilities(),
        listStoryAchievements(),
      ])
      setVisits(visitData.visits)
      setCreations(creationData.creations)
      setListings(marketData.listings)
      setOwned(ownedData.owned)
      setStories(storyData.stories)
      setAlbums({ albums: albumData.albums, shared: albumData.shared })
      setCaptures(captureData.captures)
      setAi(aiData)
      setAchievements(achievementData.achievements)
    })
  }, [])

  // Near-real-time collaboration awareness: poll the creation being edited.
  // Clean editors adopt a newer shared version automatically; editors with
  // unsaved changes keep them and must explicitly reload, so a collaborator's
  // save can never silently discard local work.
  useEffect(() => {
    if (tab !== 'editor' || !editingCreationId) {
      setRemoteEdit(null)
      return
    }
    let cancelled = false
    const check = async () => {
      try {
        const creation = await getCreation(editingCreationId)
        if (cancelled) return
        const version = creation.current_version ?? 0
        if (editingVersion === null || version <= editingVersion) return
        const data = creation.data ?? { objects: [] }
        if (dirtyRef.current) {
          setRemoteEdit({ version, title: creation.title })
          return
        }
        setEditor(fromSceneDocument(data))
        setEditingVersion(version)
        setCreationTitle(creation.title)
        setSavedSnapshot(sceneSnapshot(data))
        setSavedTitle(creation.title)
        setRemoteEdit(null)
        if (creation.venue_id) setVenueReload(value => value + 1)
      } catch {
        /* transient network failure: keep local state untouched */
      }
    }
    const timer = window.setInterval(check, 5000)
    return () => { cancelled = true; window.clearInterval(timer) }
  }, [tab, editingCreationId, editingVersion])

  const progress = useMemo(() => discoveryProgress(visits), [visits])
  const selectedObject = editor.objects.find(object => editor.selection.includes(object.id)) ?? null
  const suggested = useMemo(() => suggestDestinations({ visited: visits.map(visit => visit.destination_id), limit: 3 }), [visits])

  const customFromState = (state: EditorState): CustomVenueObject[] => state.objects.map(object => ({
    id: object.id,
    assetId: object.assetId,
    position: object.position,
    rotation: object.rotation,
    scale: object.scale,
    group: object.groupId,
    label: object.name,
  }))

  const loadVenueLayout = async (destinationId: string): Promise<{ creation: CreationSummary; state: EditorState } | null> => {
    const result = await listCreations('environment', false, destinationId)
    // Prefer your own layout, then one shared with you as editor, then any
    // shared layout (read-only). Without roles a collaborator's newer layout
    // could silently replace yours.
    const creations = result.creations
    const summary = creations.find(entry => entry.role === 'owner')
      ?? creations.find(entry => entry.role === 'editor')
      ?? creations[0]
    if (!summary) {
      setVenueCustomObjects([])
      setVenueLayout(null)
      return null
    }
    const creation = await getCreation(summary.creation_id)
    const state = fromSceneDocument(creation.data ?? { objects: [] })
    setVenueCustomObjects(customFromState(state))
    setVenueLayout({ title: creation.title, role: creation.role ?? summary.role ?? 'viewer' })
    return { creation, state }
  }

  const enterVenue = (destinationId: string, category: DestinationCategory) => run(async () => {
    await visitDestination(destinationId, category)
    setVisits((await listDestinationVisits()).visits)
    await loadVenueLayout(destinationId)
    // One world session across catalogue, city and interiors: entering the
    // first interior records it, travelling swaps it, exiting (below) returns
    // to the streets. A reload therefore resumes where the player was.
    try {
      if (worldSession.mode === 'destination') worldSession.travelDestination(destinationId)
      else worldSession.enterDestination(destinationId)
    } catch {
      /* unknown catalogue id: the venue load below still reports the error */
    }
    await studioVisits.enter(destinationId)
    setVenueEditing(false)
    setVenueId(destinationId)
  })

  // The cursor follows the primary selected object as it moves, without
  // re-joining the session on every transform.
  const primarySelected = editor.objects.find(object => object.id === editor.selection[0])
  const collabCursorRef = useRef(primarySelected?.position)
  collabCursorRef.current = primarySelected?.position

  // Selection is part of the real-time presence stream, not only the slower
  // session heartbeat below: peers protect the objects being edited.
  useEffect(() => {
    if (tab !== 'editor') return
    studioCollab.send({ selection: editor.selection })
  }, [tab, editor.selection, studioCollab.send])

  // Peers' in-progress gizmo drags appear live. Objects the local editor has
  // selected are protected, so two people dragging never fight over one object.
  useEffect(() => {
    const updates = studioCollab.peers.flatMap(peer => peer.transforms)
    if (!updates.length) return
    setEditor(current => {
      const objects = applyLiveTransforms(current.objects, updates, new Set(current.selection))
      return objects === current.objects ? current : { ...current, objects }
    })
  }, [studioCollab.peers])

  // Live collaboration: while editing a saved creation, join the session,
  // publish this editor's selection, and show everyone else's presence.
  useEffect(() => {
    if (tab !== 'editor' || !editingCreationId) {
      setCollabPeers([])
      return
    }
    let cancelled = false
    const selection = editor.selection
    const cursor = collabCursorRef.current
    void joinCollabSession(editingCreationId, { label: displayName ?? 'Editor', selection, ...(cursor ? { cursor } : {}) })
      .then(result => { if (!cancelled) setCollabPeers(result.peers) })
      .catch(() => undefined)
    const timer = window.setInterval(() => {
      void heartbeatCollab(editingCreationId, { selection, ...(cursor ? { cursor } : {}) })
        .then(result => { if (!cancelled) setCollabPeers(result.peers) })
        .catch(() => undefined)
    }, 3000)
    return () => {
      cancelled = true
      window.clearInterval(timer)
      void leaveCollab(editingCreationId).catch(() => undefined)
    }
  }, [tab, editingCreationId, editor.selection, displayName])

  // Walking to a destination's street entrance in the world routes here with
  // the destination in router state, so ordinary navigation never needs the
  // Travel panel. The state is consumed once.
  const arrivedDestination = (location.state as { destinationId?: string } | null)?.destinationId
  const arrivalConsumed = useRef<string | null>(null)
  // Leaving a venue entered from the street returns to the city at the same
  // spot, so the round trip never needs the Travel panel.
  const [returnToCity, setReturnToCity] = useState(false)
  useEffect(() => {
    if (!arrivedDestination || arrivalConsumed.current === arrivedDestination) return
    const destination = DESTINATIONS.find(entry => entry.id === arrivedDestination)
    if (!destination) return
    arrivalConsumed.current = arrivedDestination
    setReturnToCity(true)
    navigate(location.pathname, { replace: true, state: null })
    enterVenue(destination.id, destination.category)
  }, [arrivedDestination])

  const editVenue = () => run(async () => {
    if (!venueId) return
    const blueprint = getVenueBlueprint(venueId)
    if (!blueprint) throw new Error('This destination has no 3D venue')
    if (venueLayout?.role === 'viewer') throw new Error('This venue layout is shared with you read-only')
    const saved = await loadVenueLayout(venueId)
    if (saved?.creation.role === 'viewer') throw new Error('This venue layout is shared with you read-only')
    if (saved) {
      setEditor(saved.state)
      setEditingCreationId(saved.creation.creation_id)
      setEditingVersion(saved.creation.current_version)
      setCreationTitle(saved.creation.title)
      setCreationKind(saved.creation.kind)
      setSavedSnapshot(sceneSnapshot(saved.creation.data))
      setSavedTitle(saved.creation.title)
    } else {
      const fresh = createEditorState()
      setEditor(fresh)
      setEditingCreationId(null)
      setEditingVersion(null)
      setCreationTitle(`${blueprint.name} · my layout`)
      setCreationKind('environment')
      setSavedSnapshot(sceneSnapshot(toSceneDocument(fresh)))
      setSavedTitle(`${blueprint.name} · my layout`)
    }
    setRemoteEdit(null)
    setVenueEditing(true)
    setTab('editor')
  })

  const visit = (destinationId: string, category: DestinationCategory) => run(async () => {
    await visitDestination(destinationId, category)
    const refreshed = await listDestinationVisits()
    setVisits(refreshed.visits)
    toast('Destination discovered')
  })

  const addAsset = () => {
    const asset = EDITOR_ASSETS.find(entry => entry.id === assetId)
    if (!asset) return
    const object = makeObject(asset.id, asset.name, { x: editor.objects.length, y: 0, z: 0 })
    setEditor({ ...editor, objects: [...editor.objects, object], selection: [object.id] })
  }

  /**
   * Save with optimistic concurrency. When a collaborator saved first, merge
   * their version with ours object by object; only genuinely conflicting
   * objects stop the save and ask the editor to reload.
   */
  const saveWithMerge = async (creationId: string, data: ReturnType<typeof toSceneDocument>, meta: { venue_id?: string; title?: string; note?: string }) => {
    try {
      return await updateCreation(creationId, { ...meta, data, base_version: editingVersion ?? undefined })
    } catch (error) {
      const message = error instanceof Error ? error.message : String(error)
      if (!/409|updated by someone else/i.test(message)) throw error
      const remote = await getCreation(creationId)
      const local = data as unknown as { objects: Array<Record<string, unknown>> }
      const remoteDoc = (remote.data ?? { objects: [] }) as unknown as { objects: Array<Record<string, unknown>> }
      let baseDoc: { objects: Array<Record<string, unknown>> } = { objects: [] }
      try { baseDoc = JSON.parse(savedSnapshot) } catch { /* first save: no base */ }
      const merged = await mergeCreationDocuments(creationId, baseDoc as any, local as any, remoteDoc as any)
      if (merged.conflicts.length) {
        setRemoteEdit({ version: remote.current_version, title: remote.title })
        throw new Error(`Someone else edited ${merged.conflicts.length} of the same object(s); reload before saving`)
      }
      const saved = await updateCreation(creationId, { ...meta, data: merged.data as any, base_version: remote.current_version })
      setEditor(prev => ({ ...prev, objects: fromSceneDocument(saved.data ?? { objects: [] }).objects, groups: fromSceneDocument(saved.data ?? { objects: [] }).groups, selection: prev.selection }))
      toast('Merged your changes with the newer shared version')
      return saved
    }
  }

  const saveCreation = () => run(async () => {
    const data = toSceneDocument(editor)
    if (venueId) {
      let savedId = editingCreationId
      if (savedId) {
        const saved = await saveWithMerge(savedId, data, { venue_id: venueId, title: creationTitle, note: 'Saved from the venue editor' })
        setEditingVersion(saved.current_version)
      } else {
        const created = await createCreation({ kind: 'environment', title: creationTitle, data, visibility: 'private', venue_id: venueId })
        savedId = created.creation_id
        setEditingCreationId(savedId)
        setEditingVersion(created.current_version)
        setCreations(prev => [created, ...prev])
      }
      setSavedSnapshot(sceneSnapshot(data))
      setSavedTitle(creationTitle)
      setRemoteEdit(null)
      await loadVenueLayout(venueId)
      setVenueEditing(false)
      setVenueReload(value => value + 1)
      toast('Venue layout saved')
      return
    }
    if (editingCreationId) {
      const updated = await saveWithMerge(editingCreationId, data, {
        title: creationTitle, note: 'Saved from the ORVYNE world editor',
      })
      setEditingVersion(updated.current_version)
      setSavedSnapshot(sceneSnapshot(data))
      setSavedTitle(creationTitle)
      setRemoteEdit(null)
      setCreations(prev => prev.map(item => item.creation_id === updated.creation_id
        ? { ...item, title: updated.title, current_version: updated.current_version }
        : item))
      toast('Creation updated')
    } else {
      const created = await createCreation({ kind: creationKind, title: creationTitle, data, visibility: 'private' })
      setCreations(prev => [created, ...prev])
      setEditingCreationId(created.creation_id)
      setEditingVersion(created.current_version)
      setSavedSnapshot(sceneSnapshot(data))
      setSavedTitle(creationTitle)
      setRemoteEdit(null)
      toast('Creation saved')
    }
  })

  const openCreation = (creationId: string) => run(async () => {
    const creation = await getCreation(creationId)
    setEditor(fromSceneDocument(creation.data ?? { objects: [] }))
    setEditingCreationId(creation.creation_id)
    setEditingVersion(creation.current_version)
    setCreationTitle(creation.title)
    setCreationKind(creation.kind)
    setSavedSnapshot(sceneSnapshot(creation.data))
    setSavedTitle(creation.title)
    setRemoteEdit(null)
    if (creation.venue_id) {
      setVenueId(creation.venue_id)
      setVenueEditing(true)
    }
    setTab('editor')
  })

  const loadLatestVersion = () => run(async () => {
    if (!editingCreationId) return
    const creation = await getCreation(editingCreationId)
    const data = creation.data ?? { objects: [] }
    setEditor(fromSceneDocument(data))
    setEditingVersion(creation.current_version)
    setCreationTitle(creation.title)
    setSavedSnapshot(sceneSnapshot(data))
    setSavedTitle(creation.title)
    setRemoteEdit(null)
    if (creation.venue_id) setVenueReload(value => value + 1)
    toast('Loaded latest shared version')
  })

  const removeCreation = (creationId: string) => run(async () => {
    await deleteCreation(creationId)
    setCreations(prev => prev.filter(item => item.creation_id !== creationId))
    if (editingCreationId === creationId) setEditingCreationId(null)
    toast('Creation deleted')
  })

  const publish = () => run(async () => {
    if (!sellCreationId) throw new Error('Choose a creation to sell')
    const listing = await publishListing({ creation_id: sellCreationId, category: sellCategory, price_credits: sellPrice })
    setListings(prev => [listing, ...prev])
    toast('Listing submitted for moderation')
  })

  const buy = (listingId: string) => run(async () => {
    await buyListing(listingId)
    const [market, ownedData] = await Promise.all([
      searchMarketplace({ q: marketQuery, category: marketCategory || undefined, sort: marketSort, limit: 20 }),
      listOwned().catch(() => ({ owned: [] })),
    ])
    setListings(market.listings)
    setOwned(ownedData.owned)
    toast('Purchased with Orvyne credits — find it under My creations → Purchased')
  })

  const wish = (listing: Listing) => run(async () => {
    if (listing.wishlisted) await unwishlistListing(listing.listing_id)
    else await wishlistListing(listing.listing_id)
    setListings(prev => prev.map(item => item.listing_id === listing.listing_id ? { ...item, wishlisted: !item.wishlisted } : item))
  })

  const review = (listingId: string) => run(async () => {
    await reviewListing(listingId, reviewRating, '')
    const market = await searchMarketplace({ q: marketQuery, category: marketCategory || undefined, sort: marketSort, limit: 20 })
    setListings(market.listings)
    toast('Review saved')
  })

  const storyAction = (story: StoryProgress) => run(async () => {
    if (story.status === 'available') {
      const updated = await startStory(story.story_id)
      setStories(prev => prev.map(item => item.story_id === story.story_id ? updated : item))
    } else if (story.status === 'active' && story.current_objective) {
      const updated = await advanceStory(story.story_id, story.current_objective.objective_id, { source: 'studio' })
      setStories(prev => prev.map(item => item.story_id === story.story_id ? updated : item))
      if (updated.status === 'completed') {
        const earned = await listStoryAchievements()
        setAchievements(earned.achievements)
        toast('Story completed')
      }
    } else if (story.status === 'completed') {
      const updated = await startStory(story.story_id, true)
      setStories(prev => prev.map(item => item.story_id === story.story_id ? updated : item))
    }
  })

  const makeAlbum = () => run(async () => {
    const album = await createAlbum({ title: albumTitle, visibility: albumVisibility })
    setAlbums(prev => ({ ...prev, albums: [album, ...prev.albums] }))
    toast('Album created')
  })

  const viewAlbum = (albumId: string) => run(async () => {
    setOpenAlbum(await getAlbum(albumId))
  })

  const removeCapture = (captureId: string) => run(async () => {
    if (!openAlbum) throw new Error('Open an album first')
    await removeAlbumItem(openAlbum.album_id, captureId)
    setOpenAlbum(await getAlbum(openAlbum.album_id))
    const albumData = await listAlbums()
    setAlbums({ albums: albumData.albums, shared: albumData.shared })
    toast('Capture removed from album')
  })

  const addCapture = () => run(async () => {
    if (!openAlbum) throw new Error('Open an album first')
    if (!captureToAdd) throw new Error('Choose a capture')
    const updated = await addAlbumItem(openAlbum.album_id, {
      capture_id: captureToAdd, caption: captureCaption, location_tag: captureLocation,
    })
    setOpenAlbum(updated)
    setCaptureToAdd('')
    setCaptureCaption('')
    setCaptureLocation('')
    toast('Capture added')
  })

  const removeAlbum = (albumId: string) => run(async () => {
    await deleteAlbum(albumId)
    setAlbums(prev => ({ ...prev, albums: prev.albums.filter(album => album.album_id !== albumId) }))
    if (openAlbum?.album_id === albumId) setOpenAlbum(null)
  })

  const generateAi = () => run(async () => {
    const result = await generateAiExperience(aiKind, aiPrompt, { location: 'orvyne' })
    setAiResult(result.content)
  })

  return (
    <div className="ory-studio">
      <header className="ory-studio-head">
        <div>
          <p className="ory-eyebrow">Create · explore · share</p>
          <h1>ORVYNE Studio</h1>
        </div>
        <div className="ory-studio-progress" aria-label="World discovery progress">
          <strong>{progress.discovered}/{progress.total}</strong>
          <span>destinations discovered</span>
        </div>
      </header>

      <nav className="ory-studio-tabs" aria-label="Studio sections">
        {TABS.map(entry => (
          <button
            key={entry.id}
            type="button"
            className={`ory-studio-tab${tab === entry.id ? ' active' : ''}`}
            aria-pressed={tab === entry.id}
            onClick={() => setTab(entry.id)}
          >
            <span aria-hidden>{entry.icon}</span> {entry.label}
          </button>
        ))}
      </nav>

      {error && <p className="ory-studio-error" role="alert">{error}</p>}
      {busy && <p className="ory-eyebrow" role="status">Working…</p>}

      {tab === 'explore' && (
        <section className="ory-studio-grid">
          <div className="ory-studio-card ory-studio-span">
            <h2>Suggested for you</h2>
            <div className="ory-studio-row">
              {suggested.map(destination => (
                <button key={destination.id} type="button" className="ory-chip" onClick={() => void visit(destination.id, destination.category)}>
                  {destination.name}
                </button>
              ))}
            </div>
          </div>
          {Object.entries(DESTINATION_CATEGORIES).map(([category, meta]) => (
            <div key={category} className="ory-studio-card">
              <h2>{meta.icon} {meta.label}</h2>
              <p className="ory-studio-muted">
                {progress.byCategory[category as DestinationCategory].discovered}/{progress.byCategory[category as DestinationCategory].total} discovered
              </p>
              <ul className="ory-studio-list">
                {DESTINATIONS.filter(destination => destination.category === category).map(destination => {
                  const visited = visits.some(item => item.destination_id === destination.id)
                  return (
                    <li key={destination.id}>
                      <div>
                        <strong>{destination.name}</strong>
                        <p className="ory-studio-muted">{destination.description}</p>
                        <p className="ory-studio-muted">Activities: {destination.activities.join(' · ')}</p>
                        <p className="ory-studio-muted">Interactions: {destination.interactions.join(', ')}</p>
                        <p className="ory-studio-muted">
                          {getVenueBlueprint(destination.id) ? '3D venue available' : 'Discovery catalogue only · no 3D venue built yet'}
                        </p>
                      </div>
                      <div className="ory-studio-row">
                        {getVenueBlueprint(destination.id) && (
                          <button
                            type="button"
                            className="ory-btn"
                            onClick={() => void enterVenue(destination.id, destination.category)}
                          >
                            Enter 3D venue
                          </button>
                        )}
                        <button type="button" className="ory-btn ory-btn--ghost" onClick={() => void visit(destination.id, destination.category)}>
                          {visited ? 'Visit again' : 'Visit'}
                        </button>
                      </div>
                    </li>
                  )
                })}
              </ul>
            </div>
          ))}
        </section>
      )}

      {tab === 'editor' && (
        <section className="ory-studio-editor">
          <div className="ory-studio-card">
            {remoteEdit && (
              <div className="ory-studio-row" role="status" aria-label="Newer shared version">
                <span>A newer version (v{remoteEdit.version}) of “{remoteEdit.title}” is available. Your unsaved changes are kept.</span>
                <button type="button" className="ory-btn" onClick={() => void loadLatestVersion()}>Reload latest</button>
                <button type="button" className="ory-btn ory-btn--ghost" onClick={() => setRemoteEdit(null)}>Keep editing</button>
              </div>
            )}
            <div className="ory-studio-row">
              <input aria-label="Creation title" value={creationTitle} onChange={event => setCreationTitle(event.target.value)} />
              <select aria-label="Creation kind" value={creationKind} onChange={event => setCreationKind(event.target.value)}>
                {CREATION_KINDS.map(kind => <option key={kind} value={kind}>{kind}</option>)}
              </select>
              <button type="button" className="ory-btn" onClick={() => void saveCreation()}>{editingCreationId ? 'Save version' : 'Save creation'}</button>
              {editingCreationId && (
                <span className="ory-studio-inline" role="status" aria-label="Active editors" title={collabPeers.map(peer => peer.label).join(', ')}>
                  {collabPeers.map(peer => (
                    <span key={peer.user_id} aria-label={`${peer.label} editing`} style={{ display: 'inline-block', width: 10, height: 10, borderRadius: '50%', background: peer.color, marginRight: 2 }} />
                  ))}
                  {editorBadge({ self: null, peers: collabPeers, activeEditors: [displayName ?? 'me', ...collabPeers.map(peer => peer.user_id)] })}
                </span>
              )}
            </div>
            <div className="ory-studio-row">
              <select aria-label="Asset" value={assetId} onChange={event => setAssetId(event.target.value)}>
                {EDITOR_ASSETS.map(asset => <option key={asset.id} value={asset.id}>{asset.name} ({asset.category})</option>)}
              </select>
              <button type="button" className="ory-btn" onClick={addAsset}>Add object</button>
              <label className="ory-studio-inline">
                Grid
                <input
                  aria-label="Snap grid"
                  type="number"
                  min={0.05}
                  step={0.05}
                  value={editor.grid}
                  onChange={event => setEditor({ ...editor, grid: Math.max(0.05, Number(event.target.value) || 0.25) })}
                />
              </label>
            </div>
            <div className="ory-studio-row" role="group" aria-label="Transform gizmo">
              {(['translate', 'rotate', 'scale'] as const).map(mode => (
                <button
                  key={mode}
                  type="button"
                  className={`ory-btn${gizmo === mode ? '' : ' ory-btn--ghost'}`}
                  aria-pressed={gizmo === mode}
                  onClick={() => setGizmo(mode)}
                >
                  {mode === 'translate' ? 'Move' : mode === 'rotate' ? 'Rotate' : 'Scale'}
                </button>
              ))}
            </div>
            {venueId && venueEditing && (
              <div className="ory-studio-banner" role="status">
                Editing venue: {getVenueBlueprint(venueId)?.name}
                <button type="button" className="ory-btn ory-btn--ghost" onClick={() => setVenueEditing(false)}>Back to venue</button>
              </div>
            )}
            <div className="ory-studio-row">
              <button type="button" className={`ory-btn ory-btn--ghost${marqueeMode ? ' active' : ''}`} aria-pressed={marqueeMode} onClick={() => setMarqueeMode(value => !value)}>
                Marquee select
              </button>
              <span className="ory-studio-muted">Shift-drag also marquee-selects. Right-drag pans, left-drag orbits.</span>
            </div>
            <div className="ory-studio-row">
              <button type="button" className="ory-btn ory-btn--ghost" aria-pressed={gizmoSpace === 'local'} onClick={() => setGizmoSpace(value => (value === 'world' ? 'local' : 'world'))}>
                Gizmo space: {gizmoSpace}
              </button>
              <button
                type="button"
                className="ory-btn ory-btn--ghost"
                onClick={() => setEditor(current => applyObjectTransforms(current, Object.fromEntries(
                  current.selection.map(id => [id, { position: { x: 0, y: 0, z: 0 }, rotation: { x: 0, y: 0, z: 0 }, scale: { x: 1, y: 1, z: 1 } }]),
                )))}
                disabled={!editor.selection.length}
              >
                Reset transform
              </button>
            </div>
            <EditorViewport
              state={editor}
              gizmo={gizmo}
              space={gizmoSpace}
              venue={venueId && venueEditing ? getVenueBlueprint(venueId) : undefined}
              marqueeMode={marqueeMode}
              collaborators={studioCursors({ peers: Object.fromEntries(studioCollab.peers.map(peer => [peer.userId, { ...peer, lastSeen: peer.at }])) })}
              onPointerMove={position => studioCollab.send({ cursor: position })}
              onLiveTransform={transforms => studioCollab.send({
                transforms: Object.entries(transforms).map(([id, transform]) => ({ id, ...transform })),
              })}
              onSelect={(id, additive) => setEditor(current => selectObject(current, id, additive))}
              onTransform={transforms => setEditor(current => applyObjectTransforms(current, transforms))}
              onMarqueeSelect={(ids, additive) => setEditor(current => ({
                ...current,
                selection: additive ? [...new Set([...current.selection, ...ids])] : ids,
              }))}
              onClearSelection={() => setEditor(current => ({ ...current, selection: [] }))}
            />
            <div className="ory-studio-row">
              <button type="button" className="ory-btn ory-btn--ghost" onClick={() => setEditor(undo(editor))} disabled={!editor.past.length}>Undo</button>
              <button type="button" className="ory-btn ory-btn--ghost" onClick={() => setEditor(redo(editor))} disabled={!editor.future.length}>Redo</button>
              <button type="button" className="ory-btn ory-btn--ghost" onClick={() => setEditor(copySelection(editor))}>Copy</button>
              <button type="button" className="ory-btn ory-btn--ghost" onClick={() => setEditor(pasteClipboard(editor))}>Paste</button>
              <button type="button" className="ory-btn ory-btn--ghost" onClick={() => setEditor(duplicateSelection(editor))}>Duplicate</button>
              <button type="button" className="ory-btn ory-btn--ghost" onClick={() => setEditor(groupSelection(editor))}>Group</button>
              <button type="button" className="ory-btn ory-btn--ghost" onClick={() => setEditor(ungroupSelection(editor))}>Ungroup</button>
              <button type="button" className="ory-btn ory-btn--ghost" onClick={() => setEditor(deleteSelection(editor))}>Delete</button>
              <button type="button" className="ory-btn ory-btn--ghost" onClick={() => setEditor(togglePreview(editor))}>{editor.preview ? 'Leave preview' : 'Preview'}</button>
            </div>
            {selectedObject && (
              <div className="ory-studio-transform">
                <h3>{selectedObject.name}</h3>
                <div className="ory-studio-row">
                  <span>Move</span>
                  {(['x', 'z'] as const).map(axis => (
                    <span key={axis} className="ory-studio-row">
                      <button type="button" className="ory-btn ory-btn--ghost" onClick={() => setEditor(transformSelection(editor, 'position', { [axis]: -editor.grid }))}>{axis}-</button>
                      <button type="button" className="ory-btn ory-btn--ghost" onClick={() => setEditor(transformSelection(editor, 'position', { [axis]: editor.grid }))}>{axis}+</button>
                    </span>
                  ))}
                  <span>Rotate</span>
                  <button type="button" className="ory-btn ory-btn--ghost" onClick={() => setEditor(transformSelection(editor, 'rotation', { y: -15 }))}>-15°</button>
                  <button type="button" className="ory-btn ory-btn--ghost" onClick={() => setEditor(transformSelection(editor, 'rotation', { y: 15 }))}>+15°</button>
                  <span>Scale</span>
                  <button type="button" className="ory-btn ory-btn--ghost" onClick={() => setEditor(transformSelection(editor, 'scale', { x: -0.1, y: -0.1, z: -0.1 }))}>-</button>
                  <button type="button" className="ory-btn ory-btn--ghost" onClick={() => setEditor(transformSelection(editor, 'scale', { x: 0.1, y: 0.1, z: 0.1 }))}>+</button>
                </div>
                <p className="ory-studio-muted">
                  Position {selectedObject.position.x.toFixed(2)}, {selectedObject.position.y.toFixed(2)}, {selectedObject.position.z.toFixed(2)}
                  {' · '}Groups: {editor.groups.length}
                </p>
              </div>
            )}
            <div className="ory-studio-scene" role="listbox" aria-label="Scene hierarchy" aria-multiselectable="true">
              {editor.objects.map(object => (
                <button
                  key={object.id}
                  type="button"
                  role="option"
                  aria-selected={editor.selection.includes(object.id)}
                  className={`ory-studio-object${editor.selection.includes(object.id) ? ' active' : ''}`}
                  onClick={() => setEditor(selectObject(editor, object.id, true))}
                >
                  {object.name}
                </button>
              ))}
              {!editor.objects.length && <p className="ory-studio-muted">The scene is empty. Add an object from the asset library.</p>}
            </div>
          </div>
          <aside className="ory-studio-card">
            <h2>AI design assistant</h2>
            <p className="ory-studio-muted">
              {ai?.available ? 'Live generation through the WYA Luna provider.' : ai?.blocker ?? 'Checking availability…'}
            </p>
            <select aria-label="AI experience kind" value={aiKind} onChange={event => setAiKind(event.target.value)}>
              {(ai?.kinds ?? []).map(entry => <option key={entry.kind} value={entry.kind}>{entry.label}</option>)}
            </select>
            <textarea aria-label="AI prompt" rows={3} value={aiPrompt} onChange={event => setAiPrompt(event.target.value)} placeholder="Describe a mood, room or outfit…" />
            <button type="button" className="ory-btn" disabled={!ai?.available || !aiPrompt.trim()} onClick={() => void generateAi()}>Generate concept</button>
            {aiResult && <pre className="ory-studio-ai">{aiResult}</pre>}
          </aside>
        </section>
      )}

      {tab === 'creations' && (
        <section className="ory-studio-grid">
          {creations.length === 0 && <p className="ory-studio-muted">No creations yet. Build one in the world editor.</p>}
          {creations.map(creation => (
            <article key={creation.creation_id} className="ory-studio-card">
              <h2>{creation.title}</h2>
              <p className="ory-studio-muted">{creation.kind} · v{creation.current_version} · {creation.visibility} · {creation.moderation_status}</p>
              <p>{creation.description}</p>
              <div className="ory-studio-row">
                <button type="button" className="ory-btn" onClick={() => void openCreation(creation.creation_id)}>Open in editor</button>
                <button type="button" className="ory-btn ory-btn--ghost" onClick={() => void removeCreation(creation.creation_id)}>Delete</button>
              </div>
            </article>
          ))}
          {owned.length > 0 && (
            <>
              <h2 className="ory-studio-span">Purchased creations</h2>
              {owned.map(item => {
                const listing = listings.find(entry => entry.listing_id === item.listing_id)
                const title = listing?.title ?? creations.find(entry => entry.creation_id === item.creation_id)?.title ?? item.creation_id
                return (
                  <article key={item.purchase_id} className="ory-studio-card">
                    <h2>{title}</h2>
                    <p className="ory-studio-muted">Purchased · {item.price_credits} ORV · viewer access</p>
                    <div className="ory-studio-row">
                      <button type="button" className="ory-btn" onClick={() => void openCreation(item.creation_id)}>Open owned copy</button>
                    </div>
                  </article>
                )
              })}
            </>
          )}
        </section>
      )}

      {tab === 'marketplace' && (
        <section className="ory-studio-grid">
          <div className="ory-studio-card ory-studio-span">
            <h2>Sell a creation</h2>
            <div className="ory-studio-row">
              <select aria-label="Creation to sell" value={sellCreationId} onChange={event => setSellCreationId(event.target.value)}>
                <option value="">Choose a creation…</option>
                {creations.map(creation => <option key={creation.creation_id} value={creation.creation_id}>{creation.title}</option>)}
              </select>
              <select aria-label="Marketplace category" value={sellCategory} onChange={event => setSellCategory(event.target.value)}>
                {MARKET_CATEGORIES.map(category => <option key={category} value={category}>{category}</option>)}
              </select>
              <label className="ory-studio-inline">
                Price (ORV)
                <input aria-label="Price in Orvyne credits" type="number" min={1} max={100000} value={sellPrice} onChange={event => setSellPrice(Number(event.target.value) || 1)} />
              </label>
              <button type="button" className="ory-btn" onClick={() => void publish()}>Submit listing</button>
            </div>
            <p className="ory-studio-muted">Listings are reviewed before they appear. Prices are in Orvyne credits, never real money.</p>
          </div>
          <div className="ory-studio-card ory-studio-span">
            <div className="ory-studio-row">
              <input aria-label="Search marketplace" placeholder="Search experiences…" value={marketQuery} onChange={event => setMarketQuery(event.target.value)} />
              <select aria-label="Filter category" value={marketCategory} onChange={event => setMarketCategory(event.target.value)}>
                <option value="">All categories</option>
                {MARKET_CATEGORIES.map(category => <option key={category} value={category}>{category}</option>)}
              </select>
              <select aria-label="Sort listings" value={marketSort} onChange={event => setMarketSort(event.target.value)}>
                <option value="newest">Newest</option>
                <option value="price_asc">Price ↑</option>
                <option value="price_desc">Price ↓</option>
                <option value="popular">Popular</option>
              </select>
              <button type="button" className="ory-btn" onClick={() => void run(async () => {
                const market = await searchMarketplace({ q: marketQuery, category: marketCategory || undefined, sort: marketSort, limit: 20 })
                setListings(market.listings)
              })}>Search</button>
              <label className="ory-studio-inline">
                Review rating
                <input aria-label="Review rating" type="number" min={1} max={5} value={reviewRating} onChange={event => setReviewRating(Math.min(5, Math.max(1, Number(event.target.value) || 5)))} />
              </label>
            </div>
          </div>
          {listings.map(listing => (
            <article key={listing.listing_id} className="ory-studio-card">
              <h2>{listing.title}</h2>
              <p className="ory-studio-muted">{listing.category} · {listing.price_credits} ORV · {listing.rating ?? 'no rating'} ({listing.review_count})</p>
              <p>{listing.description || 'Creator listing'}</p>
              <div className="ory-studio-row">
                <button type="button" className="ory-btn" disabled={listing.purchased} onClick={() => void buy(listing.listing_id)}>
                  {listing.purchased ? 'Owned' : `Buy · ${listing.price_credits} ORV`}
                </button>
                <button type="button" className="ory-btn ory-btn--ghost" onClick={() => void wish(listing)}>{listing.wishlisted ? 'Unwishlist' : 'Wishlist'}</button>
                {listing.purchased && <button type="button" className="ory-btn ory-btn--ghost" onClick={() => void openCreation(listing.creation_id)}>Open owned copy</button>}
                {listing.purchased && <button type="button" className="ory-btn ory-btn--ghost" onClick={() => void review(listing.listing_id)}>Review</button>}
                <button type="button" className="ory-btn ory-btn--ghost" onClick={() => void run(async () => {
                  await reportListing(listing.listing_id, 'inappropriate', 'Reported from the Studio')
                  toast('Report sent to moderation')
                })}>Report</button>
              </div>
            </article>
          ))}
        </section>
      )}

      {tab === 'stories' && (
        <section className="ory-studio-grid">
          {stories.map(story => (
            <article key={story.story_id} className="ory-studio-card">
              <h2>{story.title}</h2>
              <p className="ory-studio-muted">{story.kind} · {story.location_id} · {story.status}</p>
              <p>{story.summary}</p>
              <progress max={story.total_objectives} value={story.objective_index} />
              {story.current_chapter?.narration && (
                <p className="ory-studio-muted"><em>{story.current_chapter.title}: {story.current_chapter.narration}</em></p>
              )}
              <p className="ory-studio-muted">
                {story.current_objective ? `Next: ${story.current_objective.label}` : `${story.objective_index}/${story.total_objectives} objectives`}
              </p>
              {story.current_objective?.hint && (
                <p className="ory-studio-muted">Hint: {story.current_objective.hint}</p>
              )}
              <p className="ory-studio-muted">{story.objective_index}/{story.total_objectives} objectives{story.status === 'completed' ? ' · complete' : ''}</p>
              <button type="button" className="ory-btn" onClick={() => void storyAction(story)}>
                {story.status === 'available' ? 'Start' : story.status === 'active' ? 'Complete objective' : 'Replay'}
              </button>
            </article>
          ))}
          <div className="ory-studio-card ory-studio-span">
            <h2>Achievements</h2>
            {achievements.length === 0 ? <p className="ory-studio-muted">Complete a story to earn an achievement.</p> : (
              <ul className="ory-studio-list">{achievements.map(item => <li key={item.achievement_id}>{item.title}</li>)}</ul>
            )}
          </div>
        </section>
      )}

      {tab === 'albums' && (
        <section className="ory-studio-grid">
          <div className="ory-studio-card">
            <h2>New album</h2>
            <div className="ory-studio-row">
              <input aria-label="Album title" value={albumTitle} onChange={event => setAlbumTitle(event.target.value)} />
              <select aria-label="Album visibility" value={albumVisibility} onChange={event => setAlbumVisibility(event.target.value as typeof albumVisibility)}>
                <option value="private">Private</option>
                <option value="friends">Friends</option>
                <option value="public">Public</option>
              </select>
              <button type="button" className="ory-btn" onClick={() => void makeAlbum()}>Create</button>
            </div>
          </div>
          <div className="ory-studio-card">
            <h2>My albums</h2>
            <ul className="ory-studio-list">
              {albums.albums.map(album => (
                <li key={album.album_id}>
                  <span>{album.title} · {album.item_count} photos · {album.visibility}</span>
                  <span className="ory-studio-row">
                    <button type="button" className="ory-btn ory-btn--ghost" onClick={() => void viewAlbum(album.album_id)}>Open</button>
                    <button type="button" className="ory-btn ory-btn--ghost" onClick={() => void removeAlbum(album.album_id)}>Delete</button>
                  </span>
                </li>
              ))}
            </ul>
            <h3>Shared with me</h3>
            <ul className="ory-studio-list">
              {albums.shared.map(album => (
                <li key={album.album_id}>
                  <span>{album.title} · {album.item_count} photos</span>
                  <button type="button" className="ory-btn ory-btn--ghost" onClick={() => void viewAlbum(album.album_id)}>Open</button>
                </li>
              ))}
            </ul>
          </div>
          {openAlbum && (
            <div className="ory-studio-card ory-studio-span">
              <h2>{openAlbum.title}</h2>
              <p className="ory-studio-muted">{openAlbum.visibility} · {openAlbum.item_count} photos {openAlbum.is_owner ? '· yours' : '· shared'}</p>
              {openAlbum.is_owner && (
                <div className="ory-studio-row">
                  <select aria-label="Capture to add" value={captureToAdd} onChange={event => setCaptureToAdd(event.target.value)}>
                    <option value="">Choose a capture…</option>
                    {captures.map(capture => <option key={capture.capture_id} value={capture.capture_id}>{capture.name}</option>)}
                  </select>
                  <input aria-label="Caption" placeholder="Caption" value={captureCaption} onChange={event => setCaptureCaption(event.target.value)} />
                  <input aria-label="Location tag" placeholder="Location tag" value={captureLocation} onChange={event => setCaptureLocation(event.target.value)} />
                  <button type="button" className="ory-btn" onClick={() => void addCapture()}>Add</button>
                </div>
              )}
              <ul className="ory-studio-list">
                {(openAlbum.items ?? []).map(item => (
                  <li key={item.capture_id}>
                    <span>{item.name || item.capture_id} {item.caption ? `· ${item.caption}` : ''} {item.location_tag ? `· ${item.location_tag}` : ''}</span>
                    <a className="ory-btn ory-btn--ghost" href={item.image_url} target="_blank" rel="noreferrer">View image</a>
                    {openAlbum.is_owner && <button type="button" className="ory-btn ory-btn--ghost" onClick={() => void removeCapture(item.capture_id)}>Remove</button>}
                  </li>
                ))}
              </ul>
            </div>
          )}
        </section>
      )}

      {venueId && !venueEditing && (
        <VenueExplorer
          key={`${venueId}:${venueReload}`}
          destinationId={venueId}
          customObjects={venueCustomObjects}
          layoutLabel={venueLayout
            ? `${venueLayout.title} · ${venueLayout.role === 'owner' ? 'your layout' : `shared as ${venueLayout.role}`}`
            : 'No saved layout yet'}
          onEdit={venueLayout?.role === 'viewer' ? undefined : () => void editVenue()}
          onTravel={(destinationId, category) => void enterVenue(destinationId, category)}
          onExit={() => {
            void studioVisits.leave()
            // Leaving the interior ends the destination half of the session;
            // the saved city snapshot (if any) is what the world restores.
            try { worldSession.exitDestination() } catch { /* already in the streets */ }
            setVenueId(null)
            if (returnToCity) {
              setReturnToCity(false)
              navigate('/')
            }
          }}
          displayName={displayName}
          presenceAvatar={avatarProps
            ? { type: avatarProps.type, primary: avatarProps.primary, secondary: avatarProps.secondary }
            : undefined}
        />
      )}
    </div>
  )
}
