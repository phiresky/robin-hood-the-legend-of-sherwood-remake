#[cfg(test)]
mod suite {
    use super::super::*;
    use crate::entity_id::{PcId, SoldierId};

    fn test_pc() -> Entity {
        Entity::Pc(crate::engine::test_support::actors::unbound_pc(
            crate::element::Posture::Undefined,
        ))
    }

    #[test]
    fn line_goal_still_uses_pathfinder_when_thick_route_is_blocked() {
        use crate::sequence::MoveFlags;

        assert!(!movement_flags_force_direct_dispatch(MoveFlags::LINE));
        assert!(movement_flags_force_direct_dispatch(MoveFlags::MAP));
        assert!(movement_flags_force_direct_dispatch(MoveFlags::STRAIGHT));
    }

    #[test]
    fn terminal_door_topology_does_not_substitute_for_thick_reachability() {
        use crate::sequence::MoveFlags;

        assert!(!movement_path_dispatch_is_direct(
            MoveFlags::empty(),
            true,
            true,
            false,
        ));
        assert!(movement_path_dispatch_is_direct(
            MoveFlags::empty(),
            true,
            true,
            true,
        ));
    }

    #[test]
    fn reachable_postponed_move_resumes_directly_at_terminal_door_handoff() {
        let assets = LevelAssets::new();
        use crate::element::{
            ActorData, ActorSoldier, Command, ElementData, ElementKind, HumanData, NpcData, Posture,
        };
        use crate::sequence::{Sequence, SequenceElement, SequenceElementData};

        let mut engine = EngineInner::new();
        engine.world.fast_grid_mut().size_map(64, 64);
        engine.world.fast_grid_mut().allocate_layers(3);
        let source = MapPoint::new(707.0, 1560.0);
        let destination = MapPoint::new(737.5406, 1709.7073);
        let mut element = {
            let mut initial_element = ElementData::from_initial_posture(Posture::Upright);
            initial_element.kind = ElementKind::ActorSoldier;
            initial_element.active = true;
            initial_element
        };
        element.set_layer(1);
        element.set_sector(crate::position_interface::SectorHandle::new(70));
        element
            .sprite
            .position_iface
            .set_move_box(crate::coordinates::MoveBox::from_coords(
                -6.0, -4.0, 6.0, 4.0,
            ));
        element.sprite.position_iface.set_pathfinder_index(
            crate::position_interface::PathfinderIndex::new(0)
                .expect("zero is a valid test pathfinder index"),
        );
        element.set_position_map(source);
        let owner = engine.add_test_entity(Entity::Soldier(ActorSoldier {
            element,
            actor: ActorData::default(),
            human: HumanData::default(),
            npc: NpcData::default(),
            soldier: crate::element::SoldierData {
                cached_camp: crate::element::Camp::Lacklandists,
                ..Default::default()
            },
        }));

        let mut pass = SequenceElement::new_movement(
            1,
            Command::PassDoor,
            Some(owner),
            OrderType::WalkingUpright,
        );
        let SequenceElementData::Movement {
            destination: pass_destination,
            layer: pass_layer,
            gate_id,
            ..
        } = &mut pass.data
        else {
            unreachable!()
        };
        *pass_destination = source;
        *pass_layer = 1;
        *gate_id = Some(crate::gate::DoorIndex::new(114).expect("114 is a valid test door index"));

        let mut route_assert = SequenceElement::new_movement(
            2,
            Command::AssertPosition,
            Some(owner),
            OrderType::WalkingUpright,
        );
        let SequenceElementData::Movement {
            destination: assert_destination,
            ..
        } = &mut route_assert.data
        else {
            unreachable!()
        };
        *assert_destination = source;
        let route_move =
            SequenceElement::new_movement(3, Command::Move, Some(owner), OrderType::WalkingUpright);
        let mut route = Sequence::new();
        route.append_element(pass);
        route.append_element(route_assert);
        route.append_element(route_move);
        let route_id = engine.t_launch_sequence(&LevelAssets::new(), route);

        assert!(
            engine
                .orders
                .sequence_manager
                .pop_next_hourglass_action()
                .is_some()
        );
        engine.t_element_in_progress(&assets, route_id, 0);
        engine.t_element_terminated(&assets, route_id, 0);
        assert!(
            engine
                .orders
                .sequence_manager
                .pop_next_hourglass_action()
                .is_some()
        );
        engine.t_element_in_progress(&assets, route_id, 1);
        engine.t_element_terminated(&assets, route_id, 1);

        let mut postponed =
            SequenceElement::new_movement(1, Command::Move, Some(owner), OrderType::WalkingUpright);
        let SequenceElementData::Movement {
            destination: stored_destination,
            layer,
            sector,
            tolerance,
            ..
        } = &mut postponed.data
        else {
            unreachable!()
        };
        *stored_destination = destination;
        *layer = 2;
        *sector = crate::position_interface::SectorHandle::new(88);
        *tolerance = 30.0;
        let postponed_id = engine.t_launch_element(&LevelAssets::new(), postponed);

        assert!(has_deferred_post_door_route_continuation(
            &engine.orders.sequence_manager,
            owner,
            source,
            1,
        ));
        let outcome = engine.try_dispatch_move_path(
            TickCtx::new(&crate::sim_rng::test_context(), &LevelAssets::new()),
            owner,
            SequenceElementRef::new(postponed_id, 0),
            destination,
            OrderType::WalkingUpright,
        );
        assert!(matches!(outcome, MovePathOutcome::Success));
        let postponed = engine
            .orders
            .sequence_manager
            .get_element(postponed_id, 0)
            .unwrap();
        assert_eq!(postponed.command, Command::MoveOk);
        assert!(engine.orders.pending_path_requests.waiting.is_empty());
    }

