/**
 * The one gateway interface between the game runtime (UI + 3D loop) and the
 * ORVYNE gateway / downstream services.
 *
 * Grouped by owning service so WYA / TryOn / VELARIS / BATISSE stay distinct
 * behind one port: `GameRuntime` is the only caller; panels and the world
 * loop go through its service facades instead of importing `net/*` directly
 * or keeping their own copies of the same catalogue/wardrobe/home state.
 */
import { api } from '../../lib/api'
import {
  askLuna, deleteLunaMemory, dismissLunaProactive, executeLunaTool, getLunaCapabilities,
  getLunaHistory, getLunaMemoryOptOut, getLunaProactive, getLunaProactiveConfig,
  listLunaMemory, listLunaTools, setLunaMemoryOptOut, setLunaProactiveConfig, setLunaWorldZone,
} from '../../lib/lunaChat'
import * as gameApi from '../net/gameApi'
import * as appearanceApi from '../net/appearanceApi'
import * as fashionApi from '../net/fashionApi'
import * as inventoryApi from '../net/inventoryApi'
import * as homeApi from '../net/homeApi'
import * as socialApi from '../net/socialApi'
import * as npcLifeApi from '../net/npcLifeApi'
import * as eventsApi from '../net/eventsApi'
import * as styleApi from '../net/styleApi'
import * as worldObjectsApi from '../net/worldObjectsApi'
import * as echoesApi from '../net/echoesApi'
import * as creatorApi from '../net/creatorApi'
import { npcDepthPersonas, npcDepthState, npcDepthInteract, lunaAutonomyContext } from '../net/npcDepthApi'
import { saveAvatarModel, type AvatarModelSpec } from '../../lib/avatarModel'
import { createWorldGateway, type WorldGateway } from '../../world/worldGateway'
import * as studio from '../../lib/studio'

export interface LunaCompanionRow {
  shell_color: string; eye_color: string; accent_color: string; accessory: string; theme: string
}

/** Server-authoritative vehicle state, including shared-vehicle seating. */
export interface VehicleSessionInfo {
  parked?: boolean
  position?: [number, number, number] | null
  yaw?: number
  vehicle_id?: string
  driver_user_id?: string | null
  owner_user_id?: string | null
  occupants?: string[]
  occupant_count?: number
  capacity?: number
  status?: string
  role?: 'driver' | 'passenger' | null
  seats?: Record<string, number>
  seat?: number | null
  parking_zone?: string | null
  park_valid?: boolean
  updated_at?: string | null
}

