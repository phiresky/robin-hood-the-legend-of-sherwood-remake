# Bake campaign sprites and package the mod

Run the scripts from a scratch directory with a `models/` subdirectory of
trusted campaign GLBs. Use a case-sensitive filesystem. The scripts need the
unpacked GOG game data, Python with the campaign export dependencies, Linux,
and g++ with C++17 and OpenMP. Start from the repository root.

```sh
tools="$PWD/scripts/sprite_trace/campaign"
export CAST_DATA="$PWD/datadirs/fullgame_gog_hackable/Data"
cd output/cast
python "$tools/fastbake.py" RobinTown --threads 4 --output trial
```

The baker compiles the CPU renderer once per invocation in a temporary
directory. Each pose produces 16 projected views with keyed shadows. The
canvas grows for tall poses, including carried characters. Frames sharing
a pose or identical pixels reuse artwork. The native manifest still drives
each direction's timing, travel, sounds and events. Use `--height` for a
specific standing height in pixels. The default comes from each character's
height or an explicit per-hero or mounted setting.

For the whole campaign, allow several GB for cropped frames and another
2 GB for the archive. Choose a fresh bank directory and ZIP name. From the
same working directory, run

```sh
python "$tools/fastbake.py" all --output banks
python "$tools/campaignpack.py" --banks banks
python "$tools/campaignpack.py" --banks banks --build Campaign.zip
```

The second command checks the 83 banks and decodes each referenced PNG.
Building repeats the checks, streams files into a temporary ZIP, verifies
CRC checksums and publishes the archive beside that temporary directory.
The packer targets the 102-profile GOG roster with 906,608 frame entries.
The sheriff banks share artwork, with a filename patch for the civilian
profile to avoid case-insensitive collisions. The default input folder
`fastcompact/` also supports the earlier separate `repaired/` Robin bank
when Robin is absent. Fresh bakes render Robin and each palette variant
directly from their GLBs, so pixels can differ from earlier builds.

Place the closed ZIP in `mods/` and start `CastDrill` to check the six
heroes. The overlay replaces sprites throughout the campaign. Move the
archive back out to disable it.

## Compare sprite rendering

The default `--style sharp` reduces ambient fill, uses a stronger overhead
light with small highlights, samples one finer mip where available, and
restores local contrast after the 2× supersampling resolve. The detail
pass darkens silhouette pixels without extending their coverage. It excludes
both keyed colors so shadow and transparency stay separate from the model.

To isolate the changes, bake the same GLB at the same height into separate
folders. The four settings below select the previous software renderer,
lighting alone, finer texture and edge filtering alone, and both together.

```sh
for style in baseline light detail sharp; do
  python "$tools/fastbake.py" RobinHood --style "$style" --output "study/$style"
done
```

Compare matching actions, directions and frame indices at native resolution
and at 5× nearest-neighbor enlargement. Resolve frame filenames through each
manifest because deduplication can change their numbering. Look for readable
edges on narrow props and watch adjacent frames for flickering highlights.

### Hidden actors

The overlay uses the original leaf pile for `WaitingHidden` in all 16
directions. The pile covers the entire actor. The packer retains its original
offsets and keyed colors. The GLB and the silhouette audit show the underlying
pose without the foliage. Entry and exit transitions still use the rig.

## Lift midtones on a finished overlay

To brighten dark costumes without baking again, run this from the same
directory with libpng development headers and g++ available.

```sh
python "$tools/lift.py" Campaign.zip Campaign-lit.zip --jobs 6 --lift 0.18
```

This creates a separate ZIP and refuses to replace an existing destination.
The batch pass transforms only RGB frame PNGs under campaign sprite banks.
Manifest contents, level assets and all other payloads are copied unchanged.
The source archive must be trusted. The curve lifts middle gray by about
18 percent, rolls off toward the black and white endpoints, and reserves
the exact green transparency and blue shadow keys. To use the same curve
when building a subset, pass each RGB sprite's bytes to
`lift.lift_png(raw, 0.18)`. This Pillow helper needs no compiler.

## Refine individual actions

Start with the same carry-fitted GLBs in `models/` for each fitting step and
the matching complete sprite banks in `fitted/`. Keep a copy of that baseline
and its audit. The fitters write independent edits, so changing the input
models between steps could overwrite unrelated work. Use fresh output
directories for each build.

```sh
python "$tools/restfit.py" --out contact
python "$tools/netfit.py" all --out net
python "$tools/rarefit.py" --out rare
python "$tools/risefit.py"
python "$tools/merge_poses.py" contact net rare rise --out merged
python "$tools/fidelity.py" --banks fitted --output merged/audit \
  --reuse merged/banks baseline-audit --require-all
python "$tools/campaignpack.py" --banks fitted --patch merged/banks --build poses.zip
python "$tools/lift.py" poses.zip Campaign.zip --lift 0.18
```

The merge writes a complete set in `merged/models/` and a partial sprite
overlay in `merged/banks/`. Unchanged PNGs come from `fitted/`. Keep all
these folders on one filesystem because files can be hard linked. The
auditor can reuse a previous result only when the base manifests still
match. Compare the two CSV files by bank and action. Check the lowest
scoring poses and the boundaries between seated and upright motions.

For seated or tied actors, the fit moves the whole rig horizontally and
adjusts the sprite anchor vertically. This keeps the mesh grounded. For
the sitting transitions the adjustment fades as the actor stands. The
merge copies changed keyframes into independent buffers so other clips
using the same original animation data keep their poses.

## Check arm contact

Use the first merge's models to pose the Sheriff and the two wealthy
civilians. Keep `models/` and `fitted/` at the same baseline as before.
Combine the independent edits in a fresh directory.

```sh
python "$tools/sheriff.py" --models merged/models
python "$tools/wealthfit.py" --models merged/models
python "$tools/merge_poses.py" contact net rare rise sheriff wealth --out final
python "$tools/pose_review.py" --patches final/banks
```

Open `Pose-Review.html` to compare matching sprite frames with the same
scale and anchor. The review embeds the selected original frames from
`CastViewer`, the prior sprites from `fitted/`, and revised sprites with the
18% midtone lift. Use the full audit and packaging commands above with
`final/banks` as the patch directory. Inspect the hands from both sides,
especially the Sheriff's belt and chin, the man's belt and pouch and the
woman's clasped hands. A correct wrist position may not increase silhouette
overlap when most of the arm is inside the body outline.