    #[test]
    fn every_non_direct_request_uses_the_source_extraction_gate() {
        assert!(path_request_needs_source_extraction(false, false));
        assert!(!path_request_needs_source_extraction(false, true));
        assert!(!path_request_needs_source_extraction(true, false));
    }

    fn request(owner: EntityId, speed: crate::pathfinder::PathFinderSpeed) -> PendingPathRequest {
        PendingPathRequest {
            restored_from_v48: false,
            owner,
            seq_id: crate::sequence::SequenceId(1),
            elem_idx: 0,
            source: MapPoint::new(10.0, 10.0),
            dest: MapPoint::new(20.0, 20.0),
            layer: 0,
            sector: 0,
            legacy_sector: 0,
            half_diagonal_idx: 0,
            use_first_point: false,
            move_action: OrderType::WalkingUpright,
            speed,
            reverse: false,
            tolerance: 0.0,
            antagonist: None,
            is_pass_door: false,
            elem_flags: crate::sequence::MoveFlags::empty(),
            sword_movement_context: false,
            is_fast: false,
        }
    }

    fn advance_fake_frame(queue: &mut PendingPathRequestQueue) -> Option<EntityId> {
        let completed = queue.take_completed().map(|(processed, valid)| {
            assert!(valid, "ordinary fake-frame request became ignored");
            processed.request.owner
        });
        if let Some(request) = queue.pop_to_start() {
            queue.set_in_flight(request, Some(Vec::new()));
        }
        completed
    }

    #[test]
    fn original_two_request_special_case_keeps_first_request_first() {
        let npc = EntityId::Soldier(SoldierId(1));
        let pc = EntityId::Pc(PcId(2));
        let mut queue = PendingPathRequestQueue::default();

        // Path-request insertion appends unconditionally while fewer than two entries
        // exist, so this later FAST PC does not overtake the first MEDIUM NPC.
        queue.enqueue(request(npc, crate::pathfinder::PathFinderSpeed::Medium));
        queue.enqueue(request(pc, crate::pathfinder::PathFinderSpeed::Fast));

        assert_eq!(
            advance_fake_frame(&mut queue),
            None,
            "frame 1 only starts NPC"
        );
        assert_eq!(advance_fake_frame(&mut queue), Some(npc), "frame 2");
        assert_eq!(advance_fake_frame(&mut queue), Some(pc), "frame 3");
        assert_eq!(advance_fake_frame(&mut queue), None, "frame 4 is empty");
    }

    #[test]
    fn resolves_one_per_frame_in_original_priority_and_in_flight_order() {
        let npc_1 = EntityId::Soldier(SoldierId(1));
        let npc_2 = EntityId::Soldier(SoldierId(2));
        let pc_1 = EntityId::Pc(PcId(3));
        let pc_2 = EntityId::Pc(PcId(4));
        let mut queue = PendingPathRequestQueue::default();

        queue.enqueue(request(npc_1, crate::pathfinder::PathFinderSpeed::Medium));
        queue.enqueue(request(npc_2, crate::pathfinder::PathFinderSpeed::Medium));
        queue.enqueue(request(pc_1, crate::pathfinder::PathFinderSpeed::Fast));

        let mut completed_by_frame = Vec::new();
        assert_eq!(advance_fake_frame(&mut queue), None, "frame 1 starts pc_1");
        completed_by_frame.push((2, advance_fake_frame(&mut queue).unwrap()));

        // Frame 2 returns pc_1 and starts npc_1. A new FAST request can
        // overtake queued npc_2, but cannot displace in-flight npc_1.
        queue.enqueue(request(pc_2, crate::pathfinder::PathFinderSpeed::Fast));
        completed_by_frame.push((3, advance_fake_frame(&mut queue).unwrap()));
        completed_by_frame.push((4, advance_fake_frame(&mut queue).unwrap()));
        completed_by_frame.push((5, advance_fake_frame(&mut queue).unwrap()));

        assert_eq!(
            completed_by_frame,
            vec![(2, pc_1), (3, npc_1), (4, pc_2), (5, npc_2)]
        );
        assert_eq!(advance_fake_frame(&mut queue), None, "frame 6 is empty");
    }

