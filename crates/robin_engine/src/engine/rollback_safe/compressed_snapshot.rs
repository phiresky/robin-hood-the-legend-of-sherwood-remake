//! Compressed rollback checkpoints contain only engine state.
use super::{Engine, LevelAssets};
use crate::engine::PersistedEngineState;
use crate::snapshot_storage::CompressedSnapshotBytes;
use serde::{Deserialize, Serialize};

#[derive(Clone, Serialize, Deserialize)]
pub struct CompressedEngineSnapshot {
    state: CompressedSnapshotBytes,
}

impl CompressedEngineSnapshot {
    pub fn capture(engine: &Engine) -> Result<Self, String> {
        assert!(
            engine.inner.ai.think_call_stack.is_empty(),
            "checkpoint captured during AI execution"
        );
        engine.inner.scripts.spellforge.validate_snapshot()?;
        Ok(Self {
            state: CompressedSnapshotBytes::encode(&engine.inner)?,
        })
    }

    pub fn restore(&self, assets: &LevelAssets) -> Result<Engine, String> {
        // This type has the same native field order as EngineInner. No persisted
        // projection runs here: all encoded queues retain rollback semantics.
        let state: PersistedEngineState = self.state.decode()?;
        let engine =
            Engine::adopt_authoritative_snapshot(Engine::from_persisted_state(state), assets)
                .map_err(|error| error.to_string())?;
        Ok(engine)
    }

