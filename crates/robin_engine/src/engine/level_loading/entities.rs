//! Entity construction stages in original proto/mission stream order.

use super::*;

/// Bind names to the actual entity IDs, including sparse/skipped spawn slots.
fn bind_named_entity(
    assets: &mut LevelAssets,
    loaded: &crate::level_data::LoadedLevel,
    group: &str,
    index: usize,
    id: EntityId,
) {
    let Some(names) = loaded.mission.record_names.get(group) else {
        return;
    };
    let name = names
        .get(index)
        .expect("named mission record is missing its slot");
    let bindings = std::sync::Arc::make_mut(&mut assets.scripts.names);
    let table = match group {
        "items" => &mut bindings.items,
        "scrolls" => &mut bindings.scrolls,
        "civilians" | "heroes" | "soldiers" | "targets" => &mut bindings.actors,
        _ => panic!("unexpected named entity group {group}"),
    };
    table.insert(
        name.clone(),
        crate::natives::ScriptHandleCodec::actor_handle(id),
    );
}

/// Bind decision personality separately from the actor's physical combat profile.
fn configure_enemy_ai_profile(
    ai: &mut crate::ai_enemy::EnemyAi,
    behavior_profile: crate::profiles::SoldierProfileIdx,
    actor_is_vip: bool,
    hth_weapon_id: u32,
    shooting_weapon_id: u32,
    profiles: &crate::profiles::ProfileManager,
    profile_number: u32,
) {
    ai.behavior_profile = behavior_profile;
    // Original-game VIP detection reads the physical actor's
    // profile, not the soldier profile that supplies an enemy-controlled
    // hero's decision personality.
    ai.is_vip = actor_is_vip;
    ai.hth_weapon_id = hth_weapon_id;
    ai.is_archer_unit = if shooting_weapon_id == 0 {
        false
    } else {
        profiles.get_bow(shooting_weapon_id).unwrap_or_else(|| {
            panic!(
                "combat profile {profile_number} requires missing bow profile {shooting_weapon_id}"
            )
        });
        true
    };
    if let Some(weapon) = profiles.get_hth_weapon(hth_weapon_id) {
        ai.sword_range = weapon.distance[crate::weapons::WeaponDistance::Default as usize];
        ai.sword_is_charge_weapon = weapon.charge;
    }
}

impl EngineInner {
    pub(super) fn spawn_proto_entities_stage(
        &mut self,
        assets: &mut LevelAssets,
        loaded: &crate::level_data::LoadedLevel,
    ) {
        // ── Entity spawn order ──
        //
        // Elements are added to the script-elements array in the order
        // they appear in the proto + mission files. Script handles carry
        // tagged 0-based indices into this array, so getting the order
        // right is essential — otherwise script natives like `Deactivate(GetActorScript(N))`
        // hit the wrong entity, leaving initially-hidden enemies/scrolls/FX
        // visible at mission start.
        //
        // Load order:
        //   1. Proto animation/patch FX in their source chunk order
        //   2. Mission PATCH_2 FX  (shipped files place it before ELEMENT)
        //   3. Mission ELEMENT chunk sub-chunks in file order:
        //        BETE animals (skipped) → GOOD beam-mes (no script entry) →
        //        CIVI civilians → PRIS PCs-to-rescue → EVIL soldiers → TGET targets
        //   4. BONU bonuses
        //   5. PARC scrolls
        //   6. GUYS tenants  (not represented as entities — see note below;
        //                      occupant initialization consumes GUYS already)
        //   7. PCs from beam-mes (one slot per beam-me, empty if unfilled)
        //
        // Some types (PRIS, GUYS) are not yet spawned; we push None placeholders
        // for them so the script-position-to-entity-index mapping stays aligned.

        let mut proto_patch_handles = None;
        let mut animations_spawned = false;
        let mut patches_spawned = false;
        let mut proto_element_chunks = loaded.proto.element_chunk_order.clone();
        if proto_element_chunks.is_empty() {
            // Backward-compatible fallback for programmatically constructed
            // levels and old serialized test fixtures.
            proto_element_chunks.extend([
                crate::level_data::ProtoElementChunk::Animation,
                crate::level_data::ProtoElementChunk::Patch,
            ]);
        }

        for chunk in proto_element_chunks {
            match chunk {
                crate::level_data::ProtoElementChunk::Animation if !animations_spawned => {
                    spawn_proto_animation_fx_entities(self, assets, &loaded.proto.animations);
                    animations_spawned = true;
                }
                crate::level_data::ProtoElementChunk::Patch if !patches_spawned => {
                    proto_patch_handles = Some(spawn_patch_fx_entities(
                        self,
                        assets,
                        &loaded.proto.patches,
                        0,
                    ));
                    patches_spawned = true;
                }
                _ => {}
            }
        }

        // A malformed/custom file could omit one of the chunks while a test
        // constructs the corresponding vector directly. Do not silently drop
        // those entities.
        if !animations_spawned && !loaded.proto.animations.is_empty() {
            spawn_proto_animation_fx_entities(self, assets, &loaded.proto.animations);
        }
        if !patches_spawned && !loaded.proto.patches.is_empty() {
            proto_patch_handles = Some(spawn_patch_fx_entities(
                self,
                assets,
                &loaded.proto.patches,
                0,
            ));
        }

        assets.entities.patch_animation_entities = std::sync::Arc::new(
            proto_patch_handles.unwrap_or_else(|| vec![None; loaded.proto.patches.len()]),
        );
        tracing::info!(
            "Spawned {} proto animations and {} proto patch FX entities in source order",
            loaded.proto.animations.len(),
            loaded.proto.patches.len(),
        );
    }

    pub(super) fn spawn_mission_patch_entities_stage(
        &mut self,
        assets: &mut LevelAssets,
        loaded: &crate::level_data::LoadedLevel,
    ) {
        // Mission PATCH_2 precedes ELEMENT in shipped mission streams. The
        // patch animations therefore enter the flat script-element array
        // between prototype effects and mission actors (the mission chunk
        // loop initializes patches immediately from their prototypes). They must
        // also exist before legacy grid topology retains each patch's
        // serialized effect-element identity.
        let mission_patch_handles = spawn_patch_fx_entities(
            self,
            assets,
            &loaded.mission.mission_patches,
            loaded.proto.patches.len(),
        );
        std::sync::Arc::make_mut(&mut assets.entities.patch_animation_entities)
            .extend(mission_patch_handles);
        tracing::info!(
            "Spawned {} mission patch FX entities",
            loaded.mission.mission_patches.len(),
        );
    }

