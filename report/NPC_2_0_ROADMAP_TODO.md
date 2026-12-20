# ORVYNE — NPC 2.0 remaining work

Status legend: `[~]` partial / foundation in place, needs completion.

Completed items were removed from this tracker; they remain in git history.
The implemented backend modules live in `ar-vr/backend/app/npc_*.py` with
tests in `ar-vr/tests/test_npc_*.py`.


Status legend: `[ ]` not started, `[~]` in progress / partial foundation, `[x]` done.

---

## 1. Independent NPC life simulation
Core priority: NPCs should have their own lives independent of player interaction.

- [~] Make NPCs travel between home, work, shops and recreational locations.
- [~] Give NPCs personal objectives.
- [~] Make NPCs respond to unexpected events.
- [~] Make NPCs remember where they were going.
- [~] Give NPCs personal habits.
- [~] Make NPCs react to local events.
- [~] Allow NPCs to develop new routines over time.
- [~] Allow NPCs to abandon old routines.

Example: An NPC who normally works at a cafe might get promoted, start working different hours, move homes and begin visiting a new social group. These changes should persist.

## 2. NPC personality system
Each NPC should feel like a different individual.

- [~] Make personality affect career decisions.

Important: Personality should influence actual behaviour and decisions, not just dialogue generation.

## 3. NPC memory system
Core priority: NPCs should remember what happens to them.

- [~] Implement location-based memories.
- [~] Allow NPCs to remember promises.
- [~] Allow NPCs to remember the player's previous decisions.
- [~] Allow NPCs to remember important events involving friends.

Example: If the player helps an NPC find employment, that NPC should remember the favour months later. They might introduce the player to a friend or offer assistance in return.

## 4. NPC emotional intelligence
NPCs should have emotions that change according to their experiences.

- [~] Make emotions influence dialogue.

## 5. NPC relationships and social networks
Core priority: NPCs should have relationships with each other, not just with the player.

- [~] Implement romantic relationships.
- [~] Implement professional relationships.
- [~] Implement colleague relationships.
- [~] Implement neighbour relationships.
- [~] Implement jealousy between NPCs.
- [~] Implement social groups.
- [~] Implement friend circles.
- [~] Implement workplace friendships.
- [~] Implement social invitations.

Example: Two NPCs might become friends because they work together. Later, one might introduce the other to the player. If the player insults one of them, the other could react based on their loyalty and personality.

## 6. NPC conversation and intelligence
NPC dialogue should feel contextual and natural.

- [~] Implement conversation history.
- [~] Implement event-aware conversations.
- [~] Implement storytelling.
- [~] Implement jokes and humour.

## 7. NPC occupations and careers
NPCs should participate in the economic and professional life of ORVYNE.

- [~] Implement workplace relationships.
- [~] Implement workplace conflicts.
- [~] Implement workplace reputation.
- [~] Implement business partnerships.
- [~] Implement NPC customers.
- [~] Implement NPC suppliers.
- [~] Implement NPC service providers.
- [~] Make NPC occupations affect their schedules.

Possible occupations:
- Shopkeeper
- Restaurant owner
- Chef
- Waiter
- Delivery worker
- Doctor
- Nurse
- Teacher
- Student
- Engineer
- Designer
- Architect
- Artist
- Musician
- Mechanic
- Taxi driver
- Security worker
- Office employee
- Entrepreneur
- Real estate agent
- Property manager
- Freelancer
- Construction worker
- Event organiser
- Fitness instructor
- Photographer
- Content creator

## 8. NPC economy and financial lives
NPCs should have their own financial circumstances.

- [~] Implement financial goals.
- [~] Implement financial emergencies.
- [~] Implement financial stability.
- [~] Implement wealth progression.
- [~] Implement poverty and financial hardship.
- [~] Implement purchasing preferences.
- [~] Implement customer loyalty.
- [~] Implement economic consequences of player actions.
- [~] Implement NPC demand affecting local businesses.
- [~] Implement economic changes over time.

## 9. NPC housing and domestic life
NPCs should have places where they live and personal lives outside their jobs.

- [~] Implement household memberships.
- [~] Implement domestic schedules.
- [~] Implement cooking.
- [~] Implement home decoration preferences.
- [~] Implement furniture ownership.
- [~] Implement household inventory.
- [~] Implement household disputes.
- [~] Implement family routines.
- [~] Implement visitors.
- [~] Implement invitations.
- [~] Implement home privacy.
- [~] Implement household relationships.
- [~] Implement neighbourhood attachment.