    pub fn stored_bytes(&self) -> usize {
        self.state.stored_bytes()
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    use crate::campaign::{CampaignValue, CampaignValues};
    use crate::coordinates::{GroundBBox, MapBBox, MoveBox, ScreenBBox};
    use crate::geo2d::BBox2D;
    use crate::spellforge::{
        SpellforgeEventRecord, SpellforgeInvocation, SpellforgeJournal, SpellforgeTarget,
    };
    use enum_map::EnumMap;
    use geo::{Coord, Rect};
    use robin_util::state_hash::StateHash;
    use std::collections::VecDeque;

    /// The rollback and native snapshot codecs must decode to state with the
    /// same hash as the live value; anything else turns every late-input
    /// rollback into a fresh divergence.
    fn assert_round_trip_preserves_state_hash<T>(value: &T, label: &str)
    where
        T: bitcode::Encode + bitcode::DecodeOwned + StateHash,
    {
        let encoded = bitcode::encode(value);
        let decoded: T = bitcode::decode(&encoded).expect("native bitcode round trip");
        assert_eq!(
            robin_util::state_hash::compute(&decoded),
            robin_util::state_hash::compute(value),
            "{label} changed state hash across a native bitcode round trip"
        );
    }

    #[test]
    fn candidate_rollback_types_round_trip_without_losing_state() {
        let mut values = EnumMap::<CampaignValue, i32>::default();
        values[CampaignValue::Amulets] = 1234;
        values[CampaignValue::Ransom] = -56;
        values[CampaignValue::Score] = i32::MAX;
        values[CampaignValue::Custom20] = 7;
        assert_round_trip_preserves_state_hash(&CampaignValues::from(values), "CampaignValues");

        let event = || SpellforgeEventRecord {
            invocation: SpellforgeInvocation {
                target: SpellforgeTarget::Global,
                event: "Timer".to_owned(),
                args: vec![1, -2, 3],
                script_this: 0,
                current_scroll: 0,
            },
            native_calls: Vec::new(),
            result: 0,
        };
        let mut journal = SpellforgeJournal::default();
        journal.append(event()).unwrap();
        journal.append(event()).unwrap();
        assert_round_trip_preserves_state_hash(&journal, "SpellforgeJournal");

        let rects = [
            Rect::new(Coord { x: 1.5, y: -2.5 }, Coord { x: 7.0, y: 3.25 }),
            Rect::new(Coord { x: -10.0, y: 0.0 }, Coord { x: 0.0, y: 10.0 }),
            // Degenerate signed-zero corner: Rect::new reorders equal
            // coordinates, and the state hash must still be unchanged.
            Rect::new(Coord { x: -0.0, y: -0.0 }, Coord { x: 0.0, y: 0.0 }),
        ];
        for rect in rects {
            assert_round_trip_preserves_state_hash(&BBox2D(Some(rect)), "BBox2D");
            assert_round_trip_preserves_state_hash(&ScreenBBox(Some(rect)), "ScreenBBox");
            assert_round_trip_preserves_state_hash(&MapBBox(Some(rect)), "MapBBox");
            assert_round_trip_preserves_state_hash(&GroundBBox(Some(rect)), "GroundBBox");
            assert_round_trip_preserves_state_hash(&MoveBox(Some(rect)), "MoveBox");
        }
    }

    #[test]
    fn native_snapshot_codec_round_trip_preserves_state_hash() {
        let mut assets = LevelAssets::default();
        let mut engine =
            Engine::new_for_test(640.0, 480.0, Default::default(), &mut assets).unwrap();
        engine.inner.mission_domain.campaign.values[CampaignValue::Amulets] = 4321;
        let bytes = crate::engine::snapshot::encode_native_engine_inner(&engine.inner);
        let decoded = crate::engine::snapshot::decode_native_engine_inner(&bytes).unwrap();
        assert_eq!(
            crate::replay::state_hash(&decoded),
            crate::replay::state_hash(&engine.inner),
            "native snapshot codec round trip changed the engine state hash"
        );
    }

    #[test]
    fn compressed_checkpoint_round_trip_preserves_state_hash() {
        let mut assets = LevelAssets::default();
        let mut engine =
            Engine::new_for_test(640.0, 480.0, Default::default(), &mut assets).unwrap();
        engine.inner.mission_domain.campaign.values[CampaignValue::Amulets] = 4321;
        let compressed = CompressedEngineSnapshot::capture(&engine).unwrap();
        let restored = compressed.restore(&assets).unwrap();
        assert_eq!(
            crate::replay::state_hash(&restored),
            crate::replay::state_hash(&engine),
            "compressed checkpoint round trip changed the engine state hash"
        );
    }

    #[test]
    fn compressed_rollback_preserves_runtime_state_and_continuation() {
        let mut assets = LevelAssets::default();
        let mut engine =
            Engine::new_for_test(640.0, 480.0, Default::default(), &mut assets).unwrap();
        engine
            .inner
            .ai
            .global
            .primary_target_multiplicity_scratch
            .insert(17, 3);
        engine
            .inner
            .ai
            .global
            .primary_target_multiplicity_initialized = true;
        engine
            .inner
            .control
            .original_impossible_action_done_deadlines
            .insert((1, 2), VecDeque::from([42]));
        engine
            .inner
            .feedback
            .pending_side_effects
            .pending_minimap_position = Some(crate::coordinates::ScreenPoint::new(12.0, 34.0));
        let compressed = CompressedEngineSnapshot::capture(&engine).unwrap();
        let mut restored = compressed.restore(&assets).unwrap();
        assert_eq!(
            restored.inner.ai.global.primary_target_multiplicity_scratch,
            engine.inner.ai.global.primary_target_multiplicity_scratch
        );
        assert!(
            restored
                .inner
                .ai
                .global
                .primary_target_multiplicity_initialized
        );
        assert_eq!(
            restored
                .inner
                .control
                .original_impossible_action_done_deadlines,
            engine
                .inner
                .control
                .original_impossible_action_done_deadlines
        );
        assert_eq!(
            restored
                .inner
                .feedback
                .pending_side_effects
                .pending_minimap_position,
            engine
                .inner
                .feedback
                .pending_side_effects
                .pending_minimap_position
        );
        assert_eq!(
            serde_json::to_value(&restored).unwrap(),
            serde_json::to_value(&engine).unwrap()
        );
        for _ in 0..10 {
            engine.advance_frame(&assets, Default::default()).unwrap();
            restored.advance_frame(&assets, Default::default()).unwrap();
            assert_eq!(
                crate::replay::state_hash(&restored),
                crate::replay::state_hash(&engine)
            );
        }
    }
}
