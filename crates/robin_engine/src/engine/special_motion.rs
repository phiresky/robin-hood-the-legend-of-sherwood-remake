//! Shared finalization for original-game special motion.
//!
//! Special transitions such as jumps, wall/ladder door passes, falls, and
//! scripted teleports all converge in the original engine through the same
//! sprite position path: set the final position, recompute map/3D coordinates,
//! refresh obstacle/material, then leave display ordering to the normal draw
//! pass. Keeping that ordering in one Rust helper avoids each subsystem
//! inventing a slightly different landing/update sequence.

use super::{EngineInner, LevelAssets};
use crate::coordinates::{MapPoint, WorldPoint3D};
use crate::element::EntityId;

#[derive(Debug, Clone, Copy)]
pub(super) enum SpecialMovePosition {
    Map(MapPoint),
    World(WorldPoint3D),
}

impl SpecialMovePosition {
    fn map_point(self) -> MapPoint {
        match self {
            Self::Map(point) => point,
            Self::World(point) => point.to_map(),
        }
    }
}

#[derive(Debug, Clone, Copy, serde::Serialize, serde::Deserialize)]
enum LandingSector {
    Number(u16),
    Exact(crate::position_interface::SectorHandle),
}

/// Independent destination-topology and projection-plane choices. Keeping
/// these named avoids swapping optional sector/probe flags at call boundaries.
#[derive(Debug, Default, Clone, Copy, serde::Serialize, serde::Deserialize)]
struct SpecialMoveFinalize {
    layer: Option<u16>,
    sector: Option<LandingSector>,
    projection_topology: Option<(u16, u16)>,
    obstacle_probe: Option<MapPoint>,
    clear_projection_when_missing: bool,
}

impl EngineInner {
    /// Finalize a nonstandard movement step through the same position stack.
    ///
    /// `obstacle_probe` is intentionally independent from the final actor
    /// map point. Original-game jump landing, for example, asks the destination line's
    /// sector for the projection area at the line midpoint rather than at
    /// the exact landing point.
    pub(super) fn finalize_special_move_position(
        &mut self,
        assets: &LevelAssets,
        entity_id: EntityId,
        position: SpecialMovePosition,
        layer: Option<u16>,
        sector: Option<crate::position_interface::SectorHandle>,
        obstacle_probe: Option<MapPoint>,
        context: &'static str,
    ) {
        self.finalize_special_move_position_inner(
            assets,
            entity_id,
            position,
            SpecialMoveFinalize {
                layer,
                sector: sector.map(LandingSector::Exact),
                obstacle_probe,
                ..Default::default()
            },
            context,
        );
    }

    /// Jump landings always install the destination sector's projection
    /// area. Original's synthetic ground projection is represented by no
    /// Rust obstacle, so a missing authored obstacle must clear the previous
    /// plane rather than preserve it.
    pub(super) fn finalize_special_move_position_with_ground(
        &mut self,
        assets: &LevelAssets,
        entity_id: EntityId,
        position: SpecialMovePosition,
        layer: Option<u16>,
        sector: Option<u16>,
        obstacle_probe: MapPoint,
        context: &'static str,
    ) {
        self.finalize_special_move_position_inner(
            assets,
            entity_id,
            position,
            SpecialMoveFinalize {
                layer,
                sector: sector.map(LandingSector::Number),
                obstacle_probe: Some(obstacle_probe),
                clear_projection_when_missing: true,
                ..Default::default()
            },
            context,
        );
    }

    /// Finalize position and projection-plane state without entering the
    /// projection sector's topology. Door transition action points can select
    /// the far-side obstacle before the later explicit `PassingDoor` order
    /// changes layer/sector.
    pub(super) fn finalize_special_move_position_using_projection_sector(
        &mut self,
        assets: &LevelAssets,
        entity_id: EntityId,
        position: SpecialMovePosition,
        projection_layer: u16,
        projection_sector: u16,
        obstacle_probe: MapPoint,
        context: &'static str,
    ) {
        self.finalize_special_move_position_inner(
            assets,
            entity_id,
            position,
            SpecialMoveFinalize {
                projection_topology: Some((projection_layer, projection_sector)),
                obstacle_probe: Some(obstacle_probe),
                ..Default::default()
            },
            context,
        );
    }

