# Sprite Trace

Trace landmarks on enlarged, synchronized views of an unpacked character bank.
The builder uses Python 3 and the standard library. Run from the repository root.

```sh
python3 scripts/sprite_trace/build.py \
  datadirs/fullgame_gog_hackable/Data/Characters/RobinHood.rhs.d \
  Robin.html
```

Open the file locally. It embeds the source sprites, so keep it outside version
control. Pick another single-profile bank with 16 equally long directional rows
per action to study a different actor. Supply unpacked PNGs and a manifest.

## Trace and check a pose

1. Choose an action and frame. Pause, enlarge to 6× or 8× and choose a landmark.
   Frame indices in the export start at zero. Playback previews the frame delays
   at 25 ticks per second. Special engine playback modes, travel and event logic
   are outside the preview.
2. Click the same anatomical point in several separated views, initially D00
   and D04. Use the character's own left and right. Skip obscured joints.
   Right-click to remove a mark. Use Previous pose to check for swaps.
3. Mint dots are observations. Gold crosses project the fitted 3D location
   back into each image. The first RMS uses all observations. The second fits
   only even directions and checks predictions against odd directions. Judge
   both in original pixels. Use several independent checks across the clip.
4. Drag the 3D view. Build clip hulls before playback for a rotating 3D
   silhouette preview. The current clip's cache clears on action or pitch change.
   Save hull OBJ writes a point cloud for the selected pose.
5. Export JSON before closing or reloading. Import replaces marks for this bank.
   The JSON includes 2D marks, solved points and direction-zero timing fields
   for traced poses. Unsolved joints have fewer than two observations.

## Agent workflow

The `traces` object nests action, frame, landmark and direction. Each value is
a measured pair in native pixels. Add the PNG-local coordinates to the
manifest frame offsets and subtract the profile center. A pixel center lies
at half-integer coordinates. Pass an export to the builder with `--sample` to
embed marks, or run the geometry checks without a browser.

```sh
node scripts/sprite_trace/test.cjs
node scripts/sprite_trace/solve.cjs marks.json > solved.json
```

The projection assumes orthographic views, evenly spaced by 22.5 degrees.
Direction zero looks at the actor's back. X points right, Y up, Z forward.
33 degrees is an initial pitch estimate for Robin. Check it against landmarks
at different depths before applying it elsewhere. The solver uses iteratively
reweighted least squares. The approximate visual hull keeps voxels inside at
least 14 silhouettes. It can miss thin weapons and merge overlapping limbs.

For animation authoring, constrain bone lengths across poses, fix planted
feet and equipment contacts, and retarget to the final rig. Compare rendered
poses against held-out sprites before packing the bank. The solver recovers
positions independently. It cannot determine hidden joints, bone twist or
the exact original rig from silhouettes alone.

## Color and visibility

**Refine shape with color** removes surface samples that disagree across visible
views. A separate depth buffer for each direction excludes occluded samples.
The test emphasizes chromaticity over brightness and requires at least four
observations before removing a voxel. It runs at most twice. Thin accessories
and dark areas remain uncertain. Toggle refinement off to compare the original
silhouette geometry at the same camera angle.

**Show sprite colors** changes the preview independently of shape refinement.
Turn it off to inspect relief, or disable Skeleton to see the surface alone.
Color PLY saves the current surface as XYZ points with estimated RGB colors.
The color estimate includes lighting baked into the sprites.

## Compare two banks

Build a standalone viewer with synchronized playback and a shared ground anchor.

```sh
python3 scripts/sprite_trace/build.py \
  datadirs/fullgame_gog_hackable/Data/Characters/RobinHood.rhs.d \
  comparison.html --compare "output/animation-study/full/compact/Intro Robin.rhs.d"
```

Use the unpacked replacement before encoding. The builder checks action names,
directions, frame counts, delays, travel distances, sound cues and action events.
Both viewers group names beginning with `Transition` separately. In the comparison,
drag either sprite horizontally or use the facing slider to rotate both characters.

## Audit campaign coverage

Run this from the repository root with the extracted Data directory and a
folder containing one rigged GLB per bank, named after the bank filename.

```sh
python3 scripts/sprite_trace/coverage.py \
  datadirs/fullgame_gog_hackable/Data output/cast/models output/cast/campaign.csv
```

The CSV lists each action once per bank and identifies all profiles using it.
The audit counts all stored directions, including extra sets beyond the usual
16. It checks clip names and, where supplied, compares animation extras with
the first facing's frame delays, travel distances, sound IDs and action event.
Visual quality and facing-specific motion still require review in the viewer.

