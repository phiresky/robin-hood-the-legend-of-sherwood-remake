//! Camera-facing pickup and overhead sprites for both native views.

use crate::game_render::{FramePresentationInputs, current_render_frame, zoomed_sprite_rect};
use crate::gfx_types::{BlendMode, Rect};
use crate::host::HostDraw;
use crate::renderer::Renderer;
use crate::titbit_renderer::{TitbitRenderer, titbit_visible};
use robin_engine::ai::{AiState, EmoticonType};
use robin_engine::coordinates::ScreenPoint;
use robin_engine::element::{DetectableType, Entity, Posture};
use robin_engine::engine::{LevelAssets, PresentationView};
use robin_engine::titbit::{ElementHandle, SpriteRow, TIME_BLINK_OFF_RAW, TitbitKind};

/// Native views show full actors even while their map sprite is a blip.
/// In that case the manager omits the emoticon, but the live AI still owns
/// its type, suspicion level and expiry. Never infer an icon from alert colour.
fn live_emoticon(actor: &Entity, tick: u32) -> Option<(SpriteRow, u16)> {
    let npc = actor.npc_data()?;
    if actor.is_dead() || actor.is_unconscious() || actor.posture() == Posture::Tied {
        return None;
    }
    let ai = npc.ai_brain.base()?;
    let stored = if ai.emoticon_has_expiration_date && tick >= ai.emoticon_expiration_date {
        EmoticonType::None
    } else {
        ai.current_emoticon_type
    };
    if stored == EmoticonType::None
        && i32::from(ai.blood_alcohol)
            > robin_engine::parameters_ai::AI_DRUNKEN_TITBIT_ALCOHOL_LIMIT
    {
        return Some((SpriteRow::EmoticonDrunken, 0));
    }
    let suspect = npc.maximal_detection_suspect.max(ai.sorrow_level).min(1000);
    let worst = npc.worst_detected_type as u8;
    let detection_first = stored == EmoticonType::None
        || match npc.ai_state() {
            AiState::Sleeping | AiState::Default => true,
            AiState::Wondering => worst >= DetectableType::Object as u8,
            AiState::Seeking | AiState::Menacing | AiState::Fleeing => {
                worst >= DetectableType::Body as u8
            }
            AiState::Attacking => false,
        };
    if suspect > 0 && detection_first {
        let size = ((f32::from(suspect) * 0.016) as u16).min(15);
        return Some((SpriteRow::EmoticonGrowingQMark, size));
    }
    let row = match stored {
        EmoticonType::None => return None,
        EmoticonType::GrowingQuestionMark => SpriteRow::EmoticonGrowingQMark,
        EmoticonType::QuestionMark => SpriteRow::EmoticonQMark,
        EmoticonType::XMark => SpriteRow::EmoticonXMark,
        EmoticonType::Zzz => SpriteRow::EmoticonZzz,
        EmoticonType::Thunderstorm => SpriteRow::EmoticonThunderstorm,
        EmoticonType::Cloud => SpriteRow::EmoticonCloud,
        EmoticonType::Drunken => SpriteRow::EmoticonDrunken,
        EmoticonType::Sun => SpriteRow::EmoticonSun,
    };
    Some((row, 0))
}

fn ground_item(entity: &Entity) -> bool {
    match entity {
        // Includes loose accessories such as dropped ale.
        Entity::Bonus(item) => !item.object.taken,
        Entity::Scroll(scroll) => !scroll.object.taken,
        Entity::Projectile(item) => !item.projectile.flying && !item.object.taken,
        Entity::Net(net) => !net.projectile.flying && !net.object.taken,
        _ => false,
    }
}

fn destination(anchor: ScreenPoint, scale: f32, offset: (f32, f32), size: (u16, u16)) -> Rect {
    zoomed_sprite_rect(
        (anchor.x + offset.0 * scale).round() as i32,
        (anchor.y + offset.1 * scale).round() as i32,
        size.0,
        size.1,
        scale,
    )
}

