//! F7 teleport cheat — dispatch a teleport movement element for every
//! selected PC.
//!
//! Triggered by the `MSG_TELEPORT` input event.  The first selected PC
//! is teleported to the mouse map point; every subsequent PC keeps its
//! offset relative to the first.
//!
//! When there is no selection and the free-shadow-polygon dev cheat is
//! active, the teleport instead repositions the free-floating shadow-
//! polygon viewer.  That branch writes to non-deterministic dev state
//! (`DevState::cheat_free_shadow_polygon_pos`) so it is handled host-
//! side in `game_session.rs` rather than going through the
//! PlayerCommand / replay pipeline.

use super::EngineInner;
use crate::coordinates::MapPoint;
use crate::element::{Command, EntityId};
use crate::engine::TickCtx;
use crate::order::OrderType;
use crate::sequence::{MoveFlags, SequenceElement, SequenceElementData};

impl EngineInner {
    /// Teleport every selected PC.  The first selected PC lands on
    /// `dest`; subsequent PCs keep their offset from the first (the
    /// displacement is `dest - first_pc.position`).
    ///
    /// Each teleport is dispatched as a one-element sequence carrying
    /// a [`Command::Teleport`] movement element — the actual position
    /// snap + star-burst effects are handled by the existing
    /// `Command::Teleport` branch in `engine::tick`.
    pub(crate) fn manage_input_process_teleport(
        &mut self,
        tcx: TickCtx<'_>,
        dest: MapPoint,
        layer: u16,
        sector: Option<crate::position_interface::SectorHandle>,
    ) {
        let selected = self.players.seats[0].selection.clone();
        if selected.is_empty() {
            return;
        }

        // Snapshot the first PC's current position to compute the
        // displacement that the rest of the group preserves.
        let first_pos = match self
            .get_entity(selected[0])
            .map(|e| e.element_data().position_map())
        {
            Some(p) => p,
            None => return,
        };

        for (idx, pc_id) in selected.iter().enumerate() {
            let pc_dest = if idx == 0 {
                dest
            } else {
                let pos = match self
                    .get_entity(*pc_id)
                    .map(|e| e.element_data().position_map())
                {
                    Some(p) => p,
                    None => continue,
                };
                MapPoint {
                    x: pos.x + (dest.x - first_pos.x),
                    y: pos.y + (dest.y - first_pos.y),
                }
            };

            let mut elem = SequenceElement::new_movement(
                1,
                Command::Teleport,
                Some(*pc_id),
                OrderType::RunningUpright,
            );
            elem.data = SequenceElementData::Movement {
                destination: crate::coordinates::MapPoint {
                    x: pc_dest.x,
                    y: pc_dest.y,
                },
                layer,
                sector,
                gate_id: None,
                line_id: None,
                element: None,
                flags: MoveFlags::empty(),
                tolerance: 0.0,
                direction: 0,
                action: OrderType::RunningUpright,
                speed_factor: 1.0,
                linked_seek: None,
                post_seek_sequence: None,
            };
            self.launch_element(tcx, elem);
        }
    }

    /// Apply a pre-rolled Sherwood placement jitter and facing.
    ///
    /// The position jitter is only committed when the candidate bbox is
    /// collision-free (`is_position_authorized`) AND a straight-line
    /// path from the current position to the candidate is clear
    /// (`is_reachable_thin`).  The facing is ALWAYS reseeded — including
    /// when the position commit is rejected.
    ///
    /// Wired in at `engine::level_loading::spawn_sherwood_pcs` — every
    /// returning PC with a Sherwood beam-me index gets a randomised
    /// position around the spawn anchor.
    pub(super) fn apply_randomized_position(&mut self, eid: EntityId, roll: SherwoodPlacementRoll) {
        let (current_pos, layer, move_box) = {
            let Some(e) = self.get_entity(eid) else {
                tracing::warn!(?eid, "randomize_position: missing entity");
                return;
            };
            let ed = e.element_data();
            let pos = ed.position_map();
            let layer = ed.layer();
            let move_box = *ed.sprite.position_iface.get_move_box();
            (pos, layer, move_box)
        };

        let new_pos = crate::coordinates::MapPoint {
            x: current_pos.x + roll.dx,
            y: current_pos.y + roll.dy,
        };
        let bbox_at_new = move_box.translated(new_pos);

        let authorized = self
            .world
            .fast_grid
            .is_position_authorized(&bbox_at_new, layer)
            && self
                .world
                .fast_grid
                .is_reachable_thin(current_pos, new_pos, layer);

        let Some(entity) = self.get_entity_mut(eid) else {
            return;
        };
        if authorized {
            entity.element_data_mut().sprite.position_iface.new_move();
            entity.element_data_mut().set_position_map(new_pos);
        }
        entity
            .element_data_mut()
            .set_direction_instantly(roll.direction);
    }
}

#[derive(Debug, Clone, Copy)]
pub(super) struct SherwoodPlacementRoll {
    dx: f32,
    dy: f32,
    direction: i16,
}

#[test]
fn repeated_teleport_keeps_exact_destination_sector() {
    use crate::coordinates::MoveBox;
    use crate::element::Posture;
    use crate::engine::test_support::{actors::TestActor, pair_fixture::PairFixture};
    use crate::position_interface::SectorHandle;

    let mut scene = PairFixture::new(
        TestActor::pc(Posture::Upright).build(),
        TestActor::soldier(Posture::Upright).build(),
    )
    .move_box(MoveBox::from_coords(-6.0, -4.0, 6.0, 4.0))
    .build();
    scene
        .engine
        .world
        .fast_grid_mut()
        .or_sector_type_overlay(scene.sector_index.get(), crate::sector::SectorType::MOUSE);
    scene.engine.players.seats[0].selection.push(scene.first);
    let sim = crate::sim_rng::test_context();
    for dest in [MapPoint::new(1506.0, 1680.0), MapPoint::new(1510.0, 1680.0)] {
        scene.engine.manage_input_process_teleport(
            TickCtx::new(&sim, &scene.assets),
            dest,
            0,
            SectorHandle::new(scene.sector.get()),
        );
        let actor = scene.engine.get_entity(scene.first).unwrap().element_data();
        assert_eq!(actor.position_map(), dest);
        assert_eq!(
            actor.sector().unwrap().arena_index(),
            Some(scene.sector_index)
        );
    }
}

/// Draw the returning-PC placement before the beam-me shuffle, matching
/// The original game's mission-character creation order.
pub(super) fn roll_sherwood_placement(
    sim: &crate::sim_rng::SimulationContext,
) -> SherwoodPlacementRoll {
    const RANDOM_SHERWOOD_POSITION: f32 = 5.0;
    let axis = || {
        (crate::sim_rng::c_rand_unit_inclusive(
            sim,
            crate::sim_rng::RngSite::SherwoodReturningPcPlacement,
        ) * 2.0
            - 1.0)
            * RANDOM_SHERWOOD_POSITION
    };
    SherwoodPlacementRoll {
        dx: axis(),
        dy: axis(),
        direction: crate::sim_rng::u32(
            sim,
            crate::sim_rng::RngSite::SherwoodReturningPcPlacement,
            0..16,
        ) as i16,
    }
}
