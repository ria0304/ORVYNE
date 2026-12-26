/**
 * Gateway-backed implementation of the world runtime's service port.
 *
 * The runtime and the destination session never speak HTTP themselves; this
 * adapter is the single place where world contracts become gateway requests.
 * A failed request is a typed failure: it is surfaced, not silently invented.
 */

import { api } from '../lib/api'
import type { ProgressionIntent } from './activityBridge'
import type { InteractionRequest, InteractionResult, WorldServicePort } from './worldRuntime'

export interface JourneyStageView {
  id: string
  label: string
  hint: string
  completed: boolean
  completed_at: string | null
}

export interface JourneyView {
  stages: JourneyStageView[]
  done: number
  total: number
  percent: number
  next: JourneyStageView | null
}

export interface DestinationSessionView {
  destination_id: string
  phase: string
  last_phase: string
  entered_count: number
  entered_at: string | null
  updated_at: string | null
}

export interface WorldGateway extends WorldServicePort {
  loadJourney(): Promise<JourneyView>
  loadSessions(): Promise<{ sessions: DestinationSessionView[]; active: string | null }>
  loadActivityCompletions(destinationId?: string): Promise<WorldActivityCompletion[]>
  completeActivity(destinationId: string, activityId: string): Promise<{ activity: WorldActivityCompletion; newly_completed: boolean }>
  loadCommission(destinationId: string): Promise<DestinationCommission>
  startCommission(destinationId: string): Promise<DestinationCommission>
  answerCommission(destinationId: string, commissionId: string, roundIndex: number, choiceId: string): Promise<DestinationCommissionAnswer>
  loadParty(): Promise<PartyMe>
  createParty(name: string): Promise<PartyState>
  inviteToParty(partyId: string, userId: string): Promise<PartyInviteSummary>
  respondPartyInvite(inviteId: string, accept: boolean): Promise<{ invite_id: string; status: string; party: PartyState | null }>
  leaveParty(partyId: string): Promise<{ left: boolean; disbanded: boolean; party: PartyState | null }>
  kickPartyMember(partyId: string, userId: string): Promise<{ kicked: string; party: PartyState }>
  promotePartyMember(partyId: string, userId: string): Promise<{ party: PartyState }>
  disbandParty(partyId: string): Promise<{ disbanded: boolean; party: null }>
  proposePartyTravel(partyId: string, destinationId: string, destinationKind?: string): Promise<PartyState>
  setPartyTravelReady(partyId: string, ready: boolean, travelId?: string | null): Promise<PartyState>
  arrivePartyTravel(partyId: string, travelId: string): Promise<PartyTravelArrival>
  cancelPartyTravel(partyId: string): Promise<PartyState>
  setPartyPrivacy(partyId: string, privacy: string): Promise<PartyState>
  listPartyMessages(partyId: string): Promise<{party_id:string; messages:Array<{message_id:string;user_id:string;display_name:string;kind:string;body:string;created_at:string|null}>}>
  postPartyMessage(partyId: string, body: string): Promise<{message:any}>
  loadCommissionHistory(destinationId: string): Promise<{destination_id:string; history:any[]}>
  loadCommissionLeaderboard(destinationId: string): Promise<{destination_id:string; leaderboard:any[]}>
  loadCommissionStreak(): Promise<CommissionStreak>
  claimCommissionStreak(): Promise<CommissionStreakClaim>
  loadExplorerRoute(): Promise<ExplorerRoute>
  claimExplorerRoute(): Promise<ExplorerRouteClaim>
  loadWorldState(): Promise<WorldStateRestore>
  saveVenueNpcState(snapshot: Record<string, unknown>): Promise<void>
}

export interface WorldStateRestore {
  saved: boolean
  visited_rooms: string[]
  weather: string
  time_of_day: number
  season: string
  wind: number
  door_states: Record<string, boolean>
  window_states: Record<string, boolean>
  vehicle_state: Record<string, unknown> | null
  npc_destinations: Record<string, string>
  venue_npc_state: Record<string, unknown>
  visiting_host_id: string | null
}

export interface WorldActivityCompletion {
  destination_id: string
  activity_id: string
  shared_with?: number
  completed_at: string | null
}

