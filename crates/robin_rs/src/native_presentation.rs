//! Presentation ownership for compiled, stationary native patch endpoints.
//!
//! The native FX entity remains authoritative for script actions, clocks,
//! sorting and hit tests. This capability removes only its renderer packets.
use robin_engine::element::EntityId;
use robin_engine::engine::Engine;
use robin_engine::order::OrderType;
use robin_engine::sprite::Sprite;
use std::collections::HashSet;

fn qualify_row(sprite: &Sprite, action: OrderType) -> Result<(), String> {
    let row = sprite
        .row_for_action(action)
        .ok_or_else(|| format!("native endpoint lacks action {action:?}"))?;
    let script = sprite
        .current_scripts_opt()
        .and_then(|rows| rows.get(usize::from(row)))
        .ok_or_else(|| format!("native endpoint lacks decoded row {row}"))?;
    // Restrict this delivery to stationary single-frame endpoints. Animated
    // transitions need a separate visual sample for every native clock frame.
    if script.num_frames() != 1
        || script.frame_ids.len() != 1
        || script.distances.as_slice() != [0]
        || script.offsets.len() != 1
        || script.offsets[0].x != 0.0
        || script.offsets[0].y != 0.0
        || script.average_speed != 0.0
        || script.sum_distance != 0
        || script.action_done != 0
    {
        return Err(format!(
            "native endpoint action {action:?} is not stationary"
        ));
    }
    Ok(())
}

/// Qualify the actual loaded source rows before publishing draw ownership.
/// This function borrows the engine immutably: no activation, animation flag,
/// script binding, mask or door state is modified to hide source artwork.
pub(crate) fn qualify_endpoint_owners(
    engine: &Engine,
    slots: &[usize],
) -> Result<HashSet<EntityId>, String> {
    let mut owners = HashSet::new();
    for &slot in slots {
        let patch = engine
            .patches()
            .get(slot)
            .ok_or_else(|| format!("native endpoint patch {slot} missing"))?;
        if patch.animation_flags.transition_valid || patch.integrate_in_background {
            return Err(format!(
                "native endpoint patch {slot} requires source-frame delivery"
            ));
        }
        let candidates: Vec<_> = engine
            .entities_with_ids_iter()
            .filter(|(_, entity)| {
                entity
                    .fx_data()
                    .and_then(|fx| fx.patch_index)
                    .map(usize::from)
                    == Some(slot)
            })
            .collect();
        let [(id, entity)] = candidates.as_slice() else {
            return Err(format!(
                "native endpoint patch {slot} must own exactly one FX entity"
            ));
        };
        let sprite = &entity.element_data().sprite;
        if patch.animation_flags.start_valid {
            qualify_row(sprite, OrderType::PATCH_INITIAL)?;
        }
        if patch.animation_flags.end_valid {
            qualify_row(sprite, OrderType::PATCH_FINAL)?;
        }
        if !owners.insert(*id) {
            return Err(format!(
                "native endpoint patch {slot} shares a render owner"
            ));
        }
    }
    Ok(owners)
}

#[cfg(test)]
mod tests {
    use super::*;
    use robin_engine::coordinates::SpriteFrameOffset;
    use robin_engine::sprite_script::SpriteScript;
    use std::sync::Arc;

    fn sprite(script: SpriteScript) -> Sprite {
        let mut conversion = vec![u16::MAX; OrderType::PATCH_INITIAL as usize + 1];
        conversion[OrderType::PATCH_INITIAL as usize] = 0;
        Sprite::new(Arc::new(vec![script]), Arc::new(conversion))
    }
    #[test]
    fn stationary_endpoint_retains_its_clock_and_rejects_motion_or_chained_actions() {
        let row = SpriteScript {
            action_id: OrderType::PATCH_INITIAL as u16,
            frame_ids: vec![123],
            delays: vec![7],
            distances: vec![0],
            offsets: vec![SpriteFrameOffset::ZERO],
            sound_ids: vec![9],
            ..Default::default()
        };
        let source = sprite(row.clone());
        let before = serde_json::to_vec(&source).unwrap();
        qualify_row(&source, OrderType::PATCH_INITIAL).unwrap();
        assert_eq!(serde_json::to_vec(&source).unwrap(), before);
        let mut moving = row.clone();
        moving.distances[0] = 1;
        assert!(qualify_row(&sprite(moving), OrderType::PATCH_INITIAL).is_err());
        let mut animated = row.clone();
        animated.frame_ids.push(124);
        animated.delays.push(7);
        assert!(qualify_row(&sprite(animated), OrderType::PATCH_INITIAL).is_err());
        let mut chained = row;
        chained.action_done = OrderType::PATCH_FINAL as u16;
        assert!(qualify_row(&sprite(chained), OrderType::PATCH_INITIAL).is_err());
        assert!(qualify_row(&source, OrderType::PATCH_FINAL).is_err());
    }
}
