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
import { getLunaProactive, setLunaWorldZone } from '../../lib/lunaChat'
import * as gameApi from '../net/gameApi'
import * as fashionApi from '../net/fashionApi'
import * as homeApi from '../net/homeApi'
import * as socialApi from '../net/socialApi'
import * as eventsApi from '../net/eventsApi'
import * as styleApi from '../net/styleApi'
import * as worldObjectsApi from '../net/worldObjectsApi'
import { saveAvatarModel, type AvatarModelSpec } from '../../lib/avatarModel'
import { createWorldGateway, type WorldGateway } from '../../world/worldGateway'

export interface LunaCompanionRow {
  shell_color: string; eye_color: string; accent_color: string; accessory: string; theme: string
}

export interface GameGateway {
  identity: {
    loadAvatar: typeof gameApi.loadAvatar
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
  }
  /** WYA wardrobe (the one wardrobe; TryOn/VELARIS purchases land here). */
  wardrobe: {
    load: typeof fashionApi.loadWardrobe
    updateItem: typeof fashionApi.updateWardrobeItem
    deleteItem: typeof fashionApi.deleteWardrobeItem
    recordWear: typeof fashionApi.recordWardrobeWear
    scanAdd: typeof fashionApi.scanAddGarment
  }
  mall: {
    loadCatalog: typeof fashionApi.loadMallCatalog
    loadOwned: typeof fashionApi.loadOwnedMall
    buyClothing: typeof fashionApi.buyClothing
  }
  /** VELARIS jewellery catalogue + workshop generation. */
  velaris: {
    loadCatalogue: typeof fashionApi.loadVelarisCatalogue
    buyPiece: typeof fashionApi.buyVelarisPiece
    generateMesh: typeof fashionApi.generateJewelleryMesh
    listDesigns: typeof fashionApi.listJewelleryDesigns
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
    proposeMoodboard: typeof homeApi.proposeMoodboard
    hostHousewarming: typeof homeApi.hostHousewarming
    uploadFloorPlan: typeof homeApi.uploadFloorPlan
  }
  /** Headless world runtime port (sessions, objects, journey, activities). */
  world: WorldGateway
  worldObjects: {
    list: typeof worldObjectsApi.listWorldObjects
    interact: typeof worldObjectsApi.interactWorldObject
  }
  social: {
    listPets: typeof socialApi.listPets
    claimGardenSecret: typeof socialApi.claimGardenSecret
    claimRooftopSecret: typeof socialApi.claimRooftopSecret
  }
  captures: {
    list: typeof eventsApi.listCaptures
    save: typeof eventsApi.saveCapture
  }
  style: {
    getForecast: typeof styleApi.getForecast
    generateMagazine: typeof styleApi.generateMagazine
    getColourSeason: typeof styleApi.getColourSeason
  }
  luna: {
    companion: () => Promise<LunaCompanionRow>
    briefing: () => Promise<Record<string, unknown>>
    proactive: typeof getLunaProactive
    setZone: typeof setLunaWorldZone
  }
}

export function createGameGateway(): GameGateway {
  return {
    identity: {
      loadAvatar: gameApi.loadAvatar,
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
    },
    wardrobe: {
      load: fashionApi.loadWardrobe,
      updateItem: fashionApi.updateWardrobeItem,
      deleteItem: fashionApi.deleteWardrobeItem,
      recordWear: fashionApi.recordWardrobeWear,
      scanAdd: fashionApi.scanAddGarment,
    },
    mall: {
      loadCatalog: fashionApi.loadMallCatalog,
      loadOwned: fashionApi.loadOwnedMall,
      buyClothing: fashionApi.buyClothing,
    },
    velaris: {
      loadCatalogue: fashionApi.loadVelarisCatalogue,
      buyPiece: fashionApi.buyVelarisPiece,
      generateMesh: fashionApi.generateJewelleryMesh,
      listDesigns: fashionApi.listJewelleryDesigns,
    },
    tryon: { loadFitReport: fashionApi.loadFitReport },
    home: {
      loadBuild: homeApi.loadHomeBuild,
      loadVisitedBuild: homeApi.loadVisitedHomeBuild,
      saveBuild: homeApi.saveHomeBuild,
      proposeMoodboard: homeApi.proposeMoodboard,
      hostHousewarming: homeApi.hostHousewarming,
      uploadFloorPlan: homeApi.uploadFloorPlan,
    },
    world: createWorldGateway(),
    worldObjects: {
      list: worldObjectsApi.listWorldObjects,
      interact: worldObjectsApi.interactWorldObject,
    },
    social: {
      listPets: socialApi.listPets,
      claimGardenSecret: socialApi.claimGardenSecret,
      claimRooftopSecret: socialApi.claimRooftopSecret,
    },
    captures: {
      list: eventsApi.listCaptures,
      save: eventsApi.saveCapture,
    },
    style: {
      getForecast: styleApi.getForecast,
      generateMagazine: styleApi.generateMagazine,
      getColourSeason: styleApi.getColourSeason,
    },
    luna: {
      companion: () => api<LunaCompanionRow>('/api/luna/companion'),
      briefing: () => api<Record<string, unknown>>('/api/luna/briefing'),
      proactive: getLunaProactive,
      setZone: setLunaWorldZone,
    },
  }
}
