import { useEffect, useState } from 'react'
import {
  acceptFriendRequest, acceptHomeInvite, blockUser, createSwap, inviteHomeVisit,
  listFriendRequests, listFriends, listHomeInvites, listSuggestions, listSwaps,
  loadDiary, muteUser, personId, personName, reportUser, returnSwap, revokeHomeVisit, sendFriendRequest,
  adoptPet, carePet, listPets, updatePet, type PetRow,
  type ClosetSwap, type DiaryGarment, type FriendRequestRow, type HomeInviteRow, type PublicPerson,
} from '../net/socialApi'
import type { Look } from '../state/types'

/**
 * Real-friends + closet-swap section for the Friends drawer (Pack 9).
 * Friendships, blocks, mutes, reports and home visits use the existing
 * gateway social services; swaps come from game_social (copies only).
 * Safety defaults: home visits are friends-only unless the player changes
 * their policy in their profile; blocks remove friendship immediately
 * (gateway behaviour) and are listed for reversal in their profile.
 */

export function SocialPanel({ look, dayIndex, onWearLook, onVisit, visitingSessionId, onEndVisit }: {
  look: Look | null
  dayIndex: number
  onWearLook?: (look: Look) => void
  onVisit?: (hostId: string, sessionId: string, hostName: string) => void
  visitingSessionId?: string | null
  onEndVisit?: () => void
}) {
  const [friends, setFriends] = useState<PublicPerson[]>([])
  const [requests, setRequests] = useState<FriendRequestRow[]>([])
  const [suggestions, setSuggestions] = useState<PublicPerson[]>([])
  const [invites, setInvites] = useState<HomeInviteRow[]>([])
  const [swaps, setSwaps] = useState<ClosetSwap[]>([])
  const [error, setError] = useState('')
  const [note, setNote] = useState('')
  const [swapLabel, setSwapLabel] = useState('')
  const [busy, setBusy] = useState(false)

  const load = () => {
    listFriends().then(setFriends).catch(err => setError(err instanceof Error ? err.message : 'Friends could not be loaded.'))
    listFriendRequests().then(r => setRequests(r.incoming ?? [])).catch(() => undefined)
    listSuggestions().then(setSuggestions).catch(() => undefined)
    listHomeInvites().then(r => setInvites(r.incoming ?? [])).catch(() => undefined)
    listSwaps(dayIndex).then(setSwaps).catch(() => undefined)
  }
  useEffect(load, [dayIndex])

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

  const lend = () => {
    const friend = friends[0]
    if (!friend) { setNote('Add a friend first — swaps travel between friends only.'); return }
    if (!look) { setNote('Wear a look at the mirror first, then lend its copy.'); return }
    void run(
      () => createSwap(personId(friend), swapLabel || `${personName(friend)}'s borrowed look`, look.items, dayIndex),
      `Copy lent to ${personName(friend)} for today — your original stays in your wardrobe.`,
    )
  }

  return (
    <section className="ory-social">
      <h3 className="ory-mission-season">Friends on the Lane</h3>
      <p className="ory-note">Real friends, not NPCs. Home visits are friends-only by default; blocking removes the friendship straight away.</p>
      {error && <p className="ory-error" role="alert">{error}</p>}
      {note && <p className="ory-note" role="status">{note}</p>}

      {requests.length > 0 && (
        <>
          <h4>Friend requests</h4>
          {requests.map(request => (
            <div key={request.id} className="ory-friend-row">
              <strong>{request.user ? personName(request.user) : 'Resident'}</strong>
              {request.message && <small>{request.message}</small>}
              <button type="button" className="ory-btn ory-btn--ghost" disabled={busy}
                onClick={() => void run(() => acceptFriendRequest(request.id), 'Friend added. Welcome to the Lane.')}>
                Accept
              </button>
            </div>
          ))}
        </>
      )}

      {friends.map(friend => {
        const id = personId(friend)
        return (
          <div key={id} className="ory-friend-row">
            <strong>{personName(friend)}</strong>
            <span className="ory-row">
              <button type="button" className="ory-btn ory-btn--ghost" disabled={busy}
                onClick={() => void run(() => inviteHomeVisit(id), `Home invite sent to ${personName(friend)}.`)}>
                Invite home
              </button>
              <button type="button" className="ory-btn ory-btn--ghost" disabled={busy}
                onClick={() => void run(() => muteUser(id), `${personName(friend)} muted in chat.`)}>
                Mute
              </button>
              <button type="button" className="ory-btn ory-btn--ghost" disabled={busy}
                onClick={() => void run(() => reportUser(id, 'Reported from the game Friends drawer.'), 'Report sent for review — thank you.')}>
                Report
              </button>
              <button type="button" className="ory-btn ory-btn--ghost" disabled={busy}
                onClick={() => void run(() => blockUser(id), `${personName(friend)} blocked and unfriended.`)}>
                Block
              </button>
            </span>
          </div>
        )
      })}
      {!friends.length && !error && <p className="ory-note">No friends yet — suggestions below, or share your ORVYNE name with a friend.</p>}

      {suggestions.length > 0 && (
        <>
          <h4>People to meet</h4>
          {suggestions.map(person => (
            <div key={personId(person)} className="ory-friend-row">
              <strong>{personName(person)}</strong>
              <button type="button" className="ory-btn ory-btn--ghost" disabled={busy}
                onClick={() => void run(() => sendFriendRequest(personId(person)), `Request sent to ${personName(person)}.`)}>
                Say hello
              </button>
            </div>
          ))}
        </>
      )}

      {invites.length > 0 && (
        <>
          <h4>Visiting invitations</h4>
          {invites.map(invite => (
            <div key={invite.invite_id} className="ory-friend-row">
              <strong>{invite.host ? personName(invite.host) : 'A neighbour'}</strong>
              <small>invited you home</small>
              <button
                type="button" className="ory-btn ory-btn--primary" disabled={busy}
                onClick={() => {
                  void run(async () => {
                    const session = await acceptHomeInvite(invite.invite_id)
                    onVisit?.(session.host_user_id, session.session_id, invite.host ? personName(invite.host) : 'your friend')
                  }, 'Visit started — welcome in.')
                }}>
                Visit
              </button>
            </div>
          ))}
        </>
      )}

      {visitingSessionId && (
        <p className="ory-note" role="status">
          You are visiting.{' '}
          <button type="button" className="ory-btn ory-btn--ghost"
            onClick={() => void run(async () => { await revokeHomeVisit(visitingSessionId); onEndVisit?.() }, 'Visit ended — thanks for stopping by.')}
            disabled={busy}>
            End visit
          </button>
        </p>
      )}

      <h3 className="ory-mission-season">Closet swap</h3>
      <p className="ory-note">Lend a friend a <em>copy</em> of the look you are wearing today. Originals never move; copies expire at day's end.</p>
      <div className="ory-row">
        <input
          value={swapLabel} onChange={event => setSwapLabel(event.target.value)}
          placeholder="Label for the loan (optional)"
          aria-label="Swap label" maxLength={80}
        />
        <button type="button" className="ory-btn ory-btn--primary" disabled={busy || !friends.length} onClick={lend}>
          Lend copy to {friends[0] ? personName(friends[0]) : 'first friend'}
        </button>
      </div>
      {swaps.map(swap => (
        <div key={swap.swap_id} className="ory-friend-row">
          <strong>{swap.label || 'Borrowed look'}</strong>
          <small>
            {swap.direction === 'lent' ? `Lent to ${swap.other_name ?? 'friend'}` : `Borrowed from ${swap.other_name ?? 'friend'}`} · {swap.status}
          </small>
          <span className="ory-row">
            {swap.status === 'active' && swap.direction === 'borrowed' && (
              <button type="button" className="ory-btn ory-btn--ghost" disabled={busy}
                onClick={() => onWearLook?.({
                  id: `swap-${swap.swap_id}`, name: swap.label || 'Borrowed look',
                  note: 'Cosmetic copy — the original stays with its owner.',
                  items: swap.look.items,
                })}>
                Wear copy
              </button>
            )}
            {swap.status === 'active' && (
              <button type="button" className="ory-btn ory-btn--ghost" disabled={busy}
                onClick={() => void run(() => returnSwap(swap.swap_id, dayIndex), 'Swap returned.')}>
                Return
              </button>
            )}
          </span>
        </div>
      ))}
    </section>
  )
}

