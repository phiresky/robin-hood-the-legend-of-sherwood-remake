//! Explicit source-backed mission input for namespaced compiled maps.
use crate::level_data::{
    LoadedLevel, LoadedMission, LoadedProtoLevel, MissionElementChunk, MissionElementGroup,
    ProtoElementChunk,
};
use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};
use std::collections::BTreeMap;

fn sha256_hex(bytes: &[u8]) -> String {
    Sha256::digest(bytes)
        .iter()
        .map(|byte| format!("{byte:02x}"))
        .collect()
}

#[derive(Debug, Clone, Serialize, Deserialize, bitcode::Encode, bitcode::Decode)]
#[serde(deny_unknown_fields)]
pub struct PinnedMissionResource {
    pub path: String,
    pub sha256: String,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize, bitcode::Encode, bitcode::Decode)]
#[serde(tag = "kind", rename_all = "kebab-case", deny_unknown_fields)]
pub enum NativeSourceElement {
    MapPatch { index: usize },
    MissionPatch { index: usize },
    MapAnimation { index: usize },
}

#[derive(Debug, Clone, Serialize, Deserialize, bitcode::Encode, bitcode::Decode)]
#[serde(tag = "kind", rename_all = "kebab-case", deny_unknown_fields)]
pub enum NativeAppearanceDelivery {
    SourceNative,
    CompiledTransition {
        transition_id: String,
    },
    /// Single-frame source endpoints; qualified against loaded sprite rows by the host.
    CompiledStaticEndpoints {
        transition_id: String,
    },
}

#[derive(Debug, Clone, Serialize, Deserialize, bitcode::Encode, bitcode::Decode)]
#[serde(deny_unknown_fields)]
pub struct NativeAppearanceBinding {
    pub source: NativeSourceElement,
    pub delivery: NativeAppearanceDelivery,
}

#[derive(Debug, Clone, Serialize, Deserialize, bitcode::Encode, bitcode::Decode)]
#[serde(deny_unknown_fields)]
pub struct NativeMissionSource {
    pub version: u32,
    pub mission: String,
    pub map: String,
    pub mission_data: PinnedMissionResource,
    pub level_data: PinnedMissionResource,
    pub script: PinnedMissionResource,
    pub runtime_resources: Vec<PinnedMissionResource>,
    pub appearance_bindings: Vec<NativeAppearanceBinding>,
}

impl NativeMissionSource {
    /// Runtime source slots requiring host-side stationary-row qualification.
    pub fn static_endpoint_patch_slots(
        &self,
        map_patch_count: usize,
    ) -> Result<Vec<usize>, String> {
        self.appearance_bindings
            .iter()
            .filter_map(|binding| {
                matches!(
                    binding.delivery,
                    NativeAppearanceDelivery::CompiledStaticEndpoints { .. }
                )
                .then(|| match binding.source {
                    NativeSourceElement::MapPatch { index } => Ok(index),
                    NativeSourceElement::MissionPatch { index } => map_patch_count
                        .checked_add(index)
                        .ok_or_else(|| "native patch slot overflow".to_owned()),
                    NativeSourceElement::MapAnimation { .. } => {
                        Err("native loop is not a static endpoint".into())
                    }
                })
            })
            .collect()
    }

    /// Pin validation is separate from SCB/profile decoding, which remains host-owned.
    pub fn read_verified(
        &self,
        read: &mut impl FnMut(&str) -> Result<Vec<u8>, String>,
    ) -> Result<BTreeMap<String, Vec<u8>>, String> {
        let name = |s: &str| {
            !s.is_empty()
                && s.bytes()
                    .all(|b| b.is_ascii_alphanumeric() || b == b'_' || b == b'-')
        };
        if self.version != 1
            || !name(&self.mission)
            || !name(&self.map)
            || !self
                .mission_data
                .path
                .ends_with(&format!("/{}.rhm.json", self.mission))
            || !self
                .level_data
                .path
                .ends_with(&format!("/{}.rhp.json", self.map))
            || !self
                .script
                .path
                .ends_with(&format!("/{}.scb", self.mission))
        {
            return Err("invalid native mission source identity".into());
        }
        let mut result = BTreeMap::new();
        for pin in [&self.mission_data, &self.level_data, &self.script]
            .into_iter()
            .chain(self.runtime_resources.iter())
        {
            if !pin.path.starts_with("Data/")
                || pin.path.contains(['\\', '\0'])
                || pin
                    .path
                    .split('/')
                    .any(|p| p.is_empty() || p == "." || p == "..")
                || pin.sha256.len() != 64
                || !pin
                    .sha256
                    .bytes()
                    .all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
                || result.contains_key(&pin.path)
            {
                return Err(format!("invalid or duplicate native resource {}", pin.path));
            }
            let bytes = read(&pin.path)?;
            if bytes.is_empty() || sha256_hex(&bytes) != pin.sha256 {
                return Err(format!("native resource hash differs: {}", pin.path));
            }
            result.insert(pin.path.clone(), bytes);
        }
        Ok(result)
    }

