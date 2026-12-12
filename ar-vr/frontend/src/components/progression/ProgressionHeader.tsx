import { useEffect, useState } from 'react'
import { fetchMasteryProgress, awardXP } from '../lib/api'

export interface MasteryProgress {
  global_xp: number
  global_level: number
  active_title: string
  unlocked_titles: string[]
  pillar_xp: Record<string, number>
  pillar_levels: Record<string, number>
  unlocked_cosmetics: string[]
}

export interface PillarLevel {
  level: number
}

export const defaultPillarLevels: Record<string, number> = {
  architect: 1,
  stylist: 1,
  jeweller: 1,
  artisan: 1,
  companion: 1,
}

export function useMasteryProgress(userId?: string) {
  const [progress, setProgress] = useState<MasteryProgress | null>(null)
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    if (userId) {
      fetchMasteryProgress(userId)
        .then((data) => {
          setProgress(data)
          setLoading(false)
        })
        .catch(() => setLoading(false))
    }
  }, [userId])

  const pillarLevels = {
    architect: progress?.pillar_levels.architect || defaultPillarLevels.architect,
    stylist: progress?.pillar_levels.stylist || defaultPillarLevels.stylist,
    jeweller: progress?.pillar_levels.jeweller || defaultPillarLevels.jeweller,
    artisan: progress?.pillar_levels.artisan || defaultPillarLevels.artisan,
    companion: progress?.pillar_levels.companion || defaultPillarLevels.companion,
  }

  return { progress, loading, pillarLevels, userId }
}

export function ProgressionHeader() {
  const { progress, loading, pillarLevels } = useMasteryProgress()

  if (loading) {
    return (
      <div className="h-6 w-full flex items-center justify-center text-sm text-gray-500">
        Loading progression...
      </div>
    )
  }

  return (
    <div className="flex items-center gap-4">
      <span className="text-sm text-gray-300">Lvl {progress?.global_level}</span>

      <div className="flex-1 h-2 bg-gray-800 rounded-full overflow-hidden">
        <div
          className="h-full bg-gradient-to-r from-orange-500 to-yellow-500 transition-colors"
          style={{ width: '100%' }}
        />
      </div>

      <span className="text-xs text-gray-400">{progress?.global_xp ?? 0} XP</span>

      <div className="hidden md:block text-xs text-gray-400">
        Arch: {pillarLevels.architect} · Stylist: {pillarLevels.stylist} · Jeweller: {pillarLevels.jeweller}
      </div>
    </div>
  )
}
