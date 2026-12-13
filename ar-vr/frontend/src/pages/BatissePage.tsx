import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import * as THREE from 'three'
import { api, ApiError } from '../lib/api'
import {
  placementCandidateAt, placementCandidateFromPlayer, rotatePlacement,
  type PlacementCandidate, type PlacementMode,
} from '../lib/building'
import {
  normalizeCollectionPayload, normalizeCollectionSummary, snapshotCollection,
  type CollectionSummary, type PendingCollectionAction,
} from '../lib/collections'
import { captureViewpoint, normalizeCaptureName, normalizeCaptureSummary, type CaptureSummary } from '../lib/captures'
import { expressionForHour, type Weather } from '../lib/environment'
import { markRoomVisited, nextRoomToExplore, normaliseVisitedRooms } from '../lib/exploration'
import { createInventoryItem, emptySlots, nextInventoryRevision, placeableFurnitureType, shouldApplyServerInventory, starterInventory, STORAGE_SIZE, mallProductToInventory, returnItemToSlots } from '../lib/inventory'
import { applyRoomAssignments, normalizeRoomFunction, type RoomAssignments } from '../lib/roomFunctions'
import { advanceWorldHour } from '../lib/worldSimulation'
import { useLunaController } from '../hooks/useLunaController'
import {
  buildFurnitureForRooms, createFurniture, disposeFurniture, FURNITURE_SPECS, isStationKind, nearestFurniture, nearestStation, stationForFurniture,
  type FurnitureItem, type FurnitureType,
} from '../lib/furniture'
import { applyLook, createPlayer, defaultOptions, type InputState } from '../lib/player'
import type { WallCollider } from '../lib/collision'
import { getVenueBlueprint, venueShellWorldColliders } from '../lib/venues3d'
import { roomAtPolygon, type Portal, type SpatialRoom } from '../lib/portal'
import {
  buildWardrobeUnit, chooseWardrobeRoom, garmentKind, isHanging, placeWardrobeUnit,
  type GarmentRepresentation, type WardrobeItem, type WardrobeUnit,
} from '../lib/wardrobe3d'
import type { AvatarOutfitPiece } from '../lib/avatar'
import {
  avatarOutfitPieces, normalizeAvatarOutfit, velarisDesignToOutfitItem, wyaGarmentToOutfitItem,
  type AvatarOutfitItem, type AvatarOutfitSlot,
} from '../lib/avatarOutfit'
import type { NpcDialogueEntry, NpcNavigationSnapshot, NpcPresence } from '../lib/npcs'
import {
  buildCraftingStationPayloads, buildResourceNodePayloads, createRequestId, emptyCraftingState,
  nearestCraftingStation, nearestResourceNode, resourceLabel, RESOURCE_DEFINITIONS,
  type CraftingState, type ResourceNode,
} from '../lib/crafting'
import {
  createHomeFromGeometry, createPlaceholderScene, disposeObject,
  SceneType, spawnFor,
} from '../lib/scene'

import { CreationsPanel } from '../components/CreationsPanel'
import { GalleryPanel } from '../components/GalleryPanel'
import { PetsPanel } from '../components/PetsPanel'
import { MemoriesPanel } from '../components/MemoriesPanel'
import { WorldObjectsPanel } from '../components/WorldObjectsPanel'
import { AgentsPanel } from '../components/AgentsPanel'
import { CommunitiesPanel } from '../components/CommunitiesPanel'
import { CareersPanel } from '../components/CareersPanel'
import { SocialPanel } from '../components/SocialPanel'
import { ThreeViewer } from '../components/ThreeViewer'
import { Hotbar, PerspectiveIndicator } from '../components/Hud'
import { JourneyBar } from '../components/JourneyBar'
import { mallZone, setLunaWorldZone } from '../lib/lunaChat'
import { LUNA_DEFAULT_PROFILE, normalizeLunaProfile, type LunaProfile } from '../lib/luna'
import {
  normalizePet, normalizePets, petPresence,
  type Pet, type PetAccessory, type PetCareAction, type PetSpecies,
} from '../lib/pets'
import { describeDue, dueReminders, normalizeReminder, normalizeReminders, type LunaReminder } from '../lib/lunaReminders'
import { briefingSpeech, normalizeBriefing, type LunaBriefing } from '../lib/lunaBriefing'
import {
  normalizeFavourites, normalizeFavourite, normalizeMemories, snapshotFor,
  type MemoryEntry, type MemoryFavourite, type MemorySource,
} from '../lib/memories'
import { normalizeAgentBrief, normalizeAgents, type AgentBrief, type AgentSummary } from '../lib/agents'
import { useAuth } from '../lib/auth'
import { applyJourneyEvent, emptyJourney, loadJourney, mergeServerJourney, saveJourney, type JourneyEvent } from '../lib/journey'
import { loadWearLog, mergeWearLogs, normalizeWearLog, recordWear, saveWearLog, wearSyncDelta, type WearLog } from '../lib/wearTracking'
import { LunaHUD } from '../components/LunaHUD'
import { LunaCompanion } from '../components/LunaCompanion'
import { LunaRemindersPanel } from '../components/LunaRemindersPanel'
import { LunaBriefingCard } from '../components/LunaBriefingCard'
import { StationWorkspace } from '../components/StationWorkspace'
import { CraftingWorkspace } from '../components/CraftingWorkspace'
import { WardrobeWorkspace } from '../components/WardrobeWorkspace'
import { TryOnWorkspace, type TryOnPreviewState } from '../components/TryOnWorkspace'
import { createStreetVisits } from '../world/streetVisits'
import { createStudioVisits } from '../world/studioVisits'
import { captureCitySnapshot, resumeDestination, resumeVenuePosition, worldSession } from '../world/worldSession'
import { WorldDestinationLayer, VenueShellPreview, prefetchDestinationLayout } from '../components/WorldDestinationLayer'
import { BookOfFate } from '../components/BookOfFate'
import { distinctSessionVenueIds, evaluateBook, loadBookPage, loadVisitedVenues, nearestUnvisitedDestination, saveBookPage, saveVisitedVenues, type BookChapterId, type BookSignals } from '../lib/bookOfFate'
import { listStories } from '../lib/studio'
import { createMallVisits } from '../world/mallVisits'
import { STAND_IN_PREVIEW_ENABLED } from '../lib/tryOnFitting'
import { addCompareLook, removeCompareLook, type CompareLook } from '../lib/tryOnCompare'
import {
  isValidVelarisForm,
  VelarisWorkspace,
  type VelarisDesignState,
  type VelarisDesignSummary,
  type VelarisFormValues,
  type VelarisMeshState,
  type VelarisMeshSummary,
} from '../components/VelarisWorkspace'
import type { AvatarProps } from '../components/AvatarCustomisation'
import { useHUD } from '../hooks/useHUD'
import { usePresence } from '../hooks/usePresence'
import type { PresenceCompanion } from '../lib/presence'
import { usePlayerControls } from '../hooks/usePlayerControls'
import { TouchJoystick } from '../components/TouchJoystick'
import { ActionWheel, CoordsOverlay, GtaStatusHud, InventoryPanel, Minimap, MissionPassedBanner, LunaPrompt, PauseMenu, StationPrompt, VehicleSpeedometer, WorldOverview, type IdentityProgress } from '../hooks/WorldHud'
import { playChime } from '../lib/audio'
import { formatCommissionReward, type Commission } from '../lib/commissions'
import { MallShop } from '../components/MallShop'
import { MallChat } from '../components/MallChat'
import { MALL_STORES, nearestShopfront, storeContains, type MallShopfront } from '../lib/mall'
import { MALL_PRODUCTS } from '../lib/mallCatalog'
import { nearestNpc } from '../lib/npcs'
import { initialMallState, type CartLine, type MallState } from '../lib/mallCatalog'
import { fetchMallWallet, purchaseMallItems, fetchMallOwned } from '../lib/mallApi'
import { CRUISER_DOCK_POSITION, DISTRICT_VENUES, nearestVenue, venueIsInside, type DistrictVenue, type VenueId } from '../lib/district'
import { buildCityNetwork, parkingSpotFor, planCityDriveRoute, planCityPath } from '../lib/cityNetwork'
import { DESTINATIONS, findDestination } from '../lib/worldDestinations'
import type { WorldHarmonyState } from '../lib/harmony'
import { getHomeBatisseGeometryFor } from '../lib/social'
import type { Notify } from '../hooks/useToast'

export interface HomeAssignment {
  user_id: string
  lot_index: number
  street: string
  address: string
  house_seed: number
  source: string
  lot_count: number
  neighbours: Array<{ lot_index: number; address: string }>
}

const errText = (e: unknown) => (e instanceof Error ? e.message : String(e))

const newFurnitureId = () => {
  if (typeof crypto !== 'undefined' && 'randomUUID' in crypto) return `user-${crypto.randomUUID()}`
  return `user-${Date.now()}-${Math.random().toString(36).slice(2)}`
}

interface JewelleryDesignParams {
  jewelry_type: string
  gemstone: string
  metal: string
  carat: number
  shape: string
  description?: string
  design_id?: string
}

type SavedLookItem = Record<string, any>

interface SavedLook {
  look_id: string
  name: string
  garment_type: string
  items: SavedLookItem[]
  rating?: number | null
  created_at: string
  version?: number
}

type WorldSeason = 'spring' | 'summer' | 'autumn' | 'winter'

interface WorldNpc {
  npc_id: string
  name: string
  role: string
  color: string
  room_id: string
  activity: string
  dialogue: string
  offset: [number, number, number]
  enabled: boolean
  history?: NpcDialogueEntry[]
  destination_id?: VenueId
  shop_role?: string | null
  shop_hours?: { opens: number; closes: number } | null
  interaction_count?: number
}

const lookItem = (look: SavedLook, kind: string): SavedLookItem | null =>
  (Array.isArray(look.items) ? look.items : []).find(item => item?.kind === kind) ?? null

const savedLookSummary = (look: SavedLook) => {
  const garment = lookItem(look, 'wya_garment')
  const scan = lookItem(look, 'fabric_scan')
  const tryOn = lookItem(look, 'tryon_preview')
  const design = lookItem(look, 'velaris_design')
  return [
    garment ? `Garment: ${garment.name ?? garment.item_id ?? 'item'}` : 'No garment',
    scan ? `Fabric: ${scan.classification?.fabric ?? 'scanned'}` : null,
    tryOn ? 'TryOn preview' : null,
    design ? `Jewellery: ${design.jewelry_type ?? 'design'}${design.gemstone ? ` · ${design.gemstone}` : ''}` : null,
  ].filter(Boolean).join(' · ')
}

const VELARIS_MESH_TYPES = ['ring', 'necklace', 'pendant', 'earrings', 'bracelet']

const velarisMeshType = (value: unknown, fallback: string) => {
  const type = String(value ?? '').toLowerCase()
  return VELARIS_MESH_TYPES.includes(type) ? type : fallback
}

const velarisCarat = (value: unknown, fallback: number): number => {
  if (typeof value === 'number' && Number.isFinite(value) && value > 0) return value
  const match = String(value ?? '').match(/(\d+(?:\.\d+)?)/)
  const parsed = match ? Number(match[1]) : Number.NaN
  return Number.isFinite(parsed) && parsed > 0 ? parsed : fallback
}

const velarisSummary = (result: unknown, form: VelarisFormValues): VelarisDesignSummary | null => {
  if (!result || typeof result !== 'object') return null
  const data = result as Record<string, any>
  const spec = data.spec && typeof data.spec === 'object' ? data.spec as Record<string, any> : {}
  const hasDesignData = [
    data.id,
    data.name,
    data.gemstone,
    data.jewelry_type,
    spec.type,
    spec.stone,
    spec.details,
  ].some(value => typeof value === 'string' && value.trim().length > 0)
  if (!hasDesignData) return null

  const jewelryType = String(spec.type ?? data.jewelry_type ?? form.jewelry_type).toLowerCase()
  const gemstone = String(spec.stone ?? data.gemstone ?? form.gemstone).toLowerCase()
  const metal = String(spec.metal ?? data.metal ?? form.metal).toLowerCase()
  const shape = String(spec.shape ?? data.shape ?? form.shape).toLowerCase()
  const description = typeof spec.details === 'string'
    ? spec.details
    : typeof data.description === 'string'
      ? data.description
      : typeof data.notes === 'string'
        ? data.notes
        : undefined

  return {
    id: typeof data.id === 'string' ? data.id : typeof data.design_id === 'string' ? data.design_id : undefined,
    name: typeof data.name === 'string' ? data.name : undefined,
    description,
    jewelry_type: velarisMeshType(jewelryType, form.jewelry_type),
    gemstone,
    metal,
    carat: velarisCarat(spec.stoneSize ?? data.carat ?? form.carat, Number(form.carat) || 1),
    shape,
  }
}

const velarisDesignParams = (design: VelarisDesignSummary): JewelleryDesignParams => ({
  jewelry_type: design.jewelry_type ?? 'ring',
  gemstone: design.gemstone ?? 'diamond',
  metal: design.metal ?? 'yellow gold',
  carat: design.carat ?? 1,
  shape: design.shape ?? 'round',
  description: design.description,
  design_id: design.id,
})

const velarisTrends = (result: unknown): string[] => {
  if (!result || typeof result !== 'object') return []
  const data = result as Record<string, any>
  const raw = Array.isArray(data.trendingStyles)
    ? data.trendingStyles
    : Array.isArray(data.designs)
      ? data.designs
      : Array.isArray(data.items)
        ? data.items
        : []
  return raw
    .map((entry: any) => typeof entry === 'string'
      ? entry
      : typeof entry?.style === 'string'
        ? entry.style
        : typeof entry?.name === 'string'
          ? entry.name
          : null)
    .filter((entry: string | null): entry is string => !!entry)
}

const previewAvailable = (url: string) => new Promise<boolean>(resolve => {
  const img = new Image()
  const timer = setTimeout(() => resolve(false), 5000)
  img.onload = () => { clearTimeout(timer); resolve(true) }
  img.onerror = () => { clearTimeout(timer); resolve(false) }
  img.src = url
})

const tryOnCategory = (item: WardrobeItem): 'top' | 'dress' | 'jacket' | 'bottom' => {
  const kind = garmentKind(item.category)
  if (kind === 'dress') return 'dress'
  if (kind === 'outer') return 'jacket'
  if (kind === 'bottom' || kind === 'skirt') return 'bottom'
  return 'top'
}

const designParamsFromItem = (item: SavedLookItem | null): JewelleryDesignParams | null => {
  if (!item) return null
  const carat = Number(item.carat)
  return {
    jewelry_type: String(item.jewelry_type ?? 'ring'),
    gemstone: String(item.gemstone ?? 'diamond'),
    metal: String(item.metal ?? 'yellow gold'),
    carat: Number.isFinite(carat) ? carat : 1,
    shape: String(item.shape ?? 'round'),
    description: typeof item.description === 'string' ? item.description : undefined,
    design_id: typeof item.design_id === 'string' ? item.design_id : undefined,
  }
}

