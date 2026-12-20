//! Waypoint friend checks read the partner's live brain and path.

use super::*;
use crate::ai::{AiController, AiEntityHandle, AiState, LookDirection, PathId, Position, Substate};
use crate::engine::TickCtx;

fn synchronize_index(current: u16, encoded: u16) -> u16 {
    if encoded > 500 {
        (current as i32 + encoded as i16 as i32 - 1000) as u16
    } else {
        encoded
    }
}

fn look_count(frames: u16, interval: u16) -> u8 {
    (frames / interval + 1) as u8
}

fn path_status(ai: &AiController) -> (u16, u16, bool, Option<PathId>) {
    if let Some(path) = &ai.patrol_path {
        (
            path.current_waypoint_index as u16,
            path.last_waypoint_index as u16,
            path.forward,
            Some(path.hiking_path_index),
        )
    } else {
        let path = &ai.detached_patrol_path_status;
        (
            path.current_waypoint_index as u16,
            path.last_waypoint_index as u16,
            path.forward,
            path.hiking_path_index,
        )
    }
}

impl EngineInner {
    pub(in crate::engine) fn initialize_ai_friend_check(
        &mut self,
        tcx: TickCtx<'_>,
        owner: EntityId,
        friend_id: u16,
        frames: u16,
        index: u16,
    ) {
        AiOwnerCtx::new(self, tcx, owner).initialize_ai_friend_check(friend_id, frames, index)
    }

    fn friend_check_owner_mut(&mut self, owner: EntityId) -> &mut AiController {
        self.ai_mut(owner, "friend-check owner")
    }

    fn friend_check_world_point(
        &self,
        assets: &LevelAssets,
        position: Position,
    ) -> crate::coordinates::WorldPoint3D {
        crate::ai::ai_position_to_point_3d(
            &self.world.fast_grid,
            crate::sight_obstacle::ObstacleList {
                static_obstacles: &assets.environment.static_sight_obstacles,
                dynamic_obstacles: &self.world.dynamic_sight_obstacles,
                static_active: &self.world.static_sight_obstacle_active,
            },
            position,
        )
    }

    fn check_friend_point_visibility(
        &self,
        owner: EntityId,
        assets: &LevelAssets,
        point: crate::coordinates::WorldPoint3D,
    ) -> Result<(), &'static str> {
        let entity = self.expect_entity(owner, "friend-check observer");
        if self
            .entity_building_sector(entity.element_data().sector())
            .is_some()
        {
            return Err("observer inside building");
        }
        let eye = entity
            .compute_eyes_point(None)
            .expect("friend-check observer requires eyes");
        let radius = entity
            .ai_actor_data()
            .expect("friend-check observer requires AI")
            .view_radius as f32;
        let dx = point.x - eye.x;
        let dy = (point.y - eye.y) * crate::position_interface::INVERSE_ASPECT_RATIO;
        let dz = point.z - eye.z;
        if dx * dx + dy * dy + dz * dz > radius * radius {
            return Err("outside view radius");
        }
        crate::sight_obstacle::is_reachable_3d(
            crate::sight_obstacle::ObstacleList {
                static_obstacles: &assets.environment.static_sight_obstacles,
                dynamic_obstacles: &self.world.dynamic_sight_obstacles,
                static_active: &self.world.static_sight_obstacle_active,
            },
            [eye.x, eye.y, eye.z],
            [point.x, point.y, point.z],
            crate::sight_obstacle::SIGHTOBSTACLE_OPAQUE,
        )
        .then_some(())
        .ok_or("opaque obstruction")
    }
}

