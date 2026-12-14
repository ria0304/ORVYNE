import { useEffect, useState } from 'react'
import {
  acceptCommission, claimCommission, dismissCommission, joinCommunity,
  listCareers, listCommissions, listCommunities,
  type CareerRow, type CommissionRow, type CommunityRow,
} from '../net/socialApi'
import {
  CREATION_KINDS, MARKETPLACE_CATEGORY_OPTIONS, createCreation, creationSceneToFurniture,
  getCreation, listCreations, listOwned, publishCreation, purchaseListing, searchListings,
  type CreationRow, type ListingRow, type OwnedRow,
} from '../net/creatorApi'
import type { HomeFurnitureItem } from '../state/types'

/**
 * Creator hub for the Studio drawer (Pack 9 → Priority 6): career profiles
 * earned from real activity, Luna/NPC commissions, communities — and now
 * the actual creation loop inside the game: create a Studio creation,
 * publish it to the marketplace (pending moderation, honestly labelled),
 * discover and buy other residents' work with ORV, then place what you
 * own into your game home (ownership is server-recorded; imports merge
 * into the live home build). The co-op 3D gizmo editor with live cursors
 * still lives in the Studio web workspace; everything else lands here.
 */

const communityId = (row: CommunityRow) => String(row.community_id ?? row.id ?? '')
const communityName = (row: CommunityRow) => String(row.name ?? row.title ?? 'Community')

export function CreatorPanel({ onSay, onImportToHome, importDisabled }: {
  onSay?: (line: string) => void
  /** Merge creation furniture into the player's own home; resolves the
   * number of pieces actually placed. */
  onImportToHome?: (items: HomeFurnitureItem[], title: string) => Promise<number>
  /** True while visiting someone else's home. */
  importDisabled?: boolean
}) {
  const [careers, setCareers] = useState<CareerRow[]>([])
  const [commissions, setCommissions] = useState<CommissionRow[]>([])
  const [communities, setCommunities] = useState<CommunityRow[]>([])
  const [creations, setCreations] = useState<CreationRow[]>([])
  const [listings, setListings] = useState<ListingRow[]>([])
  const [owned, setOwned] = useState<OwnedRow[]>([])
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

  const load = () => {
    listCareers().then(setCareers).catch(() => setCareers([]))
    listCommissions().then(setCommissions)
      .catch(err => setError(err instanceof Error ? err.message : 'Commissions could not be loaded.'))
    listCommunities().then(setCommunities).catch(() => setCommunities([]))
    listCreations(true).then(setCreations).catch(() => setCreations([]))
    searchListings().then(setListings).catch(() => setListings([]))
    listOwned().then(setOwned).catch(() => setOwned([]))
  }
  useEffect(load, [])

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
      const result = await claimCommission(commission.commission_id, requestId) as Record<string, unknown>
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
      await createCreation({ kind: newKind, title: newTitle.trim() })
      setNewTitle('')
    }, `“${newTitle.trim()}” created in the Studio — publish it below when you’re ready.`)
  }

  const publishMine = (creation: CreationRow) => {
    const draft = draftFor(creation.creation_id)
    const price = Math.max(1, Math.round(draft.price) || 1)
    void run(
      () => publishCreation({ creationId: creation.creation_id, category: draft.category, priceCredits: price }),
      `“${creation.title}” sent for moderation at ${price} ORV. It appears in the marketplace once approved — no faking the queue.`,
    )
  }

  const buyListing = (listing: ListingRow) => {
    void run(
      () => purchaseListing(listing.listing_id),
      `Bought “${listing.title}” — it is in “I own these” below, ready to place in your home.`,
    )
  }

  const refreshMarket = () => {
    setBusy(true)
    searchListings(query, marketCategory || undefined)
      .then(setListings)
      .catch(err => setError(err instanceof Error ? err.message : 'The marketplace could not be searched.'))
      .finally(() => setBusy(false))
  }

  const placeInHome = (creationId: string, fallbackTitle: string) => {
    if (!onImportToHome) return
    void run(async () => {
      const detail = await getCreation(creationId)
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
            <p>{creation.kind} · {creation.visibility ?? 'private'}{creation.role ? ` · ${creation.role}` : ''}</p>
            <div className="ory-row">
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
                    Publish
                  </button>
                </>
              )}
              {onImportToHome && (
                <button type="button" className="ory-btn ory-btn--primary" disabled={busy || importDisabled}
                  onClick={() => placeInHome(creation.creation_id, creation.title)}>
                  Place in my home
                </button>
              )}
            </div>
          </div>
        </div>
      )) : <p className="ory-note">No creations yet — name one above and it will live here, publishable and placeable.</p>}
      {importDisabled && <p className="ory-note">You are visiting — creations place into your own home, so end the visit first.</p>}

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
          </div>
        </div>
      )) : <p className="ory-note">No active listings match — approved creations from residents will appear here.</p>}

      {owned.length > 0 && (
        <>
          <h3 className="ory-mission-season">I own these</h3>
          {owned.slice(0, 8).map(row => {
            const title = creations.find(creation => creation.creation_id === row.creation_id)?.title
              ?? listings.find(listing => listing.creation_id === row.creation_id)?.title
            return (
            <div key={row.purchase_id} className="ory-friend-row">
              <strong>{title ?? row.creation_id}</strong>
              <small>bought for {row.price_credits} ORV{title ? ` · ${row.creation_id}` : ''}</small>
              {onImportToHome && (
                <button type="button" className="ory-btn ory-btn--ghost" disabled={busy || importDisabled}
                  onClick={() => placeInHome(row.creation_id, title ?? 'Purchased creation')}>
                  Place in my home
                </button>
              )}
            </div>
            )
          })}
        </>
      )}

      <h3 className="ory-mission-season">Careers</h3>
      {careers.length ? careers.map(career => (
        <div key={career.career_key} className="ory-codex-item ory-codex-item--unlocked">
          <div>
            <strong>{career.title}</strong>
            <p>{career.description}</p>
            <small>Level {career.level} · {career.xp} XP · {career.projects_completed} project{career.projects_completed === 1 ? '' : 's'} · {career.credits_earned} ORV earned</small>
          </div>
        </div>
      )) : <p className="ory-note">Career profiles could not be loaded right now — styling a look still earns Stylist XP on missions.</p>}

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
                onClick={() => void run(() => acceptCommission(commission.commission_id), 'Commission accepted — steps are in the commission card.')}>
                Accept
              </button>
            )}
            {commission.status === 'offered' && (
              <button type="button" className="ory-btn ory-btn--ghost" disabled={busy}
                onClick={() => void run(() => dismissCommission(commission.commission_id), 'Commission dismissed — no penalty, ever.')}>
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
      {communities.length ? communities.map(community => (
        <div key={communityId(community)} className="ory-codex-item">
          <div>
            <strong>{communityName(community)}</strong>
            {community.description ? <p>{String(community.description)}</p> : null}
          </div>
          <button type="button" className="ory-btn ory-btn--ghost" disabled={busy || !communityId(community)}
            onClick={() => void run(() => joinCommunity(communityId(community)), `Joined ${communityName(community)} — its wall is in the Studio web app.`)}>
            Join
          </button>
        </div>
      )) : <p className="ory-note">No communities listed right now — the Studio web app hosts creation and walls.</p>}

      <p className="ory-note">
        The full gizmo editor with live collaborative cursors runs in the Studio web workspace;
        this drawer shares the same account — create, publish, buy and furnish here,
        then sculpt scenes together there.
      </p>
    </div>
  )
}
