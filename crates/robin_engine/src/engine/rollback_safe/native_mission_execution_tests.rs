//! Opt-in execution of pinned mission data through the production loader and SCB VM.
//! Set ROBIN_NATIVE_MISSION_PROOF_MANIFEST to an external, hash-pinned fixture manifest.
//! This fixture never substitutes extracted callback events for bytecode execution.

use super::*;
use serde::{Deserialize, Serialize};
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

#[derive(Serialize, Deserialize)]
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
#[derive(Serialize, Deserialize)]
struct Mission {
    name: String,
    proto_name: String,
    mission: Pin,
    proto: Pin,
    program: Pin,
    /// Compiled SCB bytes; required only by the exported-source test.
    #[serde(default)]
    program_binary: Option<Pin>,
    background_dimensions: [u32; 2],
}
#[derive(Serialize, Deserialize)]
struct OwnerActionStep {
    action: u32,
    old_action: u32,
    expect_new_patch: bool,
    #[serde(default)]
    advance_ticks: usize,
    #[serde(default)]
    expect_in_transition_before: Option<bool>,
    #[serde(default)]
    expect_terminal_after: bool,
}
#[derive(Serialize, Deserialize)]
struct OwnerActionCase {
    id: String,
    mission: String,
    owner_script: String,
    runtime_patch: usize,
    steps: Vec<OwnerActionStep>,
}
#[derive(Serialize, Deserialize)]
struct NetArrowCase {
    id: String,
    mission: String,
    owner_actor_index: u32,
    bow_actor_index: u32,
    owner_script: String,
    bow_script: String,
    global_index: usize,
    global_value: i32,
    ground_patch: usize,
    empty_patch: usize,
    occupied_patch: usize,
    occupied: bool,
    sample_ticks: usize,
    #[serde(default)]
    require_owner_action_row: bool,
}
#[derive(Serialize, Deserialize)]
struct Manifest {
    binary_data_root: PathBuf,
    profiles: Pin,
    menu: Pin,
    bindings: Pin,
    rhs_pins: Vec<Pin>,
    background_pins: Vec<Pin>,
    missions: Vec<Mission>,
    #[serde(default)]
    owner_action_cases: Vec<OwnerActionCase>,
    #[serde(default)]
    net_arrow_cases: Vec<NetArrowCase>,
    #[serde(default)]
    expected_arrow_callbacks: Option<usize>,
}
fn construct(
    input: &Manifest,
    row: &Mission,
    script_enabled: bool,
    exported: bool,
) -> (Engine, LevelAssets) {
    let vfs = Arc::new(robin_util::asset_fs::AssetVfs::new());
    vfs.mount_directory(&input.binary_data_root).unwrap();
    let files = crate::sbfile::SbFileSystem::new(vfs);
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
    if row.name == "H10_Yor_VL" {
        assert_eq!(
            campaign.values[crate::campaign::CampaignValue::custom(3).unwrap()],
            0,
            "York fixture must enter the authored unrecovered-scroll startup branch"
        );
    }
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
                row.program_binary
                    .as_ref()
                    .expect("exported fixture requires program_binary")
                    .bytes(),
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
            // Read the pinned authored rights directly: disabling scripts removes the
            // VM required to validate this mission's actors, even for a baseline.
            let proto: crate::level_data::LoadedProtoLevel = row.proto.json();
            let mission: crate::level_data::LoadedMission = row.mission.json();
            let reinforcement_count = mission
                .tactic_data
                .as_ref()
                .map_or(0, |tactic| tactic.reinforcement_points.len());
            let jump_count = proto.jump_line_pairs.len();
            let mut rights = proto
                .buildings
                .iter()
                .flat_map(|entry| match entry {
                    crate::level_data::RawBuildingEntry::Building { doors }
                    | crate::level_data::RawBuildingEntry::StandaloneDoors { doors } => {
                        doors.iter()
                    }
                })
                .chain(proto.lifts.iter().flat_map(|lift| lift.doors.iter()))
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
                .collect::<Vec<_>>();
            let authored_count = rights.len();
            // Reinforcement points and jump pairs append default-rights doors.
            rights.resize(
                authored_count + reinforcement_count + jump_count,
                [false; 8],
            );
            (rights, authored_count, reinforcement_count, jump_count)
        });
        let (mut engine, assets) = construct(&input, row, true, exported);
        assert!(
            engine.scripts.mission.is_some(),
            "{} has no executing mission VM",
            row.name
        );
        if row.name == "H10_Yor_VL" {
            let (mut expected_rights, authored_count, reinforcement_count, jump_count) =
                initial_york_rights.expect("York source rights");
            let doors = &engine.inner.script_domains.interactables.doors;
            assert_eq!(
                doors.len(),
                authored_count + reinforcement_count + jump_count
            );
            for door in &doors[authored_count..authored_count + reinforcement_count] {
                assert_eq!(door.door_type, crate::gate::DoorType::Reinforcement);
            }
            for door in &doors[authored_count + reinforcement_count..] {
                assert_eq!(door.gate_type, crate::gate::GateType::Jump);
            }
            // Startup locks the two captive-room doors and, with custom campaign3=0,
            // the unrecovered-scroll door; these changes are separate from patch swaps.
            for index in [15, 17, 20] {
                expected_rights[index][0] = true;
                expected_rights[index][1] = true;
            }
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
            // Fixture handles are authored script-array indices, not tagged runtime handles.
            let source_index = binding["trigger"]["target"]["handle"].as_u64().unwrap() as u32;
            let source_class = binding["trigger"]["target"]["source"]["script_class"]
                .as_str()
                .expect("authored target class");
            let targets: Vec<_> = engine
                .world
                .entities
                .targets()
                .filter(|(_, t)| t.target.script_class == source_class)
                .map(|(id, _)| id)
                .collect();
            assert_eq!(
                targets.len(),
                1,
                "source arrow target must resolve uniquely"
            );
            let target: crate::element::EntityId = targets[0].into();
            assert_eq!(target.index(), source_index, "authored target slot changed");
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
                        let source_index = m["actor"]["handle"].as_u64().unwrap() as u32;
                        assert_eq!(m["actor"]["group"], "soldiers");
                        // Soldiers precede mobile masters and hero slots in the authored array.
                        let id = engine
                            .entity_id_for_index(source_index)
                            .expect("authored soldier slot");
                        assert!(
                            engine.inner.ent(id).actor_data().is_some(),
                            "source soldier identity"
                        );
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
                // Ordinary arrow activation runs at the next manager update, not registration.
                for (id, position) in &before {
                    assert_eq!(
                        engine.inner.ent(*id).element_data().position_map(),
                        *position,
                        "queued arrow activation moved an actor before dispatch"
                    );
                }
                assert_eq!(
                    (
                        engine.patches()[index].applied,
                        engine.patches()[index].in_transition
                    ),
                    before_patch,
                    "queued arrow activation changed patch before dispatch"
                );
                engine
                    .advance_frame_without_hash(&assets, SimulationFrameInput::default())
                    .unwrap();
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
    assert_eq!(callbacks, input.expected_arrow_callbacks.unwrap_or(15));
    // Owner-action and net-arrow cases exercise source-loaded missions only.
    if !exported {
        run_owner_action_cases(&input);
        run_net_arrow_cases(&input);
    }
}