export interface DestinationCommissionOption {
  id: string
  label: string
}

export interface DestinationCommissionRound {
  id: string
  title: string
  prompt: string
  brief: string
  options: DestinationCommissionOption[]
}

export interface DestinationCommission {
  commission_id: string
  destination_id: string
  day_index: number
  clock_anchored: boolean
  mechanic: string
  mechanic_label: string
  status: 'available' | 'active' | 'solved' | 'failed'
  focus: number
  focus_max: number
  round_index: number
  rounds_total: number
  solved_rounds: number
  current_round: DestinationCommissionRound | null
  xp_reward: number
  xp_awarded: number
  reward_credits: number
  reward_paid: boolean
  started: boolean
  completed_at: string | null
  destination_required: boolean
}

export interface DestinationCommissionAnswer {
  commission: DestinationCommission
  outcome: 'correct' | 'wrong' | 'solved' | 'failed'
  replayed: boolean
  focus_delta: number
  round_delta: number
}

export interface CommissionMilestone {
  streak: number
  bonus_credits: number
  reached: boolean
}

export interface CommissionStreak {
  user_id: string
  day_index: number
  clock_anchored: boolean
  current_streak: number
  best_streak: number
  solved_days: number
  solved_commissions: number
  milestones: CommissionMilestone[]
  next_milestone: CommissionMilestone | null
}

export interface CommissionStreakClaim extends CommissionStreak {
  awarded_bonuses: { streak: number; bonus_credits: number }[]
  already_claimed_bonuses: { streak: number; bonus_credits: number }[]
}

export interface ExplorerRoute {
  user_id: string
  day_index: number
  clock_anchored: boolean
  target: number
  visited: string[]
  visited_count: number
  completed: boolean
  bonus_credits: number
  reward_paid: boolean
}

export interface ExplorerRouteClaim extends ExplorerRoute {
  awarded: boolean
  replayed: boolean
}

export interface PartyMember {
  user_id: string
  display_name: string
  role: 'leader' | 'member'
  travel_ready: boolean
  arrived: boolean
  joined_at: string | null
}

export interface PartyState {
  party_id: string
  name: string
  status: 'active' | 'disbanded'
  leader_id: string
  max_members: number
  destination_id: string | null
  destination_kind: string
  travel_id: string | null
  travel_state: 'idle' | 'gathering' | 'ready' | 'arrived'
  created_at: string | null
  updated_at: string | null
  members: PartyMember[]
}

export interface PartyInviteSummary {
  invite_id: string
  party_id: string
  party_name: string
  inviter_id: string
  inviter_name?: string
  invitee_id?: string
  status?: string
  member_count?: number
  max_members?: number
  created_at: string | null
}

export interface PartyMe {
  party: PartyState | null
  invites: PartyInviteSummary[]
}

export interface PartyTravelArrival {
  arrived: boolean
  already: boolean
  party: PartyState
  world_session: DestinationSessionView | null
}

interface RawObjectResult {
  state?: unknown
  message?: unknown
  changed?: unknown
  action?: unknown
}

const isRecord = (value: unknown): value is Record<string, string | number | boolean | null> =>
  typeof value === 'object' && value !== null && !Array.isArray(value)

/**
 * Public world spaces share interactive-object state between visitors; a
 * home or a studio is private and always stays per-user.
 */
export function isSharedLocation(destinationId: string | null): boolean {
  if (!destinationId) return false
  if (destinationId === 'orvyne-home') return false
  return !destinationId.startsWith('home') && !destinationId.startsWith('studio')
}

