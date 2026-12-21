//! Camera-facing pickup and overhead sprites for both native views.

use crate::game_render::{FramePresentationInputs, current_render_frame, zoomed_sprite_rect};
use crate::gfx_types::{BlendMode, Rect};
use crate::host::HostDraw;
use crate::renderer::Renderer;
use crate::titbit_renderer::{TitbitRenderer, titbit_visible};
use robin_engine::coordinates::ScreenPoint;
use robin_engine::element::Entity;
use robin_engine::engine::{LevelAssets, PresentationView};
use robin_engine::titbit::{TIME_BLINK_OFF_RAW, TitbitKind};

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
        if !actor.is_npc()
            || !actor.is_active()
            || actor.element_data().hidden_in_building
            || actor.element_data().blipped
            || !titbit_visible(host, engine, assets, icon, blink_off)
        {
            continue;
        }
        let Some((mut anchor, scale)) = renderer.third_person.project(icon.position) else {
            continue;
        };
        let Some((view, local)) = titbits.billboard_frame(icon) else {
            continue;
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
        if screen.intersection(dst).is_some() && renderer.third_person.visible(icon.position) {
            renderer.enqueue_external_texture(
                view,
                dst,
                [0., 0., 1., 1.],
                [1., 1., 1., opacity],
                BlendMode::Blend,
            );
        }
    }
}
