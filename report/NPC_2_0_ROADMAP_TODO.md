# ORVYNE — NPC System Enhancement Roadmap (NPC 2.0)
## From scripted characters to persistent virtual inhabitants

Status legend: `[ ]` not started, `[~]` in progress / partial foundation, `[x]` done.

---

## 1. Independent NPC life simulation
Core priority: NPCs should have their own lives independent of player interaction.

- [x] Give every NPC a persistent identity.
- [x] Give every NPC a unique daily routine.
- [x] Create wake-up and sleep schedules.
- [~] Make NPCs travel between home, work, shops and recreational locations.
- [~] Give NPCs personal objectives.
- [x] Allow NPCs to change their plans throughout the day.
- [~] Make NPCs respond to unexpected events.
- [~] Make NPCs remember where they were going.
- [x] Allow NPCs to cancel activities.
- [x] Allow NPCs to make spontaneous decisions.
- [x] Give NPCs preferred locations.
- [x] Give NPCs favourite activities.
- [~] Give NPCs personal habits.
- [x] Give NPCs recurring weekly schedules.
- [x] Give NPCs holidays and special-day routines.
- [x] Make NPCs react to changes in weather.
- [x] Make NPCs react to day/night cycles.
- [~] Make NPCs react to crowded and empty areas.
- [~] Make NPCs react to local events.
- [x] Make NPCs react to changes in their financial situation.
- [~] Allow NPCs to develop new routines over time.
- [~] Allow NPCs to abandon old routines.
- [x] Make NPCs continue their lives when players are offline.
- [x] Implement offline simulation for NPCs without continuously running every character.
- [x] Persist important life changes across server restarts.
- [x] Ensure NPCs don't reset to their original state when a player leaves an area.

Example: An NPC who normally works at a cafe might get promoted, start working different hours, move homes and begin visiting a new social group. These changes should persist.

## 2. NPC personality system
Each NPC should feel like a different individual.

- [x] Create a personality profile for every NPC.
- [x] Add introversion and extroversion.
- [x] Add confidence.
- [x] Add friendliness.
- [x] Add aggression.
- [x] Add patience.
- [x] Add curiosity.
- [x] Add intelligence.
- [x] Add empathy.
- [x] Add ambition.
- [x] Add generosity.
- [x] Add honesty.
- [x] Add humour.
- [x] Add competitiveness.
- [x] Add risk tolerance.
- [x] Add emotional stability.
- [x] Add trustfulness.
- [x] Add independence.
- [x] Add discipline.
- [x] Add impulsiveness.
- [x] Add adaptability.
- [x] Add personal values.
- [x] Add personal beliefs.
- [x] Add fears.
- [x] Add insecurities.
- [x] Add preferences.
- [x] Add dislikes.
- [x] Add interests.
- [x] Add personal boundaries.
- [x] Add communication style.
- [x] Add decision-making tendencies.
- [x] Make personality affect dialogue.
- [x] Make personality affect relationships.
- [~] Make personality affect career decisions.
- [x] Make personality affect conflict resolution.
- [x] Make personality affect reactions to the player.

Important: Personality should influence actual behaviour and decisions, not just dialogue generation.

## 3. NPC memory system
Core priority: NPCs should remember what happens to them.

- [x] Implement short-term memory.
- [x] Implement long-term memory.
- [x] Implement episodic memory.
- [x] Implement social memory.
- [x] Implement emotional memory.
- [~] Implement location-based memories.
- [x] Implement event-based memories.
- [x] Implement player interaction memories.
- [x] Implement relationship memories.
- [x] Implement memory importance scoring.
- [x] Implement memory decay.
- [x] Implement memory reinforcement.
- [x] Implement memory summarisation.
- [x] Implement memory retrieval based on context.
- [x] Allow NPCs to remember conversations.
- [~] Allow NPCs to remember promises.
- [x] Allow NPCs to remember broken promises.
- [x] Allow NPCs to remember gifts.
- [x] Allow NPCs to remember insults.
- [x] Allow NPCs to remember favours.
- [x] Allow NPCs to remember betrayals.
- [x] Allow NPCs to remember previous conflicts.
- [~] Allow NPCs to remember the player's previous decisions.
- [~] Allow NPCs to remember important events involving friends.
- [x] Allow NPCs to share memories with other NPCs.
- [x] Allow NPCs to distinguish between witnessed events and rumours.
- [x] Make memories affect future behaviour.
- [x] Prevent NPCs from claiming memories they never experienced.
- [x] Implement memory privacy and ownership.
- [x] Persist important memories across sessions.