    pub(super) fn spawn_civilians_and_rescue_pcs_stage(
        &mut self,
        sim: &crate::sim_rng::SimulationContext,
        assets: &mut LevelAssets,
        loaded: &crate::level_data::LoadedLevel,
        config: SimConfig,
    ) -> Result<(), EngineError> {
        let profiles = assets.profile_manager.clone();
        let char_base_dir = "Data/Characters";
        let bank_signature = assets.bank_signature;
        let highlander2 = config.highlander2;

        // Every freshly-constructed NPC (soldier or civilian, regardless
        // of camp) seeds `invulnerable` from the session's highlander2
        // construction mode.

        // Spawn civilians (CIVI sub-chunk, before soldiers in the ELEMENT chunk).
        // The index is Original's NPC-only construction register.
        // TODO(original-parity): retain the next register number at engine
        // scope if missions can be reloaded in-process or scripts gain
        // dynamic NPC construction; Original's global counter never resets.
        for (npc_register_number, raw) in loaded.mission.civilians.iter().enumerate() {
            let mut sprite = crate::sprite::Sprite::default();
            let frame_kind = if self.world.weather.is_forest_level {
                crate::sprite_script::FrameKind::Character
            } else {
                crate::sprite_script::FrameKind::CharacterBlipped
            };
            let civ_profile = profiles.get_civilian(raw.profile_number).ok_or_else(|| {
                EngineError::ProfileSpriteLoadFailed {
                    kind: "civilian",
                    profile_id: raw.profile_number,
                    reason: "profile is missing from the loaded CPF".to_owned(),
                }
            })?;

            if let Err(e) = sprite.load_frame_info(
                assets.sprite_scriptor_mut(),
                frame_kind,
                char_base_dir,
                &civ_profile.filename,
                &civ_profile.profile_name,
                bank_signature,
                Some(self.world.weather.ambiance.to_sprite_ambiance()),
            ) {
                tracing::error!(
                    "Failed to load sprite for civilian profile {}: {e}",
                    raw.profile_number,
                );
            }

            let cached_camp = raw
                .allegiance
                .map(crate::element::Camp::from_allegiance_id)
                .unwrap_or_else(|| {
                    if civ_profile.attitude == crate::profiles::Attitude::Hostile {
                        crate::element::Camp::Lacklandists
                    } else {
                        crate::element::Camp::Royalists
                    }
                });
            let cached_civilian_type = civ_profile.civilian_type;

            let mut ai = crate::ai_friendly::FriendlyAi::default();
            ai.base.path_id = crate::ai::PathId::new(raw.path_id);
            ai.base.initial_action = raw.action;

            // Civilians hardcode pathfinder index 0 and take the move box
            // from the grid's slot 0.
            let civ_pathfinder = crate::position_interface::PathfinderIndex::new(0).unwrap();
            let civ_half_diag = self
                .world
                .fast_grid
                .try_move_box_half_diagonal(0)
                .unwrap_or_else(|| panic!("civilian pathfinder move-box slot 0 is missing"));
            sprite.position_iface.configure_for_actor(
                civ_pathfinder,
                civ_half_diag,
                MapPoint::new(raw.position_x as f32, raw.position_y as f32),
            );
            Self::place_raw_sprite(&mut sprite, raw, assets, "civilian", npc_register_number)?;
            prime_mission_start_sprite(
                &mut sprite,
                raw.action,
                raw.direction,
                &format!("civilian profile {}", raw.profile_number),
            );
            let entity = Entity::Civilian(crate::element::ActorCivilian {
                element: {
                    let mut initial_element = crate::element::ElementData::from_initial_posture(
                        crate::element::Posture::Upright,
                    );
                    initial_element.kind = crate::element::ElementKind::ActorCivilian;
                    // Civilians are also blipped on non-forest levels,
                    // same as soldiers.
                    initial_element.blipped = !self.world.weather.is_forest_level;
                    initial_element.sprite = sprite;
                    initial_element
                },
                actor: crate::element::ActorData {
                    script_class: raw.script_class.clone().unwrap_or_default(),
                    ..Default::default()
                },
                human: crate::element::HumanData {
                    invulnerable: highlander2,
                    ..Default::default()
                },
                npc: crate::element::NpcData {
                    ai: crate::element::AiActorData {
                        register_number: u16::try_from(npc_register_number)
                            .expect("civilian NPC register number exceeds u16"),
                        money: raw.money,
                        ai_brain: crate::element::AiBrain::Friendly(Box::new(ai)),
                        ..Default::default()
                    },
                    ..Default::default()
                },
                civilian: crate::element::CivilianData {
                    civilian_profile_index: crate::profiles::CivilianProfileIdx(raw.profile_number),
                    cached_camp,
                    cached_civilian_type,
                    beggar_scroll_sets: raw.beggar_scroll_sets.clone(),
                    ..Default::default()
                },
            });
            let eid = self.add_entity(entity);
            bind_named_entity(assets, loaded, "civilians", npc_register_number, eid);
            // FriendlyAi is constructed before the entity is inserted, so
            // its original-game actor reference cannot be initialized until the
            // stable runtime handle is known. Soldiers perform the same
            // backfill below; civilians need it as well because their alert,
            // panic, and owner-local callback paths read `base.me`.
            if let Some(e) = self.world.entities.get_mut(eid)
                && let Some(ai) = e.ai_controller_mut()
            {
                ai.me = eid.index();
                ai.owner_entity_id = Some(eid);
            }
            // Civilians contribute to the same level-money pool the
            // debriefing screen surfaces, even though the pool is named
            // "soldier_money".
            self.mission_domain.mission_stat.soldier_money += raw.money;
        }

        // PRIS sub-chunk: PCs to rescue.
        // These are full PC actors that the player must rescue during
        // the mission; spawned playable=false so they're NPCs until
        // rescued.
        for (index, raw) in loaded.mission.pcs_to_rescue.iter().enumerate() {
            let char_profile = profiles.get_character(raw.profile_index).ok_or_else(|| {
                EngineError::ProfileSpriteLoadFailed {
                    kind: "rescue PC",
                    profile_id: raw.profile_index,
                    reason: "profile is missing from the loaded CPF".to_owned(),
                }
            })?;
            let mut sprite = crate::sprite::Sprite::default();
            if let Err(e) = sprite.load_frame_info(
                assets.sprite_scriptor_mut(),
                crate::sprite_script::FrameKind::Character,
                char_base_dir,
                &char_profile.filename,
                &char_profile.profile_name,
                bank_signature,
                Some(self.world.weather.ambiance.to_sprite_ambiance()),
            ) {
                tracing::error!(
                    "Failed to load sprite for rescue PC profile {}: {e}",
                    raw.profile_index,
                );
            }

            let kind = crate::character_kind::CharacterKind::from_profile(
                &char_profile.filename,
                &char_profile.profile_name,
            );
            let is_robin = kind.is_some_and(|k| k.is_robin());
            let (has_lockpick, has_climb, has_jump) =
                crate::element::PcData::movement_auth_from_profile(char_profile);

            // Set the sprite's move box + pathfinder index from the
            // character profile right after frame-metadata loading, the same
            // way the beam-me path does, so anti-collision has a valid
            // bbox on the very first tick.  Falls back cleanly when the
            // profile lookup missed — `configure_for_actor` is a no-op
            // with a zero half-diagonal in that case.
            let pc_pathfinder_idx = char_profile.pathfinder_index;
            let pc_half_diag = self
                .world
                .fast_grid
                .try_move_box_half_diagonal(char_profile.pathfinder_index as usize)
                .unwrap_or_else(|| {
                    panic!(
                        "rescue PC profile {} references missing pathfinder slot {}",
                        raw.profile_index, pc_pathfinder_idx
                    )
                });
            let initial_position = MapPoint::new(raw.position_x as f32, raw.position_y as f32);
            sprite.position_iface.configure_for_actor(
                crate::position_interface::PathfinderIndex::new(u16::from(pc_pathfinder_idx))
                    .expect("u8 rescue-PC pathfinder index cannot equal 0xffff"),
                pc_half_diag,
                initial_position,
            );
            // The sector must be both motion and area; warn instead of
            // asserting so a corrupt mission file still loads.
            let sector_motion_area = self
                .world
                .fast_grid
                .level
                .sector_number_map
                .get(&crate::sector::SectorNumber::new(raw.sector as i16))
                .and_then(|&idx| self.world.fast_grid.level.sectors.get(idx))
                .map(|gs| gs.sector_type.is_motion() && gs.sector_type.is_area())
                .unwrap_or(false);
            if !sector_motion_area {
                tracing::warn!(
                    "Rescue PC profile {} at ({},{}) sector {} is not a motion+area sector",
                    raw.profile_index,
                    raw.position_x,
                    raw.position_y,
                    raw.sector,
                );
            }
            // Validate the rescue PC's obstacle: it must be a projection
            // area and the map position must be inside the obstacle's
            // screen box.  Warn instead of aborting so a corrupt mission
            // stream still loads.
            if raw.obstacle_index != 0xFFFF {
                match assets
                    .environment
                    .static_sight_obstacles
                    .get(raw.obstacle_index as usize)
                {
                    None => tracing::warn!(
                        "Rescue PC profile {} references out-of-range obstacle {}",
                        raw.profile_index,
                        raw.obstacle_index,
                    ),
                    Some(obs) => {
                        if !obs.is_projection_area() {
                            tracing::warn!(
                                "Rescue PC profile {} at ({},{}) not lying on projection area (obstacle {})",
                                raw.profile_index,
                                raw.position_x,
                                raw.position_y,
                                raw.obstacle_index,
                            );
                        }
                        if !obs.box_projection.contains_point(initial_position) {
                            tracing::warn!(
                                "Rescue PC profile {} at ({},{}) map position not lying in projection area screen box (obstacle {})",
                                raw.profile_index,
                                raw.position_x,
                                raw.position_y,
                                raw.obstacle_index,
                            );
                        }
                    }
                }
            }
            // `sprite.center` (loaded from the sprite info via
            // `load_frame_info` above) is the authoritative original-game sprite
            // anchor used by rendering and gameplay hotspot lookups.
            // `RawPcRescue::placement_map_position` is `initial_position`.
            Self::place_raw_sprite(&mut sprite, raw, assets, "rescue PC", index)?;
            prime_mission_start_sprite(
                &mut sprite,
                raw.action,
                raw.direction,
                &format!("rescue PC profile {}", raw.profile_index),
            );
            // Seed old position fields so `is_moving()` is false on the
            // first post-spawn tick.
            let current_position = sprite.position_iface.get_position();
            sprite.position_iface.set_old_position(current_position);
            sprite.position_iface.set_old_map_position(initial_position);
            // Display order is computed by the host-side
            // `compute_display_order` pass (`engine/display_state.rs`)
            // that runs before render and input hit-test on every tick
            // — the rescue PC is picked up automatically before any
            // consumer reads display order.

            // Map the PRIS chunk's authored animation to the starting
            // (posture, action_state) pair.  Without this, rescue PCs
            // always spawn in UPRIGHT/WAITING regardless of the
            // level-authored action.
            let (initial_posture, initial_action_state) = map_pc_initial_action(raw.action);

            // Create or reuse the campaign `PcDescription` before
            // spawning the entity so PcData can point at the same
            // dynamic status block referenced by the original-game PC.
            //   * Non-VIP   → always a fresh description with full pockets.
            //   * VIP, none → same as non-VIP.
            //   * VIP, dup  → reuse the existing description and heal to
            //                 `LIFEPOINTS_PC` (guest-star return).
            // Previously this was deferred to `rescue_pc_by_profile_name`,
            // which left the reuse + heal branch unreachable for guest
            // stars and meant rescue PCs were not flagged `instanced` at
            // spawn.
            let profile_idx = crate::profiles::CharacterProfileIdx(raw.profile_index);
            let difficulty = config.difficulty;
            let char_idx = {
                let profile = char_profile;
                let campaign = &mut self.mission_domain.campaign;
                let existing = campaign.get_character_by_profile(profile_idx);
                let char_idx = match (profile.vip, existing) {
                    (true, Some(idx)) => {
                        if let Some(desc) = campaign.characters.get_mut(idx) {
                            desc.status.life_points = crate::pc_status::LIFEPOINTS_PC;
                        }
                        idx
                    }
                    _ => {
                        let mut status =
                            crate::pc_status::PcStatus::from_profile(profile, true, difficulty);
                        if profile.vip {
                            // Original maps the seven fixed French profile
                            // identities to localized menu IDs 144..150 and
                            // performs no random draws. Mod-added VIP profiles
                            // have no retail menu-text slot, so their stable
                            // authored profile name is the only valid name.
                            status.name = if let Some(name) =
                                assets.fixed_vip_names.get(&profile.profile_name)
                            {
                                name.clone()
                            } else if kind.is_none() {
                                // TODO(mod-localization): allow profile patches
                                // to provide locale-specific display names.
                                if profile.display_name.is_empty() {
                                    profile.profile_name.clone()
                                } else {
                                    profile.display_name.clone()
                                }
                            } else {
                                return Err(EngineError::MissionLevelStage {
                                    stage: "rescue PCs",
                                    reason: format!(
                                        "missing localized fixed VIP name for profile {:?}",
                                        profile.profile_name
                                    ),
                                });
                            };
                        } else {
                            const ORIGINAL_NAME_COUNT: usize = 22;
                            const MAX_ATTEMPTS: usize = 10;
                            if assets.peasant_firstnames.len() != ORIGINAL_NAME_COUNT
                                || assets.peasant_surnames.len() != ORIGINAL_NAME_COUNT
                            {
                                return Err(EngineError::MissionLevelStage {
                                    stage: "rescue PCs",
                                    reason: format!(
                                        "Original rescue-PC name generation requires 22 firstnames \
                                         and 22 surnames, loaded {}/{}",
                                        assets.peasant_firstnames.len(),
                                        assets.peasant_surnames.len(),
                                    ),
                                });
                            }

                            let mut generated = None;
                            for _ in 0..MAX_ATTEMPTS {
                                // Original-game name generation draws randomness once
                                // for each half, in this exact order.
                                let first_idx = crate::sim_rng::usize(
                                    sim,
                                    crate::sim_rng::RngSite::RescuePcFirstName,
                                    0..ORIGINAL_NAME_COUNT,
                                );
                                let surname_idx = crate::sim_rng::usize(
                                    sim,
                                    crate::sim_rng::RngSite::RescuePcSurname,
                                    0..ORIGINAL_NAME_COUNT,
                                );
                                let name = format!(
                                    "{} {}",
                                    assets.peasant_firstnames[first_idx],
                                    assets.peasant_surnames[surname_idx],
                                );
                                if !campaign.is_peasant_name_registered(&name) {
                                    // Register immediately: every later PRIS
                                    // constructor checks the names accepted by
                                    // all earlier constructors in source order.
                                    campaign.register_peasant_name(name.clone());
                                    generated = Some(name);
                                    break;
                                }
                            }
                            status.name = generated.unwrap_or_else(|| "Misteryman".to_owned());
                        }
                        let desc = crate::campaign::PcDescription {
                            character_profile_idx: Some(profile_idx),
                            instanced: false,
                            status,
                        };
                        campaign.add_to_characters(desc, &profiles)
                    }
                };
                if let Some(desc) = campaign.characters.get_mut(char_idx) {
                    desc.instanced = true;
                }
                char_idx
            };
            let list_index =
                u8::try_from(char_idx).map_err(|_| EngineError::MissionLevelStage {
                    stage: "rescue PCs",
                    reason: format!(
                        "campaign character index {char_idx} does not fit in PcData::list_index"
                    ),
                })?;

            let actor_ai = if raw.decision_policy == crate::human_control::DecisionPolicy::EnemyAi {
                let behavior_profile_id =
                    raw.ai_profile
                        .as_deref()
                        .ok_or_else(|| EngineError::MissionLevelStage {
                            stage: "rescue PCs",
                            reason: format!(
                                "enemy-AI hero profile {} requires a readable ai_profile",
                                raw.profile_index
                            ),
                        })?;
                let behavior_profile_index = profiles
                    .soldier_idx_by_identifier(behavior_profile_id)
                    .map_err(|reason| EngineError::ProfileSpriteLoadFailed {
                        kind: "enemy-AI hero",
                        profile_id: raw.profile_index,
                        reason,
                    })?;
                let mut ai = crate::ai_enemy::EnemyAi::new(0);
                ai.base.initial_action = raw.action;
                configure_enemy_ai_profile(
                    &mut ai,
                    behavior_profile_index,
                    char_profile.vip,
                    char_profile.hth_weapon_id,
                    char_profile.shooting_weapon_id,
                    &profiles,
                    behavior_profile_index.0,
                );
                Some(Box::new(crate::element::AiActorData {
                    ai_brain: crate::element::AiBrain::Enemy(Box::new(ai)),
                    ..Default::default()
                }))
            } else {
                if raw.decision_policy == crate::human_control::DecisionPolicy::FriendlyAi {
                    return Err(EngineError::MissionLevelStage {
                        stage: "rescue PCs",
                        reason: format!(
                            "hero profile {} requests friendly_ai, which has no hero decision runtime",
                            raw.profile_index
                        ),
                    });
                }
                None
            };

            // Rescue heroes need the same live inventory and action-slot state
            // as party heroes, even before scripts make them playable.
            let initial_pc = crate::element::PcData::from_spawn_status(
                &self.mission_domain.campaign.characters[char_idx].status,
                char_profile,
                self.mission_domain
                    .campaign
                    .get_value(crate::campaign::CampaignValue::Ransom),
            );
            let entity = Entity::Pc(crate::element::ActorPc {
                element: {
                    let mut initial_element =
                        crate::element::ElementData::from_initial_posture(initial_posture);
                    initial_element.kind = crate::element::ElementKind::ActorPc;
                    initial_element.sprite = sprite;
                    // Rescue PCs initialize the sprite posture as well as the
                    // gameplay posture, just like freshly spawned party PCs.
                    initial_element
                        .sprite
                        .position_iface
                        .set_posture(initial_posture);
                    initial_element
                },
                actor: crate::element::ActorData {
                    script_class: raw.script_class.clone().unwrap_or_default(),
                    action_state: initial_action_state,
                    ..Default::default()
                },
                human: crate::element::HumanData {
                    time_hulk: crate::element::HULK_LENGTH,
                    invulnerable: config.highlander,
                    ..Default::default()
                },
                pc: crate::element::PcData {
                    robin: is_robin,
                    profile_index: profile_idx,
                    list_index,
                    cached_camp: raw
                        .allegiance
                        .map(crate::element::Camp::from_allegiance_id)
                        .unwrap_or(crate::element::Camp::Royalists),
                    campaign_description_index: Some(char_idx as u32),
                    kind,
                    has_lockpick,
                    has_climb,
                    has_jump,
                    immortal: config.highlander,
                    playable: raw.playable,
                    interface_hidden: !raw.playable,
                    command_interface: raw.command_interface,
                    mission_role: raw.mission_role,
                    combat_stance: raw.combat_stance,
                    ai: actor_ai,
                    ..initial_pc
                },
            });
            let eid = self.add_entity(entity);
            bind_named_entity(assets, loaded, "heroes", index, eid);
            if let Some(ai) = self
                .world
                .entities
                .get_mut(eid)
                .and_then(Entity::ai_controller_mut)
            {
                ai.me = eid.index();
                ai.owner_entity_id = Some(eid);
            }
            // The low-priority idle order is enqueued by the post-spawn
            // `ensure_wait_element` loop further below, which iterates
            // every actor (rescue PCs included) before the first tick.
        }

        Ok(())
    }

