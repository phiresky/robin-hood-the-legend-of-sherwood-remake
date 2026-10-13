//! Opt-in execution of pinned mission data through the production loader and SCB VM.
//! Set ROBIN_NATIVE_MISSION_PROOF_MANIFEST to an external, hash-pinned fixture manifest.
//! This fixture never substitutes extracted callback events for bytecode execution.

use super::*;
use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};
use std::{fs, path::PathBuf, sync::Arc};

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
    program_binary: Pin,
    background_dimensions: [u32; 2],
}
#[derive(Serialize, Deserialize)]
struct Manifest {
    #[serde(default)]
    gang: Option<String>,
    binary_data_root: PathBuf,
    profiles: Pin,
    menu: Pin,
    bindings: Pin,
    rhs_pins: Vec<Pin>,
    background_pins: Vec<Pin>,
    missions: Vec<Mission>,
    #[serde(default)]
    route: Option<Pin>,
}
fn construct(input: &Manifest, row: &Mission, script_enabled: bool) -> (Engine, LevelAssets) {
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
    if input.gang.is_some() || row.name == "Tac21_FoB_EC" {
        // This mission's first three slots require Stun, Carry, and Tie.
        // Exercise the supported RJS launch option, not campaign/HQ progression.
        campaign.create_gang_from_pcs_with_file_exists(
            input.gang.as_deref().unwrap_or("RJS"),
            &profiles,
            crate::player_profile::DifficultyLevel::Medium,
            |path| files.try_exists(path).expect("character resource lookup"),
        );
        assert_eq!(
            campaign.gang_indices.len(),
            input.gang.as_deref().unwrap_or("RJS").len()
        );
    }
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
    let loaded = crate::level_data::LoadedLevel {
        proto: row.proto.json(),
        mission: row.mission.json(),
        diplomacy: None,
    };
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

#[test]
#[ignore = "requires pinned mission fixtures and shared resource admission"]
fn pinned_croisement02_startup_state_trace() {
    use std::io::Write;
    let path = std::env::var_os("ROBIN_NATIVE_MISSION_PROOF_MANIFEST").expect("fixture manifest");
    let input: Manifest = serde_json::from_slice(&fs::read(path).unwrap()).unwrap();
    for pin in input.rhs_pins.iter().chain(&input.background_pins) {
        pin.bytes();
    }
    input.bindings.bytes();
    let selected = std::env::var("ROBIN_STATE_TRACE_MISSION").expect("one mission per process");
    let row = input
        .missions
        .iter()
        .find(|m| m.name == selected)
        .expect("pinned mission");
    row.program_binary.bytes();
    let (mut engine, assets) = construct(&input, row, true);
    let (owners, patches): (&[usize], &[usize]) = match selected.as_str() {
        "Emb05_FoB_MP" => (&[31, 32, 33], &[22]),
        "Emb09_FoB_JMS" => (&[17, 18], &[]),
        "Tac19_FoB_EC" => (&[21, 22, 23], &[18]),
        "Tac02_FoB_EC" => (&[], &[8, 25]),
        "Tac06_FoB_EC" => (&[], &[4]),
        _ => panic!("unsupported scoped mission"),
    };
    let out = std::env::var_os("ROBIN_STATE_TRACE_OUTPUT").expect("output");
    let mut output = fs::File::create(out).unwrap();
    for tick in 0..=700 {
        let sprite = |id| {
            let e = engine.inner.ent(id);
            let s = e.sprite();
            serde_json::json!({"entity":id,"runtime_index":e.element_data().index_in_elements_list,"active":e.is_active(),"row":s.current_row,"frame":s.current_frame,"count":s.frame_count,"last_action":format!("{:?}",s.last_action)})
        };
        let owner_rows:Vec<_> = owners.iter().map(|&i|serde_json::json!({"source_index":i,"sprite":sprite(engine.entity_id_for_index((i + match selected.as_str() { "Emb05_FoB_MP" => 85, "Emb09_FoB_JMS" => 78, "Tac19_FoB_EC" => 75, _ => panic!("owner mapping") }) as u32).expect("authored owner runtime index"))})).collect();
        let patch_rows:Vec<_> = patches.iter().map(|&i| {
            let runtime = assets.entities.legacy_proto_patch_count + i;
            let p = &engine.patches()[runtime];
            let state = assets.entities.patch_animation_entities[runtime].map(|h|sprite(engine.inner.entity_id_for_actor_handle(h).expect("patch actor")));
            serde_json::json!({"source_index":i,"runtime_index":runtime,"applied":p.applied,"in_transition":p.in_transition,"active":p.active,"sprite":state})
        }).collect();
        writeln!(output,"{}",serde_json::json!({"mission":selected,"tick":tick,"engine_frame":engine.inner.control.frame_counter,"user_locked":engine.inner.players.user_locked,"owners":owner_rows,"patches":patch_rows})).unwrap();
        if tick < 700 {
            engine
                .advance_frame_without_hash(
                    &assets,
                    if tick == 0 {
                        SimulationFrameInput::default().with_post_initialize(true)
                    } else {
                        SimulationFrameInput::default()
                    },
                )
                .unwrap();
        }
    }
}