impl AiOwnerCtx<'_> {
    pub(in crate::engine) fn initialize_ai_friend_check(
        &mut self,
        friend_id: u16,
        frames: u16,
        index: u16,
    ) {
        // The civilian role has no friend-check implementation.
        if self
            .engine
            .entities()
            .get(self.owner)
            .and_then(Entity::enemy_ai)
            .is_none()
        {
            return;
        }
        let target_handle = *self
            .engine
            .world
            .soldier_registry
            .all()
            .get(friend_id as usize)
            .expect("friend-check soldier index is out of range");
        let target = self
            .engine
            .expect_human_id_for_ai_handle(target_handle, "friend-check partner");
        assert!(
            self.engine
                .expect_entity(target, "friend-check partner")
                .npc_data()
                .is_some(),
            "friend-check partner must be an NPC"
        );
        self.engine
            .execute_ai_set_checkpoint_charly(self.owner, Some(AiEntityHandle::new(target_handle)));
        assert_ne!(
            self.owner, target,
            "friend-check partner cannot be the checking actor"
        );

        let ai = self.engine.ai(self.owner, "friend-check owner");
        if ai.missed_in_action.contains(&target_handle)
            || (ai.frame_when_enemy_detected > 0
                && self
                    .engine
                    .control
                    .frame_counter
                    .wrapping_sub(ai.frame_when_enemy_detected)
                    < crate::parameters_ai::NO_CHECK_FOR_AFTER_CHARLY_ALERT_TIME)
        {
            self.engine
                .execute_ai_set_checkpoint_charly(self.owner, None);
            self.resume_after_friend_check();
            return;
        }

        if frames == 0 && index != u16::MAX {
            let current = path_status(self.engine.ai(self.owner, "synchronizing owner")).0;
            let destination = synchronize_index(current, index);
            let ai = self.engine.friend_check_owner_mut(self.owner);
            ai.synchronize_index = destination;
            ai.synchronize_charly = Some(AiEntityHandle::new(target_handle));
            self.engine
                .execute_ai_set_checkpoint_charly(self.owner, None);
            assert!(
                self.engine
                    .world
                    .entities
                    .expect_ai_controller(self.owner, format_args!("friend synchronization"))
                    .macro_in_progress,
                "pure friend synchronization requires a running macro"
            );

            let entity = self.engine.expect_entity(target, "synchronizing partner");
            let partner = entity
                .ai_controller()
                .expect("synchronizing partner needs AI");
            if partner.current_state != AiState::Default || entity.is_dead() {
                self.resume_after_friend_check();
                return;
            }
            let (current, last, partner_forward, _) = path_status(partner);
            let (_, _, forward, _) = path_status(self.engine.ai(self.owner, "synchronizing owner"));
            let waypoint = if partner.macro_in_progress {
                Some(current)
            } else if partner.current_substate == Substate::DefaultEnroute {
                Some(last)
            } else {
                None
            };
            let already_there = waypoint.is_some_and(|waypoint| {
                if index < 500 {
                    waypoint == destination
                } else if partner_forward != forward {
                    forward
                } else if forward {
                    waypoint >= destination
                } else {
                    waypoint <= destination
                }
            });
            if already_there {
                self.resume_after_friend_check();
            } else {
                self.engine
                    .ai_mut(target, "synchronizing partner")
                    .synchronizing_actors
                    .push(self.owner.index());
                self.friend_check_state(Substate::DefaultSynchronizing);
            }
            return;
        }

        let partner = self.engine.ai(target, "friend-check partner");
        if !partner.has_patrol_path {
            let post = partner.initial_position;
            let mut point = self.engine.friend_check_world_point(self.tcx.assets, post);
            if let Err(ground) =
                self.engine
                    .check_friend_point_visibility(self.owner, self.tcx.assets, point)
            {
                point.z += 15.0;
                if let Err(raised) =
                    self.engine
                        .check_friend_point_visibility(self.owner, self.tcx.assets, point)
                {
                    let observer = self
                        .engine
                        .expect_entity(self.owner, "friend-check observer");
                    panic!(
                        "friend-check partner's post is not visible: owner={:?} eyes={:?} radius={} partner={target:?} friend_id={friend_id} post={post:?} raised_point={point:?} ground={ground} raised={raised}",
                        self.owner,
                        observer.compute_eyes_point(None),
                        observer
                            .ai_actor_data()
                            .expect("friend-check observer requires AI")
                            .view_radius,
                    );
                }
            }
            assert_eq!(
                index,
                u16::MAX,
                "cannot synchronize with a partner without a path"
            );
        } else {
            let path = path_status(partner)
                .3
                .expect("friend-check partner has no authored path");
            let waypoints = &self.tcx.assets.navigation.hiking_paths[path.get() as usize].waypoints;
            let count = waypoints.len() as u16;
            let mut visible = false;
            for waypoint_index in 0..count {
                let waypoint = &waypoints[waypoint_index as usize];
                let position = Position {
                    x: waypoint.x as f32,
                    y: waypoint.y as f32,
                    level: waypoint.level,
                    sector: self.tcx.assets.navigation.hiking_waypoint_sector(
                        path.get() as usize,
                        waypoint_index as usize,
                        waypoint.sector,
                    ),
                };
                let mut point = self
                    .engine
                    .friend_check_world_point(self.tcx.assets, position);
                point.z += 15.0;
                if self
                    .engine
                    .check_friend_point_visibility(self.owner, self.tcx.assets, point)
                    .is_ok()
                {
                    visible = true;
                    break;
                }
            }
            if !visible {
                tracing::warn!(
                    owner = ?self.owner,
                    ?target,
                    "no waypoint of friend-check partner is visible"
                );
                self.resume_after_friend_check();
                return;
            }
        }

        let ai = self.engine.friend_check_owner_mut(self.owner);
        if index == u16::MAX {
            ai.synchronize_charly = None;
            ai.synchronize_index = u16::MAX;
        } else {
            ai.synchronize_charly = Some(AiEntityHandle::new(target_handle));
            ai.synchronize_index = synchronize_index(path_status(ai).0, index);
        }
        ai.number_of_looks = look_count(
            frames,
            crate::parameters_ai::AI_CHECKFOR_TIME_INTERVAL as u16,
        );
        ai.delta_sorrow_level = 1000 / ai.number_of_looks as u16;
        self.friend_check_state(Substate::DefaultLookingSidewardsForCharly);
        let direction = if crate::sim_rng::u32(
            self.tcx.sim,
            crate::sim_rng::RngSite::CheckForLookDirection,
            0..2,
        ) != 0
        {
            LookDirection::LeftRight
        } else {
            LookDirection::RightLeft
        };
        self.execute_ai_look_sidewards(direction);
    }

    fn friend_check_state(&mut self, substate: Substate) {
        self.duty_set_state(AiState::Default, substate);
    }

    fn resume_after_friend_check(&mut self) {
        self.friend_check_state(Substate::DefaultInMacro);
        self.run_ai_macro();
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::ai::{DetachedPatrolPathStatus, MacroOpcode};
    use crate::engine::test_support::actors::make_test_ai_soldier;
    use crate::level_data::{RawHikingPath, RawWaypoint, WaypointCommand};

    fn checking_pair() -> (EngineInner, LevelAssets, EntityId, EntityId) {
        let mut engine = EngineInner::new();
        let (sector, _) = crate::engine::test_support::extra_engine_combat::square_sector_map(
            &mut engine,
            (16, 16),
            (1000.0, 1000.0),
        );
        let owner = engine.add_test_entity(make_test_ai_soldier(Camp::Royalists));
        let target = engine.add_test_entity(make_test_ai_soldier(Camp::Royalists));
        for id in [owner, target] {
            let entity = engine.world.entities.get_mut(id).unwrap();
            entity.element_data_mut().set_sector(Some(sector));
            entity
                .element_data_mut()
                .set_position_map(MapPoint::new(10.0, 10.0));
            let npc = entity.npc_data_mut().unwrap();
            npc.life_points = 100;
            npc.view_radius = 1000;
        }
        let mut assets = LevelAssets::new();
        crate::engine::complete_test_runtime_fixture(&mut engine, &mut assets);
        engine
            .world
            .soldier_registry
            .rebuild_from_order(&engine.world.entities, [target]);
        assets.navigation.hiking_paths = std::sync::Arc::new(vec![RawHikingPath {
            waypoints: vec![RawWaypoint {
                x: 20,
                y: 10,
                sector: 1,
                level: 0,
                command: WaypointCommand::None,
            }],
        }]);
        assets.navigation.hiking_waypoint_sectors = Some(std::sync::Arc::new(vec![vec![sector]]));
        let ai = engine.friend_check_owner_mut(owner);
        ai.current_state = AiState::Default;
        ai.current_substate = Substate::DefaultInMacro;
        ai.macro_in_progress = true;
        ai.macro_command = vec![0; 20];
        ai.macro_command[17] = MacroOpcode::Wait as u8;
        ai.macro_command[18..20].copy_from_slice(&75_u16.to_le_bytes());
        ai.macro_command_offset = 17;
        ai.number_of_remaining_macro_bytes = 3;
        let ai = engine.friend_check_owner_mut(target);
        ai.current_state = AiState::Default;
        ai.current_substate = Substate::DefaultInMacro;
        ai.has_patrol_path = true;
        ai.detached_patrol_path_status = DetachedPatrolPathStatus {
            hiking_path_index: PathId::new(0),
            forward: true,
            ..Default::default()
        };
        (engine, assets, owner, target)
    }

    fn stationary_pair(radius: u16) -> (EngineInner, LevelAssets, EntityId) {
        let (mut engine, assets, owner, target) = checking_pair();
        let observer = engine.world.entities.get_mut(owner).unwrap();
        observer.npc_data_mut().unwrap().view_radius = radius;
        let sector = observer.element_data().sector();
        let partner = engine.friend_check_owner_mut(target);
        partner.has_patrol_path = false;
        partner.initial_position = Position {
            x: 20.0,
            y: 10.0,
            level: 0,
            sector,
        };
        (engine, assets, owner)
    }

    #[test]
    fn stationary_partner_visible_only_at_raised_point_starts_look() {
        let (mut engine, assets, owner) = stationary_pair(35);
        engine.initialize_ai_friend_check(
            TickCtx::new(&crate::sim_rng::test_context(), &assets),
            owner,
            0,
            225,
            u16::MAX,
        );
        let ai = engine.friend_check_owner_mut(owner);
        assert_eq!(
            ai.current_substate,
            Substate::DefaultLookingSidewardsForCharly
        );
        assert_eq!(ai.macro_command_offset, 17);
    }

    #[test]
    #[should_panic(expected = "ground=outside view radius raised=outside view radius")]
    fn stationary_partner_beyond_both_heights_reports_why_each_check_failed() {
        let (mut engine, assets, owner) = stationary_pair(30);
        engine.initialize_ai_friend_check(
            TickCtx::new(&crate::sim_rng::test_context(), &assets),
            owner,
            0,
            225,
            u16::MAX,
        );
    }

    #[test]
    fn detached_partner_path_is_visible_without_consuming_following_wait() {
        let (mut engine, assets, owner, target) = checking_pair();
        engine.initialize_ai_friend_check(
            TickCtx::new(&crate::sim_rng::test_context(), &assets),
            owner,
            0,
            225,
            u16::MAX,
        );
        let ai = engine.friend_check_owner_mut(owner);
        assert_eq!(
            ai.current_substate,
            Substate::DefaultLookingSidewardsForCharly
        );
        assert_eq!(
            ai.checkpoint_charly,
            Some(AiEntityHandle::new(target.index()))
        );
        assert_eq!(ai.macro_command_offset, 17);
        assert_eq!(ai.number_of_remaining_macro_bytes, 3);
        assert!(!ai.macro_timer_is_running);
    }

    #[test]
    fn already_synchronized_partner_resumes_macro_on_the_same_stack() {
        let (mut engine, assets, owner, target) = checking_pair();
        let partner = engine.friend_check_owner_mut(target);
        partner.macro_in_progress = true;
        partner.detached_patrol_path_status.current_waypoint_index = 5;
        engine.initialize_ai_friend_check(
            TickCtx::new(&crate::sim_rng::test_context(), &assets),
            owner,
            0,
            0,
            5,
        );
        let ai = engine.friend_check_owner_mut(owner);
        assert_eq!(ai.current_substate, Substate::DefaultInMacro);
        assert!(ai.macro_timer_is_running);
        assert_eq!(ai.number_of_remaining_macro_bytes, 0);
        assert!(
            engine
                .friend_check_owner_mut(target)
                .synchronizing_actors
                .is_empty()
        );
    }

    #[test]
    fn pure_sync_registers_on_live_partner_before_waiting() {
        let (mut engine, assets, owner, target) = checking_pair();
        engine.initialize_ai_friend_check(
            TickCtx::new(&crate::sim_rng::test_context(), &assets),
            owner,
            0,
            0,
            5,
        );
        assert_eq!(
            engine.friend_check_owner_mut(owner).current_substate,
            Substate::DefaultSynchronizing
        );
        assert_eq!(
            engine.friend_check_owner_mut(target).synchronizing_actors,
            vec![owner.index()]
        );
    }

    #[test]
    fn point_visibility_uses_live_leaning_eyes_and_radius() {
        let (mut engine, assets, owner, _) = checking_pair();
        let entity = engine.world.entities.get_mut(owner).unwrap();
        entity
            .element_data_mut()
            .set_position_map(MapPoint::new(0.0, 0.0));
        entity.element_data_mut().set_direction_instantly(4);
        entity
            .element_data_mut()
            .set_posture(crate::element::Posture::LeaningOut);
        entity.npc_data_mut().unwrap().view_radius = 11;
        let point = crate::coordinates::WorldPoint3D {
            x: 50.0,
            y: 0.0,
            z: 45.0,
        };
        engine
            .check_friend_point_visibility(owner, &assets, point)
            .unwrap();
        engine
            .world
            .entities
            .get_mut(owner)
            .unwrap()
            .npc_data_mut()
            .unwrap()
            .view_radius = 9;
        assert_eq!(
            engine.check_friend_point_visibility(owner, &assets, point),
            Err("outside view radius")
        );
    }

    #[test]
    fn relative_indices_and_look_counts_preserve_narrowing() {
        assert_eq!(synchronize_index(7, 500), 500);
        assert_eq!(synchronize_index(3, 1002), 5);
        assert_eq!(synchronize_index(1, 998), u16::MAX);
        assert_eq!(synchronize_index(0, u16::MAX), 64_535);
        assert_eq!(look_count(254, 1), 255);
        assert_eq!(look_count(255, 1), 0);
    }
}