    pub(super) fn spawn_soldiers_stage(
        &mut self,
        assets: &mut LevelAssets,
        loaded: &crate::level_data::LoadedLevel,
        config: SimConfig,
    ) -> Result<(), EngineError> {
        self.spawn_soldier_slice(
            assets,
            &loaded.mission.soldiers,
            loaded.mission.civilians.len(),
            0,
            config,
        )?;
        for (index, id) in assets
            .entities
            .soldier_entity_ids
            .clone()
            .into_iter()
            .enumerate()
        {
            bind_named_entity(assets, loaded, "soldiers", index, id);
        }
        Ok(())
    }

    pub(super) fn spawn_soldier_slice(
        &mut self,
        assets: &mut LevelAssets,
        soldiers: &[crate::level_data::RawSoldier],
        civilian_count: usize,
        soldier_index_offset: usize,
        config: SimConfig,
    ) -> Result<(), EngineError> {
        let profiles = assets.profile_manager.clone();
        let char_base_dir = "Data/Characters";
        let bank_signature = assets.bank_signature;
        let highlander2 = config.highlander2;
        // Spawn soldiers (EVIL sub-chunk). Original's one NPC-only counter
        // continues after every CIVI constructor.
        for (local_soldier_index, raw) in soldiers.iter().enumerate() {
            let soldier_index = soldier_index_offset
                .checked_add(local_soldier_index)
                .expect("soldier load index exceeds usize");
            let npc_register_number = civilian_count
                .checked_add(soldier_index)
                .and_then(|value| u16::try_from(value).ok())
                .expect("soldier NPC register number exceeds u16");
            let mut sprite = crate::sprite::Sprite::default();
            let frame_kind = if raw.revealed || self.world.weather.is_forest_level {
                crate::sprite_script::FrameKind::Character
            } else {
                crate::sprite_script::FrameKind::CharacterBlipped
            };
            let profile_number = raw
                .profile_index(&profiles)
                .map_err(|reason| EngineError::ProfileSpriteLoadFailed {
                    kind: "soldier",
                    profile_id: raw.profile_number,
                    reason,
                })?
                .0;
            let soldier_profile = profiles.get_soldier(profile_number).ok_or_else(|| {
                EngineError::ProfileSpriteLoadFailed {
                    kind: "soldier",
                    profile_id: profile_number,
                    reason: "profile is missing from the loaded CPF".to_owned(),
                }
            })?;

            sprite
                .load_frame_info(
                    assets.sprite_scriptor_mut(),
                    frame_kind,
                    char_base_dir,
                    &soldier_profile.filename,
                    &soldier_profile.profile_name,
                    bank_signature,
                    Some(self.world.weather.ambiance.to_sprite_ambiance()),
                )
                .map_err(|e| EngineError::ProfileSpriteLoadFailed {
                    kind: "soldier",
                    profile_id: profile_number,
                    reason: e.to_string(),
                })?;

            let cached_max_lp = soldier_profile.life_point as i16;
            let cached_camp = raw
                .allegiance
                .map(crate::element::Camp::from_allegiance_id)
                .unwrap_or_else(|| {
                    if soldier_profile.hostile {
                        crate::element::Camp::Lacklandists
                    } else {
                        crate::element::Camp::Royalists
                    }
                });
            // Legacy RHM files encoded commandability indirectly: every
            // Royalist soldier was eligible for the optional troop-control
            // UI. Resolve that historical convention once at the data
            // boundary. Hackable descriptors author the command interface
            // explicitly and never infer it from allegiance.
            let (command_interface, mission_role) = if raw.allegiance.is_none()
                && raw.command_interface == crate::human_control::CommandInterface::None
                && cached_camp == crate::element::Camp::Royalists
            {
                (
                    crate::human_control::CommandInterface::TacticalOrders,
                    crate::human_control::MissionRole::TacticalAlly,
                )
            } else {
                (raw.command_interface, raw.mission_role)
            };

            // Store unscaled profile health during loading. AI initialization
            // applies difficulty after startup scripts (including invulnerability).

            // drunk_level must fit in u8.
            assert!(
                raw.drunk_level < 256,
                "soldier drunk_level out of range: {}",
                raw.drunk_level
            );
            // company_number must fit in u16.
            assert!(
                raw.company_number < 0x10000,
                "soldier company_number out of range: {}",
                raw.company_number
            );

            // Build the AI controller now so init_ai picks it up later.
            // path_id / alert_path_id / initial_action / blood_alcohol
            // all live on the AI base.
            let mut ai = crate::ai_enemy::EnemyAi::new(0);
            ai.base.path_id = crate::ai::PathId::new(raw.path_id);
            ai.base.alert_path_id = crate::ai::PathId::new(raw.alert_path_id);
            ai.base.initial_action = raw.action;
            ai.base.blood_alcohol = raw.drunk_level as u8;
            // company_number is u16, range asserted above.
            ai.company_number = raw.company_number as u16;
            ai.tower_guard = raw.tower_guard;
            configure_enemy_ai_profile(
                &mut ai,
                crate::profiles::SoldierProfileIdx(profile_number),
                soldier_profile.vip,
                soldier_profile.hth_weapon_id,
                soldier_profile.shooting_weapon_id,
                &profiles,
                profile_number,
            );

            // Set the sprite's move box + pathfinder index from the
            // soldier profile right after frame-metadata loading.
            let soldier_pathfinder_idx = soldier_profile.pathfinder_index;
            let soldier_half_diag = self
                .world
                .fast_grid
                .try_move_box_half_diagonal(soldier_pathfinder_idx as usize)
                .unwrap_or_else(|| {
                    panic!(
                        "soldier profile {profile_number} references missing pathfinder slot \
                         {soldier_pathfinder_idx} (table has {})",
                        self.world.fast_grid.level.move_box_half_diagonals.len()
                    )
                });
            sprite.position_iface.configure_for_actor(
                crate::position_interface::PathfinderIndex::new(u16::from(soldier_pathfinder_idx))
                    .expect("u8 soldier pathfinder index cannot equal 0xffff"),
                soldier_half_diag,
                MapPoint::new(raw.position_x as f32, raw.position_y as f32),
            );
            // Applies the initial facing from level data (0-15 sector).
            Self::place_raw_sprite(&mut sprite, raw, assets, "soldier", soldier_index)?;
            prime_mission_start_sprite(
                &mut sprite,
                raw.action,
                raw.direction,
                &format!("soldier profile {profile_number}"),
            );

            let entity = Entity::Soldier(crate::element::ActorSoldier {
                element: {
                    let mut initial_element = crate::element::ElementData::from_initial_posture(
                        crate::element::Posture::Upright,
                    );
                    initial_element.kind = crate::element::ElementKind::ActorSoldier;
                    // Non-forest levels start soldiers as blipped shadows that
                    // get revealed by proximity detection (SeesBlip) or the
                    // Listen ability.
                    initial_element.blipped = !raw.revealed && !self.world.weather.is_forest_level;
                    // Default posture is Upright.  Without an explicit
                    // initializer posture defaults to `Undefined`, which
                    // stranded freshly-spawned soldiers because the
                    // `Command::Wait` fallback in tick.rs only maps known
                    // postures to idle animations — Undefined returned None
                    // and no bored animation got pushed.
                    initial_element.sprite = sprite;
                    initial_element
                },
                actor: crate::element::ActorData {
                    // Record the script class name here; per-actor
                    // Initialize() is dispatched by initialize_mission_script.
                    script_class: raw.script_class.clone().unwrap_or_default(),
                    ..Default::default()
                },
                human: crate::element::HumanData {
                    invulnerable: highlander2,
                    ..Default::default()
                },
                npc: crate::element::NpcData {
                    // Difficulty scaling runs later, during AI initialization.
                    life_points: cached_max_lp,
                    ai: crate::element::AiActorData {
                        register_number: npc_register_number,
                        money: raw.money,
                        ai_brain: crate::element::AiBrain::Enemy(Box::new(ai)),
                        ..Default::default()
                    },
                },
                soldier: crate::element::SoldierData {
                    soldier_profile_index: crate::profiles::SoldierProfileIdx(profile_number),
                    cached_max_life_points: cached_max_lp,
                    cached_camp,
                    // Seed the cached rider flag from the profile at spawn,
                    // same pattern as `ai.is_vip = p.vip` above.
                    rider: soldier_profile.rider,
                    command_interface,
                    mission_role,
                    combat_stance: raw.combat_stance,
                    ..Default::default()
                },
            });
            let eid = self.add_entity(entity);
            // AiController was built with `EnemyAi::new(0)` above because
            // the entity id isn't known until `add_entity` returns — backfill
            // `ai.base.me` and `owner_entity_id` so trace logs, filter-event
            // dispatch, and any `self.me`/`self.owner_entity_id` reads see
            // the real id instead of 0.
            if let Some(e) = self.world.entities.get_mut(eid)
                && let Some(ai) = e.ai_controller_mut()
            {
                ai.me = eid.index();
                ai.owner_entity_id = Some(eid);
            }
            tracing::trace!(
                eid = eid.index(),
                path_id = raw.path_id,
                action = raw.action,
                "spawn soldier"
            );
            // Track soldier load-order → EntityId for patrol ID resolution.
            assets.entities.soldier_entity_ids.push(eid);
            assets
                .entities
                .soldier_subordinate_ids
                .push(raw.subordinate_ids.clone());
            // Every soldier contributes its money to the level pool, and
            // hostile (Lacklandists) soldiers increment the total soldier
            // count used by debriefing / campaign-stat sync.  Without this,
            // the "Level money" and "enemies encountered" rows on the
            // debriefing screen stay at 0 — and the `money` console cheat
            // miscomputes the delta.
            self.mission_domain.mission_stat.soldier_money += raw.money;
            self.mission_domain
                .mission_stat
                .record_soldier_encounter(cached_camp);
            if self.is_hostile_to_player_camp(cached_camp) {
                self.mission_domain.mission_stat.total_soldier_count += 1;
            }
        }

        Ok(())
    }

