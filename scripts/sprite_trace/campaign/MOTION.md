# Reference motion

Run the tools from the campaign output folder. The reference motion uses three local inputs.

| Input | Default path from `output/cast` | Purpose |
| --- | --- | --- |
| Reference GLB | `../intro-duel/robin-z-rigged_character_glb.glb` | Bind transforms, foot geometry and limb lengths |
| Landmark solution | `../animation-study/walk/solution.json` | Triangulated Robin walk poses |
| Animation catalog | `roster.json` | Ordered source actions and pose counts |

Set `CAST_REFERENCE_RIG` and `CAST_WALK_SOLUTION` to use other paths.
Use the same skeleton, joint names, centimeter scale and 22-frame landmark
layout as the reference. The GLB reader expects dense embedded buffers, a
single set of skin weights and an embedded base color image.

Generate the solution with the [sprite tracing tools](../README.md) using
the saved marks for all 22 poses of `WalkingUpright`. Each solved point
lives at `poses.WalkingUpright.<frame>.<joint>.fit.point`. The fitted walk
uses measured upper-body turns, knee poles, arm directions and ankle
trajectories. It constrains stance and boot contact, with opposite legs
offset by half a cycle.

The remaining reference actions use authored poses, inverse kinematics
and blends. Their ordinal dispatch in `library.py` depends on the source
order of Robin's actions. Keep that order when regenerating the catalog.
Character modules adapt these poses or provide their own.
Matching the number and timing of frames does not establish visual parity.

Run the shared pose check from the output folder with the campaign Python environment.

```sh
python ../../scripts/sprite_trace/campaign/check_motion.py
```

This checks clip lengths, pose shapes, rotation determinants and the walk
loop. Inspect feet, hands, props and garment contact separately in the viewer.

## Crossbowmen sitting and standing

From the cast output directory, use a fresh destination after the fluid motion pass.

```sh
python ../../scripts/sprite_trace/campaign/motion_seat.py \
    --prior ../fluid --root ../seatfit \
    Crossbowman00 Crossbowman01 Crossbowman02 Crossbowman03 Crossbowman04 Crossbowman05
```

The solver checks all 16 views for five reversed drawings and a shared
seated endpoint. It lowers the stock as the support hand moves to the
knee and interpolates leg rotations into the seated pose. Check the
second rising pose in side view for stock angle and toe motion. Publish
both transitions together so the return path stays consistent.

## Campaign precision pass

Use the accepted crossbow sitting pass as the input snapshot. It needs
`models/`, `patch/`, `after/` and `temporal.csv` with every character bank.
The current directory must contain `CastViewer/assets/` and `work/roster.json`.
Keep the source snapshot immutable because unchanged PNG files may be hard links.

From the repository root with the campaign Python environment active, run the
following commands for a single bank. The solver accepts multiple bank names.
Use a fresh destination for each complete run. The same directory can receive
different banks on separate invocations.

```sh
export PYTHONPATH="$PWD:$PWD/scripts/sprite_trace/campaign"
tools="$PWD/scripts/sprite_trace/campaign"
cd output/cast
python "$tools/precision_cast.py" --prior ../seatfit --root ../trial Crossbowman00
python "$tools/compare_passes.py" --prior ../seatfit --root ../trial \
    --base ../audit/base --changes Crossbowman00
```

Open `../trial/changes/compare.html`. Check the grip and both ends of each
weapon, then step across the first and last frame in the neighboring clips.
The measured drift assumes contact with level ground. A hoof lifting on stairs,
a toe turning during a thrust or a character deliberately turning at a wall
can trigger the counters. Inspect those frames before adding constraints.

The pass uses the following order.

1. Fit props and grips from the appropriate character family. Apply the
   ranged twist correction once on the selected high-rotation recoveries.
2. Fit supporting feet against the directional masks. Anchor repeated
   transition poses. Set the trainer's buckler after anchoring the torso.
3. Redistribute sharp twists while keeping hand position and orientation.
   Screen the candidate for newly excessive foot drift, turns and loop gaps.
   The sprite comparison then chooses between entire clips.
4. Reshape Will Scarlet and correct the two civilian clothing textures after
   motion selection. Rebake all three banks. On these banks the decisions
   file reflects every rebaked action, including ones with unchanged motion.
5. Rerun the temporal and weapon audits on the accepted models. A transition
   can change when its neighbor changes, even when its own tracks stay fixed.

To render the comparison film from a complete snapshot, run the following
command from the cast directory. The shot list uses 25 fps. Each clip retains
its internal timing ratios over the specified duration. The camera moves
continuously while the two sprite views select the nearest facing.

```sh
python "$tools/precision_film.py" ../finishcast "$tools/precision_shots.json" \
    videos/Campaign-Motion.mp4
```

The film needs EGL, ModernGL, FFmpeg and Noto fonts. Set `CAST_FONTS` to
the directory containing the font files if they are installed elsewhere.

## Joint fitting across time and directions

Start with a finished snapshot containing `models/`, `patch/`, `after/`
and `temporal.csv`. Keep the original frames in `CastViewer/assets` and the
base raster cache in `../audit/base`. From the repository root, activate
the campaign Python environment and run the following commands. The native
loss kernel needs g++ with C++17 support. Each process builds it once.

