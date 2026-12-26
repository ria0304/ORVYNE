/**
 * Crafting shell hook (extracted from OrvyneGame): server state owns
 * nodes/stations/jobs; the shell only renders prompts/dialog and relays
 * E/touch/gamepad targets. Kept separate so the game shell stays wiring.
 */
import { useCallback, useEffect, useRef, useState } from 'react'
import * as craftingApi from '../net/craftingApi'
import { buildResourceNodePayloads, RESOURCE_DEFINITIONS, resourceLabel, type CraftingState } from '../../lib/crafting'
import { planToWorld } from '../world/props'
import type { NearTarget, StationNearInfo } from '../world/worldTypes'
import type { StationKind } from '../../lib/furniture'
import type { HomeBuildStateData } from '../state/types'
import type { GameRuntime } from './gameRuntime'

export interface CraftingStationOpen {
  stationId: string
  station: StationKind
  x: number
  z: number
}

export interface UseCraftingOptions {
  runtime: GameRuntime
  screen: string
  activeHome: HomeBuildStateData | null | undefined
  /** Truthy while the player is visiting another home (VisitInfo | null). */
  visiting: unknown
  playerPosRef: { current: { x: number; z: number; yaw: number } }
}

export function useCrafting({ runtime, screen, activeHome, visiting, playerPosRef }: UseCraftingOptions) {
  const [craftingState, setCraftingState] = useState<CraftingState | null>(null)
  const [craftingMessage, setCraftingMessage] = useState<string | undefined>(undefined)
  const [stationNear, setStationNear] = useState<StationNearInfo | null>(null)
  const [craftingStationOpen, setCraftingStationOpen] = useState<CraftingStationOpen | null>(null)
  const craftingSyncKeyRef = useRef('')

  const sayCrafting = useCallback((text: string) => {
    runtime.dispatch({ type: 'luna.spoke', text })
  }, [runtime])

  const refreshCrafting = useCallback(async () => {
    try {
      setCraftingState(await craftingApi.loadCraftingState())
    } catch {
      // Offline: the world stays playable without crafting state.
    }
  }, [])

  useEffect(() => {
    if (screen === 'play') void refreshCrafting()
  }, [screen, refreshCrafting])

  // Keep job timers live while a station dialog is open ('Ready to collect').
  useEffect(() => {
    if (!craftingStationOpen) return
    const timer = globalThis.setInterval(() => { void refreshCrafting() }, 1500)
    return () => globalThis.clearInterval(timer)
  }, [craftingStationOpen, refreshCrafting])

  // Register this home's resource nodes + workbench stations with the
  // server (positions in world space), once per distinct home layout.
  useEffect(() => {
    if (screen !== 'play' || !activeHome || visiting) return
    const spatialRooms = (activeHome.rooms ?? []).map(room => {
      const centre = planToWorld(room.x + room.w / 2, room.z + room.d / 2)
      return {
        room_id: room.id,
        room_name: room.label,
        room_function: room.function,
        polygon: [[0, 0]] as [number, number][],
        center: { x: centre.x, z: centre.z },
        width: room.w,
        depth: room.d,
        floorId: 'home',
        elevation: 0,
      }
    })
    const nodes = buildResourceNodePayloads(spatialRooms)
    const stations = (activeHome.furniture ?? [])
      .filter(item => item.kind === 'workbench' || item.kind === 'decorative workshop')
      .map(item => {
        const world = planToWorld(item.x, item.z)
        return {
          stationId: item.id,
          station: item.kind as StationKind,
          roomId: item.room_id || 'home',
          positionX: Number(world.x.toFixed(3)),
          positionY: 0.45,
          positionZ: Number(world.z.toFixed(3)),
        }
      })
    const key = JSON.stringify({ nodes, stations })
    if (key === craftingSyncKeyRef.current) return
    craftingSyncKeyRef.current = key
    void (async () => {
      try {
        await craftingApi.syncCraftingNodes(nodes)
        await craftingApi.syncCraftingStations(stations)
        await refreshCrafting()
      } catch {
        craftingSyncKeyRef.current = ''
      }
    })()
  }, [activeHome, visiting, screen, refreshCrafting])

  const collectNearestResource = useCallback(async () => {
    const near = stationNear
    if (near?.target !== 'resource') return
    const node = craftingState?.nodes.find(entry => entry.node_id === near.id)
    if (!node) return
    try {
      // Save the position from the same frame that produced the prompt -
      // the shell's throttled position mirror can lag a teleport by a beat.
      await craftingApi.saveNavigationPosition(near.x, near.z)
      const result = await craftingApi.collectResource(
        node.node_id,
        RESOURCE_DEFINITIONS[node.resource_id]?.yield ?? 1,
      )
      setCraftingMessage(undefined)
      sayCrafting(`Gathered ${result.quantity} × ${resourceLabel(node.resource_id)}.`)
      await refreshCrafting()
    } catch (err) {
      const text = `Could not gather: ${err instanceof Error ? err.message : 'unknown error'}`
      setCraftingMessage(text)
      sayCrafting(text)
    }
  }, [stationNear, craftingState, refreshCrafting, sayCrafting])

  const startCraftJob = useCallback(async (
    recipeId: string,
    stationId: string,
    x = playerPosRef.current.x,
    z = playerPosRef.current.z,
  ) => {
    try {
      await craftingApi.saveNavigationPosition(x, z)
      await craftingApi.startCraft(recipeId, stationId)
      setCraftingMessage(undefined)
      sayCrafting('Crafting started — inputs were reserved safely.')
      await refreshCrafting()
    } catch (err) {
      const text = `Crafting failed: ${err instanceof Error ? err.message : 'unknown error'}`
      setCraftingMessage(text)
      sayCrafting(text)
    }
  }, [refreshCrafting, sayCrafting, playerPosRef])

  const cancelCraftJob = useCallback(async (jobId: string) => {
    try {
      await craftingApi.cancelCraft(jobId)
      setCraftingMessage(undefined)
      sayCrafting('Crafting cancelled and materials refunded.')
      await refreshCrafting()
    } catch (err) {
      const text = `Cancellation failed: ${err instanceof Error ? err.message : 'unknown error'}`
      setCraftingMessage(text)
      sayCrafting(text)
    }
  }, [refreshCrafting, sayCrafting])

  const completeCraftJob = useCallback(async (jobId: string) => {
    try {
      await craftingApi.completeCraft(jobId)
      setCraftingMessage(undefined)
      sayCrafting('Crafted item added to your inventory.')
      await refreshCrafting()
    } catch (err) {
      const text = `Collection failed: ${err instanceof Error ? err.message : 'unknown error'}`
      setCraftingMessage(text)
      sayCrafting(text)
    }
  }, [refreshCrafting, sayCrafting])

  /** E / touch / HUD interact: crafting targets stay in the shell, the rest delegates to the runtime. */
  const handleWorldInteract = useCallback((target: NearTarget) => {
    if (target === 'resource') {
      void collectNearestResource()
      return
    }
    if (target === 'station') {
      if (stationNear?.target === 'station') {
        setCraftingStationOpen({
          stationId: stationNear.id,
          station: (stationNear.station as StationKind | undefined) ?? 'workbench',
          x: stationNear.x,
          z: stationNear.z,
        })
      }
      return
    }
    runtime.interact(target)
  }, [collectNearestResource, stationNear, runtime])

  return {
    craftingState,
    craftingMessage,
    stationNear,
    setStationNear,
    craftingStationOpen,
    setCraftingStationOpen,
    handleWorldInteract,
    startCraftJob,
    cancelCraftJob,
    completeCraftJob,
  }
}