    pub(super) fn spawn_targets_stage(
        &mut self,
        assets: &mut LevelAssets,
        loaded: &crate::level_data::LoadedLevel,
    ) -> Result<(), EngineError> {
        let bank_signature = assets.bank_signature;
        // Spawn targets.
        //
        // Each target stores its own RHS file name and profile in the
        // mission stream, loaded as an animation (from
        // `Data/Animations/<ambiance>/`), then the action and direction are
        // applied. Accessory targets reuse the object-master
        // profile preloaded before mission entities, matching the original
        // filename/profile-keyed SpriteScriptor cache.
        let sprite_ambiance = Some(self.world.weather.ambiance.to_sprite_ambiance());
        for (index, raw) in loaded.mission.targets.iter().enumerate() {
            let mut sprite = crate::sprite::Sprite::default();
            let (frame_kind, base_dir) = if raw.character_sprite {
                (
                    crate::sprite_script::FrameKind::Character,
                    "Data/Characters",
                )
            } else {
                (
                    crate::sprite_script::FrameKind::Animation,
                    "Data/Animations",
                )
            };

            match sprite.load_frame_info(
                assets.sprite_scriptor_mut(),
                frame_kind,
                base_dir,
                &raw.filename,
                &raw.profile_name,
                bank_signature,
                sprite_ambiance,
            ) {
                Ok(()) => {
                    // Apply the action and direction to the animation.
                    match crate::order::OrderType::try_from(raw.action) {
                        Ok(anim) => sprite.force_animation(anim, raw.direction as u16),
                        Err(_) => tracing::error!(
                            "Target action {} is not a valid OrderType — animation not forced",
                            raw.action,
                        ),
                    }
                }
                Err(e) => {
                    tracing::error!(
                        "Failed to load target sprite scripts for '{}' profile '{}': {e}",
                        raw.filename,
                        raw.profile_name,
                    );
                }
            }

            // Rendering properties come from the blit type byte:
            //   0      → Blocky
            //   non-0  → NeedShadow
            let rendering_properties = if raw.blit_type != 0 {
                crate::element::RenderingProperties::NeedShadow
            } else {
                crate::element::RenderingProperties::Blocky
            };
            // First set the map position to the raw sprite position so the
            // plane projection can derive a baseline 3D location. The map is
            // later overwritten with the action point (see below). Also
            // applies the initial facing from level data (0-15 sector).
            Self::place_raw_sprite(&mut sprite, raw, assets, "target", index)?;

            // When the authored Z is non-negative, override the
            // plane-derived 3D with an explicit lift.  Elevated targets
            // (wall-mounted levers, second-storey apple shelves) render
            // at the authored height and feed the correct Z into bow-aim
            // / 3D hit queries.  Negative `position_z` means "no explicit
            // lift; keep the plane projection computed above".
            if raw.position_z >= 0 {
                sprite
                    .position_iface
                    .set_position(crate::coordinates::WorldPoint3D {
                        x: raw.position_x as f32,
                        y: raw.position_y as f32 + raw.position_z as f32,
                        z: raw.position_z as f32,
                    });
            }
            // Capture the current 3D position into `set_old_position`
            // so sprite-motion diffs across the first tick see a stable
            // baseline rather than the pre-placement zero.
            let current_position = sprite.position_iface.get_position();
            sprite.position_iface.set_old_position(current_position);
            // Compute the visual cache from the authored map coordinates before
            // projecting to 3D. A 3D round trip can round just below an integer
            // and floor to the wrong pixel on sloped projection areas.
            let visual_map = MapPoint::new(raw.position_x as f32, raw.position_y as f32);
            sprite
                .position_iface
                .set_cached_sprite_position(MapPoint::new(
                    (visual_map.x - sprite.center.x).floor(),
                    (visual_map.y - sprite.center.y).floor(),
                ));

            // Overwrite the map position with the action point *without*
            // touching the 3D elevation we just set.  The target renders
            // at the sprite position but its action point — the spot the
            // PC walks to when interacting — lives at action_position.
            let action_point =
                MapPoint::new(raw.action_position_x as f32, raw.action_position_y as f32);
            sprite
                .position_iface
                .set_map_position_preserving_3d(action_point);
            sprite.position_iface.set_old_map_position(action_point);
            // Mission targets retain distinct visual and interaction points,
            // then declare all three cached projections valid. In particular,
            // an explicit height must not leave only the 3D cache bit set.
            sprite
                .position_iface
                .restore_cached_position_all_computed(current_position);
            let entity = Entity::Target(crate::element::ElementTarget {
                element: {
                    let mut initial_element = crate::element::ElementData::default();
                    initial_element.kind = crate::element::ElementKind::Target;
                    initial_element.sprite = sprite;
                    initial_element
                },
                fx: crate::element::FxData {
                    // Targets are primary gameplay elements and are always
                    // drawn regardless of FX display options.
                    force_display: true,
                    ..Default::default()
                },
                target: crate::element::TargetData {
                    action_filter: crate::element::TargetFilter::from_bits_truncate(
                        raw.action_filter,
                    ),
                    action_position: MapPoint::new(
                        raw.action_position_x as f32,
                        raw.action_position_y as f32,
                    ),
                    action_sector: raw.action_sector,
                    action_layer: raw.action_layer,
                    position_z: raw.position_z,
                    sprite_filename: raw.filename.clone(),
                    sprite_profile_name: raw.profile_name.clone(),
                    display_polyline: raw
                        .polyline
                        .iter()
                        .map(|&(x, y)| MapPoint::new(x as f32, y as f32))
                        .collect(),
                    rendering_properties,
                    // Per-target script class name. Empty string = no
                    // script, matching proto default.
                    script_class: raw.script_class.clone().unwrap_or_default(),
                    ..Default::default()
                },
            });
            let named_eid = self.add_entity(entity);
            bind_named_entity(assets, loaded, "targets", index, named_eid);
        }
        Ok(())
    }

