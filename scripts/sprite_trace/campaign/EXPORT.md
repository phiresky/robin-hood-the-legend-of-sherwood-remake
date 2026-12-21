# Campaign GLB export

The exporter builds named clips from the unpacked character manifests and local
rigs. Run it on a case-sensitive filesystem with Python 3.11 or newer and
NumPy, SciPy, Pillow, trimesh and pygltflib installed. No network service is
used. The game data, fitted landmarks, meshes and generated files stay local.

## Prepare the workspace

From the repository root, select the unpacked game data and a work directory.

```sh
tools="$PWD/scripts/sprite_trace/campaign"
export CAST_DATA="$PWD/datadirs/fullgame_gog_hackable/Data"
mkdir -p output/cast
cd output/cast
python "$tools/roster.py"
```

This writes `roster.json` and `coverage.csv`. Keep the manifest order intact.
The reference pose routines address Robin's actions by their position in this
catalog. Follow [Reference motion](MOTION.md) to prepare the fitted walk,
reference rig and landmark solution before exporting.

## Supply character rigs

- Put the reshaped Robin GLB at `../robin-colors/Robin-Sculpt.glb`.
- For each other humanoid, place a compatible forward-facing rig in
  `jobs/<bank>/rig.glb`. The loader checks `renewal/jobs/<bank>` first
  so a revised model can coexist with the original. Each directory also
  accepts `local.glb` as a fallback. Use the same joint names, hierarchy
  and coordinate system as the reference rig.
- To fit a local skin to an aligned mesh, put it at
  `jobs/<bank>/aligned.glb`, supply its donor rig from the mapping in
  `localrig.py` and run `python "$tools/localrig.py" RobinTown` for example.
  Inspect the weights around long garments, shoulders and hands.
- Infantry variants use the grade 03 mesh and the target bank's palette.
  Both Sheriff banks use the `Sherif` mesh. For mounted knights, see
  [Mounted fitting](GAIT.md). Without the horse mesh the exporter uses
  the procedural preview rig.

## Build and check

```sh
python "$tools/check_motion.py"
python "$tools/export_cast.py" RobinHood RobinTown LadyMarian Archer00 Knight03 --output study
python "$tools/export_cast.py" --all --output models
python "$tools/../coverage.py" "$CAST_DATA" models campaign.csv
```

Use a fresh output directory to preserve previous builds. The exporter
overwrites selected GLBs. The full campaign needs space for about 1.5 GB
before baking. Each animation stores one key per pose and an end key.
The first facing supplies delays, distances, sound IDs and action events.
Character-specific movements adapt shared poses to different rigs. Timing
coverage cannot establish visual accuracy, so compare poses against enlarged
sprites in the [viewer](../README.md) before [baking](BAKE.md).

## Look up numbered clips

For viewers that show an animation index, generate a lookup table in GLB
array order. The index starts at zero. The viewerRow column starts at one for viewers that number the first clip 1. Both are independent of the action ID.

```sh
python "$tools/../coverage.py" "$CAST_DATA" models campaign.csv --clip-index clip-names.csv
```

The audit rejects missing, duplicate and purely numeric clip names. Two
native labels, `Placeholder155` and `Placeholder161`, retain the action
numbers for compatibility. In the Guard A bank, the first is a forward arm
gesture and the second leads into the standing sleep pose.
