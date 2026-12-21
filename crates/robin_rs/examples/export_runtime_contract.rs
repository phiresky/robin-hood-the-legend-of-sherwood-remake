//! Generate or check packaging metadata using compiled engine constants.
use anyhow::Context;
use robin_assets::shipping_datadir::{ShippingDatadir, ShippingMission, decode_mission_compressed};
use robin_rs::runtime_contract::RuntimeContract;
use std::path::PathBuf;

#[derive(clap::Parser, serde::Serialize, serde::Deserialize)]
struct Args {
    #[arg(long, conflicts_with = "check")]
    write: Option<PathBuf>,
    #[arg(long)]
    check: Option<PathBuf>,
    /// Decode the staged browser demo with this runtime's mission layout.
    #[arg(long, requires = "check")]
    demo: Option<PathBuf>,
}

// Matching boot headers alone cannot detect a changed nested bitcode field.
fn check_demo(path: &std::path::Path) -> anyhow::Result<()> {
    let datadir = ShippingDatadir::load_from_file(path)?;
    let mission = "Dem_Lei_MP";
    let reference = datadir
        .mission_ref(mission)
        .context("missing Leicester demo mission")?;
    let mut payload = ShippingMission::default();
    for file in &reference.files {
        let path = datadir.source_file_path(file)?;
        let bytes = std::fs::read(&path).with_context(|| format!("read {}", path.display()))?;
        let part = decode_mission_compressed(&bytes).with_context(|| {
            format!(
                "incompatible demo file {}, regenerate the demo with this runtime",
                path.display()
            )
        })?;
        payload.merge_part(part)?;
    }
    anyhow::ensure!(
        payload.levels.contains_key(mission),
        "missing level for {mission}"
    );
    Ok(())
}

fn main() -> anyhow::Result<()> {
    let args = <Args as clap::Parser>::parse();
    let serialized = format!(
        "{}\n",
        serde_json::to_string_pretty(&RuntimeContract::current())?
    );
    if let Some(path) = args.write {
        std::fs::write(path, serialized)?;
    } else if let Some(path) = args.check {
        let actual: RuntimeContract = serde_json::from_slice(&std::fs::read(&path)?)?;
        anyhow::ensure!(
            actual == RuntimeContract::current(),
            "{} is stale; run export_runtime_contract --write {}",
            path.display(),
            path.display()
        );
        if let Some(demo) = args.demo {
            check_demo(&demo)?;
        }
    } else {
        print!("{serialized}");
    }
    Ok(())
}
