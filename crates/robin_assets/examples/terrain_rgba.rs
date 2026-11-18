//! Decode a map background (`Levels/<Ambiance>/<Map>.map`) through the engine's
//! terrain loader and write it as raw RGBA8888 for offline tools.
//!
//! Output layout: little-endian u32 width, u32 height, then width*height*4 bytes.
//!
//!   cargo run -p robin_assets --example terrain_rgba -- <input.map> <output.rgba>

use anyhow::{Context, Result};
use robin_assets::picture::Picture;
use std::{io::Write, path::PathBuf};

#[derive(clap::Parser)]
struct Args {
    input: PathBuf,
    output: PathBuf,
}

fn main() -> Result<()> {
    let args = <Args as clap::Parser>::parse();
    let bytes =
        std::fs::read(&args.input).with_context(|| format!("read {}", args.input.display()))?;
    let picture = Picture::load_terrain_from_bytes(&bytes)
        .with_context(|| format!("decode terrain {}", args.input.display()))?;
    let rgba = picture.to_rgba8888(None);
    let mut out = std::fs::File::create(&args.output)
        .with_context(|| format!("create {}", args.output.display()))?;
    out.write_all(&u32::from(picture.width).to_le_bytes())?;
    out.write_all(&u32::from(picture.height).to_le_bytes())?;
    out.write_all(&rgba)?;
    Ok(())
}
