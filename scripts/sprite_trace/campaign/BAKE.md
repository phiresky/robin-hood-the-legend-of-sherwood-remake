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
