//! Native (desktop and Android) startup hooks.

use std::path::Path;

use robin_engine::profiles as engine_profiles;
use robin_engine::sbfile::SbFileSystem;

use crate::host::ApplicationContext;
use crate::main_entry::init::{InitError, MODS_DIR, resolve_install_resource_dir};
use crate::main_entry::launch::{MissionContent, MissionRequest};

#[cfg(target_os = "android")]
mod android;
#[cfg(not(target_os = "android"))]
mod desktop;

#[cfg(target_os = "android")]
pub use android::setup_data_dir;
#[cfg(not(target_os = "android"))]
pub use desktop::setup_data_dir;

/// Resolve the repository/install `mods/` directory whose subdirectories
/// are auto-mounted as overlay datadirs.  `None` when the installation
/// ships no such directory.  Also scanned by the Custom Missions picker
/// so overlay-shipped mods (hackable levels) can carry a `details.json`.
pub fn overlay_mods_dir() -> Option<std::path::PathBuf> {
    resolve_install_resource_dir(None, MODS_DIR)
}

fn configured_data_dir(explicit: Option<&Path>, environment: Option<String>) -> Option<String> {
    explicit
        .map(|dir| dir.to_string_lossy().into_owned())
        .or_else(|| environment.filter(|dir| !dir.is_empty()))
}

fn install_primary_data_dir(files: &SbFileSystem, path: String) -> Result<(), InitError> {
    crate::diagnostic_context::selected_datadir(&path);
    files
        .set_primary_path(&path)
        .map_err(|status| InitError::DataDirectoryInstall { path, status })
}

#[cfg(test)]
#[test]
fn explicit_datadir_precedes_environment_without_hiding_an_empty_override() {
    assert_eq!(
        configured_data_dir(Some(Path::new("explicit")), Some("environment".into())),
        Some("explicit".into())
    );
    assert_eq!(
        configured_data_dir(Some(Path::new("")), Some("environment".into())),
        Some(String::new())
    );
    assert_eq!(configured_data_dir(None, Some(String::new())), None);
    assert_eq!(configured_data_dir(None, None), None);
    assert_eq!(
        configured_data_dir(None, Some("environment".into())),
        Some("environment".into())
    );
}

/// A forced mission may supply a loose or overlay level without a campaign
/// profile. Reject a missing basename before synthesizing a profile and trying
/// to load an unrelated, guessed proto-level.
fn check_direct_mission(
    name: &str,
    profiles: &engine_profiles::ProfileManager,
    files: &SbFileSystem,
    directory: &str,
) -> Result<(), crate::main_entry::LaunchError> {
    use crate::main_entry::LaunchError;
    if profiles
        .missions
        .iter()
        .any(|m| m.mission_filename.eq_ignore_ascii_case(name))
    {
        return Ok(());
    }
    for path in [
        robin_engine::level_data::hackable_level_descriptor_path(name),
        format!("{directory}/{name}.rhm"),
    ] {
        if files
            .try_exists(&path)
            .map_err(|status| LaunchError::content(format!("probe {path}: {status}")))?
        {
            return Ok(());
        }
    }
    let prefix = name.to_ascii_lowercase();
    let matches: Vec<_> = profiles
        .missions
        .iter()
        .map(|m| m.mission_filename.as_str())
        .filter(|candidate| candidate.to_ascii_lowercase().starts_with(&prefix))
        .collect();
    let hint = if matches.is_empty() {
        "Check the selected data directory and installed mods.".to_owned()
    } else {
        format!(
            "Use an exact mission name. Matching missions: {}",
            matches.join(", ")
        )
    };
    Err(LaunchError::arguments(format!(
        "Unknown --mission `{name}`. {hint}"
    )))
}

#[test]
fn direct_mission_rejects_ambiguous_prefix_but_accepts_unlisted_levels() {
    let dir = tempfile::tempdir().unwrap();
    let files = SbFileSystem::new(std::sync::Arc::new(robin_util::asset_fs::AssetVfs::new()));
    files
        .set_primary_path(dir.path().to_str().unwrap())
        .unwrap();
    let mut profiles = engine_profiles::ProfileManager::default();
    for name in ["Emb01_FoA_EC", "Emb02_FoC_MK", "H01_Lin_VL"] {
        profiles.missions.push(engine_profiles::MissionProfile {
            mission_filename: name.to_owned(),
            ..Default::default()
        });
    }
    let check = |name| check_direct_mission(name, &profiles, &files, "CustomLevels");
    let error = check("emb").unwrap_err();
    assert!(error.is_launch_choice_error());
    assert!(error.to_string().contains("Emb01_FoA_EC, Emb02_FoC_MK"));
    assert!(!error.to_string().contains("H01_Lin_VL"));
    check("emb01_foa_ec").unwrap();
    assert!(check("CastDrill").is_err());
    std::fs::create_dir(dir.path().join("CustomLevels")).unwrap();
    std::fs::write(dir.path().join("CustomLevels/Loose.rhm"), b"level").unwrap();
    std::fs::create_dir_all(dir.path().join("Data/Levels")).unwrap();
    std::fs::write(dir.path().join("Data/Levels/CastDrill.level.json"), b"{}").unwrap();
    check("Loose").unwrap();
    check("CastDrill").unwrap();
}

/// Admit a direct mission or custom archive before profile selection.
pub fn prepare_direct_custom_mission_args(
    request: MissionRequest,
    profiles: &engine_profiles::ProfileManager,
    application_context: &ApplicationContext,
) -> Result<MissionRequest, crate::main_entry::LaunchError> {
    use crate::main_entry::LaunchError;
    let Some(archive) = request.content.custom_mission.as_deref() else {
        if let Some(name) = request.config.cli.mission.as_deref()
            && !application_context
                .shipping()
                .map_err(LaunchError::application)?
                .is_some_and(|data| data.has_mission(name))
        {
            check_direct_mission(
                name,
                profiles,
                application_context
                    .preparation_files()
                    .map_err(LaunchError::application)?,
                &application_context.options().level_directory,
            )?;
        }
        return Ok(request);
    };
    let cli = &request.config.cli;
    let mission = cli.mission.as_deref().ok_or_else(|| {
        LaunchError::arguments(
            "--custom-mission requires --mission even when arguments bypass clap",
        )
    })?;
    let map = cli
        .proto
        .clone()
        .or_else(|| {
            profiles
                .missions
                .iter()
                .find(|profile| profile.mission_filename.eq_ignore_ascii_case(mission))
                .map(|profile| profile.proto_level_filename.clone())
        })
        .unwrap_or_else(|| mission.to_owned());

    let prepared = crate::mission_asset_launch::prepare_direct_custom_mission(
        application_context,
        archive,
        mission,
        &map,
        cli.custom_mission_entry.as_deref(),
    )
    // TODO(10/F11): leaf returns String (custom-mission archive admission).
    .map_err(|error| LaunchError::content(format!("--custom-mission: {error}")))?;

    if prepared.spellforge_package.is_some() {
        return Err(LaunchError::arguments(
            "--custom-mission accepts vanilla archives only; launch Spellforge content from the Custom Missions menu",
        ));
    }
    // The archive path stays part of the launch; the admitted lease joins it.
    let content = MissionContent {
        resolved_mission_assets: Some(prepared.resolved),
        ..request.content
    };
    Ok(MissionRequest { content, ..request })
}
