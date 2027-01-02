/**
 * Look/mission/talk actions are owned by `GameRuntime` now (one coordinator
 * for outfit saves, mission submit/accept, NPC talk and TryOn previews).
 * This hook is a thin compatibility shim for callers that still expect the
 * old `useLookFlow(deps)` shape — new code should use the runtime directly
 * via `useGameRuntime()`.
 */
import type { GameRuntime } from '../runtime/gameRuntime'

export function useLookFlow(runtime: GameRuntime) {
  return {
    confirmLook: () => runtime.confirmLook(),
    wearFromWardrobe: (look: Parameters<GameRuntime['wearFromWardrobe']>[0]) => runtime.wearFromWardrobe(look),
    fashionChanged: () => runtime.fashionChanged(),
    submit: () => runtime.submitMission(),
    talkToNpc: () => runtime.talkToNpc(),
    acceptMissionById: (id: string) => runtime.acceptMissionById(id),
    tryOnPiece: (piece: Parameters<GameRuntime['tryOnPiece']>[0]) => runtime.tryOnPiece(piece),
    wearPreview: () => runtime.wearPreview(),
  }
}
