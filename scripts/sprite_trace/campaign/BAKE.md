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
