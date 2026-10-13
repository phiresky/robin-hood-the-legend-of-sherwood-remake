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
    let mut engine = Engine::new(EngineArgs {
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
    // Cross the same one-shot startup boundary as the first host frame.
    // Default frame inputs deliberately omit PostInitialize.
    engine
        .advance_frame_without_hash(
            &assets,
            SimulationFrameInput::default().with_post_initialize(script_enabled),
        )
        .unwrap();
    (engine, assets)
}

fn net_snapshot(engine: &Engine, assets: &LevelAssets, owner: u32) -> serde_json::Value {
    let sprite_state = |id| {
        let entity = engine.inner.ent(id);
        let s = entity.sprite();
        serde_json::json!({"active":entity.is_active(),"row":s.current_row,"frame":s.current_frame,"count":s.frame_count,"last_action":format!("{:?}",s.last_action)})
    };
    let owner_id = engine.entity_id_for_index(owner).expect("net owner");
    let patches: Vec<_> = [6usize, 7, 8].into_iter().map(|i| {
        let p = &engine.patches()[i];
        let handle = assets.entities.patch_animation_entities[i].expect("authored patch FX");
        let id = engine.inner.entity_id_for_actor_handle(handle).expect("patch FX entity");
        serde_json::json!({"index":i,"applied":p.applied,"in_transition":p.in_transition,"active":p.active,"sprite":sprite_state(id)})
    }).collect();
    serde_json::json!({"engine_frame":engine.inner.control.frame_counter,"user_locked":engine.inner.players.user_locked,"global1":engine.inner.scripts.globals[1],"owner":sprite_state(owner_id),"patches":patches})
}

#[test]
#[ignore = "requires pinned mission fixtures and shared resource admission"]
fn pinned_croisement01_net_real_arrow_trace() {
    use crate::player_command::PlayerCommand as C;
    let path = std::env::var_os("ROBIN_NATIVE_MISSION_PROOF_MANIFEST").expect("fixture manifest");
    let input: Manifest = serde_json::from_slice(&fs::read(path).unwrap()).unwrap();
    for pin in input.rhs_pins.iter().chain(&input.background_pins) {
        pin.bytes();
    }
    let selected = std::env::var("ROBIN_NET_TRACE_MISSION").expect("one mission per process");
    let row = input
        .missions
        .iter()
        .find(|r| r.name == selected)
        .expect("mission fixture");
    row.program_binary.bytes();
    let (owner, bow) = match selected.as_str() {
        "Emb01_FoA_EC" => (59, 66),
        "Emb04_FoA_MP" => (66, 74),
        "Emb08_FoA_JMS" => (56, 61),
        "Tac01_FoA_MP" => (87, 92),
        "Tac04_FoA_EC" => (65, 70),
        "Tac18_FoA_EC" => (66, 74),
        _ => panic!("unexpected mission"),
    };
    let (mut engine, assets) = construct(&input, row, true);
    let mut opening = Vec::new();
    for tick in 0..6000 {
        opening.push((tick, engine.inner.players.user_locked));
        if tick >= 8 && !engine.inner.players.user_locked {
            break;
        }
        engine
            .advance_frame_without_hash(&assets, SimulationFrameInput::default())
            .unwrap();
    }
    eprintln!("opening end {:?}", opening.last());
    assert!(
        !engine.inner.players.user_locked,
        "authored opening did not unlock control"
    );

    let target = engine.entity_id_for_index(bow).expect("bow target");
    let shooter = engine
        .world
        .entities
        .actors()
        .find(|(_, e)| {
            e.is_active()
                && e.pc_data().is_some_and(|p| {
                    p.playable
                        && assets
                            .profile_manager
                            .get_character(p.profile_index)
                            .unwrap()
                            .profile_name
                            == "Robin des bois"
                })
        })
        .map(|(id, _)| id)
        .expect("authored Robin player");
    eprintln!(
        "shooter position={:?}, eligibility={:?}",
        engine.inner.ent(shooter).element_data().position_map(),
        engine
            .inner
            .can_shoot_with_bow_at(&assets, shooter.into(), target)
    );
    let goal = match engine.inner.ent(target) {
        crate::element::Entity::Target(t) => t.target.action_position,
        _ => panic!("arrow target type"),
    };
    if engine
        .inner
        .can_shoot_with_bow_at(&assets, shooter.into(), target)
        .0
        != crate::engine::input::BowTarget::Valid
    {
        engine
            .advance_frame_without_hash(
                &assets,
                SimulationFrameInput::new(vec![
                    C::SelectPc {
                        pc_id: shooter.into(),
                        append: false,
                    }
                    .into(),
                    C::GroupMove {
                        actors: vec![shooter.into()],
                        destination: goal,
                        running: false,
                        show_marker: false,
                        goal_override: None,
                        goal_sector_index_override: None,
                        door_route_override: None,
                        recorded_gate_routes: vec![],
                        recorded_failed_gate_routes: vec![],
                    }
                    .into(),
                ]),
            )
            .unwrap();
        let mut route = Vec::new();
        for tick in 0..6000 {
            let pos = engine.inner.ent(shooter).element_data().position_map();
            let eligible = engine
                .inner
                .can_shoot_with_bow_at(&assets, shooter.into(), target);
            route.push(serde_json::json!({"tick":tick,"position":pos,"eligibility":format!("{eligible:?}"),"life":engine.inner.ent(shooter).pc_data().unwrap().life_points,"action":format!("{:?}",engine.inner.ent(shooter).sprite().last_action)}));
            if eligible.0 == crate::engine::input::BowTarget::Valid {
                break;
            }
            if engine.inner.ent(shooter).pc_data().unwrap().life_points <= 0 {
                break;
            }
            engine
                .advance_frame_without_hash(&assets, SimulationFrameInput::default())
                .unwrap();
        }
        let output = PathBuf::from(std::env::var_os("ROBIN_NET_TRACE_OUTPUT").unwrap());
        fs::write(
            output.with_extension("route.json"),
            serde_json::to_vec_pretty(&route).unwrap(),
        )
        .unwrap();
        assert_eq!(
            engine
                .inner
                .can_shoot_with_bow_at(&assets, shooter.into(), target)
                .0,
            crate::engine::input::BowTarget::Valid,
            "ordinary approach must reach valid bow position"
        );
        engine
            .advance_frame_without_hash(
                &assets,
                SimulationFrameInput::new(vec![
                    C::StopPc {
                        pc_id: shooter.into(),
                    }
                    .into(),
                ]),
            )
            .unwrap();
    }
    let ammo_before = engine.inner.get_bow_ammo_count(shooter.into());
    let mut samples = vec![net_snapshot(&engine, &assets, owner)];
    engine
        .advance_frame_without_hash(
            &assets,
            SimulationFrameInput::new(vec![
                C::SelectPc {
                    pc_id: shooter.into(),
                    append: false,
                }
                .into(),
                C::SelectResolvedAction {
                    pc_id: shooter.into(),
                    action: crate::profiles::Action::Bow,
                }
                .into(),
            ]),
        )
        .unwrap();
    samples.push(net_snapshot(&engine, &assets, owner));
    engine
        .advance_frame_without_hash(
            &assets,
            SimulationFrameInput::new(vec![
                C::LaunchInteraction {
                    actor: shooter.into(),
                    target,
                    command: crate::element::Command::ShootBow,
                    running: false,
                }
                .into(),
            ]),
        )
        .unwrap();
    let mut settled = 0;
    for _ in 0..1800 {
        let mut sample = net_snapshot(&engine, &assets, owner);
        sample["shooter"] = serde_json::json!({"position":engine.inner.ent(shooter).element_data().position_map(),"active":engine.inner.ent(shooter).is_active(),"last_action":format!("{:?}",engine.inner.ent(shooter).sprite().last_action),"eligibility":format!("{:?}",engine.inner.can_shoot_with_bow_at(&assets,shooter.into(),target))});
        samples.push(sample);
        if engine.patches()[6].applied
            && !engine.patches()[6].in_transition
            && [7, 8]
                .into_iter()
                .any(|i| engine.patches()[i].applied && !engine.patches()[i].in_transition)
        {
            settled += 1;
        } else {
            settled = 0;
        }
        if settled >= 64 {
            break;
        }
        engine
            .advance_frame_without_hash(&assets, SimulationFrameInput::default())
            .unwrap();
    }
    let result = serde_json::json!({"mission":selected,"owner":owner,"bow":bow,"ammo_before":ammo_before,"ammo_after":engine.inner.get_bow_ammo_count(shooter.into()),"settled_samples":settled,"samples":samples,"scope":"Actual production PC arrow input and per-simulation-frame owner/patch FX states. No raw intra-frame Apply dispatch ordering claim; no injected branch/global/actor state."});
    fs::write(
        std::env::var_os("ROBIN_NET_TRACE_OUTPUT").expect("private output"),
        serde_json::to_vec_pretty(&result).unwrap(),
    )
    .unwrap();
    assert!(
        settled >= 64,
        "actual arrow did not settle net; retained diagnostic trace"
    );
    assert!(
        engine.inner.get_bow_ammo_count(shooter.into()) < ammo_before,
        "must expend real arrow"
    );
}
