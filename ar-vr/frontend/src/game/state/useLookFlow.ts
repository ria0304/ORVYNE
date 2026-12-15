import type { Dispatch, SetStateAction } from 'react'
import { audioEngine, playChime } from '../../lib/audioEngine'
import { rumbleGamepad } from '../../lib/haptics'
import {
  acceptMission, saveOutfit, submitLook,
  talkToNpc as talkToNpcApi,
} from '../net/gameApi'
import { locationIdNear } from './mission'
import { recentNpcWorldEvents, recordNpcWorldEvent } from '../../lib/npcWorldEvents'
import type { DrawerId, GameState, Look, LookItem, Mission, RewardResult } from './types'
import type { LaneTimeInfo, NpcNear } from '../world/WorldCanvas'

/**
 * Look/mission/talk actions for the game shell (extracted from OrvyneGame
 * in Pack 3 to keep the shell under the 500-line budget). Pure wiring:
 * every effect goes through the gateway APIs in net/gameApi; failures set
 * the shell error/Luna lines honestly (talk falls back to the scheduled
 * line without claiming memory when the gateway is unreachable).
 */
export interface LookFlowDeps {
  mission: Mission | null
  look: Look | null
  draftLook: Look | null
  previewLook: Look | null
  npcNear: NpcNear | null
  player: { x: number; z: number; yaw: number }
  laneTime: LaneTimeInfo | null
  soundOn: boolean
  setBusy: Dispatch<SetStateAction<boolean>>
  setError: Dispatch<SetStateAction<string>>
  setLuna: Dispatch<SetStateAction<string>>
  setLook: Dispatch<SetStateAction<Look | null>>
  setDraftLook: Dispatch<SetStateAction<Look | null>>
  setPreviewLook: Dispatch<SetStateAction<Look | null>>
  setDrawer: Dispatch<SetStateAction<DrawerId>>
  setWardrobeVersion: Dispatch<SetStateAction<number>>
  setResult: Dispatch<SetStateAction<{ rating: GameState['missions'][number]['score']; rewards: RewardResult; giver?: string } | null>>
  refresh: () => Promise<GameState>
  /** Pack 4 reward juice (coin arc + edge glow); rumble fires here too. */
  onRewardFx?: () => void
  ngPlus?: boolean
}

export function useLookFlow(deps: LookFlowDeps) {
  const {
    mission, look, draftLook, previewLook, npcNear, player, laneTime, soundOn,
    setBusy, setError, setLuna, setLook, setDraftLook, setPreviewLook,
    setDrawer, setWardrobeVersion, setResult, refresh, onRewardFx, ngPlus = false,
  } = deps
  const confirmLook = async () => {
    if (!draftLook) return
    setBusy(true)
    setError('')
    try {
      await saveOutfit(draftLook)
      setLook(draftLook)
      setWardrobeVersion(v => v + 1)
      setDrawer(null)
      playChime('interact', !soundOn)
      setLuna('Good. Studio 12 is straight down the Lane. Ines is waiting by the amber ring.')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'The look could not be saved.')
    } finally {
      setBusy(false)
    }
  }

  const wearFromWardrobe = async (next: Look) => {
    setBusy(true)
    setError('')
    try {
      await saveOutfit(next)
      setLook(next)
      setDraftLook(next)
      setWardrobeVersion(v => v + 1)
      playChime('interact', !soundOn)
      setLuna(`Wearing ${next.items.map(item => item.name).slice(0, 3).join(', ')}. The mirror agrees.`)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'That piece could not be worn.')
    } finally {
      setBusy(false)
    }
  }

  const fashionChanged = () => {
    setWardrobeVersion(v => v + 1)
    recordNpcWorldEvent({
      kind: 'purchase',
      label: 'found something new at the shops',
      day: laneTime?.dayIndex ?? null,
      location: 'the Lane',
    })
    void refresh().catch(() => undefined)
    playChime('mission', !soundOn)
    setLuna('Bought and delivered to your WYA wardrobe. Try it on at the mirror.')
  }

  const submit = async () => {
    if (!mission || !look) return
    setBusy(true)
    setError('')
    try {
      const response = await submitLook(mission.id, look, {
        location_id: mission.location_id,
        weather: laneTime?.weather ?? '',
        hour: laneTime?.hour,
        day_index: laneTime?.dayIndex,
        ngPlus,
      })
      setResult({ rating: response.rating, rewards: response.rewards, giver: mission.giver })
      await refresh()
      playChime(response.replayed ? 'interact' : 'mission', !soundOn)
      if (!response.replayed) { onRewardFx?.(); rumbleGamepad('reward') }
      setLuna(response.replayed ? `${mission.giver} already rated this look. The reward stays paid once.` : `${mission.giver} loved it. The stars, coins, XP and unlock are saved.`)
    } catch (err) {
      setError(err instanceof Error ? err.message : `${mission.giver} could not rate the look.`)
    } finally {
      setBusy(false)
    }
  }

  const talkToNpc = () => {
    if (!npcNear) return
    const npc = npcNear
    playChime('interact', !soundOn, 0.6)
    const nearLocation = locationIdNear(player.x, player.z)
    talkToNpcApi(npc.id, {
      items: look?.items ?? [],
      hour: laneTime?.hour ?? 12,
      weather: laneTime?.weather ?? 'clear',
      day_index: laneTime?.dayIndex ?? 0,
      location_id: nearLocation.id,
      location_label: nearLocation.label,
      scheduled_line: npc.line,
      activity: npc.activity ?? '',
      world_events: recentNpcWorldEvents(),
    }).then(response => {
      audioEngine.playSpatialChime(
        'interact',
        { position: { x: player.x, y: 0, z: player.z }, yaw: player.yaw },
        { x: npc.x, y: 1.4, z: npc.z },
      )
      setLuna(`${npc.name}: “${response.reply}”`)
      void refresh().catch(() => undefined)
    }).catch(() => {
      // Honest fallback: the scheduled line is real, the memory is not claimed.
      setLuna(`${npc.name}: “${npc.line}”`)
      setError('The Lane servers could not be reached — showing the scheduled line instead.')
    })
  }

  const acceptMissionById = (id: string) => {
    setBusy(true)
    setError('')
    acceptMission(id)
      .then(() => refresh())
      .catch(err => setError(err instanceof Error ? err.message : 'That mission could not be accepted yet.'))
      .finally(() => setBusy(false))
  }

  const tryOnPiece = (piece: LookItem) => {
    const base = previewLook ?? look ?? { id: 'preview', name: 'Try-on preview', note: 'Virtual fitting (TryOn).', items: [] }
    let items = base.items.filter(item => item.slot !== piece.slot)
    if (piece.slot === 'dress') items = items.filter(item => item.slot !== 'top' && item.slot !== 'bottom')
    else if (piece.slot === 'top' || piece.slot === 'bottom') items = items.filter(item => item.slot !== 'dress')
    setPreviewLook({ ...base, id: 'preview', name: 'Try-on preview', items: [...items, piece] })
    playChime('interact', !soundOn, 0.6)
    setLuna(`Trying on the ${piece.name}. Check the fit in the mirror — nothing saves from a preview.`)
  }

  const wearPreview = async () => {
    if (!previewLook) return
    const next = previewLook
    setPreviewLook(null)
    await wearFromWardrobe(next)
  }

  return { confirmLook, wearFromWardrobe, fashionChanged, submit, talkToNpc, acceptMissionById, tryOnPiece, wearPreview }
}