export interface GameGateway {
  identity: {
    loadAvatar: typeof gameApi.loadAvatar
    loadAppearance: typeof appearanceApi.loadAppearance
    saveAvatar: typeof gameApi.saveAvatar
    saveAvatarModel: (spec: AvatarModelSpec) => Promise<AvatarModelSpec | null>
    loadOutfit: typeof gameApi.loadOutfit
    saveOutfit: typeof gameApi.saveOutfit
  }
  progression: {
    loadState: typeof gameApi.loadGameState
    acceptMission: typeof gameApi.acceptMission
    submitLook: typeof gameApi.submitLook
    talkToNpc: typeof gameApi.talkToNpc
    scorePreview: typeof fashionApi.scorePreview
    /** Idempotent server-clock anchor (optional for legacy test doubles). */
    anchorClock?: () => Promise<{ day_index?: number | null }>
  }
  /** Unified, server-owned ownership record (authoritative projections). */
  inventory: {
    loadOwned: typeof inventoryApi.loadOwnedItems
  }
  /** WYA wardrobe (the one wardrobe; TryOn/VELARIS purchases land here). */
  wardrobe: {
    load: typeof fashionApi.loadWardrobe
    updateItem: typeof fashionApi.updateWardrobeItem
    deleteItem: typeof fashionApi.deleteWardrobeItem
    recordWear: typeof fashionApi.recordWardrobeWear
    scanAdd: typeof fashionApi.scanAddGarment
    updateMeta: typeof fashionApi.updateWardrobeMeta
    resetMeta: typeof fashionApi.resetWardrobeMeta
    wearHistory: typeof fashionApi.loadWearHistory
    recommendOutfits: typeof fashionApi.loadOutfitRecommendations
    updateLookMeta: typeof fashionApi.updateLookMeta
    duplicateLook: typeof fashionApi.duplicateLook
    shareLook: typeof fashionApi.shareLook
  }
  mall: {
    loadCatalog: typeof fashionApi.loadMallCatalog
    loadOwned: typeof fashionApi.loadOwnedMall
    buyClothing: typeof fashionApi.buyClothing
  }
  /** Player-owned fashion houses, teams and seasonal collections. */
  fashion: {
    listOutfits: typeof fashionApi.listFashionOutfits
    saveOutfit: typeof fashionApi.saveFashionOutfit
    deleteOutfit: typeof fashionApi.deleteFashionOutfit
    listBrands: typeof fashionApi.listFashionBrands
    createBrand: typeof fashionApi.createFashionBrand
    followBrand: typeof fashionApi.followFashionBrand
    listCollections: typeof fashionApi.listBrandCollections
    createCollection: typeof fashionApi.createFashionCollection
    setCollectionStatus: typeof fashionApi.setFashionCollectionStatus
    listShows: typeof fashionApi.listRunwayShows
    createShow: typeof fashionApi.createRunwayShow
    submitShowLook: typeof fashionApi.submitRunwayLook
    voteShow: typeof fashionApi.voteRunwayShow
    closeShow: typeof fashionApi.closeRunwayShow
    listMyBoutiques: typeof fashionApi.loadMyBoutiques
    addBoutiquePartner: typeof fashionApi.addBoutiquePartner
    removeBoutiquePartner: typeof fashionApi.removeBoutiquePartner
    loadBodyProfile: typeof fashionApi.loadBodyProfile
    updateBodyProfile: typeof fashionApi.updateBodyProfile
    loadBodyPresets: typeof fashionApi.loadBodyPresets
    loadSupplyCatalogue: typeof fashionApi.loadSupplyCatalogue
    placeSupplyOrder: typeof fashionApi.placeSupplyOrder
    loadFashionStudio: typeof fashionApi.loadFashionStudio
    upgradeFashionStudio: typeof fashionApi.upgradeFashionStudio
    buyStudioMaterial: typeof fashionApi.buyStudioMaterial
    listProductionOrders: typeof fashionApi.listProductionOrders
    startProduction: typeof fashionApi.startProduction
    advanceProduction: typeof fashionApi.advanceProduction
    cancelProduction: typeof fashionApi.cancelProduction
    loadSupplyOrders: typeof fashionApi.loadSupplyOrders
    setBoutiquePricing: typeof fashionApi.setBoutiquePricing
    hireBoutiqueStaff: typeof fashionApi.hireBoutiqueStaff
    loadBoutiques: typeof fashionApi.loadBoutiques
    buyFromBoutique: typeof fashionApi.buyFromBoutique
  }
  /** VELARIS jewellery catalogue + workshop generation. */
  velaris: {
    loadCatalogue: typeof fashionApi.loadVelarisCatalogue
    buyPiece: typeof fashionApi.buyVelarisPiece
    generateMesh: typeof fashionApi.generateJewelleryMesh
    listDesigns: typeof fashionApi.listJewelleryDesigns
    listSavedDesigns: typeof fashionApi.listSavedJewelleryDesigns
  }
  /** TryOn fitting (preview/fit only — owns no wardrobe state). */
  tryon: {
    loadFitReport: typeof fashionApi.loadFitReport
  }
  /** BATISSE-backed home build (floor plan, rooms, furniture, paint). */
  home: {
    loadBuild: typeof homeApi.loadHomeBuild
    loadVisitedBuild: typeof homeApi.loadVisitedHomeBuild
    saveBuild: typeof homeApi.saveHomeBuild
    loadAssignment: typeof homeApi.loadHouseAssignment
    proposeMoodboard: typeof homeApi.proposeMoodboard
    hostHousewarming: typeof homeApi.hostHousewarming
    uploadFloorPlan: typeof homeApi.uploadFloorPlan
    loadBuildHistory: typeof homeApi.loadBuildHistory
    restoreBuildRevision: typeof homeApi.restoreBuildRevision
    listTemplates: typeof homeApi.listHomeTemplates
    saveTemplate: typeof homeApi.saveHomeTemplate
    applyTemplate: typeof homeApi.applyHomeTemplate
  }
  /** Headless world runtime port (sessions, objects, journey, activities). */
  world: WorldGateway
  worldObjects: {
    list: typeof worldObjectsApi.listWorldObjects
    interact: typeof worldObjectsApi.interactWorldObject
  }
  /** ECHOES — "The Lane Remembers" (capture, inspect, privacy, trends). */
  echoes: {
    anchors: typeof echoesApi.loadEchoAnchors
    list: typeof echoesApi.listEchoes
    capture: typeof echoesApi.captureEcho
    inspect: typeof echoesApi.inspectEcho
    save: typeof echoesApi.saveEchoToInspiration
    forget: typeof echoesApi.forgetMyEchoes
    settings: typeof echoesApi.loadEchoSettings
    updateSettings: typeof echoesApi.updateEchoSettings
    trends: typeof echoesApi.loadEchoTrends
    report: typeof echoesApi.reportEcho
  }
  /** Personal cruiser driver session + shared world fleet seating + garage. */
  vehicles: {
    listShared(activeOnly?: boolean): Promise<VehicleSessionInfo[]>
    getSession(vehicleId?: string): Promise<VehicleSessionInfo | null>
    postSession(
      action: 'enter' | 'exit' | 'heartbeat' | 'release',
      snap: { x: number; z: number; yaw: number },
      vehicleId?: string,
    ): Promise<unknown>
    getGarage(): Promise<{ vehicle_id: string; nickname: string; model_type: string; primary_color: string; trim_color: string; is_active: boolean }[]>
    customiseVehicle(
      vehicleId: string,
      patch: { nickname?: string; primary_color?: string; trim_color?: string; is_active?: boolean },
    ): Promise<unknown>
  }
  social: {
    listFriends: typeof socialApi.listFriends
    listFriendRequests: typeof socialApi.listFriendRequests
    sendFriendRequest: typeof socialApi.sendFriendRequest
    acceptFriendRequest: typeof socialApi.acceptFriendRequest
    listSuggestions: typeof socialApi.listSuggestions
    blockUser: typeof socialApi.blockUser
    muteUser: typeof socialApi.muteUser
    reportUser: typeof socialApi.reportUser
    listHomeInvites: typeof socialApi.listHomeInvites
    inviteHomeVisit: typeof socialApi.inviteHomeVisit
    acceptHomeInvite: typeof socialApi.acceptHomeInvite
    revokeHomeVisit: typeof socialApi.revokeHomeVisit
    listHomeGrants: typeof socialApi.listHomeGrants
    grantHomeAccess: typeof socialApi.grantHomeAccess
    revokeHomeAccess: typeof socialApi.revokeHomeAccess
    createSwap: typeof socialApi.createSwap
    listSwaps: typeof socialApi.listSwaps
    returnSwap: typeof socialApi.returnSwap
    loadDiary: typeof socialApi.loadDiary
    listCareers: typeof socialApi.listCareers
    listCareerProjects: typeof socialApi.listCareerProjects
    startCareerProject: typeof socialApi.startCareerProject
    claimCareerProject: typeof socialApi.claimCareerProject
    listCommissions: typeof socialApi.listCommissions
    acceptCommission: typeof socialApi.acceptCommission
    dismissCommission: typeof socialApi.dismissCommission
    claimCommission: typeof socialApi.claimCommission
    listCommunities: typeof socialApi.listCommunities
    joinCommunity: typeof socialApi.joinCommunity
    createCommunity: typeof socialApi.createCommunity
    getCommunity: typeof socialApi.getCommunity
    listCommunityPosts: typeof socialApi.listCommunityPosts
    createCommunityPost: typeof socialApi.createCommunityPost
    decideCommunityMember: typeof socialApi.decideCommunityMember
    getCommunityProgress: typeof socialApi.getCommunityProgress
    listCommunityEvents: typeof socialApi.listCommunityEvents
    createCommunityEvent: typeof socialApi.createCommunityEvent
    joinCommunityEvent: typeof socialApi.joinCommunityEvent
    leaveCommunityEvent: typeof socialApi.leaveCommunityEvent
    cancelCommunityEvent: typeof socialApi.cancelCommunityEvent
    listCommunityProjects: typeof socialApi.listCommunityProjects
    createCommunityProject: typeof socialApi.createCommunityProject
    contributeCommunityProject: typeof socialApi.contributeCommunityProject
    listCommunityProposals: typeof socialApi.listCommunityProposals
    createCommunityProposal: typeof socialApi.createCommunityProposal
    voteCommunityProposal: typeof socialApi.voteCommunityProposal
    resolveCommunityProposal: typeof socialApi.resolveCommunityProposal
    listPets: typeof socialApi.listPets
    adoptPet: typeof socialApi.adoptPet
    carePet: typeof socialApi.carePet
    updatePet: typeof socialApi.updatePet
    listReminders: typeof socialApi.listReminders
    listCollections: typeof socialApi.listCollections
    saveCollection: typeof socialApi.saveCollection
    restoreCollection: typeof socialApi.restoreCollection
    deleteCollection: typeof socialApi.deleteCollection
    loadTimeline: typeof socialApi.loadTimeline
    listMemoryFavourites: typeof socialApi.listMemoryFavourites
    addMemoryFavourite: typeof socialApi.addMemoryFavourite
    removeMemoryFavourite: typeof socialApi.removeMemoryFavourite
    completeReminder: typeof socialApi.completeReminder
    createReminder: typeof socialApi.createReminder
    submitMinigame: typeof socialApi.submitMinigame
    rollQuest: typeof socialApi.rollQuest
    completeQuest: typeof socialApi.completeQuest
    rollCommissions: typeof socialApi.rollCommissions
    completeCommission: typeof socialApi.completeCommission
    packTravel: typeof socialApi.packTravel
    claimGardenSecret: typeof socialApi.claimGardenSecret
    claimRooftopSecret: typeof socialApi.claimRooftopSecret
    dailyClaim: typeof socialApi.dailyClaim
    weeklyClaim: typeof socialApi.weeklyClaim
  }
  /** Persistent NPC businesses players can visit and support. */
  npcLife: {
    listBusinesses: typeof npcLifeApi.npcBusinesses
    patronizeBusiness: typeof npcLifeApi.patronizeNpcBusiness
    socialBonds: typeof npcLifeApi.loadNpcSocialBonds
    interact: typeof npcLifeApi.npcLifeInteract
  }
  events: {
    listInvitations: typeof eventsApi.listInvitations
    respondInvitation: typeof eventsApi.respondInvitation
    attendInvitation: typeof eventsApi.attendInvitation
    submitRunway: typeof eventsApi.submitRunway
    getBattle: typeof eventsApi.getBattle
    submitBattle: typeof eventsApi.submitBattle
    voteBattle: typeof eventsApi.voteBattle
    captureObjectUrl: typeof eventsApi.captureObjectUrl
  }
  creator: {
    listCreations: typeof creatorApi.listCreations
    createCreation: typeof creatorApi.createCreation
    getCreation: typeof creatorApi.getCreation
    publishCreation: typeof creatorApi.publishCreation
    searchListings: typeof creatorApi.searchListings
    purchaseListing: typeof creatorApi.purchaseListing
    listOwned: typeof creatorApi.listOwned
    listMyListings: typeof creatorApi.listMyListings
    updateListing: typeof creatorApi.updateListing
    delistListing: typeof creatorApi.delistListing
    requestRefund: typeof creatorApi.requestRefund
    listRefunds: typeof creatorApi.listRefunds
    updateCreation: typeof creatorApi.updateCreation
    mergeCreationScene: typeof creatorApi.mergeCreationScene
    discoverCreations: typeof creatorApi.discoverCreations
    submitCreationForPublication: typeof creatorApi.submitCreationForPublication
    reportCreation: typeof creatorApi.reportCreation
    moderateCreation: typeof creatorApi.moderateCreation
  }
  creative: {
    listStories: typeof studio.listStories
    getStory: typeof studio.getStory
    startStory: typeof studio.startStory
    advanceStory: typeof studio.advanceStory
    resetStory: typeof studio.resetStory
    listStoryAchievements: typeof studio.listStoryAchievements
    listAlbums: typeof studio.listAlbums
    createAlbum: typeof studio.createAlbum
    getAlbum: typeof studio.getAlbum
    updateAlbum: typeof studio.updateAlbum
    deleteAlbum: typeof studio.deleteAlbum
    addAlbumItem: typeof studio.addAlbumItem
    removeAlbumItem: typeof studio.removeAlbumItem
    exportAlbum: typeof studio.exportAlbum
    listDestinationVisits: typeof studio.listDestinationVisits
    visitDestination: typeof studio.visitDestination
    listInteractiveObjects: typeof studio.listInteractiveObjects
    interactWithObject: typeof studio.interactWithObject
    getCreatorProfile: typeof studio.getCreatorProfile
    updateCreatorProfile: typeof studio.updateCreatorProfile
  }
  captures: {
    list: typeof eventsApi.listCaptures
    save: typeof eventsApi.saveCapture
  }
  /** World-inhabitant catalogue conversations (venue staff/visitors). */
  npcs: {
    list: () => Promise<unknown>
    setEnabled: (npcId: string, enabled: boolean) => Promise<unknown>
    interact: (npcId: string, opts?: { hour?: number; lunaPresent?: boolean }) => Promise<{ reply: string; name?: string }>
    forget: (npcId: string) => Promise<unknown>
  }
  /** Server NPC depth (A3): personas, per-NPC state and interaction recording. */
  npcDepth: {
    personas: typeof npcDepthPersonas
    state: typeof npcDepthState
    interact: typeof npcDepthInteract
  }
  /** Server Luna autonomy context (A4): behaviour + speech from real context. */
  lunaAutonomy: {
    context: typeof lunaAutonomyContext
  }
  style: {
    getPassport: typeof styleApi.getPassport
    getColourQuiz: typeof styleApi.getColourQuiz
    submitColourQuiz: typeof styleApi.submitColourQuiz
    getColourSeason: typeof styleApi.getColourSeason
    getForecast: typeof styleApi.getForecast
    rateForecast: typeof styleApi.rateForecast
    getThriftMarket: typeof styleApi.getThriftMarket
    buyThrift: typeof styleApi.buyThrift
    upcycleThrift: typeof styleApi.upcycleThrift
    getMagazine: typeof styleApi.getMagazine
    generateMagazine: typeof styleApi.generateMagazine
    startDance: typeof styleApi.startDance
    scoreDance: typeof styleApi.scoreDance
    getCostumeBriefs: typeof styleApi.getCostumeBriefs
    submitCostume: typeof styleApi.submitCostume
    scoreCapsule: typeof styleApi.scoreCapsule
    photoMatchTags: typeof styleApi.photoMatchTags
    saveStyleLook: typeof styleApi.saveStyleLook
    downloadStyleSvg: typeof styleApi.downloadStyleSvg
    downloadStylePng: typeof styleApi.downloadStylePng
  }
  luna: {
    companion: () => Promise<LunaCompanionRow>
    saveCompanion: (patch: Record<string, unknown>) => Promise<LunaCompanionRow>
    briefing: () => Promise<Record<string, unknown>>
    proactive: typeof getLunaProactive
    dismissProactive: typeof dismissLunaProactive
    proactiveConfig: typeof getLunaProactiveConfig
    setProactiveConfig: typeof setLunaProactiveConfig
    chat: typeof askLuna
    history: typeof getLunaHistory
    capabilities: typeof getLunaCapabilities
    listMemory: typeof listLunaMemory
    deleteMemory: typeof deleteLunaMemory
    memoryOptOut: typeof getLunaMemoryOptOut
    setMemoryOptOut: typeof setLunaMemoryOptOut
    listTools: typeof listLunaTools
    executeTool: typeof executeLunaTool
    setZone: typeof setLunaWorldZone
  }
  agents: {
    list: () => Promise<{ agents?: unknown }>
    brief: (key: string) => Promise<unknown>
  }
}

