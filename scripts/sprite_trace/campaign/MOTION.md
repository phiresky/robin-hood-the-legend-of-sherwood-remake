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