    #[test]
    fn cancelled_head_is_delivered_invalid_and_occupies_its_result_slot() {
        let cancelled = EntityId::Pc(PcId(3));
        let successor = EntityId::Soldier(SoldierId(4));
        let mut queue = PendingPathRequestQueue::default();
        queue.enqueue(request(cancelled, crate::pathfinder::PathFinderSpeed::Fast));
        queue.enqueue(request(
            successor,
            crate::pathfinder::PathFinderSpeed::Medium,
        ));
        let first = queue.pop_to_start().expect("cancelled head starts");
        queue.set_in_flight(first, Some(vec![MapPoint::new(20.0, 20.0)]));

        queue.cancel_for_owner(cancelled);
        let (completed, valid) = queue
            .take_completed()
            .expect("cancelled head still completes");
        assert_eq!(completed.request.owner, cancelled);
        assert!(!valid);

        let next = queue.pop_to_start().expect("successor remains queued");
        assert_eq!(next.owner, successor);
    }

    #[test]
    fn entity_teardown_retains_in_flight_head_until_invalid_completion() {
        let removed = EntityId::Pc(PcId(3));
        let successor = EntityId::Soldier(SoldierId(4));
        let mut queue = PendingPathRequestQueue::default();
        queue.enqueue(request(removed, crate::pathfinder::PathFinderSpeed::Fast));
        queue.enqueue(request(
            successor,
            crate::pathfinder::PathFinderSpeed::Medium,
        ));
        let first = queue.pop_to_start().expect("removed owner starts");
        queue.set_in_flight(first, Some(vec![MapPoint::new(20.0, 20.0)]));

        queue.remove_entity(removed);

        assert!(queue.ignore_next_path);
        assert!(queue.in_flight.is_some(), "logical head remains in flight");
        assert_eq!(queue.waiting.len(), 1);
        assert_eq!(queue.waiting[0].owner, successor);
        let (completed, valid) = queue
            .take_completed()
            .expect("removed head consumes its completion slot");
        assert_eq!(completed.request.owner, removed);
        assert!(!valid);
    }

    #[test]
    fn entity_teardown_retains_waiting_logical_head() {
        let removed = EntityId::Pc(PcId(3));
        let successor = EntityId::Soldier(SoldierId(4));
        let mut queue = PendingPathRequestQueue::default();
        queue.enqueue(request(removed, crate::pathfinder::PathFinderSpeed::Fast));
        queue.enqueue(request(
            successor,
            crate::pathfinder::PathFinderSpeed::Medium,
        ));

        queue.remove_entity(removed);

        assert!(queue.ignore_next_path);
        assert_eq!(queue.waiting.len(), 2);
        assert_eq!(queue.waiting[0].owner, removed);
        assert_eq!(queue.waiting[1].owner, successor);
    }

    #[test]
    fn target_teardown_keeps_cancelled_head_completion_and_unrelated_order() {
        let owner = EntityId::Pc(PcId(3));
        let removed = EntityId::Soldier(SoldierId(4));
        let successor = EntityId::Soldier(SoldierId(5));
        for in_flight in [false, true] {
            let mut head = request(owner, crate::pathfinder::PathFinderSpeed::Fast);
            head.antagonist = Some(removed);
            let mut queue = PendingPathRequestQueue::restore_v48_waiting(vec![
                head.clone(),
                request(successor, crate::pathfinder::PathFinderSpeed::Medium),
                head,
                request(owner, crate::pathfinder::PathFinderSpeed::Fast),
            ]);
            if in_flight {
                let head = queue.pop_to_start().unwrap();
                queue.set_in_flight(head, None);
            }
            queue.remove_entity(removed);
            queue.remove_entity(removed);
            assert!(queue.ignore_next_path);
            if !in_flight {
                let head = queue.pop_to_start().unwrap();
                queue.set_in_flight(head, None);
            }
            let (completed, valid) = queue.take_completed().unwrap();
            assert_eq!(completed.request.antagonist, Some(removed));
            assert!(
                !valid,
                "cancelled head still consumes its normal result slot"
            );
            assert_eq!(queue.pop_to_start().unwrap().owner, successor);
            assert_eq!(queue.pop_to_start().unwrap().owner, owner);
            assert!(queue.pop_to_start().is_none());
        }
    }

    #[test]
    fn cancelled_waiting_head_starts_even_after_its_element_dies() {
        let cancelled = EntityId::Soldier(SoldierId(3));
        let mut queue = PendingPathRequestQueue::default();
        queue.enqueue(request(cancelled, crate::pathfinder::PathFinderSpeed::Fast));

        queue.cancel_for_owner(cancelled);
        assert!(queue.ignore_next_path);
        let retained = queue.pop_to_start().expect("cancelled head remains queued");
        let cancelled_result = retained_cancelled_path_result(queue.ignore_next_path)
            .expect("cancelled path search exits with an empty raw path");
        assert!(cancelled_result.is_empty());
        queue.set_in_flight(retained, Some(cancelled_result));

        let (completed, valid) = queue
            .take_completed()
            .expect("cancelled head still consumes a completion slot");
        assert_eq!(completed.request.owner, cancelled);
        assert!(!valid);
    }