## 10. NPC families and life stages
This is a major expansion that can make ORVYNE feel genuinely alive.

- [~] Implement grandparents.
- [~] Implement extended family.
- [~] Implement family histories.
- [~] Implement family disagreements.
- [~] Implement family support systems.
- [~] Implement family financial relationships.
- [~] Implement changing responsibilities.
- [~] Implement intergenerational relationships.
- [~] Implement family reputation.
- [~] Implement NPC life-history records.

For life-stage progression, use a deliberate simulation model. Don't simply age NPCs arbitrarily or create family members without persistent identity and relationship consistency.

## 11. NPC activities and hobbies
NPCs should do things because they want to, not because the player triggers them.

- [~] Implement exercise.
- [~] Implement running.
- [~] Implement cooking.
- [~] Implement reading.
- [~] Implement gaming.
- [~] Implement music.
- [~] Implement dancing.
- [~] Implement painting.
- [~] Implement photography.
- [~] Implement swimming.
- [~] Implement sports.
- [~] Implement sightseeing.
- [~] Implement watching performances.
- [~] Implement attending events.
- [~] Implement visiting friends.

## 12. NPC navigation and physical behaviour
NPCs need to move naturally and interact properly with their environment.

- [~] Implement dynamic obstacle avoidance.
- [~] Implement crowd navigation.
- [~] Implement stairs and elevators.
- [~] Implement navigation priorities.
- [~] Implement collision avoidance.
- [~] Implement movement styles based on physical condition.
- [~] Implement contextual idle animations.
- [~] Implement personal space.
- [~] Implement interaction positioning.
- [~] Implement animation transitions.
- [~] Implement interaction interruption.
- [~] Prevent NPCs from walking through walls, furniture and other characters.

## 13. NPC awareness and perception
NPCs should know what is happening around them, within realistic perception limits.

- [~] Implement environmental awareness.
- [~] Implement crowd awareness.
- [~] Implement object recognition.
- [~] Implement event awareness.
- [~] Implement suspicious-behaviour detection.

## 14. NPC reactions to player actions
NPCs should react to what the player actually does.

- [~] Implement reputation-based reactions.
- [~] Implement reactions to purchases.
- [~] Implement reactions to player reputation.
- [~] Implement reactions to player-owned businesses.
- [~] Implement reactions to player-owned homes.

## 15. NPC-to-NPC autonomous interactions
Core priority: This is one of the most important features for making the world feel alive.

- [~] Allow NPCs to give gifts.
- [~] Allow NPCs to reconcile.
- [~] Allow NPCs to compete.

## 16. NPC knowledge, gossip and rumours
NPCs should have different knowledge depending on their experiences and social connections.

- [~] Implement knowledge verification.
- [~] Implement misinformation.
- [~] Implement information requests.
- [~] Implement local community knowledge.
- [~] Implement reputation propagation.

## 17. NPC decision-making system
NPCs should make decisions using their own circumstances.

- [~] Implement long-term goals.
- [~] Implement conflicting goals.
- [~] Implement goal abandonment.
- [~] Implement risk assessment.
- [~] Implement opportunity assessment.
- [~] Implement memory influences.
- [~] Implement graceful recovery from failed decisions.

Recommendation: Use a hybrid architecture:
- Behaviour trees or state machines for physical actions.
- Utility AI for selecting goals and activities.
- Schedules for predictable life routines.
- Memory and relationship systems for personal context.
- LLMs for selected conversations and complex language tasks.

Do not use an LLM for every NPC movement or decision. That would be unnecessarily expensive, slow and difficult to keep consistent.

## 18. NPC reputation and social standing


## 19. NPC events and life milestones
NPCs should experience important events throughout their lives.

- [~] Implement celebrations.
- [~] Implement relationship milestones.
- [~] Implement personal disappointments.
- [~] Implement community events.
- [~] Implement local festivals.
- [~] Implement public celebrations.
- [~] Implement event participation decisions.
- [~] Implement consequences of missed events.

## 20. NPC interaction with the world
NPCs should understand that ORVYNE is a world with persistent objects, businesses and locations.

