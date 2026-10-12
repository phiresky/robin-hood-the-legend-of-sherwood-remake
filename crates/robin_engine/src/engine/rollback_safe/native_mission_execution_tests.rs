//! Opt-in execution of pinned mission data through the production loader and SCB VM.
//! Set ROBIN_NATIVE_MISSION_PROOF_MANIFEST to an external, hash-pinned fixture manifest.
//! This fixture never substitutes extracted callback events for bytecode execution.

use super::*;
use serde::Deserialize;
use sha2::{Digest, Sha256};
use std::{
    fs,
    path::PathBuf,
    sync::{Arc, Mutex},
};
use tracing_subscriber::{Layer, layer::SubscriberExt};

#[derive(Clone)]
struct ScriptErrors(Arc<Mutex<Vec<String>>>);
impl<S: tracing::Subscriber> Layer<S> for ScriptErrors {
    fn on_event(
        &self,
        event: &tracing::Event<'_>,
        _context: tracing_subscriber::layer::Context<'_, S>,
    ) {
        struct Message(String);
        impl tracing::field::Visit for Message {
            fn record_debug(&mut self, field: &tracing::field::Field, value: &dyn std::fmt::Debug) {
                self.0.push_str(&format!("{}={value:?};", field.name()));
            }
        }
        let mut message = Message(String::new());
        event.record(&mut message);
        if message.0.contains("Initialize failed")
            || message.0.contains("Actor Initialize (handle")
            || message.0.contains("Target Initialize (handle")
        {
            self.0.lock().unwrap().push(message.0);
        }
    }
}