Example: If the player helps an NPC find employment, that NPC should remember the favour months later. They might introduce the player to a friend or offer assistance in return.

## 4. NPC emotional intelligence
NPCs should have emotions that change according to their experiences.

- [x] Implement an emotional state system.
- [x] Add happiness.
- [x] Add sadness.
- [x] Add anger.
- [x] Add fear.
- [x] Add excitement.
- [x] Add anxiety.
- [x] Add jealousy.
- [x] Add embarrassment.
- [x] Add frustration.
- [x] Add loneliness.
- [x] Add affection.
- [x] Add disappointment.
- [x] Add curiosity.
- [x] Add gratitude.
- [x] Add confidence.
- [x] Add emotional exhaustion.
- [x] Implement mood transitions.
- [x] Implement emotional recovery.
- [~] Make emotions influence dialogue.
- [~] Make emotions influence movement and animation.
- [x] Make emotions influence decision-making.
- [x] Make NPCs hide their emotions when appropriate.
- [x] Make NPCs express emotions differently depending on personality.
- [x] Make NPCs react differently to the same event.
- [x] Make NPCs remember emotionally significant experiences.
- [x] Implement emotional triggers.
- [x] Implement emotional thresholds.
- [x] Implement emotional contagion between NPCs.
- [x] Prevent random and contradictory mood changes.

## 5. NPC relationships and social networks
Core priority: NPCs should have relationships with each other, not just with the player.

- [x] Implement NPC-to-NPC relationships.
- [x] Implement friendship.
- [x] Implement close friendship.
- [x] Implement acquaintances.
- [x] Implement family relationships.
- [~] Implement romantic relationships.
- [~] Implement professional relationships.
- [x] Implement rivalries.
- [x] Implement enemies.
- [x] Implement mentorship.
- [~] Implement colleague relationships.
- [~] Implement neighbour relationships.
- [x] Implement relationship history.
- [x] Implement trust levels.
- [x] Implement respect levels.
- [x] Implement affection levels.
- [x] Implement relationship compatibility.
- [x] Implement relationship deterioration.
- [x] Implement relationship repair.
- [~] Implement jealousy between NPCs.
- [x] Implement gossip.
- [~] Implement social groups.
- [~] Implement friend circles.
- [~] Implement workplace friendships.
- [x] Implement family gatherings.
- [~] Implement social invitations.
- [x] Implement group conversations.
- [x] Implement social exclusion.
- [x] Implement social reputation.
- [x] Allow friendships to form without player involvement.
- [x] Allow friendships to end without player involvement.
- [x] Allow NPCs to introduce their friends to the player.
- [x] Allow NPCs to maintain relationships when separated geographically.
- [x] Allow NPCs to reconnect after long periods apart.
- [x] Ensure relationship changes persist.

Example: Two NPCs might become friends because they work together. Later, one might introduce the other to the player. If the player insults one of them, the other could react based on their loyalty and personality.

## 6. NPC conversation and intelligence
NPC dialogue should feel contextual and natural.

- [x] Implement context-aware conversations.
- [~] Implement conversation history.
- [x] Implement conversation topics.
- [x] Implement topic preferences.
- [x] Implement conversation memory.
- [x] Implement contextual responses.
- [x] Implement personality-aware responses.
- [x] Implement emotion-aware responses.
- [x] Implement relationship-aware responses.
- [x] Implement location-aware conversations.
- [x] Implement time-aware conversations.
- [~] Implement event-aware conversations.
- [x] Implement natural greetings.
- [x] Implement natural farewells.
- [x] Implement interruptions.
- [x] Implement conversational misunderstandings.
- [x] Implement clarification requests.
- [x] Implement NPC-initiated conversations.
- [x] Implement NPC-to-NPC conversations.
- [x] Implement group conversations.
- [x] Implement conversations between friends.
- [x] Implement conversations between strangers.
- [x] Implement conversations between rivals.
- [x] Implement arguments.
- [x] Implement apologies.
- [x] Implement negotiations.
- [~] Implement storytelling.
- [~] Implement jokes and humour.
- [x] Implement gossip.
- [x] Implement rumours.
- [x] Implement conversation endings.
- [x] Implement conversation cooldowns.
- [x] Implement dialogue variation.
- [x] Prevent repeated dialogue loops.
- [x] Prevent NPCs from revealing information they should not know.
- [x] Implement fallback dialogue when AI services are unavailable.

