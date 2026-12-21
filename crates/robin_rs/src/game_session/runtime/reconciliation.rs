//! Network inputs and hash samples belonging to one prediction generation.

use super::TimelineFrame;
use robin_engine::player_command::PlayerInput;
use serde::Serialize;
use std::collections::BTreeMap;

const MAX_HASH_SAMPLES: usize = 256;

#[derive(Serialize, serde::Deserialize)]
struct LocalCheckpoint {
    hash: u64,
    domains: String,
    matched: bool,
}

#[derive(Default, Serialize)]
pub(in crate::game_session) struct NetworkReconciliation {
    pending_inputs: BTreeMap<TimelineFrame, Vec<PlayerInput>>,
    peer_hashes: BTreeMap<u32, u64>,
    local_hashes: BTreeMap<u32, LocalCheckpoint>,
}

impl NetworkReconciliation {
    pub(in crate::game_session) fn queue_input(
        &mut self,
        frame: TimelineFrame,
        input: PlayerInput,
    ) {
        self.pending_inputs.entry(frame).or_default().push(input);
    }

    pub(in crate::game_session) fn take_inputs(
        &mut self,
        frame: TimelineFrame,
    ) -> Vec<PlayerInput> {
        self.pending_inputs.remove(&frame).unwrap_or_default()
    }

    pub(in crate::game_session) fn pending_frame_count(&self) -> usize {
        self.pending_inputs.len()
    }

    pub(in crate::game_session) fn discard_inputs_before(&mut self, frame: TimelineFrame) {
        self.pending_inputs.retain(|&queued, _| queued >= frame);
    }

    pub(in crate::game_session) fn discard_pending_inputs(&mut self) {
        self.pending_inputs.clear();
    }

    /// Reconnect/resynchronization abandons every sample derived from the old state.
    pub(in crate::game_session) fn abandon_prediction(&mut self) {
        self.pending_inputs.clear();
        self.peer_hashes.clear();
        self.local_hashes.clear();
    }

    /// Initial snapshot adoption preserves already received future wire events;
    /// replacement snapshots discard the abandoned stream completely.
    pub(in crate::game_session) fn adopt_snapshot(
        &mut self,
        frame: TimelineFrame,
        replacement: bool,
    ) {
        if replacement {
            self.abandon_prediction();
        } else {
            self.discard_inputs_before(frame);
            self.peer_hashes.retain(|&f, _| f >= frame.number());
            self.local_hashes.clear();
        }
    }

    pub(in crate::game_session) fn admit_remote_hash(&mut self, frame: u32, hash: u64) {
        self.peer_hashes.insert(frame, hash);
        // Compare in frame order. A far-future sample must not displace a due one.
        if self.peer_hashes.len() > MAX_HASH_SAMPLES {
            self.peer_hashes.pop_last();
        }
    }

    #[cfg(test)]
    pub(in crate::game_session) fn remember_local_hash(&mut self, frame: u32, hash: u64) {
        self.remember_checkpoint(frame, hash, String::new());
    }

    pub(in crate::game_session) fn remember_checkpoint(
        &mut self,
        frame: u32,
        hash: u64,
        domains: String,
    ) {
        // Preserve the first pre-tick sample across repeated paused presentations.
        self.local_hashes.entry(frame).or_insert(LocalCheckpoint {
            hash,
            domains,
            matched: false,
        });
        while self.local_hashes.len() > MAX_HASH_SAMPLES {
            self.local_hashes.pop_first();
        }
    }

    /// Use the retained sample even if the peer's packet arrived many ticks late.
    pub(in crate::game_session) fn mismatch_evidence(&self, frame: u32) -> String {
        let last_match = self
            .local_hashes
            .range(..frame)
            .rev()
            .find(|(_, sample)| sample.matched)
            .map_or_else(|| "unknown".to_owned(), |(f, _)| f.to_string());
        let sample = &self.local_hashes[&frame];
        format!("last_matching_frame={last_match} {}", sample.domains)
    }

    pub(in crate::game_session) fn has_local_hash(&self, frame: u32) -> bool {
        self.local_hashes.contains_key(&frame)
    }