export function createWorldGateway(): WorldGateway {
  return {
    async interact(request: InteractionRequest, destinationId: string | null): Promise<InteractionResult> {
      const raw = await api<RawObjectResult>('/api/world/objects/interact', {
        method: 'POST',
        body: JSON.stringify({
          object_key: request.objectKey,
          kind: request.kind,
          action: request.action,
          location_id: destinationId ?? 'home',
          payload: request.payload ?? {},
          shared: isSharedLocation(destinationId),
        }),
      })
      const state = isRecord(raw?.state) ? raw.state : {}
      // The gateway returns the authoritative object state; message/changed are
      // enriched locally so every consumer sees one shape.
      return {
        state,
        message: typeof raw?.message === 'string' ? raw.message : `${request.kind}: ${request.action}`,
        changed: typeof raw?.changed === 'boolean' ? raw.changed : request.action !== 'inspect',
      }
    },

    async enterDestination(destinationId: string, destinationKind: string, category?: string): Promise<void> {
      await api('/api/world/sessions/enter', {
        method: 'POST',
        body: JSON.stringify({
          destination_id: destinationId,
          destination_kind: destinationKind,
          category: category ?? 'recreational',
        }),
      })
    },

    async exitDestination(destinationId: string): Promise<void> {
      await api('/api/world/sessions/exit', {
        method: 'POST',
        body: JSON.stringify({ destination_id: destinationId }),
      })
    },

    async sendProgression(intent: ProgressionIntent): Promise<void> {
      await api('/api/world/journey/advance', {
        method: 'POST',
        body: JSON.stringify({
          event_kind: intent.eventKind,
          source_event: intent.dedupeKey,
          destination_id: intent.destinationId ?? '',
          destination_kind: intent.destinationKind ?? '',
        }),
      })
    },

    loadJourney(): Promise<JourneyView> {
      return api<JourneyView>('/api/world/journey')
    },

    loadSessions(): Promise<{ sessions: DestinationSessionView[]; active: string | null }> {
      return api<{ sessions: DestinationSessionView[]; active: string | null }>('/api/world/sessions')
    },

    loadActivityCompletions(destinationId?: string): Promise<WorldActivityCompletion[]> {
      const query = destinationId ? `?destination_id=${encodeURIComponent(destinationId)}` : ''
      return api<{ activities: WorldActivityCompletion[] }>(`/api/world/activities${query}`)
        .then(result => result.activities)
    },

    completeActivity(destinationId: string, activityId: string): Promise<{ activity: WorldActivityCompletion; newly_completed: boolean }> {
      return api<{ activity: WorldActivityCompletion; newly_completed: boolean }>('/api/world/activities/complete', {
        method: 'POST',
        body: JSON.stringify({ destination_id: destinationId, activity_id: activityId }),
      })
    },

    loadCommission(destinationId: string): Promise<DestinationCommission> {
      return api<DestinationCommission>(`/api/world/destinations/${encodeURIComponent(destinationId)}/commission`)
    },

    startCommission(destinationId: string): Promise<DestinationCommission> {
      return api<DestinationCommission>(
        `/api/world/destinations/${encodeURIComponent(destinationId)}/commission/start`,
        { method: 'POST' },
      )
    },

    answerCommission(destinationId: string, commissionId: string, roundIndex: number, choiceId: string): Promise<DestinationCommissionAnswer> {
      return api<DestinationCommissionAnswer>(
        `/api/world/destinations/${encodeURIComponent(destinationId)}/commission/answer`,
        {
          method: 'POST',
          body: JSON.stringify({ commission_id: commissionId, round_index: roundIndex, choice_id: choiceId }),
        },
      )
    },

    loadParty(): Promise<PartyMe> {
      return api<PartyMe>('/api/parties/me')
    },

    async createParty(name: string): Promise<PartyState> {
      const result = await api<{ party: PartyState }>('/api/parties', {
        method: 'POST',
        body: JSON.stringify({ name }),
      })
      return result.party
    },

    async inviteToParty(partyId: string, userId: string): Promise<PartyInviteSummary> {
      const result = await api<{ invite: PartyInviteSummary }>(
        `/api/parties/${encodeURIComponent(partyId)}/invite`,
        { method: 'POST', body: JSON.stringify({ user_id: userId }) },
      )
      return result.invite
    },

    respondPartyInvite(inviteId: string, accept: boolean): Promise<{ invite_id: string; status: string; party: PartyState | null }> {
      return api(`/api/parties/invites/${encodeURIComponent(inviteId)}/respond`, {
        method: 'POST',
        body: JSON.stringify({ accept }),
      })
    },

    leaveParty(partyId: string): Promise<{ left: boolean; disbanded: boolean; party: PartyState | null }> {
      return api(`/api/parties/${encodeURIComponent(partyId)}/leave`, { method: 'POST' })
    },

    kickPartyMember(partyId: string, userId: string): Promise<{ kicked: string; party: PartyState }> {
      return api(`/api/parties/${encodeURIComponent(partyId)}/kick`, {
        method: 'POST',
        body: JSON.stringify({ user_id: userId }),
      })
    },

    promotePartyMember(partyId: string, userId: string): Promise<{ party: PartyState }> {
      return api(`/api/parties/${encodeURIComponent(partyId)}/promote`, {
        method: 'POST',
        body: JSON.stringify({ user_id: userId }),
      })
    },

    disbandParty(partyId: string): Promise<{ disbanded: boolean; party: null }> {
      return api(`/api/parties/${encodeURIComponent(partyId)}`, { method: 'DELETE' })
    },

    async proposePartyTravel(partyId: string, destinationId: string, destinationKind = 'interior'): Promise<PartyState> {
      const result = await api<{ party: PartyState }>(
        `/api/parties/${encodeURIComponent(partyId)}/travel`,
        { method: 'POST', body: JSON.stringify({ destination_id: destinationId, destination_kind: destinationKind }) },
      )
      return result.party
    },

    async setPartyTravelReady(partyId: string, ready: boolean, travelId?: string | null): Promise<PartyState> {
      const result = await api<{ party: PartyState }>(
        `/api/parties/${encodeURIComponent(partyId)}/travel/ready`,
        { method: 'POST', body: JSON.stringify({ ready, travel_id: travelId ?? null }) },
      )
      return result.party
    },

    arrivePartyTravel(partyId: string, travelId: string): Promise<PartyTravelArrival> {
      return api(`/api/parties/${encodeURIComponent(partyId)}/travel/arrive`, {
        method: 'POST',
        body: JSON.stringify({ travel_id: travelId }),
      })
    },

    async cancelPartyTravel(partyId: string): Promise<PartyState> {
      const result = await api<{ party: PartyState }>(
        `/api/parties/${encodeURIComponent(partyId)}/travel/cancel`,
        { method: 'POST' },
      )
      return result.party
    },

    async setPartyPrivacy(partyId: string, privacy: string): Promise<PartyState> {
      const result = await api<{ party: PartyState }>(
        `/api/parties/${encodeURIComponent(partyId)}/privacy`,
        { method: 'POST', body: JSON.stringify({ privacy }) },
      )
      return result.party
    },

    listPartyMessages(partyId: string) {
      return api<{ party_id: string; messages: Array<{ message_id: string; user_id: string; display_name: string; kind: string; body: string; created_at: string | null }> }>(
        `/api/parties/${encodeURIComponent(partyId)}/messages`,
      )
    },

    postPartyMessage(partyId: string, body: string) {
      return api<{ message: Record<string, unknown> }>(
        `/api/parties/${encodeURIComponent(partyId)}/messages`,
        { method: 'POST', body: JSON.stringify({ body }) },
      )
    },

    loadCommissionHistory(destinationId: string) {
      return api<{ destination_id: string; history: Record<string, unknown>[] }>(
        `/api/world/destinations/${encodeURIComponent(destinationId)}/commission/history`,
      )
    },

    loadCommissionLeaderboard(destinationId: string) {
      return api<{ destination_id: string; leaderboard: Record<string, unknown>[] }>(
        `/api/world/destinations/${encodeURIComponent(destinationId)}/commission/leaderboard`,
      )
    },

    loadCommissionStreak() {
      return api<CommissionStreak>('/api/world/commissions/streak')
    },

    claimCommissionStreak() {
      return api<CommissionStreakClaim>('/api/world/commissions/streak/claim', { method: 'POST' })
    },

    loadExplorerRoute() {
      return api<ExplorerRoute>('/api/world/explorer-route')
    },

    claimExplorerRoute() {
      return api<ExplorerRouteClaim>('/api/world/explorer-route/claim', { method: 'POST' })
    },

    loadWorldState(): Promise<WorldStateRestore> {
      return api<WorldStateRestore>('/api/world/state')
    },

    async saveVenueNpcState(snapshot: Record<string, unknown>): Promise<void> {
      await api('/api/world/state', {
        method: 'PUT',
        body: JSON.stringify({ venue_npc_state: snapshot }),
      })
    },
  }
}
