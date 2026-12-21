use robin_engine::{element::Entity, engine::LevelAssets};

/// Sample a loaded cast actor as (GLB stem, action ID, pose, elapsed fraction).
pub(super) fn sample(e: &Entity, assets: &LevelAssets) -> (String, u32, usize, f32) {
    // The roster disambiguates duplicate profiles with #index, but they share
    // the CPF filename. Preserve its case, including Sherif versus sherif.
    let profiles = &assets.profile_manager;
    let bank = match e {
        Entity::Pc(pc) => profiles
            .get_character(pc.pc.profile_index)
            .map(|p| &p.filename),
        Entity::Soldier(soldier) => profiles
            .get_soldier(soldier.soldier.soldier_profile_index)
            .map(|p| &p.filename),
        Entity::Civilian(civilian) => profiles
            .get_civilian(civilian.civilian.civilian_profile_index)
            .map(|p| &p.filename),
        _ => panic!("only cast actors have a character animation bank"),
    }
    .expect("cast actor has no loaded profile");

    // The displayed row already incorporates animation replacements, facing
    // and alternate scripts. The order being processed can differ from it.
    let sprite = e.sprite();
    let row = &sprite.current_scripts()[usize::from(sprite.current_row)];
    let frame = usize::from(sprite.current_frame);
    let delay = row.delays[frame];
    // The timer wraps from MAX to zero on initialization. A pose is shown
    // for ticks 0 through delay inclusive. Special holds can outlast it.
    let elapsed = match sprite.frame_count {
        u16::MAX => 0,
        ticks => ticks.min(delay),
    };
    let fraction = f32::from(elapsed) / (f32::from(delay) + 1.0);
    (bank.clone(), u32::from(row.action_id), frame, fraction)
}