pub(super) fn draw(
    engine: &PresentationView<'_>,
    host: &HostDraw<'_>,
    assets: &LevelAssets,
    presentation: &FramePresentationInputs,
    renderer: &mut Renderer,
    titbits: &TitbitRenderer,
    opacity: f32,
) {
    if opacity <= 0. {
        return;
    }
    let screen = Rect::new(
        0,
        0,
        renderer.screen_width().into(),
        renderer.screen_height().into(),
    );
    let frames = host.frontend.resources.frame_holder();
    let shadow_color = presentation.shadow_color;
    let mut drops = Vec::new();
    // The display list already excludes invisible and collected scrolls.
    for &id in &presentation.draw_order_ids {
        let Some(entity) = engine.get_entity(id) else {
            continue;
        };
        if !ground_item(entity)
            || !entity.is_active()
            || entity.element_data().hidden_in_building
            || !engine.fog_entity_visible(id)
            || host.frontend.resources.native_endpoint_owners.contains(&id)
        {
            continue;
        }
        let point = entity.element_data().position();
        let Some((anchor, scale)) = renderer.third_person.project(point) else {
            continue;
        };
        let sprite = entity.sprite();
        let Some((script, frame, bank)) = current_render_frame(sprite) else {
            continue;
        };
        let offset = script.offsets[usize::from(frame)];
        let dst = destination(
            anchor,
            scale.min(3.),
            (offset.x - sprite.center.x, offset.y - sprite.center.y),
            (frames.sprite_width(bank), frames.sprite_height(bank)),
        );
        // Test just above the floor, keeping the authored pivot on the ground.
        let mut sample = point;
        sample.z += 4.;
        if screen.intersection(dst).is_none() || !renderer.third_person.visible(sample) {
            continue;
        }
        let variant = engine.resolve_render_variant_for_ambiance(
            entity,
            presentation.graphic_config.apply_fog_to_all_sprites,
            presentation.ambiance,
        );
        let shadow = if sprite.use_alternate_profile {
            frames.global_blip_shadow()
        } else {
            frames.global_shadow()
        };
        drops.push((scale, bank, variant, shadow, dst));
    }
    // Scale increases towards the eye. Stable ties retain isometric draw order.
    drops.sort_by(|a, b| a.0.total_cmp(&b.0));
    for (_, bank, variant, shadow, dst) in drops {
        if renderer
            .ensure_sprite_cached(frames, bank, variant, shadow_color, shadow)
            .is_none()
        {
            continue;
        }
        renderer.render_cached_sprite_alpha(
            bank,
            variant,
            shadow_color,
            shadow,
            dst,
            (opacity * 255.).round() as u8,
        );
    }

    let mut draw_icon = |actor: &Entity, kind, row, phase, frame| {
        let Some(point) = actor.compute_stars_point() else {
            return;
        };
        let Some((mut anchor, scale)) = renderer.third_person.project(point) else {
            return;
        };
        let Some((view, local)) = titbits.billboard_frame(kind, row, phase, frame) else {
            return;
        };
        // Bound icon magnification near the camera while keeping the icon
        // clear of the head as the projected eye-to-crown distance grows.
        let zoom = scale.clamp(0.75, 2.);
        anchor.y -= (scale - zoom).max(0.) * 10.;
        let dst = destination(
            anchor,
            zoom,
            (local.x as f32, local.y as f32),
            (local.w as u16, local.h as u16),
        );
        if screen.intersection(dst).is_some() && renderer.third_person.visible(point) {
            renderer.enqueue_external_texture(
                view,
                dst,
                [0., 0., 1., 1.],
                [1., 1., 1., opacity],
                BlendMode::Blend,
            );
        }
    };

    let manager = engine.titbit_manager();
    let blink_off = manager.blink_counter() < TIME_BLINK_OFF_RAW;
    for icon in manager.titbits() {
        if !matches!(
            icon.kind,
            TitbitKind::Emoticon
                | TitbitKind::UnconsciousStar
                | TitbitKind::WeakStunned
                | TitbitKind::Speak
                | TitbitKind::AppleSmell
        ) {
            continue;
        }
        let Some(actor) = icon
            .element_supplier
            .and_then(|supplier| engine.entity_id_for_index(supplier.0))
            .and_then(|id| engine.get_entity(id))
        else {
            continue;
        };
        if actor.is_npc()
            && actor.is_active()
            && !actor.element_data().hidden_in_building
            && !actor.element_data().blipped
            && titbit_visible(host, engine, assets, icon, blink_off)
        {
            draw_icon(
                actor,
                icon.kind,
                icon.sprite_row,
                icon.phase,
                icon.sprite_frame,
            );
        }
    }

    let tick = engine.frame_counter();
    for &id in &presentation.draw_order_ids {
        let Some(actor) = engine.get_entity(id) else {
            continue;
        };
        if !actor.is_npc() || !actor.is_active() || actor.element_data().hidden_in_building {
            continue;
        }
        let Some((row, phase)) = live_emoticon(actor, tick) else {
            continue;
        };
        if (!actor.element_data().blipped
            && manager.titbit_exists(TitbitKind::Emoticon, ElementHandle(id.index())))
            || !engine.fog_entity_visible(id)
            || actor.element_data().sector().is_some_and(|sector| {
                engine
                    .fast_grid()
                    .sector_type_for_handle(sector)
                    .is_building()
            })
        {
            continue;
        }
        // A missing map animation has no private cursor. Use simulation
        // ticks so pausing and replaying preserve the two-tick cadence.
        let count = if matches!(row, SpriteRow::EmoticonGrowingQMark) {
            8
        } else {
            manager.num_frames_for_row(row as u16)
        };
        let frame = ((tick / 2) % u32::from(count)) as u16;
        draw_icon(actor, TitbitKind::Emoticon, row as u16, phase, frame);
    }
}
