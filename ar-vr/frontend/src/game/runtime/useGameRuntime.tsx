/**
 * React binding for GameRuntime: one runtime per game shell, provided via
 * context so panels (WYA/TryOn/VELARIS/BATISSE) and the shell read the same
 * central state instead of recreating their own.
 */
import { createContext, useContext, useState, useSyncExternalStore, type ReactNode } from 'react'
import { GameRuntime, type GameRuntimeOptions } from './gameRuntime'
import type { CentralGameState } from './gameState'

const GameRuntimeContext = createContext<GameRuntime | null>(null)

export function GameRuntimeProvider({ children, options }: { children: ReactNode; options?: GameRuntimeOptions }) {
  const [runtime] = useState(() => new GameRuntime(options))
  return <GameRuntimeContext.Provider value={runtime}>{children}</GameRuntimeContext.Provider>
}

export function useGameRuntime(): GameRuntime {
  const runtime = useContext(GameRuntimeContext)
  if (!runtime) throw new Error('useGameRuntime must be used inside <GameRuntimeProvider>')
  return runtime
}

export function useGameRuntimeOptional(): GameRuntime | null {
  return useContext(GameRuntimeContext)
}

/** Whole central state; re-renders on any slice change (same cadence as the old shell). */
export function useGameState(): CentralGameState {
  const runtime = useGameRuntime()
  return useSyncExternalStore(
    callback => runtime.subscribe(callback),
    () => runtime.getState(),
    () => runtime.getState(),
  )
}