- [~] Allow NPCs to purchase products.
- [~] Allow NPCs to use services.
- [~] Allow NPCs to interact with elevators.
- [~] Allow NPCs to interact with event objects.
- [~] Allow NPCs to participate in shared activities.
- [~] Allow NPCs to create persistent changes where authorised.

## 21. NPC transportation and vehicles

- [~] Implement NPC vehicle preferences.
- [~] Implement parking.
- [~] Implement driver behaviour.
- [~] Implement vehicle-sharing.
- [~] Implement carpooling.
- [~] Implement transportation costs.
- [~] Implement transportation delays.
- [~] Implement traffic-aware navigation.

## 22. NPC safety and emergency behaviour

- [~] Implement emergency service interactions.
- [~] Prevent NPCs from entering unsafe or inaccessible areas.

## 23. NPC multiplayer and cross-instance consistency
Critical for ORVYNE. Because ORVYNE is a persistent interconnected world, NPCs must not behave like separate copies of the same character on different gateways.

- [~] Implement cross-gateway state synchronisation.
- [~] Implement distributed NPC presence.
- [~] Implement NPC handoff between regions.
- [~] Implement NPC handoff between gateways.
- [~] Implement NPC state conflict resolution.
- [~] Implement idempotent NPC actions.
- [~] Implement event-driven NPC state updates.
- [~] Implement shared NPC movement state.
- [~] Implement NPC reconnect recovery.
- [~] Ensure players in different sessions observe consistent important NPC events.

## 24. NPC population and world density

- [~] Implement visitor populations.
- [~] Implement population migration.
- [~] Implement crowd simulation.

## 25. NPC uniqueness and individuality

- [~] Generate unique names.
- [~] Generate unique life histories.
- [~] Generate unique occupations.
- [~] Generate unique preferences.
- [~] Generate unique daily routines.
- [~] Implement cultural and regional differences where appropriate.

## 26. NPC dialogue voice and animation

- [~] Implement lip synchronisation.
- [~] Implement reactions during interruptions.

## 27. NPC quests, opportunities and player-independent stories
NPCs should not exist only to distribute quests to players.

- [~] Allow NPCs to have personal objectives.
- [~] Allow NPCs to introduce players to others.
- [~] Allow NPCs to create business opportunities.
- [~] Allow players to influence NPC stories.

## 28. NPC business ownership and entrepreneurship

- [~] Allow NPCs to open restaurants.
- [~] Allow NPCs to manage stock.
- [~] Allow NPCs to compete with other businesses.
- [~] Allow NPCs to collaborate with businesses.
- [~] Allow NPCs to form partnerships.
- [~] Allow NPCs to expand businesses.

## 29. NPC education and skills

- [~] Implement education history.
- [~] Implement school attendance.
- [~] Implement university attendance where relevant.
- [~] Implement learning preferences.
- [~] Implement skill decay where appropriate.
- [~] Implement skill-based employment opportunities.
- [~] Implement skill-based economic outcomes.
- [~] Implement personal learning goals.

## 30. NPC performance, reliability and developer tools
This is essential. A sophisticated NPC system is useless if it becomes too expensive or unreliable to operate.

- [~] Implement NPC state snapshots.
- [~] Implement event sourcing for important actions.
- [~] Implement simulation recovery.
- [~] Implement simulation monitoring.
- [~] Implement schedule inspection tools.
- [~] Implement NPC simulation performance metrics.
- [~] Implement AI request budgets.
- [~] Implement caching.
- [~] Implement rate limiting.
- [~] Implement NPC simulation load testing.
- [~] Implement multiplayer consistency testing.

## 31. Advanced systems that could make ORVYNE NPCs exceptional
These are ambitious features, but they would differentiate ORVYNE from a conventional game populated by scripted characters.

### A. Living social ecosystem
- [~] NPCs form communities, establish friendships, create social groups, influence each other and develop their own social history.

### B. Autonomous economy
- [~] NPCs work, earn, spend, save, buy, sell, establish businesses and affect the economy without waiting for players.

### C. Persistent life histories
- [~] Every important NPC has a continuous personal history, with relationships, achievements, failures and life changes.

### D. Emergent community events
- [~] NPCs organise celebrations, gatherings, competitions, social activities and business events on their own.

### E. Individual AI identities
- [~] Important NPCs have consistent conversational identities, personal memories, individual goals and context-sensitive responses.

### F. World history