## 7. NPC occupations and careers
NPCs should participate in the economic and professional life of ORVYNE.

- [x] Implement occupation profiles.
- [x] Implement employment contracts.
- [x] Implement working hours.
- [x] Implement salaries.
- [x] Implement wages and payment schedules.
- [x] Implement promotions.
- [x] Implement demotions.
- [x] Implement job applications.
- [x] Implement job interviews.
- [x] Implement hiring decisions.
- [x] Implement resignations.
- [x] Implement dismissals.
- [x] Implement unemployment.
- [x] Implement job searching.
- [x] Implement career ambitions.
- [x] Implement professional skills.
- [x] Implement experience progression.
- [x] Implement workplace performance.
- [~] Implement workplace relationships.
- [~] Implement workplace conflicts.
- [~] Implement workplace reputation.
- [x] Implement business ownership.
- [x] Implement entrepreneurship.
- [~] Implement business partnerships.
- [x] Implement employee management.
- [~] Implement NPC customers.
- [~] Implement NPC suppliers.
- [~] Implement NPC service providers.
- [~] Make NPC occupations affect their schedules.
- [x] Make NPC income affect their spending.
- [x] Make NPC employment changes persist.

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

- [x] Give NPCs individual wallets.
- [x] Implement income.
- [x] Implement expenses.
- [x] Implement savings.
- [~] Implement financial goals.
- [x] Implement rent.
- [x] Implement utility bills.
- [x] Implement food expenses.
- [x] Implement transportation expenses.
- [x] Implement entertainment spending.
- [x] Implement shopping behaviour.
- [x] Implement budgeting.
- [x] Implement debt.
- [x] Implement loans.
- [x] Implement repayments.
- [~] Implement financial emergencies.
- [~] Implement financial stability.
- [~] Implement wealth progression.
- [~] Implement poverty and financial hardship.
- [~] Implement purchasing preferences.
- [x] Implement price sensitivity.
- [x] Implement bargaining.
- [~] Implement customer loyalty.
- [x] Implement NPC-to-NPC transactions.
- [x] Implement NPC business revenue.
- [~] Implement economic consequences of player actions.
- [~] Implement NPC demand affecting local businesses.
- [~] Implement economic changes over time.
- [x] Ensure transactions are atomic and cannot duplicate currency.
- [x] Prevent NPCs from creating unlimited money.

## 9. NPC housing and domestic life
NPCs should have places where they live and personal lives outside their jobs.

- [x] Give NPCs permanent homes.
- [x] Implement rental housing.
- [x] Implement owned housing.
- [x] Implement roommates.
- [~] Implement household memberships.
- [x] Implement household expenses.
- [~] Implement domestic schedules.
- [~] Implement cooking.
- [x] Implement cleaning.
- [x] Implement sleeping.
- [x] Implement relaxation.
- [~] Implement home decoration preferences.
- [~] Implement furniture ownership.
- [~] Implement household inventory.
- [x] Implement home maintenance.
- [x] Implement moving homes.
- [x] Implement changing roommates.
- [~] Implement household disputes.
- [~] Implement family routines.
- [~] Implement visitors.
- [~] Implement invitations.
- [~] Implement home privacy.
- [~] Implement household relationships.
- [~] Implement neighbourhood attachment.
- [x] Make home ownership and rental status persistent.

## 10. NPC families and life stages
This is a major expansion that can make ORVYNE feel genuinely alive.

