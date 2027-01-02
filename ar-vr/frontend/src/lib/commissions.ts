export type CommissionStatus = 'offered' | 'active' | 'ready' | 'claimed' | 'dismissed'

export interface CommissionStep {
  id: string
  label: string
  event: string
  venue_id?: string
  waypoint?: { x: number; z: number; label: string }
}

export interface Commission {
  commission_id: string
  giver_kind: 'luna' | 'npc'
  giver_id: string
  template_id: string
  title: string
  prompt: string
  requirements: Record<string, unknown>
  steps?: CommissionStep[]
  current_step?: number
  total_steps?: number
  waypoint?: { x: number; z: number; label: string } | null
  rewards: {
    pillar?: string
    xp?: number
    cosmetics?: string[]
    blueprints?: string[]
  }
  status: CommissionStatus
  mode: 'live_app' | 'offline_safe'
  created_at: string | null
  claimed_at: string | null
}

export interface CommissionsResponse {
  success: boolean
  downstream_ready: { wya: boolean; tryon: boolean; velaris: boolean }
  commissions: Commission[]
}

export function formatCommissionReward(rewards: Commission['rewards']): string {
  const parts: string[] = []
  if (rewards?.xp && rewards?.pillar) parts.push(`+${rewards.xp} ${rewards.pillar} XP`)
  if (rewards?.cosmetics?.length) parts.push(`Unlock ${rewards.cosmetics.join(', ')}`)
  if (rewards?.blueprints?.length) parts.push(`Blueprint ${rewards.blueprints.join(', ')}`)
  return parts.join(' · ') || 'Progression reward'
}