export function DiaryList() {
  const [garments, setGarments] = useState<DiaryGarment[]>([])
  const [captures, setCaptures] = useState(0)
  const [error, setError] = useState('')
  useEffect(() => {
    loadDiary()
      .then(data => { setGarments(data.garments); setCaptures(data.captures_total) })
      .catch(err => setError(err instanceof Error ? err.message : 'The garment diary could not be loaded.'))
  }, [])
  if (error) return <p className="ory-error" role="alert">{error}</p>
  if (!garments.length) {
    return <p className="ory-note">Your garment diary is empty — complete a mission look and pieces will start collecting their stories here.</p>
  }
  return (
    <div>
      <h3 className="ory-mission-season">Garment diary</h3>
      <p className="ory-note">Where your pieces have been worn, and who noticed. {captures} photo moment{captures === 1 ? '' : 's'} kept.</p>
      {garments.slice(0, 8).map(garment => (
        <div key={garment.key} className="ory-codex-item ory-codex-item--unlocked">
          <span className="ory-swatch-dot" style={{ background: garment.color || '#888' }} aria-hidden />
          <div>
            <strong>{garment.name}</strong>
            <p>
              Worn {garment.wears}× · last at {garment.last_location || 'the Lane'}
              {garment.noticed_by.length ? ` · noticed by ${garment.noticed_by.join(', ')}` : ' · not yet noticed'}
            </p>
          </div>
        </div>
      ))}
    </div>
  )
}