- [x] Implement family trees.
- [x] Implement parent-child relationships.
- [x] Implement siblings.
- [~] Implement grandparents.
- [~] Implement extended family.
- [~] Implement family histories.
- [x] Implement family traditions.
- [x] Implement family gatherings.
- [~] Implement family disagreements.
- [~] Implement family support systems.
- [~] Implement family financial relationships.
- [x] Implement life-stage progression.
- [x] Implement childhood, adulthood and older adulthood where appropriate.
- [x] Implement education progression.
- [x] Implement career progression.
- [x] Implement retirement.
- [~] Implement changing responsibilities.
- [~] Implement intergenerational relationships.
- [x] Implement family events.
- [x] Implement family memories.
- [~] Implement family reputation.
- [~] Implement NPC life-history records.

For life-stage progression, use a deliberate simulation model. Don't simply age NPCs arbitrarily or create family members without persistent identity and relationship consistency.

## 11. NPC activities and hobbies
NPCs should do things because they want to, not because the player triggers them.

- [x] Implement hobby preferences.
- [~] Implement exercise.
- [x] Implement walking.
- [~] Implement running.
- [x] Implement shopping.
- [x] Implement dining.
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
- [x] Implement socialising.
- [~] Implement watching performances.
- [~] Implement attending events.
- [~] Implement visiting friends.
- [x] Implement visiting family.
- [x] Implement recreational activities.
- [x] Implement hobby skill progression.
- [x] Implement activity preferences.
- [x] Implement activity availability.
- [x] Implement activity scheduling.
- [x] Implement activity interruptions.
- [x] Implement spontaneous activities.
- [x] Implement group activities.
- [x] Implement activity-based friendships.

## 12. NPC navigation and physical behaviour
NPCs need to move naturally and interact properly with their environment.

- [x] Improve pathfinding.
- [~] Implement dynamic obstacle avoidance.
- [~] Implement crowd navigation.
- [x] Implement pedestrian density management.
- [x] Implement indoor navigation.
- [x] Implement outdoor navigation.
- [x] Implement building entry and exit.
- [~] Implement stairs and elevators.
- [x] Implement road-crossing logic.
- [x] Implement vehicle boarding.
- [x] Implement vehicle exiting.
- [x] Implement public transport usage.
- [x] Implement destination-based navigation.
- [~] Implement navigation priorities.
- [x] Implement route alternatives.
- [x] Implement navigation recovery.
- [~] Implement collision avoidance.
- [x] Implement realistic walking speeds.
- [~] Implement movement styles based on personality.
- [~] Implement movement styles based on emotions.
- [~] Implement movement styles based on physical condition.
- [~] Implement contextual idle animations.
- [x] Implement gestures.
- [x] Implement facial expressions.
- [x] Implement gaze and eye contact.
- [~] Implement personal space.
- [~] Implement interaction positioning.
- [~] Implement animation transitions.
- [~] Implement interaction interruption.
- [~] Prevent NPCs from walking through walls, furniture and other characters.
- [x] Prevent NPCs from getting permanently stuck.
- [x] Synchronise important movement state across multiplayer instances.

## 13. NPC awareness and perception
NPCs should know what is happening around them, within realistic perception limits.

- [x] Implement vision and line-of-sight.
- [x] Implement hearing.
- [x] Implement proximity awareness.
- [~] Implement environmental awareness.
- [~] Implement crowd awareness.
- [x] Implement personal-space detection.
- [~] Implement object recognition.
- [x] Implement nearby-character recognition.
- [x] Implement player recognition.
- [x] Implement familiar-person recognition.
- [x] Implement location awareness.
- [x] Implement time awareness.
- [~] Implement event awareness.
- [x] Implement danger detection.
- [~] Implement suspicious-behaviour detection.
- [x] Implement contextual attention.
- [x] Implement attention priorities.
- [x] Implement perception memory.
- [x] Implement uncertainty when perception is incomplete.
- [x] Prevent NPCs from knowing things they could not see, hear or learn.

## 14. NPC reactions to player actions
NPCs should react to what the player actually does.

