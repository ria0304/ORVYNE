import { useEffect, useState } from 'react'
import { useAuth } from '../lib/auth'
import { Cube, Shield, Palette, Trophy, Sparkles, Heart, Users, Music, Bed, Heartbreak, Scale, Gift, Layout } from 'lucide-react'

export interface MasteryProgress {
  global_xp: number
  global_level: number
  active_title: string
  unlocked_titles: string[]
  pillar_xp: Record<string, number>
  pillar_levels: Record<string, number>
  unlocked_cosmetics: string[]
}

export interface PillarInfo {
  name: string
  emoji: string
  xp: number
  level: number
  progress: number // 0-100
}

export const PILLARS = [
  { name: 'Architect', emoji: '🏠', key: 'architect' },
  { name: 'Stylist', emoji: '👗', key: 'stylist' },
  { name: 'Jeweller', emoji: '💍', key: 'jeweller' },
  { name: 'Artisan', emoji: '🔧', key: 'artisan' },
  { name: 'Companion', emoji: '🐾', key: 'companion' },
] as const

export function useMasteryProgress() {
  const { userId } = useAuth()
  const [progress, setProgress] = useState<MasteryProgress | null>(null)
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    if (userId) {
      // Simple fetch - will be implemented when API is ready
      fetch('/api/user/progression?user_id=' + userId)
        .then((res) => res.json())
        .then((data) => {
          setProgress(data)
          setLoading(false)
        })
        .catch(() => setLoading(false))
    }
  }, [userId])

  const pillarInfos = PILLARS.map((pillar) => {
    const xp = progress?.pillar_xp[pillar.key] || 0
    const level = progress?.pillar_levels[pillar.key] || 1
    const totalForLevel = 25 * (level - 1) + 10 * (level - 1) * (level - 2) / 2 || 1
    const nextLevelXP = 25 * level + 10 * level * (level - 1) / 2 || 1
    const progressPct = Math.min(100, (xp / Math.max(1, nextLevelXP)) * 100)
    return {
      name: pillar.name,
      emoji: pillar.emoji,
      xp,
      level,
      progress: progressPct,
    }
  })

  return { progress, loading, pillarInfos, userId }
}

export function ProgressionHeader() {
  const { progress, loading, pillarInfos, userId } = useMasteryProgress()

  if (loading) {
    return (
      <div className="h-6 w-full flex items-center justify-center text-sm text-gray-500">
        Loading progression...
      </div>
    )
  }

  return (
    <div className="flex items-center gap-4">
      {/* Global level and XP */}
      <div className="flex items-center gap-2">
        <Shield className="h-5 w-5 text-gray-400" />
        <span className="text-sm text-gray-300">Lvl {progress?.global_level}</span>
      </div>

      {/* XP Bar */}
      <div className="flex-1 h-2 bg-gray-800 rounded-full overflow-hidden">
        <div
          className="h-full bg-gradient-to-r from-orange-500 to-yellow-500 transition-colors"
          style={{ width: `${progress?.global_xp > 0 ? Math.min(100, (progress?.global_xp / (progress?.global_level * 300 || 1)) || 0 : 0}%` } }
        />
      </div>

      {/* XP amount */}
      <span className="text-xs text-gray-400">{progress?.global_xp ?? 0} XP</span>

      {/* Pillars overview */}
      <div className="hidden md:block flex items-center gap-2">
        {pillarInfos.map((pillar) => (
          <div key={pillar.key} className="text-xs text-gray-400">
            {pillar.emoji} Lvl {pillar.level}
          </div>
        ))}
      </div>

      {/* Open quests button */}
      <button
        onClick={() => userId && window.dispatchEvent(new CustomEvent('open-quests-modal'))}
        className="px-3 py-1 text-xs text-orange-400 hover:text-orange-300 rounded-md transition-colors"
        aria-label="Open quests and achievements"
      >
        Quests
      </button>
    </div>
  )
}
