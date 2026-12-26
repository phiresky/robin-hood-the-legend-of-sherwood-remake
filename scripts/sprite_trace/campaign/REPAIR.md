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