    #[test]
    fn parity_snapshot_keeps_ready_head_before_waiting_fifo() {
        let ready_owner = EntityId::Pc(PcId(3));
        let waiting_owner = EntityId::Soldier(SoldierId(4));
        let mut queue = PendingPathRequestQueue::default();
        queue.enqueue(request(
            ready_owner,
            crate::pathfinder::PathFinderSpeed::Fast,
        ));
        queue.enqueue(request(
            waiting_owner,
            crate::pathfinder::PathFinderSpeed::Medium,
        ));
        let ready = queue.pop_to_start().expect("head starts synchronously");
        queue.set_in_flight(ready, None);
        queue.cancel_for_owner(ready_owner);

        let mut grid = crate::fast_find_grid::FastFindGrid::new();
        grid.add_move_box_half_diagonal(crate::coordinates::MoveBoxHalfDiagonal::new(1.0, 1.0));
        let (ignored, snapshot) = queue.parity_state(&grid);

        assert!(ignored);
        assert_eq!(snapshot.len(), 2);
        assert!(snapshot[0].in_flight);
        assert_eq!(snapshot[0].request.actor, ready_owner);
        assert_eq!(snapshot[0].waypoints, Some(Vec::new()));
        assert!(!snapshot[1].in_flight);
        assert_eq!(snapshot[1].request.actor, waiting_owner);
        assert_eq!(snapshot[1].waypoints, None);
    }

    #[test]
    fn pending_make_rewrites_first_request_like_original_pathfinder() {
        let owner = EntityId::Pc(PcId(3));
        let mut queue = PendingPathRequestQueue::default();
        queue.enqueue(request(owner, crate::pathfinder::PathFinderSpeed::Fast));

        queue.make_fast(owner, 7);
        assert_eq!(queue.waiting[0].move_action, OrderType::RunningUpright);
        assert_eq!(queue.waiting[0].half_diagonal_idx, 7);

        queue.make_slow(owner, 7);
        assert_eq!(queue.waiting[0].move_action, OrderType::WalkingUpright);

        queue.make_crouched(owner, 9);
        assert_eq!(queue.waiting[0].move_action, OrderType::WalkingCrouched);
        assert_eq!(queue.waiting[0].half_diagonal_idx, 9);

        queue.make_upright(owner, 7);
        assert_eq!(queue.waiting[0].move_action, OrderType::WalkingUpright);
        assert_eq!(queue.waiting[0].half_diagonal_idx, 7);
    }

    #[test]
    fn path_schedule_context_expires_live_failure_without_mutating_sequence_state() {
        let owner = EntityId::Pc(PcId(0));
        let mut world = WorldState::new();
        world.entities.push(Some(test_pc()));
        let mut orders = OrderRuntime::new();
        let mut element = crate::sequence::SequenceElement::new(
            1,
            crate::element::Command::MoveWaiting,
            Some(owner),
        );
        element.priority = crate::sequence::SequencePriority::Normal;
        let sequence_id = orders.sequence_manager.insert_element(element);
        let element = orders
            .sequence_manager
            .get_element_mut(sequence_id, 0)
            .expect("launched movement element");
        element.state = crate::sequence::SequenceState::InProgress;
        element.command = crate::element::Command::MoveWaiting;
        orders
            .failed_path_requests
            .push(FailedPathRequest::from_pending(
                PendingPathRequest::test_request(owner, SequenceElementRef::new(sequence_id, 0)),
                10,
            ));

        let at_boundary = {
            let (entities, fast_grid, pathfinder) = world.path_schedule_parts();
            let (pending, failed, sequence_manager) = orders.path_schedule_parts();
            PathScheduleContext::new(
                110,
                entities,
                fast_grid,
                pathfinder,
                pending,
                failed,
                sequence_manager,
            )
            .take_next_expired_failure()
        };
        assert!(at_boundary.is_none());
        assert_eq!(orders.failed_path_requests.len(), 1);

        let after_boundary = {
            let (entities, fast_grid, pathfinder) = world.path_schedule_parts();
            let (pending, failed, sequence_manager) = orders.path_schedule_parts();
            PathScheduleContext::new(
                111,
                entities,
                fast_grid,
                pathfinder,
                pending,
                failed,
                sequence_manager,
            )
            .take_next_expired_failure()
        };
        let after_boundary = after_boundary.expect("failure expires at age 101");
        assert_eq!(after_boundary.request.owner, owner);
        assert_eq!(after_boundary.age, 101);
        assert!(after_boundary.owner_is_pc);
        assert!(orders.failed_path_requests.is_empty());
        assert_eq!(
            orders
                .sequence_manager
                .get_element(sequence_id, 0)
                .expect("path context retains the live movement element")
                .state,
            crate::sequence::SequenceState::InProgress,
            "sequence mutation remains a root-coordinator consequence"
        );
    }