#[derive(Deserialize)]
struct Pin {
    path: PathBuf,
    sha256: String,
}
impl Pin {
    fn bytes(&self) -> Vec<u8> {
        let bytes = fs::read(&self.path).unwrap_or_else(|e| panic!("{}: {e}", self.path.display()));
        assert_eq!(
            hex::encode(Sha256::digest(&bytes)),
            self.sha256,
            "changed fixture {}",
            self.path.display()
        );
        bytes
    }
    fn json<T: serde::de::DeserializeOwned>(&self) -> T {
        serde_json::from_slice(&self.bytes()).unwrap()
    }
}
#[derive(Deserialize)]
struct Mission {
    name: String,
    proto_name: String,
    mission: Pin,
    proto: Pin,
    program: Pin,
    program_binary: Pin,
    background_dimensions: [u32; 2],
}
#[derive(Deserialize)]
struct Manifest {
    binary_data_root: PathBuf,
    profiles: Pin,
    menu: Pin,
    bindings: Pin,
    rhs_pins: Vec<Pin>,
    background_pins: Vec<Pin>,
    missions: Vec<Mission>,
}
fn construct(
    input: &Manifest,
    row: &Mission,
    script_enabled: bool,
    exported: bool,
) -> (Engine, LevelAssets) {
    let vfs = Arc::new(robin_util::asset_fs::AssetVfs::new());
    let files = crate::sbfile::SbFileSystem::new(vfs);
    // Loose distributions retain their mixed-case paths; use the same
    // case-insensitive directory authority as mission preparation.
    files
        .add_overlay_path(
            input
                .binary_data_root
                .to_str()
                .expect("fixture root is UTF-8"),
        )
        .unwrap();
    let mut profiles = crate::content_patch::profiles_from_document(input.profiles.json()).unwrap();
    let mut campaign = crate::campaign::Campaign::from_profiles(
        &profiles,
        crate::player_profile::DifficultyLevel::Medium,
    );
    let selected = campaign
        .force_next_mission_by_name(&mut profiles, &row.name, &row.proto_name, false)
        .expect("authored campaign mission");
    let config = SimConfig {
        script_enabled,
        ..Default::default()
    };
    let (campaign, actual, seed, config) =
        Engine::select_next_mission(campaign, &profiles, 0, config);
    assert_eq!(actual, selected);
    let program = crate::script_manager::ScriptProgram::from_scb(row.program.json()).unwrap();
    let mut assets = LevelAssets::new();
    assets.profile_manager = Arc::new(profiles);
    assets.scripts.mission_programs =
        Arc::new(BTreeMap::from([(row.name.clone(), Arc::new(program))]));
    assets.sprite_scriptor = Arc::new(crate::sprite_script::SpriteScriptor::with_resources(
        Arc::new(crate::sprite_script::MissionResourceEnvironment::from_files(&files)),
    ));
    // The pinned RHS files all belong to the same authored sprite bank.
    let rhs = input.rhs_pins.first().expect("pinned RHS metadata").bytes();
    assets.bank_signature = u32::from_le_bytes(rhs[..4].try_into().unwrap());
    let menu: serde_json::Value = input.menu.json();
    let strings: Vec<String> = serde_json::from_value(menu["1000507"]["strings"].clone()).unwrap();
    let offset = usize::from(!strings[53].contains("3D"));
    assets.peasant_firstnames = strings[100 - offset..122 - offset].to_vec();
    assets.peasant_surnames = strings[122 - offset..144 - offset].to_vec();
    assets.fixed_vip_names = [
        "Robin des bois",
        "Robin des villes",
        "Will Ecarlate",
        "Petit Jean",
        "Frere Tuck",
        "Lady Marianne",
        "Stutely",
    ]
    .into_iter()
    .enumerate()
    .map(|(i, name)| (name.to_owned(), strings[144 + i - offset].clone()))
    .collect();
    let mut loaded = crate::level_data::LoadedLevel {
        proto: row.proto.json(),
        mission: row.mission.json(),
        diplomacy: None,
    };
    if exported {
        use robin_level_data::native_mission::{
            NativeAppearanceBinding, NativeAppearanceDelivery, NativeMissionSource,
            NativeSourceElement, PinnedMissionResource,
        };
        let prefix = "Data/Levels/editor-proof-source";
        let files: BTreeMap<String, Vec<u8>> = [
            (
                format!("{prefix}/{}.rhp.json", row.proto_name),
                row.proto.bytes(),
            ),
            (
                format!("{prefix}/{}.rhm.json", row.name),
                row.mission.bytes(),
            ),
            (
                format!("{prefix}/{}.scb", row.name),
                row.program_binary.bytes(),
            ),
        ]
        .into();
        let pin = |path: String| PinnedMissionResource {
            sha256: hex::encode(Sha256::digest(&files[&path])),
            path,
        };
        let source = NativeMissionSource {
            version: 1,
            mission: row.name.clone(),
            map: row.proto_name.clone(),
            mission_data: pin(format!("{prefix}/{}.rhm.json", row.name)),
            level_data: pin(format!("{prefix}/{}.rhp.json", row.proto_name)),
            script: pin(format!("{prefix}/{}.scb", row.name)),
            runtime_resources: vec![],
            appearance_bindings: (0..loaded.proto.patches.len())
                .map(|index| NativeSourceElement::MapPatch { index })
                .chain(
                    (0..loaded.mission.mission_patches.len())
                        .map(|index| NativeSourceElement::MissionPatch { index }),
                )
                .chain(
                    (0..loaded.proto.animations.len())
                        .map(|index| NativeSourceElement::MapAnimation { index }),
                )
                .map(|source| NativeAppearanceBinding {
                    source,
                    delivery: NativeAppearanceDelivery::SourceNative,
                })
                .collect(),
        };
        let map_name = format!("editor-proof-{}", row.name);
        let descriptor = serde_json::json!({"map_filename":map_name,"walkable_polygon":[],"native_mission":source});
        let prepared = crate::level_data::LoadedLevel::hackable_from_json_with_reader(
            &serde_json::to_vec(&descriptor).unwrap(),
            &mut |path| files.get(path).cloned().ok_or_else(|| path.into()),
        )
        .unwrap();
        loaded.mission.header.map_filename = map_name;
        assert_eq!(
            serde_json::to_value(&prepared).unwrap(),
            serde_json::to_value(&loaded).unwrap(),
            "exported source topology differs"
        );
        loaded = prepared;
        assets.scripts.mission_name = Some(row.name.clone());
    }
    let engine = Engine::new(EngineArgs {
        campaign,
        level: LevelLoadArgs {
            assets: &mut assets,
            level_directory: "Data/Levels",
            progress: &mut |_| {},
            loaded,
            bg_pixel_dims: (
                row.background_dimensions[0] as f32,
                row.background_dimensions[1] as f32,
            ),
        },
        ground_mark_sprite: None,
        titbit_row_frame_counts: Vec::new(),
        rng_seed: seed,
        original_rng_replay: None,
        sim_config: config,
    })
    .unwrap_or_else(|e| panic!("{} production startup: {e}", row.name));
    (engine, assets)
}