    fn finalize_special_move_position_inner(
        &mut self,
        assets: &LevelAssets,
        entity_id: EntityId,
        position: SpecialMovePosition,
        request: SpecialMoveFinalize,
        context: &'static str,
    ) {
        let SpecialMoveFinalize {
            layer,
            sector,
            projection_topology,
            obstacle_probe,
            clear_projection_when_missing,
        } = request;
        let Some((target_layer, current_sector)) = self.get_entity(entity_id).map(|entity| {
            (
                layer.unwrap_or_else(|| entity.element_data().layer()),
                entity.element_data().sector(),
            )
        }) else {
            tracing::warn!(
                ?entity_id,
                context,
                "special motion finalization missing entity"
            );
            return;
        };
        let exact_sector = |number: u16| {
            current_sector
                .filter(|handle| handle.get() == number && handle.arena_index().is_some())
                .or_else(|| {
                    let number = crate::sector::SectorNumber::new(number as i16);
                    self.world
                        .fast_grid
                        .level
                        .sector_number_map
                        .get(&number)
                        .copied()
                        .and_then(|index| {
                            let index = crate::fast_find_grid::SectorIndex::new(
                                u32::try_from(index).expect("sector arena index exceeds u32"),
                            )
                            .expect("sector arena index collides with the null encoding");
                            crate::position_interface::SectorHandle::new(number.get() as u16)
                                .map(|handle| handle.with_arena_index(index))
                        })
                })
                .unwrap_or_else(|| panic!("{context}: sector {number} has no exact arena identity"))
        };
        let target_sector = match sector {
            Some(LandingSector::Exact(handle)) => Some(handle),
            Some(LandingSector::Number(number)) => Some(exact_sector(number)),
            None => current_sector,
        };
        let (projection_layer, projection_sector) = match projection_topology {
            Some((layer, sector)) => (layer, Some(exact_sector(sector))),
            None => (target_layer, target_sector),
        };

        let obstacle = obstacle_probe.map(|probe| {
            let resolved = if let Some(sector) = projection_sector {
                self.get_projection_area_index(assets, sector, projection_layer, probe)
            } else {
                self.find_plane_obstacle_at(assets, projection_layer, probe)
            };
            if resolved.is_none() {
                tracing::warn!(
                    ?entity_id,
                    context,
                    layer = projection_layer,
                    ?projection_sector,
                    probe_x = probe.x,
                    probe_y = probe.y,
                    "special motion finalization found no projection-area obstacle"
                );
            }
            resolved
        });

        if let Some(entity) = self.get_entity_mut(entity_id) {
            let elem = entity.element_data_mut();
            if let Some(layer) = layer {
                elem.set_layer(layer);
            }
            if sector.is_some() {
                elem.set_sector(target_sector);
            }
            match position {
                SpecialMovePosition::Map(point) => elem.set_position_map(point),
                SpecialMovePosition::World(point) => elem.set_position(point),
            }
            elem.update_grid_cell();
        }

        // Map assignment plus full position recomputation in Original recomputes 3D
        // from the sprite's currently installed plane. A probe that falls
        // just outside the projection polygon (door midpoints commonly sit
        // on that boundary) therefore does not clear the old obstacle/plane.
        // Only replace projection state when this operation resolves a real
        // successor obstacle.
        if let Some(resolved) = obstacle
            && (resolved.is_some() || clear_projection_when_missing)
        {
            self.set_obstacle_and_material(assets, entity_id, resolved);
            if let Some(entity) = self.get_entity_mut(entity_id) {
                let point = position.map_point();
                entity.element_data_mut().set_position_map(point);
                entity.element_data_mut().update_grid_cell();
            }
        }

        tracing::trace!(
            ?entity_id,
            context,
            map = ?self.get_entity(entity_id).map(|e| e.element_data().position_map()),
            elevation = ?self.get_entity(entity_id).map(|e| e.element_data().position().z),
            plane = ?self.get_entity(entity_id).and_then(|e| e.position_iface().get_plane().copied()),
            "special motion finalization applied"
        );

        self.update_opponents_jump_lines(assets, entity_id);
    }
}
