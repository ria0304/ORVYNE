# ORVYNE Capability Matrix

> Generated from code and configuration by `ar-vr/scripts/capability_matrix.py`.
> Do not hand-edit. `real` = working implementation/configuration, `mock` = fixtures,
> `unavailable` = not configured/installed/unverified/frozen. Live service reachability
> is reported separately by `/api/health`.

Generated: 2026-12-18T16:44:37Z

## Summary

| Status | Count |
|---|---|
| real | 6 |
| mock | 0 |
| unavailable | 5 |

## Capabilities

| Key | Capability | Status | Detail | Source |
|---|---|---|---|---|
| downstream:batisse | BATISSE floor-plan geometry | real | adapter implemented; live reachability is reported by /api/health | services.batisse_service |
| downstream:wya | WYA wardrobe intelligence | real | adapter implemented; live reachability is reported by /api/health | services.wya_service |
| downstream:tryon | TryOn fitting previews | real | adapter implemented; live reachability is reported by /api/health | services.tryon_service |
| downstream:velaris | VELARIS jewellery atelier | real | adapter implemented; live reachability is reported by /api/health | services.velaris_service |
| luna:chat | Luna chat | real | LUNA_CHAT_MODE=live via the WYA Luna router | config.LUNA_CHAT_MODE |
| ml:velaris_classifiers | VELARIS jewellery classifiers | unavailable | CHECKPOINT_MISSING | model_readiness |
| ml:avatar_reconstruction | Photo-replica avatar reconstruction (CPU provider + optional GPU provider) | unavailable | INFERENCE_UNVERIFIED (installed/configured, but no successful inference was verified here) | model_readiness |
| ml:luna_ai | Luna conversational AI | unavailable | NOT_CONFIGURED | model_readiness |
| ml:velaris_beauty | VELARIS presentation renders (Hugging Face) | unavailable | NOT_CONFIGURED | model_readiness |
| presence:database | Presence (database outbox) | real | verified default transport | presence_store |
| presence:redis | Presence (Redis transport) | unavailable | not configured | presence_store |

## Feature scope

Profile `full`; the four loops are `walk_lane`, `enter_venue`, `try_outfits`, `talk_luna`.

| Feature | Core loop | Enabled | Path prefixes |
|---|---|---|---|
| Walk the Lane (`walk_lane`) | yes | yes | `/api/world`, `/api/presence`, `/api/navigation` |
| Enter a venue (`enter_venue`) | yes | yes | `/api/room`, `/api/npcs`, `/api/npc-depth`, `/api/game` |
| Try outfits (`try_outfits`) | yes | yes | `/api/wardrobe`, `/api/tryon`, `/api/inventory`, `/api/style` |
| Talk to Luna (`talk_luna`) | yes | yes | `/api/luna` |
| Avatar creation (`avatar`) | no | yes | `/api/avatar` |
| Home build & floor plan (`home_build`) | no | yes | `/api/home`, `/api/batisse` |
| Jewellery atelier (`jewellery`) | no | yes | `/api/jewellery`, `/api/velaris` |
| Crafting (`crafting`) | no | yes | `/api/crafting` |
| Pets (`pets`) | no | yes | `/api/pets` |
| Careers (`careers`) | no | yes | `/api/careers` |
| Communities (`communities`) | no | yes | `/api/communities` |
| Marketplace (`marketplace`) | no | yes | `/api/marketplace` |
| Stories & Book of Fate (`stories`) | no | yes | `/api/stories` |
| Echoes (`echoes`) | no | yes | `/api/echoes` |
| Friends & social (`social`) | no | yes | `/api/social` |
| Creator studio (`creation_studio`) | no | yes | `/api/creations`, `/api/creators` |
| Vehicles (`vehicles`) | no | yes | `/api/vehicles` |
| Economy & mall (`economy`) | no | yes | `/api/economy`, `/api/mall` |
| Photo albums (`albums`) | no | yes | `/api/albums` |
| Memories timeline (`memories`) | no | yes | `/api/memories` |
| Commissions (`commissions`) | no | yes | `/api/commissions` |
| AI agents & experiences (`ai_agents`) | no | yes | `/api/agents`, `/api/ai`, `/api/experiences` |
| Moderation (`moderation`) | no | yes | `/api/moderation` |