    #[test]
    fn expired_failure_scan_rechecks_liveness_after_each_owner_boundary() {
        let first_owner = EntityId::Pc(PcId(0));
        let later_owner = EntityId::Pc(PcId(1));
        let mut world = WorldState::new();
        world.entities.push(Some(test_pc()));
        world.entities.push(Some(test_pc()));
        let mut orders = OrderRuntime::new();

        let mut launch_waiting = |owner| {
            let mut element = crate::sequence::SequenceElement::new(
                1,
                crate::element::Command::MoveWaiting,
                Some(owner),
            );
            element.state = crate::sequence::SequenceState::InProgress;
            let sequence = orders.sequence_manager.insert_element(element);
            let element = orders
                .sequence_manager
                .get_element_mut(sequence, 0)
                .expect("launched movement element");
            element.state = crate::sequence::SequenceState::InProgress;
            element.command = crate::element::Command::MoveWaiting;
            sequence
        };
        let first_sequence = launch_waiting(first_owner);
        let later_sequence = launch_waiting(later_owner);
        orders.failed_path_requests.extend([
            FailedPathRequest::from_pending(
                PendingPathRequest::test_request(
                    first_owner,
                    SequenceElementRef::new(first_sequence, 0),
                ),
                0,
            ),
            FailedPathRequest::from_pending(
                PendingPathRequest::test_request(
                    later_owner,
                    SequenceElementRef::new(later_sequence, 0),
                ),
                0,
            ),
        ]);

        let first = {
            let (entities, fast_grid, pathfinder) = world.path_schedule_parts();
            let (pending, failed, sequence_manager) = orders.path_schedule_parts();
            PathScheduleContext::new(
                101,
                entities,
                fast_grid,
                pathfinder,
                pending,
                failed,
                sequence_manager,
            )
            .take_next_expired_failure()
        }
        .expect("first failure expires");
        assert_eq!(first.request.owner, first_owner);

        // Model a synchronous consequence of the first owner's condolation
        // invalidating the later request before the Original list walk reaches
        // it. A pre-batched scan would already have committed both outcomes.
        orders
            .sequence_manager
            .get_element_mut(later_sequence, 0)
            .expect("later movement remains registered")
            .state = crate::sequence::SequenceState::Interrupted;

        let later = {
            let (entities, fast_grid, pathfinder) = world.path_schedule_parts();
            let (pending, failed, sequence_manager) = orders.path_schedule_parts();
            PathScheduleContext::new(
                101,
                entities,
                fast_grid,
                pathfinder,
                pending,
                failed,
                sequence_manager,
            )
            .take_next_expired_failure()
        };
        assert!(later.is_none());
        assert!(orders.failed_path_requests.is_empty());
    }

    #[test]
    #[should_panic(expected = "retains a live sequence element but its owner entity is missing")]
    fn path_schedule_context_rejects_missing_owner_for_live_expired_failure() {
        let owner = EntityId::Pc(PcId(0));
        let mut world = WorldState::new();
        let mut orders = OrderRuntime::new();
        let mut element = crate::sequence::SequenceElement::new(
            1,
            crate::element::Command::MoveWaiting,
            Some(owner),
        );
        element.state = crate::sequence::SequenceState::InProgress;
        let sequence_id = orders.sequence_manager.insert_element(element);
        let element = orders
            .sequence_manager
            .get_element_mut(sequence_id, 0)
            .expect("launched movement element");
        element.state = crate::sequence::SequenceState::InProgress;
        element.command = crate::element::Command::MoveWaiting;
        orders
            .failed_path_requests
            .push(FailedPathRequest::from_pending(
                PendingPathRequest::test_request(owner, SequenceElementRef::new(sequence_id, 0)),
                0,
            ));

        let (entities, fast_grid, pathfinder) = world.path_schedule_parts();
        let (pending, failed, sequence_manager) = orders.path_schedule_parts();
        let _ = PathScheduleContext::new(
            101,
            entities,
            fast_grid,
            pathfinder,
            pending,
            failed,
            sequence_manager,
        )
        .take_next_expired_failure();
    }
}

#[cfg(test)]
mod direct_movement_tests {
    use super::super::*;
    use crate::coordinates::MoveBox;
    use crate::element::Posture;
    use crate::engine::test_support::actors::TestActor;
    use crate::fast_find_grid::{FastFindGrid, GridLine};

    #[test]
    fn direct_movement_stops_at_wall_without_selecting_clear_upper_layer() {
        let mut grid = FastFindGrid::new();
        grid.size_map(4, 4);
        grid.allocate_layers(2);
        grid.add_line(
            GridLine::new(MapPoint::new(0., 128.), MapPoint::new(256., 128.), true),
            0,
        );
        let source = MapPoint::new(100., 110.);
        let bounds = MoveBox::from_coords(-5., -5., 5., 5.);
        let direction = MapVec::new(0., 1.);
        let ground = direct_movement_endpoint(&grid, source, 0, &bounds, direction);
        let upper = direct_movement_endpoint(&grid, source, 1, &bounds, direction);
        assert_eq!(ground.x, source.x);
        assert!(ground.y > source.y && ground.y < 128. - 5.);
        assert_eq!(upper, MapPoint::new(100., 142.));
        assert_eq!(
            direct_movement_endpoint(&grid, ground, 0, &bounds, direction),
            ground
        );
        // Turning away works immediately, without looking for stairs or an escape route.
        assert!(
            direct_movement_endpoint(&grid, ground, 0, &bounds, MapVec::new(0., -1.)).y < ground.y
        );
    }

