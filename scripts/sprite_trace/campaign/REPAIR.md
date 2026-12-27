# Compare and refit the campaign frames

Start from an unmodified directory of [campaign GLBs](EXPORT.md), the unpacked
character banks, and [the offline viewer](../README.md#package-an-offline-3d-viewer).
The fit uses the viewer's original sprites from all 16 primary directions.
Keep the input models for future comparisons. Applying the corrections twice
can compound rotations. Only use trusted local models and manifests.

The scripts expect the campaign Python environment, SciPy, Pillow, NumPy,
pygltflib and the [native baker dependencies](BAKE.md). The working directory
is `output/cast`. Put the full ordered roster in `work/roster.json` there and
the corresponding viewer in `CastViewer`. Paths and filename case matter.

## Inspect one bank

From the repository root, choose a new sibling of `output/cast` for each run.
The shell example uses Bash. The inventory links to the adjacent offline viewer.

```bash
tools="$PWD/scripts/sprite_trace/campaign"
export CAST_DATA="$PWD/datadirs/fullgame_gog_hackable/Data"
export OPENBLAS_NUM_THREADS=1
cd output/cast
run=../audit
banks=(LittleJohn)
python "$tools/fastbake.py" "${banks[@]}" --output "$run/base"
python "$tools/frame_audit.py" "${banks[@]}" --sprites "$run/base" \
  --viewer CastViewer --out "$run/before"
python "$tools/repair_cast.py" "${banks[@]}" --out "$run/candidate"
python "$tools/review_cast.py" "${banks[@]}" --root "$run"
python "$tools/inventory.py" --root "$run"
```

For the complete cast replace the bank assignment above with the following.

```bash
banks=()
for file in models/*.glb; do
  name=${file##*/}
  banks+=("${name%.glb}")
done
```

The baker normally shares the two Sheriff banks. The comparison reads each
separately. After the complete base bake, copy the identical Sheriff bank
for the second spelling on a case-sensitive filesystem before measuring.

```bash
cmp models/Sherif.glb models/sherif.glb
cp -a "$run/base/Cast Sherif.rhs.d" "$run/base/Cast sherif.rhs.d"
```

## Refine grips and body proportions

Run each stage once, in order, against the accepted inputs of the preceding
stage. Keep all output directories on one filesystem. The patch layers
use hard links to unchanged PNGs. Treat completed layers as read-only and
use fresh directories when changing a solver.

The second pass refits weapons and arms using each family's measurements.
For other clips below 50% mean overlap, a contour fit limits foot movement
and holds palms close to equipment. The review re-renders edited clips from
the candidate GLB and accepts or rejects each whole clip.

```bash
second=../second
geometry=../geometry
polish=../polish
paired=../fidelity
ladder=../revisit
contact=../contact
motion=../motion
aligned=../aligned
detail=../detail
recovery=../recovery
final=../fluid
python "$tools/refine_cast.py" "${banks[@]}" --prior "$run" \
  --models "$run/models" --root "$second"
python "$tools/inventory.py" --root "$second"
```

For body shape, the solver fits widths perpendicular to local bone axes on
some standing and walking poses. It tests the other poses and running frames
before exporting. It leaves grips and skin weights in place. The mounted rigs
and the static dead character skip this step. RobinTown and the Mendicant
have separate geometry passes for the cloak, straw mat and purse. Check the
hood opening and purse contact at high magnification. Neither cloth nor the
purse has a physics simulation.

```bash
mkdir -p "$geometry/shapes"
for bank in "${banks[@]}"; do
  src="$second/models/$bank.glb"
  dst="$geometry/shapes/$bank.glb"
  case "$bank" in
    Knight*|"Longchamp Dead") continue ;;
    RobinTown) python "$tools/hood_fit.py" "$src" "$dst" ;;
    Mendicant) python "$tools/mendicant_props.py" "$src" "$dst" ;;
    *) python "$tools/shape_fit.py" "$src" --out "$geometry/shapes" ;;
  esac
done
python "$tools/review_shape.py" "${banks[@]}" --prior "$second" \
  --root "$geometry" --shapes "$geometry/shapes"
python "$tools/polish_cast.py" "${banks[@]}" --prior "$second" \
  --geometry "$geometry" --root "$polish"
python "$tools/finish_cast.py" "${banks[@]}" --prior "$polish" --root "$paired"
python "$tools/revisit_cast.py" "${banks[@]}" --prior "$paired" \
  --baseline "$run" --root "$ladder"
python "$tools/contact_cast.py" "${banks[@]}" --prior "$ladder" --root "$contact"
python "$tools/motion_cast.py" "${banks[@]}" --prior "$contact" --root "$motion"
python "$tools/motion_seams.py" "${banks[@]}" --prior "$motion" --root "$aligned"
python "$tools/motion_detail.py" "${banks[@]}" --prior "$aligned" --root "$detail"
python "$tools/motion_recovery.py" "${banks[@]}" --prior "$detail" --root "$recovery"
PYTHONPATH="$tools/../../.." python -m scripts.sprite_trace.campaign.temporal_audit \
  "$recovery/models" "$recovery/temporal.csv" "${banks[@]}"
python "$tools/motion_fluid.py" "${banks[@]}" --prior "$recovery" --root "$final"
```

A mesh changes every pose. The geometry review re-renders all clips on
changed meshes and keeps one mesh per bank only when mean overlap and the
combined edge score improve. The next pass revisits Robin's staff combat,
carried poles, training hits, seated soldiers and ranged attacks, then fits
remaining weak unarmed silhouettes. The paired pass handles combat
reactions and selected sword lunges. The ladder review refits the longer
ladder transitions, carried polearms and several character-specific actions.
It reads the original accepted rest keys from the first review to recover
the guard's pose before and after the stagger. While inspecting the descent,
check the upright entry, the crouch over the ladder lip and which hand
holds each prop. Averages can conceal local regressions.

The contact pass restores the polearm through Little John's pickup, carry
and drop, and frees one hand for arrow extraction. It also refits the
lookout pivot, Robin's airborne staff pose and the waking crouch. Inspect
the feet and weapon tips from opposite facings. When the character wakes,
the fit preserves both hand positions so any held equipment stays in place.

The motion pass reconstructs Scatlock’s axe, Robin’s rolls and shoulder
actions, guard polearms, bows, crossbows and the two-handed guard stance.
It adds a rigid arrow hidden outside extraction clips. The tip follows the
wound, then the hand and finally a release trajectory. Fletching positions
are estimates where clothing obscures the shaft. Mounted knights and the
single-pose MerryManStaff bow extraction skip this fit.

The foot solver uses the distance at the destination key when estimating
movement during ground contact. It can trade a small amount of silhouette
overlap for steadier steps. The seam pass uses the accepted idle keys in
transitions only where the source frame and origin offsets match across
every facing. Run it after the motion pass so it can read the fitted idle.

The detail pass refits high and level bow aim, arrow extraction, Guisbourne’s
sword and recovery poses, soldier alert gestures and execution strikes.
It reuses Robin's extraction arrow for nocking and shooting. Check that the
arrow disappears after release and that neither bowstring end separates
from the bow when the draw hand moves.

The recovery pass fits the lift, carried hold and drop together. The
passenger stays in the carrier’s coordinate system. Inspect the last lift
and first drop against the hold before checking each pose in isolation.
The sitting sequence similarly shares poses between descent, hold and
rise. During net pickup the net is a separate object. Inspect the reach
and the equipment in the other hand. For overhead catches, check the
forearm turn at the contact key as well as the blade direction.

The last pass reads the preceding temporal audit. Joint steps over
150 degrees trigger a check for axial twist. The solver counterrotates
the child bone to keep the palm and grip still, and leaves the first and
last keys fixed during twist balancing. Some fast direction changes remain
because the arm itself travels through the arc.

A large displacement at a transition can represent a jump or a ladder
coordinate change. The entry solver compares the silhouettes at their
actual anchors across all 16 facings before borrowing a neighboring pose.
Check the second key too. For a repeated drawing, blending can prevent
shifting a pop to the next frame. The soldier shield, staff, loop and
ankle adjustments also use character-specific traces.

The wedding gown uses the uncorrected 4096-pixel atlas as input. The
material pass masks the head and hands, brightens low-chroma fabric and
stores a lossless PNG. It rebakes all actions and checks that every mask
score and offset measurement agrees with the preceding motion fit.
The larger GLB includes that texture. Apply the correction only once.

## Inspect enlarged frames

Generate the comparison files alongside the final inventory. These commands
use the first accepted pass as the baseline for both tools. Keep the
`comparisons` directory next to `compare.html` when moving the page.

```bash
python "$tools/compare_passes.py" "${banks[@]}" --prior "$run" --root "$final"
python "$tools/inventory.py" --root "$final" --baseline "$run/after"
python "$tools/compare_passes.py" "${banks[@]}" --changes --prior "$recovery" \
  --root "$final" --base "$run/base"
```

Open `changes/compare.html` to see only the accepted edits from the last
pass. Its middle panel uses the immediately preceding fit. The full
`compare.html` keeps the first accepted fit in that panel. The base path
supplies unchanged images that neither patch contains.

In the inventory enable **Open enlarged sprite comparisons** and click a
frame grid cell. Drag horizontally to turn, step with the arrow keys, or
play with Space. In **Review**, choose **All facings at this frame** to
inspect a grip from every direction or **All frames at this facing** to
trace an arc. Click a pair to bring it into the larger comparison. The
grid pauses during playback and returns when playback stops. All three images use the same camera and anchor. The error
overlay shows missing pixels in orange and excess pixels in blue. The
original carry sprites sometimes omit pixels behind the carrier. Preserve
the full mesh in these cases. Also check the GLB in motion in the offline
3D viewer, especially rapid swings, grip changes and the cape drop.

### Check motion and equipment

From `output/cast`, generate both audits and an offline page with links
to the enlarged comparisons. Use the same bank list for each report.

```bash
PYTHONPATH="$tools/../../.." python -m scripts.sprite_trace.campaign.temporal_audit \
  "$final/models" "$final/temporal.csv" "${banks[@]}"
python "$tools/weapon_audit.py" --models "$final/models" \
  --viewer CastViewer/assets --data "$CAST_DATA" --jobs 3 \
  --output "$final/weapons.csv" "${banks[@]}"
python "$tools/motion_report.py" "$final"
```

Open `motion.html`. The table shows each clip’s worst measurement for
the selected metric. Check the preceding and following keys before editing.
The joint and foot checks measure motion between keys. A low swinging foot
can register as a slide. A weapon tip can overlap an unrelated limb, and
the nearest thin contour can belong to another object. Missing measurements
indicate insufficient evidence. The weapon CSV keeps individual pose records
and marks possible stows, flying arrows and frames without a visible prop.

For the final package use the original base and the last accepted patch.
Pass `$final/models` to the GLB coverage and native conversion tools.

```bash
python "$tools/campaignpack.py" --banks "$run/base" --patch "$final/patch" \
  --build "$final/Campaign.zip"
```

## Package only the initial pass

Use a fresh destination for the package. The patch folder contains merged
manifests and just the additional sprite files. Keep the matching base.

```bash
python "$tools/../coverage.py" "$CAST_DATA" "$run/models" "$run/campaign.csv"
python "$tools/campaignpack.py" --banks "$run/base" --patch "$run/patch" \
  --build "$run/Campaign.zip"
```

Build the viewer again using the accepted GLBs from `$run/models` before
inspecting the result. The viewer reads the GLB embedded in each bank's
`model.js`. Refreshing the viewer shell alone keeps its previous models.
Keep the reference portraits when repacking. To update native 3D mode,
convert the accepted GLBs with `scripts/third_person/actors.py` after
backing up the previous models and cast. No map rebuild is needed.

## How to read the review

- `inventory.html` filters by bank, action or transition, and review stage.
  A clip name opens the lowest-overlap view. A pose count opens a grid.
  Each cell links to that frame and facing. The extra 16 rows of the
  MerryManBow assistance transition use the same facing dial modulo 16.
- `before`, `proposed`, and `after` contain per-bank CSVs. The first and
  last contain every directional frame. Proposals contain just the clips
  considered for replacement. The audit checks row identity, native timing,
  travel and sounds. It uses the original anchors and excludes keyed shadows.
  The fully hidden pose is scored underneath the cover. The packaged game
  keeps the original leaf pile.
- `iou` measures foreground intersection divided by union. `extent_px`
  measures the average difference in the outer edges along eight screen
  directions. `max_extent_px` records the largest difference. A thin blade
  can change the edge distance considerably while barely affecting overlap.
  These scores cannot certify grip, blade direction, or motion between keys.
- `decisions` records duration-weighted scores for whole clips. The inventory
  averages over the directional entries with equal weight. The review keeps
  a complete trajectory together and favors gains in overlap and extent.
  Pass `--overrides path.json` to the review command for inspected exceptions,
  for example `{"LittleJohn":{"WalkingSword":true}}`. A false value restores
  the input clip. Back up prior reports before rerunning.
- Several weapon solvers use measurements from one reference palette and
  fit the grip to each skeleton. Body fitting uses bounded pose corrections
  and temporal smoothing. Static props, silhouettes that overlap limbs and
  hidden weapon tips can still produce ambiguous solutions. Check the
  enlarged result in motion and compare neighboring clips at transitions.

The ranged trajectory table contains numeric fits. Regenerate it with
`python "$tools/repair_ranged.py"` when changing the source artwork.
Run the campaign tests with `python -m unittest discover -s "$tools"`.

## Fit the surface and measure individual pixels

Run from `output/cast` with the repository and the campaign tool directory
on `PYTHONPATH`. Use a fresh destination for each experiment. The prior
snapshot needs the 83 GLBs in `models/`, per-bank frame tables in `after/`,
sprite manifests in `patch/`, `roster.json` and the list of calibrated bank
names in `calibrated.json`. The pixel audit also needs a full comparison
gallery generated by `compare_passes.py` in the prior snapshot, and a ZIP
for each bank in its `incremental/` directory. Each ZIP starts with the
bank's manifest and contains the corresponding frame PNGs. Keep that
gallery in place because the new viewer reuses its embedded source sprites.

```sh
tools="$PWD/../../scripts/sprite_trace/campaign"
export PYTHONPATH="$PWD/../..:$tools"
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
prior=../gripcast
out=../pixel-study
set -- RobinHood LadyMarian LittleJohn "Soldier A00"
for step in shape color light articulate bake pack
do
  python "$tools/reconstruct_cast.py" --prior "$prior" --root "$out" "$step" "$@" || exit 1
done
python "$tools/reconstruct_pixels.py" "$prior" "$out" "$@"
python "$tools/reconstruct_report.py" "$prior" "$out"
```

For the full roster replace the `set --` line with the following Bash commands.

```sh
set -- "$prior"/models/*.glb
for path in "$@"
do
  shift
  name=${path##*/}
  set -- "$@" "${name%.glb}"
done
```

The staged runner records each completed step under `results/` and skips
it on resumption. Use a new output directory after changing inputs or
parameters. Process distinct banks in parallel if desired. All pair solves
use the same frozen partner directory. The fitted texture uses observations
across times and views. The lighting pass fits one curve for the entire
bank. Both keep motion out of the color correction. The 16-pose selection
score is a development check, since the fitter uses it to choose candidates.
The exhaustive report includes training frames as well as unseen frames.

After a full build, check contact distances and create the sprite overlay
and silent review reel with these commands.

```sh
python "$tools/reconstruct_pair_review.py" "$prior/models" "$out/models"
python "$tools/campaignpack.py" --banks "$out/patch" --build "$out/Campaign.zip"
python "$tools/reconstruct_film.py" "$prior" "$out"
```

Open `index.html` in the output directory. Select a character, sort by
largest color regression or worst frame, and open the animation to review
the error map. The facing control and frame slider use zero-based indices.
The per-bank CSV contains raw counts for every key and direction. The
review movie retimes ten examples to four seconds each. It uses nearest
neighbor enlargement. Read exact values from the CSV or browser because
video compression changes pixel colors.

The audit preserves the game origin, including asymmetric crops. It counts
a missing or extra foreground pixel as a full error and measures the
absolute difference of each shared RGB channel. The worst-frame score
divides missing pixels, extra pixels and the sum of absolute channel errors
divided by 765 by the foreground union. It measures shadow disagreement
separately. Exact matches are reported before and after RGB565 truncation.
The frame tables include the unchanged leaf cover. Aggregate reconstruction
scores omit it. No matching credit comes from empty background. Neither a
small color error nor a strong silhouette guarantees correct hand contact.

## Optimize motion against native pixels

Use the previous section's complete, frozen surface reconstruction as the
baseline. Its ledgers, material parameters, per-bank ZIPs, original gallery
dependencies and motion data should all describe the same release. The
following pilot exercises four humanoids and a mounted rig. Run it from
`output/cast` with the environment above.

```sh
prior=../recast
out=../pixelcast
set -- RobinHood LadyMarian LittleJohn "Soldier A00" Knight03
for step in surface fit bake
do
  python "$tools/pixel_cast.py" --prior "$prior" --root "$out" "$step" "$@" || exit 1
done
python "$tools/reconstruct_pixels.py" "$prior" "$out" "$@"
python "$tools/reconstruct_report.py" "$prior" "$out"
```

For a full release use the full bank list from the previous section and
repeat the steps. Each stage can run on disjoint banks in parallel. Run
the report once after all the per-bank tables are written. The new viewer
reads earlier image layers on demand. Retain all referenced comparison
directories. Each layer has a separate image namespace so identical
filenames in different releases cannot overwrite one another.

- **Surface** fits a smooth deformation in bind space. It checks the
  Jacobian and triangle orientations, then measures held-out poses. The
  UV solver pools visible samples from multiple headings and times. The
  resolve fits one bounded RGB curve per bank, with a separate check on
  contrast and RGB565 agreement. Some banks keep their existing curve.
- **Fit** differentiates projected occupancy of sampled skinned points
  across 16 views. The humanoid solver limits hand and toe movement and
  penalizes abrupt changes in the correction. The mounted solver
  differentiates the combined rider and horse skin. Rigid weapons get a
  separate direction and grip search. The shadow fit selects a projection
  and expansion rule shared by every pose. The contact guard compares
  motion, weapon and seam measurements against the same surface with its
  previous animation tracks.
- **Bake** renders the original and trial motions with identical candidate
  materials. A motion must improve average foreground loss, preserve mean
  overlap and pass limits on individual views and poses. A rejected
  motion restores the entire clip. Rechecking the mixed result catches
  new seam failures between neighboring clips. The final bank must also
  improve total foreground loss without lowering aggregate overlap or
  increasing mean RGB error against the previous release. Pixel scores
  for specific frames can still regress within an accepted bank.

The staged baker writes each bank directly to `incremental/` and keeps
a compact manifest in `patch/`. The permanent PNGs are inside the ZIPs.
Package a complete run with the following commands.

```sh
python "$tools/pixel_release.py" "$out" "$out/Campaign.zip"
python "$tools/reconstruct_pair_review.py" "$prior/models" "$out/models" > "$out/pair.log"
python "$tools/reconstruct_report.py" "$prior" "$out"
python "$tools/reconstruct_film.py" "$prior" "$out"
```

The report exposes the motion decision and rejection reason for each clip.
Hover over a sprite to compare raw channel values at the same game
coordinate. The heatmap uses uncompressed PNG values. A high loss can
also indicate that the source sprite represents only a visible fragment,
as in Prince John's seated pose at facing zero. Inspect the other facings
before changing the skeleton to match a single view.

## Refine an existing pixel audit with inverse rendering

Start from the full pixel release, including its per-bank ZIPs, manifests,
model files, audit CSVs and comparison gallery. Use the same light calibration
directory that produced that release. Run from `output/cast` with the
environment described above. Keep the working directory separate from the
published files so rejected fits always have a complete fallback.

```sh
prior=../pixelcast
out=../inverse
set -- RobinHood LadyMarian LittleJohn "Soldier A00" Knight03
for step in surface fit bake
do
  python "$tools/pixel_cast.py" --lighting ../recast --prior "$prior" \
    --root "$out" "$step" "$@" || exit 1
done
python "$tools/reconstruct_pixels.py" "$prior" "$out" "$@"
python "$tools/reconstruct_report.py" "$prior" "$out"
```

For the complete cast, expand the bank list as in the previous section.
Run the paired contact review, report, film and archive commands there
after all banks have finished. Each stage skips banks with a saved result.
Use a fresh output directory to change settings or rerun a completed fit.

The geometry solver adjusts a shared bind-space field with a penalty on local
strain. The texture solver pools visible samples into a mesh correction and
a finer UV correction. Separate poses test the resulting shape, color and
contrast. All headings share one albedo and one renderer profile per bank.
The lighting search varies shadow projection and expansion, key and fill
balance, edge brightness and coverage. The legacy three-value renderer
profile remains available. Lighting and pixel coverage affect the sprite
bake. A generic GLB viewer supplies its own lights and rasterizer.

The humanoid motion fit couples toe movement across keys using the distance
travelled by the character. It optimizes rigid weapon assemblies about hand
contacts after adjusting the body. Knights use the mounted skin solver.
Clips in `reconstruct_pair.PREFIXES` retain their synchronized tracks.
This preserves existing paired poses, including their residual errors.
The whole-bank acceptance test checks foreground loss, color, overlap and
shadow disagreement. Confirm these again on the final packaged PNGs.
The dashboard lists individual regressions and retained clips so a better
average cannot conceal an outlier.

### Check shared soldier rigs

Use `variant_audit.py` from the campaign workspace to compare each numbered
bank against its family's first bank. It checks timings and aligns PNGs
using their game anchors, including when a crop changes. The optional
viewer directory speeds up reading the 16 primary angles. Foreground and
shadow differences count pixels in the symmetric difference. The color
counts use only shared foreground. A strong change is a summed absolute
RGB difference of at least 96.

```sh
python "$tools/variant_audit.py" "$out/uniforms.csv" --viewer CastViewer/assets
python "$tools/variant_glb.py" "$out/models" "$out/shared"
python "$tools/variant_glb.py" "$out/models" "$out/shared" --verify
```

These GLBs use `KHR_materials_variants`. Each family keeps its first bank's
animated geometry. Each material option carries the source bank name.
A viewer without extension support shows the first uniform. Keep the
gameplay profiles separate, including profiles that use the same art.
For a new fit, select the family master first. Check index and UV
compatibility before reusing a mesh. Validate each palette separately,
since the shield, equipment and armor colors can change with the tunic.

### Review a carried spear

The optional paired repair uses the Guard B00 spear observations for
all six Guard B uniforms. It fits the shoulders and hands to the same
shaft, keeps the carried pose through the lift and drop boundaries, and
omits the second ground shadow under the passenger. This is a separate
candidate pass on the three Peasant C passenger clips.

```sh
python "$tools/inverse_lift.py" "$out" ../lift "Guard B00"
```

The candidate directory contains the updated GLB, manifest, changed
PNGs and full per-bank ZIP. Compare all headings against the unmodified
bank before promoting it. Recompute the frame, weapon, temporal and
pixel audits when the model or the packaged sprites change.

### Test a warm edge

```sh
python "$tools/edge_study.py" "$out" Crossbowman00 Crossbowman03 > "$out/edges.json"
```

The edge study samples the original foreground boundary and the next
two pixels inward. A low difference between the two inner pixels limits
the effect of material changes. It chooses the tint and strength on
waiting and walking samples, then measures mean channel error on shared
edge pixels in other actions. The preview in the frame viewer blends
only the one-pixel foreground rim, before magnification. Its scores cover
the entire sprite, so the improvement will usually be smaller than in the
edge study. The preview leaves the released PNGs and GLBs unchanged.

For a wider comparison, run the following command on banks with at least
one waiting or walking clip and one other sampled clip.

```sh
python "$tools/edge_options.py" "$out" Crossbowman00 Crossbowman03 RobinHood LadyMarian LittleJohn "Soldier A00" Knight03
```

The CSV reports training and held-out results separately for 74 treatments
and strengths. Compare the unfiltered control with neutral and warm mattes,
coverage weighting, directional brightness, contrast, blur, sharpening and
RGB565 quantization. Compare brightness and contrast gaps as well as mean
absolute error. Blurring an edge can lower error while losing detail.
The enlarged sheet presents representative alternatives. These tests can
compare appearances but cannot identify the historical rendering pipeline.
