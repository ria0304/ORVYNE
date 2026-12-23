import { useEffect, useRef, useState } from 'react'
import { ApiError, BASE_URL, api } from '../../lib/api'
import { normalizePresenceStudio, presenceWebSocketUrl } from '../../lib/presence'
import {
  applyPeerTransforms, applyStudioMessage, emptyStudioCollab, pruneStudioPeers,
  studioPeerList, type StudioCollabState,
} from '../../lib/studioCollab'
import type { CareerProjectRow, CareerRow, CommissionRow, CommunityDetail, CommunityEventRow, CommunityPostRow, CommunityProgress, CommunityProjectRow, CommunityProposalRow, CommunityRow } from '../net/socialApi'
import {
  CREATION_KINDS, MARKETPLACE_CATEGORY_OPTIONS, creationSceneToFurniture,
  type CreationRow, type CreationSceneData, type DiscoveryRow, type ListingRow, type OwnedRow,
  type RefundRow,
} from '../net/creatorApi'
import { useGameRuntime } from '../runtime/useGameRuntime'
import type { HomeFurnitureItem } from '../state/types'
import { blueprintFromCreationScene, registerDynamicBlueprint } from '../../lib/venues3d'
import { dynamicDestinationId, dynamicSites, makeDynamicSite, registerDynamicSite } from '../world/destinations'
import type { DestinationCategory } from '../../lib/worldDestinations'

/**
 * Creator hub for the Studio drawer (Pack 9 → Priority 6): career profiles
 * earned from real activity, Luna/NPC commissions, communities — and now
 * the actual creation loop inside the game: create a Studio creation,
 * publish it to the marketplace (pending moderation, honestly labelled),
 * discover and buy other residents' work with ORV, then place what you
 * own into your game home (ownership is server-recorded; imports merge
 * into the live home build). Live co-editing (cursors, selection and
 * transforms over the studio presence socket, versioned merge on save)
 * runs right here via LiveCoEdit below.
 */

const communityId = (row: CommunityRow) => String(row.community_id ?? row.id ?? '')
const communityName = (row: CommunityRow) => String(row.name ?? row.title ?? 'Community')

interface CoEditObject {
  id: string
  asset_id: string
  position: { x: number; y: number; z: number }
  rotation: { x: number; y: number; z: number }
  scale: { x: number; y: number; z: number }
  extras: Record<string, unknown>
}

const vec3Of = (value: { x?: number; y?: number; z?: number } | undefined, fallback: number) => ({
  x: Number(value?.x ?? fallback) || 0,
  y: Number(value?.y ?? 0) || 0,
  z: Number(value?.z ?? fallback) || 0,
})

function toCoEditObjects(data: CreationSceneData | undefined): CoEditObject[] {
  const objects = Array.isArray(data?.objects) ? data.objects : []
  return objects.map((item, index) => {
    const { id: rawId, asset_id: rawAsset, position, rotation, scale, ...extras } = item
    return {
      id: typeof rawId === 'string' && rawId ? rawId : `obj-${index}`,
      asset_id: typeof rawAsset === 'string' && rawAsset ? rawAsset : 'object',
      position: vec3Of(position, 0),
      rotation: vec3Of(rotation, 0),
      scale: {
        x: Math.max(0.05, Math.min(20, Number(scale?.x ?? 1) || 1)),
        y: Math.max(0.05, Math.min(20, Number(scale?.y ?? 1) || 1)),
        z: Math.max(0.05, Math.min(20, Number(scale?.z ?? 1) || 1)),
      },
      extras: extras as Record<string, unknown>,
    }
  })
}

function toSceneData(objects: CoEditObject[]): CreationSceneData {
  return {
    objects: objects.map(item => ({
      ...item.extras,
      id: item.id,
      asset_id: item.asset_id,
      position: item.position,
      rotation: item.rotation,
      scale: item.scale,
    })),
  }
}

/** Placeable ORVYNE asset ids offered by the in-drawer scene editor. */
const CREATION_ASSET_CHOICES = [
  'furniture.sofa', 'furniture.table', 'furniture.chair', 'furniture.lamp',
  'furniture.plant', 'decor.frame', 'decor.rug', 'decor.shelf',
] as const

/**
 * Live co-editing session for one creation (Priority 4): cursors, selection
 * and in-progress transforms stream over the authenticated
 * `studio:<creation>` presence socket (the gateway checks owner/editor/
 * viewer roles at handshake). Peer transforms apply to everything except
 * the object you have selected (your drag is protected); durable saves go
 * through the versioned document with a three-way merge on conflict, so a
 * collaborator's newer save is merged — never silently overwritten.
 */