    fn fixture() -> (EngineInner, LevelAssets, EntityId) {
        let mut engine = EngineInner::new();
        engine.world.fast_grid_mut().size_map(4, 4);
        engine.world.fast_grid_mut().allocate_layers(2);
        let mut pc = TestActor::pc(Posture::Upright)
            .map_position(MapPoint::new(100., 100.))
            .build();
        let mut conversion = crate::engine::test_support::unmapped_conversion();
        let mut scripts = Vec::new();
        for (action, distance) in [
            (OrderType::WalkingUpright, 4),
            (OrderType::RunningUpright, 8),
            (OrderType::WaitingUpright, 0),
        ] {
            conversion[action as usize] = scripts.len() as u16;
            scripts.extend(vec![
                crate::sprite_script::SpriteScript {
                    action_id: action as u16,
                    action_done: 0,
                    average_speed: distance as f32,
                    hotspot: crate::coordinates::SpriteLocalPoint::ZERO,
                    sum_distance: distance,
                    frame_ids: vec![1],
                    delays: vec![0],
                    distances: vec![distance],
                    offsets: vec![crate::coordinates::SpriteFrameOffset::ZERO],
                    sound_ids: vec![0],
                };
                16
            ]);
        }
        pc.element_data_mut().sprite = crate::sprite::Sprite::new(
            std::sync::Arc::new(scripts),
            std::sync::Arc::new(conversion),
        );
        pc.element_data_mut()
            .set_position_map(MapPoint::new(100., 100.));
        pc.element_data_mut().set_layer(0);
        pc.element_data_mut().active = true;
        pc.position_iface_mut()
            .set_move_box(MoveBox::from_coords(-5., -5., 5., 5.));
        let owner = engine.add_test_entity(pc);
        let assets = engine.test_runtime_assets();
        (engine, assets, owner)
    }

    fn doorway() -> (EngineInner, LevelAssets, EntityId) {
        use crate::engine::test_support::square_sector;
        use crate::fast_find_grid::SectorIndex;
        use crate::position_interface::SectorHandle;

        let (mut engine, assets, owner) = fixture();
        let grid = engine.world.fast_grid_mut();
        let outside = square_sector(7, 0, MapPoint::ZERO, MapPoint::new(140., 256.));
        let inside = square_sector(8, 1, MapPoint::new(140., 0.), MapPoint::new(256., 256.));
        let sector_out = outside.sector_number;
        let sector_in = inside.sector_number;
        let sector_out_index = SectorIndex::new(grid.add_sector(outside, 0));
        let sector_in_index = SectorIndex::new(grid.add_sector(inside, 1));
        for layer in [0, 1] {
            grid.add_line(
                GridLine::new(MapPoint::new(140., 0.), MapPoint::new(140., 256.), true),
                layer,
            );
        }
        engine
            .ent_mut(owner)
            .position_iface_mut()
            .set_sector_topology(
                Some(SectorHandle::from_number(sector_out)),
                sector_out_index,
            );
        engine
            .script_domains
            .interactables
            .doors
            .push(crate::gate::Door {
                sector_out,
                sector_in,
                sector_out_index,
                sector_in_index,
                layer_in: 1,
                point_out: MapPoint::new(120., 100.),
                point_mid: MapPoint::new(140., 100.),
                point_in: MapPoint::new(160., 100.),
                ..Default::default()
            });
        (engine, assets, owner)
    }

    fn doorway_tick(engine: &mut EngineInner, tcx: TickCtx<'_>, owner: EntityId) {
        engine.control.frame_counter += 1;
        engine.expire_direct_movement(tcx);
        engine.t_tick_actor_owner_envelopes(tcx.assets);
        engine.t_hourglass_phase_sequences(tcx.assets);
        assert!(engine.orders.pending_path_requests.waiting.is_empty());
        assert!(engine.orders.pending_path_requests.in_flight.is_none());
    }