    pub(in crate::game_session) fn invalidate_after(&mut self, frame: u32) {
        // Input F changes post-F state; the pre-F sample remains authoritative.
        self.local_hashes.retain(|&f, _| f <= frame);
    }

    pub(in crate::game_session) fn clear_local_hashes(&mut self) {
        self.local_hashes.clear();
    }

    pub(super) fn clear_hashes(&mut self) {
        self.local_hashes.clear();
        self.peer_hashes.clear();
    }

    pub(in crate::game_session) fn take_due_comparisons(
        &mut self,
        current: TimelineFrame,
    ) -> Vec<(u32, u64, Option<u64>)> {
        let mut comparisons = Vec::new();
        while self
            .peer_hashes
            .first_key_value()
            .is_some_and(|(&frame, _)| frame <= current.number())
        {
            let (frame, remote) = self.peer_hashes.pop_first().expect("due hash exists");
            let local = self.local_hashes.get_mut(&frame).map(|sample| {
                sample.matched = sample.hash == remote;
                sample.hash
            });
            comparisons.push((frame, remote, local));
        }
        comparisons
    }
}

robin_util::deny_deserialize!(
    NetworkReconciliation,
    "network reconciliation is live prediction authority, not a saved game"
);

#[cfg(test)]
mod tests {
    use super::*;
    use robin_engine::player_command::PlayerCommand;

    #[test]
    fn diagnostic_serialization_cannot_restore_prediction_authority() {
        let json = serde_json::to_value(NetworkReconciliation::default()).unwrap();
        assert!(serde_json::from_value::<NetworkReconciliation>(json).is_err());
    }

    #[test]
    fn initial_adoption_retains_future_wire_events_but_replacement_discards_generation() {
        let mut network = NetworkReconciliation::default();
        for frame in [3, 7] {
            network.queue_input(
                TimelineFrame::from_wire(frame),
                PlayerCommand::QuitMissionRequested.into(),
            );
            network.admit_remote_hash(frame, u64::from(frame));
            network.remember_local_hash(frame, u64::from(frame));
        }
        network.adopt_snapshot(TimelineFrame::from_wire(5), false);
        assert!(network.take_inputs(TimelineFrame::from_wire(3)).is_empty());
        assert_eq!(network.pending_frame_count(), 1);
        assert_eq!(
            network.take_due_comparisons(TimelineFrame::from_wire(7)),
            vec![(7, 7, None)]
        );
        network.adopt_snapshot(TimelineFrame::from_wire(7), true);
        assert_eq!(network.pending_frame_count(), 0);
        assert!(
            network
                .take_due_comparisons(TimelineFrame::from_wire(100))
                .is_empty()
        );
    }

    #[test]
    fn remote_hash_window_keeps_earliest_comparisons_even_when_they_arrive_last() {
        let mut network = NetworkReconciliation::default();
        for frame in (0..MAX_HASH_SAMPLES as u32 + 32).rev() {
            network.admit_remote_hash(frame, u64::from(frame));
        }
        network.admit_remote_hash(u32::MAX, 42);
        network.admit_remote_hash(0, 123);
        network.remember_local_hash(0, 123);
        assert_eq!(
            network.take_due_comparisons(TimelineFrame::from_wire(0)),
            vec![(0, 123, Some(123))]
        );
        let remaining = network.take_due_comparisons(TimelineFrame::from_wire(u32::MAX));
        let expected: Vec<_> = (1..MAX_HASH_SAMPLES as u32)
            .map(|frame| (frame, u64::from(frame), None))
            .collect();
        assert_eq!(remaining, expected);
    }

    #[test]
    fn delayed_hashes_keep_exact_boundary_and_rollback_preserves_pre_input_sample() {
        let mut network = NetworkReconciliation::default();
        for frame in [25, 50] {
            network.remember_local_hash(frame, u64::from(frame));
            network.admit_remote_hash(frame, u64::from(frame));
        }
        network.remember_local_hash(25, 999);
        network.invalidate_after(25);
        assert_eq!(
            network.take_due_comparisons(TimelineFrame::from_wire(75)),
            vec![(25, 25, Some(25)), (50, 50, None)]
        );
        assert!(
            network
                .take_due_comparisons(TimelineFrame::from_wire(75))
                .is_empty()
        );
    }
}