    pub(super) fn spawn_bonuses_stage(
        &mut self,
        sim: &crate::sim_rng::SimulationContext,
        assets: &mut LevelAssets,
        loaded: &crate::level_data::LoadedLevel,
    ) -> Result<(), EngineError> {
        let char_base_dir = "Data/Characters";
        let bank_signature = assets.bank_signature;
        // Preload sprites for sim-tick spawn paths so they can hit the
        // scriptor cache through `&LevelAssets` — enforces the "engine
        // mutation only during perform_hourglass" invariant.
        self.preload_scroll_amulet_sprite(assets);
        self.preload_campaign_peasant_sprites(assets);

        // Spawn bonuses.
        //
        // Each bonus type has its own RHS file and profile name living
        // next to the character sprites; the bonus is constructed from
        // the corresponding pre-loaded master sprite.
        for (index, raw) in loaded.mission.bonuses.iter().enumerate() {
            let (sprite_file, profile_name, object_type) =
                match bonus_type_to_sprite_asset(raw.bonus_type) {
                    Some(t) => t,
                    None => {
                        tracing::error!(
                            "Unknown bonus type {} in mission file — skipping",
                            raw.bonus_type,
                        );
                        continue;
                    }
                };

            // Decode the bonus type to get the associated player action.
            let bonus_kind = crate::element::BonusItemType::from_u16(raw.bonus_type)
                .unwrap_or_else(|| panic!("unknown BonusItemType ordinal {}", raw.bonus_type));
            let associated_action = bonus_kind.to_action();

            // Set quantity:
            //   * Ransom maps 1..=5 to 100/500/1000/2500/5000.
            //   * Blazon keeps the raw quantity and forces the animation row
            //     to BonusOne..BonusFive.
            //   * Everything else stores the raw quantity as-is.
            // The level stream holds the 1..=5 ordinal.
            let (stored_quantity, blazon_anim) = match bonus_kind {
                crate::element::BonusItemType::Ransom => {
                    let real = match raw.quantity {
                        1 => 100,
                        2 => 500,
                        3 => 1000,
                        4 => 2500,
                        5 => 5000,
                        q => {
                            tracing::error!(
                                "Ransom quantity {q} out of range [1,5]; using raw value",
                            );
                            q
                        }
                    };
                    (real, None)
                }
                crate::element::BonusItemType::Blazon => {
                    let anim = match raw.quantity {
                        1 => Some(crate::order::OrderType::BonusOne),
                        2 => Some(crate::order::OrderType::BonusTwo),
                        3 => Some(crate::order::OrderType::BonusThree),
                        4 => Some(crate::order::OrderType::BonusFour),
                        5 => Some(crate::order::OrderType::BonusFive),
                        q => {
                            tracing::error!(
                                "Blazon quantity {q} out of range [1,5]; leaving default animation",
                            );
                            None
                        }
                    };
                    (raw.quantity, anim)
                }
                _ => (raw.quantity, None),
            };

            let mut sprite = crate::sprite::Sprite::default();
            if let Err(e) = sprite.load_frame_info(
                assets.sprite_scriptor_mut(),
                crate::sprite_script::FrameKind::Object,
                char_base_dir,
                sprite_file,
                profile_name,
                bank_signature,
                Some(self.world.weather.ambiance.to_sprite_ambiance()),
            ) {
                tracing::error!(
                    "Failed to load bonus sprite '{sprite_file}' profile '{profile_name}': {e}",
                );
            } else {
                if let Some(anim) = blazon_anim {
                    // Blazons display the row for their current quantity:
                    // force_animation with the BonusOne..BonusFive row.
                    // Direction comes from the level data (applied below on
                    // the ElementData); the direction is set AFTER
                    // constructing the bonus, so we pass 0 here.
                    sprite.force_animation(anim, 0);
                }
                // Force a random sprite frame *after* the quantity-driven
                // animation row, so every bonus (including Blazons whose
                // animation row was just forced) ends up on a random frame
                // within its current row.  Sequencing must be
                // force_animation → force_random_sprite_frame because
                // `force_animation` resets `current_frame` to 0.
                sprite.force_random_sprite_frame(
                    sim,
                    crate::sim_rng::RngSite::LevelBonusInitialFrame,
                );
            }
            // Applies the initial facing from level data (0-15 sector).
            Self::place_raw_sprite(&mut sprite, raw, assets, "bonus", index)?;
            // Original-game bonus loading computes the placed 3D
            // position, then copies both current coordinates into the old
            // coordinates before the element enters its first update. Without this the
            // first parity frame reports every bonus as moving from zero.
            let current_position = sprite.position_iface.get_position();
            let current_map_position = sprite.position_iface.map_position();
            sprite.position_iface.set_old_position(current_position);
            sprite
                .position_iface
                .set_old_map_position(current_map_position);
            let entity = Entity::Bonus(crate::element::ElementBonus {
                element: {
                    let mut initial_element = crate::element::ElementData::default();
                    initial_element.kind = crate::element::ElementKind::ObjectBonus;
                    // Bonuses are blipped on non-forest levels.
                    initial_element.blipped = !self.world.weather.is_forest_level;
                    initial_element.sprite = sprite;
                    initial_element
                },
                object: crate::element::ObjectData {
                    quantity: stored_quantity,
                    object_type,
                    associated_action,
                    ..Default::default()
                },
            });
            let named_eid = self.add_entity(entity);
            bind_named_entity(assets, loaded, "items", index, named_eid);
            // Each RANSOM bonus feeds its mapped value
            // (100/500/1000/2500/5000) into `bonus_money`. Without this,
            // the "Level money" debriefing row and the `money` console
            // cheat always see 0 for bonus money.
            if matches!(bonus_kind, crate::element::BonusItemType::Ransom) {
                self.mission_domain.mission_stat.bonus_money += stored_quantity as u32;
            }
        }
        Ok(())
    }