function LiveCoEdit({ creation, onSay }: { creation: CreationRow; onSay?: (line: string) => void }) {
  const gw = useGameRuntime().gateway
  const [objects, setObjects] = useState<CoEditObject[]>([])
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [baseData, setBaseData] = useState<CreationSceneData>({ objects: [] })
  const [baseVersion, setBaseVersion] = useState<number | null>(null)
  const [peers, setPeers] = useState<StudioCollabState>(emptyStudioCollab)
  const [connected, setConnected] = useState(false)
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState(false)
  const [assetToAdd, setAssetToAdd] = useState<string>(CREATION_ASSET_CHOICES[0])
  const objectCounterRef = useRef(0)
  const socketRef = useRef<WebSocket | null>(null)
  const sessionIdsRef = useRef<string[]>([])
  const publishRef = useRef<() => void>(() => undefined)

  useEffect(() => {
    let active = true
    gw.creator.getCreation(creation.creation_id)
      .then(detail => {
        if (!active) return
        const loaded = toCoEditObjects(detail.data)
        sessionIdsRef.current = loaded.map(item => item.id)
        setObjects(loaded)
        setBaseData(toSceneData(loaded))
        setBaseVersion(typeof detail.current_version === 'number' ? detail.current_version : null)
        setSelectedId(loaded[0]?.id ?? null)
      })
      .catch(err => { if (active) setNote(err instanceof Error ? err.message : 'This creation could not be loaded for co-editing.') })
    return () => { active = false }
  }, [creation.creation_id])

  // Peer transforms land on everything except your current selection.
  useEffect(() => {
    const list = studioPeerList(peers)
    if (!list.length) return
    setObjects(prev => applyPeerTransforms(prev, list, selectedId ? new Set([selectedId]) : new Set()))
  }, [peers, selectedId])

  useEffect(() => {
    const url = presenceWebSocketUrl(BASE_URL, null, `studio:${creation.creation_id}`)
    if (!url) {
      setNote('Live co-editing needs a signed-in session — sign in again to edit together.')
      return
    }
    const socket = new WebSocket(url)
    socketRef.current = socket
    socket.onopen = () => setConnected(true)
    socket.onclose = () => setConnected(false)
    socket.onerror = () => setNote('The live co-editing socket hiccuped — your edits still save through versions.')
    socket.onmessage = event => {
      try {
        const message = JSON.parse(String(event.data)) as Record<string, unknown>
        if (message.type !== 'studio') return
        const incoming = normalizePresenceStudio(message)
        if (incoming) setPeers(prev => applyStudioMessage(prev, incoming))
      } catch { /* malformed frame: ignore */ }
    }
    const prune = globalThis.setInterval(() => setPeers(prev => pruneStudioPeers(prev)), 5000)
    const heartbeat = globalThis.setInterval(() => publishRef.current(), 4000)
    return () => {
      globalThis.clearInterval(prune)
      globalThis.clearInterval(heartbeat)
      socketRef.current = null
      try { socket.close() } catch { /* already gone */ }
    }
  }, [creation.creation_id])

  const publish = () => {
    const socket = socketRef.current
    if (!socket || socket.readyState !== WebSocket.OPEN) return
    const selected = objects.find(item => item.id === selectedId) ?? null
    socket.send(JSON.stringify({
      type: 'studio',
      cursor: selected ? selected.position : null,
      selection: selected ? [selected.id] : [],
      transforms: selected
        ? [{ id: selected.id, position: selected.position, rotation: selected.rotation, scale: selected.scale }]
        : [],
    }))
  }
  publishRef.current = publish

  useEffect(() => { publish() }, [objects, selectedId])

  const selected = objects.find(item => item.id === selectedId) ?? null
  const round2 = (value: number) => Math.round(value * 100) / 100
  const clampScale = (value: number) => Math.max(0.25, Math.min(4, round2(value)))
  const editSelected = (patch: Partial<Pick<CoEditObject, 'position' | 'rotation' | 'scale'> & { position: CoEditObject['position'] }>) => {
    if (!selectedId) return
    setObjects(prev => prev.map(item => (item.id === selectedId ? { ...item, ...patch } : item)))
  }
  const nudge = (dx: number, dz: number, dRotY = 0, dScale = 0) => {
    if (!selected) return
    editSelected({
      position: { ...selected.position, x: round2(selected.position.x + dx), z: round2(selected.position.z + dz) },
      rotation: { ...selected.rotation, y: round2(selected.rotation.y + dRotY) },
      scale: { ...selected.scale, x: clampScale(selected.scale.x + dScale), z: clampScale(selected.scale.z + dScale) },
    })
  }

  const addObject = () => {
    objectCounterRef.current += 1
    const index = objects.length + objectCounterRef.current
    const id = `obj-${Date.now().toString(36)}-${objectCounterRef.current}`
    const next: CoEditObject = {
      id,
      asset_id: assetToAdd,
      position: { x: round2((index % 4) * 0.9 - 1.35), y: 0, z: round2(1 + Math.floor(index / 4) * 0.9) },
      rotation: { x: 0, y: 0, z: 0 },
      scale: { x: 1, y: 1, z: 1 },
      extras: {},
    }
    setObjects(prev => [...prev, next])
    setSelectedId(id)
    setNote(`Added ${assetToAdd}. Move it into place, then save a shared version.`)
  }

  const adoptRemote = (data: CreationSceneData) => {
    const adopted = toCoEditObjects(data).map((item, index) => ({
      ...item,
      id: item.id && sessionIdsRef.current.includes(item.id) ? item.id : (sessionIdsRef.current[index] ?? item.id),
    }))
    setObjects(adopted)
    setBaseData(toSceneData(adopted))
    return adopted
  }

  const save = async () => {
    setBusy(true)
    setNote('')
    const data = toSceneData(objects)
    try {
      const saved = await gw.creator.updateCreation(creation.creation_id, data, baseVersion)
      setBaseData(data)
      if (typeof saved.current_version === 'number') setBaseVersion(saved.current_version)
      setNote(`Saved version ${saved.current_version ?? '—'} — everyone co-editing now shares exactly this scene.`)
      onSay?.('Luna: “Saved together, in one version. Nice teamwork.”')
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) {
        try {
          const remote = await gw.creator.getCreation(creation.creation_id)
          const remoteData = (() => {
            const raw = remote.data ?? { objects: [] }
            const objectsIn = Array.isArray(raw.objects) ? raw.objects : []
            return {
              ...raw,
              objects: objectsIn.map((item, index) => ({
                ...item,
                id: typeof item.id === 'string' && item.id ? item.id : (sessionIdsRef.current[index] ?? `obj-${index}`),
              })),
            } as CreationSceneData
          })()
          const merged = await gw.creator.mergeCreationScene(creation.creation_id, baseData, data, remoteData)
          const saved2 = await gw.creator.updateCreation(creation.creation_id, merged.data, remote.current_version ?? null)
          adoptRemote(merged.data)
          setBaseData(merged.data)
          if (typeof saved2.current_version === 'number') setBaseVersion(saved2.current_version)
          setNote(merged.conflicts.length
            ? `Merged with a newer save — both sides changed ${merged.conflicts.join(', ')}; your local version was kept there, everything else merged. Saved as version ${saved2.current_version ?? '—'}.`
            : `Merged cleanly with a collaborator's newer save. Saved as version ${saved2.current_version ?? '—'}.`)
        } catch (mergeErr) {
          setNote(mergeErr instanceof Error ? mergeErr.message : 'That save conflicted and the merge could not complete — nothing was overwritten.')
        }
      } else {
        setNote(err instanceof Error ? err.message : 'That save could not complete — nothing was overwritten.')
      }
    } finally {
      setBusy(false)
    }
  }

  const peerList = studioPeerList(peers)
  return (
    <div className="ory-event-card" aria-label={`Live co-editing ${creation.title}`}>
      <strong>Co-editing “{creation.title}” live</strong>
      <p className="ory-note">
        {connected
          ? `Live${baseVersion ? ` · at version ${baseVersion}` : ''} — move an object and partners see it transform as you work. Your selected object is protected from their drags until you pick another.`
          : 'Connecting to the editing session… edits still save through versions if the socket drops.'}
      </p>
      {peerList.length > 0 && (
        <p className="ory-note">
          Here now: {peerList.map(peer => peer.selection.length ? `${peer.userId} (on ${peer.selection.join(', ')})` : peer.userId).join(' · ')}
        </p>
      )}
      {objects.length ? (
        <>
          <div className="ory-chip-row" aria-label="Objects in this creation">
            {objects.map(item => (
              <button key={item.id} type="button" className={item.id === selectedId ? 'active' : ''}
                onClick={() => setSelectedId(item.id)}>
                {item.asset_id}
              </button>
            ))}
          </div>
          {selected && (
            <div className="ory-row" aria-label={`Edit ${selected.asset_id}`}>
              <span className="ory-note">
                {selected.asset_id} at ({selected.position.x.toFixed(1)}, {selected.position.z.toFixed(1)}) · ×{selected.scale.x.toFixed(2)}
              </span>
              <button type="button" className="ory-btn ory-btn--ghost" aria-label="Move west" onClick={() => nudge(-0.5, 0)}>←</button>
              <button type="button" className="ory-btn ory-btn--ghost" aria-label="Move east" onClick={() => nudge(0.5, 0)}>→</button>
              <button type="button" className="ory-btn ory-btn--ghost" aria-label="Move north" onClick={() => nudge(0, -0.5)}>↑</button>
              <button type="button" className="ory-btn ory-btn--ghost" aria-label="Move south" onClick={() => nudge(0, 0.5)}>↓</button>
              <button type="button" className="ory-btn ory-btn--ghost" aria-label="Rotate left" onClick={() => nudge(0, 0, -Math.PI / 4)}>⟲</button>
              <button type="button" className="ory-btn ory-btn--ghost" aria-label="Rotate right" onClick={() => nudge(0, 0, Math.PI / 4)}>⟳</button>
              <button type="button" className="ory-btn ory-btn--ghost" aria-label="Smaller" disabled={selected.scale.x <= 0.25} onClick={() => nudge(0, 0, 0, -0.25)}>−</button>
              <button type="button" className="ory-btn ory-btn--ghost" aria-label="Bigger" disabled={selected.scale.x >= 4} onClick={() => nudge(0, 0, 0, 0.25)}>+</button>
            </div>
          )}
        </>
      ) : (
        <p className="ory-note">This creation has no placed objects yet — add a piece below to start building the scene.</p>
      )}
      <div className="ory-row" aria-label="Add an object">
        <select value={assetToAdd} onChange={event => setAssetToAdd(event.target.value)} aria-label="Object to add">
          {CREATION_ASSET_CHOICES.map(asset => <option key={asset} value={asset}>{asset}</option>)}
        </select>
        <button type="button" className="ory-btn ory-btn--ghost" disabled={busy} onClick={addObject}>
          Add piece
        </button>
      </div>
      {note && <p className="ory-note" role="status">{note}</p>}
      <div className="ory-drawer-actions">
        <button type="button" className="ory-btn ory-btn--primary" disabled={busy || !objects.length} onClick={() => void save()}>
          {busy ? 'Saving together…' : 'Save shared version'}
        </button>
      </div>
    </div>
  )
}