    #[test]
    fn direct_movement_held_through_door_resumes_on_each_exit_layer() {
        let (mut engine, assets, owner) = doorway();
        let sim = crate::sim_rng::test_context();
        let tcx = TickCtx::new(&sim, &assets);
        for (dx, layer, sector) in [(1., 1, 8), (-1., 0, 7)] {
            let mut pass = None;
            let mut saw_exit_leg = false;
            for _ in 0..80 {
                let running = dx < 0.;
                engine.apply_direct_move(tcx, owner, MapVec::new(dx, 0.), running);
                doorway_tick(&mut engine, tcx, owner);
                if let Some((_, direction)) = engine.actor_selected_pass_door(owner) {
                    assert_eq!(direction, i16::from(dx > 0.));
                    let selected = engine.actor(owner).selected_sequence_element.unwrap();
                    assert_eq!(*pass.get_or_insert(selected), selected);
                    assert!(engine.actor(owner).direct_control.is_none());
                    saw_exit_leg |= engine.elem(owner).layer() == layer;
                }
                if (engine.elem(owner).position_map().x - 140.) * dx > 32. {
                    break;
                }
            }
            assert!(saw_exit_leg);
            assert!((engine.elem(owner).position_map().x - 140.) * dx > 32.);
            assert_eq!(engine.elem(owner).layer(), layer);
            assert_eq!(engine.elem(owner).sector().unwrap().get(), sector);
            assert!(engine.ent(owner).position_iface().is_anti_collision_on());
            assert!(engine.actor(owner).direct_control.is_some());
        }
    }

    #[test]
    fn direct_movement_release_during_door_finishes_only_the_crossing() {
        let (mut engine, assets, owner) = doorway();
        let sim = crate::sim_rng::test_context();
        let tcx = TickCtx::new(&sim, &assets);
        engine
            .elem_mut(owner)
            .set_position_map(MapPoint::new(120., 100.));
        // Two pulses before dispatch must only queue one pass.
        for running in [false, true] {
            engine.apply_direct_move(tcx, owner, MapVec::new(1., 0.), running);
        }
        assert_eq!(
            engine
                .orders
                .sequence_manager
                .deferred_elements_to_go()
                .len(),
            1
        );
        doorway_tick(&mut engine, tcx, owner);
        assert!(engine.actor_selected_pass_door(owner).is_some());
        for _ in 0..40 {
            doorway_tick(&mut engine, tcx, owner);
        }
        assert_eq!(engine.elem(owner).layer(), 1);
        assert!((engine.elem(owner).position_map().x - 160.).abs() <= 4.);
        assert!(engine.actor_selected_pass_door(owner).is_none());
        assert!(engine.actor(owner).direct_control.is_none());
        assert!(engine.ent(owner).position_iface().is_anti_collision_on());
    }

    #[test]
    fn direct_movement_door_requires_alignment_access_and_clear_approach() {
        let (mut engine, _assets, owner) = doorway();
        let forward = MapVec::new(1., 0.);
        let can_enter = |engine: &EngineInner, direction| {
            engine
                .direct_movement_door(engine.ent(owner), direction)
                .is_some()
        };
        assert!(can_enter(&engine, forward));
        for direction in [-forward, MapVec::new(0., 1.)] {
            assert!(!can_enter(&engine, direction));
        }
        engine.script_domains.interactables.doors[0].locked_pc = true;
        assert!(!can_enter(&engine, forward));
        engine.script_domains.interactables.doors[0].locked_pc = false;
        engine.script_domains.interactables.doors[0].passage_blocked = true;
        assert!(!can_enter(&engine, forward));
        engine.script_domains.interactables.doors[0].passage_blocked = false;
        engine.elem_mut(owner).set_layer(1);
        assert!(!can_enter(&engine, forward));
        engine.elem_mut(owner).set_layer(0);
        engine.world.fast_grid_mut().add_line(
            GridLine::new(MapPoint::new(110., 0.), MapPoint::new(110., 256.), true),
            0,
        );
        assert!(!can_enter(&engine, forward));
    }

    #[test]
    fn direct_movement_drives_animation_and_stops_on_release() {
        let (mut engine, assets, owner) = fixture();
        let sim = crate::sim_rng::test_context();
        let tcx = TickCtx::new(&sim, &assets);
        for frame in 0..12 {
            engine.control.frame_counter = frame;
            engine.apply_direct_move(tcx, owner, MapVec::new(1., 0.), false);
            engine.control.frame_counter += 1;
            engine.expire_direct_movement(tcx);
            engine.t_tick_actor_owner_envelopes(&assets);
            engine.t_hourglass_phase_sequences(&assets);
        }
        let reached = engine.elem(owner).position_map();
        assert!(
            reached.x > 100.,
            "held input must actually move the character: {reached:?}"
        );
        assert_eq!(reached.y, 100.);
        engine.control.frame_counter += 1;
        engine.expire_direct_movement(tcx);
        for _ in 0..3 {
            engine.t_tick_actor_owner_envelopes(&assets);
            engine.t_hourglass_phase_sequences(&assets);
        }
        assert_eq!(engine.elem(owner).position_map(), reached);
        assert!(engine.orders.pending_path_requests.waiting.is_empty());
        assert!(engine.orders.pending_path_requests.in_flight.is_none());
    }