    pub(super) fn spawn_scrolls_stage(
        &mut self,
        assets: &mut LevelAssets,
        loaded: &crate::level_data::LoadedLevel,
        config: SimConfig,
    ) -> Result<Vec<crate::element::EntityId>, EngineError> {
        let char_base_dir = "Data/Characters";
        let bank_signature = assets.bank_signature;
        // Spawn scrolls (PARC chunk).
        //
        // Each scroll uses the "BONUS_Parchment" / "BONUS Parchemin"
        // sprite pair.
        //
        // `force_visible` on the raw scroll is only used once during init
        // (forced visibility sets visible status). Collect the handles here
        // and flush them after `load_mission_script` so native-visible scroll
        // state still begins at the historical script boundary.
        let mut force_visible_scroll_ids: Vec<crate::element::EntityId> = Vec::new();
        // Reset the scroll-id → EntityId map (repopulated per-level).
        // Reserved capacity matches the PARC chunk count exactly.
        assets.entities.scroll_entity_ids.clear();
        assets
            .entities
            .scroll_entity_ids
            .reserve(loaded.mission.scrolls.len());
        for (index, raw) in loaded.mission.scrolls.iter().enumerate() {
            let mut sprite = crate::sprite::Sprite::default();
            if let Err(e) = sprite.load_frame_info(
                assets.sprite_scriptor_mut(),
                crate::sprite_script::FrameKind::Object,
                char_base_dir,
                "BONUS_Parchment",
                "BONUS Parchemin",
                bank_signature,
                Some(self.world.weather.ambiance.to_sprite_ambiance()),
            ) {
                tracing::error!("Failed to load scroll sprite: {e}");
            } else {
                let anim = if raw.tutorial {
                    crate::order::OrderType::BonusTwo
                } else {
                    crate::order::OrderType::BonusOne
                };
                sprite.force_animation(anim, raw.direction as u16);
                // Random sprite frame is picked later by
                // `EngineInner::initialize_all_scrolls` at mission start
                // (not at load).
            }

            // The mission stream's `action` field is ignored — the
            // initial animation is overridden based on the tutorial
            // flag, applied by `force_animation` above.
            let _ = raw.action;

            // activate when `is_to_be_replaced_by_amulet`
            // (Easy + presence[Easy]==false, so the scroll spawns in
            // place to later morph into an amulet), else
            // activate according to difficulty-specific presence. Skipping this left every
            // scroll active on Medium/Hard even when its presence flag
            // was cleared, which the render / focus paths would then
            // happily expose.
            let difficulty = config.difficulty;
            let difficulty_idx = difficulty.to_u32() as usize;
            let is_to_be_replaced_by_amulet = difficulty.rules().legacy_level
                == crate::player_profile::LegacyDifficultyLevel::Easy
                && !raw.presence[0];
            let scroll_active = if is_to_be_replaced_by_amulet {
                true
            } else {
                raw.presence.get(difficulty_idx).copied().unwrap_or(false)
            };
            Self::place_raw_sprite(&mut sprite, raw, assets, "scroll", index)?;
            // Original-game scroll loading performs the same
            // current-to-old settlement immediately after recomputing position.
            let current_position = sprite.position_iface.get_position();
            let current_map_position = sprite.position_iface.map_position();
            sprite.position_iface.set_old_position(current_position);
            sprite
                .position_iface
                .set_old_map_position(current_map_position);
            let entity = Entity::Scroll(crate::element::ElementScroll {
                element: {
                    let mut initial_element = crate::element::ElementData::default();
                    initial_element.kind = crate::element::ElementKind::ObjectScroll;
                    initial_element.sprite = sprite;
                    initial_element.active = scroll_active;
                    // Stamp `CUSTOM_DOT_INVISIBLE` (= 0) at construction.
                    // Without this the scroll's default
                    // `custom_minimap_dot = 1` leaks into
                    // `minimap::classify_default` and pre-reveal scrolls
                    // would paint a minimap dot before the PC even talks
                    // to a beggar.
                    initial_element.custom_minimap_dot = 0;
                    initial_element
                },
                object: crate::element::ObjectData {
                    object_type: crate::element::ObjectType::Scroll,
                    ..Default::default()
                },
                presence: raw.presence,
                tutorial: raw.tutorial,
                script_class: raw.script_class.clone().unwrap_or_default(),
                script_hourglass_timeout: 0,
            });
            let scroll_eid = self.add_entity(entity);
            bind_named_entity(assets, loaded, "scrolls", index, scroll_eid);
            assets.entities.scroll_entity_ids.push(scroll_eid);

            // `force_visible` flips the canonical scroll-domain status to
            // Visible. Capture ids here and flush them once the mission script
            // is loaded below.
            if raw.force_visible {
                force_visible_scroll_ids.push(scroll_eid);
            }
        }

        // NOTE: GUYS (tenants) chunk does NOT add entities to the script
        // elements array.  Tenants just register existing entities as
        // building occupants; occupant initialization runs after
        // the MissionLevelBuilder so it can operate on fully-
        // initialised entities.

        Ok(force_visible_scroll_ids)
    }
}