export function BatissePage({ toast, avatarProps, avatarOutfit, onEquipOutfit, onClearOutfitSlot, onRestoreOutfit }: {
  toast: Notify
  avatarProps: AvatarProps
  avatarOutfit: AvatarOutfitItem[]
  onEquipOutfit: (item: AvatarOutfitItem) => void
  onClearOutfitSlot: (slot: AvatarOutfitSlot) => void
  onRestoreOutfit: (items: AvatarOutfitItem[]) => void
}) {
  const navigate = useNavigate()
  const [sceneType, setSceneType] = useState<SceneType>(SceneType.PLACEHOLDER)
  const [model, setModel] = useState<THREE.Object3D | null>(null)
  const [rooms, setRooms] = useState<SpatialRoom[]>([])
  const [portals, setPortals] = useState<Portal[]>([])
  const [error, setError] = useState<string | null>(null)
  const [needsScale, setNeedsScale] = useState(false)
  const [scaleLength, setScaleLength] = useState('')
  const [loading, setLoading] = useState(true)
  const [uploading, setUploading] = useState(false)
  const [currentRoom, setCurrentRoom] = useState<string | null>(null)
  const [homeConfig, setHomeConfig] = useState<'none' | 'loading' | 'generated' | 'starter' | 'empty' | 'error'>('none')
  const [homeAssignment, setHomeAssignment] = useState<HomeAssignment | null>(null)
  const [visitingHostId, setVisitingHostId] = useState<string | null>(null)
  const visitingHostIdRef = useRef<string | null>(null)
  useEffect(() => { visitingHostIdRef.current = visitingHostId }, [visitingHostId])
  const [furniture, setFurniture] = useState<FurnitureItem[]>([])
  const [selectedFurnitureId, setSelectedFurnitureId] = useState<string | null>(null)
  const [furnitureNote, setFurnitureNote] = useState<string | null>(null)
  const [inventorySaveStatus, setInventorySaveStatus] = useState('Saved locally')
  const [craftingState, setCraftingState] = useState<CraftingState | null>(null)
  const [craftingMessage, setCraftingMessage] = useState<string | null>(null)
  const [placementMode, setPlacementMode] = useState<PlacementMode | null>(null)
  const [placementRotation, setPlacementRotation] = useState(0)
  const [placementStatus, setPlacementStatus] = useState<string | null>(null)
  const [undoAvailable, setUndoAvailable] = useState(false)
  const [meshUrl, setMeshUrl] = useState<string | undefined>(undefined)
  const [jewelleryDesign, setJewelleryDesign] = useState<JewelleryDesignParams | null>(null)
  const [velarisForm, setVelarisForm] = useState<VelarisFormValues>({
    jewelry_type: 'ring',
    gemstone: 'diamond',
    metal: 'yellow gold',
    carat: '1',
    shape: 'round',
    notes: '',
  })
  const [velarisTrendsList, setVelarisTrendsList] = useState<string[] | null>(null)
  const [velarisTrendsLoading, setVelarisTrendsLoading] = useState(false)
  const [velarisTrendsError, setVelarisTrendsError] = useState<string | null>(null)
  const [velarisDesignState, setVelarisDesignState] = useState<VelarisDesignState>('idle')
  const [velarisDesign, setVelarisDesign] = useState<VelarisDesignSummary | null>(null)
  const [velarisDesignError, setVelarisDesignError] = useState<string | null>(null)
  const [velarisMeshState, setVelarisMeshState] = useState<VelarisMeshState>('idle')
  const [velarisMesh, setVelarisMesh] = useState<VelarisMeshSummary | null>(null)
  const [velarisMeshError, setVelarisMeshError] = useState<string | null>(null)

  const [mode, setMode] = useState<'orbit' | 'walk'>('orbit')
  const [perspective, setPerspective] = useState<'first' | 'third'>('first')
  const [weather, setWeather] = useState<Weather>('clear')
  const [worldHour, setWorldHour] = useState(0.35)
  const [selectedColor, setSelectedColor] = useState<string>('')
  const [homeDrawerOpen, setHomeDrawerOpen] = useState(true)
  const homeDrawerRef = useRef<HTMLElement | null>(null)
  const homeDrawerToggleRef = useRef<HTMLButtonElement | null>(null)
  const drawerStateBeforeWalkRef = useRef<boolean | null>(null)
  const [visitedRooms, setVisitedRooms] = useState<string[]>([])
  const [roomAssignments, setRoomAssignments] = useState<RoomAssignments>({})
  const roomAssignmentsRef = useRef<RoomAssignments>({})
  const worldStateLoadedRef = useRef(false)
  const [worldStateLoaded, setWorldStateLoaded] = useState(false)
  const [savedCruiserState, setSavedCruiserState] = useState<{ position: [number, number, number]; yaw: number; speed?: number } | null>(null)
  const cruiserStateRef = useRef<{ vehicle_id: string; position: [number, number, number]; yaw: number; speed: number; parked: boolean } | null>(null)
  const [worldNote, setWorldNote] = useState<string | null>(null)
  const [season, setSeason] = useState<WorldSeason>('spring')
  const [wind, setWind] = useState(0.25)
  const [mannequin, setMannequin] = useState<THREE.Group | null>(null)
  const [doorStates, setDoorStates] = useState<Record<string, boolean>>({})
  const [windowStates, setWindowStates] = useState<Record<string, boolean>>({})
  const [npcList, setNpcList] = useState<WorldNpc[]>([])
  const [npcDestinations, setNpcDestinations] = useState<Record<string, VenueId>>({})
  const [npcNavigation, setNpcNavigation] = useState<Record<string, NpcNavigationSnapshot>>({})
  const [npcDialogue, setNpcDialogue] = useState<string | null>(null)
  const [activeNpcId, setActiveNpcId] = useState<string | null>(null)
  const [socialToast, setSocialToast] = useState<string | null>(null)
  useEffect(() => {
    if (!socialToast) return
    const t = window.setTimeout(() => setSocialToast(null), 5000)
    return () => window.clearTimeout(t)
  }, [socialToast])
  useEffect(() => {
    if (!npcDialogue) return
    const t = window.setTimeout(() => { setNpcDialogue(null); setActiveNpcId(null) }, 8000)
    return () => window.clearTimeout(t)
  }, [npcDialogue])
  const [identityProgress, setIdentityProgress] = useState<IdentityProgress | null>(null)
  const [collections, setCollections] = useState<CollectionSummary[]>([])
  const [collectionName, setCollectionName] = useState('')
  const [collectionsBusy, setCollectionsBusy] = useState(false)
  const [collectionsError, setCollectionsError] = useState<string | null>(null)
  const [pendingCollection, setPendingCollection] = useState<PendingCollectionAction | null>(null)
  const [captures, setCaptures] = useState<CaptureSummary[]>([])
  const [captureName, setCaptureName] = useState('')
  const [capturesBusy, setCapturesBusy] = useState(false)
  const [capturesError, setCapturesError] = useState<string | null>(null)
  const [showOnboarding, setShowOnboarding] = useState(() => {
    try { return localStorage.getItem('orvyne_onboarding_seen_v1') !== '1' } catch { return false }
  })
  useEffect(() => {
    if (mode === 'walk' && showOnboarding) {
      try { localStorage.setItem('orvyne_onboarding_seen_v1', '1') } catch {}
      setShowOnboarding(false)
    }
  }, [mode, showOnboarding])
  const [pendingCaptureDelete, setPendingCaptureDelete] = useState<string | null>(null)
  const [lunaAuto, setLunaAuto] = useState(true)
  // Luna's persisted identity (one robot per account) plus a client-side summon signal.
  const [lunaProfile, setLunaProfile] = useState<LunaProfile>(LUNA_DEFAULT_PROFILE)
  const [lunaCompanionNote, setLunaCompanionNote] = useState('')
  const [lunaSummonToken, setLunaSummonToken] = useState(0)

  useEffect(() => {
    let alive = true
    api<Record<string, unknown>>('/api/luna/companion')
      .then(data => {
        if (!alive || !data) return
        setLunaProfile(normalizeLunaProfile({
          name: data.name as string,
          theme: data.theme as LunaProfile['theme'],
          accessory: data.accessory as LunaProfile['accessory'],
          shellColor: data.shell_color as string,
          eyeColor: data.eye_color as string,
          accentColor: data.accent_color as string,
        }))
      })
      .catch(() => {
        if (alive) setLunaCompanionNote('Luna appearance is unavailable; using local defaults.')
      })
    return () => { alive = false }
  }, [])

  const updateLunaProfile = useCallback(async (patch: Partial<LunaProfile>) => {
    const previous = lunaProfile
    const next = normalizeLunaProfile({ ...previous, ...patch })
    setLunaProfile(next)
    try {
      const saved = await api<Record<string, unknown>>('/api/luna/companion', {
        method: 'PUT',
        body: JSON.stringify({
          name: next.name,
          shell_color: next.shellColor,
          eye_color: next.eyeColor,
          accent_color: next.accentColor,
          theme: next.theme,
          accessory: next.accessory,
        }),
      })
      setLunaProfile(normalizeLunaProfile({
        name: saved.name as string,
        theme: saved.theme as LunaProfile['theme'],
        accessory: saved.accessory as LunaProfile['accessory'],
        shellColor: saved.shell_color as string,
        eyeColor: saved.eye_color as string,
        accentColor: saved.accent_color as string,
      }))
      setLunaCompanionNote('')
    } catch (e) {
      setLunaProfile(previous)
      setLunaCompanionNote(`Luna appearance could not be saved: ${e instanceof Error ? e.message : String(e)}`)
    }
  }, [lunaProfile])

  // Pets: one server-authoritative list, mirrored into the 3D home.
  const [pets, setPets] = useState<Pet[]>([])
  const [maxPets, setMaxPets] = useState(2)
  const [petsBusy, setPetsBusy] = useState(false)
  const [petsNote, setPetsNote] = useState('')
  const [petsLoadedAt, setPetsLoadedAt] = useState(() => Date.now())

  const loadPets = useCallback(async () => {
    try {
      const data = await api<{ pets?: unknown; max_pets?: number }>('/api/pets')
      setPets(normalizePets(data?.pets))
      if (typeof data?.max_pets === 'number') setMaxPets(data.max_pets)
      setPetsLoadedAt(Date.now())
      setPetsNote('')
    } catch {
      setPetsNote('Your pets are unavailable right now.')
    }
  }, [])
  useEffect(() => { void loadPets() }, [loadPets])

  const adoptPet = useCallback(async (species: PetSpecies, name: string) => {
    setPetsBusy(true)
    try {
      const raw = await api<unknown>('/api/pets/adopt', { method: 'POST', body: JSON.stringify({ species, name }) })
      const pet = normalizePet(raw)
      if (pet) setPets(prev => [...prev, pet])
      setPetsLoadedAt(Date.now())
      setPetsNote('')
    } catch (e) {
      setPetsNote(`Could not adopt: ${e instanceof Error ? e.message : String(e)}`)
    } finally {
      setPetsBusy(false)
    }
  }, [])

  const careForPet = useCallback(async (petId: string, action: PetCareAction) => {
    setPetsBusy(true)
    try {
      const raw = await api<unknown>(`/api/pets/${encodeURIComponent(petId)}/care`, {
        method: 'POST',
        body: JSON.stringify({ action }),
      })
      const pet = normalizePet(raw)
      if (pet) setPets(prev => prev.map(item => (item.petId === petId ? pet : item)))
      setPetsLoadedAt(Date.now())
      setPetsNote('')
    } catch (e) {
      setPetsNote(`Could not care for your pet: ${e instanceof Error ? e.message : String(e)}`)
    } finally {
      setPetsBusy(false)
    }
  }, [])

  const updatePet = useCallback(async (petId: string, patch: { name?: string; accessory?: PetAccessory; coatColor?: string }) => {
    setPetsBusy(true)
    try {
      const raw = await api<unknown>(`/api/pets/${encodeURIComponent(petId)}`, {
        method: 'PUT',
        body: JSON.stringify({
          ...(patch.name !== undefined ? { name: patch.name } : {}),
          ...(patch.accessory !== undefined ? { accessory: patch.accessory } : {}),
          ...(patch.coatColor !== undefined ? { coat_color: patch.coatColor } : {}),
        }),
      })
      const pet = normalizePet(raw)
      if (pet) setPets(prev => prev.map(item => (item.petId === petId ? pet : item)))
      setPetsLoadedAt(Date.now())
      setPetsNote('')
    } catch (e) {
      setPetsNote(`Could not update your pet: ${e instanceof Error ? e.message : String(e)}`)
    } finally {
      setPetsBusy(false)
    }
  }, [])

  // Luna's personal reminders: server-owned, announced locally when due.
  const [reminders, setReminders] = useState<LunaReminder[]>([])
  const [remindersBusy, setRemindersBusy] = useState(false)
  const [remindersNote, setRemindersNote] = useState('')

  const loadReminders = useCallback(async () => {
    try {
      const data = await api<{ reminders?: unknown }>('/api/luna/reminders')
      setReminders(normalizeReminders(data?.reminders))
      setRemindersNote('')
    } catch {
      setRemindersNote('Reminders are unavailable right now.')
    }
  }, [])
  useEffect(() => { void loadReminders() }, [loadReminders])

  const createReminder = useCallback(async (text: string, dueAt: Date) => {
    setRemindersBusy(true)
    try {
      const raw = await api<unknown>('/api/luna/reminders', {
        method: 'POST',
        body: JSON.stringify({ text, due_at: dueAt.toISOString() }),
      })
      const reminder = normalizeReminder(raw)
      if (reminder) {
        setReminders(prev => [...prev, reminder].sort((a, b) => new Date(a.dueAt).getTime() - new Date(b.dueAt).getTime()))
      }
      setRemindersNote('')
      return { ok: true, message: `I will remind you to ${text} ${describeDue(dueAt)}.` }
    } catch (e) {
      const message = `I could not save that reminder: ${e instanceof Error ? e.message : String(e)}`
      setRemindersNote(message)
      return { ok: false, message }
    } finally {
      setRemindersBusy(false)
    }
  }, [])

  const completeReminder = useCallback(async (reminderId: string) => {
    setRemindersBusy(true)
    try {
      await api(`/api/luna/reminders/${encodeURIComponent(reminderId)}/complete`, { method: 'POST' })
      setReminders(prev => prev.filter(reminder => reminder.reminderId !== reminderId))
      setRemindersNote('')
    } catch (e) {
      setRemindersNote(`Could not complete the reminder: ${e instanceof Error ? e.message : String(e)}`)
    } finally {
      setRemindersBusy(false)
    }
  }, [])

  const deleteReminder = useCallback(async (reminderId: string) => {
    setRemindersBusy(true)
    try {
      await api(`/api/luna/reminders/${encodeURIComponent(reminderId)}`, { method: 'DELETE' })
      setReminders(prev => prev.filter(reminder => reminder.reminderId !== reminderId))
      setRemindersNote('')
    } catch (e) {
      setRemindersNote(`Could not delete the reminder: ${e instanceof Error ? e.message : String(e)}`)
    } finally {
      setRemindersBusy(false)
    }
  }, [])

  // Luna's cross-system briefing: one fetch, shown in the drawer and spoken on request.
  const [briefing, setBriefing] = useState<LunaBriefing | null>(null)
  const [briefingBusy, setBriefingBusy] = useState(false)
  const [briefingNote, setBriefingNote] = useState('')

  const fetchBriefing = useCallback(async () => {
    setBriefingBusy(true)
    try {
      const raw = await api<unknown>(`/api/luna/briefing?hour=${new Date().getHours()}`)
      const normalized = normalizeBriefing(raw)
      if (!normalized) return { ok: false, message: 'I could not read the briefing the gateway returned.' }
      setBriefing(normalized)
      setBriefingNote('')
      return { ok: true, message: briefingSpeech(normalized) }
    } catch (e) {
      const message = `I could not prepare your briefing: ${e instanceof Error ? e.message : String(e)}`
      setBriefingNote(message)
      return { ok: false, message }
    } finally {
      setBriefingBusy(false)
    }
  }, [])

  // ORVYNE Memories: a read-only aggregation of the user's own history.
  const [memories, setMemories] = useState<MemoryEntry[]>([])
  const [memoryFavourites, setMemoryFavourites] = useState<MemoryFavourite[]>([])
  const [memorySources, setMemorySources] = useState<MemorySource[]>([])
  const [memoriesBusy, setMemoriesBusy] = useState(false)
  const [memoriesError, setMemoriesError] = useState<string | null>(null)

  const loadMemories = useCallback(async (sources: MemorySource[]) => {
    setMemoriesBusy(true)
    try {
      const query = sources.length ? `?sources=${encodeURIComponent(sources.join(','))}` : ''
      const data = await api<{ memories?: unknown }>(`/api/memories/timeline${query}`)
      setMemories(normalizeMemories(data?.memories))
      setMemoriesError(null)
    } catch (e) {
      setMemoriesError(`Memories could not be loaded: ${e instanceof Error ? e.message : String(e)}`)
    } finally {
      setMemoriesBusy(false)
    }
  }, [])

  const loadMemoryFavourites = useCallback(async () => {
    try {
      const data = await api<{ favourites?: unknown }>('/api/memories/favourites')
      setMemoryFavourites(normalizeFavourites(data?.favourites))
    } catch {
      /* the timeline error state already covers gateway failures */
    }
  }, [])

  const toggleMemorySource = useCallback((source: MemorySource) => {
    setMemorySources(prev => {
      const next = prev.includes(source) ? prev.filter(item => item !== source) : [...prev, source]
      void loadMemories(next)
      return next
    })
  }, [loadMemories])

  const favouriteMemory = useCallback(async (entry: MemoryEntry) => {
    setMemoriesBusy(true)
    try {
      const saved = await api<unknown>('/api/memories/favourites', {
        method: 'POST',
        body: JSON.stringify({ memory_id: entry.memoryId, snapshot: snapshotFor(entry) }),
      })
      const favourite = normalizeFavourite(saved)
      if (favourite) setMemoryFavourites(prev => [favourite, ...prev.filter(item => item.memoryId !== favourite.memoryId)])
      setMemoriesError(null)
    } catch (e) {
      setMemoriesError(`Could not save the favourite: ${e instanceof Error ? e.message : String(e)}`)
    } finally {
      setMemoriesBusy(false)
    }
  }, [])

  const unfavouriteMemory = useCallback(async (memoryId: string) => {
    setMemoriesBusy(true)
    try {
      await api(`/api/memories/favourites/${encodeURIComponent(memoryId)}`, { method: 'DELETE' })
      setMemoryFavourites(prev => prev.filter(item => item.memoryId !== memoryId))
      setMemoriesError(null)
    } catch (e) {
      setMemoriesError(`Could not remove the favourite: ${e instanceof Error ? e.message : String(e)}`)
    } finally {
      setMemoriesBusy(false)
    }
  }, [])

  // Specialised agents share one permission model; the gateway builds each brief.
  const [agentList, setAgentList] = useState<AgentSummary[]>([])
  const [agentBriefs, setAgentBriefs] = useState<Record<string, AgentBrief>>({})
  const [agentActive, setAgentActive] = useState<string | null>(null)
  const [agentBusyKey, setAgentBusyKey] = useState<string | null>(null)
  const [agentError, setAgentError] = useState<string | null>(null)

  const loadAgents = useCallback(async () => {
    try {
      const data = await api<{ agents?: unknown }>('/api/agents')
      setAgentList(normalizeAgents(data?.agents))
      setAgentError(null)
    } catch (e) {
      setAgentError(`Agents are unavailable: ${e instanceof Error ? e.message : String(e)}`)
    }
  }, [])

  const requestAgentBrief = useCallback(async (key: string) => {
    setAgentBusyKey(key)
    setAgentActive(key)
    try {
      const raw = await api<unknown>(`/api/agents/${encodeURIComponent(key)}/brief`)
      const brief = normalizeAgentBrief(raw)
      if (brief) setAgentBriefs(prev => ({ ...prev, [key]: brief }))
      setAgentError(null)
    } catch (e) {
      setAgentError(`Could not reach the ${key} agent: ${e instanceof Error ? e.message : String(e)}`)
    } finally {
      setAgentBusyKey(null)
    }
  }, [])

  // The controller is the single source of truth for Luna, including the in-world robot.
  const {
    lunaState, feedback: lunaFeedback, busy: lunaBusy, executeCommand, toggleFollowing, setFollowing, setExpression, reportBattery, reportZone, speak,
  } = useLunaController({
    onComeHome: async () => {
      if (visitingHostId) {
        setVisitingHostId(null)
        return { ok: true, message: 'Leaving the visit and heading home.' }
      }
      if (mallLevel !== null) {
        setMallLevel(null)
        playerRef.current.position.set(3, 0, 3)
        playerRef.current.yaw = 0
        playerRef.current.velocityY = 0
        return { ok: true, message: 'Taking you home.' }
      }
      playerRef.current.position.set(0, 0, 0)
      playerRef.current.velocityY = 0
      return { ok: true, message: 'You are home.' }
    },
    onGoShopping: async () => {
      if (visitingHostId) {
        return { ok: false, message: 'Finish your home visit first, then I can take you shopping.' }
      }
      playerRef.current.position.set(25, 0, 25)
      playerRef.current.velocityY = 0
      return { ok: true, message: 'Heading toward the mall shops. Step inside to start shopping.' }
    },
    onOpenStudio: async () => {
      if (visitingHostId) {
        return { ok: false, message: 'Finish your home visit first, then I can open the Studio.' }
      }
      window.setTimeout(() => navigate('/studio'), 450)
      return { ok: true, message: 'Opening the World Creation Studio.' }
    },
    onFindMatch: async () => {
      try {
        const recs = await api<any>('/api/wardrobe/outfit-recommendations', { method: 'POST', body: JSON.stringify({}) })
        const list = Array.isArray(recs?.recommendations) ? recs.recommendations : Array.isArray(recs) ? recs : []
        const first = list[0]
        if (!first) return { ok: false, message: 'I could not find an outfit match in your wardrobe yet.' }
        const name = first.name || first.title || (Array.isArray(first.items) ? first.items.map((i:any)=>i?.name).filter(Boolean).slice(0,3).join(', ') : null)
        return { ok: true, message: name ? `Try this match: ${name}.` : 'I found an outfit recommendation in WYA.' }
      } catch (e) {
        return { ok: false, message: `I could not fetch outfit matches: ${e instanceof Error ? e.message : 'unknown error'}.` }
      }
    },
    onComeCloser: async () => {
      if (mode !== 'walk' || !model) {
        return { ok: false, message: 'I can only walk over to you in the world view. Open your home and call me again.' }
      }
      setLunaSummonToken(token => token + 1)
      return { ok: true, message: 'Coming over to you.' }
    },
    onCreateReminder: createReminder,
    onBriefing: fetchBriefing,
    onNavigate: async (destinationId, label) => {
      if (!model) return { ok: false, message: 'Open your home world and I can guide you there.' }
      const plan = buildCityNetwork()
      const entrance = plan.entrances.find(item => item.destinationId === destinationId)
      if (!entrance) return { ok: false, message: `I do not have a street entrance for ${label}.` }
      const from = { x: playerRef.current.position.x, z: playerRef.current.position.z }
      if (ridingCruiser) {
        const parking = parkingSpotFor(destinationId, plan)
        const drive = planCityDriveRoute(from, destinationId, plan)
        if (!parking || !drive.length) return { ok: false, message: `I could not find a drivable route to ${label}.` }
        setLunaWaypoint({ x: parking.x, z: parking.z, label: `${label} parking` })
        toast(`Luna marked parking by ${label}`)
        return { ok: true, message: `Drive to the parking by ${label}.` }
      }
      const route = planCityPath(from, destinationId, plan)
      if (!route.length) return { ok: false, message: `I could not find a walkable route to ${label} from here.` }
      const end = route[route.length - 1]
      setLunaWaypoint({ x: end.x, z: end.z, label })
      toast(`Luna marked the route to ${label}`)
      return { ok: true, message: `Follow the beacon to ${label}.` }
    },
    onInteract: async (text: string) => {
      if (!model) return { ok: false, message: 'Open your home world and I can use things around you.' }
      if (activeCityDestination) return { ok: false, message: 'Use the Luna panel inside the venue — she can aim at named objects and people there.' }
      const words = text.toLowerCase()
      // Named targets first: Luna takes you to the thing, not just to "nearby".
      if (/\b(galleria|shop|shopping|store|mall)\b/.test(words) && !visitingHostId) {
        setMode('walk')
        playerRef.current.position.set(25, 0, 25)
        playerRef.current.velocityY = 0
        return { ok: true, message: 'Heading to the Galleria — step inside to browse.' }
      }
      if (/\bcruiser|car|drive\b/.test(words)) {
        setMode('walk')
        const cruiser = cruiserStateRef.current?.position
        if (cruiser) setLunaWaypoint({ x: cruiser[0], z: cruiser[2], label: 'Your cruiser' })
        return { ok: true, message: 'Your cruiser is marked — walk up and press E to ride.' }
      }
      const destination = DESTINATIONS.find(entry =>
        words.includes(entry.name.toLowerCase())
        || entry.name.toLowerCase().split(/\s+/).some(word => word.length > 4 && words.includes(word)),
      )
      if (destination && /\b(door|entrance|enter|inside|visit|open)\b/.test(words)) {
        setMode('walk')
        setCityGuideId(destination.id)
        return { ok: true, message: `Follow the beacon to ${destination.name}, then walk through its doorway.` }
      }
      // Same handler the E key uses: furniture, shops, venues, NPCs, cruiser.
      interact()
      return { ok: true, message: 'Done — I interacted with what is in reach.' }
    },
  })

  const handleLunaCommand = useCallback(async (cmd: string) => executeCommand(cmd), [executeCommand])

  // Announce due reminders once each through Luna's speech channel.
  const announcedRemindersRef = useRef<Set<string>>(new Set())
  useEffect(() => {
    const check = () => {
      const due = dueReminders(reminders, new Date(), announcedRemindersRef.current)
      const next = due[0]
      if (!next) return
      announcedRemindersRef.current.add(next.reminderId)
      speak(`Reminder: ${next.text}`)
    }
    check()
    const timer = setInterval(check, 15000)
    return () => clearInterval(timer)
  }, [reminders, speak])

  const hud = useHUD()
  const { user: journeyUser } = useAuth()
  const journeyUserId = journeyUser?.id ?? ''
  const [journey, setJourney] = useState(emptyJourney)
  useEffect(() => { setJourney(loadJourney(journeyUserId)) }, [journeyUserId])
  // The gateway keeps the authoritative journey (fed by world-runtime events
  // on any device); merge its earned stages into the local record so the
  // journey tracker and the Book of Fate reflect the whole life, not just
  // this browser's. Union only — both sides are deed-written.
  useEffect(() => {
    if (!journeyUserId) return
    let active = true
    api('/api/world/journey')
      .then(payload => {
        if (!active) return
        setJourney(prev => {
          const merged = mergeServerJourney(prev, payload)
          if (merged !== prev) saveJourney(journeyUserId, merged)
          return merged
        })
      })
      .catch(() => undefined)
    return () => { active = false }
  }, [journeyUserId])
  // Wear history for garments equipped on the avatar in ORVYNE. The gateway
  // log (`/api/identity/wear`) is durable across devices; the local copy is
  // an offline cache. On load they merge (max count, latest worn), and any
  // wears recorded offline are posted up as deltas.
  const [wearLog, setWearLog] = useState<WearLog>({})
  useEffect(() => {
    setWearLog(loadWearLog(journeyUserId))
    if (!journeyUserId) return
    let active = true
    api<{ items?: unknown }>('/api/identity/wear')
      .then(result => {
        if (!active) return
        const server = normalizeWearLog(result?.items)
        const merged = mergeWearLogs(server, loadWearLog(journeyUserId))
        setWearLog(merged)
        saveWearLog(journeyUserId, merged)
        for (const [itemId, delta] of Object.entries(wearSyncDelta(merged, server))) {
          void api('/api/identity/wear', {
            method: 'POST',
            body: JSON.stringify({ item_id: itemId, count_delta: delta.countDelta, last_worn_at: delta.lastWornAt || undefined }),
          }).catch(() => undefined)
        }
      })
      .catch(() => undefined)
    return () => { active = false }
  }, [journeyUserId])
  const recordGarmentWear = useCallback((itemId: string) => {
    const nowIso = new Date().toISOString()
    setWearLog(prev => {
      const next = recordWear(prev, itemId, nowIso)
      saveWearLog(journeyUserId, next)
      return next
    })
    // Fire-and-forget: the local cache above already recorded the wear, and
    // the load-time merge posts any delta the server missed.
    if (journeyUserId) {
      void api('/api/identity/wear', {
        method: 'POST',
        body: JSON.stringify({ item_id: itemId, count_delta: 1, last_worn_at: nowIso }),
      }).catch(() => undefined)
    }
  }, [journeyUserId])
  const recordJourney = useCallback((event: JourneyEvent) => {
    setJourney(prev => {
      const next = applyJourneyEvent(prev, event)
      if (next !== prev) saveJourney(journeyUserId, next)
      return next
    })
  }, [journeyUserId])
  useEffect(() => { if (hud.activeStation) recordJourney({ type: 'station-opened', station: hud.activeStation }) }, [hud.activeStation, recordJourney])

  // The Book of Fate: your life story, written by what you actually do.
  const [bookOpen, setBookOpen] = useState(false)
  const [bookLastRead, setBookLastRead] = useState<BookChapterId | null>(() => loadBookPage(journeyUserId))
  useEffect(() => { setBookLastRead(loadBookPage(journeyUserId)) }, [journeyUserId])
  const [storiesSummary, setStoriesSummary] = useState<{ lived: number; total: number }>({ lived: 0, total: 0 })
  const [activitiesCompleted, setActivitiesCompleted] = useState(0)
  useEffect(() => {
    if (!journeyUserId) return
    let active = true
    api<{ activities?: unknown[] }>('/api/world/activities')
      .then(result => { if (active) setActivitiesCompleted(Array.isArray(result?.activities) ? result.activities.length : 0) })
      .catch(() => undefined)
    return () => { active = false }
  }, [journeyUserId])
  useEffect(() => {
    if (!journeyUserId) return
    let active = true
    listStories()
      .then(result => {
        if (!active) return
        const stories = result.stories ?? []
        setStoriesSummary({
          lived: stories.filter(story => story.status === 'completed').length,
          total: stories.length,
        })
      })
      .catch(() => undefined)
    return () => { active = false }
  }, [journeyUserId])
  const [visitedVenueIds, setVisitedVenueIds] = useState<string[]>(() => loadVisitedVenues(journeyUserId))
  useEffect(() => { setVisitedVenueIds(loadVisitedVenues(journeyUserId)) }, [journeyUserId])
  // The gateway's destination-session ledger is the durable record of doors
  // opened; merge it with this device's list so the book's wider-world
  // chapter survives browsers and devices, not just this tab.
  useEffect(() => {
    if (!journeyUserId) return
    let active = true
    api<{ sessions?: unknown }>('/api/world/sessions')
      .then(result => {
        if (!active) return
        const fromServer = distinctSessionVenueIds(result)
        if (!fromServer.length) return
        setVisitedVenueIds(prev => {
          const merged = [...new Set([...prev, ...fromServer])]
          saveVisitedVenues(journeyUserId, merged)
          return merged
        })
      })
      .catch(() => undefined)
    return () => { active = false }
  }, [journeyUserId])
  const rememberVenue = useCallback((venueId: string) => {
    setVisitedVenueIds(prev => {
      if (prev.includes(venueId)) return prev
      const next = [...prev, venueId]
      saveVisitedVenues(journeyUserId, next)
      return next
    })
  }, [journeyUserId])
  const playerRef = useRef(createPlayer())
  // The venue interior renders into the city's WebGL context instead of
  // opening a second GPU context for the same world.
  const [worldRenderer, setWorldRenderer] = useState<THREE.WebGLRenderer | null>(null)
  const [worldScene, setWorldScene] = useState<THREE.Scene | null>(null)
  const presenceAvatar = useMemo(() => ({
    type: avatarProps.type,
    primary: avatarProps.primary,
    secondary: avatarProps.secondary,
    modelSpec: avatarProps.modelSpec ?? null,
    outfit: avatarOutfitPieces(avatarOutfit),
  }), [avatarProps.type, avatarProps.primary, avatarProps.secondary, avatarProps.modelSpec, avatarOutfit])
  const captureViewerRef = useRef<(() => string | null) | null>(null)
  const modelRef = useRef<THREE.Object3D | null>(null)
  const furnitureRef = useRef<FurnitureItem[]>([])
  const furnitureBusyRef = useRef(false)
  const placementCandidateRef = useRef<PlacementCandidate | null>(null)
  const undoRef = useRef<{
    id: string
    type: FurnitureType
    roomId: string
    position: [number, number, number]
    rotationY: number
    slot: number
  } | null>(null)
  const roomsRef = useRef<SpatialRoom[]>([])
  const portalsRef = useRef<Portal[]>([])
  const currentRoomRef = useRef<string | null>(null)
  const loadToken = useRef(0)
  const fileInputRef = useRef<HTMLInputElement>(null)

  const setActiveRoom = useCallback((roomId: string | null) => {
    if (currentRoomRef.current === roomId) return false
    currentRoomRef.current = roomId
    setCurrentRoom(roomId)
    return true
  }, [])

  // ── Luna ────────────────────────────────────────────────────────────────
  useEffect(() => {
    const room = rooms.find(r => r.room_id === currentRoom)
    const label = room?.room_name || room?.room_function || (currentRoom ? `room ${currentRoom}` : '')
    if (label) reportZone(label)
  }, [currentRoom, rooms, reportZone])

  const onHourChange = useCallback(
    (hour: number) => {
      setWorldHour(advanceWorldHour(hour / 24, 0))
      if (!lunaAuto) return
      const next = expressionForHour(hour)
      if (next !== lunaState.currentExpression) void setExpression(next)
    },
    [lunaAuto, lunaState.currentExpression, setExpression],
  )

  // ── Home generation ─────────────────────────────────────────────────────
  const [colliders, setColliders] = useState<WallCollider[]>([])
  const baseColliders = useRef<WallCollider[]>([])

  // ── WYA wardrobe: every garment hangs in the 3D wardrobe ─────────────────
  const [wardrobeItems, setWardrobeItems] = useState<WardrobeItem[] | null>(null)
  const [wardrobeNote, setWardrobeNote] = useState<string | null>(null)
  const [representationNote, setRepresentationNote] = useState<string | null>(null)
  const [wardrobeLoading, setWardrobeLoading] = useState(false)
  const [wardrobeRoomId, setWardrobeRoomId] = useState<string | null>(null)
  const [selectedGarmentId, setSelectedGarmentId] = useState<string | null>(null)
  const [scanResult, setScanResult] = useState<Record<string, unknown> | null>(null)
  const [tryOnImage, setTryOnImage] = useState<string | null>(null)
  const [tryOnState, setTryOnState] = useState<TryOnPreviewState>('idle')
  const [tryOnNote, setTryOnNote] = useState<string | null>(null)
  const [tryOnLooks, setTryOnLooks] = useState<CompareLook[]>([])
  const [lookName, setLookName] = useState('')
  const [savedLooks, setSavedLooks] = useState<SavedLook[] | null>(null)
  const [savedLooksLoading, setSavedLooksLoading] = useState(false)
  const [savedLooksNote, setSavedLooksNote] = useState<string | null>(null)
  const wardrobeUnitRef = useRef<WardrobeUnit | null>(null)
  const selectedGarmentIdRef = useRef<string | null>(null)
  const tryOnInFlightRef = useRef(false)
  const velarisDesignInFlightRef = useRef(false)
  const velarisMeshInFlightRef = useRef(false)

  const loadWardrobe = useCallback(async () => {
    setWardrobeLoading(true)
    let items: WardrobeItem[] | null = null
    try {
      const w = await api<{ items?: unknown[] }>('/api/wardrobe/browse', { method: 'POST' })
      items = (Array.isArray(w?.items) ? w.items : []).filter(item => item && typeof item === 'object') as WardrobeItem[]
      setWardrobeNote(null)
    } catch (e) {
      setWardrobeItems(null)
      setWardrobeNote(`WYA wardrobe unavailable: ${errText(e)}`)
    }
    try {
      const report = await api<{ items?: Array<{ item_id?: string; representation?: GarmentRepresentation }> }>('/api/wardrobe/3d')
      const byId = new Map<string, GarmentRepresentation>()
      for (const entry of report?.items ?? []) {
        if (entry?.item_id && entry.representation) byId.set(entry.item_id, entry.representation)
      }
      if (items) {
        setWardrobeItems(items.map(item => ({ ...item, representation: byId.get(String(item.item_id)) })))
      }
      setRepresentationNote(byId.size ? '3D wardrobe report loaded' : 'No saved 3D garment representations yet')
    } catch {
      setRepresentationNote(null)
      if (items) setWardrobeItems(items)
    } finally {
      setWardrobeLoading(false)
    }
    try {
      const a = await api('/api/integrate/room-assignments')
      const hit = Object.entries(a?.assignments ?? {}).find(([, fn]) => /wardrobe/i.test(String(fn)))
      setWardrobeRoomId(hit ? hit[0] : null)
    } catch {
      /* assignments are optional */
    }
  }, [])

  useEffect(() => {
    void loadWardrobe()
  }, [loadWardrobe])

  useEffect(() => {
    if (worldStateLoadedRef.current) return
    worldStateLoadedRef.current = true
    api<{ assignments?: RoomAssignments }>('/api/integrate/room-assignments')
      .then(data => setRoomAssignments(data?.assignments ?? {}))
      .catch(() => setRoomAssignments({}))
    const worldHeaders: Record<string,string> = {}
    if (visitingHostIdRef.current) worldHeaders['X-Visit-Host-Id'] = visitingHostIdRef.current
    api<{
      saved?: boolean
      visited_rooms?: unknown
      weather?: Weather
      time_of_day?: number
      season?: WorldSeason
      wind?: number
      door_states?: Record<string, boolean>
      window_states?: Record<string, boolean>
      vehicle_state?: { position?: [number, number, number]; yaw?: number; speed?: number; parked?: boolean; vehicle_id?: string } | null
      npc_destinations?: Record<string, unknown>
    }>('/api/world/state', { headers: worldHeaders })
      .then(data => {
        setVisitedRooms(normaliseVisitedRooms(data?.visited_rooms))
        if (data?.weather === 'clear' || data?.weather === 'cloudy' || data?.weather === 'rain') setWeather(data.weather)
        if (typeof data?.time_of_day === 'number' && Number.isFinite(data.time_of_day)) setWorldHour(data.time_of_day)
        if (['spring', 'summer', 'autumn', 'winter'].includes(String(data?.season))) setSeason(data.season as WorldSeason)
        if (typeof data?.wind === 'number' && Number.isFinite(data.wind)) setWind(Math.min(1, Math.max(0, data.wind)))
        setDoorStates(data?.door_states && typeof data.door_states === 'object' ? data.door_states : {})
        setWindowStates(data?.window_states && typeof data.window_states === 'object' ? data.window_states : {})
        const savedDestinations: Record<string, VenueId> = {}
        if (data?.npc_destinations && typeof data.npc_destinations === 'object') {
          for (const [npcId, destinationId] of Object.entries(data.npc_destinations)) {
            if (typeof destinationId === 'string' && destinationId && npcId) savedDestinations[npcId] = destinationId as VenueId
          }
        }
        setNpcDestinations(savedDestinations)
        const vs = data?.vehicle_state
        if (vs?.position && Number.isFinite(vs.position[0]) && Number.isFinite(vs.position[2])) {
          const next = { position: [Number(vs.position[0]), 0, Number(vs.position[2])] as [number, number, number], yaw: Number(vs.yaw) || 0, speed: Number(vs.speed) || 0 }
          setSavedCruiserState(next)
          cruiserStateRef.current = { vehicle_id: vs.vehicle_id || 'personal-cruiser', ...next, speed: 0, parked: vs.parked !== false }
        } else {
          // No server vehicle yet: restore the cruiser from the world session
          // so a reload on this device still finds it where it was parked.
          const sessionVehicle = worldSession.state.city?.vehicle
          if (sessionVehicle) {
            const next = {
              position: [sessionVehicle.position[0], 0, sessionVehicle.position[2]] as [number, number, number],
              yaw: sessionVehicle.yaw,
              speed: 0,
            }
            setSavedCruiserState(next)
            cruiserStateRef.current = {
              vehicle_id: sessionVehicle.vehicleId,
              ...next,
              parked: sessionVehicle.parked,
            }
          }
        }
      })
      .catch(() => {
        setVisitedRooms([])
        const sessionVehicle = worldSession.state.city?.vehicle
        if (sessionVehicle) {
          const next = {
            position: [sessionVehicle.position[0], 0, sessionVehicle.position[2]] as [number, number, number],
            yaw: sessionVehicle.yaw,
            speed: 0,
          }
          setSavedCruiserState(next)
          cruiserStateRef.current = { vehicle_id: sessionVehicle.vehicleId, ...next, parked: sessionVehicle.parked }
        }
      })
      .finally(() => setWorldStateLoaded(true))
  }, [])
  const [harmony, setHarmony] = useState<WorldHarmonyState | null>(null)
  const [commissions, setCommissions] = useState<Commission[]>([])
  const [districtVenues, setDistrictVenues] = useState<DistrictVenue[]>(DISTRICT_VENUES)
  const [lunaWaypoint, setLunaWaypoint] = useState<{ x: number; z: number; label: string } | null>(null)
  const [cityGuideId, setCityGuideId] = useState<string>('')
  const [cityGuideStatus, setCityGuideStatus] = useState<string | null>(null)
  const [mallShops, setMallShops] = useState<MallShopfront[]>([])
  const [activeShopId, setActiveShopId] = useState<string | null>(null)
  const [activeShopProductId, setActiveShopProductId] = useState<string | null>(null)
  const [pendingTryOnProductId, setPendingTryOnProductId] = useState<string | null>(null)
  const [mallState, setMallState] = useState<MallState>(initialMallState)
  const [mallWalletStatus, setMallWalletStatus] = useState<'loading' | 'ready' | 'error'>('loading')
  const [mallWalletError, setMallWalletError] = useState<string | null>(null)
  const [mallWalletAttempt, setMallWalletAttempt] = useState(0)
  const [mallOwnedItems, setMallOwnedItems] = useState<import('../lib/mallApi').MallOwnedItem[]>([])
  const refreshMallOwned = useCallback(async () => {
    try { setMallOwnedItems(await fetchMallOwned()) } catch { /* keep current */ }
  }, [])
  useEffect(() => {
    void refreshMallOwned()
  }, [refreshMallOwned])
  // The gateway owns the wallet so credits and mall stock sync across devices.
  useEffect(() => {
    if (!journeyUserId) {
      setMallState(initialMallState(0))
      setMallWalletStatus('error')
      setMallWalletError('Sign in to use the mall wallet.')
      return
    }
    let cancelled = false
    setMallWalletStatus('loading')
    setMallWalletError(null)
    fetchMallWallet()
      .then(wallet => {
        if (cancelled) return
        setMallState(wallet)
        setMallWalletStatus('ready')
      })
      .catch(error => {
        if (cancelled) return
        setMallState(initialMallState(0))
        setMallWalletStatus('error')
        setMallWalletError(error instanceof Error ? error.message : 'The mall wallet could not be loaded.')
      })
    return () => { cancelled = true }
  }, [journeyUserId, mallWalletAttempt])
  const changeMall = useCallback((next: MallState) => setMallState(next), [])
  const checkoutMall = useCallback(async (lines: CartLine[], idempotencyKey: string) => {
    if (!activeShopId) return { ok: false as const, message: 'No shop is open.' }
    const result = await purchaseMallItems(activeShopId, lines, idempotencyKey)
    if (result.ok) {
      void refreshMallOwned()
      void loadWardrobe()
    }
    return result
  }, [activeShopId, refreshMallOwned, loadWardrobe])
  const retryMallWallet = useCallback(() => setMallWalletAttempt(attempt => attempt + 1), [])
  const [ridingCruiser, setRidingCruiser] = useState(false)
  const [resetCruiserToken, setResetCruiserToken] = useState(0)
  useEffect(() => { if (ridingCruiser) recordJourney({ type: 'cruiser-ridden' }) }, [ridingCruiser, recordJourney])
  const persistCruiserState = useCallback((state?: { vehicle_id: string; position: [number, number, number]; yaw: number; speed: number; parked: boolean } | null) => {
    const payload = state ?? cruiserStateRef.current
    if (!payload) return
    void api('/api/world/state', { method: 'PUT', body: JSON.stringify({ vehicle_state: { ...payload, speed: payload.parked ? 0 : payload.speed } }) }).catch(() => undefined)
  }, [])
  useEffect(() => {
    const flush = () => {
      const payload = cruiserStateRef.current
      if (!payload) return
      const body = JSON.stringify({ vehicle_state: { ...payload, speed: 0, parked: true } })
      try {
        const token = localStorage.getItem('orvyne_token')
        if (token) {
          void fetch('/api/world/state', { method: 'PUT', headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` }, body, keepalive: true })
        }
      } catch {
        /* best-effort only */
      }
    }
    window.addEventListener('pagehide', flush)
    window.addEventListener('beforeunload', flush)
    return () => {
      window.removeEventListener('pagehide', flush)
      window.removeEventListener('beforeunload', flush)
    }
  }, [])
  useEffect(() => {
    if (ridingCruiser) return
    const prev = cruiserStateRef.current
    if (prev && !prev.parked) {
      const next = { ...prev, parked: true, speed: 0 }
      cruiserStateRef.current = next
      setSavedCruiserState({ position: next.position, yaw: next.yaw, speed: 0 })
      persistCruiserState(next)
    }
  }, [ridingCruiser, persistCruiserState])
  const handleCruiserState = useCallback((state: { position: [number, number, number]; yaw: number; speed: number; parked: boolean }) => {
    const next = { vehicle_id: 'personal-cruiser', ...state, speed: state.parked ? 0 : state.speed }
    const prev = cruiserStateRef.current
    const same = !!prev
      && Math.abs(prev.position[0] - next.position[0]) < 0.05
      && Math.abs(prev.position[2] - next.position[2]) < 0.05
      && Math.abs(prev.yaw - next.yaw) < 0.01
      && prev.parked === next.parked
    if (same) return
    cruiserStateRef.current = next
    if (next.parked) {
      setSavedCruiserState({ position: next.position, yaw: next.yaw, speed: 0 })
      persistCruiserState(next)
    }
  }, [persistCruiserState])
  const claimCruiserSession = useCallback(async (position: [number, number, number], yaw: number) => {
    try {
      await api('/api/vehicles/personal-cruiser/session', { method: 'POST', body: JSON.stringify({ vehicle_id: 'personal-cruiser', action: 'enter', position, yaw }) })
      return true
    } catch (e) {
      toast(`Cruiser unavailable: ${errText(e)}`)
      return false
    }
  }, [toast])
  const releaseCruiserSession = useCallback((position: [number, number, number], yaw: number) => {
    void api('/api/vehicles/personal-cruiser/session', { method: 'POST', body: JSON.stringify({ vehicle_id: 'personal-cruiser', action: 'exit', position, yaw }) }).catch(() => undefined)
  }, [])
  const resetCruiser = useCallback(() => {
    const prev = cruiserStateRef.current
    setRidingCruiser(false)
    setResetCruiserToken(token => token + 1)
    const dock = { vehicle_id: 'personal-cruiser', position: [CRUISER_DOCK_POSITION.x, 0, CRUISER_DOCK_POSITION.z] as [number, number, number], yaw: 0, speed: 0, parked: true }
    cruiserStateRef.current = dock
    setSavedCruiserState({ position: dock.position, yaw: 0, speed: 0 })
    persistCruiserState(dock)
    releaseCruiserSession(dock.position, dock.yaw)
    toast('Cruiser reset to dock')
  }, [persistCruiserState, releaseCruiserSession, toast])
  useEffect(() => { if (mode === 'walk') recordJourney({ type: 'home-walked' }) }, [mode, recordJourney])
  useEffect(() => { if (mode === 'walk') setHomeDrawerOpen(false) }, [mode])
  useEffect(() => {
    if (homeConfig === 'empty' || homeConfig === 'error') setHomeDrawerOpen(true)
  }, [homeConfig])
  useEffect(() => {
    if (!homeDrawerOpen && homeDrawerRef.current?.contains(document.activeElement)) {
      homeDrawerToggleRef.current?.focus()
    }
  }, [homeDrawerOpen])
  useEffect(() => {
    const prev = homeDrawerOpen
    if (mode === 'walk') drawerStateBeforeWalkRef.current = prev
    else if (drawerStateBeforeWalkRef.current !== null) {
      const shouldRestore = drawerStateBeforeWalkRef.current || homeConfig === 'empty' || homeConfig === 'error'
      setHomeDrawerOpen(shouldRestore)
      drawerStateBeforeWalkRef.current = null
    }
  }, [mode, homeDrawerOpen, homeConfig])
  const [mallLevel, setMallLevel] = useState<number | null>(null)
  const [mallVisits] = useState(() => createMallVisits())
  const mallInsideRef = useRef(false)
  // The destination currently open over the city (null on the streets/home).
  // Declared here so presence below can hand over to the venue scope.
  const [activeCityDestination, setActiveCityDestination] = useState<string | null>(null)
  // Same deterministic builder ThreeViewer uses for its street network, so a
  // hosted venue cell lands on its real entrance pad.
  const [cityNetworkPlan] = useState(() => buildCityNetwork())
  // Street heading at the doorway, carried into the interior spawn.
  const [venueEntryYaw, setVenueEntryYaw] = useState<number | null>(null)
  const [venueEntryPitch, setVenueEntryPitch] = useState<number | null>(null)
  const [nearCityDestination, setNearCityDestination] = useState<string | null>(null)
  // The streamed-in preview shell is solid on the street: its walls join the
  // player colliders while approaching (entrance gap stays open), and drop
  // out again once the real interior takes over.
  const streetColliders = useMemo<WallCollider[]>(() => {
    if (!nearCityDestination || activeCityDestination) return colliders
    const blueprint = getVenueBlueprint(nearCityDestination)
    const entrance = cityNetworkPlan.entrances.find(entry => entry.destinationId === nearCityDestination)
    if (!blueprint || !entrance) return colliders
    return [...colliders, ...venueShellWorldColliders(blueprint, entrance.position)]
  }, [colliders, nearCityDestination, activeCityDestination, cityNetworkPlan])
  // Whole-world presence: the public city scope is shared by everyone in the
  // neighbourhood, so avatars move together across streets, venues and the mall.
  // Visiting another user's home switches to that host's private home scope.
  // While an interior is open the player belongs to that venue's scope (the
  // explorer publishes it), so the city socket must not keep broadcasting a
  // stale entrance position.
  const hostHomePresence = !visitingHostId && Boolean(currentRoom) && !activeCityDestination && mallLevel === null && Boolean(journeyUserId)
  const presenceScope = visitingHostId ? `home:${visitingHostId}` : hostHomePresence ? `home:${journeyUserId}` : 'city'
  const presenceEnabled = Boolean(visitingHostId) || (Boolean(model) && (mode === 'walk' || mallLevel !== null) && !activeCityDestination)
  const presenceCompanion = useMemo<PresenceCompanion>(() => ({
    name: lunaProfile.name,
    shellColor: lunaProfile.shellColor,
    eyeColor: lunaProfile.eyeColor,
    accentColor: lunaProfile.accentColor,
    accessory: lunaProfile.accessory,
    mode: lunaState.isFollowing ? 'following' : 'waiting',
  }), [lunaProfile, lunaState.isFollowing])
  const {
    players: remotePlayers, messages: socialMessages, connected: presenceConnected,
    selfId: presenceSelfId, activity: sharedActivity, activityError: sharedActivityError,
    sendChat, sendEmote, startActivity, joinActivity, leaveActivity, finishActivity,
    clearActivityError,
  } = usePresence({
    playerRef,
    avatar: presenceAvatar,
    roomId: currentRoom,
    scope: presenceScope,
    enabled: presenceEnabled,
    companion: presenceCompanion,
  })
  const lastSocialIdRef = useRef<string | null>(null)
  useEffect(() => {
    const latest = socialMessages[socialMessages.length - 1]
    if (!latest || latest.id === lastSocialIdRef.current) return
    lastSocialIdRef.current = latest.id
    if (!hud.settings.notifications) return
    if (latest.kind === 'chat') setSocialToast(`${latest.displayName}: ${latest.text}`)
    else if (latest.emote) setSocialToast(`${latest.displayName} ${latest.emote}s`)
  }, [socialMessages, hud.settings.notifications])
  useEffect(() => {
    setLunaWorldZone(mallLevel !== null ? mallZone(mallLevel) : null)
    return () => setLunaWorldZone(null)
  }, [mallLevel])
  const handleMallPresence = useCallback((presence: { inside: boolean; floor: number }) => {
    const wasInside = mallInsideRef.current
    mallInsideRef.current = presence.inside
    setMallLevel(presence.inside ? presence.floor : null)
    if (!presence.inside) {
      if (wasInside) void mallVisits.leave()
      return
    }
    if (!wasInside) void mallVisits.enterMall().catch(() => undefined)
    recordJourney({ type: 'mall-entered' })
    // Server-side progression event, deduplicated per user by the gateway.
    void api('/api/commissions/venue-visit', { method: 'POST', body: JSON.stringify({ venue_id: 'mall-galleria' }) }).catch(() => undefined)
  }, [mallVisits, recordJourney])
  useEffect(() => () => { void mallVisits.leave() }, [mallVisits])
  const vehicleSpeedRef = useRef(0)
  const [missionPassed, setMissionPassed] = useState<{ title: string; reward: string } | null>(null)
  const prevGlobalLevelRef = useRef<number | null>(null)
  const prevHarmonyAvgRef = useRef<number | null>(null)

  const refreshGamification = useCallback(async () => {
    const [progress, nextHarmony, nextCommissions] = await Promise.all([
      api<IdentityProgress>('/api/identity/progress').catch(() => null),
      api<WorldHarmonyState>('/api/world/harmony').catch(() => null),
      api<{ commissions?: Commission[] }>('/api/commissions').catch(() => null),
    ])
    if (progress) {
      const nextLevel = progress.mastery?.global_level ?? 1
      if (prevGlobalLevelRef.current !== null && nextLevel > prevGlobalLevelRef.current) {
        playChime('levelup', !hud.settings.audioEnabled || lunaState.voiceMuted, hud.settings.masterVolume)
        toast(`Lifestyle Mastery Level Up! Now Lv ${nextLevel}`)
      }
      prevGlobalLevelRef.current = nextLevel
      setIdentityProgress(progress)
    }
    if (nextHarmony) {
      const nextAvg = nextHarmony.home_harmony_avg ?? 0
      if (prevHarmonyAvgRef.current !== null && nextAvg > prevHarmonyAvgRef.current) {
        toast(`Room Harmony increased (${nextAvg}/100)`)
      }
      prevHarmonyAvgRef.current = nextAvg
      setHarmony(nextHarmony)
    }
    if (Array.isArray(nextCommissions?.commissions)) setCommissions(nextCommissions.commissions)
  }, [toast])

  useEffect(() => {
    void refreshGamification()
  }, [refreshGamification])

  const selectTitle = useCallback(async (title: string) => {
    try {
      await api('/api/identity/title', { method: 'PUT', body: JSON.stringify({ title }) })
      await refreshGamification()
      toast(`Title equipped: ${title}`)
    } catch (e) {
      toast(`Could not set title: ${errText(e)}`)
    }
  }, [refreshGamification, toast])

  const acceptCommission = useCallback(async (commissionId: string) => {
    try {
      await api(`/api/commissions/${encodeURIComponent(commissionId)}/accept`, { method: 'POST' })
      await refreshGamification()
      toast('Commission accepted')
    } catch (e) {
      toast(`Could not accept commission: ${errText(e)}`)
    }
  }, [refreshGamification, toast])

  const claimCommission = useCallback(async (commissionId: string) => {
    try {
      const target = commissions.find(c => c.commission_id === commissionId)
      await api(`/api/commissions/${encodeURIComponent(commissionId)}/claim`, {
        method: 'POST',
        body: JSON.stringify({ request_id: createRequestId('claim') }),
      })
      await refreshGamification()
      if (target) {
        playChime('mission', !hud.settings.audioEnabled || lunaState.voiceMuted, hud.settings.masterVolume)
        setMissionPassed({ title: target.title, reward: formatCommissionReward(target.rewards) })
        window.setTimeout(() => setMissionPassed(null), 4500)
      }
      toast('Commission reward claimed!')
    } catch (e) {
      toast(`Could not claim reward: ${errText(e)}`)
    }
  }, [commissions, refreshGamification, toast])

  const dismissCommission = useCallback(async (commissionId: string) => {
    try {
      await api(`/api/commissions/${encodeURIComponent(commissionId)}/dismiss`, { method: 'POST' })
      await refreshGamification()
    } catch (e) {
      toast(`Could not dismiss commission: ${errText(e)}`)
    }
  }, [refreshGamification, toast])

  useEffect(() => {
    roomAssignmentsRef.current = roomAssignments
    setRooms(prev => {
      const next = applyRoomAssignments(prev, roomAssignments)
      return next.some((room, i) => room.room_function !== prev[i]?.room_function) ? next : prev
    })
    const hit = Object.entries(roomAssignments).find(([, fn]) => /wardrobe/i.test(String(fn)))
    setWardrobeRoomId(hit ? hit[0] : null)
  }, [roomAssignments])

  useEffect(() => {
    if (!worldStateLoaded) return
    if (visitingHostIdRef.current) return
    const timer = window.setTimeout(() => {
      api('/api/world/state', {
        method: 'PUT',
        body: JSON.stringify({
          visited_rooms: visitedRooms, weather, time_of_day: worldHour, season, wind,
          door_states: doorStates, window_states: windowStates,
          vehicle_state: cruiserStateRef.current ?? undefined,
          npc_destinations: npcDestinations,
        }),
      }).catch(() => setWorldNote('World state could not be saved'))
    }, 350)
    return () => window.clearTimeout(timer)
  }, [visitedRooms, weather, worldHour, season, wind, doorStates, windowStates, npcDestinations, worldStateLoaded, savedCruiserState])

  const npcHour = Math.round(worldHour * 24)
  useEffect(() => {
    if (!worldStateLoaded) return
    let active = true
    api<{ npcs?: WorldNpc[] }>(`/api/npcs?hour=${encodeURIComponent(String(npcHour))}`)
      .then(data => { if (active) setNpcList(Array.isArray(data?.npcs) ? data.npcs : []) })
      .catch(() => { if (active) setNpcList([]) })
    return () => { active = false }
  }, [npcHour, worldStateLoaded])

  const npcPresences = useMemo<NpcPresence[]>(() => npcList.flatMap(npc => {
    // Schedules are authored with canonical room labels; match a real room when possible,
    // and use the first validated room if this floor plan has no such label.
    const room = rooms.find(candidate => candidate.room_id === npc.room_id) ?? rooms[0]
    if (!room) return []
    const offsetX = Number(npc.offset?.[0]) || 0
    const offsetY = Number(npc.offset?.[1]) || 0
    const offsetZ = Number(npc.offset?.[2]) || 0
    const live = npcNavigation[npc.npc_id]
    const destinationId = npcDestinations[npc.npc_id]
    // Shop duties only run while the inhabitant is actually posted to a shop:
    // a street boutique or a commercial catalogue venue. At home they simply
    // follow their residential schedule.
    const postedToShop = typeof destinationId === 'string' && destinationId.length > 0
      && (destinationId.startsWith('street-shop-') || findDestination(destinationId)?.category === 'commercial')
    return [{
      npc_id: npc.npc_id,
      name: npc.name,
      role: npc.role,
      color: npc.color,
      room_id: room.room_id,
      activity: npc.activity,
      dialogue: npc.dialogue,
      enabled: npc.enabled,
      history: npc.history ?? [],
      target: [offsetX, offsetY || room.elevation || 0, offsetZ] as [number, number, number],
      position: live?.position as [number, number, number] | undefined,
      destination_id: destinationId,
      ...(postedToShop && npc.shop_role ? {
        shop_assignment: destinationId,
        shop_role: npc.shop_role as NpcPresence['shop_role'],
        shop_hours: npc.shop_hours ?? undefined,
      } : {}),
    }]
  }), [npcList, rooms, npcDestinations, npcNavigation])

  const npcOverviewList = useMemo(() => npcList.map(npc => ({
    ...npc,
    destination_id: npcDestinations[npc.npc_id],
    navigation: npcNavigation[npc.npc_id],
  })), [npcList, npcDestinations, npcNavigation])

  const equippedGarment = useMemo(
    () => avatarOutfit.find(item => item.source === 'wya' && item.item_id === selectedGarmentId) ?? null,
    [avatarOutfit, selectedGarmentId],
  )
  const wornJewellery = useMemo(
    () => avatarOutfit.find(item => item.source === 'velaris') ?? null,
    [avatarOutfit],
  )

  const ownedJewellery = useMemo(
    () => mallOwnedItems
      .filter(item => item.destination === 'velaris' || item.category === 'jewellery')
      .map(item => ({ ...item, color: item.colors?.[0] })),
    [mallOwnedItems],
  )
  const viewerOutfit = useMemo<AvatarOutfitPiece[]>(() => avatarOutfitPieces(avatarOutfit), [avatarOutfit])

  const assignRoomFunction = useCallback(async (roomId: string, fn: string | null) => {
    const normalized = normalizeRoomFunction(fn)
    try {
      if (normalized) {
        await api('/api/integrate/assign-room-function', {
          method: 'POST',
          body: JSON.stringify({ room_id: roomId, function: normalized }),
        })
      } else {
        await api(`/api/integrate/room-assignments/${encodeURIComponent(roomId)}`, { method: 'DELETE' })
      }
      const nextAssignments = { ...roomAssignmentsRef.current }
      if (normalized) nextAssignments[roomId] = normalized
      else delete nextAssignments[roomId]
      roomAssignmentsRef.current = nextAssignments
      setRoomAssignments(nextAssignments)
      setRooms(prev => applyRoomAssignments(prev, nextAssignments))
      setWorldNote(null)
      toast(normalized ? `Room function set to ${normalized}` : 'Room function cleared')
    } catch (e) {
      toast(`Room function could not be saved: ${errText(e)}`)
    }
  }, [toast])

  const changeWeather = useCallback((next: Weather) => {
    setWeather(next)
    setWorldNote(null)
  }, [])

  const changeSeason = useCallback((next: WorldSeason) => {
    setSeason(next)
    setWorldNote(null)
  }, [])

  const changeWind = useCallback((next: number) => {
    setWind(Math.min(1, Math.max(0, next)))
    setWorldNote(null)
  }, [])

  const setDoor = useCallback(async (roomId: string, open: boolean) => {
    if (visitingHostIdRef.current) return toast('Visitor mode: cannot change host door/window state')
    try {
      const result = await api<{ states?: Record<string, boolean> }>(
        `/api/room/interact/${encodeURIComponent(roomId)}/${open ? 'open' : 'close'}`, { method: 'POST' },
      )
      if (result?.states) setDoorStates(result.states)
      setWorldNote(null)
    } catch (e) {
      toast(`Door state could not be saved: ${errText(e)}`)
    }
  }, [toast])

  const toggleWindow = useCallback(async (roomId: string) => {
    if (visitingHostIdRef.current) return toast('Visitor mode: cannot change host door/window state')
    try {
      const result = await api<{ states?: Record<string, boolean> }>(
        `/api/room/window/toggle/${encodeURIComponent(roomId)}`, { method: 'POST' },
      )
      if (result?.states) setWindowStates(result.states)
      setWorldNote(null)
    } catch (e) {
      toast(`Window state could not be saved: ${errText(e)}`)
    }
  }, [toast])

  const talkToNpc = useCallback(async (npcId: string) => {
    const npc = npcList.find(candidate => candidate.npc_id === npcId)
    if (npc && !npc.enabled) {
      setNpcDialogue(`${npc.name} is not present right now.`)
      setActiveNpcId(null)
      return
    }
    setActiveNpcId(npcId)
    try {
      const lunaNearby = lunaState.isFollowing ? '&luna_present=true' : ''
      const result = await api<{ reply?: string; name?: string; tier?: string }>(
        `/api/npcs/${encodeURIComponent(npcId)}/interact?hour=${encodeURIComponent(String(npcHour))}${lunaNearby}`,
        { method: 'POST' },
      )
      const label = result?.name || npc?.name || 'Neighbour'
      const tier = result?.tier ? ` · ${result.tier.charAt(0).toUpperCase()}${result.tier.slice(1)}` : ''
      setNpcDialogue(`${label}${tier}: ${result?.reply ?? 'They have nothing to say right now.'}`)
      recordJourney({ type: 'npc-talked' })
      const [progress, npcs] = await Promise.all([
        api<IdentityProgress>('/api/identity/progress').catch(() => null),
        api<{ npcs?: WorldNpc[] }>(`/api/npcs?hour=${encodeURIComponent(String(npcHour))}`).catch(() => null),
      ])
      if (progress) setIdentityProgress(progress)
      if (Array.isArray(npcs?.npcs)) setNpcList(npcs.npcs)
    } catch (e) {
      setNpcDialogue(`Conversation unavailable: ${errText(e)}`)
      setActiveNpcId(null)
    }
  }, [npcHour, npcList, recordJourney, lunaState.isFollowing])

  const forgetNpc = useCallback(async (npcId: string) => {
    try {
      await api(`/api/npcs/${encodeURIComponent(npcId)}/relationship`, { method: 'DELETE' })
      setNpcDialogue('I have forgotten our previous chats.')
      setActiveNpcId(null)
      const npcs = await api<{ npcs?: WorldNpc[] }>(`/api/npcs?hour=${encodeURIComponent(String(npcHour))}`).catch(() => null)
      if (Array.isArray(npcs?.npcs)) setNpcList(npcs.npcs)
    } catch (e) {
      toast(`Conversation history could not be cleared: ${errText(e)}`)
    }
  }, [npcHour, toast])

  const pickNpc = useCallback((npcId: string | null) => {
    if (!npcId) return
    if (hud.panel !== 'world') hud.togglePanel('world')
    void talkToNpc(npcId)
  }, [hud.panel, hud.togglePanel, talkToNpc])

  const toggleNpc = useCallback(async (npcId: string, enabled: boolean) => {
    setNpcList(previous => previous.map(npc => npc.npc_id === npcId ? { ...npc, enabled } : npc))
    try {
      await api(`/api/npcs/${encodeURIComponent(npcId)}`, { method: 'PUT', body: JSON.stringify({ enabled }) })
    } catch (e) {
      setNpcList(previous => previous.map(npc => npc.npc_id === npcId ? { ...npc, enabled: !enabled } : npc))
      toast(`Inhabitant preference could not be saved: ${errText(e)}`)
    }
  }, [toast])

  const syncWardrobe3d = useCallback(async () => {
    try {
      setWardrobeLoading(true)
      const result = await api<{ count?: number }>('/api/wardrobe/3d/sync', { method: 'POST' })
      await loadWardrobe()
      toast(`3D wardrobe updated: ${result?.count ?? 0} garment${result?.count === 1 ? '' : 's'}`)
    } catch (e) {
      setRepresentationNote(`3D wardrobe sync unavailable: ${errText(e)}`)
    } finally {
      setWardrobeLoading(false)
    }
  }, [loadWardrobe, toast])

  const loadCollections = useCallback(async () => {
    setCollectionsBusy(true)
    setCollectionsError(null)
    try {
      const data = await api<{ collections?: unknown[] }>('/api/collections')
      setCollections((data?.collections ?? []).map(normalizeCollectionSummary).filter((item): item is CollectionSummary => !!item))
    } catch (e) {
      setCollectionsError(`Saved spaces could not be loaded: ${errText(e)}`)
    } finally {
      setCollectionsBusy(false)
    }
  }, [])

  const saveCollection = useCallback(async () => {
    const name = collectionName.trim()
    if (!name || collectionsBusy) return
    setCollectionsBusy(true)
    setCollectionsError(null)
    try {
      const payload = snapshotCollection({
        furniture: furnitureRef.current,
        slots: hud.inventory,
        storage: hud.storage,
        roomAssignments: roomAssignmentsRef.current,
        visitedRooms,
        weather,
      })
      await api('/api/collections', { method: 'POST', body: JSON.stringify({ name, payload }) })
      setCollectionName('')
      await loadCollections()
      toast(`Saved space: ${name}`)
    } catch (e) {
      setCollectionsError(`Space could not be saved: ${errText(e)}`)
    } finally {
      setCollectionsBusy(false)
    }
  }, [collectionName, collectionsBusy, hud.inventory, hud.storage, loadCollections, toast, visitedRooms, weather])

  const confirmPendingCollection = useCallback(async () => {
    if (!pendingCollection || collectionsBusy) return
    const { collection_id: id, action } = pendingCollection
    setCollectionsBusy(true)
    setCollectionsError(null)
    try {
      if (action === 'delete') {
        await api(`/api/collections/${encodeURIComponent(id)}`, { method: 'DELETE' })
        await loadCollections()
        toast('Saved space deleted')
      } else {
        const data = await api<{ payload?: unknown }>(`/api/collections/${encodeURIComponent(id)}/restore`, { method: 'POST' })
        const payload = normalizeCollectionPayload(data?.payload)
        if (!payload) throw new Error('The saved snapshot could not be read')
        const restoredFurniture = payload.furniture.map(saved => {
          const item = createFurniture(
            saved.furniture_type,
            [saved.position_x, saved.position_y, saved.position_z],
            saved.room_id,
            saved.furniture_id,
            Number.isFinite(saved.rotation_y) ? saved.rotation_y : 0,
          )
          return item
        })
        furnitureRef.current = [
          ...furnitureRef.current.filter(item => !item.id.startsWith('user-')),
          ...restoredFurniture,
        ]
        setFurniture(furnitureRef.current)
        setSelectedFurnitureId(null)
        setUndoAvailable(false)
        hud.replaceInventory(payload.slots, payload.storage)
        setInventorySaveStatus('Saved')
        roomAssignmentsRef.current = payload.room_assignments
        setRoomAssignments(payload.room_assignments)
        setVisitedRooms(normaliseVisitedRooms(payload.visited_rooms))
        setWeather(payload.weather)
        toast('Saved space restored')
      }
      setPendingCollection(null)
    } catch (e) {
      setCollectionsError(`Saved space could not be ${action === 'delete' ? 'deleted' : 'restored'}: ${errText(e)}`)
    } finally {
      setCollectionsBusy(false)
    }
  }, [collectionsBusy, hud, loadCollections, pendingCollection, toast])

  useEffect(() => {
    if (hud.panel !== 'creations') return
    void loadCollections()
  }, [hud.panel, loadCollections])

  const loadCaptures = useCallback(async () => {
    setCapturesBusy(true)
    setCapturesError(null)
    try {
      const data = await api<{ captures?: unknown[] }>('/api/captures')
      setCaptures((data?.captures ?? []).map(normalizeCaptureSummary).filter((item): item is CaptureSummary => !!item))
    } catch (e) {
      setCapturesError(`Gallery could not be loaded: ${errText(e)}`)
    } finally {
      setCapturesBusy(false)
    }
  }, [])

  const saveCapture = useCallback(async () => {
    const capture = captureViewerRef.current
    if (!capture || capturesBusy) return
    setCapturesBusy(true)
    setCapturesError(null)
    try {
      const dataUrl = capture()
      if (!dataUrl || !dataUrl.startsWith('data:image/png;base64,') || dataUrl.length > 3_000_000) {
        throw new Error('The 3D view could not be captured')
      }
      const name = normalizeCaptureName(captureName, `View in ${currentRoom || 'your home'}`)
      await api('/api/captures', {
        method: 'POST',
        body: JSON.stringify({
          name,
          room_id: currentRoom,
          data_url: dataUrl,
          viewpoint: captureViewpoint({
            mode, perspective, roomId: currentRoom, position: playerRef.current.position,
          }),
        }),
      })
      setCaptureName('')
      await loadCaptures()
      toast(`Captured: ${name}`)
    } catch (e) {
      setCapturesError(`Capture could not be saved: ${errText(e)}`)
    } finally {
      setCapturesBusy(false)
    }
  }, [captureName, capturesBusy, currentRoom, loadCaptures, mode, perspective, toast])

  const confirmCaptureDeletion = useCallback(async () => {
    if (!pendingCaptureDelete || capturesBusy) return
    setCapturesBusy(true)
    setCapturesError(null)
    try {
      await api(`/api/captures/${encodeURIComponent(pendingCaptureDelete)}`, { method: 'DELETE' })
      await loadCaptures()
      setPendingCaptureDelete(null)
      toast('Capture deleted')
    } catch (e) {
      setCapturesError(`Capture could not be deleted: ${errText(e)}`)
    } finally {
      setCapturesBusy(false)
    }
  }, [capturesBusy, loadCaptures, pendingCaptureDelete, toast])

  useEffect(() => {
    if (hud.panel !== 'gallery') return
    void loadCaptures()
  }, [hud.panel, loadCaptures])

  const [streetVisits] = useState(() => createStreetVisits())
  const [streetVenuePresence, setStreetVenuePresence] = useState<string | null>(null)
  // A street visit lasts as long as its panel is open.
  useEffect(() => {
    if (
      hud.activeStation !== 'fitting-room'
      && hud.activeStation !== 'display case'
      && hud.activeStation !== 'decorative workshop'
    ) void streetVisits.leave()
  }, [hud.activeStation, streetVisits])
  // Walking back out of a venue interior ends the visit even if no panel was opened.
  useEffect(() => {
    if (streetVenuePresence !== null || hud.activeStation !== null) return
    const active = streetVisits.runtime.state.destinationId
    if (active && streetVisits.runtime.registry.has(active)) void streetVisits.leave()
  }, [streetVenuePresence, hud.activeStation, streetVisits])
  useEffect(() => () => { void streetVisits.leave() }, [streetVisits])

  // City destinations run on the shared world runtime and render their real
  // interior in-place, so the city (and the player's cruiser) never unmount.
  const [studioVisits] = useState(() => createStudioVisits())
  useEffect(() => () => { void studioVisits.leave() }, [studioVisits])

  // A reload is not a transition: if the last session ended inside an
  // interior, come back there. The saved city snapshot is used on exit.
  const resumedRef = useRef(false)
  useEffect(() => {
    if (resumedRef.current) return
    resumedRef.current = true
    if (!worldSession.restore()) return
    const destinationId = resumeDestination(worldSession.state)
    if (!destinationId) return
    setActiveCityDestination(destinationId)
    void studioVisits.enter(destinationId).catch(() => undefined)
  }, [studioVisits])

  const enterCityDestination = useCallback((destinationId: string) => {
    const destination = findDestination(destinationId)
    if (!destination) return
    // The interior takes over the screen; close any city panel so nothing
    // stays open behind it and re-appears stale on exit.
    hud.closeStation()
    hud.closePanel()
    setActiveShopId(null)
    worldSession.saveCity(captureCitySnapshot(playerRef.current, cruiserStateRef.current, ridingCruiser))
    worldSession.saveIdentity({
      avatar: presenceAvatar,
      companion: { id: 'luna', following: lunaState.isFollowing, battery: lunaState.battery },
    })
    worldSession.enterDestination(destination.id)
    setVenueEntryYaw(playerRef.current.yaw)
    setVenueEntryPitch(playerRef.current.pitch)
    rememberVenue(destination.id)
    setActiveCityDestination(destination.id)
    void studioVisits.enter(destination.id).catch(() => undefined)
    toast(`Entering ${destination.name}`)
  }, [hud, playerRef, ridingCruiser, presenceAvatar, lunaState.isFollowing, lunaState.battery, studioVisits, toast, rememberVenue])

  const performLeaveCityDestination = useCallback(() => {
    const restored = worldSession.exitDestination()
    void studioVisits.leave().catch(() => undefined)
    setActiveCityDestination(null)
    if (!restored) return
    const player = playerRef.current
    player.position.set(restored.position[0], restored.position[1], restored.position[2])
    player.yaw = restored.yaw
    player.pitch = restored.pitch ?? player.pitch
    player.velocityY = 0
    // The city stays mounted behind the interior; restore the cruiser and
    // whether we were driving it so walking and driving resume identically.
    if (restored.vehicle) {
      // Mark it unparked before the riding effect runs, otherwise leaving on
      // foot docks a cruiser that was simply parked where it was.
      cruiserStateRef.current = {
        vehicle_id: restored.vehicle.vehicleId,
        position: [restored.vehicle.position[0], restored.vehicle.position[1], restored.vehicle.position[2]],
        yaw: restored.vehicle.yaw,
        speed: restored.vehicle.speed,
        parked: restored.vehicle.riding ? restored.vehicle.parked : false,
      }
      setRidingCruiser(restored.vehicle.riding)
    } else {
      setRidingCruiser(false)
    }
  }, [playerRef, studioVisits])

  // Exit fade: mirror of the entry fade-in. The interior stays mounted for a
  // beat while it fades, then the streets resume underneath — no hard cut.
  // Travelling mid-fade cancels the pending exit.
  const [venueLeaving, setVenueLeaving] = useState(false)
  const leaveTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null)
  const leaveCityDestination = useCallback(() => {
    if (leaveTimerRef.current) return
    setVenueLeaving(true)
    leaveTimerRef.current = setTimeout(() => {
      leaveTimerRef.current = null
      setVenueLeaving(false)
      performLeaveCityDestination()
    }, 350)
  }, [performLeaveCityDestination])

  const travelCityDestination = useCallback((destinationId: string) => {
    if (leaveTimerRef.current) {
      clearTimeout(leaveTimerRef.current)
      leaveTimerRef.current = null
      setVenueLeaving(false)
    }
    if (!findDestination(destinationId)) return
    try {
      worldSession.travelDestination(destinationId)
    } catch {
      return
    }
    setActiveCityDestination(destinationId)
    void studioVisits.enter(destinationId).catch(() => undefined)
    toast(`Travelling to ${findDestination(destinationId)?.name ?? 'destination'}`)
  }, [studioVisits, toast])

  // The home studio drawer sits above the world canvas; while an interior is
  // the active view it would cover the venue, so tuck it away and restore it
  // when the player walks back out.
  const drawerBeforeDestinationRef = useRef<boolean | null>(null)
  useEffect(() => {
    if (activeCityDestination) {
      if (drawerBeforeDestinationRef.current === null) drawerBeforeDestinationRef.current = homeDrawerOpen
      setHomeDrawerOpen(false)
      return
    }
    if (drawerBeforeDestinationRef.current !== null) {
      setHomeDrawerOpen(drawerBeforeDestinationRef.current)
      drawerBeforeDestinationRef.current = null
    }
    // Deliberately keyed on the destination: reading homeDrawerOpen here would
    // immediately undo the player's own toggle.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeCityDestination])

  useEffect(() => {
    if (hud.activeStation === 'wardrobe' || hud.activeStation === 'fitting-room') void loadWardrobe()
  }, [hud.activeStation, loadWardrobe])

  useEffect(() => {
    if (!pendingTryOnProductId) return
    const mallId = `mall:${pendingTryOnProductId}`
    const existing = (wardrobeItems ?? []).find(item => String((item as any).mall_product_id ?? item.item_id) === pendingTryOnProductId || item.item_id === mallId)
    if (existing) {
      selectGarment(existing.item_id)
      setPendingTryOnProductId(null)
      toast(`Selected ${existing.name ?? 'product'} for TryOn preview.`)
      return
    }
    {
      const p = (MALL_PRODUCTS as any[]).find((x: any) => x.id === pendingTryOnProductId)
      if (p) {
        const synthetic: any = {
          item_id: mallId,
          name: p.name,
          category: p.subcategory || p.category || 'clothing',
          color: p.colors?.[0],
          image_url: p.image,
          brand: p.storeId.replace('mall-','').replace(/-/g,' '),
          source: 'mall_preview',
          mall_product_id: p.id,
        }
        setWardrobeItems(prev => {
          const list = prev ?? []
          if (list.some(i => i.item_id === mallId)) return list
          return [synthetic, ...list]
        })
        selectGarment(mallId)
        setPendingTryOnProductId(null)
        toast(`Previewing ${p.name}. Buy it in the shop to keep it in your wardrobe.`)
      }
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pendingTryOnProductId])

  const selectGarment = useCallback((id: string | null) => {
    selectedGarmentIdRef.current = id
    setSelectedGarmentId(id)
    setScanResult(null)
    setTryOnImage(null)
    setTryOnState('idle')
    setTryOnNote(null)
  }, [])

  const loadVelarisTrends = useCallback(async () => {
    setVelarisTrendsLoading(true)
    setVelarisTrendsError(null)
    try {
      const result = await api('/api/jewellery/designs')
      setVelarisTrendsList(velarisTrends(result))
    } catch (e) {
      setVelarisTrendsList(null)
      setVelarisTrendsError(`VELARIS trends unavailable: ${errText(e)}`)
    } finally {
      setVelarisTrendsLoading(false)
    }
  }, [])

  useEffect(() => {
    if (hud.activeStation === 'display case' && velarisTrendsList === null && !velarisTrendsLoading && !velarisTrendsError) {
      void loadVelarisTrends()
    }
  }, [hud.activeStation, loadVelarisTrends, velarisTrendsError, velarisTrendsList, velarisTrendsLoading])

  useEffect(() => {
    selectedGarmentIdRef.current = selectedGarmentId
  }, [selectedGarmentId])

  const updateVelarisForm = useCallback((field: keyof VelarisFormValues, value: string) => {
    setVelarisForm(previous => ({ ...previous, [field]: value }))
  }, [])

  const loadSavedLooks = useCallback(async () => {
    setSavedLooksLoading(true)
    setSavedLooksNote(null)
    try {
      const data = await api<{ success?: boolean; looks?: SavedLook[] }>('/api/integrate/looks')
      setSavedLooks(Array.isArray(data?.looks) ? data.looks : [])
    } catch (e) {
      setSavedLooks(null)
      setSavedLooksNote(`Saved looks unavailable: ${errText(e)}`)
    } finally {
      setSavedLooksLoading(false)
    }
  }, [])

  useEffect(() => {
    void loadSavedLooks()
  }, [loadSavedLooks])

  // Build the wardrobe unit inside the chosen room whenever the home or the items change.
  useEffect(() => {
    if (!model || !wardrobeItems?.length || !rooms.length) return
    const room = chooseWardrobeRoom(rooms, wardrobeRoomId ? { [wardrobeRoomId]: 'wardrobe' } : {})
    if (!room?.center) return
    const unit = buildWardrobeUnit(wardrobeItems, Math.max(1.2, (room.width ?? 3.5) - 0.5))
    const frontCollider = placeWardrobeUnit(unit, room, 0.12, portals)
    model.add(unit.group)
    wardrobeUnitRef.current = unit
    setColliders([...baseColliders.current, frontCollider])
    return () => {
      model.remove(unit.group)
      unit.dispose()
      wardrobeUnitRef.current = null
      setColliders(baseColliders.current)
    }
  }, [model, rooms, portals, wardrobeItems, wardrobeRoomId])

  useEffect(() => {
    wardrobeUnitRef.current?.select(selectedGarmentId)
  }, [selectedGarmentId, model, rooms, wardrobeItems, wardrobeRoomId])

  const selectedGarment = wardrobeItems?.find(i => i.item_id === selectedGarmentId) ?? null

  const wearSelectedGarment = useCallback((item: WardrobeItem) => {
    onEquipOutfit(wyaGarmentToOutfitItem(item))
    recordGarmentWear(item.item_id)
    toast(`Wearing ${item.name ?? item.item_id}`)
  }, [onEquipOutfit, toast, recordGarmentWear])

  const wearVelarisDesign = useCallback(() => {
    if (!velarisDesign) return toast('Generate a VELARIS design before wearing it')
    onEquipOutfit(velarisDesignToOutfitItem(velarisDesign))
    recordGarmentWear(velarisDesign.id || velarisDesign.name || 'velaris-design')
    toast(`Wearing ${velarisDesign.name ?? 'VELARIS jewellery'}`)
  }, [onEquipOutfit, toast, velarisDesign, recordGarmentWear])

  const toDataUrl = async (url: string): Promise<string> => {
    if (url.startsWith('data:')) return url
    const blob = await (await fetch(url)).blob()
    return await new Promise<string>((resolve, reject) => {
      const r = new FileReader()
      r.onload = () => resolve(String(r.result))
      r.onerror = () => reject(new Error('Could not read the garment photo'))
      r.readAsDataURL(blob)
    })
  }

  const scanGarment = async (item: WardrobeItem) => {
    if (!item.image_url) return toast('This item has no photo to classify')
    try {
      const res = await api('/api/wardrobe/fabric-scan', { method: 'POST', body: JSON.stringify({ image: await toDataUrl(item.image_url) }) })
      setScanResult(res?.classification ?? null)
    } catch (e) {
      toast(`Fabric scan failed: ${errText(e)}`)
    }
  }

  const generateTryOnPreview = useCallback(async (item: WardrobeItem) => {
    if (tryOnInFlightRef.current) return
    if (!item.image_url) {
      setTryOnNote('This garment has no photo, so TryOn cannot generate a preview.')
      return
    }
    tryOnInFlightRef.current = true
    setTryOnState('generating')
    setTryOnNote(null)
    setTryOnImage(null)
    try {
      const result = await api<{ url?: unknown }>('/api/tryon/generate', {
        method: 'POST',
        body: JSON.stringify({ garment_image_url: item.image_url, category: tryOnCategory(item) }),
      })
      if (selectedGarmentIdRef.current !== item.item_id) return
      const url = typeof result?.url === 'string' && result.url ? result.url : null
      if (!url) {
        setTryOnNote('TryOn returned no preview URL.')
        setTryOnState('idle')
        return
      }
      if (selectedGarmentIdRef.current !== item.item_id) return
      setTryOnImage(url)
      setTryOnState('ready')
      setTryOnLooks(prev => addCompareLook(prev, { itemId: item.item_id, name: item.name ?? item.item_id, url }))
      streetVisits.notifyGarmentTried({ itemId: item.item_id, name: item.name ?? item.item_id })
    } catch (e) {
      if (selectedGarmentIdRef.current !== item.item_id) return
      setTryOnNote(`TryOn preview failed: ${errText(e)}`)
      setTryOnState('idle')
    } finally {
      tryOnInFlightRef.current = false
    }
  }, [streetVisits])

  const removeTryOnLook = useCallback((itemId: string) => {
    setTryOnLooks(prev => removeCompareLook(prev, itemId))
  }, [])

  const markTryOnPreviewUnavailable = useCallback(() => {
    const failedId = selectedGarmentIdRef.current
    if (failedId) setTryOnLooks(prev => removeCompareLook(prev, failedId))
    setTryOnImage(null)
    setTryOnNote('This TryOn preview URL is no longer available. Generate a new preview.')
    setTryOnState('unavailable')
  }, [])

  const makeWardrobeRoom = () => {
    if (visitingHostIdRef.current) return toast('Visitor mode: cannot change host room settings')
    if (!currentRoom) return toast('Pick a room first')
    api('/api/integrate/assign-room-function', { method: 'POST', body: JSON.stringify({ room_id: currentRoom, function: 'wardrobe' }) })
      .then(() => {
        setWardrobeRoomId(currentRoom)
        toast('This room is now your wardrobe room')
      })
      .catch(e => toast(`Could not save: ${errText(e)}`))
  }

  // ── Furniture persistence (gateway is the source of truth) ────────────────
  const saveFurnitureItem = useCallback(async (item: FurnitureItem) => {
    if (visitingHostIdRef.current) {
      toast('Visitor mode: furniture changes are not saved to this host home.')
      return false
    }
    try {
      const headers: Record<string, string> = {}
      if (visitingHostIdRef.current) headers['X-Visit-Host-Id'] = visitingHostIdRef.current
      await api('/api/furniture/save', {
        method: 'POST',
        headers: Object.keys(headers).length ? headers : undefined,
        body: JSON.stringify({
          furniture_id: item.id,
          furniture_type: item.type,
          room_id: item.roomId || 'free',
          position_x: item.mesh.position.x,
          position_y: item.mesh.position.y,
          position_z: item.mesh.position.z,
          rotation_y: item.mesh.rotation.y,
          world_state: { placed_by_user: true, ...(item.worldState ?? {}) },
        }),
      })
      void refreshGamification()
      return true
    } catch (e) {
      toast(`Furniture could not be saved: ${errText(e)}`)
      return false
    }
  }, [toast])

  const restoreFurniture = useCallback(async (): Promise<FurnitureItem[]> => {
    try {
      const headers: Record<string, string> = {}
      if (visitingHostIdRef.current) headers['X-Visit-Host-Id'] = visitingHostIdRef.current
      const data = await api<{ furniture?: any[] }>('/api/furniture/restore', { headers })
      const out: FurnitureItem[] = []
      const seen = new Set(furnitureRef.current.map(f => f.id))
      for (const saved of data?.furniture ?? []) {
        const type = String(saved?.furniture_type ?? '') as FurnitureType
        const id = String(saved?.furniture_id ?? '')
        const pos = saved?.position ?? {}
        if (!Object.prototype.hasOwnProperty.call(FURNITURE_SPECS, type)) continue
        if (saved?.world_state?.placed_by_user !== true || !id.startsWith('user-') || seen.has(id)) continue
        if (![pos.x, pos.y, pos.z].every((n: unknown) => typeof n === 'number' && Number.isFinite(n))) continue
        const item = createFurniture(type, [pos.x, pos.y, pos.z], String(saved.room_id ?? 'free'), id, Number.isFinite(saved.rotation_y) ? saved.rotation_y : 0)
        if (saved?.world_state && typeof saved.world_state === 'object') {
          item.worldState = saved.world_state
        }
        seen.add(id)
        out.push(item)
      }
      return out
    } catch (e) {
      setFurnitureNote(`Saved furniture could not be loaded: ${errText(e)}`)
      return []
    }
  }, [])

  const inventoryLoadStartedRef = useRef(false)
  // Never PUT a local fallback over the server copy: if the initial GET fails,
  // saving stays disabled until the server can be read again.
  const inventorySyncRef = useRef<'pending' | 'ready' | 'blocked'>('pending')
  // Advanced during render whenever the hotbar or storage content changes, so
  // a slow initial GET can never overwrite an edit made while it was in flight.
  const inventoryRevisionRef = useRef({ revision: 0, content: '' })
  const inventoryBlockedRevisionRef = useRef<number | null>(null)
  inventoryRevisionRef.current = nextInventoryRevision(
    inventoryRevisionRef.current,
    JSON.stringify({ slots: hud.inventory, storage: hud.storage }),
  )

  useEffect(() => {
    if (inventoryLoadStartedRef.current) return
    inventoryLoadStartedRef.current = true
    let retryTimer: number | undefined
    const load = () => {
      const requestRevision = inventoryRevisionRef.current.revision
      api<{ saved?: boolean; slots?: unknown; storage?: unknown }>('/api/inventory/state')
        .then(data => {
          // The user may have edited the hotbar before this response arrived;
          // applying the server snapshot then would silently undo their edit.
          const blockedRevision = inventoryBlockedRevisionRef.current
          const editedAfterFallback = inventorySyncRef.current === 'blocked'
            && blockedRevision !== null
            && blockedRevision !== inventoryRevisionRef.current.revision
          if (editedAfterFallback || !shouldApplyServerInventory({ requestRevision, currentRevision: inventoryRevisionRef.current.revision })) {
            inventorySyncRef.current = 'ready'
            setInventorySaveStatus('Saved')
            return
          }
          if (data?.saved) hud.replaceInventory(data.slots, data.storage)
          else hud.replaceInventory(starterInventory(), emptySlots(STORAGE_SIZE))
          inventorySyncRef.current = 'ready'
          setInventorySaveStatus('Saved')
        })
        .catch(() => {
          if (inventorySyncRef.current !== 'blocked') {
            if (shouldApplyServerInventory({ requestRevision, currentRevision: inventoryRevisionRef.current.revision })) {
              hud.replaceInventory(starterInventory(), emptySlots(STORAGE_SIZE))
            }
            inventorySyncRef.current = 'blocked'
            inventoryBlockedRevisionRef.current = inventoryRevisionRef.current.revision
          }
          setInventorySaveStatus('Local only')
          retryTimer = window.setTimeout(load, 15000)
        })
    }
    load()
    return () => { if (retryTimer) window.clearTimeout(retryTimer) }
  }, [hud.replaceInventory])

  useEffect(() => {
    if (!hud.inventoryLoaded || inventorySyncRef.current !== 'ready') return
    if (visitingHostIdRef.current) { setInventorySaveStatus('Visitor mode'); return }
    setInventorySaveStatus('Saving…')
    const timer = window.setTimeout(() => {
      const headers: Record<string, string> = {}
      if (visitingHostIdRef.current) headers['X-Visit-Host-Id'] = visitingHostIdRef.current
      api('/api/inventory/state', {
        method: 'PUT',
        headers: Object.keys(headers).length ? headers : undefined,
        body: JSON.stringify({ slots: hud.inventory, storage: hud.storage }),
      })
        .then(() => setInventorySaveStatus('Saved'))
        .catch(() => setInventorySaveStatus('Not saved'))
    }, 350)
    return () => window.clearTimeout(timer)
  }, [hud.inventory, hud.storage, hud.inventoryLoaded])

  const craftingLoadedRef = useRef(false)
  const craftingSyncKeyRef = useRef('')
  const craftingNoticeTimerRef = useRef<number | null>(null)

  const noticeCrafting = useCallback((text: string) => {
    setCraftingMessage(text)
    if (craftingNoticeTimerRef.current !== null) window.clearTimeout(craftingNoticeTimerRef.current)
    craftingNoticeTimerRef.current = window.setTimeout(() => setCraftingMessage(null), 5000)
  }, [])

  const applyCraftingInventory = useCallback((inventory: { slots?: unknown; storage?: unknown } | undefined) => {
    if (inventory && Array.isArray(inventory.slots) && Array.isArray(inventory.storage)) {
      hud.replaceInventory(inventory.slots, inventory.storage)
    }
  }, [hud.replaceInventory])

  const loadCraftingState = useCallback(async (replaceInventory = false) => {
    try {
      const state = await api<CraftingState>('/api/crafting/state')
      setCraftingState(state)
      craftingLoadedRef.current = true
      if (replaceInventory) applyCraftingInventory(state.inventory)
      return state
    } catch {
      if (!craftingLoadedRef.current) setCraftingState(emptyCraftingState())
      return null
    }
  }, [applyCraftingInventory])

  const syncCraftingWorld = useCallback(async (
    nodes: ReturnType<typeof buildResourceNodePayloads>,
    stations: ReturnType<typeof buildCraftingStationPayloads>,
  ) => {
    try {
      if (nodes.length) {
        await api('/api/crafting/nodes/sync', {
          method: 'POST',
          body: JSON.stringify({
            nodes: nodes.map(node => ({
              node_id: node.nodeId,
              resource_id: node.resourceId,
              room_id: node.roomId,
              position_x: node.positionX,
              position_y: node.positionY,
              position_z: node.positionZ,
            })),
          }),
        })
      }
      if (stations.length) {
        await api('/api/crafting/stations/sync', {
          method: 'POST',
          body: JSON.stringify({
            stations: stations.map(station => ({
              station_id: station.stationId,
              station: station.station,
              room_id: station.roomId,
              position_x: station.positionX,
              position_y: station.positionY,
              position_z: station.positionZ,
            })),
          }),
        })
      }
      await loadCraftingState()
    } catch {
      if (!craftingLoadedRef.current) setCraftingState(emptyCraftingState())
    }
  }, [loadCraftingState])

  useEffect(() => {
    const nodes = buildResourceNodePayloads(rooms)
    const stations = buildCraftingStationPayloads(furniture)
    const key = JSON.stringify({ nodes, stations })
    if (key === craftingSyncKeyRef.current) return
    craftingSyncKeyRef.current = key
    void syncCraftingWorld(nodes, stations)
  }, [rooms, furniture, syncCraftingWorld])

  useEffect(() => {
    const isCrafting = hud.activeStation === 'workbench' || hud.activeStation === 'decorative workshop'
    if (!isCrafting) return
    const id = window.setInterval(() => { void loadCraftingState(false) }, 1500)
    return () => window.clearInterval(id)
  }, [hud.activeStation, loadCraftingState])

  useEffect(() => () => {
    if (craftingNoticeTimerRef.current !== null) window.clearTimeout(craftingNoticeTimerRef.current)
  }, [])

  const installHome = useCallback((
    next: THREE.Object3D,
    type: SceneType,
    roomList: SpatialRoom[],
    wallColliders: WallCollider[] = [],
    homePortals: Portal[] = [],
  ) => {
    if (modelRef.current) disposeObject(modelRef.current)
    modelRef.current = next
    disposeFurniture(furnitureRef.current)
    const items = buildFurnitureForRooms(roomList)
    furnitureRef.current = items
    roomsRef.current = roomList
    portalsRef.current = homePortals
    const displayRooms = applyRoomAssignments(roomList, roomAssignmentsRef.current)
    setModel(next)
    setSceneType(type)
    setRooms(displayRooms)
    setVisitedRooms(prev => markRoomVisited(prev, displayRooms[0]?.room_id))
    setPortals(homePortals)
    setFurniture(items)
    setSelectedFurnitureId(null)
    baseColliders.current = wallColliders
    setColliders(wallColliders)
    setActiveRoom(roomList[0]?.room_id ?? null)
    // Start inside the first detected room; otherwise outside the model.
    const c = roomList[0]?.center
    playerRef.current = createPlayer(c ? new THREE.Vector3(c.x, 0, c.z) : spawnFor(next))
  }, [setActiveRoom])

  // ── Persist where the player is (backend is the source of truth) ─────────
  const lastSaved = useRef('')
  const stateKey = useCallback((roomId: string | null = currentRoomRef.current) => {
    const p = playerRef.current
    return [p.position.x, p.position.y, p.position.z, p.yaw, roomId ?? '']
      .map(n => typeof n === 'number' ? n.toFixed(2) : n)
      .join(',')
  }, [])

  const savePosition = useCallback(async () => {
    if (visitingHostIdRef.current) return
    const p = playerRef.current
    const derived = roomAtPolygon(roomsRef.current, p.position.x, p.position.z, currentRoomRef.current)
    setActiveRoom(derived?.room_id ?? null)
    const roomId = currentRoomRef.current
    const key = stateKey()
    if (key === lastSaved.current) return
    lastSaved.current = key
    try {
      await api('/api/navigation/state', {
        method: 'PUT',
        body: JSON.stringify({
          position: { x: p.position.x, y: p.position.y, z: p.position.z },
          rotation: { x: 0, y: Math.sin(p.yaw / 2), z: 0, w: Math.cos(p.yaw / 2) },
          room_id: roomId,
        }),
      })
    } catch {
      lastSaved.current = ''
    }
  }, [setActiveRoom, stateKey])

  const handlePortalCrossing = useCallback((roomId: string, portal: Portal) => {
    if (roomId === 'district:entry') {
      setActiveRoom(null)
      savePosition()
      return
    }
    if (!setActiveRoom(roomId)) return
    const room = roomsRef.current.find(r => r.room_id === roomId)
    const name = room?.room_name || room?.room_function || `room ${roomId}`
    setVisitedRooms(prev => markRoomVisited(prev, roomId))
    // Home is part of the same session: remember where in the home the player
    // was, so city/destination round trips can restore it exactly.
    worldSession.saveHome(captureCitySnapshot(playerRef.current, null, false))
    toast(`Entered ${name} through the ${portal.kind || 'door'}`)
    savePosition()
  }, [savePosition, setActiveRoom, toast])

  // The backend is the source of truth, but the world session is the offline
  // fallback: with no saved server position (new device, gateway down) the
  // player still comes back where the last session left them, not at spawn.
  const applySessionPositionFallback = useCallback((): boolean => {
    if (visitingHostIdRef.current) return false
    let city = worldSession.state.city
    if (!city) {
      worldSession.restore()
      city = worldSession.state.city
    }
    if (!city) return false
    const p = playerRef.current
    p.position.set(city.position[0], city.position[1], city.position[2])
    p.yaw = city.yaw
    p.velocityY = 0
    const derived = roomAtPolygon(roomsRef.current, p.position.x, p.position.z)
    setActiveRoom(derived?.room_id ?? null)
    return true
  }, [setActiveRoom])

  const restorePosition = useCallback(async () => {
    try {
      const st = await api('/api/navigation/state')
      if (!st?.saved) {
        applySessionPositionFallback()
        return
      }
      const p = playerRef.current
      p.position.set(st.position.x, st.position.y, st.position.z)
      p.yaw = 2 * Math.atan2(st.rotation.y, st.rotation.w)
      const derived = roomAtPolygon(roomsRef.current, p.position.x, p.position.z)
      const derivedRoomId = derived?.room_id ?? null
      const persistedRoomId: string | null = st.room_id || null
      setActiveRoom(derivedRoomId)
      lastSaved.current = stateKey(persistedRoomId)
      if (derivedRoomId !== persistedRoomId) savePosition()
    } catch {
      applySessionPositionFallback()
    }
  }, [applySessionPositionFallback, savePosition, setActiveRoom, stateKey])

  const loadHome = useCallback(async () => {
    const token = ++loadToken.current
    const stale = () => token !== loadToken.current
    setLoading(true)
    setError(null)
    setFurnitureNote(null)
    setNeedsScale(false)
    setHomeConfig('loading')
    setVisitingHostId(null)
    visitingHostIdRef.current = null
    try {
      const data = await api('/api/batisse/geometry')
      if (stale()) return
      // BATISSE has no server-side GLB export; build the scene from its validated geometry.
      const built = data?.ready_for_3d ? createHomeFromGeometry(data.geometry) : null
      if (built) {
        installHome(built.group, SceneType.GEOMETRY_DERIVED, built.rooms, built.colliders, built.portals)
        setHomeConfig('generated')
        await restorePosition()
        const saved = await restoreFurniture()
        if (stale()) {
          disposeFurniture(saved)
          return
        }
        if (saved.length) {
          setFurniture(prev => {
            const ids = new Set(prev.map(f => f.id))
            const merged = [...prev, ...saved.filter(f => !ids.has(f.id))]
            furnitureRef.current = merged
            return merged
          })
        }
        return
      }
      setNeedsScale(data?.ready_for_3d === false)
      setError(data?.ready_for_3d === false
        ? 'Your floor plan needs a real-world scale before it can be shown in 3D.'
        : 'BATISSE returned no usable rooms.')
      setHomeConfig('error')
      installHome(createPlaceholderScene(), SceneType.PLACEHOLDER, [])
    } catch (e) {
      if (stale()) return
      if (e instanceof ApiError && e.status === 404) {
        // Signed in with no floor plan yet: use the persistent starter home so
        // the user can enter the world immediately. Clearly labelled as a fallback.
        try {
          const starter = await api<{ ready_for_3d?: boolean; geometry?: any; assignment?: HomeAssignment }>('/api/home/starter')
          if (stale()) return
          if (starter?.assignment) setHomeAssignment(starter.assignment)
          if (starter?.ready_for_3d) setHomeConfig('starter')
          const built = starter?.ready_for_3d ? createHomeFromGeometry(starter.geometry) : null
          if (built) {
            installHome(built.group, SceneType.GEOMETRY_DERIVED, built.rooms, built.colliders, built.portals)
            await restorePosition()
            const saved = await restoreFurniture()
            if (stale()) { disposeFurniture(saved); return }
            if (saved.length) {
              setFurniture(prev => {
                const ids = new Set(prev.map(f => f.id))
                const merged = [...prev, ...saved.filter(f => !ids.has(f.id))]
                furnitureRef.current = merged
                return merged
              })
            }
            return
          }
        } catch {
          /* fall through to the honest empty state */
        }
        setHomeConfig('empty')
        installHome(createPlaceholderScene(), SceneType.PLACEHOLDER, [])
        return
      }
      setError(`BATISSE unavailable: ${errText(e)}`)
      setHomeConfig('error')
      installHome(createPlaceholderScene(), SceneType.PLACEHOLDER, [])
    } finally {
      if (!stale()) setLoading(false)
    }
  }, [installHome, restorePosition, restoreFurniture])

  const visitHostStarterHome = useCallback(async (hostUserId: string) => {
    try {
      toast('Loading host home…')
      const loadHostFurniture = async () => {
        const saved = await restoreFurniture()
        setFurniture(prev => {
          disposeFurniture(prev)
          furnitureRef.current = saved
          return saved
        })
      }
      // Prefer host's BATISSE-generated home if permitted
      try {
        const geom = await getHomeBatisseGeometryFor(hostUserId)
        const geo = geom?.geometry ?? geom
        const built = (geom?.ready_for_3d || geo) ? createHomeFromGeometry(geo) : null
        if (built) {
          installHome(built.group, SceneType.GEOMETRY_DERIVED, built.rooms, built.colliders, built.portals)
          setHomeConfig('generated')
          setFurniture([])
          furnitureRef.current = []
          setVisitingHostId(hostUserId)
          visitingHostIdRef.current = hostUserId
          await loadHostFurniture()
          setMode('walk')
          toast('Viewing host home (visitor mode). Edits are not saved to their home.')
          return
        }
      } catch {
        // fall through to starter
      }
      const starter = await api<{ ready_for_3d?: boolean; geometry?: any; assignment?: HomeAssignment; visiting_host_id?: string }>(`/api/home/starter/for/${encodeURIComponent(hostUserId)}`)
      // Do not adopt the host's assignment: it would replace the visitor's own home address.
      const built = starter?.ready_for_3d ? createHomeFromGeometry(starter.geometry) : null
      if (built) {
        installHome(built.group, SceneType.GEOMETRY_DERIVED, built.rooms, built.colliders, built.portals)
        setHomeConfig('starter')
        setFurniture([])
        furnitureRef.current = []
        setVisitingHostId(hostUserId)
        visitingHostIdRef.current = hostUserId
        await loadHostFurniture()
        setMode('walk')
        toast('Viewing host home (visitor mode). You cannot modify their saved furniture here.')
      } else {
        toast('Host home is not ready to view.')
      }
    } catch (e) {
      toast(`Cannot visit home: ${errText(e)}`)
    }
  }, [installHome, restoreFurniture, toast])

  useEffect(() => {
    if (mode !== 'walk') return
    const id = setInterval(() => void savePosition(), 2000)
    return () => {
      clearInterval(id)
      void savePosition()
    }
  }, [mode, savePosition])

  useEffect(() => {
    void loadHome()
    return () => {
      loadToken.current++
    }
  }, [loadHome])

  useEffect(() => {
    let active = true
    api<HomeAssignment>('/api/home/assignment')
      .then(assignment => { if (active) setHomeAssignment(assignment) })
      .catch(() => undefined)
    return () => { active = false }
  }, [])

  useEffect(() => {
    furnitureRef.current = furniture
  }, [furniture])

  useEffect(
    () => () => {
      if (modelRef.current) disposeObject(modelRef.current)
      disposeFurniture(furnitureRef.current)
    },
    [],
  )

  // ── Actions ─────────────────────────────────────────────────────────────
  const handleRoomClick = (roomId: string) => {
    const room = roomsRef.current.find(r => r.room_id === roomId)
    const label = room?.room_name || room?.room_function || `room ${roomId}`
    if (roomId === currentRoomRef.current) toast(`You are in ${label}`)
    else toast(`Walk through a doorway to enter ${label}`)
  }

  const uploadFile = (file: File) => {
    if (visitingHostIdRef.current) return toast('Visitor mode: cannot upload to a host home')
    setUploading(true)
    const form = new FormData()
    form.append('file', file)
    form.append('name', file.name.replace(/\.[^.]+$/, '') || 'My home')
    api('/api/batisse/upload', { method: 'POST', body: form })
      .then(res => {
        toast(`Floor plan processed: ${res?.room_count ?? 0} rooms detected`)
        return loadHome()
      })
      .catch(e => toast(`BATISSE upload failed: ${errText(e)}`))
      .finally(() => setUploading(false))
  }

  const applyScale = () => {
    if (visitingHostIdRef.current) return toast('Visitor mode: cannot change host scale')
    const length = Number(scaleLength)
    if (!(length > 0)) return toast('Enter the wall length in metres')
    api('/api/batisse/scale-from-longest-wall', { method: 'POST', body: JSON.stringify({ length, unit: 'm' }) })
      .then(() => {
        toast('Scale set')
        return loadHome()
      })
      .catch(e => toast(`Could not set scale: ${errText(e)}`))
  }

  const upload = () => fileInputRef.current?.click()

  const browseWyaWardrobe = async (): Promise<any | null> => {
    try {
      const wardrobe = await api('/api/wardrobe/browse', { method: 'POST' })
      const items: any[] = wardrobe?.items ?? []
      toast(
        items.length
          ? `Wardrobe loaded with: ${items.slice(0, 5).map(i => i.name ?? i.item_name ?? 'Item').join(', ')}`
          : 'Wardrobe loaded',
      )
      return wardrobe
    } catch (e) {
      toast('Failed to load wardrobe')
      console.error('WARDROBE ERROR:', e)
      return null
    }
  }

  const generateVelarisDesign = async () => {
    if (velarisDesignInFlightRef.current || !isValidVelarisForm(velarisForm)) return
    velarisDesignInFlightRef.current = true
    setVelarisDesignState('generating')
    setVelarisDesign(null)
    setVelarisDesignError(null)
    setVelarisMeshState('idle')
    setVelarisMesh(null)
    setVelarisMeshError(null)
    setMeshUrl(undefined)
    setJewelleryDesign(null)
    try {
      const prompt = [
        velarisForm.notes.trim(),
        `${velarisForm.jewelry_type} with ${velarisForm.gemstone} in ${velarisForm.metal}, ${velarisForm.carat} carat ${velarisForm.shape}`,
      ].filter(Boolean).join(' — ')
      const result = await api('/api/jewellery/generate-design', {
        method: 'POST',
        body: JSON.stringify({
          prompt,
          inputType: 'text',
          style: 'Contemporary Minimalist',
          budget: 'Balanced',
          jewelry_type: velarisForm.jewelry_type,
          gemstone: velarisForm.gemstone,
          metal: velarisForm.metal,
          carat: Number(velarisForm.carat),
          shape: velarisForm.shape,
        }),
      })
      const summary = velarisSummary(result, velarisForm)
      if (!summary) throw new Error('VELARIS returned a design without usable details')
      setVelarisDesign(summary)
      setJewelleryDesign(velarisDesignParams(summary))
      setVelarisDesignState('ready')
      toast(`VELARIS design ready: ${summary.name ?? 'custom design'}`)
    } catch (e) {
      setVelarisDesignState('error')
      setVelarisDesignError(`VELARIS design failed: ${errText(e)}`)
      console.error('VELARIS DESIGN ERROR:', e)
    } finally {
      velarisDesignInFlightRef.current = false
    }
  }

  const generateVelarisMesh = async () => {
    if (velarisMeshInFlightRef.current || !velarisDesign) return
    velarisMeshInFlightRef.current = true
    setVelarisMeshState('generating')
    setVelarisMesh(null)
    setVelarisMeshError(null)
    setMeshUrl(undefined)
    try {
      const params = velarisDesignParams(velarisDesign)
      const result = await api('/api/velaris/mesh', {
        method: 'POST',
        body: JSON.stringify(params),
      })
      if (typeof result?.mesh_url !== 'string' || !result.mesh_url) {
        throw new Error(typeof result?.error === 'string' ? result.error : 'VELARIS did not return a mesh')
      }
      setMeshUrl(result.mesh_url)
      setVelarisMesh({
        description: typeof result.description === 'string' ? result.description : undefined,
        format: typeof result.format === 'string' ? result.format : undefined,
        watertight: typeof result.watertight === 'boolean' ? result.watertight : undefined,
        vertex_count: typeof result.vertex_count === 'number' ? result.vertex_count : undefined,
        face_count: typeof result.face_count === 'number' ? result.face_count : undefined,
      })
      setVelarisMeshState('ready')
      toast(`VELARIS mesh ready: ${result.description ?? '3D jewellery mesh'}`)
    } catch (e) {
      setVelarisMeshState('error')
      setVelarisMeshError(`VELARIS mesh failed: ${errText(e)}`)
      console.error('VELARIS MESH ERROR:', e)
    } finally {
      velarisMeshInFlightRef.current = false
    }
  }

  const generateJewelleryDesign = async () => {
    const design: JewelleryDesignParams = {
      jewelry_type: 'ring', gemstone: 'diamond', metal: 'yellow gold', carat: 1, shape: 'round',
    }
    try {
      const result = await api('/api/velaris/mesh', {
        method: 'POST',
        body: JSON.stringify(design),
      })
      if (result?.mesh_url) {
        const summary: VelarisDesignSummary = {
          ...design,
          name: 'VELARIS jewellery',
          description: typeof result.description === 'string' ? result.description : 'ring',
        }
        setMeshUrl(result.mesh_url)
        setJewelleryDesign(velarisDesignParams(summary))
        setVelarisDesign(summary)
        setVelarisDesignState('ready')
        setVelarisDesignError(null)
        setVelarisMesh({
          description: typeof result.description === 'string' ? result.description : undefined,
          format: typeof result.format === 'string' ? result.format : undefined,
          watertight: typeof result.watertight === 'boolean' ? result.watertight : undefined,
          vertex_count: typeof result.vertex_count === 'number' ? result.vertex_count : undefined,
          face_count: typeof result.face_count === 'number' ? result.face_count : undefined,
        })
        setVelarisMeshState('ready')
        setVelarisMeshError(null)
        toast(`Jewellery design generated: ${result.description ?? 'ring'}`)
      } else {
        toast(`Design generation failed: ${result?.error || 'unknown error'}`)
      }
    } catch (e) {
      toast('Jewellery design failed')
      console.error('VELARIS ERROR:', e)
    }
  }

  const currentLookItems = (): SavedLookItem[] => {
    const items: SavedLookItem[] = []
    if (selectedGarment) items.push({
      kind: 'wya_garment',
      item_id: selectedGarment.item_id,
      name: selectedGarment.name,
      category: selectedGarment.category,
      color: selectedGarment.color,
      fabric: selectedGarment.fabric,
      brand: selectedGarment.brand,
      image_url: selectedGarment.image_url,
      wear_count: selectedGarment.wear_count,
      price: selectedGarment.price,
      sustainability_score: selectedGarment.sustainability_score,
    })
    if (scanResult) items.push({ kind: 'fabric_scan', classification: scanResult })
    if (tryOnImage) items.push({
      kind: 'tryon_preview',
      url: tryOnImage,
      category: selectedGarment ? garmentKind(selectedGarment.category) : undefined,
    })
    if (jewelleryDesign) items.push({ kind: 'velaris_design', ...jewelleryDesign })
    for (const item of avatarOutfit) {
      items.push({ kind: 'avatar_outfit', ...item, metadata: { ...item.metadata, source: item.source } })
    }
    return items
  }

  const saveCompleteLook = async () => {
    if (!selectedGarment) return toast('Select a garment before saving a look')
    const items = currentLookItems()
    if (!items.length) return toast('Nothing to save in this look')
    const name = lookName.trim() || `${selectedGarment.name ?? 'WYA'} look`
    try {
      await api('/api/integrate/save-look', {
        method: 'POST',
        body: JSON.stringify({
          name,
          garment_type: garmentKind(selectedGarment.category),
          items,
        }),
      })
      setLookName('')
      toast(`Look saved: ${name}`)
      await loadSavedLooks()
    } catch (e) {
      toast(`Look could not be saved: ${errText(e)}`)
    }
  }

  const restoreSavedLook = async (look: SavedLook) => {
    const garment = lookItem(look, 'wya_garment')
    const scan = lookItem(look, 'fabric_scan')
    const tryOn = lookItem(look, 'tryon_preview')
    const design = designParamsFromItem(lookItem(look, 'velaris_design'))
    const garmentId = garment?.item_id ? String(garment.item_id) : null
    const garmentMatches = !!garmentId && (wardrobeItems ?? []).some(i => i.item_id === garmentId)
    const notes: string[] = []
    const restoredOutfit = normalizeAvatarOutfit({
      items: (Array.isArray(look.items) ? look.items : []).filter(item => item?.kind === 'avatar_outfit'),
    })
    if (restoredOutfit.length) onRestoreOutfit(restoredOutfit)

    const restoredId = garmentMatches ? garmentId : null
    selectedGarmentIdRef.current = restoredId
    setSelectedGarmentId(restoredId)
    setScanResult(scan?.classification && typeof scan.classification === 'object'
      ? scan.classification as Record<string, unknown>
      : null)
    setTryOnImage(null)
    setTryOnState('idle')
    setTryOnNote(null)
    setMeshUrl(undefined)
    setJewelleryDesign(null)
    if (!garmentId) notes.push('look has no garment')
    else if (!garmentMatches) notes.push('saved garment is not in the current wardrobe')

    if (typeof tryOn?.url === 'string' && tryOn.url) {
      if (await previewAvailable(tryOn.url)) {
        setTryOnImage(tryOn.url)
        setTryOnState('ready')
      } else {
        notes.push('saved TryOn preview is no longer available')
        setTryOnState('unavailable')
        setTryOnNote('Saved TryOn preview is no longer available.')
      }
    }

    if (design) {
      try {
        const result = await api('/api/velaris/mesh', {
          method: 'POST',
          body: JSON.stringify({
            jewelry_type: design.jewelry_type,
            gemstone: design.gemstone,
            metal: design.metal,
            carat: design.carat,
            shape: design.shape,
          }),
        })
        if (result?.mesh_url) {
          const summary: VelarisDesignSummary = {
            ...design,
            name: 'Restored jewellery',
          }
          setMeshUrl(result.mesh_url)
          setJewelleryDesign(design)
          setVelarisDesign(summary)
          setVelarisDesignState('ready')
          setVelarisDesignError(null)
          setVelarisMesh({
            description: typeof result.description === 'string' ? result.description : undefined,
            format: typeof result.format === 'string' ? result.format : undefined,
            watertight: typeof result.watertight === 'boolean' ? result.watertight : undefined,
            vertex_count: typeof result.vertex_count === 'number' ? result.vertex_count : undefined,
            face_count: typeof result.face_count === 'number' ? result.face_count : undefined,
          })
          setVelarisMeshState('ready')
          setVelarisMeshError(null)
        } else {
          notes.push(`jewellery mesh could not be regenerated: ${result?.error ?? 'no mesh returned'}`)
          setVelarisMeshState('error')
          setVelarisMeshError(`VELARIS mesh failed: ${result?.error ?? 'no mesh returned'}`)
        }
      } catch (e) {
        notes.push(`jewellery mesh could not be regenerated: ${errText(e)}`)
        setVelarisMeshState('error')
        setVelarisMeshError(`VELARIS mesh failed: ${errText(e)}`)
      }
    }

    toast(notes.length ? `Look restored; ${notes.join('; ')}` : `Look restored: ${look.name}`)
  }

  const deleteSavedLook = async (look: SavedLook) => {
    try {
      await api(`/api/integrate/looks/${encodeURIComponent(look.look_id)}`, { method: 'DELETE' })
      toast(`Look deleted: ${look.name}`)
      await loadSavedLooks()
    } catch (e) {
      toast(`Look could not be deleted: ${errText(e)}`)
    }
  }

  const interactWithFurniture = (item: FurnitureItem) => {
    if (item.type === 'framed memory') {
      const list = captures
      if (!list.length) {
        toast('Save a Gallery capture (G) first, then bind it to this frame')
        return
      }
      const currentId = String(item.worldState?.capture_id ?? '')
      const idx = list.findIndex(c => c.capture_id === currentId)
      const next = list[(idx + 1) % list.length]
      item.worldState = { ...(item.worldState ?? {}), capture_id: next.capture_id }
      furnitureRef.current = [...furnitureRef.current]
      setFurniture(furnitureRef.current)
      void saveFurnitureItem(item)
      toast(`Framed memory: ${next.name}`)
      return
    }
    if (item.type === 'outfit mannequin') {
      const list = savedLooks ?? []
      if (!list.length) {
        toast('Save a Complete Look first, then display it on this mannequin')
        return
      }
      const currentId = String(item.worldState?.look_id ?? '')
      const idx = list.findIndex(l => l.look_id === currentId)
      const next = list[(idx + 1) % list.length]
      const garment = lookItem(next, 'wya_garment') ?? lookItem(next, 'avatar_outfit')
      item.worldState = {
        ...(item.worldState ?? {}),
        look_id: next.look_id,
        look_color: String(garment?.color ?? ''),
      }
      furnitureRef.current = [...furnitureRef.current]
      setFurniture(furnitureRef.current)
      void saveFurnitureItem(item)
      toast(`Mannequin displaying: ${next.name}`)
      return
    }
    if (item.type === 'atelier pedestal') {
      if (!velarisDesign) {
        toast('Generate a VELARIS design at a Display Case first')
        return
      }
      item.worldState = { ...(item.worldState ?? {}), design_params: velarisDesignParams(velarisDesign) }
      furnitureRef.current = [...furnitureRef.current]
      setFurniture(furnitureRef.current)
      void saveFurnitureItem(item)
      toast(`Atelier pedestal showcasing: ${velarisDesign.name ?? velarisDesign.jewelry_type}`)
      return
    }
    if (item.type === 'lamp' && item.id.startsWith('user-')) {
      const unlocked = identityProgress?.mastery?.unlocked_cosmetics ?? []
      const tintMap: Array<[string, string]> = [
        ['lamp-warm-amber', 'amber'],
        ['lamp-rose-quartz', 'rose'],
        ['lamp-moonlight', 'cool'],
        ['lamp-emerald-grove', 'emerald'],
      ]
      const availableTints = tintMap.filter(([cosmetic]) => unlocked.includes(cosmetic)).map(([, tint]) => tint)
      if (availableTints.length > 0) {
        const currentTint = String(item.worldState?.tint ?? '')
        const nextTint = availableTints[(availableTints.indexOf(currentTint) + 1) % availableTints.length]
        item.worldState = { ...(item.worldState ?? {}), tint: nextTint }
        furnitureRef.current = [...furnitureRef.current]
        setFurniture(furnitureRef.current)
        void saveFurnitureItem(item)
        toast(`Lamp tint set to ${nextTint}`)
        return
      }
    }
    if (item.type === 'luna dock') {
      if (lunaState?.isFollowing) void toggleFollowing()
      toast('Luna is heading to her charging dock')
      return
    }
    if (item.id.startsWith('user-')) {
      setSelectedFurnitureId(prev => (prev === item.id ? null : item.id))
      const wasSelected = selectedFurnitureId === item.id
      toast(wasSelected ? 'Deselected' : `Selected ${item.type} — press R to rotate, B to move or Delete to remove`)
      return
    }
    switch (item.type) {
      case 'lamp':
      case 'table':
        setSelectedFurnitureId(prev => (prev === item.id ? null : item.id))
        toast(selectedFurnitureId === item.id ? 'Deselected' : `Selected ${item.type} — press R to rotate`)
        break
      case 'sofa': toast('Press E to sit'); break
      case 'bed': toast('Time to rest'); break
      case 'counter': toast('Kitchen counter'); break
      case 'plant': toast('Watering plant'); break
      case 'painting': toast('Admiring artwork'); break
      default: toast('Interact with object')
    }
  }

  const collectNode = useCallback(async (node: ResourceNode) => {
    try {
      await savePosition()
      const result = await api<{
        quantity: number
        item_id: string
        inventory?: { slots: unknown; storage: unknown }
        progression?: CraftingState['progression']
        node?: ResourceNode
      }>('/api/crafting/collect', {
        method: 'POST',
        body: JSON.stringify({
          node_id: node.node_id,
          request_id: createRequestId('collect'),
          quantity: RESOURCE_DEFINITIONS[node.resource_id]?.yield ?? 1,
        }),
      })
      applyCraftingInventory(result.inventory)
      setCraftingState(prev => {
        const base = prev ?? emptyCraftingState()
        const updatedNode = result.node
        return {
          ...base,
          progression: result.progression ?? base.progression,
          nodes: updatedNode ? base.nodes.map(entry => entry.node_id === updatedNode.node_id ? updatedNode : entry) : base.nodes,
        }
      })
      toast(`Gathered ${result.quantity} × ${resourceLabel(node.resource_id)}`)
    } catch (e) {
      noticeCrafting(`Could not gather: ${errText(e)}`)
    }
  }, [applyCraftingInventory, noticeCrafting, savePosition, toast])

  const startCraft = useCallback(async (recipeId: string) => {
    try {
      const stationId = hud.activeStationId
      if (!stationId) throw new Error('Open a crafting station before starting a job')
      await savePosition()
      await api('/api/crafting/craft', {
        method: 'POST',
        body: JSON.stringify({ recipe_id: recipeId, station_id: stationId, request_id: createRequestId('craft') }),
      })
      noticeCrafting('Crafting started — inputs were reserved safely.')
      await loadCraftingState(true)
    } catch (e) {
      noticeCrafting(`Crafting failed: ${errText(e)}`)
    }
  }, [hud.activeStationId, loadCraftingState, noticeCrafting, savePosition])

  const cancelCraft = useCallback(async (jobId: string) => {
    try {
      await api('/api/crafting/craft/cancel', {
        method: 'POST',
        body: JSON.stringify({ job_id: jobId, request_id: createRequestId('cancel') }),
      })
      noticeCrafting('Crafting cancelled and materials refunded.')
      await loadCraftingState(true)
    } catch (e) {
      noticeCrafting(`Cancellation failed: ${errText(e)}`)
    }
  }, [loadCraftingState, noticeCrafting])

  const completeCraft = useCallback(async (jobId: string) => {
    try {
      await api('/api/crafting/craft/complete', {
        method: 'POST',
        body: JSON.stringify({ job_id: jobId, request_id: createRequestId('complete') }),
      })
      noticeCrafting('Crafted item added to your inventory.')
      await loadCraftingState(true)
    } catch (e) {
      noticeCrafting(`Collection failed: ${errText(e)}`)
    }
  }, [loadCraftingState, noticeCrafting])

  const pickResource = useCallback((nodeId: string | null) => {
    if (!nodeId || hud.isBlocked) return
    const node = craftingState?.nodes.find(entry => entry.node_id === nodeId)
    if (node?.available) void collectNode(node)
  }, [craftingState?.nodes, collectNode, hud.isBlocked])

  const interact = () => {
    const position = playerRef.current.position
    if (ridingCruiser) {
      const prev = cruiserStateRef.current
      const pos = prev?.position ?? [CRUISER_DOCK_POSITION.x, 0, CRUISER_DOCK_POSITION.z]
      const yaw = prev?.yaw ?? 0
      const parked = { vehicle_id: 'personal-cruiser', position: [pos[0], 0, pos[2]] as [number, number, number], yaw, speed: 0, parked: true }
      cruiserStateRef.current = parked
      setSavedCruiserState({ position: parked.position, yaw, speed: 0 })
      persistCruiserState(parked)
      releaseCruiserSession(parked.position, parked.yaw)
      setRidingCruiser(false)
      toast('Exited cruiser')
      return
    }
    const nodes = craftingState?.nodes ?? []
    const resource = nearestResourceNode(position, nodes)
    let station = nearestStation(position, furnitureRef.current, 3)
    if (selectedFurnitureId && station?.item.id !== selectedFurnitureId) {
      const selectedItem = furnitureRef.current.find(f => f.id === selectedFurnitureId)
      const selectedStation = selectedItem ? stationForFurniture(selectedItem) : null
      const distance = selectedItem
        ? Math.hypot(selectedItem.mesh.position.x - position.x, selectedItem.mesh.position.z - position.z)
        : Number.POSITIVE_INFINITY
      if (selectedItem && selectedStation && distance <= 4) {
        station = { item: selectedItem, station: selectedStation, distance }
      }
    }
    const craftingStation = nearestCraftingStation(position, craftingState?.stations ?? [], 3)
    const near = nearestFurniture(position, furnitureRef.current, 3)
    const candidates = [
      resource ? { kind: 'resource' as const, distance: Math.hypot(resource.position.x - position.x, resource.position.z - position.z), resource } : null,
      station ? { kind: 'station' as const, distance: station.distance, station } : null,
      craftingStation ? { kind: 'crafting-station' as const, distance: craftingStation.distance, station: craftingStation.station } : null,
      near ? { kind: 'furniture' as const, distance: near.distance, item: near.item } : null,
    ].filter((entry): entry is NonNullable<typeof entry> => entry !== null)
    const selectedRank = (entry: typeof candidates[number]) =>
      selectedFurnitureId && entry.kind === 'station' && entry.station.item.id === selectedFurnitureId ? 0 : 1
    candidates.sort((a, b) => selectedRank(a) - selectedRank(b) || a.distance - b.distance)
    const closest = candidates[0]
    if (closest?.kind === 'resource') {
      void collectNode(closest.resource)
      return
    }
    if (closest?.kind === 'station') {
      hud.openStation(closest.station.station.kind, closest.station.item.id)
      return
    }
    if (closest?.kind === 'crafting-station') {
      hud.openStation(closest.station.station, closest.station.station_id)
      return
    }
    if (closest?.kind === 'furniture') {
      interactWithFurniture(closest.item)
      return
    }
    const insideShop = mallShops.find(shop => storeContains(shop, position))
    if (insideShop) {
      const store = MALL_STORES.find(s => s.id === insideShop.id)
      if (store && store.kind === 'station' && isStationKind(store.station)) {
        recordJourney({ type: 'station-opened', station: store.station })
        hud.openStation(store.station)
        playChime('interact', !hud.settings.audioEnabled || lunaState.voiceMuted, hud.settings.masterVolume)
        toast(`Entered ${store.label}`)
      } else {
        setActiveShopProductId(null)
        setActiveShopId(insideShop.id)
        playChime('interact', !hud.settings.audioEnabled || lunaState.voiceMuted, hud.settings.masterVolume)
      }
      return
    }
    const shopHit = nearestShopfront(position, mallShops, 5.2)
    if (shopHit) {
      const store = MALL_STORES.find(s => s.id === shopHit.shop.id)
      if (store && store.kind === 'station' && isStationKind(store.station)) {
        recordJourney({ type: 'station-opened', station: store.station })
        hud.openStation(store.station)
        playChime('interact', !hud.settings.audioEnabled || lunaState.voiceMuted, hud.settings.masterVolume)
        toast(`Entered ${store.label}`)
      } else {
        setActiveShopProductId(null)
        setActiveShopId(shopHit.shop.id)
        playChime('interact', !hud.settings.audioEnabled || lunaState.voiceMuted, hud.settings.masterVolume)
      }
      return
    }
    const venueHit = nearestVenue(position, districtVenues, 5.2)
    if (venueHit) {
      const streetVenue = venueHit.venue.y === undefined
      const inside = streetVenue && venueIsInside(venueHit.venue, position)
      const alreadyVisiting = streetVisits.runtime.state.destinationId === venueHit.venue.id
      if (!alreadyVisiting) {
        void api('/api/commissions/venue-visit', {
          method: 'POST',
          body: JSON.stringify({ venue_id: venueHit.venue.id }),
        }).then(() => refreshGamification()).catch(() => undefined)
        recordJourney({ type: 'venue-visited', venueId: venueHit.venue.id })
        rememberVenue(venueHit.venue.id)
        void streetVisits.enter(venueHit.venue.id).catch(() => undefined)
      }
      playChime('interact', !hud.settings.audioEnabled || lunaState.voiceMuted, hud.settings.masterVolume)
      if (streetVenue && !inside) {
        toast(`Entering ${venueHit.venue.label}`)
        return
      }
      if (venueHit.venue.station) {
        if (isStationKind(venueHit.venue.station)) hud.openStation(venueHit.venue.station)
        else toast(`Visited ${venueHit.venue.label}`)
      }
      toast(`Visited ${venueHit.venue.label}`)
      return
    }
    const nearbyNpc = nearestNpc(position, npcPresences, 2.4)
    if (nearbyNpc) {
      void talkToNpc(nearbyNpc.npc_id)
      playChime('interact', !hud.settings.audioEnabled || lunaState.voiceMuted, hud.settings.masterVolume)
      return
    }
    const cruiserPos = cruiserStateRef.current?.position ?? [CRUISER_DOCK_POSITION.x, 0, CRUISER_DOCK_POSITION.z]
    const cruiserDistance = Math.hypot(cruiserPos[0] - position.x, cruiserPos[2] - position.z)
    if (cruiserDistance <= 4.2) {
      if (ridingCruiser) { toast('Already driving your cruiser'); return }
      if (!journeyUserId) { toast('Sign in to access your personal cruiser'); return }
      const prev = cruiserStateRef.current
      const next = { vehicle_id: 'personal-cruiser', position: [cruiserPos[0], 0, cruiserPos[2]] as [number, number, number], yaw: prev?.yaw ?? 0, speed: 0, parked: false }
      void (async () => {
        const ok = await claimCruiserSession(next.position, next.yaw)
        if (!ok) return
        cruiserStateRef.current = next
        persistCruiserState(next)
        setRidingCruiser(true)
        recordJourney({ type: 'cruiser-ridden' })
        toast('Entered your personal cruiser')
      })()
      return
    }
    const door = portalsRef.current.find(p => p.walkable && p.transitional
      && Math.hypot(p.center.x - position.x, p.center.z - position.z) < 1.5)
    if (door) toast('Walk through the doorway to change rooms')
    else toast('Nothing to interact with nearby')
  }

  const pickFurniture = (itemId: string | null) => {
    if (!itemId || hud.isBlocked) return
    const item = furnitureRef.current.find(f => f.id === itemId)
    if (!item) return
    const station = stationForFurniture(item)
    if (station) hud.openStation(station.kind, item.id)
    else interactWithFurniture(item)
  }

  const candidateFor = (mode: PlacementMode, rotation: number) => placementCandidateFromPlayer(
    playerRef.current,
    mode,
    rotation,
    roomsRef.current,
    colliders,
    portalsRef.current,
    furnitureRef.current,
  )

  const endPlacement = () => {
    placementCandidateRef.current = null
    setPlacementMode(null)
    setPlacementStatus(null)
  }

  const beginPlacement = (slot = hud.selectedSlot) => {
    if (furnitureBusyRef.current) return toast('Furniture update in progress')
    const stack = hud.inventory[slot]
    if (!stack) return toast('Empty slot')
    const type = placeableFurnitureType(stack)
    if (!type) return toast('This item cannot be placed')
    setSelectedFurnitureId(null)
    setPlacementRotation(playerRef.current.yaw)
    setPlacementMode({ kind: 'new', type, slot })
    setPlacementStatus('Choose a valid spot')
    hud.closePanel()
    toast(`Placing ${type} — move to aim, R rotate, F confirm, Esc cancel`)
  }

  const beginMoveSelected = () => {
    if (furnitureBusyRef.current) return toast('Furniture update in progress')
    const item = furnitureRef.current.find(f => f.id === selectedFurnitureId)
    if (!item) return beginPlacement()
    if (!item.id.startsWith('user-')) return toast('Only furniture you placed can be moved')
    setPlacementRotation(item.mesh.rotation.y)
    setPlacementMode({ kind: 'move', type: item.type, itemId: item.id })
    setPlacementStatus('Choose a valid spot')
    hud.closePanel()
    toast(`Moving ${item.type} — R rotate, F confirm, Esc cancel`)
  }

  const rotateSelected = () => {
    if (furnitureBusyRef.current) return toast('Furniture update in progress')
    if (placementMode) {
      setPlacementRotation(prev => rotatePlacement(prev))
      return
    }
    const item = furnitureRef.current.find(f => f.id === selectedFurnitureId)
    if (!item) return toast('Select a lamp or table with E first')
    if (!item.rotatable) return toast('This item cannot be rotated')
    furnitureBusyRef.current = true
    try {
      item.mesh.rotation.y = rotatePlacement(item.mesh.rotation.y)
      // Ensure rotation is preserved; createFurniture now sets it explicitly
      if (item.id.startsWith('user-')) void saveFurnitureItem(item)
    } finally {
      furnitureBusyRef.current = false
    }
    toast(`Selected ${item.type} — press R to rotate`)
  }

  const commitPlacement = async () => {
    if (!placementMode) return placeSelectedSlot()
    if (furnitureBusyRef.current) return toast('Furniture update in progress')
    const candidate = candidateFor(placementMode, placementRotation)
    if (!candidate.valid) return toast(candidate.reason ?? 'Invalid placement')
    furnitureBusyRef.current = true
    try {
      if (placementMode.kind === 'new') {
        const slot = placementMode.slot ?? hud.selectedSlot
        const stack = hud.inventory[slot]
        const type = placeableFurnitureType(stack)
        if (!type || stack?.id !== placementMode.type) {
          toast('The selected hotbar slot changed')
          return
        }
        const item = createFurniture(type, candidate.position, candidate.roomId, newFurnitureId(), candidate.rotationY)
        furnitureRef.current = [...furnitureRef.current, item]
        setFurniture(furnitureRef.current)
        hud.consumeSlot(slot)
        if (!await saveFurnitureItem(item)) {
          furnitureRef.current = furnitureRef.current.filter(f => f.id !== item.id)
          setFurniture(furnitureRef.current)
          hud.restoreSlot(slot, stack)
          return
        }
        toast(`Placed ${type}`)
        endPlacement()
      } else {
        const item = furnitureRef.current.find(f => f.id === placementMode.itemId)
        if (!item) {
          toast('That object is no longer in the room')
          return
        }
        const previous = {
          position: item.mesh.position.clone(),
          rotationY: item.mesh.rotation.y,
          roomId: item.roomId,
        }
        item.mesh.position.set(...candidate.position)
        // rotation already applied via candidate.rotationY in createFurniture flow;
        // re-apply for safety if mesh was recreated
        item.mesh.rotation.y = candidate.rotationY
        item.roomId = candidate.roomId
        furnitureRef.current = [...furnitureRef.current]
        setFurniture(furnitureRef.current)
        if (!await saveFurnitureItem(item)) {
          item.mesh.position.copy(previous.position)
          item.mesh.rotation.y = previous.rotationY
          item.roomId = previous.roomId
          furnitureRef.current = [...furnitureRef.current]
          setFurniture(furnitureRef.current)
          return
        }
        toast(`Moved ${item.type}`)
        setSelectedFurnitureId(item.id)
        endPlacement()
      }
    } finally {
      furnitureBusyRef.current = false
    }
  }

  const removeSelected = async () => {
    if (furnitureBusyRef.current) return toast('Furniture update in progress')
    const item = furnitureRef.current.find(f => f.id === selectedFurnitureId)
    if (!item) return toast('Select furniture with E first')
    if (!item.id.startsWith('user-')) return toast('Only furniture you placed can be removed')
    if (!hud.inventory.some(stack => stack === null || stack.id === item.type)) {
      return toast('Inventory full — free a slot before removing furniture')
    }
    furnitureBusyRef.current = true
    try {
      const headers: Record<string, string> = {}
      if (visitingHostIdRef.current) headers['X-Visit-Host-Id'] = visitingHostIdRef.current
      await api('/api/furniture/delete', {
        method: 'POST',
        headers: Object.keys(headers).length ? headers : undefined,
        body: JSON.stringify({ furniture_id: item.id }),
      })
      const slot = hud.returnItemToInventory(createInventoryItem(item.type))
      undoRef.current = {
        id: item.id,
        type: item.type,
        roomId: item.roomId,
        position: [item.mesh.position.x, item.mesh.position.y, item.mesh.position.z],
        rotationY: item.mesh.rotation.y,
        slot,
      }
      setUndoAvailable(true)
      furnitureRef.current = furnitureRef.current.filter(f => f.id !== item.id)
      setFurniture(furnitureRef.current)
      setSelectedFurnitureId(null)
      toast(`Removed ${item.type}`)
    } catch (e) {
      toast(`Furniture could not be removed: ${errText(e)}`)
    } finally {
      furnitureBusyRef.current = false
    }
  }

  const undoRemoval = async () => {
    const snapshot = undoRef.current
    if (!snapshot || furnitureBusyRef.current) return
    if (furnitureRef.current.some(f => f.id === snapshot.id)) return
    const slot = hud.inventory[snapshot.slot]?.id === snapshot.type
      ? snapshot.slot
      : hud.inventory.findIndex(entry => entry?.id === snapshot.type)
    if (slot === -1) return toast('No returned item is available to undo this removal')
    furnitureBusyRef.current = true
    const item = createFurniture(snapshot.type, snapshot.position, snapshot.roomId, snapshot.id)
    item.mesh.rotation.y = snapshot.rotationY
    try {
      furnitureRef.current = [...furnitureRef.current, item]
      setFurniture(furnitureRef.current)
      if (!await saveFurnitureItem(item)) {
        furnitureRef.current = furnitureRef.current.filter(f => f.id !== item.id)
        setFurniture(furnitureRef.current)
        return
      }
      hud.consumeSlot(slot)
      undoRef.current = null
      setUndoAvailable(false)
      setSelectedFurnitureId(item.id)
      toast(`Restored ${item.type}`)
    } finally {
      furnitureBusyRef.current = false
    }
  }

  const duplicateSelected = async () => {
    if (furnitureBusyRef.current) return toast('Furniture update in progress')
    const selected = furnitureRef.current.find(f => f.id === selectedFurnitureId)
    if (!selected || !selected.id.startsWith('user-')) return toast('Select furniture you placed first')
    const offsets: [number, number][] = [[1.5, 0], [-1.5, 0], [0, 1.5], [0, -1.5], [2.5, 0], [-2.5, 0]]
    const candidate = offsets
      .map(([dx, dz]) => placementCandidateAt(
        selected.type,
        selected.mesh.position.x + dx,
        selected.mesh.position.z + dz,
        selected.mesh.rotation.y,
        roomsRef.current,
        colliders,
        portalsRef.current,
        furnitureRef.current,
      ))
      .find(option => option.valid)
    if (!candidate) return toast('No clear spot nearby for a duplicate')
    furnitureBusyRef.current = true
    const item = createFurniture(selected.type, candidate.position, candidate.roomId, newFurnitureId())
    item.mesh.rotation.y = candidate.rotationY
    try {
      furnitureRef.current = [...furnitureRef.current, item]
      setFurniture(furnitureRef.current)
      if (!await saveFurnitureItem(item)) {
        furnitureRef.current = furnitureRef.current.filter(f => f.id !== item.id)
        setFurniture(furnitureRef.current)
        return
      }
      setSelectedFurnitureId(item.id)
      toast(`Duplicated ${item.type}`)
    } finally {
      furnitureBusyRef.current = false
    }
  }

  const placeSelectedSlot = async () => {
    if (!hud.inventoryLoaded) return toast('Your inventory is still loading')
    if (furnitureBusyRef.current) return toast('Furniture update in progress')
    const stack = hud.inventory[hud.selectedSlot]
    if (!stack) return toast('Empty slot')
    const type = placeableFurnitureType(stack)
    if (!type) return toast('This item cannot be placed')
    const candidate = candidateFor({ kind: 'new', type, slot: hud.selectedSlot }, playerRef.current.yaw)
    if (!candidate.valid) return toast(candidate.reason ?? 'Invalid placement')
    const item = createFurniture(type, candidate.position, candidate.roomId, newFurnitureId())
    item.mesh.rotation.y = candidate.rotationY
    const slot = hud.selectedSlot
    const previousSelected = selectedFurnitureId
    furnitureBusyRef.current = true
    furnitureRef.current = [...furnitureRef.current, item]
    setFurniture(furnitureRef.current)
    // Consume optimistically so a fast inventory action cannot overwrite the
    // slot while the save is in flight. Only stations are auto-selected: for
    // ordinary furniture, E at the object keeps its select/deselect semantics.
    hud.consumeSlot(slot)
    if (stationForFurniture(item)) setSelectedFurnitureId(item.id)
    try {
      if (!await saveFurnitureItem(item)) {
        furnitureRef.current = furnitureRef.current.filter(f => f.id !== item.id)
        setFurniture(furnitureRef.current)
        hud.restoreSlot(slot, stack)
        setSelectedFurnitureId(previousSelected)
        return
      }
      toast(`Placed ${type}`)
    } finally {
      furnitureBusyRef.current = false
    }
  }

  const handleEscape = () => {
    if (placementMode) {
      endPlacement()
      toast('Placement cancelled')
      return
    }
    if (activeShopId) setActiveShopId(null)
    else if (hud.activeStation) hud.closeStation()
    else if (hud.panel) hud.closePanel()
    else if (hud.isPaused) hud.resume()
    else hud.pause()
  }

  const activeMission = useMemo(
    () => commissions.find(c => c.status === 'ready' || c.status === 'active') ?? null,
    [commissions],
  )

  useEffect(() => {
    if (mode !== 'walk' || activeCityDestination) return
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.code !== 'KeyQ') return
      const tag = (event.target as HTMLElement | null)?.tagName
      if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return
      if (hud.activeStation || hud.isPaused || (hud.panel !== null && hud.panel !== 'wheel')) return
      event.preventDefault()
      hud.togglePanel('wheel')
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [mode, hud, activeCityDestination])

  const virtualInputRef = useRef<Partial<InputState>>({})
  const [touchCapable, setTouchCapable] = useState(false)
  useEffect(() => {
    setTouchCapable(typeof window !== 'undefined' && Boolean(window.matchMedia?.('(pointer: coarse)').matches))
  }, [])
  const inputRef = usePlayerControls(mode === 'walk', {
    onInteract: interact,
    onRotate: rotateSelected,
    onPlace: commitPlacement,
    onBuild: beginMoveSelected,
    onRemove: removeSelected,
    onTogglePerspective: () => setPerspective(p => (p === 'first' ? 'third' : 'first')),
    onHotbar: !hud.isBlocked || hud.panel === 'inventory' ? hud.setSelectedSlot : undefined,
    onInventory: hud.activeStation || hud.isPaused || (hud.panel !== null && hud.panel !== 'inventory')
      ? undefined
      : () => hud.togglePanel('inventory'),
    onMinimap: hud.isBlocked ? undefined : hud.toggleMinimap,
    onLuna: hud.activeStation || hud.isPaused || (hud.panel !== null && hud.panel !== 'luna')
      ? undefined
      : () => hud.togglePanel('luna'),
    onWorld: hud.activeStation || hud.isPaused || (hud.panel !== null && hud.panel !== 'world')
      ? undefined
      : () => hud.togglePanel('world'),
    onCollections: hud.activeStation || hud.isPaused || (hud.panel !== null && hud.panel !== 'creations')
      ? undefined
      : () => hud.togglePanel('creations'),
    onGallery: hud.activeStation || hud.isPaused || (hud.panel !== null && hud.panel !== 'gallery')
      ? undefined
      : () => hud.togglePanel('gallery'),
    onCoords: hud.isBlocked ? undefined : hud.toggleCoords,
    onLook: (dx, dy) => applyLook(playerRef.current, dx, dy, 0.0022),
    onGamepad: (connected, id) => toast(connected ? `Gamepad connected: ${id.slice(0, 40)}` : 'Gamepad disconnected'),
    onEscape: handleEscape,
  }, { blocked: hud.isBlocked || activeShopId !== null || activeCityDestination !== null, virtualInput: virtualInputRef })

  const userFurnitureCount = furniture.filter(f => f.id.startsWith('user-')).length
  const roomGraph = useMemo(() => {
    const graph: Record<string, string[]> = {}
    rooms.forEach(room => { graph[room.room_id] = [] })
    portals.forEach(portal => {
      portal.roomIds.forEach(from => {
        graph[from] ??= []
        portal.roomIds.forEach(to => {
          if (to !== from && !graph[from].includes(to)) graph[from].push(to)
        })
      })
    })
    return graph
  }, [rooms, portals])
  const nextRoomId = nextRoomToExplore(roomGraph, currentRoom ?? null, visitedRooms)
  const lookSensitivity = 0.0022 * hud.settings.sensitivity
  const small = { color: 'var(--ory-muted)', fontSize: '0.8rem' } as const
  const chip = (active: boolean) => ({
    padding: '0.4rem 0.9rem', borderRadius: 999, border: '1px solid rgba(244,239,230,0.16)',
    background: active ? 'rgba(201,169,110,0.26)' : 'rgba(244,239,230,0.06)',
    color: 'var(--ory-ivory)', cursor: 'pointer', backdropFilter: 'blur(10px)',
  })
  // HUD panels render in walk mode only; opening one from orbit switches modes so the click never dead-ends.
  const openHudPanel = (name: 'world' | 'creations' | 'gallery' | 'objects') => {
    if (mode !== 'walk') setMode('walk')
    hud.togglePanel(name)
  }

  // The Book of Fate reads the life actually lived: journey stages, a home,
  // a shaped/worn avatar, destinations entered, and keepsakes kept.
  const bookSignals: BookSignals = {
    journey,
    hasHome: homeConfig === 'generated' || homeConfig === 'starter',
    styled: journey.style || avatarOutfit.length > 0 || Boolean(avatarProps.modelSpec),
    venuesVisited: visitedVenueIds.length,
    keepsake: memories.length > 0 || (savedLooks?.length ?? 0) > 0,
    keepsakes: memories.length + (savedLooks?.length ?? 0),
    pets: pets.length,
    storiesLived: storiesSummary.lived,
    storiesTotal: storiesSummary.total,
    activitiesCompleted,
    wears: Object.values(wearLog).reduce((sum, record) => sum + record.count, 0),
    npcConversations: npcList.reduce((sum, npc) => sum + (npc.interaction_count ?? 0), 0),
  }
  // When a deed writes a new chapter while the book is closed, say so once —
  // the book itself never inflates, it only reports what just happened.
  const writtenChaptersRef = useRef<Set<BookChapterId> | null>(null)
  useEffect(() => {
    const evaluation = evaluateBook(bookSignals)
    const written = new Set(evaluation.chapters.filter(chapter => chapter.complete).map(chapter => chapter.id))
    const previous = writtenChaptersRef.current
    writtenChaptersRef.current = written
    if (!previous || bookOpen) return
    const turned = evaluation.chapters.find(chapter => chapter.complete && chapter.id !== 'prologue' && !previous.has(chapter.id))
    if (turned) toast(`A page has turned — ${turned.title} is written in your Book of Fate.`)
  }, [bookSignals, bookOpen, toast])
  const handleBookAction = (chapterId: BookChapterId) => {
    setBookOpen(false)
    if (chapterId === 'threshold') {
      setMode('walk')
    } else if (chapterId === 'mirror') {
      setMode('walk')
      hud.openStation('wardrobe')
    } else if (chapterId === 'galleria') {
      setMode('walk')
      playerRef.current.position.set(25, 0, 25)
      playerRef.current.velocityY = 0
      toast('Heading toward the Galleria — step inside to browse.')
    } else if (chapterId === 'wider-world') {
      setMode('walk')
      const player = playerRef.current.position
      const nearestId = nearestUnvisitedDestination(cityNetworkPlan.entrances, visitedVenueIds, { x: player.x, z: player.z })
      const targetId = nearestId ?? DESTINATIONS[0]?.id
      if (targetId) {
        setCityGuideId(targetId)
        const label = findDestination(targetId)?.name ?? 'a destination'
        toast(nearestId
          ? `The nearest unopened door is ${label} — follow the city route guide, then walk in.`
          : 'Every door has been opened — follow the guide to revisit a favourite.')
      }
    } else if (chapterId === 'open-road') {
      setMode('walk')
      const cruiser = cruiserStateRef.current?.position
      if (cruiser) setLunaWaypoint({ x: cruiser[0], z: cruiser[2], label: 'Your cruiser' })
      toast('Your cruiser is marked on the horizon — walk up and press E to ride.')
    } else if (chapterId === 'neighbours') {
      setMode('walk')
      hud.togglePanel('social')
    } else if (chapterId === 'chronicle') {
      setMode('walk')
      hud.togglePanel('memories')
    }
  }

  const bookEvaluationForBadge = evaluateBook(bookSignals)

  return (
    <div className="ory-world" data-mode={mode} data-drawer={homeDrawerOpen}>
      <div className="ory-world-stage">
        {showOnboarding && (
          <div role="dialog" aria-modal="false" aria-label="Welcome to ORVYNE" style={{ position:'absolute', top:12, left:12, maxWidth:560, zIndex:30, pointerEvents:'none' }}>
            <div style={{ padding:'14px 16px', borderRadius:14, background:'rgba(12,14,18,0.88)', border:'1px solid rgba(216,185,138,0.35)', color:'var(--ory-ivory)', backdropFilter:'blur(10px)', pointerEvents:'none' }}>
              <div style={{ display:'flex', justifyContent:'space-between', gap:12, alignItems:'flex-start' }}>
                <div>
                  <p style={{ margin:0, fontSize:11, letterSpacing:'0.12em', textTransform:'uppercase', color:'var(--ory-gold)' }}>Welcome to ORVYNE</p>
                  <p style={{ margin:'6px 0 8px', fontSize:'0.9rem', lineHeight:1.5 }}>Your neighbourhood is ready. Walk your home, visit the mall, and customise everything at your pace.</p>
                  <div style={{ fontSize:'0.75rem', color:'var(--ory-muted)', lineHeight:1.6 }}>
                    Click the world to look around · WASD move · E interact · I inventory · L Luna · O world · 📖 Book of Fate (top-left) · Esc pause/settings.
                  </div>
                </div>
                <button type="button" className="ory-btn ory-btn--ghost" style={{ whiteSpace:'nowrap', pointerEvents:'auto' }} onClick={() => { try { localStorage.setItem('orvyne_onboarding_seen_v1','1') } catch {}; setShowOnboarding(false) }}>Got it</button>
              </div>
            </div>
          </div>
        )}
        <div className="ory-world-status" role="group" aria-label="World status">
          Scene: {sceneType.replace('_', ' ')} · {rooms.length} rooms ·{' '}
          <span role="status" aria-label="Furniture count">{userFurnitureCount} placed by you</span>
          {homeConfig !== 'none' && (
            <span style={{ marginLeft: '1rem', color: 'var(--ory-dim)' }}>
              {homeConfig === 'generated' ? 'Home generated from your floor plan' : homeConfig === 'starter' ? `Starter home · ${homeAssignment?.address ?? 'Orvyne Lane'} (upload a floor plan to personalise)` : homeConfig === 'empty' ? 'No floor plan yet: upload one' : homeConfig === 'error' ? 'Home error' : 'Home loading'}
            </span>
          )}
        </div>
        <button
          ref={homeDrawerToggleRef}
          type="button"
          className="ory-drawer-toggle"
          aria-expanded={homeDrawerOpen}
          aria-controls="home-studio-drawer"
          onClick={() => setHomeDrawerOpen(open => !open)}
        >
          {homeDrawerOpen ? 'Hide home studio' : 'Home studio'}
        </button>

      {needsScale && (
        <div className="ory-world-prompt" role="group" aria-label="Set plan scale">
          <label htmlFor="scale-length" style={{ display: 'block', marginBottom: 6 }}>
            How long is the longest wall in your plan, in metres?
          </label>
          <input id="scale-length" inputMode="decimal" value={scaleLength} onChange={e => setScaleLength(e.target.value)}
            style={{ padding: '0.5rem', borderRadius: 6, border: '1px solid var(--ory-gold)', background: 'var(--ory-panel)', color: 'var(--ory-text)', marginRight: 8 }} />
          <button style={{ padding: '0.5rem 1rem', borderRadius: 6, border: '1px solid var(--ory-gold)', background: 'rgba(216,185,138,0.28)', color: 'var(--ory-ivory)', cursor: 'pointer' }} onClick={applyScale}>
            Set scale
          </button>
        </div>
      )}

      <div className="ory-world-toolbar">
        <button style={chip(mode === 'walk')} onClick={() => { hud.closeStation(); setMode(m => (m === 'walk' ? 'orbit' : 'walk')) }}>
          {mode === 'walk' ? 'Exit walk mode' : 'Walk inside'}
        </button>
        <button style={chip(false)} onClick={() => setPerspective(p => (p === 'first' ? 'third' : 'first'))}>
          Perspective: {perspective}
        </button>
        <button style={chip(false)} onClick={() => openHudPanel('world')} aria-label="Open world overview">
          World overview (O)
        </button>
        <button style={chip(false)} onClick={() => openHudPanel('creations')} aria-label="Open saved creations">
          Creations (P)
        </button>
        <button style={chip(false)} onClick={() => openHudPanel('gallery')} aria-label="Open saved gallery">
          Gallery (G)
        </button>
        <button style={chip(false)} onClick={() => openHudPanel('objects')} aria-label="Open interactive world objects">
          Objects
        </button>
        <select
          value={weather}
          onChange={e => changeWeather(e.target.value as Weather)}
          aria-label="Weather"
          style={{ padding: '0.35rem', background: 'var(--ory-panel)', color: 'var(--ory-text)', border: '1px solid var(--ory-gold)', borderRadius: 6 }}
        >
          <option value="clear">Clear</option>
          <option value="cloudy">Cloudy</option>
          <option value="rain">Rain</option>
        </select>
        {meshUrl && <button style={chip(false)} onClick={() => { setMeshUrl(undefined); setJewelleryDesign(null) }}>Clear jewellery</button>}
      </div>

      {mode === 'walk' && touchCapable && (
        <>
          <TouchJoystick onChange={value => { virtualInputRef.current = { ...value, jump: virtualInputRef.current.jump ?? false } }} />
          <div role="group" aria-label="Touch actions" style={{ position: 'fixed', right: 16, bottom: 96, display: 'grid', gap: 8, zIndex: 30 }}>
            <button
              type="button"
              aria-label="Interact"
              style={{ width: 56, height: 56, borderRadius: '50%', border: '1px solid var(--ory-gold)', background: 'var(--ory-glass-strong)', color: 'var(--ory-ivory)', fontSize: '0.72rem' }}
              onClick={() => { if (!hud.isBlocked && activeShopId === null) interact() }}
            >
              Interact
            </button>
            <button
              type="button"
              aria-label="Jump"
              style={{ width: 56, height: 56, borderRadius: '50%', border: '1px solid var(--ory-line-strong)', background: 'var(--ory-glass-strong)', color: 'var(--ory-ivory)', fontSize: '0.72rem' }}
              onPointerDown={() => { virtualInputRef.current = { ...virtualInputRef.current, jump: true } }}
              onPointerUp={() => { virtualInputRef.current = { ...virtualInputRef.current, jump: false } }}
              onPointerCancel={() => { virtualInputRef.current = { ...virtualInputRef.current, jump: false } }}
              onPointerLeave={() => { virtualInputRef.current = { ...virtualInputRef.current, jump: false } }}
            >
              Jump
            </button>
          </div>
        </>
      )}

      <div className="ory-world-canvas">
        {mode === 'walk' && (
          <div
            role="group"
            aria-label="City route guide"
            style={{ position: 'absolute', top: 12, right: 12, zIndex: 20, display: 'flex', flexDirection: 'column', gap: 4, padding: '8px 10px', borderRadius: 8, background: 'rgba(20,20,24,0.85)', color: '#fff', maxWidth: 240 }}
          >
            <label htmlFor="city-guide-destination" style={{ fontSize: 11, opacity: 0.8 }}>
              City route guide{ridingCruiser ? ' · auto-drive' : ''}
            </label>
            <select
              id="city-guide-destination"
              value={cityGuideId}
              onChange={event => { setCityGuideId(event.target.value); if (!event.target.value) setCityGuideStatus(null) }}
              style={{ fontSize: 12 }}
            >
              <option value="">Off — explore freely</option>
              {DESTINATIONS.map(destination => (
                <option key={destination.id} value={destination.id}>{destination.name}</option>
              ))}
            </select>
            {cityGuideId && <span role="status" style={{ fontSize: 11 }}>{cityGuideStatus ?? 'Plotting route…'}</span>}
          </div>
        )}
        {visitingHostId && (
          <div role="status" style={{ position:'absolute', top:12, left:12, zIndex:30, background:'rgba(20,20,24,0.9)', color:'#fff', padding:'8px 12px', borderRadius:8, display:'flex', gap:8, alignItems:'center' }}>
            <span>Visitor mode: viewing another user's home.</span>
            <button type="button" className="ory-station-close" onClick={() => void loadHome()}>Return to my home</button>
          </div>
        )}
        <button
          type="button"
          aria-label="Open the Book of Fate"
          onClick={() => setBookOpen(true)}
          style={{ position: 'absolute', top: 60, left: 12, zIndex: 30, padding: '0.45rem 0.85rem', borderRadius: 999, background: 'rgba(20,16,10,0.85)', color: '#f3e9d2', border: '1px solid rgba(216,185,138,0.5)', cursor: 'pointer', fontFamily: 'Georgia, serif' }}
        >
          📖 Book of Fate
          <span style={{ display: 'block', fontSize: '0.62rem', letterSpacing: '0.08em', opacity: 0.8, fontFamily: 'Georgia, serif' }}>
            {bookEvaluationForBadge.written}/{bookEvaluationForBadge.total} written
          </span>
        </button>
        <BookOfFate
          open={bookOpen}
          onClose={() => setBookOpen(false)}
          signals={bookSignals}
          onAction={handleBookAction}
          lastReadChapterId={bookLastRead}
          onChapterChange={chapterId => { setBookLastRead(chapterId); saveBookPage(journeyUserId, chapterId) }}
        />
        {loading && !model ? (
          <p style={{ color: 'var(--ory-dim)' }}>Loading…</p>
        ) : (
          <ThreeViewer
            model={model}
            meshUrl={meshUrl}
            fill
            furniture={furniture}
            selectedFurnitureId={selectedFurnitureId}
            mode={mode}
            perspective={perspective}
            playerRef={playerRef}
            inputRef={inputRef}
            options={defaultOptions}
            lookSensitivity={lookSensitivity}
            ridingCruiser={ridingCruiser}
            vehicleSpeedRef={vehicleSpeedRef}
            initialCruiserState={savedCruiserState}
            resetCruiserToken={resetCruiserToken}
            onCruiserState={handleCruiserState}
            mannequin={mannequin}
            waypoint={lunaWaypoint ?? activeMission?.waypoint ?? null}
            onDistrictVenues={setDistrictVenues}
            onMallShops={setMallShops}
            onMallPresence={handleMallPresence}
            onVenuePresence={setStreetVenuePresence}
            onCityDestinationArrive={enterCityDestination}
            onCityDestinationNear={id => { setNearCityDestination(id); if (id) void prefetchDestinationLayout(id) }}
            cityGuideDestinationId={cityGuideId || null}
            onCityGuide={guide => setCityGuideStatus(guide
              ? `${Math.max(0, Math.round(guide.remaining))} m · ${DESTINATIONS.find(destination => destination.id === guide.destinationId)?.name ?? 'Destination'}`
              : null)}
            homeAssignment={homeAssignment}
            colliders={streetColliders}
            portals={portals}
            doorStates={doorStates}
            rooms={rooms}
            placementMode={placementMode}
            placementRotation={placementRotation}
            onPlacementCandidate={candidate => {
              placementCandidateRef.current = candidate
              const status = candidate.valid ? 'Valid position — press F to confirm' : `Invalid: ${candidate.reason ?? 'position'}`
              setPlacementStatus(prev => (prev === status ? prev : status))
            }}
            onPortalCrossing={handlePortalCrossing}
            weather={weather}
            initialTimeOfDay={worldHour}
            season={season}
            wind={wind}
            lunaExpression={lunaState.currentExpression}
            lunaFollowing={lunaState.isFollowing}
            lunaAppearance={lunaProfile}
            lunaSummonToken={lunaSummonToken}
            pets={pets.map(petPresence)}
            lunaBattery={lunaState.battery}
            lunaState={lunaState}
            paused={hud.isPaused || activeCityDestination !== null}
            uiOpen={hud.panel !== null || hud.activeStation !== null}
            onBatteryChange={reportBattery}
            onHourChange={onHourChange}
            onPickWardrobe={selectGarment}
            onPickFurniture={pickFurniture}
            onPickResource={pickResource}
            onPickNpc={pickNpc}
            activeNpcId={activeNpcId}
            onPickMallProduct={picked => {
              if (!picked || hud.panel || hud.isPaused) return
              hud.closeStation()
              setActiveShopProductId(picked.productId)
              setActiveShopId(picked.storeId)
            }}
            onNpcNavigation={snapshots => setNpcNavigation(previous => {
              const next: Record<string, NpcNavigationSnapshot> = {}
              let changed = Object.keys(previous).length !== snapshots.length
              for (const snapshot of snapshots) {
                const old = previous[snapshot.npcId]
                const same = old && old.state === snapshot.state && old.locationId === snapshot.locationId
                  && old.destinationId === snapshot.destinationId
                  && old.position.every((value, index) => Math.floor(value * 4) === Math.floor(snapshot.position[index] * 4))
                next[snapshot.npcId] = same ? old : snapshot
                if (!same) changed = true
              }
              return changed ? next : previous
            })}
            resourceNodes={craftingState?.nodes ?? []}
            onCaptureReady={capture => { captureViewerRef.current = capture }}
            onRendererReady={(renderer, scene) => { setWorldRenderer(renderer); setWorldScene(scene) }}
            avatar={avatarProps}
            remotePlayers={remotePlayers}
            avatarOutfit={viewerOutfit}
            npcs={npcPresences}
            settings={hud.settings}
          />
        )}
        {placementMode && placementStatus && (
          <div role="status" aria-label="Placement status" style={{ position: 'absolute', top: 48, left: 12, padding: '0.35rem 0.8rem', borderRadius: 8, background: 'var(--ory-glass-strong)', border: '1px solid var(--ory-gold)', color: 'var(--ory-text)', fontSize: '0.75rem', pointerEvents: 'none' }}>
            {placementStatus}
          </div>
        )}
        {npcDialogue && (
          <div role="status" aria-label="Neighbour conversation" style={{ position: 'absolute', bottom: 96, left: 12, maxWidth: 360, padding: '0.55rem 0.8rem', borderRadius: 10, background: 'var(--ory-glass-strong)', border: '1px solid rgba(96,165,250,0.45)', color: 'var(--ory-text)', fontSize: '0.78rem', zIndex: 12, boxShadow: 'var(--ory-shadow-lg)' }}>
            <span>{npcDialogue}</span>
            {activeNpcId && (
              <button type="button" onClick={() => void forgetNpc(activeNpcId)}
                style={{ display: 'block', marginTop: 6, padding: '0.2rem 0.5rem', borderRadius: 6, border: '1px solid var(--ory-line-strong)', background: 'rgba(255,255,255,0.05)', color: 'var(--ory-muted)', cursor: 'pointer', fontSize: '0.66rem' }}>
                Forget our chats
              </button>
            )}
          </div>
        )}
        {socialToast && (
          <div role="status" aria-label="Mall social activity" style={{ position: 'absolute', bottom: 136, left: 12, maxWidth: 360, padding: '0.45rem 0.75rem', borderRadius: 10, background: 'var(--ory-glass-strong)', border: '1px solid var(--ory-line-strong)', color: 'var(--ory-text)', fontSize: '0.74rem', zIndex: 12 }}>
            {socialToast}
          </div>
        )}
        {craftingMessage && (
          <div role="status" aria-label="Crafting status" style={{ position: 'absolute', top: 48, right: 12, padding: '0.35rem 0.8rem', borderRadius: 8, background: 'var(--ory-glass-strong)', border: '1px solid var(--ory-success)', color: 'var(--ory-success)', fontSize: '0.75rem', pointerEvents: 'none' }}>
            {craftingMessage}
          </div>
        )}
        {mode === 'walk' && (
          <>
            <PerspectiveIndicator perspective={perspective} />
            <JourneyBar state={journey} />
            {remotePlayers.length > 0 && (
              <div
                data-testid="presence-count"
                aria-live="polite"
                style={{
                  position: 'absolute', top: 140, left: '50%', transform: 'translateX(-50%)', zIndex: 9, padding: '4px 12px',
                  background: 'var(--ory-glass-strong)', border: '1px solid var(--ory-line-strong)', borderRadius: 999,
                  color: 'var(--ory-ivory)', fontSize: 12, backdropFilter: 'blur(6px)', whiteSpace: 'nowrap',
                }}
              >
                {visitingHostId || hostHomePresence ? 'People in this home' : 'Neighbours here'} · {remotePlayers.length}
              </div>
            )}
            {(mallLevel !== null || visitingHostId || hostHomePresence) && (
              <MallChat
                messages={socialMessages}
                activity={sharedActivity}
                selfId={presenceSelfId}
                activityError={sharedActivityError}
                connected={presenceConnected}
                onSendChat={sendChat}
                onSendEmote={sendEmote}
                onStartActivity={startActivity}
                onJoinActivity={joinActivity}
                onLeaveActivity={leaveActivity}
                onFinishActivity={finishActivity}
                onClearActivityError={clearActivityError}
              />
            )}
            {mallLevel !== null && (
              <div
                data-testid="mall-level"
                aria-live="polite"
                style={{
                  position: 'absolute', top: 108, left: '50%', transform: 'translateX(-50%)', zIndex: 9, padding: '4px 12px',
                  background: 'var(--ory-glass-strong)', border: '1px solid var(--ory-line-strong)', borderRadius: 999,
                  color: 'var(--ory-ivory)', fontSize: 12, backdropFilter: 'blur(6px)', whiteSpace: 'nowrap',
                }}
              >
                Orvyne Galleria · {mallLevel === 0 ? 'Ground floor' : `Level ${mallLevel}`}
              </div>
            )}
            {ridingCruiser && !hud.isBlocked && <VehicleSpeedometer speedRef={vehicleSpeedRef} />}
            {!hud.isBlocked && <StationPrompt playerRef={playerRef} furniture={furniture} selectedFurnitureId={selectedFurnitureId} resourceNodes={craftingState?.nodes ?? []} craftingStations={craftingState?.stations ?? []} venues={districtVenues} ridingCruiser={ridingCruiser} npcs={npcPresences} />}
            {!hud.isBlocked && !placementMode && selectedFurnitureId && furniture.some(f => f.id === selectedFurnitureId && f.id.startsWith('user-')) && (
              <div role="group" aria-label="Furniture editing" style={{ position: 'absolute', bottom: 64, right: 12, display: 'flex', gap: 6, zIndex: 12 }}>
                <button type="button" onClick={beginMoveSelected} style={chip(false)}>Move (B)</button>
                <button type="button" onClick={() => void duplicateSelected()} style={chip(false)}>Duplicate</button>
                <button type="button" onClick={() => void removeSelected()} style={chip(false)}>Remove</button>
              </div>
            )}
            {!hud.isBlocked && !placementMode && undoAvailable && (
              <button type="button" onClick={() => void undoRemoval()} aria-label="Undo furniture removal" style={{ ...chip(false), position: 'absolute', bottom: 104, right: 12, zIndex: 12 }}>
                Undo removal
              </button>
            )}
            {currentRoom && (
              <div style={{ position: 'absolute', bottom: 64, left: '50%', transform: 'translateX(-50%)', ...small, textAlign: 'center' }}>
                Room: {rooms.find(r => r.room_id === currentRoom)?.room_name
                  || rooms.find(r => r.room_id === currentRoom)?.room_function
                  || currentRoom}
              </div>
            )}
            {hud.settings.showMinimap && (
              <Minimap
                colliders={colliders}
                rooms={rooms}
                playerRef={playerRef}
                currentRoomId={currentRoom}
                visitedRooms={visitedRooms}
                venues={districtVenues}
                waypoint={lunaWaypoint ?? activeMission?.waypoint ?? null}
              />
            )}
            <GtaStatusHud
              hour={worldHour}
              weather={weather}
              identityProgress={identityProgress}
              harmony={harmony}
              equippedCount={avatarOutfit.length}
              activeMission={activeMission}
              ridingCruiser={ridingCruiser}
            />
            <MissionPassedBanner banner={missionPassed} />
            {hud.panel === 'wheel' && (
              <ActionWheel
                looks={(savedLooks ?? []).map(l => ({ look_id: l.look_id, name: l.name }))}
                ridingCruiser={ridingCruiser}
                lunaFollowing={lunaState.isFollowing}
                onEquipLook={lookId => {
                  const found = (savedLooks ?? []).find(l => l.look_id === lookId)
                  if (found) void restoreSavedLook(found)
                }}
            onToggleCruiser={() => {
              if (ridingCruiser) {
                const prev = cruiserStateRef.current
                const pos = prev?.position ?? [CRUISER_DOCK_POSITION.x, 0, CRUISER_DOCK_POSITION.z]
                const parked = { vehicle_id: 'personal-cruiser', position: [pos[0], 0, pos[2]] as [number, number, number], yaw: prev?.yaw ?? 0, speed: 0, parked: true }
                cruiserStateRef.current = parked
                persistCruiserState(parked)
                releaseCruiserSession(parked.position, parked.yaw)
                setRidingCruiser(false)
                toast('Exited cruiser')
              } else if (!journeyUserId) {
                toast('Sign in to access your personal cruiser')
              } else {
                const cruiserPos = cruiserStateRef.current?.position ?? [CRUISER_DOCK_POSITION.x, 0, CRUISER_DOCK_POSITION.z]
                if (Math.hypot(cruiserPos[0] - playerRef.current.position.x, cruiserPos[2] - playerRef.current.position.z) <= 4.2) {
                  const prev = cruiserStateRef.current
                  const next = { vehicle_id: 'personal-cruiser', position: [cruiserPos[0], 0, cruiserPos[2]] as [number, number, number], yaw: prev?.yaw ?? 0, speed: 0, parked: false }
                  void (async () => {
                    const ok = await claimCruiserSession(next.position, next.yaw)
                    if (!ok) return
                    cruiserStateRef.current = next
                    persistCruiserState(next)
                    setRidingCruiser(true)
                    recordJourney({ type: 'cruiser-ridden' })
                    toast('Entered your personal cruiser')
                  })()
                } else toast('Approach the parked cruiser to enter')
              }
            }}
                onResetCruiser={resetCruiser}
                onToggleLuna={() => void toggleFollowing()}
                onToggleCamera={() => setPerspective(p => (p === 'first' ? 'third' : 'first'))}
                onOpenGallery={() => hud.togglePanel('gallery')}
                onOpenWorld={() => hud.togglePanel('world')}
                onOpenSocial={() => hud.togglePanel('social')}
                onClose={hud.closePanel}
              />
            )}
            {hud.settings.showCoords && (
              <CoordsOverlay playerRef={playerRef} rooms={rooms} perspective={perspective} blocked={hud.isBlocked} />
            )}
            {hud.panel === 'inventory' && (
              <InventoryPanel
                selectedSlot={hud.selectedSlot}
                inventory={hud.inventory}
                storage={hud.storage}
                ownedMallItems={mallOwnedItems}
                onAssign={id => {
                  if (!hud.inventoryLoaded) { toast('Your inventory is still loading'); return }
                  hud.assignToSlot(id)
                }}
                onAssignItem={(item) => {
                  if (!hud.inventoryLoaded) { toast('Your inventory is still loading'); return }
                  const inv = mallProductToInventory(item)
                  if (!inv) { toast('This purchased item cannot be placed as furniture.'); return }
                  const slot = hud.returnItemToInventory(inv)
                  if (slot < 0) { toast('Inventory full. Free a slot first.'); return }
                  hud.setSelectedSlot(slot)
                  toast(`${item.name} added to inventory slot ${slot + 1}. Press B to place it in your home.`)
                }}
                onSelectSlot={hud.setSelectedSlot}
                onClearSlot={hud.clearSlot}
                onClearStorageSlot={hud.clearStorageSlot}
                onRemoveOne={hud.removeOne}
                onMoveSlot={hud.moveSlot}
                onMoveStorageSlot={hud.moveStorageSlot}
                onTransferToStorage={hud.transferToStorage}
                onTransferToHotbar={hud.transferToHotbar}
                onPlace={placeSelectedSlot}
                onBuild={() => beginPlacement()}
                onClose={hud.closePanel}
                saveStatus={inventorySaveStatus}
                inventoryReady={hud.inventoryLoaded}
              />
            )}
            {hud.panel === 'luna' && (
              <LunaPrompt onSend={cmd => void handleLunaCommand(cmd)} onClose={hud.closePanel} feedback={lunaFeedback} busy={lunaBusy} />
            )}
            {hud.panel === 'world' && (
              <WorldOverview
                rooms={rooms}
                currentRoomId={currentRoom}
                visitedRooms={visitedRooms}
                assignments={roomAssignments}
                weather={weather}
                hour={worldHour}
                nextRoomId={nextRoomId}
                season={season}
                wind={wind}
                doorStates={doorStates}
                windowStates={windowStates}
                npcs={npcOverviewList}
                npcDialogue={npcDialogue}
                identityProgress={identityProgress}
                harmony={harmony}
                commissions={commissions}
                onSelectTitle={title => void selectTitle(title)}
                onAcceptCommission={id => void acceptCommission(id)}
                onClaimCommission={id => void claimCommission(id)}
                onDismissCommission={id => void dismissCommission(id)}
                onAssignFunction={(id, fn) => void assignRoomFunction(id, fn)}
                onWeather={changeWeather}
                onSeason={changeSeason}
                onWind={changeWind}
                onDoor={(roomId, open) => void setDoor(roomId, open)}
                onWindow={roomId => void toggleWindow(roomId)}
                onNpcTalk={npcId => void talkToNpc(npcId)}
                onNpcEnabled={(npcId, enabled) => void toggleNpc(npcId, enabled)}
                onNpcDestination={(npcId, destinationId) => setNpcDestinations(previous => {
                  const next = { ...previous }
                  if (destinationId) next[npcId] = destinationId
                  else delete next[npcId]
                  return next
                })}
                onClose={hud.closePanel}
              />
            )}
            {hud.panel === 'creations' && (
              <CreationsPanel
                collections={collections}
                name={collectionName}
                busy={collectionsBusy}
                error={collectionsError}
                pending={pendingCollection}
                onNameChange={setCollectionName}
                onSave={() => void saveCollection()}
                onRequestRestore={id => setPendingCollection({ collection_id: id, action: 'restore' })}
                onRequestDelete={id => setPendingCollection({ collection_id: id, action: 'delete' })}
                onConfirm={() => void confirmPendingCollection()}
                onCancel={() => setPendingCollection(null)}
                onClose={hud.closePanel}
              />
            )}
            {hud.panel === 'gallery' && (
              <GalleryPanel
                captures={captures}
                name={captureName}
                busy={capturesBusy}
                error={capturesError}
                pendingDelete={pendingCaptureDelete}
                canCapture={!!captureViewerRef.current}
                onNameChange={setCaptureName}
                onCapture={() => void saveCapture()}
                onRequestDelete={setPendingCaptureDelete}
                onConfirmDelete={() => void confirmCaptureDeletion()}
                onCancelDelete={() => setPendingCaptureDelete(null)}
                onClose={hud.closePanel}
              />
            )}
            {hud.panel === 'pets' && (
              <PetsPanel
                pets={pets}
                maxPets={maxPets}
                busy={petsBusy}
                note={petsNote}
                loadedAt={petsLoadedAt}
                onAdopt={adoptPet}
                onCare={careForPet}
                onUpdate={updatePet}
                onClose={hud.closePanel}
              />
            )}
            {hud.panel === 'memories' && (
              <MemoriesPanel
                memories={memories}
                favourites={memoryFavourites}
                activeSources={memorySources}
                busy={memoriesBusy}
                error={memoriesError}
                onToggleSource={toggleMemorySource}
                onFavourite={entry => void favouriteMemory(entry)}
                onUnfavourite={memoryId => void unfavouriteMemory(memoryId)}
                onClose={hud.closePanel}
              />
            )}
            {hud.panel === 'agents' && (
              <AgentsPanel
                agents={agentList}
                briefs={agentBriefs}
                activeAgent={agentActive}
                busyKey={agentBusyKey}
                error={agentError}
                onRequestBrief={key => void requestAgentBrief(key)}
                onClose={hud.closePanel}
              />
            )}
            {hud.panel === 'objects' && <WorldObjectsPanel onClose={hud.closePanel} />}
            {hud.panel === 'communities' && <CommunitiesPanel onClose={hud.closePanel} />}
            {hud.panel === 'careers' && <CareersPanel onClose={hud.closePanel} />}
            {hud.isPaused && (
              <PauseMenu
                settings={hud.settings}
                onChange={hud.setSettings}
                onResume={hud.resume}
                onReturnHome={() => {
                  const spawn = (rooms[0]?.center ? { x: rooms[0].center.x, z: rooms[0].center.z } : { x: 0, z: 0 })
                  playerRef.current.position.set(spawn.x, 0, spawn.z)
                  playerRef.current.velocityY = 0
                  playerRef.current.yaw = 0
                  playerRef.current.pitch = 0
                  if (ridingCruiser) {
                    setRidingCruiser(false)
                    setResetCruiserToken((t: number) => t + 1)
                  }
                  hud.resume()
                  toast('Returned home')
                }}
                onResetPosition={() => {
                  playerRef.current.position.set(0, 0, 0)
                  playerRef.current.velocityY = 0
                  playerRef.current.yaw = 0
                  playerRef.current.pitch = 0
                  hud.resume()
                  toast('Position reset')
                }}
                onExitWalk={() => { hud.closeStation(); hud.resume(); setMode('orbit') }}
              />
            )}
            {activeShopId && (
              <MallShop
                storeId={activeShopId}
                initialProductId={activeShopProductId}
                state={mallState}
                onChange={changeMall}
                onCheckout={checkoutMall}
                onClose={() => { setActiveShopId(null); setActiveShopProductId(null) }}
                walletStatus={mallWalletStatus}
                walletError={mallWalletError}
                onRetryWallet={retryMallWallet}
                onPlaceHomeItem={product => {
                  const item = mallProductToInventory(product)
                  if (!item) { toast(`${product.name} cannot be placed in the home yet.`); return }
                  const slot = hud.returnItemToInventory(item)
                  if (slot < 0) { toast('Inventory full. Free a slot first.'); return }
                  hud.setSelectedSlot(slot)
                  setActiveShopId(null)
                  toast(`${product.name} added to inventory. Press F to place it in your home.`)
                }}
                onPreviewProduct={product => {
                  if (product.previewType === 'tryon' || product.destination === 'tryon') {
                    setActiveShopId(null)
                    setPendingTryOnProductId(product.id)
                    selectGarment(`mall:${product.id}`)
                    hud.openStation('fitting-room')
                    toast(`${product.name} selected for TryOn. Buy it in the shop, then wear it from your home wardrobe.`)
                  } else if (product.destination === 'velaris' || product.category === 'jewellery') {
                    setActiveShopId(null)
                    const slot = (product.subcategory === 'ring' ? 'ring' : product.subcategory === 'earrings' ? 'earrings' : product.subcategory === 'bracelet' ? 'bracelet' : 'necklace') as any
                    onEquipOutfit({
                      slot,
                      source: 'velaris',
                      item_id: `mall-preview:${product.id}`,
                      name: product.name,
                      category: product.subcategory || 'jewellery',
                      color: product.colors?.[0],
                      preview_url: product.image,
                      metadata: { mall_product_id: product.id, preview: true },
                    } as any)
                    hud.openStation('display case')
                    toast(`Previewing ${product.name} on your avatar in VELARIS. Purchase to own it.`)
                  } else if (product.previewType === 'avatar' || product.destination === 'avatar') {
                    const kind = (product.subcategory || product.category || '').toLowerCase()
                    const slot = kind.includes('shoe') ? 'shoes' : kind.includes('bag') ? 'bag' : kind.includes('eyewear') || kind.includes('watch') || kind.includes('accessor') ? 'bag' : 'top'
                    // show as avatar outfit preview for accessories/footwear/bags when representable
                    if (slot === 'shoes' || slot === 'bag') {
                      onEquipOutfit({
                        slot: slot as any,
                        source: 'tryon',
                        item_id: `mall-preview:${product.id}`,
                        name: product.name,
                        category: product.subcategory || product.category || 'accessory',
                        color: product.colors?.[0],
                        preview_url: product.image,
                        metadata: { mall_product_id: product.id, preview: true },
                      } as any)
                      toast(`Previewing ${product.name} on your avatar. Purchase to own it.`)
                    } else {
                      toast(`${product.name} can be worn from your avatar after purchase.`)
                    }
                  } else if (product.destination === 'batisse') {
                    toast(`${product.name} is owned after purchase. Use "Place in home" when available.`)
                  } else {
                    toast(`${product.name} is saved to your owned items after purchase.`)
                  }
                }}
              />
            )}
            {hud.activeStation && (
              <StationWorkspace station={hud.activeStation} onClose={hud.closeStation}>
                {hud.activeStation === 'wardrobe' ? (
                  <WardrobeWorkspace
                    items={wardrobeItems}
                    loading={wardrobeLoading}
                    error={wardrobeNote}
                    selectedId={selectedGarmentId}
                    onSelect={selectGarment}
                    onRetry={() => void loadWardrobe()}
                    equippedItem={equippedGarment}
                    onEquip={wearSelectedGarment}
                    onUnequip={onClearOutfitSlot}
                    avatarProps={avatarProps}
                    avatarOutfit={avatarOutfit}
                    wearLog={wearLog}
                  />
                ) : hud.activeStation === 'fitting-room' ? (
                  <TryOnWorkspace useTryOnService={false}
                    items={wardrobeItems}
                    loading={wardrobeLoading}
                    error={wardrobeNote}
                    selectedId={selectedGarmentId}
                    onSelect={selectGarment}
                    onRetryBrowse={() => void loadWardrobe()}
                    previewState={tryOnState}
                    previewUrl={tryOnImage}
                    previewError={tryOnNote}
                    onGenerate={() => { if (selectedGarment) void generateTryOnPreview(selectedGarment) }}
                    onRetryPreview={() => { if (selectedGarment) void generateTryOnPreview(selectedGarment) }}
                    onPreviewError={markTryOnPreviewUnavailable}
                    looks={tryOnLooks}
                    onRemoveLook={removeTryOnLook}
                    avatarProps={avatarProps}
                    avatarOutfit={avatarOutfit}
                    onWear={wearSelectedGarment}
                    onTakeOff={onClearOutfitSlot}
                  />
                ) : hud.activeStation === 'display case' ? (
                  <VelarisWorkspace
                    form={velarisForm}
                    onFormChange={updateVelarisForm}
                    trends={velarisTrendsList}
                    trendsLoading={velarisTrendsLoading}
                    trendsError={velarisTrendsError}
                    onLoadTrends={() => void loadVelarisTrends()}
                    designState={velarisDesignState}
                    design={velarisDesign}
                    designError={velarisDesignError}
                    onGenerateDesign={() => void generateVelarisDesign()}
                    onRetryDesign={() => void generateVelarisDesign()}
                    meshState={velarisMeshState}
                    mesh={velarisMesh}
                    meshError={velarisMeshError}
                    onGenerateMesh={() => void generateVelarisMesh()}
                    onRetryMesh={() => void generateVelarisMesh()}
                    equippedItem={wornJewellery}
                    onEquip={wearVelarisDesign}
                    onUnequip={onClearOutfitSlot}
                    ownedJewellery={ownedJewellery}
                    onEquipOwnedJewellery={(item) => {
                      const slot = item.subcategory === 'ring' ? 'ring' : item.subcategory === 'earrings' ? 'earrings' : item.subcategory === 'bracelet' ? 'bracelet' : 'necklace'
                      onEquipOutfit({
                        slot,
                        source: 'velaris',
                        item_id: `mall:${item.id}`,
                        name: item.name,
                        category: item.subcategory || 'jewellery',
                        color: item.color ?? item.colors?.[0],
                        preview_url: item.image,
                        metadata: { mall_product_id: item.id, owned: true },
                      } as any)
                      toast(`${item.name} equipped on your avatar.`)
                    }}
                    avatarProps={avatarProps}
                    avatarOutfit={avatarOutfit}
                  />
                ) : hud.activeStation === 'workbench' || hud.activeStation === 'decorative workshop' ? (
                  <CraftingWorkspace
                    station={hud.activeStation}
                    stationId={hud.activeStationId}
                    state={craftingState ?? emptyCraftingState()}
                    message={craftingMessage ?? undefined}
                    onStart={recipeId => void startCraft(recipeId)}
                    onCancel={jobId => void cancelCraft(jobId)}
                    onComplete={jobId => void completeCraft(jobId)}
                  />

                ) : undefined}
              </StationWorkspace>
            )}
          </>
        )}
      </div>
      {!activeShopId && !hud.activeStation && !hud.isPaused && hud.panel === null && (
        <Hotbar
          selectedSlot={hud.selectedSlot}
          setSelectedSlot={hud.setSelectedSlot}
          inventory={hud.inventory}
          setInventory={hud.setInventory}
        />
      )}
      {!hud.isPaused && !hud.activeStation && !activeShopId && (hud.panel === null || hud.panel === 'luna') && (
        <LunaHUD
          luna={lunaState}
          feedback={lunaFeedback}
          busy={lunaBusy}
          inert={hud.panel === 'luna'}
          onCommand={cmd => void handleLunaCommand(cmd)}
          activeCommission={commissions.find(c => c.giver_kind === 'luna' && (c.status === 'active' || c.status === 'ready')) ?? null}
          onOpenSocial={() => hud.togglePanel('social')}
          onOpenPets={() => hud.togglePanel('pets')}
          onOpenMemories={() => {
            if (hud.panel !== 'memories') {
              void loadMemories(memorySources)
              void loadMemoryFavourites()
            }
            hud.togglePanel('memories')
          }}
          onOpenAgents={() => {
            if (hud.panel !== 'agents' && agentList.length === 0) void loadAgents()
            hud.togglePanel('agents')
          }}
          onOpenCommunities={() => hud.togglePanel('communities')}
          onOpenCareers={() => hud.togglePanel('careers')}
        />
      )}
      {hud.panel === 'social' && <SocialPanel toast={toast} onClose={hud.closePanel} onVisitHostHome={(hostId) => void visitHostStarterHome(hostId)} />}
      {mode === 'walk' && (
        <p className="ory-world-help">
          Click the view to look around · WASD move · Space jump · Shift sprint · Ctrl/C crouch · E interact ·
          B build/edit preview · R rotate · F confirm or quick place · Delete remove selected · 1–9 hotbar · I inventory · M minimap · L Luna · O world · P creations ·
          F3 coordinates · V/F5 perspective · Escape cancel or pause
        </p>
      )}
      </div>

      <aside
        ref={homeDrawerRef}
        id="home-studio-drawer"
        className="ory-home-drawer"
        data-open={homeDrawerOpen}
        aria-label="Home studio"
        aria-hidden={!homeDrawerOpen}
        inert={!homeDrawerOpen}
      >
        <div className="ory-home-drawer-head">
          <div>
            <p className="ory-eyebrow">Your residence</p>
            <h2>Home studio</h2>
            <p>Floor plan, wardrobe, looks and rooms.</p>
          </div>
          <button
            type="button"
            className="ory-drawer-close"
            aria-label="Close home studio"
            onClick={() => {
            if (mode === 'walk') drawerStateBeforeWalkRef.current = homeDrawerOpen
            setHomeDrawerOpen(false)
          }}
          >
            ×
          </button>
        </div>
        <div className="ory-home-drawer-body">

      <LunaCompanion
        expression={lunaState.currentExpression}
        following={lunaState.isFollowing}
        auto={lunaAuto}
        profile={lunaProfile}
        note={lunaCompanionNote}
        onToggleFollowing={() => void toggleFollowing()}
        onSetExpression={e => { setLunaAuto(false); void setExpression(e) }}
        onToggleAuto={() => setLunaAuto(a => !a)}
        onUpdateProfile={patch => void updateLunaProfile(patch)}
      />
      <LunaRemindersPanel
        reminders={reminders}
        busy={remindersBusy}
        note={remindersNote}
        onComplete={reminderId => void completeReminder(reminderId)}
        onDelete={reminderId => void deleteReminder(reminderId)}
      />
      <LunaBriefingCard
        briefing={briefing}
        busy={briefingBusy}
        note={briefingNote}
        onRefresh={() => void fetchBriefing()}
      />

      {error && <p style={{ color: 'var(--ory-danger)' }}>{error}</p>}
      {furnitureNote && <p style={{ color: 'var(--ory-warn)' }} role="note">{furnitureNote}</p>}
      {worldNote && <p style={{ color: 'var(--ory-warn)' }} role="note">{worldNote}</p>}
      {wardrobeNote && <p style={{ color: 'var(--ory-warn)' }} role="note">{wardrobeNote}</p>}
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8, alignItems: 'center', marginTop: 6 }}>
        <button style={chip(false)} onClick={() => void syncWardrobe3d()} aria-label="Sync WYA garments into 3D wardrobe">
          Sync 3D wardrobe (WYA)
        </button>
        {representationNote && <small style={{ color: 'var(--ory-muted)' }}>{representationNote}</small>}
      </div>
      {wardrobeItems && (
        <section aria-label="Wardrobe" style={{ margin: '0.75rem 0', padding: '0.75rem', border: '1px solid var(--ory-dim)', borderRadius: 8 }}>
          <strong>
            Wardrobe: {wardrobeItems.length} items ({wardrobeItems.filter(i => isHanging(garmentKind(i.category))).length} hanging,{' '}
            {wardrobeItems.filter(i => !isHanging(garmentKind(i.category))).length} on the shelf)
          </strong>
          {wardrobeItems.length === 0 && <p style={{ color: 'var(--ory-muted)' }}>Your WYA wardrobe is empty. Add garments in WYA and they will hang here.</p>}
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, marginTop: 8 }}>
            {wardrobeItems.map(it => (
              <button key={it.item_id} onClick={() => selectGarment(selectedGarmentId === it.item_id ? null : it.item_id)}
                style={chip(selectedGarmentId === it.item_id)}>
                {it.name ?? 'Item'}
              </button>
            ))}
          </div>
          {selectedGarment && (
            <div role="region" aria-label="Selected garment" style={{ marginTop: 10, padding: 10, background: 'var(--ory-panel)', borderRadius: 8 }}>
              <strong>{selectedGarment.name ?? 'Item'}</strong>
              <div style={{ color: 'var(--ory-muted)', fontSize: '0.85rem' }}>
                {[selectedGarment.category, selectedGarment.color, selectedGarment.fabric, selectedGarment.brand].filter(Boolean).join(' · ')}
                {typeof selectedGarment.wear_count === 'number' ? ` · worn ${selectedGarment.wear_count}×` : ''}
              </div>
              {selectedGarment.representation && (
                <div style={{ color: 'var(--ory-info)', fontSize: '0.8rem', marginTop: 4 }}>
                  3D: {selectedGarment.representation.fidelity_label}
                  {selectedGarment.representation.model_url ? ' · GLB available' : ' · procedural approximation'}
                  {selectedGarment.representation.physically_accurate_fit ? '' : ' · fit is approximate'}
                </div>
              )}
              <div style={{ display: 'flex', gap: 8, marginTop: 8, flexWrap: 'wrap' }}>
                <button style={chip(false)} onClick={() => void scanGarment(selectedGarment)}>Classify fabric (WYA)</button>
                {STAND_IN_PREVIEW_ENABLED && <button style={chip(false)} onClick={() => void generateTryOnPreview(selectedGarment)}>Try on (TryOn)</button>}
                <button style={chip(false)} onClick={() => void generateJewelleryDesign()}>Generate jewellery (VELARIS)</button>
                <button style={chip(false)} onClick={() => selectGarment(null)}>Put back</button>
              </div>
              {scanResult && <pre aria-label="Fabric classification" style={{ whiteSpace: 'pre-wrap', fontSize: '0.8rem', marginTop: 8 }}>{JSON.stringify(scanResult, null, 2)}</pre>}
              {STAND_IN_PREVIEW_ENABLED && tryOnImage && <img src={tryOnImage} alt="Try-on result" style={{ width: '100%', maxWidth: 320, borderRadius: 8, marginTop: 8 }} />}
            </div>
          )}
          {currentRoom && (
            <button style={{ ...chip(false), marginTop: 10 }} onClick={makeWardrobeRoom}>Use the selected room as my wardrobe room</button>
          )}
        </section>
      )}
      <section aria-label="Saved looks" style={{ margin: '0.75rem 0', padding: '0.75rem', border: '1px solid var(--ory-dim)', borderRadius: 8 }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8 }}>
          <strong>Saved looks</strong>
          <button aria-label="Refresh saved looks" style={chip(false)} onClick={() => void loadSavedLooks()}>Refresh</button>
        </div>
        <div style={{ display: 'flex', gap: 8, marginTop: 8, flexWrap: 'wrap' }}>
          <input
            aria-label="Look name"
            value={lookName}
            disabled={!selectedGarment}
            onChange={e => setLookName(e.target.value)}
            placeholder={selectedGarment ? `${selectedGarment.name ?? 'WYA'} look` : 'Select a garment first'}
            style={{ padding: '0.35rem 0.6rem', borderRadius: 6, border: '1px solid var(--ory-dim)', background: 'var(--ory-panel)', color: 'var(--ory-text)' }}
          />
          <button
            style={{ ...chip(!!selectedGarment), opacity: selectedGarment ? 1 : 0.5, cursor: selectedGarment ? 'pointer' : 'not-allowed' }}
            disabled={!selectedGarment}
            onClick={() => void saveCompleteLook()}
          >
            Save current look
          </button>
        </div>
        {!selectedGarment && <small style={{ ...small, display: 'block', marginTop: 6 }}>Select a garment to save a look.</small>}
        {savedLooksLoading && <p role="status" aria-label="Saved looks status" style={small}>Loading saved looks…</p>}
        {savedLooksNote && <p role="note" style={{ color: 'var(--ory-warn)' }}>{savedLooksNote}</p>}
        {!savedLooksLoading && savedLooks && savedLooks.length === 0 && (
          <p style={{ color: 'var(--ory-muted)' }}>No saved looks yet. Save the current garment, scan, preview and jewellery as one look.</p>
        )}
        {savedLooks?.map(look => (
          <div
            key={`${look.look_id}-${look.created_at}`}
            role="group"
            aria-label={`Saved look ${look.name}`}
            style={{ display: 'flex', justifyContent: 'space-between', gap: 8, alignItems: 'center', marginTop: 8, padding: 8, background: 'var(--ory-panel)', borderRadius: 8 }}
          >
            <div>
              <strong>{look.name}</strong>
              <div style={small}>{savedLookSummary(look)}</div>
              <div style={{ ...small, color: 'var(--ory-dim)' }}>{look.created_at}</div>
            </div>
            <div style={{ display: 'flex', gap: 6 }}>
              <button style={chip(false)} onClick={() => void restoreSavedLook(look)}>Restore</button>
              <button style={chip(false)} aria-label={`Delete look ${look.name}`} onClick={() => void deleteSavedLook(look)}>Delete</button>
            </div>
          </div>
        ))}
      </section>
      {rooms.length > 0 && (
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8, marginBottom: '1rem' }}>
          {rooms.map((room, i) => {
            const id = String(room.room_id ?? i)
            return (
              <button key={id} onClick={() => handleRoomClick(id)} style={chip(currentRoom === id)}>
                {room.room_name || room.room_function || `Room ${id}`}
              </button>
            )
          })}
        </div>
      )}

      <input
        ref={fileInputRef}
        type="file"
        accept=".png,.jpg,.jpeg,.pdf"
        aria-label="Floor plan file"
        style={{ display: 'none' }}
        onChange={e => {
          const file = e.target.files?.[0]
          if (file) uploadFile(file)
          e.target.value = ''
        }}
      />
      <button onClick={upload} disabled={uploading || loading} className="ory-btn ory-btn--block" style={{ marginTop: 'var(--ory-space-4)' }}>
        {uploading ? 'Working…' : 'Upload Floor Plan →'}
      </button>
        </div>
      </aside>
      {!activeCityDestination && nearCityDestination && worldScene && (
        <VenueShellPreview
          destinationId={nearCityDestination}
          scene={worldScene}
          cellOrigin={cityNetworkPlan.entrances.find(entry => entry.destinationId === nearCityDestination)?.position ?? null}
        />
      )}
      {activeCityDestination && (
        <div style={{ opacity: venueLeaving ? 0 : 1, transition: 'opacity 0.35s ease', pointerEvents: venueLeaving ? 'none' : 'auto' }}>
      {worldRenderer ? (
        <WorldDestinationLayer
          destinationId={activeCityDestination}
          displayName={journeyUser?.full_name ?? undefined}
          presenceAvatar={presenceAvatar}
          audioMuted={!hud.settings.audioEnabled || hud.settings.masterVolume <= 0}
          audioVolume={hud.settings.masterVolume}
          renderer={worldRenderer}
          scene={worldScene}
          entryYaw={venueEntryYaw}
          entryPitch={venueEntryPitch}
          timeOfDay={worldHour}
          weather={weather}
          lunaFollowing={lunaState.isFollowing}
          onLunaFollowingChange={following => { void setFollowing(following) }}
          cellOrigin={cityNetworkPlan.entrances.find(entry => entry.destinationId === activeCityDestination)?.position ?? null}
          initialPosition={(() => {
            const spot = resumeVenuePosition(worldSession.state, activeCityDestination)
            return spot ? { x: spot.position[0], z: spot.position[2], yaw: spot.yaw, pitch: spot.pitch } : null
          })()}
          onPlayerPosition={position => {
            // Ignore a late report from the previous venue after travelling.
            if (worldSession.destinationId !== activeCityDestination) return
            worldSession.saveVenuePosition({
              destinationId: activeCityDestination,
              position: [position.x, 0, position.z],
              yaw: position.yaw,
              pitch: position.pitch,
            })
          }}
          onExit={leaveCityDestination}
          onTravel={travelCityDestination}
        />
      ) : (
        <div className="ory-venue" role="dialog" aria-label="Entering destination">
          <div className="ory-venue-empty">
            <p className="ory-eyebrow" role="status">Entering destination…</p>
            <button className="ory-btn ory-btn--ghost" onClick={leaveCityDestination}>Back to the streets</button>
          </div>
        </div>
      )}
        </div>
      )}
    </div>
  )
}