export function createGameGateway(): GameGateway {
  return {
    identity: {
      loadAvatar: gameApi.loadAvatar,
      loadAppearance: appearanceApi.loadAppearance,
      saveAvatar: gameApi.saveAvatar,
      saveAvatarModel: saveAvatarModel,
      loadOutfit: gameApi.loadOutfit,
      saveOutfit: gameApi.saveOutfit,
    },
    progression: {
      loadState: gameApi.loadGameState,
      acceptMission: gameApi.acceptMission,
      submitLook: gameApi.submitLook,
      talkToNpc: gameApi.talkToNpc,
      scorePreview: fashionApi.scorePreview,
      anchorClock: () => api('/api/game/clock', { method: 'POST' }),
    },
    inventory: {
      loadOwned: inventoryApi.loadOwnedItems,
    },
    wardrobe: {
      load: fashionApi.loadWardrobe,
      updateItem: fashionApi.updateWardrobeItem,
      deleteItem: fashionApi.deleteWardrobeItem,
      recordWear: fashionApi.recordWardrobeWear,
      scanAdd: fashionApi.scanAddGarment,
      updateMeta: fashionApi.updateWardrobeMeta,
      resetMeta: fashionApi.resetWardrobeMeta,
      wearHistory: fashionApi.loadWearHistory,
      recommendOutfits: fashionApi.loadOutfitRecommendations,
      updateLookMeta: fashionApi.updateLookMeta,
      duplicateLook: fashionApi.duplicateLook,
      shareLook: fashionApi.shareLook,
    },
    mall: {
      loadCatalog: fashionApi.loadMallCatalog,
      loadOwned: fashionApi.loadOwnedMall,
      buyClothing: fashionApi.buyClothing,
    },
    fashion: {
      listOutfits: fashionApi.listFashionOutfits,
      saveOutfit: fashionApi.saveFashionOutfit,
      deleteOutfit: fashionApi.deleteFashionOutfit,
      listBrands: fashionApi.listFashionBrands,
      createBrand: fashionApi.createFashionBrand,
      followBrand: fashionApi.followFashionBrand,
      listCollections: fashionApi.listBrandCollections,
      createCollection: fashionApi.createFashionCollection,
      setCollectionStatus: fashionApi.setFashionCollectionStatus,
      listShows: fashionApi.listRunwayShows,
      createShow: fashionApi.createRunwayShow,
      submitShowLook: fashionApi.submitRunwayLook,
      voteShow: fashionApi.voteRunwayShow,
      closeShow: fashionApi.closeRunwayShow,
      listMyBoutiques: fashionApi.loadMyBoutiques,
      addBoutiquePartner: fashionApi.addBoutiquePartner,
      removeBoutiquePartner: fashionApi.removeBoutiquePartner,
      loadBodyProfile: fashionApi.loadBodyProfile,
      updateBodyProfile: fashionApi.updateBodyProfile,
      loadBodyPresets: fashionApi.loadBodyPresets,
      loadSupplyCatalogue: fashionApi.loadSupplyCatalogue,
      placeSupplyOrder: fashionApi.placeSupplyOrder,
      loadFashionStudio: fashionApi.loadFashionStudio,
      upgradeFashionStudio: fashionApi.upgradeFashionStudio,
      buyStudioMaterial: fashionApi.buyStudioMaterial,
      listProductionOrders: fashionApi.listProductionOrders,
      startProduction: fashionApi.startProduction,
      advanceProduction: fashionApi.advanceProduction,
      cancelProduction: fashionApi.cancelProduction,
      loadSupplyOrders: fashionApi.loadSupplyOrders,
      setBoutiquePricing: fashionApi.setBoutiquePricing,
      hireBoutiqueStaff: fashionApi.hireBoutiqueStaff,
      loadBoutiques: fashionApi.loadBoutiques,
      buyFromBoutique: fashionApi.buyFromBoutique,
    },
    velaris: {
      loadCatalogue: fashionApi.loadVelarisCatalogue,
      buyPiece: fashionApi.buyVelarisPiece,
      generateMesh: fashionApi.generateJewelleryMesh,
      listDesigns: fashionApi.listJewelleryDesigns,
      listSavedDesigns: fashionApi.listSavedJewelleryDesigns,
    },
    tryon: { loadFitReport: fashionApi.loadFitReport },
    home: {
      loadBuild: homeApi.loadHomeBuild,
      loadVisitedBuild: homeApi.loadVisitedHomeBuild,
      saveBuild: homeApi.saveHomeBuild,
      loadAssignment: homeApi.loadHouseAssignment,
      proposeMoodboard: homeApi.proposeMoodboard,
      hostHousewarming: homeApi.hostHousewarming,
      uploadFloorPlan: homeApi.uploadFloorPlan,
      loadBuildHistory: homeApi.loadBuildHistory,
      restoreBuildRevision: homeApi.restoreBuildRevision,
      listTemplates: homeApi.listHomeTemplates,
      saveTemplate: homeApi.saveHomeTemplate,
      applyTemplate: homeApi.applyHomeTemplate,
    },
    world: createWorldGateway(),
    worldObjects: {
      list: worldObjectsApi.listWorldObjects,
      interact: worldObjectsApi.interactWorldObject,
    },
    echoes: {
      anchors: echoesApi.loadEchoAnchors,
      list: echoesApi.listEchoes,
      capture: echoesApi.captureEcho,
      inspect: echoesApi.inspectEcho,
      save: echoesApi.saveEchoToInspiration,
      forget: echoesApi.forgetMyEchoes,
      settings: echoesApi.loadEchoSettings,
      updateSettings: echoesApi.updateEchoSettings,
      trends: echoesApi.loadEchoTrends,
      report: echoesApi.reportEcho,
    },
    vehicles: {
      async listShared(activeOnly = false) {
        const query = activeOnly ? '?active_only=true' : ''
        const raw = await api<{ vehicles?: VehicleSessionInfo[] }>(`/api/vehicles${query}`)
        return raw.vehicles ?? []
      },
      async getSession(vehicleId = 'personal-cruiser') {
        const raw = await api<{ session?: VehicleSessionInfo }>(
          `/api/vehicles/${encodeURIComponent(vehicleId)}/session`,
        )
        return raw.session ?? null
      },
      postSession(action, snap, vehicleId = 'personal-cruiser') {
        return api(`/api/vehicles/${encodeURIComponent(vehicleId)}/session`, {
          method: 'POST',
          body: JSON.stringify({ action, position: [snap.x, 0, snap.z], yaw: snap.yaw }),
        })
      },
      async getGarage() {
        const raw = await api<{ vehicles?: { vehicle_id: string; nickname: string; model_type: string; primary_color: string; trim_color: string; is_active: boolean }[] }>('/api/vehicles/garage')
        return raw.vehicles ?? []
      },
      customiseVehicle(vehicleId, patch) {
        return api(`/api/vehicles/${encodeURIComponent(vehicleId)}/customise`, {
          method: 'PUT',
          body: JSON.stringify(patch),
        })
      },
    },
    social: {
      listFriends: socialApi.listFriends,
      listFriendRequests: socialApi.listFriendRequests,
      sendFriendRequest: socialApi.sendFriendRequest,
      acceptFriendRequest: socialApi.acceptFriendRequest,
      listSuggestions: socialApi.listSuggestions,
      blockUser: socialApi.blockUser,
      muteUser: socialApi.muteUser,
      reportUser: socialApi.reportUser,
      listHomeInvites: socialApi.listHomeInvites,
      inviteHomeVisit: socialApi.inviteHomeVisit,
      acceptHomeInvite: socialApi.acceptHomeInvite,
      revokeHomeVisit: socialApi.revokeHomeVisit,
      listHomeGrants: socialApi.listHomeGrants,
      grantHomeAccess: socialApi.grantHomeAccess,
      revokeHomeAccess: socialApi.revokeHomeAccess,
      createSwap: socialApi.createSwap,
      listSwaps: socialApi.listSwaps,
      returnSwap: socialApi.returnSwap,
      loadDiary: socialApi.loadDiary,
      listCareers: socialApi.listCareers,
      listCareerProjects: socialApi.listCareerProjects,
      startCareerProject: socialApi.startCareerProject,
      claimCareerProject: socialApi.claimCareerProject,
      listCommissions: socialApi.listCommissions,
      acceptCommission: socialApi.acceptCommission,
      dismissCommission: socialApi.dismissCommission,
      claimCommission: socialApi.claimCommission,
      listCommunities: socialApi.listCommunities,
      joinCommunity: socialApi.joinCommunity,
      createCommunity: socialApi.createCommunity,
      getCommunity: socialApi.getCommunity,
      listCommunityPosts: socialApi.listCommunityPosts,
      createCommunityPost: socialApi.createCommunityPost,
      decideCommunityMember: socialApi.decideCommunityMember,
      getCommunityProgress: socialApi.getCommunityProgress,
      listCommunityEvents: socialApi.listCommunityEvents,
      createCommunityEvent: socialApi.createCommunityEvent,
      joinCommunityEvent: socialApi.joinCommunityEvent,
      leaveCommunityEvent: socialApi.leaveCommunityEvent,
      cancelCommunityEvent: socialApi.cancelCommunityEvent,
      listCommunityProjects: socialApi.listCommunityProjects,
      createCommunityProject: socialApi.createCommunityProject,
      contributeCommunityProject: socialApi.contributeCommunityProject,
      listCommunityProposals: socialApi.listCommunityProposals,
      createCommunityProposal: socialApi.createCommunityProposal,
      voteCommunityProposal: socialApi.voteCommunityProposal,
      resolveCommunityProposal: socialApi.resolveCommunityProposal,
      listPets: socialApi.listPets,
      adoptPet: socialApi.adoptPet,
      carePet: socialApi.carePet,
      updatePet: socialApi.updatePet,
      listReminders: socialApi.listReminders,
      listCollections: socialApi.listCollections,
      saveCollection: socialApi.saveCollection,
      restoreCollection: socialApi.restoreCollection,
      deleteCollection: socialApi.deleteCollection,
      loadTimeline: socialApi.loadTimeline,
      listMemoryFavourites: socialApi.listMemoryFavourites,
      addMemoryFavourite: socialApi.addMemoryFavourite,
      removeMemoryFavourite: socialApi.removeMemoryFavourite,
      completeReminder: socialApi.completeReminder,
      createReminder: socialApi.createReminder,
      submitMinigame: socialApi.submitMinigame,
      rollQuest: socialApi.rollQuest,
      completeQuest: socialApi.completeQuest,
      rollCommissions: socialApi.rollCommissions,
      completeCommission: socialApi.completeCommission,
      packTravel: socialApi.packTravel,
      claimGardenSecret: socialApi.claimGardenSecret,
      claimRooftopSecret: socialApi.claimRooftopSecret,
      dailyClaim: socialApi.dailyClaim,
      weeklyClaim: socialApi.weeklyClaim,
    },
    npcLife: {
      listBusinesses: npcLifeApi.npcBusinesses,
      patronizeBusiness: npcLifeApi.patronizeNpcBusiness,
      socialBonds: npcLifeApi.loadNpcSocialBonds,
      interact: npcLifeApi.npcLifeInteract,
    },
    events: {
      listInvitations: eventsApi.listInvitations,
      respondInvitation: eventsApi.respondInvitation,
      attendInvitation: eventsApi.attendInvitation,
      submitRunway: eventsApi.submitRunway,
      getBattle: eventsApi.getBattle,
      submitBattle: eventsApi.submitBattle,
      voteBattle: eventsApi.voteBattle,
      captureObjectUrl: eventsApi.captureObjectUrl,
    },
    creator: {
      listCreations: creatorApi.listCreations,
      createCreation: creatorApi.createCreation,
      getCreation: creatorApi.getCreation,
      publishCreation: creatorApi.publishCreation,
      searchListings: creatorApi.searchListings,
      purchaseListing: creatorApi.purchaseListing,
      listOwned: creatorApi.listOwned,
      listMyListings: creatorApi.listMyListings,
      updateListing: creatorApi.updateListing,
      delistListing: creatorApi.delistListing,
      requestRefund: creatorApi.requestRefund,
      listRefunds: creatorApi.listRefunds,
      updateCreation: creatorApi.updateCreation,
      mergeCreationScene: creatorApi.mergeCreationScene,
      discoverCreations: creatorApi.discoverCreations,
      submitCreationForPublication: creatorApi.submitCreationForPublication,
      reportCreation: creatorApi.reportCreation,
      moderateCreation: creatorApi.moderateCreation,
    },
    creative: {
      listStories: studio.listStories,
      getStory: studio.getStory,
      startStory: studio.startStory,
      advanceStory: studio.advanceStory,
      resetStory: studio.resetStory,
      listStoryAchievements: studio.listStoryAchievements,
      listAlbums: studio.listAlbums,
      createAlbum: studio.createAlbum,
      getAlbum: studio.getAlbum,
      updateAlbum: studio.updateAlbum,
      deleteAlbum: studio.deleteAlbum,
      addAlbumItem: studio.addAlbumItem,
      removeAlbumItem: studio.removeAlbumItem,
      exportAlbum: studio.exportAlbum,
      listDestinationVisits: studio.listDestinationVisits,
      visitDestination: studio.visitDestination,
      listInteractiveObjects: studio.listInteractiveObjects,
      interactWithObject: studio.interactWithObject,
      getCreatorProfile: studio.getCreatorProfile,
      updateCreatorProfile: studio.updateCreatorProfile,
    },
    captures: {
      list: eventsApi.listCaptures,
      save: eventsApi.saveCapture,
    },
    npcs: {
      list: () => api('/api/npcs'),
      setEnabled: (npcId: string, enabled: boolean) => api(`/api/npcs/${encodeURIComponent(npcId)}`, {
        method: 'PUT',
        body: JSON.stringify({ enabled }),
      }),
      interact: (npcId: string, opts?: { hour?: number; lunaPresent?: boolean }) => {
        const params = new URLSearchParams()
        if (typeof opts?.hour === 'number') params.set('hour', String(opts.hour))
        if (opts?.lunaPresent) params.set('luna_present', 'true')
        const qs = params.toString()
        return api<{ reply: string; name?: string }>(`/api/npcs/${encodeURIComponent(npcId)}/interact${qs ? `?${qs}` : ''}`, { method: 'POST' })
      },
      forget: (npcId: string) => api(`/api/npcs/${encodeURIComponent(npcId)}/relationship`, { method: 'DELETE' }),
    },
    npcDepth: {
      personas: npcDepthPersonas,
      state: npcDepthState,
      interact: npcDepthInteract,
    },
    lunaAutonomy: {
      context: lunaAutonomyContext,
    },
    style: {
      getPassport: styleApi.getPassport,
      getColourQuiz: styleApi.getColourQuiz,
      submitColourQuiz: styleApi.submitColourQuiz,
      getColourSeason: styleApi.getColourSeason,
      getForecast: styleApi.getForecast,
      rateForecast: styleApi.rateForecast,
      getThriftMarket: styleApi.getThriftMarket,
      buyThrift: styleApi.buyThrift,
      upcycleThrift: styleApi.upcycleThrift,
      getMagazine: styleApi.getMagazine,
      generateMagazine: styleApi.generateMagazine,
      startDance: styleApi.startDance,
      scoreDance: styleApi.scoreDance,
      getCostumeBriefs: styleApi.getCostumeBriefs,
      submitCostume: styleApi.submitCostume,
      scoreCapsule: styleApi.scoreCapsule,
      photoMatchTags: styleApi.photoMatchTags,
      saveStyleLook: styleApi.saveStyleLook,
      downloadStyleSvg: styleApi.downloadStyleSvg,
      downloadStylePng: styleApi.downloadStylePng,
    },
    luna: {
      companion: () => api<LunaCompanionRow>('/api/luna/companion'),
      saveCompanion: (patch: Record<string, unknown>) => api<LunaCompanionRow>('/api/luna/companion', {
        method: 'PUT',
        body: JSON.stringify(patch),
      }),
      briefing: () => api<Record<string, unknown>>('/api/luna/briefing'),
      proactive: getLunaProactive,
      dismissProactive: dismissLunaProactive,
      proactiveConfig: getLunaProactiveConfig,
      setProactiveConfig: setLunaProactiveConfig,
      chat: askLuna,
      history: getLunaHistory,
      capabilities: getLunaCapabilities,
      listMemory: listLunaMemory,
      deleteMemory: deleteLunaMemory,
      memoryOptOut: getLunaMemoryOptOut,
      setMemoryOptOut: setLunaMemoryOptOut,
      listTools: listLunaTools,
      executeTool: executeLunaTool,
      setZone: setLunaWorldZone,
    },
    agents: {
      list: () => api<{ agents?: unknown }>('/api/agents'),
      brief: key => api<unknown>(`/api/agents/${encodeURIComponent(key)}/brief`),
    },
  }
}