    #[test]
    fn direct_movement_held_into_wall_never_crosses_or_routes_around_it() {
        let (mut engine, assets, owner) = fixture();
        engine.world.fast_grid_mut().add_line(
            GridLine::new(MapPoint::new(130., 0.), MapPoint::new(130., 256.), true),
            0,
        );
        let sim = crate::sim_rng::test_context();
        let tcx = TickCtx::new(&sim, &assets);
        for frame in 0..30 {
            engine.control.frame_counter = frame;
            engine.apply_direct_move(tcx, owner, MapVec::new(1., 0.), true);
            engine.control.frame_counter += 1;
            engine.expire_direct_movement(tcx);
            engine.t_tick_actor_owner_envelopes(&assets);
            engine.t_hourglass_phase_sequences(&assets);
            let position = engine.elem(owner).position_map();
            assert!(position.x >= 100. && position.x < 125., "{position:?}");
            assert_eq!(position.y, 100.);
            assert_eq!(engine.elem(owner).layer(), 0);
            assert!(engine.orders.pending_path_requests.waiting.is_empty());
            assert!(engine.orders.pending_path_requests.in_flight.is_none());
        }
        assert!(engine.elem(owner).position_map().x > 100.);
    }

    #[test]
    fn direct_movement_retargets_same_instruction_and_expires_without_input() {
        let (mut engine, assets, owner) = fixture();
        let sim = crate::sim_rng::test_context();
        let tcx = TickCtx::new(&sim, &assets);
        engine.apply_direct_move(tcx, owner, MapVec::new(1., 0.), false);
        let instruction = engine.actor(owner).direct_control.unwrap().instruction;
        engine.t_hourglass_phase_sequences(&assets);
        assert!(engine.orders.pending_path_requests.waiting.is_empty());
        assert!(engine.orders.pending_path_requests.in_flight.is_none());
        assert_eq!(
            engine.actor(owner).selected_sequence_element,
            Some(instruction)
        );
        engine.control.frame_counter = 1;
        engine.apply_direct_move(tcx, owner, MapVec::new(-1., 0.), false);
        assert_eq!(
            engine.actor(owner).direct_control.unwrap().instruction,
            instruction
        );
        assert_eq!(
            engine.ent(owner).position_iface().map_goal(),
            MapPoint::new(68., 100.)
        );
        let element = engine
            .orders
            .sequence_manager
            .get_element(instruction.sequence_id, instruction.element_index)
            .unwrap();
        assert!(element.orders.iter().all(|order| order.target_x == 68.));
        let bytes = crate::engine::snapshot::encode_native_engine_inner(&engine);
        let mut restored = crate::engine::snapshot::decode_native_engine_inner(&bytes).unwrap();
        assert_eq!(
            restored.actor(owner).direct_control.unwrap().instruction,
            instruction
        );
        restored.control.frame_counter = 3;
        restored.expire_direct_movement(tcx);
        assert!(restored.actor(owner).direct_control.is_none());

        engine.control.frame_counter = 2;
        engine.expire_direct_movement(tcx);
        assert!(engine.actor(owner).direct_control.is_some());
        engine.control.frame_counter = 3;
        engine.expire_direct_movement(tcx);
        assert!(engine.actor(owner).direct_control.is_none());
        assert_eq!(engine.elem(owner).position_map(), MapPoint::new(100., 100.));
        assert!(engine.orders.pending_path_requests.waiting.is_empty());
        assert!(engine.orders.pending_path_requests.in_flight.is_none());
    }

    #[test]
    fn direct_movement_release_preserves_pending_mouse_order() {
        let (mut engine, assets, owner) = fixture();
        let sim = crate::sim_rng::test_context();
        let tcx = TickCtx::new(&sim, &assets);
        engine.apply_direct_move(tcx, owner, MapVec::new(1., 0.), false);
        engine.t_hourglass_phase_sequences(&assets);
        let replacement = engine.t_launch_element(
            &assets,
            crate::sequence::SequenceElement::new_movement(
                1,
                crate::element::Command::Move,
                Some(owner),
                OrderType::WalkingUpright,
            ),
        );
        engine.control.frame_counter = 2;
        engine.expire_direct_movement(tcx);
        assert_eq!(
            engine
                .orders
                .sequence_manager
                .get_element(replacement, 0)
                .unwrap()
                .state,
            crate::sequence::SequenceState::Todo
        );
        assert!(engine.actor(owner).direct_control.is_none());
    }

    #[test]
    fn direct_movement_release_does_not_stop_replacement_order() {
        let (mut engine, assets, owner) = fixture();
        let sim = crate::sim_rng::test_context();
        let tcx = TickCtx::new(&sim, &assets);
        engine.apply_direct_move(tcx, owner, MapVec::new(1., 0.), false);
        engine.t_hourglass_phase_sequences(&assets);
        let replacement = engine.t_launch_element(
            &assets,
            crate::sequence::SequenceElement::new(1, crate::element::Command::Wait, Some(owner)),
        );
        engine.select_sequence_element(owner, Some((replacement, 0)));
        engine.control.frame_counter = 2;
        engine.expire_direct_movement(tcx);
        assert_eq!(
            engine.actor(owner).selected_sequence_element,
            Some(crate::sequence::SequenceElementRef::new(replacement, 0))
        );
        assert!(engine.actor(owner).direct_control.is_none());
    }
}