- [x] Implement recognition of returning players.
- [x] Implement recognition of familiar players.
- [x] Implement greeting variations.
- [~] Implement reputation-based reactions.
- [x] Implement trust-based reactions.
- [x] Implement relationship-based reactions.
- [x] Implement emotion-based reactions.
- [x] Implement reactions to gifts.
- [x] Implement reactions to insults.
- [x] Implement reactions to assistance.
- [x] Implement reactions to ignored requests.
- [x] Implement reactions to broken promises.
- [x] Implement reactions to completed promises.
- [~] Implement reactions to purchases.
- [x] Implement reactions to player behaviour in public.
- [x] Implement reactions to player behaviour at work.
- [x] Implement reactions to player behaviour in private spaces.
- [~] Implement reactions to player reputation.
- [~] Implement reactions to player-owned businesses.
- [~] Implement reactions to player-owned homes.
- [x] Implement reactions to player-hosted events.
- [x] Implement reactions to player participation in shared activities.
- [x] Implement consequences that persist after the interaction ends.

## 15. NPC-to-NPC autonomous interactions
Core priority: This is one of the most important features for making the world feel alive.

- [x] Allow NPCs to initiate conversations with each other.
- [x] Allow NPCs to greet acquaintances.
- [x] Allow NPCs to make friends.
- [x] Allow NPCs to exchange information.
- [x] Allow NPCs to share rumours.
- [~] Allow NPCs to give gifts.
- [x] Allow NPCs to invite each other to activities.
- [x] Allow NPCs to visit each other's homes.
- [x] Allow NPCs to collaborate.
- [x] Allow NPCs to negotiate.
- [x] Allow NPCs to disagree.
- [x] Allow NPCs to argue.
- [x] Allow NPCs to apologise.
- [~] Allow NPCs to reconcile.
- [x] Allow NPCs to form groups.
- [x] Allow NPCs to organise gatherings.
- [x] Allow NPCs to help each other.
- [~] Allow NPCs to compete.
- [x] Allow NPCs to develop rivalries.
- [x] Allow NPCs to share professional opportunities.
- [x] Allow NPCs to recommend employees.
- [x] Allow NPCs to exchange goods.
- [x] Allow NPCs to coordinate activities.
- [x] Allow NPCs to react to events together.
- [x] Allow NPCs to remember previous interactions.
- [x] Allow social interactions to affect future relationships.

## 16. NPC knowledge, gossip and rumours
NPCs should have different knowledge depending on their experiences and social connections.

- [x] Implement individual knowledge profiles.
- [x] Implement knowledge acquisition.
- [~] Implement knowledge verification.
- [x] Implement rumour generation.
- [x] Implement rumour transmission.
- [x] Implement rumour distortion.
- [x] Implement gossip networks.
- [x] Implement information sources.
- [x] Implement source credibility.
- [~] Implement misinformation.
- [x] Implement secrets.
- [x] Implement private information.
- [x] Implement knowledge-sharing preferences.
- [x] Implement information retention.
- [x] Implement information expiration.
- [x] Implement NPC curiosity.
- [x] Implement investigation behaviour.
- [~] Implement information requests.
- [~] Implement local community knowledge.
- [~] Implement reputation propagation.
- [x] Prevent universal NPC knowledge.
- [x] Prevent NPCs from sharing private player information without permission.

## 17. NPC decision-making system
NPCs should make decisions using their own circumstances.

- [x] Implement goal-based decision-making.
- [x] Implement utility-based decision scoring.
- [x] Implement priority management.
- [x] Implement short-term goals.
- [~] Implement long-term goals.
- [~] Implement conflicting goals.
- [~] Implement goal abandonment.
- [x] Implement goal reassessment.
- [x] Implement personal preferences.
- [~] Implement risk assessment.
- [~] Implement opportunity assessment.
- [x] Implement resource constraints.
- [x] Implement time constraints.
- [x] Implement social constraints.
- [x] Implement emotional influences.
- [x] Implement personality influences.
- [~] Implement memory influences.
- [x] Implement environmental influences.
- [x] Implement decision cooldowns.
- [x] Implement decision explanations for debugging.
- [x] Implement deterministic decision replay for debugging.
- [x] Prevent NPCs from constantly switching activities.
- [x] Prevent NPCs from repeatedly selecting impossible actions.
- [~] Implement graceful recovery from failed decisions.