## Package an offline 3D viewer

The sprite renderer builds with Rust and the `wasm32-unknown-unknown` target.
Install that target and the JavaScript build tools, then create the single-file
viewer without any campaign assets.

```sh
rustup target add wasm32-unknown-unknown
npm install --prefix output/cast/tools esbuild@0.28.2 three@0.186.0
python3 scripts/sprite_trace/cast_viewer.py output/cast/tools \
  --standalone output/cast/Sprite-Studio.html
```

Open the HTML file offline in a WebGL 2 browser. Drop a GLB with embedded
buffers and textures onto the page. Three.js draws the 3D model. Rust
compiled to WebAssembly renders the selected pose at the nearest of 16
directions, including the ground shadow, edge detail and campaign brightness.
Drag horizontally on either view or select a direction. The pixel input sets
standing height. **Save PNG** exports the current cropped sprite at native
resolution with transparency. The preview enlarges that image with nearest
neighbor scaling.

For a shared GLB with `KHR_materials_variants`, choose a uniform next to
the filename. The 3D view and live sprite use the same material selection.
For example, opening `Soldier B.glb` and selecting `Soldier B01` shows the
yellow uniform. The file keeps all of its variants. Changing uniforms while
paused preserves the pose, standing scale and camera angle.

The renderer targets rigid meshes and skeletal animation. It uses base
colors, UVs and vertex colors with campaign lighting. Morph targets and
special material effects can differ from the 3D panel. Campaign files use
their embedded pose timing and filenames to pick the default height.
A model's `spriteReferenceHeight` keeps a new hat or helmet from changing
the scale of every frame. Other clips are sampled at 25 frames per second.

The browser uses `viewer/fitted.json` for recognized campaign appearances.
It selects the camera, light, shadow and color corrections for the active
uniform. These apply only to the sprite panel and its PNG export. The
3D panel shows the GLB with its own materials. For a renamed standalone
GLB without named variants, restore the campaign filename to select its
settings. Other GLBs use the default lighting.

An optional GLB `asset.extras.spriteView` replaces only `camera` and
`light` in the active profile. It uses the same arrays as `fitted.json`.
This keeps a shared rig under the same light when its uniform changes.
The Archer also carries `spriteBow` string attachments and a
`spriteOutset` in metres on thin equipment materials. The offsets are
bounded to 0.01 m and apply only when uploading the sprite geometry.
See the Archer export steps in [the campaign guide](campaign/README.md).

To update the settings after fitting a campaign snapshot, run the following
from `output/cast` with the campaign scripts on `PYTHONPATH`, then rebuild
the viewer. The settings file contains no model or sprite images.

```sh
python -m viewer_profile ../inverse ../phase2 ../../scripts/sprite_trace/viewer/fitted.json
```

For original sprites alongside the live output, build the campaign viewer.
Pass `--refresh` to update its interface while reusing already packed assets.
The campaign viewer also has access to the original leaf pile for
`WaitingHidden`. The standalone file only has the geometry in the GLB.

```sh
python3 scripts/sprite_trace/cast_viewer.py \
  datadirs/fullgame_gog_hackable/Data output/cast/models \
  output/cast/tools output/cast/viewer
```

Open `output/cast/viewer/index.html` in Chromium with WebGL 2 enabled.
Distribute the whole viewer folder together. It embeds the models and
extracted sprites, so keep it outside version control.

Each clip needs its native action name and glTF animation extras containing
`actionId` and a `frames` array with one entry per source pose. The first
track must include every native pose and a closing key. Each pose lasts
`(wait + 1) / 25` seconds, using the first field of each frame. Intermediate
samples animate the 3D view. The frame buttons and both sprite panels follow
the native keys, so a walk with 22 poses still steps through 22 images. The
sprite preview uses the primary 16 directions. Drag to turn, scroll to zoom,
and use **Game angle** to snap to a facing.

Run `node --test scripts/sprite_trace/viewer/campaign.test.mjs` to check
the native clock and material selection.

To include dialogue and HUD artwork, add `--portraits PATH`. In that directory
provide `index.json` for dialogue and `hud.json` for HUD artwork. Each maps
bank names to ordered arrays of relative PNG filenames. Click a portrait
to cycle its frames. The portraits are independent reference images and
do not drive facial animation.

## Build the campaign cast

The [campaign pipeline](campaign/README.md) exports rigged models with named
clips, bakes the directional sprites, packages the campaign overlay and
renders the comparison film.