```sh
tools="$PWD/scripts/sprite_trace/campaign"
export PYTHONPATH="$PWD:$tools" OPENBLAS_NUM_THREADS=1
cd output/cast
python -m unittest test_sequence_fit test_fastbake
python "$tools/sequence_cast.py" --prior ../finishcast --root ../joint-trial RobinHood
python "$tools/compare_passes.py" --prior ../finishcast --root ../joint-trial \
    --base ../audit/base --changes RobinHood
```

Open `../joint-trial/changes/compare.html`. Use the same camera and map origin
for all three columns. Include at least one side view when checking a weapon
that points toward the camera. Review the neighboring clips and both actors
in a paired action before publishing.

The common pass fits each character independently. It covers the actions in
`sequence_cast.COMMON` with 1–32 poses on unmounted humanoids. It skips the
dead Longchamp asset. For each clip the fitter samples the skinned surface
once and follows those same samples through all poses. It projects them
into 16 masks per pose at 33 degrees of elevation. A differentiable opacity
estimate and its gradient guide small joint, root and visible prop corrections.
L-BFGS-B solves the entire clip together. Velocity and acceleration penalties
act on corrections, so the authored motion survives. A contact term uses
the movement distance recorded on each frame to reduce sliding.

The objective approximates joint motion locally. Always evaluate the actual
skinned result with the sprite baker. The temporal screen rejects excessive
new foot drift, turns and loop gaps before the clip-level sprite comparison.
For five banks `sequence_shape.py` also adjusts the bind mesh and rebakes all
actions. In those banks an accepted row records a rebake, so use the candidate
JSON and the GLB tracks to distinguish motion edits from geometry changes.
The separate interaction solver in `sequence_pair.py` preserves action timing
and adjusts carries, releases and attacks. If any part of a carry fails the
screen, the entire sequence keeps its previous poses. Check both endpoints
against the passenger in the corresponding facing.

For a separate lighting experiment, pass `--style calibrated` to
`fastbake.py`. The preset applies bounded per-bank colour gains measured on
idle frames, reduces edge contrast and extends the keyed shadow by one native
pixel. Use a fresh output directory to avoid mixing styles. The campaign
comparison uses the default `sharp` preset throughout.

## Weapon contact and regression review

Run the contact pass on a snapshot with the same clip names, frame timing
and map anchors as the source. It reads `temporal.csv` and per-bank
`checks/<bank>.csv` files. Each check file contains the rows from
`weapon_audit.py` for one model in the same column order, without the header.
The directories listed under joint fitting are also required.

From the repository root with the campaign environment active, try one bank
in a fresh directory. Set `OPENBLAS_NUM_THREADS=1` for parallel bank jobs.

```sh
tools="$PWD/scripts/sprite_trace/campaign"
export PYTHONPATH="$PWD:$tools" OPENBLAS_NUM_THREADS=1
cd output/cast
python "$tools/grip_cast.py" --prior ../joint --root ../contact-trial "Soldier A00"
python "$tools/grip_overlay.py" ../contact-trial
python "$tools/compare_passes.py" --prior ../joint --root ../contact-trial \
    --base ../audit/base --changes "Soldier A00"
```

Open `../contact-trial/changes/compare.html` and enable the pose overlay.
The projected landmarks come from the accepted GLB. The first and third
panels share the same projection, so an error on the original sprite is
visible even when the new render looks plausible. Yellow dots mark weapon
extremities, pink marks the allowed handle segment, cyan estimates the palms
and green marks toes or hooves. The line through the handle approximates the
weapon centerline. Curved bows, asymmetric blades, chain segments and fingers
can extend beyond it. Turn the model to check apparent contact from the side.

Each solver works on its own character's channels. The blade, ranged, hero
and polearm fits use the source projections and pose-specific grip choices.
The fall and death corrections retain equipment after release. Transition
fits use the surrounding poses as fixed targets and check source overlap
before moving a boundary. Foot fits compensate for travel at each key and
test the resulting support phase after inverse kinematics. They use the
actor's neutral floor, so stairs and sloped surfaces need visual inspection.

The comparison screen can accept a small loss in silhouette for a measured
contact gain. It rejects new large jumps, slides and floating grips. Inspect
the final audit again after selection because adjacent clips can be rejected
independently. The reported grip is the closest plausible contact with either
palm. Verify the second hand visually where the actor needs both. Do not
force the free hand onto a staff during the approach to a two-handed guard.

The cast pass adjusts clothing on RobinTown, MerryManC and MarianneWedding.
Use repeated `--calibrated BANK` arguments for lighting. The reviewed set is
RobinTown, LittleJohn, "Friar Tuck", Stuteley and WillScarlet. Each surface
or lighting change requires a full bank rebake. In that case the motion
choices are in `motion-decisions/` while `decisions/` records all rebaked
clips. Keep each run in a separate directory to protect inherited images.

Once the full snapshot has its comparison gallery, `after/`, `temporal.csv`
and `weapons.csv`, generate the ranked dashboard from the repository root.

```sh
python scripts/sprite_trace/campaign/contact_report.py output/gripcast --prior output/joint
```

Open `output/gripcast/contact.html`. Check newly flagged poses first, then
the largest remaining errors. Compare both endpoints of a transition and
the nearest unobstructed direction for a weapon. A silhouette can include
an occluder, and a projected weapon tip can match a nearby arm. The dashboard
provides candidates for visual review, not proof of correct motion.
