import { describe, expect, it } from 'vitest'
import { normalizeCareerOverview } from './careers'

describe('normalizeCareerOverview', () => {
  it('normalises careers, skills and projects', () => {
    const overview = normalizeCareerOverview({
      careers: [{
        career_key: 'stylist', title: 'Personal stylist', skill: 'fashion', pillar: 'stylist',
        xp: 45, level: 2, reputation: 3, credits_earned: 40, projects_completed: 2,
        templates: [{ key: 'first_lookbook', title: 'Save your first look', kind: 'saved_looks', target: 1, reward_xp: 30, reward_credits: 20 }],
      }],
      skills: [{ skill: 'fashion', label: 'Fashion', xp: 45, level: 2, careers: ['stylist'] }],
      projects: [{
        project_id: 'proj_1', career_key: 'stylist', title: 'Save your first look', status: 'active',
        requirements: [{ kind: 'saved_looks', target: 1, label: 'saved looks' }],
        progress: { saved_looks: { current: 1, target: 1, met: true } },
        complete: true, reward_xp: 30, reward_credits: 20,
      }],
      max_active_projects: 3,
    })!
    expect(overview.careers[0].templates[0].rewardCredits).toBe(20)
    expect(overview.skills[0].label).toBe('Fashion')
    expect(overview.projects[0].progress.saved_looks).toEqual({ current: 1, target: 1, met: true })
    expect(overview.projects[0].complete).toBe(true)
  })

  it('clamps hostile numbers and rejects a payload without careers', () => {
    const overview = normalizeCareerOverview({
      careers: [{ career_key: 'x', xp: -50, level: 0, templates: [{ key: 't', target: 0 }] }],
    })!
    expect(overview.careers[0].xp).toBe(0)
    expect(overview.careers[0].level).toBe(1)
    expect(overview.careers[0].templates[0].target).toBe(1)
    expect(normalizeCareerOverview({ skills: [] })).toBeNull()
    expect(normalizeCareerOverview(null)).toBeNull()
  })
})
