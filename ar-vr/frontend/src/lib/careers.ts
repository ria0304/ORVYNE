import { api } from './api'

export interface CareerTemplate {
  key: string
  title: string
  kind: string
  label: string
  target: number
  rewardXp: number
  rewardCredits: number
  rewardReputation: number
}

export interface CareerProfile {
  careerKey: string
  title: string
  skill: string
  pillar: string
  description: string
  xp: number
  level: number
  reputation: number
  creditsEarned: number
  projectsCompleted: number
  templates: CareerTemplate[]
}

export interface CareerSkill {
  skill: string
  label: string
  xp: number
  level: number
  careers: string[]
}

export interface CareerProject {
  projectId: string
  careerKey: string
  templateKey: string
  title: string
  status: string
  requirements: Array<{ kind: string; target: number; label: string }>
  progress: Record<string, { current: number; target: number; met: boolean }>
  complete: boolean
  rewardXp: number
  rewardCredits: number
  rewardReputation: number
  createdAt: string | null
  claimedAt: string | null
}

export interface CareerOverview {
  careers: CareerProfile[]
  skills: CareerSkill[]
  projects: CareerProject[]
  maxActiveProjects: number
}

export interface ClaimResult {
  success: boolean
  replayed: boolean
  career: CareerProfile
}

const asRecord = (value: unknown): Record<string, unknown> =>
  value && typeof value === 'object' && !Array.isArray(value) ? value as Record<string, unknown> : {}

const num = (value: unknown, fallback = 0): number => {
  const parsed = Number(value)
  return Number.isFinite(parsed) ? parsed : fallback
}

const str = (value: unknown, fallback = ''): string => (typeof value === 'string' ? value : fallback)

function normalizeTemplate(raw: unknown): CareerTemplate | null {
  const value = asRecord(raw)
  const key = str(value.key).trim()
  if (!key) return null
  return {
    key,
    title: str(value.title, key),
    kind: str(value.kind),
    label: str(value.label, str(value.kind)),
    target: Math.max(1, num(value.target, 1)),
    rewardXp: Math.max(0, num(value.reward_xp)),
    rewardCredits: Math.max(0, num(value.reward_credits)),
    rewardReputation: Math.max(0, num(value.reward_reputation)),
  }
}

function normalizeCareer(raw: unknown): CareerProfile | null {
  const value = asRecord(raw)
  const careerKey = str(value.career_key).trim()
  if (!careerKey) return null
  return {
    careerKey,
    title: str(value.title, careerKey),
    skill: str(value.skill),
    pillar: str(value.pillar),
    description: str(value.description),
    xp: Math.max(0, num(value.xp)),
    level: Math.max(1, num(value.level, 1)),
    reputation: Math.max(0, num(value.reputation)),
    creditsEarned: Math.max(0, num(value.credits_earned)),
    projectsCompleted: Math.max(0, num(value.projects_completed)),
    templates: Array.isArray(value.templates)
      ? value.templates.map(normalizeTemplate).filter((item): item is CareerTemplate => !!item)
      : [],
  }
}

function normalizeSkill(raw: unknown): CareerSkill | null {
  const value = asRecord(raw)
  const skill = str(value.skill).trim()
  if (!skill) return null
  return {
    skill,
    label: str(value.label, skill),
    xp: Math.max(0, num(value.xp)),
    level: Math.max(1, num(value.level, 1)),
    careers: Array.isArray(value.careers) ? value.careers.filter((item): item is string => typeof item === 'string') : [],
  }
}

function normalizeProject(raw: unknown): CareerProject | null {
  const value = asRecord(raw)
  const projectId = str(value.project_id).trim()
  if (!projectId) return null
  const progress: CareerProject['progress'] = {}
  for (const [kind, entry] of Object.entries(asRecord(value.progress))) {
    const item = asRecord(entry)
    progress[kind] = {
      current: Math.max(0, num(item.current)),
      target: Math.max(1, num(item.target, 1)),
      met: item.met === true,
    }
  }
  return {
    projectId,
    careerKey: str(value.career_key),
    templateKey: str(value.template_key),
    title: str(value.title, 'Career project'),
    status: str(value.status, 'active'),
    requirements: Array.isArray(value.requirements)
      ? value.requirements.flatMap(item => {
        const entry = asRecord(item)
        const kind = str(entry.kind)
        if (!kind) return []
        return [{ kind, target: Math.max(1, num(entry.target, 1)), label: str(entry.label, kind) }]
      })
      : [],
    progress,
    complete: value.complete === true,
    rewardXp: Math.max(0, num(value.reward_xp)),
    rewardCredits: Math.max(0, num(value.reward_credits)),
    rewardReputation: Math.max(0, num(value.reward_reputation)),
    createdAt: str(value.created_at) || null,
    claimedAt: str(value.claimed_at) || null,
  }
}

export function normalizeCareerOverview(raw: unknown): CareerOverview | null {
  const value = asRecord(raw)
  if (!Array.isArray(value.careers)) return null
  return {
    careers: value.careers.map(normalizeCareer).filter((item): item is CareerProfile => !!item),
    skills: Array.isArray(value.skills) ? value.skills.map(normalizeSkill).filter((item): item is CareerSkill => !!item) : [],
    projects: Array.isArray(value.projects) ? value.projects.map(normalizeProject).filter((item): item is CareerProject => !!item) : [],
    maxActiveProjects: Math.max(1, num(value.max_active_projects, 3)),
  }
}

async function refreshOverview(): Promise<CareerOverview> {
  const overview = normalizeCareerOverview(await api<unknown>('/api/careers'))
  if (!overview) throw new Error('The gateway returned an invalid career overview')
  return overview
}

export const getCareers = refreshOverview

export async function startCareerProject(careerKey: string, templateKey: string): Promise<void> {
  await api(`/api/careers/${encodeURIComponent(careerKey)}/projects`, {
    method: 'POST',
    body: JSON.stringify({ template_key: templateKey }),
  })
}

export async function claimCareerProject(projectId: string): Promise<ClaimResult> {
  const raw = asRecord(await api<unknown>(`/api/careers/projects/${encodeURIComponent(projectId)}/claim`, { method: 'POST' }))
  const career = normalizeCareer(raw.career)
  if (!career) throw new Error('The gateway returned an invalid claim result')
  return { success: raw.success === true, replayed: raw.replayed === true, career }
}

export async function abandonCareerProject(projectId: string): Promise<void> {
  await api(`/api/careers/projects/${encodeURIComponent(projectId)}`, { method: 'DELETE' })
}