    /// Retain source topology verbatim. Resource identity alone does not authorize rebasing it.
    pub fn load(
        &self,
        read: &mut impl FnMut(&str) -> Result<Vec<u8>, String>,
    ) -> Result<LoadedLevel, String> {
        let resources = self.read_verified(read)?;
        let proto: LoadedProtoLevel = serde_json::from_slice(&resources[&self.level_data.path])
            .map_err(|e| format!("native proto-level: {e}"))?;
        let mission: LoadedMission = serde_json::from_slice(&resources[&self.mission_data.path])
            .map_err(|e| format!("native mission: {e}"))?;
        if mission.header.map_filename != self.map || mission.format != proto.format {
            return Err("native source map or format differs".into());
        }
        if proto.element_chunk_order.is_empty()
            || mission.element_chunk_order.is_empty()
            || mission.element_group_order.is_empty()
            || proto.grid_chunk_order.is_empty()
            || mission.grid_chunk_order.is_empty()
            || proto.motion_data.is_none()
            || mission.script_objects.is_none()
            || mission.tactic_data.is_none()
        {
            return Err("native mission lacks explicit source topology".into());
        }
        fn unique<T: PartialEq>(rows: &[T]) -> bool {
            rows.iter()
                .enumerate()
                .all(|(i, value)| !rows[..i].contains(value))
        }
        if !unique(&proto.element_chunk_order)
            || !unique(&mission.element_chunk_order)
            || !unique(&mission.element_group_order)
            || !unique(&proto.grid_chunk_order)
            || !unique(&mission.grid_chunk_order)
        {
            return Err("duplicate native construction stage".into());
        }
        // Patch and actor identities are qualified against this construction layout.
        if proto.element_chunk_order != [ProtoElementChunk::Animation, ProtoElementChunk::Patch]
            || mission.element_chunk_order
                != [
                    MissionElementChunk::Patch,
                    MissionElementChunk::Element,
                    MissionElementChunk::Bonus,
                    MissionElementChunk::Scroll,
                    MissionElementChunk::Mobile,
                ]
            || mission.element_group_order
                != [
                    MissionElementGroup::Animal,
                    MissionElementGroup::BeamMe,
                    MissionElementGroup::Civilian,
                    MissionElementGroup::PcToRescue,
                    MissionElementGroup::Soldier,
                    MissionElementGroup::Target,
                ]
        {
            return Err("unsupported native source construction order".into());
        }
        let expected: Vec<_> = (0..proto.patches.len())
            .map(|index| NativeSourceElement::MapPatch { index })
            .chain(
                (0..mission.mission_patches.len())
                    .map(|index| NativeSourceElement::MissionPatch { index }),
            )
            .chain(
                (0..proto.animations.len())
                    .map(|index| NativeSourceElement::MapAnimation { index }),
            )
            .collect();
        let mut seen = Vec::new();
        let mut transitions = std::collections::BTreeSet::new();
        for binding in &self.appearance_bindings {
            if !expected.contains(&binding.source) || seen.contains(&binding.source) {
                return Err("unknown or duplicate native appearance identity".into());
            }
            if let NativeAppearanceDelivery::CompiledTransition { transition_id }
            | NativeAppearanceDelivery::CompiledStaticEndpoints { transition_id } =
                &binding.delivery
            {
                if transition_id.is_empty() || !transitions.insert(transition_id) {
                    return Err("missing or duplicate native appearance transition".into());
                }
                let patch = match binding.source {
                    NativeSourceElement::MapPatch { index } => &proto.patches[index],
                    NativeSourceElement::MissionPatch { index } => &mission.mission_patches[index],
                    NativeSourceElement::MapAnimation { .. } => {
                        return Err("native loop replacement needs source clock ownership".into());
                    }
                };
                let static_endpoints = matches!(
                    binding.delivery,
                    NativeAppearanceDelivery::CompiledStaticEndpoints { .. }
                );
                if (!static_endpoints && (patch.start_animation_valid || patch.end_animation_valid))
                    || patch.transition_animation_valid
                    || patch.integrate_in_background
                {
                    return Err("compiled native appearance needs qualified source-clock and presentation ownership".into());
                }
            }
            seen.push(binding.source.clone());
        }
        if seen.len() != expected.len() {
            return Err("incomplete native appearance bindings".into());
        }
        Ok(LoadedLevel {
            proto,
            mission,
            diplomacy: None,
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::level_data::*;

    fn fixture() -> (NativeMissionSource, BTreeMap<String, Vec<u8>>, LoadedLevel) {
        let mut level = LoadedLevel::hackable_from_json(include_bytes!(
            "../../robin_engine/tests/fixtures/asset-door-transition.level.json"
        ))
        .unwrap();
        level.mission.header.map_filename = "SourceMap".into();
        level.proto.element_chunk_order =
            vec![ProtoElementChunk::Animation, ProtoElementChunk::Patch];
        level.mission.element_chunk_order = vec![
            MissionElementChunk::Patch,
            MissionElementChunk::Element,
            MissionElementChunk::Bonus,
            MissionElementChunk::Scroll,
            MissionElementChunk::Mobile,
        ];
        level.mission.element_group_order = vec![
            MissionElementGroup::Animal,
            MissionElementGroup::BeamMe,
            MissionElementGroup::Civilian,
            MissionElementGroup::PcToRescue,
            MissionElementGroup::Soldier,
            MissionElementGroup::Target,
        ];
        level.mission.grid_chunk_order = vec![
            MissionGridChunk::Patch,
            MissionGridChunk::Tactic,
            MissionGridChunk::Script,
        ];
        level.mission.script_objects = Some(RawScriptObjects {
            points: vec![],
            lines: vec![],
            sectors: vec![],
        });
        level.mission.tactic_data = Some(RawTacticData {
            reinforcement_points: vec![],
            ambush_points: vec![],
            seek_points: vec![],
            archery_sectors: vec![],
        });
        // Keep native patch append order even when only one of these rows has pixels.
        let patch = level.proto.patches[0].clone();
        level.proto.patches = vec![patch.clone(); 9];
        level.mission.mission_patches = vec![patch; 2];
        let files: BTreeMap<_, _> = [
            (
                "Data/Levels/SourceMap.rhp.json".to_owned(),
                serde_json::to_vec(&level.proto).unwrap(),
            ),
            (
                "Data/Levels/SourceMission.rhm.json".to_owned(),
                serde_json::to_vec(&level.mission).unwrap(),
            ),
            (
                "Data/Levels/SourceMission.scb".to_owned(),
                include_bytes!("../../../mods/derby-explorer/Data/Levels/DerbyExplorer.scb")
                    .to_vec(),
            ),
        ]
        .into();
        let pin = |path: &str| PinnedMissionResource {
            path: path.into(),
            sha256: sha256_hex(&files[path]),
        };
        let source = NativeMissionSource {
            version: 1,
            mission: "SourceMission".into(),
            map: "SourceMap".into(),
            mission_data: pin("Data/Levels/SourceMission.rhm.json"),
            level_data: pin("Data/Levels/SourceMap.rhp.json"),
            script: pin("Data/Levels/SourceMission.scb"),
            runtime_resources: vec![],
            appearance_bindings: (0..9)
                .map(|index| NativeSourceElement::MapPatch { index })
                .chain((0..2).map(|index| NativeSourceElement::MissionPatch { index }))
                .map(|source| NativeAppearanceBinding {
                    source,
                    delivery: NativeAppearanceDelivery::SourceNative,
                })
                .collect(),
        };
        (source, files, level)
    }

    #[test]
    fn source_loader_retains_every_topology_slot() {
        let (source, files, expected) = fixture();
        let loaded = source
            .load(&mut |path| files.get(path).cloned().ok_or_else(|| path.into()))
            .unwrap();
        assert_eq!(
            serde_json::to_value(loaded).unwrap(),
            serde_json::to_value(expected).unwrap()
        );
    }

    #[test]
    fn native_descriptor_uses_explicit_reader_and_only_aliases_background() {
        let (source, files, mut expected) = fixture();
        let descriptor = serde_json::json!({"map_filename":"editor-source", "walkable_polygon":[], "native_mission":source});
        let bytes = serde_json::to_vec(&descriptor).unwrap();
        assert!(
            LoadedLevel::hackable_from_json(&bytes)
                .unwrap_err()
                .contains("explicit resource reader")
        );
        let loaded = LoadedLevel::hackable_from_json_with_reader(&bytes, &mut |path| {
            files.get(path).cloned().ok_or_else(|| path.into())
        })
        .unwrap();
        expected.mission.header.map_filename = "editor-source".into();
        assert_eq!(
            serde_json::to_value(loaded).unwrap(),
            serde_json::to_value(expected).unwrap()
        );
        let mut mixed = descriptor;
        mixed["spawn_points"] =
            serde_json::json!([{"position":[5,5],"direction":0,"sector":0,"layer":0}]);
        assert!(
            LoadedLevel::hackable_from_json_with_reader(
                &serde_json::to_vec(&mixed).unwrap(),
                &mut |_| panic!("must reject before resources")
            )
            .is_err()
        );
    }

    #[test]
    fn ownership_and_construction_order_cannot_silently_change() {
        let (source, files, _) = fixture();
        let check = |source: &NativeMissionSource, files: &BTreeMap<String, Vec<u8>>| {
            source.load(&mut |p| files.get(p).cloned().ok_or_else(|| p.into()))
        };
        let mut missing = source.clone();
        missing.appearance_bindings.pop();
        assert!(check(&missing, &files).unwrap_err().contains("incomplete"));
        let mut duplicate = source.clone();
        duplicate
            .appearance_bindings
            .push(duplicate.appearance_bindings[0].clone());
        assert!(check(&duplicate, &files).unwrap_err().contains("duplicate"));
        let mut endpoints = source.clone();
        endpoints.appearance_bindings[0].delivery = NativeAppearanceDelivery::CompiledTransition {
            transition_id: "endpoint".into(),
        };
        assert!(check(&endpoints, &files).is_ok());
        for flag in [
            "start_animation_valid",
            "transition_animation_valid",
            "end_animation_valid",
            "integrate_in_background",
        ] {
            let mut animated = endpoints.clone();
            let mut resources = files.clone();
            let path = animated.level_data.path.clone();
            let mut proto: serde_json::Value = serde_json::from_slice(&resources[&path]).unwrap();
            proto["patches"][0][flag] = true.into();
            let bytes = serde_json::to_vec(&proto).unwrap();
            animated.level_data.sha256 = sha256_hex(&bytes);
            resources.insert(path, bytes);
            assert!(
                check(&animated, &resources)
                    .unwrap_err()
                    .contains("source-clock")
            );
            animated.appearance_bindings[0].delivery =
                NativeAppearanceDelivery::CompiledStaticEndpoints {
                    transition_id: "endpoint".into(),
                };
            assert_eq!(
                check(&animated, &resources).is_ok(),
                matches!(flag, "start_animation_valid" | "end_animation_valid")
            );
            assert_eq!(animated.static_endpoint_patch_slots(1).unwrap(), vec![0]);
        }
        let mut changed = source.clone();
        let mut reordered = files.clone();
        let path = &changed.level_data.path;
        let mut proto: LoadedProtoLevel = serde_json::from_slice(&reordered[path]).unwrap();
        proto.element_chunk_order.reverse();
        let bytes = serde_json::to_vec(&proto).unwrap();
        changed.level_data.sha256 = sha256_hex(&bytes);
        reordered.insert(path.clone(), bytes);
        assert!(
            check(&changed, &reordered)
                .unwrap_err()
                .contains("construction order")
        );
    }

    #[test]
    fn missing_stale_or_duplicate_resources_are_errors() {
        let (mut source, mut files, _) = fixture();
        let path = source.script.path.clone();
        files.get_mut(&path).unwrap()[0] ^= 1;
        assert!(
            source
                .load(&mut |p| files.get(p).cloned().ok_or_else(|| p.into()))
                .unwrap_err()
                .contains("hash differs")
        );
        files.remove(&path);
        assert!(
            source
                .load(&mut |p| files.get(p).cloned().ok_or_else(|| p.into()))
                .is_err()
        );
        source.runtime_resources.push(source.level_data.clone());
        assert!(
            source
                .read_verified(&mut |p| files.get(p).cloned().ok_or_else(|| p.into()))
                .is_err()
        );
    }
    #[test]
    #[ignore = "requires explicitly pinned preview and mission source pairs"]
    fn pinned_preview_sources_decode_to_identical_native_missions() {
        let manifest = std::env::var_os("ROBIN_NATIVE_SOURCE_SCHEMA_PROOF")
            .expect("set ROBIN_NATIVE_SOURCE_SCHEMA_PROOF");
        let pairs: Vec<[PinnedMissionResource; 2]> =
            serde_json::from_slice(&std::fs::read(manifest).unwrap()).unwrap();
        assert!(!pairs.is_empty());
        for pair in pairs {
            let missions: Vec<_> = pair
                .iter()
                .map(|pin| {
                    let bytes = std::fs::read(&pin.path).unwrap();
                    assert_eq!(sha256_hex(&bytes), pin.sha256, "source pin {}", pin.path);
                    let mission: LoadedMission = serde_json::from_slice(&bytes).unwrap();
                    serde_json::to_value(mission).unwrap()
                })
                .collect();
            assert_eq!(
                missions[0], missions[1],
                "source schemas differ: {}",
                pair[0].path
            );
        }
    }
}