#[cfg(test)]
mod tests {
    use super::configure_enemy_ai_profile;

    #[test]
    fn enemy_ai_personality_is_independent_of_physical_actor_profile() {
        let mut profiles = crate::profiles::ProfileManager::default();
        profiles
            .soldiers
            .push(crate::profiles::SoldierProfile::default());
        profiles.soldiers.push(crate::profiles::SoldierProfile {
            intelligence: 60,
            courage: 75,
            ..Default::default()
        });
        let mut ai = crate::ai_enemy::EnemyAi::default();

        configure_enemy_ai_profile(
            &mut ai,
            crate::profiles::SoldierProfileIdx(1),
            true,
            0,
            0,
            &profiles,
            0,
        );

        assert!(ai.is_vip);
        assert!(!ai.profile(&profiles).vip);
        assert_eq!(ai.get_courage(&profiles), 75);
        use crate::player_profile::DifficultyLevel;
        assert_eq!(
            ai.iq_for_difficulty(&profiles, DifficultyLevel::Easy, true),
            30
        );
        assert_eq!(
            ai.iq_for_difficulty(&profiles, DifficultyLevel::Hard, true),
            100
        );
        assert_eq!(
            ai.iq_for_difficulty(&profiles, DifficultyLevel::Hard, false),
            60
        );
    }
}