Recommendation: Use a hybrid architecture:
- Behaviour trees or state machines for physical actions.
- Utility AI for selecting goals and activities.
- Schedules for predictable life routines.
- Memory and relationship systems for personal context.
- LLMs for selected conversations and complex language tasks.

Do not use an LLM for every NPC movement or decision. That would be unnecessarily expensive, slow and difficult to keep consistent.

## 18. NPC reputation and social standing

- [x] Implement individual NPC reputation.
- [x] Implement neighbourhood reputation.
- [x] Implement workplace reputation.
- [x] Implement professional reputation.
- [x] Implement social standing.
- [x] Implement public trust.
- [x] Implement popularity.
- [x] Implement notoriety.
- [x] Implement community influence.
- [x] Implement reputation changes based on witnessed actions.
- [~] Implement reputation changes based on rumours.
- [x] Implement reputation decay.
- [~] Implement reputation recovery.
- [x] Implement reputation differences between communities.
- [x] Allow NPCs to have different opinions about the same person.
- [~] Implement social consequences of reputation.

## 19. NPC events and life milestones
NPCs should experience important events throughout their lives.

- [x] Implement birthdays.
- [~] Implement celebrations.
- [x] Implement job changes.
- [x] Implement promotions.
- [x] Implement moving homes.
- [x] Implement new friendships.
- [~] Implement relationship milestones.
- [x] Implement family gatherings.
- [x] Implement personal achievements.
- [x] Implement career milestones.
- [x] Implement business openings.
- [x] Implement business closures.
- [x] Implement financial setbacks.
- [~] Implement personal disappointments.
- [~] Implement community events.
- [~] Implement local festivals.
- [~] Implement public celebrations.
- [x] Implement unexpected opportunities.
- [x] Implement unexpected setbacks.
- [~] Implement event participation decisions.
- [x] Implement event invitations.
- [x] Implement event memories.
- [~] Implement consequences of missed events.

## 20. NPC interaction with the world
NPCs should understand that ORVYNE is a world with persistent objects, businesses and locations.

- [x] Allow NPCs to use furniture.
- [x] Allow NPCs to sit on chairs.
- [x] Allow NPCs to sleep in beds.
- [x] Allow NPCs to use computers.
- [x] Allow NPCs to use kitchen appliances.
- [~] Allow NPCs to purchase products.
- [~] Allow NPCs to use services.
- [x] Allow NPCs to operate businesses.
- [x] Allow NPCs to maintain vehicles.
- [x] Allow NPCs to use public transport.
- [x] Allow NPCs to interact with doors.
- [~] Allow NPCs to interact with elevators.
- [x] Allow NPCs to interact with public objects.
- [x] Allow NPCs to interact with recreational equipment.
- [~] Allow NPCs to interact with event objects.
- [~] Allow NPCs to participate in shared activities.
- [~] Allow NPCs to create persistent changes where authorised.
- [x] Make NPC interactions respect object ownership and permissions.
- [x] Synchronise important interactions across multiplayer sessions.

## 21. NPC transportation and vehicles

- [x] Implement NPC vehicle ownership.
- [~] Implement NPC vehicle preferences.
- [x] Implement walking versus driving decisions.
- [x] Implement public transport decisions.
- [x] Implement vehicle purchasing.
- [x] Implement vehicle maintenance.
- [x] Implement fuel or charging management where relevant.
- [~] Implement parking.
- [x] Implement destination planning.
- [x] Implement passenger behaviour.
- [~] Implement driver behaviour.
- [~] Implement vehicle-sharing.
- [~] Implement carpooling.
- [~] Implement transportation costs.
- [~] Implement transportation delays.
- [x] Implement vehicle breakdown recovery.
- [~] Implement traffic-aware navigation.
- [x] Implement realistic vehicle entry and exit.
- [x] Prevent NPCs from duplicating vehicles.
- [x] Synchronise shared vehicle occupancy.

## 22. NPC safety and emergency behaviour

