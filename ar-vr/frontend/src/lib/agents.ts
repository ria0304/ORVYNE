/** Coordinated personal agents: shared types for the gateway briefs. */

export interface AgentSummary {
  key: string
  title: string
  description: string
  domains: string[]
  tools: string[]
}

export interface AgentContextSlice {
  status: string
  source: string
  error: string | null
}

export interface AgentBrief {
  agent: AgentSummary
  generatedAt: string
  context: Record<string, AgentContextSlice>
  tools: Array<{ name: string; ok: boolean; error: string | null }>
  highlights: string[]
  unavailable: string[]
}

const asStringArray = (value: unknown): string[] =>
  Array.isArray(value) ? value.filter((item): item is string => typeof item === 'string') : []

export function normalizeAgent(raw: unknown): AgentSummary | null {
  if (!raw || typeof raw !== 'object') return null
  const value = raw as Record<string, unknown>
  const key = typeof value.key === 'string' ? value.key.trim() : ''
  const title = typeof value.title === 'string' ? value.title.trim() : ''
  if (!key || !title) return null
  return {
    key,
    title,
    description: typeof value.description === 'string' ? value.description.slice(0, 240) : '',
    domains: asStringArray(value.domains),
    tools: asStringArray(value.tools),
  }
}

export function normalizeAgents(raw: unknown): AgentSummary[] {
  if (!Array.isArray(raw)) return []
  return raw.map(normalizeAgent).filter((item): item is AgentSummary => !!item)
}

export function normalizeAgentBrief(raw: unknown): AgentBrief | null {
  if (!raw || typeof raw !== 'object') return null
  const value = raw as Record<string, unknown>
  const agent = normalizeAgent(value.agent)
  if (!agent) return null
  const context: Record<string, AgentContextSlice> = {}
  const rawContext = value.context && typeof value.context === 'object' ? value.context as Record<string, unknown> : {}
  for (const [domain, slice] of Object.entries(rawContext)) {
    if (!slice || typeof slice !== 'object') continue
    const entry = slice as Record<string, unknown>
    context[domain] = {
      status: typeof entry.status === 'string' ? entry.status : 'unavailable',
      source: typeof entry.source === 'string' ? entry.source : 'unknown',
      error: typeof entry.error === 'string' ? entry.error : null,
    }
  }
  const tools = Array.isArray(value.tools)
    ? value.tools.flatMap(item => {
      if (!item || typeof item !== 'object') return []
      const entry = item as Record<string, unknown>
      if (typeof entry.name !== 'string') return []
      return [{ name: entry.name, ok: entry.ok === true, error: typeof entry.error === 'string' ? entry.error : null }]
    })
    : []
  return {
    agent,
    generatedAt: typeof value.generated_at === 'string' ? value.generated_at : '',
    context,
    tools,
    highlights: asStringArray(value.highlights).slice(0, 12),
    unavailable: asStringArray(value.unavailable).slice(0, 12),
  }
}