// Exercise the installed owner VM through the action-change dispatcher.
// Fixture-installed orders isolate callback causality; this is not a complete gameplay input replay.
fn patch_animation_snapshot(engine: &Engine, index: usize) -> serde_json::Value {
    let patch = &engine.patches()[index];
    let handle = engine
        .scripts
        .mission
        .as_ref()
        .expect("mission VM")
        .bindings
        .patch_animation_entities[index]
        .expect("source patch animation entity");
    let entity_id = engine
        .entity_id_for_actor_handle(handle)
        .expect("source patch FX owner");
    let entity = engine.inner.ent(entity_id);
    let sprite = entity.sprite();
    serde_json::json!({"applied":patch.applied,"in_transition":patch.in_transition,"active":patch.active,"fx_active":entity.element_data().active,"row":sprite.current_row,"frame":sprite.current_frame,"counter":sprite.frame_count,"last_action":sprite.last_action as u32})
}
fn run_owner_action_cases(input: &Manifest) {
    let mut traces = Vec::new();
    for case in &input.owner_action_cases {
        let row = input
            .missions
            .iter()
            .find(|r| r.name == case.mission)
            .expect("case mission fixture");
        let (mut engine, assets) = construct(input, row, true, false);
        let owners: Vec<_> = engine
            .world
            .entities
            .actors()
            .filter(|(_, e)| {
                e.actor_data()
                    .is_some_and(|a| a.script_class == case.owner_script)
            })
            .map(|(id, _)| id)
            .collect();
        assert_eq!(
            owners.len(),
            1,
            "{} must resolve one actually instantiated owner",
            case.id
        );
        let owner: crate::element::EntityId = owners[0].into();
        let handle = crate::natives::ScriptHandleCodec::actor_handle(owner);
        assert!(
            engine
                .scripts
                .mission
                .as_ref()
                .unwrap()
                .has_script_vm(crate::engine::ScriptVmKey::Actor(handle))
        );
        let mut steps = Vec::new();
        for step in &case.steps {
            let before: Vec<_> = engine
                .patches()
                .iter()
                .map(|p| (p.applied, p.in_transition))
                .collect();
            let animation_before = patch_animation_snapshot(&engine, case.runtime_patch);
            if let Some(expected) = step.expect_in_transition_before {
                assert_eq!(
                    engine.patches()[case.runtime_patch].in_transition,
                    expected,
                    "repeat must occur in requested phase"
                );
            }
            let action =
                crate::order::OrderType::try_from(step.action).expect("valid fixture action");
            let old = crate::order::OrderType::try_from(step.old_action)
                .expect("valid fixture old action");
            engine
                .inner
                .ent_mut(owner)
                .actor_data_mut()
                .expect("owner actor")
                .old_action = old;
            let mut element = crate::sequence::SequenceElement::new(
                1,
                crate::element::Command::Wait,
                Some(owner),
            );
            element.priority = crate::sequence::SequencePriority::Wait;
            element
                .orders
                .push_back(crate::order::Order::test_new(action, 0.0, 0.0));
            let sequence = engine.inner.orders.sequence_manager.insert_element(element);
            engine
                .inner
                .orders
                .sequence_manager
                .start_sequence_level(sequence);
            engine
                .inner
                .select_sequence_element(owner, Some((sequence, 0)));
            engine.inner.t_element_in_progress(&assets, sequence, 0);
            engine.inner.with_simulation_context(|inner, sim| {
                inner.dispatch_actor_action_change_for(TickCtx::new(sim, &assets), owner);
            });
            let after: Vec<_> = engine
                .patches()
                .iter()
                .map(|p| (p.applied, p.in_transition))
                .collect();
            let animation_after = patch_animation_snapshot(&engine, case.runtime_patch);
            let changed: Vec<_> = before
                .iter()
                .zip(&after)
                .enumerate()
                .filter_map(|(i, (a, b))| (a != b).then_some(i))
                .collect();
            if step.expect_new_patch {
                assert_eq!(
                    changed,
                    vec![case.runtime_patch],
                    "{} unexpected patch emitted by installed owner VM",
                    case.id
                );
                assert!(after[case.runtime_patch].0 || after[case.runtime_patch].1);
            } else {
                assert!(
                    changed.is_empty(),
                    "negative/repeated owner callback changed another patch"
                );
                assert_eq!(
                    animation_after, animation_before,
                    "negative/repeated action reset FX phase, frame or counter"
                );
            }
            let mut ticks = Vec::new();
            for tick in 0..=step.advance_ticks {
                ticks.push(serde_json::json!({"tick_after_callback":tick,"patch":patch_animation_snapshot(&engine,case.runtime_patch)}));
                if tick < step.advance_ticks {
                    engine
                        .advance_frame_without_hash(&assets, SimulationFrameInput::default())
                        .unwrap();
                }
            }
            if step.expect_terminal_after {
                assert!(
                    engine.patches()[case.runtime_patch].applied
                        && !engine.patches()[case.runtime_patch].in_transition
                );
            }
            steps.push(serde_json::json!({"action":step.action,"old_action":step.old_action,"changed_patches":changed,"animation_before":animation_before,"animation_after":animation_after,"ticks":ticks}));
        }
        traces.push(serde_json::json!({"case":case.id,"mission":case.mission,"owner_script":case.owner_script,"owner_handle":handle,"runtime_patch":case.runtime_patch,"steps":steps}));
    }
    if !traces.is_empty() {
        let path = std::env::var_os("ROBIN_NATIVE_MISSION_PROOF_TRACE")
            .expect("set owner trace output path");
        fs::write(
            path,
            serde_json::to_vec_pretty(
                &serde_json::json!({"status":"PASS_PRODUCTION_OWNER_SCB","cases":traces}),
            )
            .unwrap(),
        )
        .unwrap();
    }
}