- [x] Implement danger awareness.
- [x] Implement emergency reactions.
- [x] Implement evacuation behaviour.
- [x] Implement seeking safe locations.
- [x] Implement helping nearby people.
- [x] Implement requesting assistance.
- [~] Implement emergency service interactions.
- [x] Implement crowd response to emergencies.
- [x] Implement panic propagation.
- [x] Implement calm and rational behaviour variation.
- [x] Implement first-aid assistance.
- [x] Implement recovery after stressful events.
- [x] Implement safe-area preferences.
- [x] Implement emergency event memories.
- [~] Prevent NPCs from entering unsafe or inaccessible areas.

## 23. NPC multiplayer and cross-instance consistency
Critical for ORVYNE. Because ORVYNE is a persistent interconnected world, NPCs must not behave like separate copies of the same character on different gateways.

- [x] Give NPCs globally unique persistent IDs.
- [x] Implement authoritative NPC state ownership.
- [x] Implement NPC state versioning.
- [~] Implement cross-gateway state synchronisation.
- [~] Implement distributed NPC presence.
- [~] Implement NPC handoff between regions.
- [~] Implement NPC handoff between gateways.
- [x] Implement ownership leases.
- [x] Implement ownership expiration.
- [x] Implement concurrent update protection.
- [~] Implement NPC state conflict resolution.
- [~] Implement idempotent NPC actions.
- [~] Implement event-driven NPC state updates.
- [x] Implement persistent NPC memory across instances.
- [x] Implement consistent NPC relationships across instances.
- [x] Implement shared NPC conversations.
- [x] Implement shared NPC activity state.
- [~] Implement shared NPC movement state.
- [~] Implement NPC reconnect recovery.
- [x] Implement offline state reconciliation.
- [x] Prevent duplicate NPC execution.
- [x] Prevent duplicate NPC transactions.
- [x] Prevent different gateways from assigning contradictory NPC states.
- [~] Ensure players in different sessions observe consistent important NPC events.
- [x] Ensure NPC state survives server restarts.

## 24. NPC population and world density

- [x] Implement population management.
- [x] Implement population distribution.
- [x] Implement neighbourhood populations.
- [x] Implement residential density.
- [x] Implement commercial density.
- [x] Implement workplace populations.
- [x] Implement tourist populations.
- [~] Implement visitor populations.
- [x] Implement location-specific population rules.
- [x] Implement time-dependent population.
- [x] Implement event-based population.
- [~] Implement population migration.
- [x] Implement NPC relocation.
- [x] Implement population caps.
- [x] Implement population simulation budgets.
- [x] Implement important NPC prioritisation.
- [x] Implement background NPC simulation.
- [~] Implement crowd simulation.
- [x] Implement NPC spawning and despawning rules.
- [x] Prevent duplicate persistent NPC identities.
- [x] Prevent population resets when areas unload.

## 25. NPC uniqueness and individuality

- [~] Generate unique names.
- [x] Generate unique appearances.
- [x] Generate unique voices.
- [x] Generate unique personalities.
- [~] Generate unique life histories.
- [~] Generate unique occupations.
- [~] Generate unique preferences.
- [x] Generate unique social circles.
- [~] Generate unique daily routines.
- [x] Generate unique ambitions.
- [x] Generate unique memories.
- [x] Generate unique conversational styles.
- [x] Generate unique decision-making patterns.
- [x] Generate unique wardrobe preferences.
- [x] Generate unique homes and living conditions.
- [~] Implement cultural and regional differences where appropriate.
- [x] Avoid repetitive NPC templates.
- [x] Prevent generated NPC identities from changing unexpectedly.
- [x] Make procedural generation reproducible using persistent seeds.

## 26. NPC dialogue voice and animation

- [x] Implement voice profiles.
- [x] Implement voice variation.
- [x] Implement speech speed variation.
- [x] Implement emotional voice expression.
- [x] Implement conversation-dependent animation.
- [~] Implement lip synchronisation.
- [x] Implement facial emotion synchronisation.
- [x] Implement contextual gestures.
- [x] Implement eye contact.
- [x] Implement conversational body language.
- [~] Implement reactions during interruptions.
- [x] Implement distance-aware dialogue.
- [x] Implement environmental audio awareness.
- [x] Implement voice fallback when speech generation fails.
- [x] Ensure voice and animation state synchronise across multiplayer sessions.