export function CreatorPanel({ onSay, onImportToHome, importDisabled }: {
  onSay?: (line: string) => void
  /** Merge creation furniture into the player's own home; resolves the
   * number of pieces actually placed. */
  onImportToHome?: (items: HomeFurnitureItem[], title: string) => Promise<number>
  /** True while visiting someone else's home. */
  importDisabled?: boolean
}) {
  const runtime = useGameRuntime()
  const gw = runtime.gateway
  const [careers, setCareers] = useState<CareerRow[]>([])
  const [careerProjects, setCareerProjects] = useState<CareerProjectRow[]>([])
  const [showCommunityForm, setShowCommunityForm] = useState(false)
  const [newCommunityName, setCommunityName] = useState('')
  const [newCommunityDesc, setCommunityDesc] = useState('')
  const [newCommunityCategory, setCommunityCategory] = useState('reading')
  const [selectedCommunityId, setSelectedCommunityId] = useState<string | null>(null)
  const [communityDetail, setCommunityDetail] = useState<CommunityDetail | null>(null)
  const [communityPosts, setCommunityPosts] = useState<CommunityPostRow[]>([])
  const [communityPostBody, setCommunityPostBody] = useState('')
  const [communityProgress, setCommunityProgress] = useState<CommunityProgress | null>(null)
  const [communityEvents, setCommunityEvents] = useState<CommunityEventRow[]>([])
  const [communityProjects, setCommunityProjects] = useState<CommunityProjectRow[]>([])
  const [communityProposals, setCommunityProposals] = useState<CommunityProposalRow[]>([])
  const [projectTitle, setProjectTitle] = useState('')
  const [proposalTitle, setProposalTitle] = useState('')
  const [eventTitle, setEventTitle] = useState('')
  const [eventKind, setEventKind] = useState('celebration')
  const [eventStart, setEventStart] = useState('')
  const [eventMax, setEventMax] = useState('')
  const [collections, setCollections] = useState<Array<{ collection_id: string; name: string; item_count: number }>>([])
  const [collectionName, setCollectionName] = useState('')
  const [pendingCollection, setPendingCollection] = useState<{ id: string; action: 'restore' | 'delete' } | null>(null)

  const loadCollections = () => {
    gw.social.listCollections()
      .then(rows => setCollections(rows.map(row => ({ collection_id: row.collection_id, name: row.name, item_count: row.item_count }))))
      .catch(() => setCollections([]))
  }
  const [commissions, setCommissions] = useState<CommissionRow[]>([])
  const [communities, setCommunities] = useState<CommunityRow[]>([])
  const [creations, setCreations] = useState<CreationRow[]>([])
  const [listings, setListings] = useState<ListingRow[]>([])
  const [myListings, setMyListings] = useState<ListingRow[]>([])
  const [listingPriceDrafts, setListingPriceDrafts] = useState<Record<string, number>>({})
  const [owned, setOwned] = useState<OwnedRow[]>([])
  const [refunds, setRefunds] = useState<RefundRow[]>([])
  const [discover, setDiscover] = useState<DiscoveryRow[]>([])
  const [discoverQuery, setDiscoverQuery] = useState('')
  const [discoverSort, setDiscoverSort] = useState<'recent' | 'featured' | 'popular'>('featured')
  const [error, setError] = useState('')
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState(false)
  const [newTitle, setNewTitle] = useState('')
  const [newKind, setNewKind] = useState<string>(CREATION_KINDS[0])
  // Publish drafts are per-creation: one shared category/price state made
  // every card silently overwrite the others' listing terms.
  const [publishDrafts, setPublishDrafts] = useState<Record<string, { category: string; price: number }>>({})
  const draftFor = (creationId: string) => publishDrafts[creationId]
    ?? { category: MARKETPLACE_CATEGORY_OPTIONS[0], price: 50 }
  const patchDraft = (creationId: string, patch: Partial<{ category: string; price: number }>) =>
    setPublishDrafts(prev => ({ ...prev, [creationId]: { ...draftFor(creationId), ...patch } }))
  const [query, setQuery] = useState('')
  const [marketCategory, setMarketCategory] = useState('')
  const [coEditId, setCoEditId] = useState<string | null>(null)

  const loadCareerProjects = () => {
    gw.social.listCareerProjects().then(setCareerProjects).catch(() => setCareerProjects([]))
  }

  const saveCurrentSpace = async () => {
    const [inv, world, assignments, furnitureRes] = await Promise.all([
      api<{ slots?: unknown[]; storage?: unknown[] }>('/api/inventory/state'),
      api<{ visited_rooms?: string[]; weather?: string }>('/api/world/state'),
      api<{ assignments?: Record<string, string> }>('/api/integrate/room-assignments'),
      api<{ furniture?: Array<Record<string, unknown>> }>('/api/furniture/restore'),
    ])
    const furniture = (furnitureRes.furniture ?? []).map(item => {
      const pos = (item.position && typeof item.position === 'object' ? item.position : {}) as Record<string, unknown>
      return {
        furniture_id: String(item.furniture_id ?? ''),
        furniture_type: String(item.furniture_type ?? 'lamp'),
        room_id: String(item.room_id ?? 'free'),
        position_x: Number(pos.x ?? item.position_x ?? 0),
        position_y: Number(pos.y ?? item.position_y ?? 0),
        position_z: Number(pos.z ?? item.position_z ?? 0),
        rotation_y: Number(item.rotation_y ?? 0),
      }
    })
    const weather = world.weather === 'cloudy' || world.weather === 'rain' ? world.weather : 'clear'
    await gw.social.saveCollection(collectionName.trim(), {
      slots: inv.slots ?? [],
      storage: inv.storage ?? [],
      furniture,
      room_assignments: assignments.assignments ?? {},
      visited_rooms: world.visited_rooms ?? [],
      weather,
    })
    setCollectionName('')
    loadCollections()
  }

  const openCommunity = (id: string) => {
    setSelectedCommunityId(id)
    gw.social.getCommunity(id).then(setCommunityDetail).catch(() => setCommunityDetail(null))
    gw.social.listCommunityPosts(id).then(setCommunityPosts).catch(() => setCommunityPosts([]))
    gw.social.getCommunityProgress(id).then(setCommunityProgress).catch(() => setCommunityProgress(null))
    gw.social.listCommunityEvents(id).then(setCommunityEvents).catch(() => setCommunityEvents([]))
    gw.social.listCommunityProjects(id).then(setCommunityProjects).catch(() => setCommunityProjects([]))
    gw.social.listCommunityProposals(id).then(setCommunityProposals).catch(() => setCommunityProposals([]))
  }

  const load = () => {
    gw.social.listCareers().then(setCareers).catch(() => setCareers([]))
    loadCareerProjects()
    gw.social.listCommissions().then(setCommissions)
      .catch(err => setError(err instanceof Error ? err.message : 'Commissions could not be loaded.'))
    gw.social.listCommunities().then(setCommunities).catch(() => setCommunities([]))
    gw.creator.listCreations(true).then(setCreations).catch(() => setCreations([]))
    gw.creator.searchListings().then(setListings).catch(() => setListings([]))
    gw.creator.listMyListings().then(setMyListings).catch(() => setMyListings([]))
    gw.creator.listOwned().then(setOwned).catch(() => setOwned([]))
    gw.creator.listRefunds().then(setRefunds).catch(() => setRefunds([]))
    gw.creator.discoverCreations('', undefined, 'featured').then(result => setDiscover(result.creations)).catch(() => setDiscover([]))
  }
  useEffect(() => { load(); loadCollections() }, [])

  const run = async (action: () => Promise<unknown>, success: string) => {
    setBusy(true)
    setError('')
    try {
      await action()
      setNote(success)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'That did not work — nothing was changed.')
    } finally {
      setBusy(false)
      load()
    }
  }

  const claim = (commission: CommissionRow) => {
    const requestId = `claim-${commission.commission_id}-${Date.now()}`
    void run(async () => {
      const result = await gw.social.claimCommission(commission.commission_id, requestId) as Record<string, unknown>
      const already = String(result.status ?? result.state ?? '') === 'already_claimed'
      setNote(already
        ? 'Already claimed once — commissions never double-pay.'
        : `Commission claimed. ${JSON.stringify(result.rewards ?? result.reward ?? 'Reward added to your wallet.')} `)
      onSay?.('Luna: “Commission done — nicely worked.”')
    }, '')
  }

  const createMine = () => {
    if (!newTitle.trim()) { setNote('Give your creation a title first.'); return }
    void run(async () => {
      await gw.creator.createCreation({ kind: newKind, title: newTitle.trim() })
      setNewTitle('')
    }, `“${newTitle.trim()}” created in the Studio — publish it below when you’re ready.`)
  }

  const publishMine = (creation: CreationRow) => {
    const draft = draftFor(creation.creation_id)
    const price = Math.max(1, Math.round(draft.price) || 1)
    void run(
      () => gw.creator.publishCreation({ creationId: creation.creation_id, category: draft.category, priceCredits: price }),
      `“${creation.title}” sent for moderation at ${price} ORV. It appears in the marketplace once approved — no faking the queue.`,
    )
  }

  const buyListing = (listing: ListingRow) => {
    void run(
      () => gw.creator.purchaseListing(listing.listing_id),
      `Bought “${listing.title}” — it is in “I own these” below, ready to place in your home.`,
    )
  }

  const updateListingPrice = (listing: ListingRow) => {
    const draft = listingPriceDrafts[listing.listing_id]
    const price = Math.max(1, Math.round(typeof draft === 'number' && Number.isFinite(draft) ? draft : listing.price_credits) || 1)
    void run(
      () => gw.creator.updateListing(listing.listing_id, { priceCredits: price }),
      `“${listing.title}” now sells for ${price} ORV — buyers see the new price at once.`,
    )
  }

  const delistMine = (listing: ListingRow) => {
    void run(
      () => gw.creator.delistListing(listing.listing_id),
      `“${listing.title}” is off the market. Existing owners keep what they bought.`,
    )
  }

  const requestRefundFor = (row: OwnedRow) => {
    void run(
      () => gw.creator.requestRefund(row.purchase_id, 'Requested from Creator Panel'),
      'Refund requested — an admin reviews disputes. Nothing changes until it is approved.',
    )
  }

  const refreshMarket = () => {
    setBusy(true)
    gw.creator.searchListings(query, marketCategory || undefined)
      .then(setListings)
      .catch(err => setError(err instanceof Error ? err.message : 'The marketplace could not be searched.'))
      .finally(() => setBusy(false))
  }

  const refreshDiscover = () => {
    setBusy(true)
    gw.creator.discoverCreations(discoverQuery, undefined, discoverSort)
      .then(result => setDiscover(result.creations))
      .catch(err => setError(err instanceof Error ? err.message : 'Explore could not be searched.'))
      .finally(() => setBusy(false))
  }

  const launchPublic = (creation: CreationRow) => {
    void run(
      () => gw.creator.submitCreationForPublication(creation.creation_id),
      `“${creation.title}” submitted for moderation — it appears in Explore once approved, never before.`,
    )
  }

  const reportDestination = (creation: DiscoveryRow) => {
    void run(
      () => gw.creator.reportCreation(creation.creation_id, 'inappropriate', 'Reported from Explore'),
      `“${creation.title}” reported to moderation. The queue is checked by admins — nothing is auto-removed.`,
    )
  }

  const visitCreation = (creationId: string, fallbackTitle: string, category?: string) => {
    void run(async () => {
      const detail = await gw.creator.getCreation(creationId)
      const title = detail.title || fallbackTitle
      const destinationId = dynamicDestinationId(creationId)
      const blueprint = blueprintFromCreationScene(destinationId, title, detail.data)
      registerDynamicBlueprint(blueprint)
      const destCategory: DestinationCategory =
        category === 'fashion' || category === 'jewellery' ? 'commercial'
        : category === 'interior-design' || category === 'home-designs' || category === 'furniture' ? 'residential'
        : category === 'artwork' || category === 'photography' ? 'cultural'
        : 'recreational'
      registerDynamicSite(makeDynamicSite(destinationId, title, destCategory, dynamicSites().length))
      runtime.travelToDestination(destinationId)
      setNote(`Taking you to “${title}” — a resident-built place on North Avenue.`)
    }, '')
  }

  const placeInHome = (creationId: string, fallbackTitle: string) => {
    if (!onImportToHome) return
    void run(async () => {
      const detail = await gw.creator.getCreation(creationId)
      const items = creationSceneToFurniture(detail.data, creationId)
      if (!items.length) {
        setNote(`“${detail.title || fallbackTitle}” holds no furniture pieces the home can place yet — it stays in your collection, honestly unplaced.`)
        return
      }
      const placed = await onImportToHome(items, detail.title || fallbackTitle)
      setNote(`Placed ${placed} piece${placed === 1 ? '' : 's'} from “${detail.title || fallbackTitle}” into your home — open Home Build to admire them with the rest.`)
      onSay?.('Luna: “New pieces in the house. The rooms approve.”')
    }, '')
  }

  return (
    <div className="ory-creator">
      <p className="ory-lead">Careers grow from what you actually do on the Lane — styling, photographing, building, designing. Commissions pay virtual ORV only, once each.</p>
      {error && <p className="ory-error" role="alert">{error}</p>}
      {note && <p className="ory-note" role="status">{note}</p>}

      <h3 className="ory-mission-season">Studio creations</h3>
      <p className="ory-note">Create here, publish to the marketplace, and place what you own into your home. Furniture you place counts toward Interior Designer progression.</p>
      <div className="ory-row">
        <input
          value={newTitle} onChange={event => setNewTitle(event.target.value)}
          placeholder="Creation title" aria-label="New creation title" maxLength={120}
        />
        <select value={newKind} onChange={event => setNewKind(event.target.value)} aria-label="Creation kind">
          {CREATION_KINDS.map(kind => <option key={kind} value={kind}>{kind}</option>)}
        </select>
        <button type="button" className="ory-btn ory-btn--primary" disabled={busy || !newTitle.trim()} onClick={createMine}>
          Create
        </button>
      </div>
      {creations.length ? creations.slice(0, 8).map(creation => (
        <div key={creation.creation_id} className="ory-codex-item">
          <div>
            <strong>{creation.title}</strong>
            <p>
              {creation.kind} · {creation.visibility ?? 'private'}
              {creation.role ? ` · ${creation.role}` : ''}
              {creation.moderation_status ? ` · ${creation.moderation_status}` : ''}
            </p>
            <div className="ory-row">
              {(creation.role === 'owner' || creation.role === 'editor') && (
                <button type="button" className="ory-btn ory-btn--ghost" disabled={busy}
                  onClick={() => setCoEditId(current => (current === creation.creation_id ? null : creation.creation_id))}>
                  {coEditId === creation.creation_id ? 'Close co-editing' : 'Co-edit live'}
                </button>
              )}
              {creation.role === 'owner' && (
                <>
                  <select value={draftFor(creation.creation_id).category} onChange={event => patchDraft(creation.creation_id, { category: event.target.value })} aria-label={`Marketplace category for ${creation.title}`}>
                    {MARKETPLACE_CATEGORY_OPTIONS.map(cat => <option key={cat} value={cat}>{cat}</option>)}
                  </select>
                  <input
                    type="number" min={1} max={100000} value={draftFor(creation.creation_id).price}
                    onChange={event => patchDraft(creation.creation_id, { price: Number(event.target.value) })}
                    aria-label={`Listing price for ${creation.title}`} style={{ width: '5.5rem' }}
                  />
                  <button type="button" className="ory-btn ory-btn--ghost" disabled={busy}
                    onClick={() => publishMine(creation)}>
                    List for sale
                  </button>
                  <button type="button" className="ory-btn ory-btn--ghost" disabled={busy}
                    onClick={() => launchPublic(creation)}>
                    Launch in Explore
                  </button>
                </>
              )}
              {onImportToHome && (
                <button type="button" className="ory-btn ory-btn--primary" disabled={busy || importDisabled}
                  onClick={() => placeInHome(creation.creation_id, creation.title)}>
                  Place in my home
                </button>
              )}
              {!importDisabled && (
                <button type="button" className="ory-btn ory-btn--ghost" disabled={busy}
                  onClick={() => visitCreation(creation.creation_id, creation.title)}>
                  Visit
                </button>
              )}
            </div>
          </div>
        </div>
      )) : <p className="ory-note">No creations yet — name one above and it will live here, publishable and placeable.</p>}
      {coEditId && (() => {
        const target = creations.find(creation => creation.creation_id === coEditId)
        return target ? <LiveCoEdit key={target.creation_id} creation={target} onSay={onSay} /> : null
      })()}
      {importDisabled && <p className="ory-note">You are visiting — creations place into your own home, so end the visit first.</p>}

      <h3 className="ory-mission-season">Explore destinations</h3>
      <p className="ory-note">Approved resident-built places from across ORVYNE. Search, sort, visit in the world, or report content that breaks the rules.</p>
      <div className="ory-row">
        <input
          value={discoverQuery} onChange={event => setDiscoverQuery(event.target.value)}
          placeholder="Search destinations…" aria-label="Search destinations" maxLength={80}
        />
        <select value={discoverSort} onChange={event => setDiscoverSort(event.target.value as 'recent' | 'featured' | 'popular')} aria-label="Destination sort">
          <option value="featured">Featured</option>
          <option value="popular">Popular</option>
          <option value="recent">Recent</option>
        </select>
        <button type="button" className="ory-btn ory-btn--ghost" disabled={busy} onClick={refreshDiscover}>
          Search
        </button>
      </div>
      {discover.length ? discover.map(place => (
        <div key={place.creation_id} className="ory-event-card">
          <strong>{place.title}</strong>
          <p className="ory-note">
            {place.kind}
            {place.creator_name ? ` · by ${place.creator_name}` : ''}
            {place.rating ? ` · ★ ${place.rating}` : ''}
            {place.purchase_count ? ` · ${place.purchase_count} bought` : ''}
          </p>
          {place.description ? <p className="ory-note">{place.description}</p> : null}
          <div className="ory-row">
            {!importDisabled && (
              <button type="button" className="ory-btn ory-btn--primary" disabled={busy}
                onClick={() => visitCreation(place.creation_id, place.title)}>
                Visit
              </button>
            )}
            <button type="button" className="ory-btn ory-btn--ghost" disabled={busy}
              onClick={() => reportDestination(place)}>
              Report
            </button>
          </div>
        </div>
      )) : <p className="ory-note">No approved destinations match yet — creators publish, then admins approve before anything appears here.</p>}

      <h3 className="ory-mission-season">Marketplace</h3>
      <div className="ory-row">
        <input
          value={query} onChange={event => setQuery(event.target.value)}
          placeholder="Search creations…" aria-label="Search marketplace" maxLength={80}
        />
        <select value={marketCategory} onChange={event => setMarketCategory(event.target.value)} aria-label="Marketplace category filter">
          <option value="">All categories</option>
          {MARKETPLACE_CATEGORY_OPTIONS.map(cat => <option key={cat} value={cat}>{cat}</option>)}
        </select>
        <button type="button" className="ory-btn ory-btn--ghost" disabled={busy} onClick={refreshMarket}>
          Search
        </button>
      </div>
      {listings.length ? listings.map(listing => (
        <div key={listing.listing_id} className="ory-event-card">
          <strong>{listing.title}</strong>
          <p className="ory-note">
            {listing.category} · {listing.price_credits} ORV
            {listing.rating ? ` · ★ ${listing.rating}` : ''}
            {listing.purchased ? ' · owned ✓' : ''}
          </p>
          <div className="ory-row">
            {!listing.purchased && (
              <button type="button" className="ory-btn ory-btn--primary" disabled={busy}
                onClick={() => buyListing(listing)}>
                Buy for {listing.price_credits} ORV
              </button>
            )}
            {onImportToHome && (
              <button type="button" className="ory-btn ory-btn--ghost" disabled={busy || importDisabled}
                onClick={() => placeInHome(listing.creation_id, listing.title)}>
                Place in my home
              </button>
            )}
            {!importDisabled && (
              <button type="button" className="ory-btn ory-btn--ghost" disabled={busy}
                onClick={() => visitCreation(listing.creation_id, listing.title, listing.category)}>
                Visit
              </button>
            )}
          </div>
        </div>
      )) : <p className="ory-note">No active listings match — approved creations from residents will appear here.</p>}

      {myListings.length > 0 && (
        <>
          <h3 className="ory-mission-season">My listings</h3>
          <p className="ory-note">Pending listings wait for admin approval. Active listings can change price or leave the market at any time.</p>
          {myListings.slice(0, 8).map(listing => (
            <div key={listing.listing_id} className="ory-friend-row">
              <strong>{listing.title}</strong>
              <small>{listing.status.replace('_', ' ')} · {listing.category} · {listing.price_credits} ORV</small>
              {(listing.status === 'active' || listing.status === 'pending_review') && (
                <div className="ory-row">
                  <input
                    type="number" min={1} max={100000}
                    value={listingPriceDrafts[listing.listing_id] ?? listing.price_credits}
                    onChange={event => setListingPriceDrafts(prev => ({ ...prev, [listing.listing_id]: Number(event.target.value) }))}
                    aria-label={`New price for ${listing.title}`} style={{ width: '5.5rem' }}
                  />
                  <button type="button" className="ory-btn ory-btn--ghost" disabled={busy}
                    onClick={() => updateListingPrice(listing)}>
                    Update price
                  </button>
                  {listing.status === 'active' && (
                    <button type="button" className="ory-btn ory-btn--ghost" disabled={busy}
                      onClick={() => delistMine(listing)}>
                      Delist
                    </button>
                  )}
                </div>
              )}
            </div>
          ))}
        </>
      )}

      {owned.length > 0 && (
        <>
          <h3 className="ory-mission-season">I own these</h3>
          {owned.slice(0, 8).map(row => {
            const title = creations.find(creation => creation.creation_id === row.creation_id)?.title
              ?? listings.find(listing => listing.creation_id === row.creation_id)?.title
            const pendingRefund = refunds.some(refund => refund.purchase_id === row.purchase_id && refund.status === 'pending')
            return (
            <div key={row.purchase_id} className="ory-friend-row">
              <strong>{title ?? row.creation_id}</strong>
              <small>bought for {row.price_credits} ORV{title ? ` · ${row.creation_id}` : ''}{pendingRefund ? ' · refund pending review' : ''}</small>
              {onImportToHome && (
                <button type="button" className="ory-btn ory-btn--ghost" disabled={busy || importDisabled}
                  onClick={() => placeInHome(row.creation_id, title ?? 'Purchased creation')}>
                  Place in my home
                </button>
              )}
              {!importDisabled && (
                <button type="button" className="ory-btn ory-btn--ghost" disabled={busy}
                  onClick={() => visitCreation(row.creation_id, title ?? 'Purchased creation')}>
                  Visit
                </button>
              )}
              {!pendingRefund && (
                <button type="button" className="ory-btn ory-btn--ghost" disabled={busy}
                  onClick={() => requestRefundFor(row)}>
                  Request refund
                </button>
              )}
            </div>
            )
          })}
          {refunds.length > 0 && (
            <>
              <h4 className="ory-mission-season">Refund requests</h4>
              {refunds.slice(0, 8).map(refund => (
                <div key={refund.refund_id} className="ory-friend-row">
                  <strong>{refund.status === 'pending' ? 'Refund pending review' : refund.status === 'approved' ? 'Refund approved' : 'Refund declined'}</strong>
                  <small>{refund.amount} ORV{refund.resolution_reason ? ` · ${refund.resolution_reason}` : ''}</small>
                </div>
              ))}
            </>
          )}
        </>
      )}

      <h3 className="ory-mission-season">Careers</h3>
      {careers.length ? careers.map(career => (
        <div key={career.career_key} className="ory-codex-item ory-codex-item--unlocked">
          <div>
            <strong>{career.title}</strong>
            <p>{career.description}</p>
            <small>Level {career.level} · {career.xp} XP · {career.projects_completed} project{career.projects_completed === 1 ? '' : 's'} · {career.credits_earned} ORV earned</small>
            {(career.templates ?? []).length > 0 && (
              <div className="ory-row">
                {(career.templates ?? []).map(template => (
                  <button
                    key={template.key} type="button" className="ory-btn ory-btn--ghost" disabled={busy}
                    onClick={() => void run(
                      () => gw.social.startCareerProject(career.career_key, template.key).then(() => loadCareerProjects()),
                      `Started "${template.title}" — progress is earned by real activity on the Lane.`,
                    )}
                  >
                    Start {template.title}
                  </button>
                ))}
              </div>
            )}
          </div>
        </div>
      )) : <p className="ory-note">Career profiles could not be loaded right now — styling a look still earns Stylist XP on missions.</p>}

      <section aria-label="Active career projects">
        <h4 className="ory-mission-season">Active career projects</h4>
        <div className="ory-row">
          <button type="button" className="ory-btn ory-btn--ghost" disabled={busy} onClick={() => { loadCareerProjects(); gw.social.listCareers().then(setCareers).catch(() => undefined) }}>
            Refresh career progress
          </button>
        </div>
        {careerProjects.length ? careerProjects.map(project => (
          <div key={String(project.project_id)} className="ory-codex-item ory-codex-item--unlocked">
            <div>
              <strong>{project.title}</strong>
              <p>{project.requirements.map(req => {
                const done = project.progress?.[req.kind]?.current ?? 0
                return `${req.label}: ${done}/${req.target}`
              }).join(' · ')}</p>
            </div>
            <button
              type="button" className="ory-btn ory-btn--primary" disabled={busy || !project.complete}
              onClick={() => void run(
                () => gw.social.claimCareerProject(project.project_id).then(() => { loadCareerProjects(); gw.social.listCareers().then(setCareers).catch(() => undefined) }),
                'Reward claimed — XP and ORV are on your profile.',
              )}
            >
              Claim {project.title}
            </button>
          </div>
        )) : <p className="ory-note">No active career projects — start one from a career above.</p>}
      </section>

      <h3 className="ory-mission-season">Commissions</h3>
      {commissions.length ? commissions.map(commission => (
        <div key={commission.commission_id} className="ory-event-card">
          <strong>{commission.title}</strong>
          <p className="ory-note">{commission.prompt}</p>
          <p className="ory-note">Status: {commission.status}
            {commission.total_steps ? ` · step ${Math.min((commission.current_step ?? 0) + 1, commission.total_steps)}/${commission.total_steps}` : ''}
          </p>
          <div className="ory-row">
            {commission.status === 'offered' && (
              <button type="button" className="ory-btn ory-btn--primary" disabled={busy}
                onClick={() => void run(() => gw.social.acceptCommission(commission.commission_id), 'Commission accepted — steps are in the commission card.')}>
                Accept
              </button>
            )}
            {commission.status === 'offered' && (
              <button type="button" className="ory-btn ory-btn--ghost" disabled={busy}
                onClick={() => void run(() => gw.social.dismissCommission(commission.commission_id), 'Commission dismissed — no penalty, ever.')}>
                Dismiss
              </button>
            )}
            {(commission.status === 'ready' || commission.status === 'active') && (
              <button type="button" className="ory-btn ory-btn--primary" disabled={busy}
                onClick={() => claim(commission)}>
                Claim reward
              </button>
            )}
          </div>
        </div>
      )) : <p className="ory-note">No commissions on offer right now — Luna and the neighbours send new ones as you explore.</p>}

      <h3 className="ory-mission-season">Communities</h3>
      {!showCommunityForm && (
        <div className="ory-row">
          <button type="button" className="ory-btn ory-btn--primary" disabled={busy} onClick={() => setShowCommunityForm(true)}>
            Create community
          </button>
        </div>
      )}
      {showCommunityForm && (
        <div>
          <label className="ory-settings-row"><span>Community name</span>
            <input value={newCommunityName} onChange={event => setCommunityName(event.target.value)} maxLength={60} />
          </label>
          <label className="ory-settings-row"><span>Community description</span>
            <input value={newCommunityDesc} onChange={event => setCommunityDesc(event.target.value)} maxLength={500} />
          </label>
          <label className="ory-settings-row"><span>Community category</span>
            <select value={newCommunityCategory} onChange={event => setCommunityCategory(event.target.value)}>
              {['fashion', 'architecture', 'art', 'photography', 'jewellery', 'gardening', 'sports', 'reading', 'neighbourhood', 'business', 'lifestyle'].map(cat => (
                <option key={cat} value={cat}>{cat}</option>
              ))}
            </select>
          </label>
          <div className="ory-row">
            <button
              type="button" aria-label="Create the community" className="ory-btn ory-btn--primary" disabled={busy || newCommunityName.trim().length < 3}
              onClick={() => void run(async () => {
                const created = await gw.social.createCommunity({ name: newCommunityName.trim(), description: newCommunityDesc.trim(), category: newCommunityCategory })
                const id = String(created.community_id ?? '')
                if (id) openCommunity(id)
                gw.social.listCommunities().then(setCommunities).catch(() => undefined)
                setShowCommunityForm(false)
              }, 'Community created.')}
            >
              Create
            </button>
          </div>
        </div>
      )}
      {communities.length ? communities.map(community => (
        <div key={communityId(community)} className="ory-codex-item">
          <div>
            <strong>{communityName(community)}</strong>
            {community.description ? <p>{String(community.description)}</p> : null}
          </div>
          <div className="ory-row">
            <button type="button" className="ory-btn ory-btn--ghost" disabled={busy || !communityId(community)}
              onClick={() => void run(() => gw.social.joinCommunity(communityId(community)), `Joined ${communityName(community)}.`)}>
              Join
            </button>
            <button type="button" className="ory-btn ory-btn--ghost" disabled={busy || !communityId(community)}
              onClick={() => openCommunity(communityId(community))}>
              View
            </button>
          </div>
        </div>
      )) : <p className="ory-note">No communities listed right now — create the first one above.</p>}

      {selectedCommunityId && communityDetail && (
        <section aria-label="Community detail" className="ory-event-card">
          <h4>{communityDetail.name}</h4>
          {communityDetail.description ? <p>{communityDetail.description}</p> : null}
          <p className="ory-note">
            {communityDetail.category ?? ''}{communityDetail.my_role ? ` · your role: ${communityDetail.my_role}` : ''}
          </p>
          {communityProgress && (
            <p className="ory-note">
              Level {communityProgress.level} · {communityProgress.tier} · {communityProgress.xp} XP
              {communityProgress.next_level_xp === null ? ' · top level' : ` · next at ${communityProgress.next_level_xp} XP`}
              {' · '}{communityProgress.member_count} members · {communityProgress.post_count} posts · {communityProgress.event_count} events
            </p>
          )}
          <label className="ory-settings-row"><span>Community post body</span>
            <textarea value={communityPostBody} onChange={event => setCommunityPostBody(event.target.value)} rows={3} />
          </label>
          <div className="ory-row">
            <button
              type="button" className="ory-btn ory-btn--primary" disabled={busy || !communityPostBody.trim()}
              onClick={() => void run(
                () => gw.social.createCommunityPost(selectedCommunityId, communityPostBody.trim())
                  .then(() => { setCommunityPostBody(''); gw.social.listCommunityPosts(selectedCommunityId).then(setCommunityPosts).catch(() => undefined) }),
                'Posted to the wall.',
              )}
            >
              Post to wall
            </button>
            <button type="button" className="ory-btn ory-btn--ghost" disabled={busy} onClick={() => openCommunity(selectedCommunityId)}>
              Refresh community
            </button>
          </div>
          <div>
            {communityPosts.map(post => (
              <p key={String(post.post_id)}>{post.author_name ? `${post.author_name}: ` : ''}{post.body}</p>
            ))}
          </div>
          <h5>Events</h5>
          <label className="ory-settings-row"><span>Event title</span>
            <input value={eventTitle} onChange={event => setEventTitle(event.target.value)} maxLength={120} />
          </label>
          <label className="ory-settings-row"><span>Event kind</span>
            <select value={eventKind} onChange={event => setEventKind(event.target.value)}>
              {['celebration', 'festival', 'competition', 'challenge'].map(kind => <option key={kind} value={kind}>{kind}</option>)}
            </select>
          </label>
          <label className="ory-settings-row"><span>Starts</span>
            <input type="datetime-local" value={eventStart} onChange={event => setEventStart(event.target.value)} />
          </label>
          <label className="ory-settings-row"><span>Capacity (optional)</span>
            <input type="number" min={1} max={200} value={eventMax} onChange={event => setEventMax(event.target.value)} />
          </label>
          <div className="ory-row">
            <button
              type="button" className="ory-btn ory-btn--primary"
              disabled={busy || !eventTitle.trim() || !eventStart}
              onClick={() => void run(async () => {
                const capacity = eventMax.trim() ? Number(eventMax) : null
                await gw.social.createCommunityEvent(selectedCommunityId, {
                  title: eventTitle.trim(), kind: eventKind,
                  start_at: new Date(eventStart).toISOString(),
                  max_participants: capacity && Number.isFinite(capacity) ? capacity : null,
                })
                setEventTitle('')
                setEventStart('')
                setEventMax('')
                openCommunity(selectedCommunityId)
              }, 'Community event created.')}
            >
              Create event
            </button>
          </div>
          {communityEvents.length ? communityEvents.map(event => {
            const full = Boolean(event.max_participants) && event.current_participants >= Number(event.max_participants)
            const closed = event.status === 'cancelled' || event.status === 'completed'
            return (
              <div key={event.event_id} className="ory-codex-item">
                <div>
                  <strong>{event.title}</strong>
                  <p>{event.status} · {event.kind} · {event.current_participants}{event.max_participants ? `/${event.max_participants}` : ''} going · {event.start_at ? new Date(event.start_at).toLocaleString() : 'no start time'}</p>
                </div>
                <div className="ory-row">
                  {!event.joined ? (
                    <button
                      type="button" className="ory-btn ory-btn--ghost"
                      disabled={busy || closed || full}
                      onClick={() => void run(() => gw.social.joinCommunityEvent(selectedCommunityId, event.event_id).then(() => openCommunity(selectedCommunityId)), 'Joined the event.')}
                    >
                      {full ? 'Full' : 'Join'}
                    </button>
                  ) : (
                    <button
                      type="button" className="ory-btn ory-btn--ghost"
                      disabled={busy || closed}
                      onClick={() => void run(() => gw.social.leaveCommunityEvent(selectedCommunityId, event.event_id).then(() => openCommunity(selectedCommunityId)), 'Left the event.')}
                    >
                      Leave
                    </button>
                  )}
                  {(communityDetail.my_role === 'owner' || communityDetail.my_role === 'moderator') && !closed && (
                    <button
                      type="button" className="ory-btn ory-btn--ghost"
                      disabled={busy}
                      onClick={() => void run(() => gw.social.cancelCommunityEvent(selectedCommunityId, event.event_id).then(() => openCommunity(selectedCommunityId)), 'Event cancelled.')}
                    >
                      Cancel
                    </button>
                  )}
                </div>
              </div>
            )
          }) : <p className="ory-note">No events yet. Owners and moderators can start one.</p>}

          <h5>Shared projects</h5>
          {(communityDetail.my_role === 'owner' || communityDetail.my_role === 'moderator') && (
            <div className="ory-row">
              <input type="text" value={projectTitle} onChange={e => setProjectTitle(e.target.value)} placeholder="New shared project…" aria-label="Community project title" />
              <button
                type="button" className="ory-btn ory-btn--ghost" disabled={busy || projectTitle.trim().length < 2}
                onClick={() => void run(async () => {
                  await gw.social.createCommunityProject(selectedCommunityId, { title: projectTitle.trim(), goal_points: 100 })
                  setProjectTitle('')
                  openCommunity(selectedCommunityId)
                }, 'Community project started.')}
              >
                Start project
              </button>
            </div>
          )}
          {communityProjects.length > 0 ? communityProjects.map(proj => (
            <div key={proj.project_id} className="ory-row">
              <span><strong>{proj.title}</strong> · {proj.current_points}/{proj.goal_points} pts · {proj.status}</span>
              {proj.status === 'active' && (
                <button
                  type="button" className="ory-btn ory-btn--ghost" disabled={busy}
                  onClick={() => void run(() => gw.social.contributeCommunityProject(selectedCommunityId, proj.project_id, 25).then(() => openCommunity(selectedCommunityId)), 'Contributed +25 pts!')}
                >
                  Contribute +25
                </button>
              )}
            </div>
          )) : <p className="ory-note">No shared projects yet.</p>}

          <h5>Governance proposals</h5>
          <div className="ory-row">
            <input type="text" value={proposalTitle} onChange={e => setProposalTitle(e.target.value)} placeholder="Propose a rule or initiative…" aria-label="Community proposal title" />
            <button
              type="button" className="ory-btn ory-btn--ghost" disabled={busy || proposalTitle.trim().length < 2}
              onClick={() => void run(async () => {
                await gw.social.createCommunityProposal(selectedCommunityId, { title: proposalTitle.trim() })
                setProposalTitle('')
                openCommunity(selectedCommunityId)
              }, 'Proposal submitted for vote.')}
            >
              Propose
            </button>
          </div>
          {communityProposals.length > 0 ? communityProposals.map(prop => (
            <div key={prop.proposal_id} className="ory-row">
              <span><strong>{prop.title}</strong> · {prop.status} ({prop.yes_votes} yes / {prop.no_votes} no)</span>
              {prop.status === 'open' && (
                <>
                  <button
                    type="button" className="ory-btn ory-btn--ghost" disabled={busy}
                    onClick={() => void run(() => gw.social.voteCommunityProposal(selectedCommunityId, prop.proposal_id, 'yes').then(() => openCommunity(selectedCommunityId)), 'Voted Yes.')}
                  >
                    Yes{prop.my_vote === 'yes' ? ' ✓' : ''}
                  </button>
                  <button
                    type="button" className="ory-btn ory-btn--ghost" disabled={busy}
                    onClick={() => void run(() => gw.social.voteCommunityProposal(selectedCommunityId, prop.proposal_id, 'no').then(() => openCommunity(selectedCommunityId)), 'Voted No.')}
                  >
                    No{prop.my_vote === 'no' ? ' ✓' : ''}
                  </button>
                  {(communityDetail.my_role === 'owner' || communityDetail.my_role === 'moderator') && (
                    <button
                      type="button" className="ory-btn ory-btn--ghost" disabled={busy}
                      onClick={() => void run(() => gw.social.resolveCommunityProposal(selectedCommunityId, prop.proposal_id).then(() => openCommunity(selectedCommunityId)), 'Proposal resolved.')}
                    >
                      Close vote
                    </button>
                  )}
                </>
              )}
            </div>
          )) : <p className="ory-note">No governance proposals yet.</p>}

          <h5>Members</h5>
          {(communityDetail.members ?? []).map(member => (
            <div key={member.user_id} className="ory-row">
              <span>{member.name} · {member.role} · {member.status}</span>
              {(communityDetail.my_role === 'owner' || communityDetail.my_role === 'moderator') && !member.is_me && member.status === 'active' && (
                <button
                  type="button" className="ory-btn ory-btn--ghost" disabled={busy}
                  onClick={() => void run(
                    () => gw.social.decideCommunityMember(selectedCommunityId, member.user_id, 'ban').then(() => openCommunity(selectedCommunityId)),
                    'Member banned.',
                  )}
                >
                  Ban {member.name}
                </button>
              )}
            </div>
          ))}
        </section>
      )}

      <section aria-label="Saved spaces">
        <h3 className="ory-mission-season">Saved spaces</h3>
        <p className="ory-note">Snapshots of this home — furniture, inventory slots, room functions and weather. Restoring replaces the current layout with the snapshot.</p>
        <div className="ory-row">
          <label className="ory-settings-row"><span>Collection name</span>
            <input value={collectionName} onChange={event => setCollectionName(event.target.value)} maxLength={120} />
          </label>
          <button
            type="button" className="ory-btn ory-btn--primary" disabled={busy || !collectionName.trim()}
            onClick={() => void run(saveCurrentSpace, 'Space saved.')}
          >
            Save current space
          </button>
        </div>
        {collections.length ? (
          <ul>
            {collections.map(collection => (
              <li key={collection.collection_id} aria-label={`Saved space ${collection.name}`}>
                <span>{collection.name} · {collection.item_count} object{collection.item_count === 1 ? '' : 's'}</span>{' '}
                <button type="button" className="ory-btn ory-btn--ghost" disabled={busy}
                  onClick={() => setPendingCollection({ id: collection.collection_id, action: 'restore' })}>
                  Restore {collection.name}
                </button>{' '}
                <button type="button" className="ory-btn ory-btn--ghost" disabled={busy}
                  onClick={() => setPendingCollection({ id: collection.collection_id, action: 'delete' })}>
                  Delete {collection.name}
                </button>
              </li>
            ))}
          </ul>
        ) : (
          <p className="ory-note">No saved spaces yet — arrange the room, name it above, and save it here.</p>
        )}
        {pendingCollection && (
          <div role="group" aria-label="Confirm collection action" className="ory-event-card">
            <p>{pendingCollection.action === 'restore'
              ? 'Restore this snapshot? Your current furniture, inventory slots and room functions will be replaced.'
              : 'Delete this saved space permanently?'}</p>
            <div className="ory-row">
              <button
                type="button" className="ory-btn ory-btn--primary" disabled={busy}
                onClick={() => void run(async () => {
                  if (pendingCollection.action === 'restore') {
                    await gw.social.restoreCollection(pendingCollection.id)
                  } else {
                    await gw.social.deleteCollection(pendingCollection.id)
                  }
                  setPendingCollection(null)
                  loadCollections()
                }, pendingCollection.action === 'restore' ? 'Space restored.' : 'Space deleted.')}
              >
                {pendingCollection.action === 'restore' ? 'Confirm replace' : 'Confirm delete'}
              </button>
              <button type="button" className="ory-btn ory-btn--ghost" onClick={() => setPendingCollection(null)}>Cancel</button>
            </div>
          </div>
        )}
      </section>

      <p className="ory-note">
        Open “Co-edit live” on any creation you own or edit with: partners&rsquo; cursors,
        selections and object transforms stream in as you work, and saving merges
        with any newer shared version instead of overwriting it.
      </p>
    </div>
  )
}