fn run_net_arrow_cases(input: &Manifest) {
    let mut traces = Vec::new();
    for case in &input.net_arrow_cases {
        let row = input
            .missions
            .iter()
            .find(|r| r.name == case.mission)
            .expect("net mission fixture");
        let (mut engine, assets) = construct(input, row, true, false);
        // Resolve actually loaded target identities; authored GetActorScript indices are not runtime entity IDs.
        let owners: Vec<_> = engine
            .world
            .entities
            .targets()
            .filter(|(_, t)| t.target.script_class == case.owner_script)
            .map(|(id, _)| id)
            .collect();
        let bows: Vec<_> = engine
            .world
            .entities
            .targets()
            .filter(|(_, t)| t.target.script_class == case.bow_script)
            .map(|(id, _)| id)
            .collect();
        assert_eq!(
            owners.len(),
            1,
            "source net owner class must resolve uniquely"
        );
        assert_eq!(bows.len(), 1, "source bow class must resolve uniquely");
        let owner: crate::element::EntityId = owners[0].into();
        let target: crate::element::EntityId = bows[0].into();
        let pc = engine
            .world
            .entities
            .actors()
            .find(|(_, e)| e.is_pc())
            .map(|(id, _)| id)
            .expect("authored PC");
        assert!(
            engine
                .inner
                .ent(owner)
                .sprite()
                .frame_profile_name
                .to_lowercase()
                .contains("trap"),
            "net owner source profile"
        );
        assert!(case.global_index < engine.scripts.globals.len());
        engine.inner.scripts.globals[case.global_index] = case.global_value;
        let selected = if case.occupied {
            case.occupied_patch
        } else {
            case.empty_patch
        };
        let unselected = if case.occupied {
            case.empty_patch
        } else {
            case.occupied_patch
        };
        let other_before = patch_animation_snapshot(&engine, unselected);
        let registration_ground = patch_animation_snapshot(&engine, case.ground_patch);
        let registration_body = patch_animation_snapshot(&engine, selected);
        let mut element = crate::sequence::SequenceElement::new(
            1,
            crate::element::Command::ActivateArrow,
            Some(target),
        );
        element.data = crate::sequence::SequenceElementData::Interaction {
            antagonist: Some(pc.into()),
        };
        engine.inner.with_simulation_context(|inner, sim| {
            inner.launch_element(TickCtx::new(sim, &assets), element)
        });
        assert_eq!(
            patch_animation_snapshot(&engine, unselected),
            other_before,
            "wrong net outcome activated"
        );
        assert_eq!(
            patch_animation_snapshot(&engine, case.ground_patch),
            registration_ground,
            "queued activation changed ground before dispatch"
        );
        assert_eq!(
            patch_animation_snapshot(&engine, selected),
            registration_body,
            "queued activation changed body before dispatch"
        );
        engine
            .advance_frame_without_hash(&assets, SimulationFrameInput::default())
            .unwrap();
        assert_eq!(
            patch_animation_snapshot(&engine, unselected),
            other_before,
            "wrong net outcome activated at dispatch"
        );
        for index in [case.ground_patch, selected] {
            assert!(
                engine.patches()[index].applied || engine.patches()[index].in_transition,
                "net callback did not emit companion patch"
            );
        }
        let mut samples = Vec::new();
        let mut action160_seen = false;
        for tick in 0..=case.sample_ticks {
            let owner_entity = engine.inner.ent(owner);
            let sprite = owner_entity.sprite();
            let target_progression = match owner_entity {
                crate::element::Entity::Target(target) => Some(target.target.progression),
                _ => None,
            };
            let row160 = sprite.row_for_action(crate::order::OrderType::try_from(160u32).unwrap());
            action160_seen |= row160 == Some(sprite.current_row);
            samples.push(serde_json::json!({"tick_after_registration":tick+1,"tick_after_dispatch":tick,"owner":{"row":sprite.current_row,"frame":sprite.current_frame,"counter":sprite.frame_count,"last_action":sprite.last_action as u32,"active":owner_entity.element_data().active,"target_progression":target_progression,"action160_row":row160},"ground":patch_animation_snapshot(&engine,case.ground_patch),"body":patch_animation_snapshot(&engine,selected)}));
            if tick < case.sample_ticks {
                engine
                    .advance_frame_without_hash(&assets, SimulationFrameInput::default())
                    .unwrap();
            }
        }
        if case.require_owner_action_row {
            assert!(action160_seen, "mapped owner action160 never observed");
        }
        for index in [case.ground_patch, selected] {
            assert!(
                engine.patches()[index].applied && !engine.patches()[index].in_transition,
                "companion endpoint not reached"
            );
        }
        assert_eq!(
            patch_animation_snapshot(&engine, unselected),
            other_before,
            "unselected net outcome changed during sampled ticks"
        );
        traces.push(serde_json::json!({"case":case.id,"mission":case.mission,"occupied":case.occupied,"owner_action160_row_observed":action160_seen,"source_owner_index":case.owner_actor_index,"source_bow_index":case.bow_actor_index,"runtime_owner_handle":crate::natives::ScriptHandleCodec::actor_handle(owner),"runtime_bow_handle":crate::natives::ScriptHandleCodec::actor_handle(target),"samples":samples}));
    }
    if !traces.is_empty() {
        let path =
            std::env::var_os("ROBIN_NATIVE_NET_PROOF_TRACE").expect("set net trace output path");
        fs::write(
            path,
            serde_json::to_vec_pretty(
                &serde_json::json!({"status":"PASS_PRODUCTION_NET_ARROW_SCB","cases":traces}),
            )
            .unwrap(),
        )
        .unwrap();
    }
}
