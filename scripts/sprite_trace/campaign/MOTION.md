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