## 27. NPC quests, opportunities and player-independent stories
NPCs should not exist only to distribute quests to players.

- [~] Allow NPCs to have personal objectives.
- [x] Allow NPCs to create opportunities.
- [x] Allow NPCs to request assistance.
- [x] Allow NPCs to offer employment.
- [x] Allow NPCs to invite players to events.
- [~] Allow NPCs to introduce players to others.
- [~] Allow NPCs to create business opportunities.
- [x] Allow NPCs to develop ongoing personal stories.
- [x] Allow NPCs to have story progression without player involvement.
- [~] Allow players to influence NPC stories.
- [x] Allow NPC stories to branch.
- [x] Allow NPC stories to conclude.
- [x] Implement consequences for player choices.
- [x] Implement missed-opportunity consequences.
- [x] Implement story continuity.
- [x] Implement persistent story history.
- [x] Prevent NPC storylines from resetting.
- [x] Prevent contradictory story outcomes.

## 28. NPC business ownership and entrepreneurship

- [x] Allow NPCs to establish businesses.
- [x] Allow NPCs to own shops.
- [~] Allow NPCs to open restaurants.
- [x] Allow NPCs to hire employees.
- [x] Allow NPCs to manage staff.
- [~] Allow NPCs to manage stock.
- [x] Allow NPCs to set prices within economic rules.
- [x] Allow NPCs to respond to demand.
- [x] Allow NPCs to manage operating costs.
- [~] Allow NPCs to compete with other businesses.
- [~] Allow NPCs to collaborate with businesses.
- [~] Allow NPCs to form partnerships.
- [~] Allow NPCs to expand businesses.
- [x] Allow NPCs to close failing businesses.
- [x] Allow NPCs to sell businesses.
- [x] Allow NPCs to inherit businesses.
- [x] Implement business reputation.
- [x] Implement business history.
- [x] Implement persistent business state.

## 29. NPC education and skills

- [x] Implement skill profiles.
- [x] Implement skill progression.
- [~] Implement education history.
- [~] Implement school attendance.
- [~] Implement university attendance where relevant.
- [x] Implement vocational training.
- [x] Implement professional certifications.
- [~] Implement learning preferences.
- [x] Implement self-learning.
- [x] Implement mentoring.
- [x] Implement teaching.
- [x] Implement knowledge transfer.
- [~] Implement skill decay where appropriate.
- [~] Implement skill-based employment opportunities.
- [~] Implement skill-based economic outcomes.
- [~] Implement personal learning goals.
- [x] Make education and skills persist.

## 30. NPC performance, reliability and developer tools
This is essential. A sophisticated NPC system is useless if it becomes too expensive or unreliable to operate.

- [x] Create a central NPC simulation scheduler.
- [x] Separate simulation from rendering.
- [x] Separate NPC state from NPC presentation.
- [x] Implement simulation tick budgets.
- [x] Implement adaptive simulation frequency.
- [x] Implement importance-based simulation.
- [x] Implement background simulation.
- [~] Implement NPC state snapshots.
- [~] Implement event sourcing for important actions.
- [~] Implement simulation recovery.
- [~] Implement simulation monitoring.
- [x] Implement NPC behaviour logs.
- [x] Implement decision traces.
- [x] Implement memory inspection tools.
- [x] Implement relationship inspection tools.
- [~] Implement schedule inspection tools.
- [x] Implement NPC state debugging.
- [x] Implement stuck NPC detection.
- [x] Implement failed navigation detection.
- [x] Implement invalid activity detection.
- [x] Implement duplicate NPC detection.
- [~] Implement NPC simulation performance metrics.
- [x] Implement AI provider failure handling.
- [~] Implement AI request budgets.
- [~] Implement caching.
- [~] Implement rate limiting.
- [x] Implement memory storage limits.
- [~] Implement NPC simulation load testing.
- [~] Implement multiplayer consistency testing.
- [x] Implement persistence and recovery testing.
- [x] Implement automated NPC behaviour regression tests.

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
- [x] NPCs collectively create a history of the world. Their activities affect neighbourhoods, businesses, relationships and communities.
