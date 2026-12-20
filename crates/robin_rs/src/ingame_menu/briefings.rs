//! Short briefings list rendering.
//!
//! Shows primary and secondary mission objectives on the left half of
//! the pause menu. The data model already lives in
//! [`robin_engine::short_briefings`]; this file owns the visual layout.

use crate::renderer::Renderer;
use robin_engine::short_briefings::{ShortBriefing, ShortBriefings};

use super::layout::{
    MenuRect, MenuTransform, TextAlign, VAlign, draw_background, measure_text_height_in_box_font,
    render_clipped_text_in_box_font,
};
use super::resources::IngameMenuResources;

/// Vertical gap between successive briefing entries.
const SPACING: i32 = 3;
/// Left indent reserved for the completion check-mark.
const MARGIN: i32 = 15;

/// Render the short briefings list inside a virtual bounding box.
///
/// Draws each briefing with the active or inactive font depending on
/// its `done` flag, inserting a separator between primary and secondary
/// sections when both are present.
///
/// Briefing text is resolved from the level's short-briefing text-table id via
/// the supplied lookup. An absent entry displays an error in its usual slot
/// so the rest of the pause menu remains accessible.
pub fn draw_short_briefings(
    renderer: &mut Renderer,
    resources: &IngameMenuResources,
    transform: MenuTransform,
    rect: &MenuRect,
    briefings: &ShortBriefings,
    lookup: &dyn Fn(u32) -> Option<String>,
) {
    let mut cursor_y = rect.y;
    let primary = briefings.entries(true);
    let secondary = briefings.entries(false);

    if !primary.is_empty() {
        cursor_y = draw_section(
            renderer, resources, transform, rect, cursor_y, primary, lookup,
        );
    }

    // Separator between primary and secondary (`RHID_SEPARATOR`).
    // The separator bitmap is a required asset; if it's missing we log
    // a warning and skip the advance entirely rather than emit a
    // half-positioned 10 px stub.
    if !primary.is_empty() && !secondary.is_empty() {
        if let Some(sep) = resources.separator {
            let sep_w = sep.width.min(rect.w);
            let sep_h = sep.height;
            let sep_x = rect.x + (rect.w - sep_w) / 2;
            cursor_y += 10;
            draw_background(renderer, transform, &sep, sep_x, cursor_y, sep_w, sep_h);
            cursor_y += sep_h + 10;
        } else {
            tracing::warn!("short briefings: separator asset (RHID_SEPARATOR) missing; skipping");
        }
    }

    if !secondary.is_empty() {
        draw_section(
            renderer, resources, transform, rect, cursor_y, secondary, lookup,
        );
    }
}

fn short_briefing_text(id: u32, lookup: &dyn Fn(u32) -> Option<String>) -> String {
    lookup(id).unwrap_or_else(|| {
        // This lookup runs on every frame while the pause menu is open.
        static WARN_MISSING_TEXT: std::sync::Once = std::sync::Once::new();
        WARN_MISSING_TEXT.call_once(|| {
            tracing::warn!(id, "Missing localized short briefing text. Check Data/Text/Level.res and mission overrides.");
        });
        "Invalid short briefing ID...".to_owned()
    })
}

/// Render a single primary/secondary briefing section and return the new
/// cursor Y after the last entry.
fn draw_section(
    renderer: &mut Renderer,
    resources: &IngameMenuResources,
    transform: MenuTransform,
    rect: &MenuRect,
    start_y: i32,
    entries: &[ShortBriefing],
    lookup: &dyn Fn(u32) -> Option<String>,
) -> i32 {
    let mut y = start_y;
    for &ShortBriefing { id, done } in entries {
        let text = short_briefing_text(id, lookup);

        let font = if done {
            resources.inactive_briefing_font_any()
        } else {
            resources.active_briefing_font_any()
        };
        let Some(font) = font else { continue };

        // Check mark is drawn in the left margin for completed entries.
        if done && let Some(check) = resources.check_mark {
            let cx = rect.x;
            let cy = y;
            draw_background(
                renderer,
                transform,
                &check,
                cx,
                cy,
                check.width,
                check.height,
            );
        }

        // Body text is indented to make room for the checkmark.
        let text_x = rect.x + MARGIN;
        let text_w = (rect.w - MARGIN).max(0);
        // Keep rendering even when entries fall outside `position` and
        // let the widget renderer clip; pass the full remaining_h
        // budget but don't break the loop early.
        let remaining_h = (rect.h - (y - rect.y)).max(font.height() as i32);
        // Measurement shares the renderer's inset, narrow-wrap fallback,
        // and remaining-height budget, so the next entry starts after
        // every line actually drawn.
        let needed_h = measure_text_height_in_box_font(font, &text, text_w, remaining_h)
            .max(font.height() as i32);
        render_clipped_text_in_box_font(
            renderer,
            font,
            transform,
            &text,
            MenuRect {
                x: text_x,
                y,
                w: text_w,
                h: remaining_h,
            },
            TextAlign::Justified,
            VAlign::Top,
        );
        y += needed_h + SPACING;
    }
    y
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn missing_short_briefing_shows_error_and_preserves_sparse_custom_entries() {
        let lookup = |id| match id {
            1 => Some(String::new()),
            2 => Some("Find the gate".to_owned()),
            _ => None,
        };
        assert_eq!(
            short_briefing_text(0, &lookup),
            "Invalid short briefing ID..."
        );
        assert_eq!(short_briefing_text(1, &lookup), "");
        assert_eq!(short_briefing_text(2, &lookup), "Find the gate");
    }
}