fn door_rights(engine: &Engine) -> Vec<[bool; 8]> {
    engine
        .inner
        .script_domains
        .interactables
        .doors
        .iter()
        .map(|door| {
            [
                door.locked_pc,
                door.unlockable,
                door.locked_npc_villain,
                door.locked_npc_civilian,
                door.locked_pc_after_patch,
                door.unlockable_after_patch,
                door.locked_npc_villain_after_patch,
                door.locked_npc_civilian_after_patch,
            ]
        })
        .collect()
}

#[test]
#[ignore = "requires explicitly pinned licensed mission data and sufficient build/run resources"]
fn pinned_native_mission_startup_and_arrow_callbacks() {
    let failures = Arc::new(Mutex::new(Vec::new()));
    let subscriber = tracing_subscriber::registry().with(ScriptErrors(failures.clone()));
    tracing::subscriber::with_default(subscriber, || run_pinned_missions(false));
    let failures = failures.lock().unwrap();
    assert!(
        failures.is_empty(),
        "production initialization errors: {failures:?}"
    );
}

#[test]
#[ignore = "requires explicitly pinned licensed mission data and sufficient build/run resources"]
fn pinned_exported_native_mission_startup_and_arrow_callbacks() {
    let failures = Arc::new(Mutex::new(Vec::new()));
    let subscriber = tracing_subscriber::registry().with(ScriptErrors(failures.clone()));
    tracing::subscriber::with_default(subscriber, || run_pinned_missions(true));
    assert!(
        failures.lock().unwrap().is_empty(),
        "exported native mission initialization failed"
    );
}