const PET_SPECIES_OPTIONS = [
  { id: 'dog', label: 'Dog' },
  { id: 'cat', label: 'Cat' },
  { id: 'bird', label: 'Bird' },
] as const
const PET_COATS = ['#c9a96e', '#8d99ae', '#7fbfa8', '#e2b8b0', '#6b5b7b', '#f1e6cf']
const PET_ACTIONS = ['feed', 'play', 'groom', 'walk', 'train', 'rest'] as const
const PET_ACCESSORIES = ['none', 'collar', 'bandana', 'hat'] as const

export function PetSection({ onSay, onPetChanged }: {
  onSay?: (line: string) => void
  onPetChanged?: (pet: PetRow | null) => void
}) {
  const [pets, setPets] = useState<PetRow[]>([])
  const [species, setSpecies] = useState<string>('dog')
  const [petName, setPetName] = useState('Biscuit')
  const [coat, setCoat] = useState(PET_COATS[0])
  const [error, setError] = useState('')
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState(false)

  const load = () => {
    listPets()
      .then(list => {
        setPets(list)
        onPetChanged?.(list[0] ?? null)
      })
      .catch(err => setError(err instanceof Error ? err.message : 'Pets could not be loaded.'))
  }
  useEffect(load, [])

  const act = async (action: () => Promise<unknown>, success: string) => {
    setBusy(true)
    setError('')
    try {
      await action()
      setNote(success)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'That did not work — your pet is unbothered.')
    } finally {
      setBusy(false)
      load()
    }
  }

  const pet = pets[0]
  return (
    <section className="ory-pets">
      <h3 className="ory-mission-season">Companion pet</h3>
      <p className="ory-note">Adopted pets follow you around the Lane and through venues. Care is play, never pressure — needs never punish, and there is no guilt, ever.</p>
      {error && <p className="ory-error" role="alert">{error}</p>}
      {note && <p className="ory-note" role="status">{note}</p>}
      {pet ? (
        <div className="ory-codex-item ory-codex-item--unlocked">
          <div>
            <strong>{pet.name}</strong> · {pet.species} · mood: {String(pet.mood ?? 'content')}
            {pet.needs && (
              <p>
                {Object.entries(pet.needs).map(([key, value]) => `${key} ${value}`).join(' · ')}
              </p>
            )}
            <div className="ory-row">
              {PET_ACTIONS.map(action => (
                <button
                  key={action} type="button" className="ory-btn ory-btn--ghost" disabled={busy || (pet.cooldowns?.[action] ?? 0) > 0}
                  onClick={() => void act(() => carePet(pet.pet_id, action), `${pet.name} loved that.`)}
                >
                  {action}{(pet.cooldowns?.[action] ?? 0) > 0 ? ` (${pet.cooldowns?.[action]}s)` : ''}
                </button>
              ))}
            </div>
            <label className="ory-settings-row">
              <span>Outfit</span>
              <select
                value={pet.accessory} aria-label="Pet accessory"
                onChange={event => void act(() => updatePet(pet.pet_id, { accessory: event.target.value }), `${pet.name} is dressed for the Lane.`)}
              >
                {PET_ACCESSORIES.map(a => <option key={a} value={a}>{a}</option>)}
              </select>
            </label>
          </div>
        </div>
      ) : (
        <div>
          <div className="ory-row">
            <label className="ory-settings-row">
              <span>Species</span>
              <select value={species} onChange={event => setSpecies(event.target.value)} aria-label="Pet species">
                {PET_SPECIES_OPTIONS.map(s => <option key={s.id} value={s.id}>{s.label}</option>)}
              </select>
            </label>
            <input value={petName} onChange={event => setPetName(event.target.value)} aria-label="Pet name" maxLength={24} />
          </div>
          <div className="ory-row">
            {PET_COATS.map(color => (
              <button
                key={color} type="button" className={`ory-paint-swatch${coat === color ? ' active' : ''}`}
                style={{ background: color }} aria-label={`Coat ${color}`} onClick={() => setCoat(color)}
              />
            ))}
          </div>
          <button
            type="button" className="ory-btn ory-btn--primary" disabled={busy || !petName.trim()}
            onClick={() => void act(async () => {
              const adopted = await adoptPet(species, petName.trim(), coat)
              onPetChanged?.(adopted)
              onSay?.(`Luna: “${adopted.name} joined the household. Everyone says hello.”`)
            }, `${petName} adopted — they will follow you everywhere now.`)}
          >
            Adopt {petName || 'a pet'}
          </button>
        </div>
      )}
    </section>
  )
}