/// A serialized level/mission record that carries an authored sprite
/// placement (map position, layer, sparse sector slot, facing, serialized
/// obstacle pointer, material policy).
pub(super) trait RawPlacement {
    fn placement_map_position(&self) -> MapPoint;
    fn placement_layer(&self) -> u16;
    /// Sparse position-sector slot, resolved via
    /// `EngineInner::try_sparse_position_handle`.
    fn placement_sector(&self) -> u16;
    /// Raw authored direction; only the low nibble (0-15 sector) is applied.
    fn placement_direction(&self) -> u32;
    /// Serialized obstacle pointer (`0xFFFF` = none).
    fn placement_obstacle(&self) -> u16;
    /// Material handed to `Sprite::apply_placement`. Records without an
    /// authored material keep the default.
    fn placement_material(&self, _assets: &LevelAssets) -> crate::element::GameMaterial {
        crate::element::GameMaterial::default()
    }
}

/// Implements the field accessors of [`RawPlacement`] for records whose
/// position is stored as `position_x`/`position_y` integers.
macro_rules! impl_raw_placement_fields {
    ($ty:ty, obstacle: $obstacle:ident $(, material($raw:ident, $assets:ident) => $material:expr)?) => {
        impl RawPlacement for $ty {
            fn placement_map_position(&self) -> MapPoint {
                MapPoint::new(self.position_x as f32, self.position_y as f32)
            }
            fn placement_layer(&self) -> u16 {
                self.layer
            }
            fn placement_sector(&self) -> u16 {
                self.sector
            }
            fn placement_direction(&self) -> u32 {
                self.direction
            }
            fn placement_obstacle(&self) -> u16 {
                self.$obstacle
            }
            $(
                fn placement_material(&self, $assets: &LevelAssets) -> crate::element::GameMaterial {
                    let $raw = self;
                    $material
                }
            )?
        }
    };
}

impl_raw_placement_fields!(crate::level_data::RawCivilian, obstacle: obstacle_index,
    material(raw, _assets) => crate::element::GameMaterial::from_u32(raw.material));
impl_raw_placement_fields!(crate::level_data::RawPcRescue, obstacle: obstacle_index,
    material(raw, _assets) => crate::element::GameMaterial::from_u32(raw.material));
impl_raw_placement_fields!(crate::level_data::RawSoldier, obstacle: obstacle_index,
    material(raw, _assets) => crate::element::GameMaterial::from_u32(raw.material));
impl_raw_placement_fields!(crate::level_data::RawTarget, obstacle: obstacle_index);
impl_raw_placement_fields!(crate::level_data::RawBonus, obstacle: obstacle_index);
impl_raw_placement_fields!(crate::level_data::RawScroll, obstacle: obstacle_index);

impl RawPlacement for crate::level_data::BeamMe {
    fn placement_map_position(&self) -> MapPoint {
        self.position
    }
    fn placement_layer(&self) -> u16 {
        self.layer
    }
    fn placement_sector(&self) -> u16 {
        self.sector
    }
    fn placement_direction(&self) -> u32 {
        self.direction
    }
    fn placement_obstacle(&self) -> u16 {
        self.projection_area
    }
    /// Out-of-range material silently falls back to the grid default material.
    fn placement_material(&self, assets: &LevelAssets) -> crate::element::GameMaterial {
        crate::element::GameMaterial::from_u32_with_default(
            self.material,
            assets.environment.material_sectors.default_material,
        )
    }
}

impl EngineInner {
    /// Do not substitute a public sector number for a missing placement slot.
    pub(super) fn place_raw_sprite(
        sprite: &mut crate::sprite::Sprite,
        raw: &impl RawPlacement,
        assets: &LevelAssets,
        kind: &'static str,
        index: usize,
    ) -> Result<(), EngineError> {
        let sector =
            Self::try_sparse_position_handle(assets, raw.placement_sector()).map_err(|reason| {
                EngineError::MissionLevelStage {
                    stage: "sprite placement",
                    reason: format!(
                        "{kind} {index} on layer {}: {reason}",
                        raw.placement_layer()
                    ),
                }
            })?;
        let (placement_obstacle, placement_plane) =
            resolve_placement_obstacle(assets, raw.placement_obstacle());
        sprite.apply_placement(
            raw.placement_map_position(),
            raw.placement_layer(),
            Some(sector),
            (raw.placement_direction() & 15) as i16,
            raw.placement_material(assets),
            placement_obstacle,
            placement_plane,
        );
        Ok(())
    }
}

/// Resolve the serialized obstacle once, pairing its identity with the plane
/// used for placement. Actor material and position policy stay at each caller.
pub(super) fn resolve_placement_obstacle(
    assets: &LevelAssets,
    serialized_obstacle: u16,
) -> (
    Option<crate::position_interface::ObstacleHandle>,
    Option<crate::position_interface::PlaneZCoeffs>,
) {
    let obstacle =
        crate::position_interface::ObstacleHandle::from_serialized_pointer(serialized_obstacle);
    let plane = crate::position_interface::PlaneZCoeffs::resolve_for_obstacle(
        obstacle,
        assets.environment.static_sight_obstacles.as_slice(),
    );
    (obstacle, plane)
}