fn run_pinned_missions(exported: bool) {
    let manifest = std::env::var_os("ROBIN_NATIVE_MISSION_PROOF_MANIFEST")
        .expect("set ROBIN_NATIVE_MISSION_PROOF_MANIFEST");
    let input: Manifest = serde_json::from_slice(&fs::read(manifest).unwrap()).unwrap();
    for pin in input.rhs_pins.iter().chain(&input.background_pins) {
        pin.bytes();
    }
    let bindings: serde_json::Value = input.bindings.json();
    let mut callbacks = 0;
    for row in &input.missions {
        let initial_york_rights = (row.name == "H10_Yor_VL").then(|| {
            let (engine, _) = construct(&input, row, false, exported);
            door_rights(&engine)
        });
        let (mut engine, assets) = construct(&input, row, true, exported);
        assert!(
            engine.scripts.mission.is_some(),
            "{} has no executing mission VM",
            row.name
        );
        if row.name == "H10_Yor_VL" {
            let mut expected_rights = initial_york_rights.expect("York source rights");
            for (patch, expected_doors) in [(7, vec![52, 53, 54]), (8, vec![55, 56, 57])] {
                assert_eq!(engine.patches()[patch].door_indices, expected_doors);
                for door in expected_doors {
                    expected_rights[door as usize].rotate_left(4);
                }
            }
            assert!(engine.patches()[9].door_indices.is_empty());
            assert_eq!(
                door_rights(&engine),
                expected_rights,
                "Night startup door rights"
            );
            for patch in [9, 7, 8] {
                assert!(
                    engine.patches()[patch].applied || engine.patches()[patch].in_transition,
                    "startup patch {patch}"
                );
            }
            assert!(!engine.patches()[0].applied, "Night gate starts unapplied");
            for index in [9, 7, 8] {
                let patch = &engine.patches()[index];
                assert!(
                    patch.applied && !patch.in_transition,
                    "startup endpoint did not complete"
                );
                for mask in &patch.old_mask_indices {
                    assert!(!engine.world.fast_grid.is_mask_active(*mask));
                }
                for mask in &patch.new_mask_indices {
                    assert!(engine.world.fast_grid.is_mask_active(*mask));
                }
                for index in &patch.old_sight_obstacle_indices {
                    assert!(!engine.world.static_sight_obstacle_active[usize::from(*index)]);
                }
                for index in &patch.new_sight_obstacle_indices {
                    assert!(engine.world.static_sight_obstacle_active[usize::from(*index)]);
                }
            }
        }
        for binding in bindings["rows"].as_array().unwrap().iter().filter(|b| {
            b["mission"] == row.name
                && b["trigger_qualification"] == "BYTECODE_VERIFIED_ONE_SHOT_ARROW_CALLBACK"
        }) {
            let index = binding["trigger"]["target"]["handle"].as_u64().unwrap() as u32;
            let target = engine
                .entity_id_for_index(index)
                .expect("source target identity");
            assert_eq!(
                engine
                    .get_entity(target)
                    .unwrap()
                    .target_data()
                    .unwrap()
                    .script_class,
                binding["trigger"]["callback_class"].as_str().unwrap(),
                "source callback owner"
            );
            let pc = engine
                .world
                .entities
                .actors()
                .find(|(_, e)| e.is_pc())
                .map(|(id, _)| id)
                .expect("authored PC");
            let moves = binding["trigger"]["actor_moves"].as_array().unwrap();
            for repetition in 0..2 {
                let before: Vec<_> = moves
                    .iter()
                    .map(|m| {
                        let id = engine
                            .entity_id_for_index(m["actor"]["handle"].as_u64().unwrap() as u32)
                            .unwrap();
                        (id, engine.inner.ent(id).element_data().position_map())
                    })
                    .collect();
                let index = binding["runtime_patch_index"].as_u64().unwrap() as usize;
                let before_patch = (
                    engine.patches()[index].applied,
                    engine.patches()[index].in_transition,
                );
                let mut element = crate::sequence::SequenceElement::new(
                    1,
                    crate::element::Command::ActivateArrow,
                    Some(target),
                );
                element.data = crate::sequence::SequenceElementData::Interaction {
                    antagonist: Some(pc.into()),
                };
                engine.inner.with_simulation_context(|inner, sim| {
                    inner.launch_element(TickCtx::new(sim, &assets), element);
                });
                for (movement, (id, position)) in moves.iter().zip(&before) {
                    let actual = engine.inner.ent(*id).element_data().position_map();
                    if repetition == 0 {
                        assert_eq!(
                            actual.x,
                            movement["location"]["x"].as_f64().unwrap() as f32,
                            "authored move x"
                        );
                        assert_eq!(
                            actual.y,
                            movement["location"]["y"].as_f64().unwrap() as f32,
                            "authored move y"
                        );
                    } else {
                        assert_eq!(
                            actual, *position,
                            "one-shot callback must not move soldier again"
                        );
                    }
                }
                if repetition == 1 {
                    assert_eq!(
                        (
                            engine.patches()[index].applied,
                            engine.patches()[index].in_transition
                        ),
                        before_patch,
                        "one-shot callback restarted patch"
                    );
                }
                for _ in 0..40 {
                    engine
                        .advance_frame_without_hash(&assets, SimulationFrameInput::default())
                        .unwrap();
                }
                for (id, _) in &before {
                    assert!(
                        !engine
                            .inner
                            .ent(*id)
                            .ai_controller()
                            .expect("soldier AI")
                            .ai_is_script_locked(),
                        "scheduled unlock not executed"
                    );
                }
                assert!(
                    engine.patches()[index].applied,
                    "{} patch{index} callback{repetition}",
                    row.name
                );
            }
            callbacks += 1;
        }
        if row.name == "Tac06_FoB_EC" {
            for index in [9, 11] {
                assert!(
                    !engine.patches()[index].applied && !engine.patches()[index].in_transition,
                    "untriggered source patch autoactivated"
                );
            }
        }
        if row.name == "Tac19_FoB_EC" {
            let pc = engine
                .world
                .entities
                .actors()
                .find(|(_, e)| e.is_pc())
                .map(|(id, _)| id)
                .unwrap();
            let goal = crate::coordinates::MapPoint::new(1361.0, 1086.0);
            engine.inner.with_simulation_context(|inner, sim| {
                inner.perform_group_move(
                    TickCtx::new(sim, &assets),
                    &[pc.into()],
                    goal,
                    false,
                    false,
                    None,
                    None,
                    None,
                    &[],
                    &[],
                );
            });
            for _ in 0..6000 {
                engine
                    .advance_frame_without_hash(&assets, SimulationFrameInput::default())
                    .unwrap();
                if engine.patches()[9].applied || engine.patches()[9].in_transition {
                    break;
                }
            }
            assert!(
                engine.patches()[9].applied || engine.patches()[9].in_transition,
                "PC movement did not enter authored trap triangle"
            );
        }
        eprintln!(
            "{}: production startup and authored arrow callback path executed",
            row.name
        );
    }
    assert_eq!(callbacks, 15);
}
