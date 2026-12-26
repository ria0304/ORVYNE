import { useEffect, useMemo, useState } from 'react'
import { useAuth } from '../../lib/auth'
import { createWorldGateway, type PartyInviteSummary, type PartyState } from '../../world/worldGateway'
import { listFriends, personId, personName, type PublicPerson } from '../net/socialApi'
import { DESTINATION_SITES } from '../world/destinations'
import { laneDestinationRegistry } from '../world/worldRuntimeBridge'

const gateway = createWorldGateway()
const destinationRegistry = laneDestinationRegistry()

function errorText(error: unknown, fallback: string): string {
  return error instanceof Error && error.message ? error.message : fallback
}

/** Persistent travel party: invites, roster roles, coordinated trips and arrival. */
export function PartyCard({ onDestinationTravel }: { onDestinationTravel?: (destinationId: string) => void }) {
  const { user } = useAuth()
  const [party, setParty] = useState<PartyState | null>(null)
  const [invites, setInvites] = useState<PartyInviteSummary[]>([])
  const [friends, setFriends] = useState<PublicPerson[]>([])
  const [name, setName] = useState('')
  const [inviteTarget, setInviteTarget] = useState('')
  const [destinationId, setDestinationId] = useState(DESTINATION_SITES[0]?.destinationId ?? 'orvyne-museum')
  const [loaded, setLoaded] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [feedback, setFeedback] = useState('')

  useEffect(() => {
    let active = true
    const refresh = () => {
      gateway.loadParty()
        .then(next => {
          if (!active) return
          setParty(next.party)
          setInvites(next.invites)
          setLoaded(true)
        })
        .catch(() => { if (active) setError('Party services are unavailable right now.') })
    }
    refresh()
    listFriends()
      .then(rows => { if (active) setFriends(rows) })
      .catch(() => { if (active) setFriends([]) })
    const timer = window.setInterval(refresh, 4000)
    return () => {
      active = false
      window.clearInterval(timer)
    }
  }, [])

  const me = party?.members.find(member => member.user_id === user?.id) ?? null
  const isLeader = Boolean(party && user?.id && party.leader_id === user.id)
  const memberIds = useMemo(() => new Set((party?.members ?? []).map(member => member.user_id)), [party])
  const eligibleFriends = useMemo(
    () => friends.filter(friend => {
      const id = personId(friend)
      return id && !memberIds.has(id)
    }),
    [friends, memberIds],
  )

  const updateParty = (next: PartyState | null) => setParty(next)

  const run = async (action: () => Promise<void>, fallback: string) => {
    setBusy(true)
    setError('')
    try {
      await action()
    } catch (err) {
      setError(errorText(err, fallback))
    } finally {
      setBusy(false)
    }
  }

  const create = () => run(async () => {
    const next = await gateway.createParty(name.trim())
    updateParty(next)
    setFeedback('Party created. Invite a friend and choose where to go together.')
    setName('')
  }, 'The party could not be created.')

  const respond = (invite: PartyInviteSummary, accept: boolean) => run(async () => {
    const result = await gateway.respondPartyInvite(invite.invite_id, accept)
    setInvites(current => current.filter(item => item.invite_id !== invite.invite_id))
    if (accept && result.party) updateParty(result.party)
    setFeedback(accept ? `You joined ${invite.party_name}.` : 'Invitation declined.')
  }, 'That invitation could not be answered.')

  const invite = () => {
    if (!party || !inviteTarget.trim()) return
    void run(async () => {
      const sent = await gateway.inviteToParty(party.party_id, inviteTarget.trim())
      setFeedback(`Invitation sent to ${sent.invitee_id}.`)
      setInviteTarget('')
    }, 'The invitation could not be sent.')
  }

  const leave = () => {
    if (!party) return
    void run(async () => {
      await gateway.leaveParty(party.party_id)
      updateParty(null)
      setFeedback('You left the party.')
    }, 'You could not leave the party.')
  }

  const disband = () => {
    if (!party) return
    void run(async () => {
      await gateway.disbandParty(party.party_id)
      updateParty(null)
      setFeedback('The party was disbanded.')
    }, 'The party could not be disbanded.')
  }

  const kick = (userId: string) => {
    if (!party) return
    void run(async () => {
      const result = await gateway.kickPartyMember(party.party_id, userId)
      updateParty(result.party)
    }, 'That member could not be removed.')
  }

  const promote = (userId: string) => {
    if (!party) return
    void run(async () => {
      const result = await gateway.promotePartyMember(party.party_id, userId)
      updateParty(result.party)
    }, 'Leadership could not be transferred.')
  }

  const propose = () => {
    if (!party) return
    void run(async () => {
      const destinationKind = destinationRegistry.get(destinationId)?.kind ?? 'interior'
      const next = await gateway.proposePartyTravel(party.party_id, destinationId, destinationKind)
      updateParty(next)
      setFeedback('Destination proposed. Everyone needs to ready up before the trip can begin.')
    }, 'The trip could not be proposed.')
  }

  const setReady = (ready: boolean) => {
    if (!party) return
    void run(async () => {
      const next = await gateway.setPartyTravelReady(party.party_id, ready, party.travel_id)
      updateParty(next)
      setFeedback(ready ? 'You are ready for the trip.' : 'You are no longer ready.')
    }, 'Your readiness could not be updated.')
  }

  const arrive = () => {
    if (!party?.travel_id || !party.destination_id) return
    void run(async () => {
      const result = await gateway.arrivePartyTravel(party.party_id, party.travel_id as string)
      updateParty(result.party)
      setFeedback(result.already ? 'You already arrived for this trip.' : 'You arrived with your party.')
      onDestinationTravel?.(result.party.destination_id ?? party.destination_id as string)
    }, 'You could not join the coordinated trip.')
  }

  const cancelTrip = () => {
    if (!party) return
    void run(async () => {
      const next = await gateway.cancelPartyTravel(party.party_id)
      updateParty(next)
      setFeedback('The travel plan was cancelled.')
    }, 'The travel plan could not be cancelled.')
  }

  if (!loaded && !error) return <p className="ory-note">Checking your travel party…</p>

  const destinationName = party?.destination_id
    ? DESTINATION_SITES.find(site => site.destinationId === party.destination_id)?.name ?? party.destination_id
    : ''

  return (
    <section className="ory-commission" aria-label="Travel party" data-testid="party-card">
      <p className="ory-eyebrow">Travel party</p>

      {invites.length > 0 && (
        <div className="ory-party-section">
          <strong>Invitations</strong>
          {invites.map(invite => (
            <div key={invite.invite_id} className="ory-row">
              <span><strong>{invite.inviter_name ?? invite.inviter_id}</strong> invited you to <strong>{invite.party_name || 'a party'}</strong></span>
              <button type="button" className="ory-btn ory-btn--primary" disabled={busy} onClick={() => void respond(invite, true)}>
                Accept
              </button>
              <button type="button" className="ory-btn ory-btn--ghost" disabled={busy} onClick={() => void respond(invite, false)}>
                Decline
              </button>
            </div>
          ))}
        </div>
      )}

      {!party ? (
        <div className="ory-party-section">
          <p className="ory-note">Start a small group and travel to a destination together. Each member readies up, then joins the trip.</p>
          <div className="ory-row">
            <input
              value={name}
              maxLength={60}
              placeholder="Party name"
              aria-label="Party name"
              onChange={event => setName(event.target.value)}
            />
            <button type="button" className="ory-btn ory-btn--primary" disabled={busy} onClick={() => void create()}>
              Create party
            </button>
          </div>
        </div>
      ) : (
        <>
          <div className="ory-party-section">
            <div className="ory-row">
              <strong>{party.name || 'Travel party'}</strong>
              <span className="ory-note">{party.members.length}/{party.max_members} members</span>
              {isLeader ? (
                <button type="button" className="ory-btn ory-btn--ghost" disabled={busy} onClick={() => void disband()}>
                  Disband
                </button>
              ) : (
                <button type="button" className="ory-btn ory-btn--ghost" disabled={busy} onClick={() => void leave()}>
                  Leave
                </button>
              )}
            </div>

            <div className="ory-party-roster">
              {party.members.map(member => (
                <div key={member.user_id} className="ory-row">
                  <span>
                    <strong>{member.display_name}</strong>{' '}
                    {member.role === 'leader' && <small className="ory-note">· Leader</small>}
                    {member.travel_ready && !member.arrived && <small className="ory-note"> · Ready</small>}
                    {member.arrived && <small className="ory-note"> · Arrived</small>}
                  </span>
                  {isLeader && member.user_id !== party.leader_id && (
                    <>
                      <button type="button" className="ory-btn ory-btn--ghost" disabled={busy} onClick={() => void promote(member.user_id)}>
                        Make leader
                      </button>
                      <button type="button" className="ory-btn ory-btn--ghost" disabled={busy} onClick={() => void kick(member.user_id)}>
                        Remove
                      </button>
                    </>
                  )}
                </div>
              ))}
            </div>
          </div>

          <div className="ory-party-section">
            <strong>Invite a friend</strong>
            {eligibleFriends.length > 0 ? (
              <select
                aria-label="Friend to invite"
                value={inviteTarget}
                onChange={event => setInviteTarget(event.target.value)}
              >
                <option value="">Choose a friend…</option>
                {eligibleFriends.map(friend => (
                  <option key={personId(friend)} value={personId(friend)}>{personName(friend)}</option>
                ))}
              </select>
            ) : (
              <input
                aria-label="Friend user ID to invite"
                value={inviteTarget}
                placeholder="Friend's user ID"
                onChange={event => setInviteTarget(event.target.value)}
              />
            )}
            <button type="button" className="ory-btn ory-btn--ghost" disabled={busy || !inviteTarget.trim()} onClick={invite}>
              Send invitation
            </button>
          </div>

          <div className="ory-party-section">
            <strong>Coordinated travel</strong>
            {!party.destination_id ? (
              isLeader ? (
                <div className="ory-row">
                  <select
                    aria-label="Party destination"
                    value={destinationId}
                    onChange={event => setDestinationId(event.target.value)}
                  >
                    {DESTINATION_SITES.map(site => (
                      <option key={site.destinationId} value={site.destinationId}>{site.name}</option>
                    ))}
                  </select>
                  <button type="button" className="ory-btn ory-btn--primary" disabled={busy} onClick={() => void propose()}>
                    Propose trip
                  </button>
                </div>
              ) : (
                <p className="ory-note">Waiting for the party leader to propose a destination.</p>
              )
            ) : (
              <>
                <p><strong>{destinationName}</strong> · {party.travel_state === 'arrived' ? 'Everyone arrived' : party.travel_state === 'ready' ? 'Everyone ready — join the trip' : 'Waiting for everyone to ready up'}</p>
                <div className="ory-row">
                  {me?.arrived ? (
                    <span className="ory-note">You have arrived at {destinationName}.</span>
                  ) : me?.travel_ready && party.travel_state === 'ready' ? (
                    <button type="button" className="ory-btn ory-btn--primary" disabled={busy} onClick={() => void arrive()}>
                      Join trip
                    </button>
                  ) : me?.travel_ready ? (
                    <button type="button" className="ory-btn ory-btn--ghost" disabled={busy} onClick={() => void setReady(false)}>
                      Not ready
                    </button>
                  ) : (
                    <button type="button" className="ory-btn ory-btn--primary" disabled={busy} onClick={() => void setReady(true)}>
                      I&apos;m ready
                    </button>
                  )}
                  {isLeader && party.travel_state !== 'arrived' && (
                    <button type="button" className="ory-btn ory-btn--ghost" disabled={busy} onClick={() => void cancelTrip()}>
                      Cancel trip
                    </button>
                  )}
                </div>
              </>
            )}
          </div>
        </>
      )}

      {feedback && <p className="ory-note" role="status">{feedback}</p>}
      {error && <p className="ory-note" role="alert">{error}</p>}
    </section>
  )
}
