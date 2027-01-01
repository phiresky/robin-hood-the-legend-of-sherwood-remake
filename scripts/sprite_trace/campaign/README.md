# Campaign character tools

These scripts turn local character rigs and fitted motion into animated GLBs,
game sprites and a comparison film. They expect the unpacked GOG roster on a
case-sensitive filesystem. They run locally without provider keys.

Each bank has one GLB containing its mesh, skeleton, equipment and named
animation clips. A bank represents a sprite set. Several game profiles may
use the same bank, and costume or palette variants can have their own banks.
RobinHood and RobinTown each have their own file.

## Build the cast

1. [Fit the reference walk and check shared movement](MOTION.md).
2. [Prepare the roster and export the animated GLBs](EXPORT.md). Generate
   the roster before running the motion checks.
3. [Build the offline viewer](../README.md#package-an-offline-3d-viewer).
   Use `CastViewer` as the destination for the capture steps below.
4. [Review and refit individual frames](REPAIR.md) before publishing.
5. [Bake directional sprites and package CastDrill](BAKE.md).

The coverage audit checks names, timing and action metadata. Use the viewer
to inspect hand contact, foot placement and clothing against enlarged sprites.
The poses combine fitted landmarks, authored actions and retargeted motion.
An audit pass does not establish a visual match.

## Review at two scales

Use the same animation and equipment timing for both reviews. Keep a clean
GLB as the reference for proportions, material colors and surface detail.

* **Full scale.** Inspect the bind pose, idle, walk and action sequences from
  the front, back and sides in neutral light. Check faces, cloth seams, joint
  deformation, weapon contact, planted feet and the frames between poses.
  Reject changes that stretch hands or armor, distort proportions or paint
  scene lighting into the body texture, even if a sprite score improves.
* **Game scale.** Compare every native pose and direction against the game
  sprite at its original anchor. Enlarge with nearest-neighbor sampling for
  inspection. Report silhouette overlap, foreground color error and shadow
  error separately. Inspect individual regressions and moving transitions.
  Apply sprite-specific lighting, edge treatment and palette calibration at
  render time. Keep these changes out of the default GLB materials.

Native exports retain the sprite keys and a closing key. Smooth exports add
intermediate samples for continuous playback. Compare by time because a key
index in one export may refer to a different moment in the other.

To isolate the effect of the surface fit, use an earlier GLB directory
as a source for the body and its base color. Run from `output/cast` with
the repository on `PYTHONPATH` and `tools` pointing to this script directory.

```sh
python "$tools/restore_body.py" models/LittleJohn.glb .. ../review/LittleJohn.glb
python "$tools/restore_body.py" models/LadyMarian.glb .. ../review/LadyMarian.glb --original-skin
```

By default the export retains fitted skin weights, additional cloth
panels, props and animation channels. For a shared uniform GLB it restores
each numbered body texture. Use `--original-skin` to restore the earlier
body triangles and weights as well. This disconnects any newer finger and
cloth joints from the body. Inspect the result for grips, garment openings
and equipment clearance before using it as a new baseline.

### Compare full-size models and sprites

Run `scale_gallery.py` from `output/cast` with the original sprites under
`CastViewer/assets`, the light and surface results in `../inverse/results`,
and the shadow and edge profiles under `../phase2`. Rendering uses ModernGL
with EGL for close-ups and the campaign rasterizer for the small images.
Use a separate directory for experiments. Each call replaces the listed
models and their cards in the destination.

```sh
python "$tools/scale_gallery.py" ../review/gallery "models/Soldier B.glb"
python "$tools/scale_gallery.py" ../review/gallery ../review/RobinHood.glb --preview
python "$tools/scale_gallery.py" ../review/gallery
```

The last command rebuilds only the index with Pillow and NumPy. It needs no
graphics context.
Open `index.html` locally. Drag a sprite pair to rotate through 16 facings.
Each pair uses a common origin so a displaced boot or weapon stays visible.
The large views show two poses, including the first from behind. Check the
other poses in the animation viewer.

Enable **Pixel errors** to highlight missing foreground pixels in coral
and extra pixels in blue. Overlap is the intersection of the two foreground
masks divided by their union. Color error averages the absolute difference
per RGB channel on shared pixels (0–255). These scores exclude shadows.
Cards report one direction. Sorting uses the mean over the 16 directions
for the selected pose. In a close-up, **Lowest overlap** and **Highest
color error** jump to the worst direction for that character and pose.
For example, open `index.html?sort=overlap&view=2` for the second pose or
`index.html?q=Knight01&errors=1&view=2&facing=13` for one comparison.

Select a model to see all its uniforms. The close-up and native render both
use that uniform's materials, including any independently mapped shield.
The download is shared. In a viewer with `KHR_materials_variants` support,
select the name shown on the card to inspect the same uniform.

To inspect every named animation, reuse a current offline viewer and its
original sprite packets. From `output/cast`, the following commands
package the gallery GLBs and check them against the unpacked manifests.
Repeat both commands after publishing a new fit.

```sh
python "$tools/scale_viewer.py" ../review/gallery CastViewer/assets CastViewer --portraits portraits
python "$tools/scale_coverage.py" "$CAST_DATA" ../review/gallery --assets CastViewer/assets
```

Keep the gallery and `CastViewer/assets` on the same filesystem. The
viewer hard-links the existing sprites and stores one base64 model per
GLB. Every uniform loads its own references, portraits and materials.
Omit `--portraits` if you have no portrait directory.

Open `viewer/index.html` in a WebGL 2 browser. In the gallery, select the
frame label to open the corresponding model, clip, frame and facing.
The clip list in the enlarged view opens any action at its first frame.
The URL uses a zero-based frame number. For example, open
`viewer/index.html?bank=Soldier%20B01&clip=WaitingSword&frame=2&direction=11`
to check the third frame in the yellow uniform.

Open `coverage.html` for sprite sets, profiles, missing actions and model
links. The summary counts clips once per file. The tables and
`coverage.csv` count them once per sprite set so every uniform is checked
against its own action names, events, travel and frame delays. A shared
model can pass that check while still needing pose or material work.

With `--assets`, the inventory also compares equipment at transitions
that reuse the same original sprite in every direction. Expand a count
in the **Equipment** column and follow the two action links to inspect
the last displayed frame and the next starting pose. A dash means no
such pair was available. Download `transitions.csv` for the individual
joint and equipment measurements, including the closing timestamp.

### Check fall and recovery transitions

Run this check on the gallery after changing a fall, resting pose or
stand-up clip. Add `--bank "Soldier B00"` to check a single uniform.

```sh
python "$tools/fall_joins.py" ../review/gallery CastViewer/assets ../review/joins.csv
python -m unittest test_fall_joins
```

Filter the CSV to `same=True` for pairs whose original frames have the
same PNG and anchor in every direction. Start with `disappears` and
`appears`, then sort by `prop_px` and `joint_px`. These measure the largest
3D displacements of a visible prop vertex and a joint in game pixels
relative to the sprite origin. `world_joint_px` includes the actor's travel.
The main columns use the last displayed sprite time. The `closing_`
columns check the separate key at the end of continuous playback.

Count shared fixes once per `model`, `start` and `end`. Check the pictures
before choosing a common pose. For example, a fatal backward fall can
end with straight legs while the unconscious character keeps a knee bent.

### Keep Soldier B's sword through falls and recovery

Start with the clean, articulated, six-uniform bank after the sword
surface pass. Keep each output in a separate directory. The hilt pass
lengthens the leather grip between the fittings while preserving the
blade tip, width, textures and material variants. The fall pass needs
the adjusted hilt so the closed gauntlets clear the guard and pommel.

```sh
export GREAT_SOURCE="../clean/models/Soldier B.glb"
export GREAT_HILT="../review/hilt/Soldier B.glb"
export GREAT_FALLS="../review/falls/Soldier B.glb"
export GREAT_RISE="../review/rise/Soldier B.glb"
python "$tools/greatsword_hilt.py" "$GREAT_SOURCE" "$GREAT_HILT"
python "$tools/greatsword_falls.py" "$GREAT_HILT" "$GREAT_FALLS"
python "$tools/greatsword_rise.py" "$GREAT_FALLS" "$GREAT_RISE"
python -m unittest test_greatsword_hilt test_greatsword_falls test_greatsword_rise
```

In `greatsword_falls.json`, each row spans half a game tick. Hips and
grip use native pixels relative to the sprite anchor. The blade rotates
from local +Y and the joint rotation vectors use degrees from the bind
pose. The point targets in the tests come from triangulating visible tips
across the 16 facings. Each glove uses its own hand frame and station on
the hilt. Ground support follows the lowest skinned vertex through the
fall, including the switch from knees to gauntlets. The XZ travel curve
moves the sprite anchor with the body in the GLB to keep those points
of support planted. The sprite renderer subtracts the anchor before
projection so game movement is applied only once.

The upright and sword clips share five sets of tracks. The forward fall
ends in `BeingDead`, and the backward fall ends in `BeingUnconscious`.
The fatal backward pose keeps the straighter legs from its own reference.
In `greatsword_rise.json`, 77 shared controls cover the first nine poses
of `StandingUp` and `StandingUpSword`. Separate tails of 4 and 12 controls
carry the fighter into each stance. Each clip keeps its own timing and
sound cues. The right hand keeps the sword while the left hand braces
against the ground in poses 1 through 3 and closes on the hilt by pose 7
(counting from zero). Finger bend, thumb opening and palm rotation have
separate controls to clear the guard during release and catch.

Inspect both falls from the side for blade clearance at the helmet.
Check the palm and boots for sliding during recovery at normal speed.
The tests also check the interpolated mesh between every pair of saved
keys, the game clocks and the unchanged actions.

### Finish the six greatsword uniforms

Run this step once on the complete recovery bank. Keep the input so
you can compare materials and verify that no motion data changed.

```sh
export GREAT_FINISH="../review/finished/Soldier B.glb"
python "$tools/greatsword_finish.py" "$GREAT_RISE" "$GREAT_FINISH"
python -m unittest test_greatsword_finish test_fastbake
```

The blue channel of the shared metallic-roughness map separates steel
from the dyed collar, skirt and gloves. B00 through B02 share the same
steel. B03 has darker plate, B04 has blackened armor and a charcoal skirt
border, and B05 has brass. The border mask uses the bind pose and UVs to
keep the dye off the belt. The six base colors are re-encoded as JPEGs.
The normal, roughness, metal and weapon maps stay byte-identical.

At native size the sprite renderer applies a separate set of RGB gains
to each garment. Check the visor, greaves, lifted arms and skirt against
the game sprites. Try switching B00 to B04 to B01 and back to B00 while
paused to catch a stale palette or texture. At full size the viewer uses
the base materials without these gains.

### Build the forest Robin preview

Start with the complete 142-clip forest bank after restoring the body and
running `leg_posture.py`. Use a source without the extra quiver pins. The
builder installs them once, then writes a separate review GLB containing
only the fitted clips. Keep the complete bank for the remaining actions.

```sh
python "$tools/forest_review.py" ../clean/RobinHood.glb ../review/RobinHood.glb
export FOREST_STOW_GLB=../review/RobinHood.glb
FOREST_REACTION="$FOREST_STOW_GLB" FOREST_REVIEW="$FOREST_STOW_GLB" \
  python -m unittest test_forest_stow test_forest_bow_reaction test_forest_recoil
```

Run these commands from `output/cast` with `$tools` and the repository root
on `PYTHONPATH`. Set `FOREST_REACTION_DENSE` to the same GLB to include the
slower bow contact check. The initial preview has 81 actions and 494 native
frames. Shared poses in `forest_stow.json` include walking, climbing, lifts
and gestures. The staff follows the spine between poses. The exporter
keeps the existing event data and sample times, adding samples for bends
and clearance where needed.

For the five transitions over the top of a wall or ladder, `handhold`
lists the first and last supported frames followed by the two frames
around the raised knee. The second pair runs backward during descent.
Between native frames, `ledge_contact.py` follows a smooth path through
each glove's measured positions, preserving the wrist pose and arm lengths.
The left knee moves inside the planted hand. The playback test checks both
palms at exported samples and halfway between them.

#### Articulated hands and the purse

The optional hand pass takes the forest preview above and the restored
town actor. It writes a new GLB with the same clip names, event timing,
body curves and equipment. Keep both inputs as controls for comparison.

```sh
export FOREST_BASE=../review/RobinHood.glb
export FOREST_FINGERS=../hands/RobinHood.glb
python "$tools/forest_fingers.py" "$FOREST_BASE" ../clean/RobinTown.glb "$FOREST_FINGERS"
python -m unittest test_mesh_contacts test_wrist_join test_forest_fingers
FOREST_STOW_GLB="$FOREST_FINGERS" python -m unittest test_forest_stow
```

`forest_hand_fit.json` contains the cuff and donor transforms in centimetres
relative to each wrist. The fit depends on both meshes' triangle order. The
pass checks their identities, samples the two cut edges at common positions
and reshapes the wrist up to the palm. Both halves of each join share
positions, normals and skin weights. `wrist_atlas.py` puts the new patches
into unused areas of the 4K base color, normal and roughness maps. A version
of `jpegtran` with `-drop` support keeps the packed roughness map small.
Otherwise the pass stores the decoded map as a larger lossless PNG.

Each hand has two chains of three finger joints and a two-joint thumb.
`forest_gestures.py` assigns finger poses by shared frame number and uses
the animated grip for weapons. `WalkingStairs` and `Turning` skip several
intermediate walk poses. Their `swing` entries give the starting frame and
outward angle in degrees for the arc that clears the thigh. This affects
only the space between captured frames.

For `Hitting` the right hand closes by frame 3 (zero-based), holds through
the repeated impact pose on frames 4 and 5, then relaxes. The thumb swings
around the index finger during the curl. Check both hands on the exported
curves with `test_punch`. Its self-intersection check welds the UV seams in
the bind pose and samples four times per interval.

Check `ThrowingPurse` and `Paying` together. The same hand retrieves the
pouch at the belt in both. The throw hands off to the game projectile.
Payment shows one further frame of the falling pouch before the recipient
takes over. The release test checks triangle intersections eight times per
exported sample interval. Also inspect the grip and the open palm close up
and compare all facings with the sprite colors, silhouettes and shadows.

#### Drawing the bow from the back

The optional transfer pass starts with the articulated actor. Keep the
input to compare the original clock and action events.

```sh
export FOREST_TRANSFER=../transfer/RobinHood.glb
python "$tools/forest_transfer.py" "$FOREST_FINGERS" "$FOREST_TRANSFER"
python -m unittest test_forest_transfer
FOREST_TRANSFER_DENSE=1 python -m unittest test_forest_transfer
```

Inspect `WaitingUpright`, `TransitionEquipBow` and `TransitionUnequipBow`
from the front and both sides. The left hand catches the upper limb on
frame 2. Both hands touch the wood on frames 4 and 6. In between, the
right hand supports the bow while the left turns over to take the handle.
The return plays frames 8 through 1 of the same motion in reverse.
Frame numbers start at zero.

`forest_transfer.json` stores the bow path, world orientations of the
clavicle, upper arm, forearm and palm, and three finger shapes per hand.
The grip markers use centimetres in the palm frame. Bow coordinates use
native sprite pixels. `forest_grasp.py` projects the interpolated wrist
and arm rotations onto the grip without stretching the links. The dense
test checks finger intersections, attachment to the strap, clearance of
the equipment, and both string ends halfway between exported keys as well
as at each key. The pass covers drawing and stowing the bow. Check the
join to loading separately when changing the last equip pose.

#### Loading an arrow and aiming

Start with the transfer above. This step covers the equip and idle joins,
loading and unloading, both aim poses and the two transitions between them.

```sh
export FOREST_DRAW=../draw/RobinHood.glb
python "$tools/forest_draw.py" "$FOREST_TRANSFER" "$FOREST_DRAW"
python -m unittest test_forest_draw
FOREST_DRAW_DENSE=1 python -m unittest test_forest_draw
FOREST_TRANSFER="$FOREST_DRAW" FOREST_TRANSFER_DENSE=1 python -m unittest test_forest_transfer
```

In `forest_draw.json`, the first column of `reach` and `flight` counts
48 samples per pose. The latter records the nock in native pixels, a
unit shaft direction and the exposed length in metres. The hand reaches
the quiver on pose 1. The shaft emerges on the way to pose 2, the point
clears the rim, and the shaft points behind the head on pose 3. Both
halves of the cord reach the nock on pose 4. The reverse sequence visits
poses 5, 3, 2, 1 and 0, passing through pose 4 between keys.

Inspect the arrow at full size in a viewer that interpolates the GLB.
The `Arrow nock` parent keeps the shaft turning around the fingers. The
`Arrow point` child retracts as the shaft moves into the quiver. The
pass splits the existing triangles at the joint. The complete arrow
remains available to clips without those two animation channels.

`forest_stance.py` times the two steps and turns the boots about their
ground contacts. Its clock counts equip poses 0 through 9 and continues
to level and high aim at 15 and 17. The staff controls share this clock.
Check the clearance from the left shin during the turn, the stationary
soles during the draw and the staff behind the rear leg at high aim.

#### Shooting and returning to the ready pose

Use the draw export as input. The first frame may stay on screen while the
archer turns, so check both joins even in a viewer that skips the turn.

```sh
export FOREST_LOOSE=../loose/RobinHood.glb
python "$tools/forest_loose.py" "$FOREST_DRAW" "$FOREST_LOOSE"
python -m unittest test_forest_loose
FOREST_LOOSE_DENSE=1 python -m unittest test_forest_loose
```

In `forest_loose.json`, each shooting clip has two bow poses between
the shared aim and ready poses. The arm rows start with a time in
48ths of a pose, followed by world quaternions for the shoulder,
upper arm, forearm and palm. Staff adjustments follow the shot clock
while the boots remain planted.

Inspect the first 40 ms in slow motion. Both halves of the string follow
the nock as the fingers open. The arrow separates, flies forward at full
length and disappears on the projectile event at pose 1. Its visibility
track uses a step at the event. The final pose matches the start of
`TransitionLoadingBow`, including the hidden arrow. The dense test
checks the equipment and fingertips at every export key and midpoint.

#### Removing the arrow

Use the release export to fit `ExtractingArrowBow`. The draw and both
shots share its final ready pose.

```sh
export FOREST_WITHDRAW=../withdraw/RobinHood.glb
python "$tools/forest_withdraw.py" "$FOREST_LOOSE" "$FOREST_WITHDRAW"
python -m unittest test_forest_withdraw
FOREST_WITHDRAW_DENSE=1 python -m unittest test_forest_withdraw
```

In `forest_withdraw.json` the arm, staff and shaft curves use 48 samples
per pose interval. The bow corrections follow the existing sweep. Recoil
turns the rear boot around the ball of the foot before Robin straightens
up. Compare poses 0 and 4, then 1 and 3. Each pair should coincide.

The point stays in the left sleeve until the fingers close at pose 5.
The right hand draws the shaft away from the sleeve, opens and lets it
slide out at pose 8. Visibility changes on the event at pose 9. Check
the approach and release at eight samples per exported interval. A test
of the entire shaft against the body alone can miss a finger crossing
while the point is still in the sleeve.

#### Falling with the bow

Fit `DyingBow` and copy its final pose to `BeingDeadBow`. Both clips
use the empty bow. Keep the left hand on the handle while the right
hand passes inside the curve of the bow.

```sh
export FOREST_COLLAPSE=../collapse/RobinHood.glb
python "$tools/forest_collapse.py" "$FOREST_WITHDRAW" "$FOREST_COLLAPSE"
python -m unittest test_forest_collapse
FOREST_COLLAPSE_DENSE=1 python -m unittest test_forest_collapse
```

In `forest_collapse.json` the eight native poses drive the pelvis,
spine, head and quiver mount. The leg, arm, bow and staff rows use
48 samples per interval. Leg rotations are local to the parent joint.
Arm rotations describe the shoulder, upper arm, forearm and palm in
world space. The equipment rows give the center in sprite pixels and
the world quaternion, followed by the three scale factors for the bow.

Check the fall from the side in a GLB viewer. The rear boot pivots
before the right knee takes the weight. The boots rise briefly on
impact, then settle. The `travel` rows give the horizontal displacement
in sprite pixels at fractional poses. The skinned surface defines the
floor. Subtracting `SpriteOrigin` at render time preserves the sprite
anchors throughout the fall, including the action event at pose 7.
The dense test checks both hands, the bow, strings, quiver and staff
at every exported key and midpoint, including the resting clip.

#### Pick up, carry and set down Robin

Use the forest preview with the articulated hands and the two restored
carriers after foot placement. The carriers need the native carry clocks
and Merry Man C needs his standing club grip. Keep the sources separate
from the output. The passenger controls are part of `forest_stow.json`.

```sh
export CARRIER_GLB_DIR=../paired
mkdir -p "$CARRIER_GLB_DIR"
cp "$FOREST_COLLAPSE" "$CARRIER_GLB_DIR/RobinHood.glb"
for actor in LittleJohn MerryManC
do
  python "$tools/carrier_hoist.py" "../clean/$actor.glb" "$CARRIER_GLB_DIR/$actor.glb"
  python "$tools/carrier_contacts.py" "$CARRIER_GLB_DIR/$actor.glb" "$CARRIER_GLB_DIR/RobinHood.glb"
done
FOREST_STOW_GLB="$CARRIER_GLB_DIR/RobinHood.glb" python -m unittest test_carrier_hoist test_forest_stow
```

In the 3D preview, put both actors at the same map point. Use direction
`(carrier - 4) & 15` for Robin. Use the `LittleJohn` passenger actions
for John and the `PeasantC` actions for Merry Man C. During pickup and
release, align each pair by its native frame boundaries. Both actors hold
the last pose through its wait. During the standing and walking loops,
keep Robin in the single `BeingCarried` pose. The shoulders stay level
while the carrier shifts his weight and plants each foot.

The `support` rows in `carrier_hoist.json` contain local arm rotations at
16 intervals per pose change. John uses both arms and carries his staff
on his back. Merry Man C supports Robin with his left arm and keeps his
club in his right hand. The `origins` rows are projection offsets for
sprite rendering in native pixels. Leave them out of the 3D contact check.
The paired check tests the bodies, equipment, club grip and planted boot
at the combined keys and midpoints. At native poses it also checks that
the supporting hand or forearm of each active arm reaches Robin.

To inspect both actors together, use the same frontend dependencies and
unpacked data as the campaign viewer. Run from `output/cast` with
`CAST_DATA` pointing to the unpacked Data directory. The output folder
contains a local copy of each body with only the relevant clips.

```sh
python "$tools/../carry_viewer.py" "$CAST_DATA" "$CARRIER_GLB_DIR" tools ../carry
```

Open `../carry/index.html` in a browser. Use the arrow keys to step and turn.
Append `?carrier=MerryManC&facing=11` to open the other pair at a specific
angle. The viewer accepts `LittleJohn` or `MerryManC` and facings 0 to 15.
Compare the end of the lift with the start of the release, then check the
supporting arm from the side in the walk. The depth test compares the front
surfaces where both rendered sprites have body pixels. Disable it to inspect
the two unmasked sprite layers in draw order. The original sprites already
contain cutouts. Both scores use native pixels before zoom and omit shadows.

#### Drawing the staff and leaning on it

Start with the articulated forest preview after the bow fall and the
complete motion bank. The latter supplies the four action names, native
timestamps and event metadata. The preview supplies the mesh, standing
pose, hand joints and stowed bow. Both inputs stay intact.

```sh
export FOREST_RELAX=../rest/RobinHood.glb
python "$tools/forest_relax.py" "$FOREST_COLLAPSE" ../clean/RobinHood.glb "$FOREST_RELAX"
FOREST_RELAX_DENSE=1 python -m unittest test_forest_relax
```

In `forest_relax.json`, poses 0 through 96 form a continuous draw with
16 intervals per pose change. Poses 97 through 103 finish the breathing
loop and the glances to either side. Each arm row holds world quaternions
for the shoulder, upper arm, forearm and wrist. The hand pass wraps the
fingers around the shaft and eases them open at release. The other body
rotations are local. Hip, quiver mount and clasp translations use
centimetres. Staff and bow centres, cord displacement and sprite origin
use native pixels. The two studs remain attached to the straps. The
lower clasp retracts while the quiver pivots about the upper stud.

Inspect `TransitionWaitingUprightWaitingUprightBored` from behind, then
from the side. The right hand takes the staff from the back, the left
boot steps out and both hands meet the staff at pose 4. The right hand
settles on the hip as the left plants the staff. The five return frames
revisit draw poses 5 through 1 on their own clock. Each transition ends
with a joining sample for the next idle. The longer holds in
`WaitingUprightBoredRandom` keep the gaze steady before the next turn.
The dense check samples four times per exported interval and compares
the return to the same samples in reverse. It checks fingers, forearms,
quiver, staff, bow, both strings and floor contact.

#### Raising the staff for combat

The action names use `Sword` for several weapons. Robin carries his
quarterstaff into `WaitingSword`. Keep the preceding draw in the input GLB
so both actions share the exact pickup.

```sh
export FOREST_GUARD=../guard/RobinHood.glb
python "$tools/forest_guard.py" "$FOREST_RELAX" ../clean/RobinHood.glb "$FOREST_GUARD"
FOREST_GUARD_DENSE=1 python -m unittest test_forest_guard
```

In `forest_guard.json`, the first 48 poses finish the raise after the
shared pickup. The next 32 turn the staff, 48 guide it over the shoulder
and 31 release the hands before the existing upright pose. The last three
poses control the breathing cycle. Each arm row starts with the approach
and grip weights, then the four world rotations used for the idle draw.
The lower action retraces the last part of the raise and passes the
weight to the left hand while the right reaches behind the back. The
staff stays outside the loop formed by the bow and string. The quiver
swings clear on its upper stud and the lower clasp closes as the hands
release.

Check the handoff in the viewer with
`?bank=RobinHood&clip=TransitionLoweringSword&direction=11&frame=3`.
The tests check the shared poses, the planted ankle in world space,
the hand contacts and whether the string wraps around the staff between
keys. The dense test also checks the final skinned triangles.

Append the taunt to the guard model and check the exported gesture.

```sh
export FOREST_PROVOKE=../provoke/RobinHood.glb
python "$tools/forest_provoke.py" "$FOREST_GUARD" ../clean/RobinHood.glb "$FOREST_PROVOKE"
FOREST_PROVOKE_DENSE=1 python -m unittest test_forest_provoke
```

In `forest_provoke.json`, poses 1 through 24 release the left hand, 25
through 40 plant the staff and present an open palm, and 41 through 56
curl the fingers towards the face. The right hand keeps one grip. The
staff stays planted during the beckon. The return reverses the path with
its own frame waits. Finger travel contributes to the timing so that the
hand can open before it leaves the shaft.

Use `?bank=RobinHood&clip=Provoking&direction=5&frame=2` to compare the
gesture against the sprite. Check the return from the opposite side too.
The tests cover the opening and closing poses, the seven sprite frames,
the hand release, staff contact and foot placement.

Append the high and low parries to the staff model.

```sh
export FOREST_PARRY=../parry/RobinHood.glb
python "$tools/forest_parry.py" "$FOREST_PROVOKE" ../clean/RobinHood.glb "$FOREST_PARRY"
FOREST_PARRY_DENSE=1 python -m unittest test_forest_parry
```

In `forest_parry.json`, the first 32 poses raise the block. The reverse
transition retraces the same path. `ParryingLowSword` starts in that block
and clears a low strike with a jump. The toes flex under the rear boot as
the heel lifts. The right hand keeps one grip while the left changes
spacing. The left foot touches down first and the knees absorb the landing.
The last pose matches frame 1 of `WaitingSword` (zero based).

The two tucked sprites use the same pose. The `travel` vector stores the
world displacement in metres between them. The builder inserts a short
ballistic arc between the two frame times and moves the sprite origin
with it. Use `?bank=RobinHood&clip=ParryingLowSword&direction=3&frame=3`
to check that the 3D character travels through the apex while the registered
sprite holds still. The playback tests check the motion of the estimated
center of mass, hand contact, ankle rotation and floor clearance.

Append the four combat steps to the same model.

```sh
export FOREST_STRIDE=../stride/RobinHood.glb
python "$tools/forest_stride.py" "$FOREST_PARRY" ../clean/RobinHood.glb "$FOREST_STRIDE"
FOREST_STRIDE_DENSE=1 python -m unittest test_forest_stride
```

`WalkingSword` and `StrafingRightSword` each use six poses. Both loops
start in the guard, travel 15 game pixels in 14 ticks and change supporting
feet on the second footstep. Robin leads with the front boot when advancing
and steps sideways with the rear boot first. The heel rotates about the
ball of the foot. The tests follow a fixed patch of the boot sole with
uniform travel added to the in-place motion.

`WalkingBackwardsSword` and `StrafingLeftSword` use the same poses in
reverse order. The frame holds belong to the pose being displayed, so
reversing the key times would shift both footsteps. The exporter adjusts
the whole pose and `SpriteOrigin` together for the reverse clock. The
viewer subtracts that marker before converting the joint transforms to
single precision. Compare frame 2 of `WalkingSword` with frame 3 of
`WalkingBackwardsSword` at the same facing, using zero-based indices.

Apply the optional costume palette once to the finished preview.

```sh
export FOREST_PALETTE=../palette/RobinHood.glb
python "$tools/forest_palette.py" "$FOREST_STRIDE" "$FOREST_PALETTE"
python -m unittest test_forest_palette test_fastbake
```

The sprite renderer reads `_SPRITE_TINT` on the body, staff, bow and
quiver. Each vertex receives four unsigned bytes. Divide RGB by 128 and
multiply the display-space texel or vertex color before lighting. The fourth
byte must be 255. Missing attributes give a unit multiplier. The browser
applies this only to the live sprite. Ordinary 3D views use the original
materials and vertex colors. The GLB comparison test checks every existing
buffer byte, animation and material against the input.

Check matched frames at all 16 facings. Compare the foreground colors only
where both sprites have body pixels and check the masks separately. A color
change must preserve the rendered body and shadow masks exactly. Review the
full-size model at the same pose and zoom before publishing the new gallery.

Little John has a separate palette for the articulated model. Use the
same bank before and after the color pass to isolate its effect.

```sh
export JOHN_BODY=../clean/models/LittleJohn.glb
export JOHN_PALETTE=../palette/LittleJohn.glb
mkdir -p "$(dirname "$JOHN_PALETTE")"
python "$tools/john_palette.py" "$JOHN_BODY" "$JOHN_PALETTE"
python -m unittest test_forest_palette
```

The pass shades the leather cape, sleeves, tunic, belt, hands, hose,
boots and staff. It leaves John's head and neck alone. Check the back of
the cape in `WaitingUpright` and the boot cuffs as the legs cross in
`WalkingCarryingOnShoulders`. Include combat and crouching in the review
to catch color changes that only work in the standing pose.

#### Fit the bow harness

Run this pass once on the smooth preview. Use `$FOREST_STRIDE` for the
input if you skipped the sprite palette. Keep the two GLBs for comparison.

```sh
export FOREST_HARNESS=../harness/RobinHood.glb
python "$tools/forest_harness.py" "$FOREST_PALETTE" "$FOREST_HARNESS"
python -m unittest test_forest_harness
(
  for stage in TRANSFER DRAW LOOSE WITHDRAW COLLAPSE
  do
    export "FOREST_$stage=$FOREST_HARNESS" "FOREST_${stage}_DENSE=1"
  done
  FOREST_FINGERS="$FOREST_PALETTE" python -m unittest test_forest_transfer \
    test_forest_draw test_forest_loose test_forest_withdraw test_forest_collapse
)
```

The last command uses the input preview as the clock reference. The pass
refits thirteen existing clips. It redistributes opposing turns around the
spine while retaining the position and orientation of the upper chest.
Check the belt, diagonal strap and shoulder from the back at pose 2 of
`TransitionEquipBow` and pose 7 of `ExtractingArrowBow`. During extraction
the arrow follows a point on the moving sleeve until the hand closes.
During release the nock travels in a straight line in world space.

The seven forward paths in `forest_harness.json` share poses with the
reverse and stationary clips. There are 48 samples per pose interval.
The `motion` rows give a translation followed by a rotation vector in
radians for the staff, then the same pair for the quiver mount. Both
use their parent's axes. Staff translations are in metres and mount
translations are in centimetres. Rows are 12 samples apart, or six
during arrow extraction. The shaft follows `staffSamples` on the clip's
actual clock. Keep all game poses when changing those samples.

The `reach` pairs record sample number and shoulder travel in game pixels.
Each `elbow` row gives the start, peak, end and a local rotation vector.
The `offsets` rows adjust the projection in three axes, in game pixels,
once per pose. Compare all 16 directions after a change. Check the joined
poses in the viewer as well. Loading, aiming and starting a level shot
should produce identical sprites at their shared pose.

Build the campaign viewer with the new model in its own folder and the
viewer output in `../robin` next to the gallery. Regenerate the gallery
index to include the Robin animations link.

#### Fit the shoulder lift, balance, walk, descent and jumps

Start with the articulated Robin preview and Little John's smooth bank.
Both inputs should still have their character filenames. Keep the output
separate while checking the lift and descent.

```sh
export SHOULDER_LOOPS=../shoulder-loops
python "$tools/shoulder_support.py" "$FOREST_HARNESS" "$SHOULDER_LOOPS/RobinHood.glb"
python "$tools/shoulder_support.py" "$JOHN_PALETTE" "$SHOULDER_LOOPS/LittleJohn.glb"
python -m unittest test_shoulder_support

export SHOULDER_CLIMB=../shoulder-climb
python "$tools/shoulder_climb.py" "$SHOULDER_LOOPS/RobinHood.glb" "$SHOULDER_CLIMB/RobinHood.glb"
python "$tools/shoulder_climb.py" "$SHOULDER_LOOPS/LittleJohn.glb" "$SHOULDER_CLIMB/LittleJohn.glb"
python -m unittest test_shoulder_climb

export SHOULDER_READY=../shoulder-ready/LittleJohn.glb
python "$tools/shoulder_ready.py" "$SHOULDER_CLIMB/LittleJohn.glb" "$SHOULDER_READY"
python -m unittest test_shoulder_ready

export JOHN_GESTURES=../john-gestures/LittleJohn.glb
python "$tools/john_gestures.py" "$SHOULDER_READY" "$JOHN_GESTURES"
python -m unittest test_john_gestures

export JOHN_GAIT_SOURCE="$JOHN_GESTURES" JOHN_GAIT=../john-gait/LittleJohn.glb
python "$tools/john_gait.py" "$JOHN_GAIT_SOURCE" "$JOHN_GAIT"
python -m unittest test_john_gait

export JOHN_PROVOKE=../john-provoke/LittleJohn.glb
python "$tools/john_provoke.py" "$JOHN_GAIT" "$JOHN_PROVOKE"
python -m unittest test_john_provoke

export JOHN_GUARD=../john-guard/LittleJohn.glb
python "$tools/john_guard.py" "$JOHN_PROVOKE" "$JOHN_GUARD"
python -m unittest test_john_guard

export JOHN_LOW_PARRY=../john-low-parry/LittleJohn.glb
python "$tools/john_low_parry.py" "$JOHN_GUARD" "$JOHN_LOW_PARRY"
python -m unittest test_john_low_parry

export JOHN_DRAW=../john-draw/LittleJohn.glb
python "$tools/john_draw.py" "$JOHN_LOW_PARRY" "$JOHN_DRAW"
python -m unittest test_john_draw

export JOHN_FOOTWORK=../john-footwork/LittleJohn.glb
python "$tools/john_footwork.py" "$JOHN_DRAW" "$JOHN_FOOTWORK"
python -m unittest test_john_footwork

export JOHN_EXCHANGE=../john-exchange/LittleJohn.glb
python "$tools/john_exchange.py" "$JOHN_FOOTWORK" "$JOHN_EXCHANGE"
python -m unittest test_john_exchange

export SHOULDER_JUMP=../shoulder-jump
python "$tools/shoulder_jump.py" "$SHOULDER_CLIMB/RobinHood.glb" "$SHOULDER_JUMP/RobinHood.glb"
cp "$JOHN_EXCHANGE" "$SHOULDER_JUMP/LittleJohn.glb"
python -m unittest test_shoulder_jump
```

Little John and Robin share the same world position. Rotate Robin eight
facings from John and draw his sprite last. John's walk repeats every
28 ticks. Robin's balance takes 50 ticks and continues independently.
Compare all 224 combinations of their native frames in all 16 directions.
The combined cycle repeats after 700 ticks at normal speed.

The support file gives John's braced joint transforms, both characters'
shared origin in game pixels and Robin's fixed ankle targets. The eight
balance poses carry local joint rotations, hip and equipment translations,
and knee headings in degrees. Fit the arms and spine against the silhouettes
from all facings, keeping the staff clear of the quiver and the ankles clear
of John's fingers. Check neighboring spine joints separately at full size.
Opposing bends can hide in a good silhouette. Interpolate the controls on
the uneven game clock and solve both legs again at each sample.
The walking pass keeps the cape and hands in place while the boots roll
from heel to toe. The tests add two pixels of forward travel per tick,
then measure planted foot slip and check contact between keyframes.

The lift and descent each last 20 ticks. The six pose starts on the way up
are ticks 0, 5, 9, 12, 15 and 18. The descent reverses the poses on its own
clock and repeats the final pose. Keep both actors on the same timeline
during these two clips. The last lift pose comes directly from the first
balance pose on each character.

In `shoulder_climb.json`, the climber has five authored poses before the
join. The carrier holds the first of his two authored poses for four frames.
The step rows contain the ankle position in game pixels, sole yaw, pitch
and roll, then knee direction in degrees. The palm controls define the
local hand axes, elbow swivel in degrees and the share of axial rotation
assigned to the forearm. Gear rows start with a fractional pose index
followed by staff and quiver offsets in the same units as the bow harness.

Inspect the open hands on the cape in poses 1 through 3, the right boot on
John's cupped hands in poses 2 and 3, and both soles on his shoulders from
pose 4 onward. The export tests check contacts at every key and midpoint.
Compare the actors together as well as separately. The passenger sprites
have cutouts where the other actor's hands or head show through.

John can offer his hands, wait for a climber, and stand back up without
lifting anyone. The first three columns in `shoulder_ready.json` set his
upright stance and two reaches. A fourth column brings his hands to his
chest when the passenger jumps off. The remaining poses come directly
from the boost, including the entire cupped hand pose. Each rotation row
uses local XYZW quaternions. The upright loop breathes twice in 78 ticks.
Check the wrists and the planted soles at the joins as well as inside
each action. The return from helping plays the approach in reverse with
its own timing. The jump release follows a separate arc.

The gesture pass uses the same upright key to start folding the arms and
whistling. `john_gestures.json` contains the two poses to fold the arms,
four to cup the hands at the mouth, then four for the idle variation.
The whistle lasts 41 ticks. Check the hands at ticks 12 and 15 and
through tick 28, when the three-tick release starts. Inspect the side
view as well as the front. During the idle variation the right hand
leaves the opposite sleeve, reaches the chin and settles back across
the other arm. At the closing key the stance matches the idle loop.

John's upright walk, run and six start, stop and speed changes have
separate motion curves. All 16 facings of each stair and turning pose
match specific frames of his walk. Check the index lists in
`john_gait.WALK_POSES` before using another character's bank. The stair
cycle closes on the first step. Turning holds its last pose.

In `john_gait.json` each `steps` row starts with a 10 ms sample number,
then hip position, sprite origin, hip rotation, staff position, staff
rotation and the two boots, left first. Each boot has an ankle position,
rotation from a level sole, knee heading and toe flexion. Positions use
native pixels. Rotations use rotation vectors in degrees relative to the
rest joints. Each `upper` row is spaced four samples apart and gives the
spine and head, left arm and right arm in `john_gait.JOINTS` order.
The final held pose or loop closure is added during export.

When checking ground contact, follow the patch of leather touching the
floor as the heel rolls onto the toe. In the walk artwork that patch
moves back about 2.4 pixels per pose. The game advances four map units
at each walking pose. The export keeps that distance, the waits and all
sound cues. In the run, both the fitted foot motion and map advance
are seven units per pose. Check the hands and staff at full size and
the projected silhouette at native size. During braking, isolate the
brown boots below the knees in the 16-view hull. Track the low part
of each boot along the direction of travel. John brings the trailing
foot forward at different times when slowing to a walk and stopping.
The playback tests check this depth and the shin angle relative to the
sole. A close silhouette can still hide an ankle bent too far back.

John's taunt uses seven distinct poses in eleven frames. Trace the shaft
and skin-colored clusters separately across all 16 directions. His right
hand plants the staff at tick 5 and keeps it still through tick 24. His
left hand rests at his hip, reaches forward palm up and curls inward.
On the return it skips the hip pose. Check the fingers against the belt
between ticks 5 and 8, especially in the side view.

In `john_provoke.json`, each stance row gives hip XYZ in native pixels,
left and right knee headings in degrees and the finger curl fraction.
The staff controls give XYZ and a rotation vector in degrees for the
opening pose, high swing and plant. The two swings use different timing.
The grip solver keeps the right palm at the same point on the staff
through both arcs. The export tests also sample between the GLB keys.

John's guard and taunt share the same footing in `john_combat.BOOTS`.
Each boot uses ankle XYZ, a rotation vector from level in degrees and
toe flexion. The ball of the rear foot carries weight with the heel up.
Check the estimated center of mass against both soles and the ankle
angles throughout each movement.

The six rows of `john_guard.json` cover four breathing poses, the middle
of the block and the full parry. Each stance row ends with the positions
of both palms along the shaft, left first. The right hand stays put and
the left widens the grip as the staff comes up. Check that the full parry
matches the end of the entry. The first recovery frame is already the
middle pose. Returning from there takes twice as long as raising the
staff through that part of the arc.

John jumps over a low cut in `ParryingLowSword`. The right boot pushes
off last and the left lands first. The action starts at the full block
and returns directly to `WaitingSword`. Keep both copies of the tucked
pose at the apex. Their projections agree while the center of mass
continues along a parabola. The final landing sound belongs to the first
frame back in guard.

The four middle poses in `john_low_parry.json` cover loading the legs,
takeoff, the tuck and descent. The staff position is relative to the
hips. Boot rows give ankle XYZ in native pixels, a rotation vector from
a level sole, knee heading and toe flexion in degrees. The roll tables in
`john_combat.json` give the same values without knee heading at measured
points as each heel rises. Both the low parry and the draw use these
contacts. Check the soles between keys in the exported GLB.

John takes the staff from his back in `TransitionRaisingSword`. Compare
the second pose with the third. The right palm is still open in the
second and grips the shaft in the third. Keep that hand at 6.24 pixels
from the staff center through the swing. The left catches the staff as
John enters `WaitingSword`. All eight poses in `TransitionLoweringSword`
match the draw in reverse order, with different waits. Preserve the final
hold in each clip. Compare both flights with the floor at full size and
the registered poses against the sprites at native resolution.

In `john_draw.json`, positions are in native pixels and rotations are
rotation vectors in degrees. Each staff row gives the center and unit
direction. Arm rows start with a phase in twelfths of a mean game tick,
then give the shoulder, upper arm, forearm and wrist rotations. Curl
rows give phase, finger closure and thumb opposition relative to guard.
The upright staff has interchangeable ends. The draw uses the opposite
end labels at rest to keep the near hand on the same piece of wood
through the swing. Recheck that symmetry if the mesh or tint changes.

John keeps facing his opponent during combat movement. His four loops
each last 14 ticks and cover 15 map units. The right boot leads the
forward walk. The left boot leads `StrafingRightSword`, which moves
toward screen right at facing 8. Both start in guard. The two opposite
actions start one pose earlier in the cycle and reach guard at tick 11.
Match the six registered poses in reverse order across all 16 views.
Keep the original waits, advances and sounds for each direction.

The two records in `john_footwork.json` contain the shared pose controls
in native pixels and degrees. The staff rows hold XYZ and rotation.
The `heel` values set the rear boot pitch. Each foot has two airborne
positions. The right foot also gives rotation and toe bend. Follow the
lowest patch of the sole as the rear heel rolls up and the toe bends.
Test planted feet with uniform travel over a complete cycle in the GLB.
The engine applies its own map distances on entry to each native frame.

The two `balance` tables per record give the estimated center of mass
relative to guard at ticks 1 through 13 on the two clocks. Each table
runs from guard in increasing pose order. When fitting new keys, hold
the paired sprite projections together and limit acceleration on the
actual playback clocks, including the loop seams. Check the right
forearm against the tunic as the staff descends.

The four short parries and four strikes use the `Smalltalk` action names.
They share the first guard pose and a 14-tick clock. Keep all six sprite keys.
The two impact frames match at every facing. In both low parries the
recovery also repeats the first windup. In `john_exchange.json` store
each distinct pose after guard once, in order of first appearance.
Positions use native pixels. The two grip distances run from the center
of the oriented pole toward its positive end. Fit their signs by
following the hands across the entire action. The last three staff
values are a rotation vector in degrees relative to the guard pose.
Joint rotations are relative to bind. The 13 interior balance samples
give the center of mass relative to guard. The parries settle at both ends.
The strikes return through guard with matching entry and exit velocity.

On the right strikes both hands slide toward the negative end. The
positive tip travels forward. Both signs reverse for the left strikes.
Check the tip against the enlarged front and side views at ticks 7 and
10. The low attacks reach shin height and the high attacks pass above
the waist. Check both recovery arcs between frames. The left forearm
passes close to the tunic on the low right sweep.

Inspect the low left windup face on. At ticks 2 and 12 the left hand
leaves the staff while the right hand guides it. Trace the fingers as
the shaft clears the thumb, then check the catch at tick 5 and the
return to guard. The playback tests sample the exported tracks and
their midpoints to catch intersections during the release and the hold.

The two assisted jumps start on the first balance pose. John starts to release
Robin on the same tick and takes eight ticks to return to standing.
Robin takes seven ticks to spring forward or eleven to reach up. Keep
the two clocks separate. The contact tests use opposite facings and a
shared map position during takeoff. At a jump line the game can change
Robin's facing and move him to a new position independently of John.

In `shoulder_jump.json`, each launch has three more poses after balance.
The leg rows give ankle XYZ in native pixels, yaw, pitch, roll and knee
heading in degrees. Each surface row gives a sample index and the left
and right height corrections in pixels for the moving cape. The short
`rightHeel` track moves the boot sideways along the collar at the start
of each crouch. Recheck both boot
contacts whenever the carrier, knee direction or foot angle changes.
Inspect the path between the repeated crouch frames and the next order.
The flight rows hold the upward reach followed by the five poses of
the long jump. Interpolate the stowed staff relative to the chest.
The long jump follows an in-place gravity arc for inspection. Register
each native pose separately so the engine still supplies travel between
the actual jump lines.

Build an offline comparison with the same dependencies as the carrying
viewer. Put it beside the scale gallery, then refresh the gallery index.

```sh
python "$tools/../carry_viewer.py" "$CAST_DATA" "$SHOULDER_JUMP" tools ../shoulders --shoulders
```

Open `../shoulders/index.html`. The two sprite panes step through the
original frames while the 3D view plays the interpolated motion. By
default Robin draws last. Turn on the depth test to inspect how the two
surfaces overlap. The Walk chapter spans the full 700-tick cycle. Open
`?phase=walk&pose=61&facing=11` to jump to the 61st pose at facing 11.
The other climb chapters are `climb-up`, `balance` and `climb-down`. Pose
numbers start at 1 within each chapter. The fitted jumps add two alternate
endings. Try `?phase=long-jump&pose=3&facing=5` for the crouch or
`?phase=jump-up&pose=5&facing=5` for the reach. The sprite panels and
scores follow Robin alone after release. The 3D view continues with
both models and applies example travel of eight game units per tick
forward or fifteen upward. Check the ends of the staves as they pass.

### Fit Robin's bow during upright travel

Start with the smooth forest preview after the two shoulder jumps.
This pass adds the bow and both halves of the string to ten actions.
It preserves the staff, quiver, leg poses, sprite origins and clocks.

```sh
export FOREST_PACK=../packed/RobinHood.glb
python "$tools/forest_pack.py" "$SHOULDER_JUMP/RobinHood.glb" "$FOREST_PACK"
FOREST_PACK_DENSE=1 python -m unittest test_forest_pack
```

In `forest_pack.json` each row starts with a smooth sample index.
The next three arrays adjust the head, left arm and right arm. Use
local rotation vectors in radians, in upper arm, forearm and hand order.
The last nine values give the bow handle position, rotation vector from
the backward-facing mount and string contact point. Positions use native
pixels in the upper torso frame. The string can slide over the tunic.
Both ends stay tied to the tips.

Fit the two visible limbs of the bow in side views, then check the
diagonal from behind. In the 16 original facings, look for the narrow
warm pixels beside the straight staff. Follow the lower tip past the
right glove and thigh through the entire stride. A bow rigidly fixed
to the quiver can pass through the hand between frames.

The stairs and turn reuse the walking poses. The turn has extra samples
before its second pose to clear the quiver. The run-to-walk transition
shares its first and last poses with the two loops. The dense test
subdivides every interval four ways and checks the skinned sleeves,
equipment and string. It also checks whether the staff passes through
the loop formed by the bow and string.

### Plant Robin's running steps

Start with the upright bow pass. The run takes 640 ms. It keeps all sixteen
game poses, their seven-pixel advances and their four smooth samples per
interval. During each step the load moves from heel to toe, then both boots
leave the ground. The two flights follow gravity, including the one across
the loop seam. The run-to-walk transition starts in that same flight and
ends on the first walking pose.

```sh
export FOREST_GAIT=../gait/RobinHood.glb
python "$tools/forest_gait.py" "$FOREST_PACK" "$FOREST_GAIT"
FOREST_PACK="$FOREST_GAIT" FOREST_PACK_DENSE=1 python -m unittest test_forest_gait test_forest_pack
```

In `forest_gait.json` each row contains the smooth sample index, hip offset,
extra sprite registration, left boot and right boot. A boot has an ankle
position, a rotation vector relative to its level sole, a knee heading
and a toe bend. Positions are in native pixels and angles in degrees.
The offset moves the skeleton and loose gear together. The registration
only changes sprite placement.

The run was fitted to all sixteen views with a fixed heel-to-toe path
during support. When editing it, check the skinned soles with forward
travel added back in. The lowest vertex can change each sample as the
boot rolls. Test its motion against the same vertex in the adjacent
sample. The playback tests also check airborne acceleration, equipment
clearance and the two clip boundaries at four subdivisions per interval.

### Strike a practice target with Robin's staff

Use the articulated forest preview after the running pass and the full
animation bank that supplied its clocks. The bank provides the event and
seven frame durations. The preview supplies Robin's body, guard grip,
boots, bow and quiver.

```sh
export FOREST_BEFORE_TARGET="$FOREST_GAIT"
export FOREST_TARGET=../practice/RobinHood.glb
python "$tools/forest_target.py" "$FOREST_BEFORE_TARGET" ../clean/RobinHood.glb "$FOREST_TARGET"
python -m unittest test_forest_target
```

In the viewer, open `?bank=RobinHood&clip=HittingTarget&direction=12&frame=3`.
Check the impact from the side and watch the return from behind. The
actor turns on frame 0, strikes on frames 3 and 4, and activates the
target on frame 4. The wind-up takes five ticks to reach the impact
from frame 1. The return to that same pose takes two ticks.

The four distinct poses in `forest_target.json` come from all sixteen
facings. The staff center uses game pixels relative to the sprite anchor.
The signed positions of the palms run along the shaft from its center.
The left hand anchors the rear grip while the right hand slides along
the wood. The `swing` rows adjust the staff and both arms between poses.
They contain a tick, translation and rotation for the shaft, then four
rotation vectors per arm from shoulder to wrist. Angles use degrees.

The `mass` rows describe the center of mass in game pixels at each tick
of movement. Keep the leading foot fixed and roll the rear heel on the
skinned toe while solving the knees. The `bow` rows contain the handle,
orientation and string contact in chest space at quarter-tick intervals,
using the same units as the upright bow pass. Check both cord segments
against the sleeves, thighs and staff between keys.

### Block and strike with Robin's staff

Start with the practice strike export. Run from `output/cast` with the
same complete bank for the six frame durations and contact cue.

```sh
export FOREST_BEFORE_EXCHANGE="$FOREST_TARGET"
export FOREST_EXCHANGE=../exchange/RobinHood.glb
python "$tools/forest_exchange.py" "$FOREST_BEFORE_EXCHANGE" ../clean/RobinHood.glb "$FOREST_EXCHANGE"
python -m unittest test_forest_exchange
```

In the viewer try
`?bank=RobinHood&clip=ParryingLowLeftSmalltalk&direction=3&frame=3`.
Turn to direction 12 for a side view of the forward hand and the
bottom end of the staff. Check the string behind the thigh on the way
back to guard.

The four parries and four strikes start with the `WaitingSword` grip. The
game turns Robin towards his opponent. Keep the action in that local
frame. Ticks 7 and 10 show the same contact pose, with the event on
the second copy. Both low parries revisit the tick 5 pose at tick 12.
The other six actions have distinct return poses. The closing key at tick
14 meets the waiting pose, including the twist of the leg joints.

Add the straight strike, hit reaction and exhaustion after these exchanges.

```sh
export FOREST_BEFORE_IMPACTS="$FOREST_EXCHANGE"
export FOREST_IMPACTS=../impacts/RobinHood.glb
python "$tools/forest_impacts.py" "$FOREST_BEFORE_IMPACTS" ../clean/RobinHood.glb "$FOREST_IMPACTS"
python -m unittest test_forest_impacts
```

In `StrikingStraightSword` both palms slide. Watch the right palm pass the
center band and the left hand narrow its grip at frame 2 before widening
again at impact. The staff passes close to the forward boot. In
`BeingHitSword`, check the right knee from direction 3 and the quiver
beside the hat from behind. Both actions meet the two-handed guard at
either end. `BeingWeakSword` starts with the staff already lowered and
returns to that same tired pose. The game supplies the stars separately.

Each action uses its own tick sequence in `forest_impacts.py`. Index zero
in the pose controls is reserved for guard. The `mass` and optional
`mount.motion` tables have one row per tick, including the endpoint.
The `bow` rows follow the same interval at quarter ticks. A mount row gives
the offset in game pixels followed by the rotation vector in degrees about
the midpoint of the two strap studs. The bow and case move independently
to clear the legs and head. Keep repeated poses identical on these paths.

Run the grip trace independently of the model to see where each hand
slides. It reads `work/roster.json` and the sixteen embedded views in
`CastViewer/assets` from the cast directory.

```sh
export CAST_STAFF_SOURCE="$PWD"
python "$tools/staff_grip_trace.py" RobinHood ParryingLeftSmalltalk StrikingRightSmalltalk
python "$tools/staff_grip_trace.py" LittleJohn StrikingLowLeftSmalltalk --length 81
python -m unittest test_staff_grip_trace
```

The CSV gives the center in game pixels relative to the frame anchor
and a unit shaft axis pointing toward the grip farther from the center.
The signed positions `near` and `far` locate the two peaks along that
axis. The signs can flip if the hands exchange roles. Use `gap` to
compare spacing across poses. The two scores measure width and warm
colors beside the wood across views. Review rows with missing or
ambiguous peaks against enlarged sprites before choosing controls.

The right palm turns at the center band. The left slides from about
18 pixels to 26 on the high blocks and 21 on the low blocks. At contact
in the short strikes it slides inward to about 10 pixels on the right
strike or 12 on the left. Keep both palms closed on the moving shaft.

The rows in `forest_exchange.json` follow the practice strike units.
The first four controls cover the opening and three distinct poses.
A fifth control supplies a separate return where needed. A short
`bow` table follows these same poses. For moves that bring the
string close to a leg or sleeve, use 57 quarter-tick controls for
the bow and string. Keep the handle on the back as Robin bends.

On the left strikes the hip passes close to the quiver. The optional
`mount` table swings the case around a pivot midway between its two
studs. Each of the 15 rows contains a translation in game pixels and
a rotation vector in degrees, both relative to the spine. Leave the
cloth ends of the studs attached to the strap. Inspect the bottom rim
against the thigh, the grip of the bow against the case and the string
against the right forearm at ticks 5 through 7 and again on recovery.

The pose tests compare two points 35 pixels to either side of the staff
center with lines reconstructed from the sixteen facings. They also
sample the exported tracks between
keys for hand contact, equipment clearance and boot placement. Check
the enlarged silhouettes separately, especially the depth of the
crouch. A correctly aligned staff can hide a misplaced elbow or knee.

### Fit and verify the visible staff ends

On the forest model, run this once after the staff exchanges and reactions.
Save the input for the comparison. The cap assemblies move in by 1.54
game pixels at either end. The contact end stays planted in both idle
poses, the last part of the draw and the beckon. The right hand follows
the handle during the beckon after the forearm clears the bowstring.

```sh
export FOREST_LONG_STAFF="$FOREST_IMPACTS"
export FOREST_STAFF_LENGTH=../staff/RobinHood.glb
python "$tools/forest_staff_length.py" "$FOREST_LONG_STAFF" "$FOREST_STAFF_LENGTH"
FOREST_RELAX="$FOREST_STAFF_LENGTH" FOREST_PROVOKE="$FOREST_STAFF_LENGTH" \
  FOREST_RELAX_DENSE=1 FOREST_PROVOKE_DENSE=1 \
  python -m unittest test_forest_staff_length test_forest_relax test_forest_provoke test_staff_tip_trace
```

Measure the actual rendered ends as a separate check. This also works for
a different straight staff with `--length` set to its approximate span.
The length guides the search. Each side of the comparison gets its own
line and endpoints from the sixteen native views of each frame.

```sh
python "$tools/staff_tip_trace.py" "$FOREST_STAFF_LENGTH" \
  StrikingStraightSword BeingWeakSword BeingHitSword \
  StrikingRightSmalltalk StrikingLeftSmalltalk StrikingLowRightSmalltalk StrikingLowLeftSmalltalk \
  ParryingRightSmalltalk ParryingLeftSmalltalk ParryingLowRightSmalltalk ParryingLowLeftSmalltalk \
  > staff-tips.csv
```

The CSV reports both spans, the midpoint error, the angle in degrees and
the smaller and larger endpoint distances. All distances are in game
pixels in 3D. When only one end has strong support across views, the
tracer can compare that end alone. It records `only_visible_tip_error`
and leaves unknown spans and midpoint errors blank. Tip statistics count
each observed end once. An obscured tip adds no measurement.
Missing measurements carry a review note. Inspect unusual
spans in enlarged views, especially if a tip overlaps a foot, the bow
or a sleeve. The line estimator can mistake nearby pixels for a tip.

### Fit the stunned reaction

```sh
export FOREST_BEFORE_STUN="$FOREST_STAFF_LENGTH"
export FOREST_STUN=../stunned/RobinHood.glb
python "$tools/forest_stun.py" "$FOREST_BEFORE_STUN" ../clean/RobinHood.glb "$FOREST_STUN"
python -m unittest test_forest_stun
```

In `BeingStunnedSword` the right hand keeps the staff at the center
band. The other hand lets go in the first tick. Follow the left glove
in directions 7, 9 and 12. The second peak along the shaft is unreliable
here because the sleeve can cross the wood after the fingers let go.
The glove targets come from the warm cluster seen across the sixteen
views. Keep the glove clear of the hat brim as the elbow comes down.

The six frame starts fall at ticks 0, 1, 2, 3, 14 and 17. Two extra
control points keep the arm raised during the long fourth frame.
The last game frame carries the event. The closing key at tick 19
restores the guard and the grip. Check wrist speed with the hand and
first curl rotations composed so finger movement stays separate.

### Fit the strong straight strike

```sh
export FOREST_BEFORE_LUNGE="$FOREST_STUN"
export FOREST_LUNGE=../lunge/RobinHood.glb
python "$tools/forest_lunge.py" "$FOREST_BEFORE_LUNGE" ../clean/RobinHood.glb "$FOREST_LUNGE"
python -m unittest test_forest_lunge
python "$tools/staff_tip_trace.py" "$FOREST_LUNGE" StrikingStraightStrongSword
```

In `StrikingStraightStrongSword`, watch the boots in directions 8 and
12. The right boot supports the windup. The left foot passes it and
lands in front. Robin pushes the middle of the staff forward with both
hands. At ticks 12 and 14 the poses match exactly. Sound 95 plays on
the first of those two frames and the action event falls on the second.

Each row of `feet` in `forest_lunge.json` holds the tick, ankle XYZ in
world pixels, pitch and yaw in degrees, and the sole height. The ankle
height starts the leg solve. Measure the lowest skinned vertex again
after balancing. The two `roll` intervals use the left boot's calibrated
forefoot pivot. During the hop between ticks 10.14 and 11.77 both
soles rise and the center of mass follows a gravity arc. The sprite
anchor stays independent of that path.

Inspect the bowstring and both palms between ticks 2 and 5. The staff
arcs around the cord during the windup. Its extra swing controls leave
every measured shaft pose unchanged. Run the playback test at four
samples per stored interval to catch contact errors between keys.

### Lateral staff strikes

Start with the model that has the strong straight strike. The two
six-frame actions have separate poses for the windup, contact and
recovery. The first interval lasts a single tick. Keep the event on
frame 3 at tick 6 and return to the exact guard at tick 13.

```sh
export FOREST_BEFORE_LATERAL="$FOREST_LUNGE"
export FOREST_LATERAL=../lateral/RobinHood.glb
python "$tools/forest_lateral.py" "$FOREST_BEFORE_LATERAL" ../clean/RobinHood.glb "$FOREST_LATERAL"
python -m unittest test_forest_lateral
python "$tools/staff_tip_trace.py" "$FOREST_LATERAL" StrikingRightSword StrikingLeftSword
```

In `forest_lateral.json`, the first row is the guard. Rows 1 through
5 use the same units as the other staff exchanges. The two grip
stations slide independently. The palms determine the roll about the
staff axis. This keeps the wood from spinning as the aim crosses
behind Robin. Trace the visible ends in all sixteen views to check the
weapon independently of its joint coordinates.

Review the left strike between ticks 9 and 12 in particular. The near
hand passes in front of the face and the other hand passes close to
the bowstring. The butt must swing out in front of the right shin as
the leading arm returns. The `swing` offsets vanish at measured poses.
Run the clearance tests between keys, since a shaft can clear the body
in both adjacent sprites and cross a boot in between.

### Circular staff strikes

The right and left sweeps each have ten measured poses. A half sweep
uses the same poses and timing as the full sweep on that side. Keep all
four action IDs and names. The game holds frame 5 at tick 9 while it
changes the actor's heading. Baking an extra turn into the clip would
rotate Robin twice. The action sound plays on frame 3.

```sh
export FOREST_BEFORE_CIRCLE="$FOREST_LATERAL"
export FOREST_CIRCLE=../circle/RobinHood.glb
python "$tools/forest_circle.py" "$FOREST_BEFORE_CIRCLE" ../clean/RobinHood.glb "$FOREST_CIRCLE"
python -m unittest test_forest_circle test_staff_tip_trace
python "$tools/staff_tip_trace.py" "$FOREST_CIRCLE" StrikingRoundRightSword StrikingRoundLeftSword
```

In `forest_circle.json` each boot row gives the tick, pitch and yaw
in degrees, sole clearance and forward travel in game pixels. The
left boot advances on both attacks. In the right swing it also turns
out. In the left swing Robin instead pivots on the right heel. Check
the lowest skinned vertex at touchdown because the ankle height changes
with the bend of the shin.

Review the lower bowstring beside the right thigh on the right sweep,
then the staff returning past the bow and shin on the left sweep.
The tip tracer finds a consistent end in at least three facings.
Check both tips separately. In a single view a sleeve, bow or boot
can continue the shaft's silhouette beyond its end.

### Hiding under foliage

`WaitingHidden` loops one frame. The game uses a leaf cover for that
frame. Keep the existing foliage in the sprite pack. The GLB shows the
folded pose underneath, shared with the start of
`TransitionWaitingHiddenWaitingUpright`. The latter clip already
exists in the preview and needs its bow and ground contacts restored.

```sh
export FOREST_BEFORE_HIDE="$FOREST_CIRCLE"
export FOREST_HIDE=../hide/RobinHood.glb
python "$tools/forest_hide.py" "$FOREST_BEFORE_HIDE" ../clean/RobinHood.glb "$FOREST_HIDE"
python -m unittest test_forest_hide
python "$tools/staff_tip_trace.py" "$FOREST_HIDE" TransitionWaitingHiddenWaitingUpright
```

The game gives the first movement only 40 ms. The rise curve redistributes
motion within that interval while keeping the five sprite poses at ticks
0, 1, 3, 5 and 7. Check the left sleeve against the raised knee and the
staff between the bow and quiver throughout the turn. The left foot stays
planted until the trailing boot lands. Measure the lowest skinned boot
vertex as the shin changes angle. The last two samples must agree with
the start of `WaitingUpright` in every track, including the sprite anchor.

### Jump with the staff

The three armed jump actions share a single takeoff and landing path.
At 25 ticks per second the four takeoff sprites start at ticks 0, 2, 4
and 6. The game samples one flight pose at tick 8 and can hold it while
crossing the gap. The landing sprites start at ticks 10, 12, 14, 16 and
19 on this reference timeline. Continuous playback reaches the next
clip at each closing key. Keep all three action IDs and their separate
distance and sound fields.

```sh
export FOREST_BEFORE_LEAP="$FOREST_HIDE"
export FOREST_LEAP=../leap/RobinHood.glb
python "$tools/forest_leap.py" "$FOREST_BEFORE_LEAP" ../clean/RobinHood.glb "$FOREST_LEAP"
python -m unittest test_forest_leap
python "$tools/staff_tip_trace.py" "$FOREST_LEAP" TransitionWaitingSwordJumpingLongSword JumpingLongSword TransitionJumpingLongSwordWaitingSword
```

In `forest_leap.json` the entry velocity is in game pixels per tick.
The center of mass follows gravity between ticks 4 and 12. The jump
line supplies forward movement in the game. Add the approach travel
back when checking the left toe at takeoff. Follow the right heel at
touchdown, then check the change of support as that boot rolls flat.

The right palm carries the staff through the whole jump. The left arm
swings for balance and catches the shaft only after landing. Inspect
the lower bow tip at takeoff, the staff passing the right boot on
landing, and the final handoff to `WaitingSword`. Check these between
the measured poses as well as at the native frame times.

### Fit the forward falls with the staff on Robin's back

The upright and crouching falls use different footwork. Both reach the
same landing when the original frames coincide. The crouching clip joins
at tick 7, corresponding to tick 14 of the upright fall. The last three
poses and their in-betweens come from one curve. The resting action holds
the final pose with the same fingers, bow, string, staff and quiver.

```sh
export FOREST_BEFORE_FALL="$FOREST_LEAP"
export FOREST_FALL=../fall/RobinHood.glb
python "$tools/forest_fall.py" "$FOREST_BEFORE_FALL" ../clean/RobinHood.glb "$FOREST_FALL"
python -m unittest test_forest_fall
python "$tools/staff_tip_trace.py" "$FOREST_FALL" DyingUpright DyingCrouched BeingDead
```

In `forest_fall.json`, hips and staff positions are relative to the sprite
anchor in game pixels. Travel moves that anchor and the whole body in the
ground plane. Local joint angles use degrees from the bind pose. The bow
uses the same spine coordinates as `forest_pack.py`. Check the first knee
contact, the bowstring by the trailing thigh, and the staff passing the
boot on the way down. The exporter inserts extra keys around support
changes, independently of the timestamps used to draw the game sprites.

For the melee fall, forest Robin releases his staff as he goes down.
The action names still end in `Sword`. The two weapons behave differently
during the fall. The bow stays attached to the sling. The staff drops
between the knees, touches down at tick 3, tips flat at tick 8 and slides
to rest at tick 20. Both endpoints stop in world space even as Robin
settles. The resting clip takes its entire pose from the last moving key.

```sh
export FOREST_BEFORE_DROP="$FOREST_FALL"
export FOREST_DROP=../drop/RobinHood.glb
python "$tools/forest_drop.py" "$FOREST_BEFORE_DROP" ../clean/RobinHood.glb "$FOREST_DROP"
python -m unittest test_forest_drop
python "$tools/staff_tip_trace.py" "$FOREST_DROP" DyingSword BeingDeadSword
```

`forest_drop.json` uses quarter ticks for the body, hands and bow.
The shaft follows a separate trajectory in `forest_drop.py`. Check the
unobscured tip in side views as well as the gap between the legs. At
the landing the body hides the middle of the pole and the line detector
can pick up a boot or the bow. The playback tests check both ends against
the measured axis, plus ground and triangle contacts between export keys.

For the backward falls with the weapons stowed, check the right knee
lifting from the crouch and the hand passing the bowstring. The two
launches meet at tick 10 of `FallingBackUpright` and tick 8 of
`FallingBackCrouched`. The last three sprite poses agree in all views.
The exporter reuses the landing, including every extra support key.
`BeingUnconscious` continues that pose. `BeingDeadFallenBack` has its own
controls because the legs are straighter and the head turns to the side.

```sh
export FOREST_BEFORE_BACK="$FOREST_DROP"
export FOREST_BACK=../back/RobinHood.glb
python "$tools/forest_back.py" "$FOREST_BEFORE_BACK" ../clean/RobinHood.glb "$FOREST_BACK"
python -m unittest test_forest_back
python "$tools/staff_tip_trace.py" "$FOREST_BACK" FallingBackUpright FallingBackCrouched BeingUnconscious BeingDeadFallenBack
```

In the crouch, the lower tip briefly disappears against the boot. The
playback test compares the full staff with the measured center and axis.
It also measures the height of the bow, both strings and the quiver
against the ground while the actor is on his back.

For the armed backward fall, keep the center of the staff in Robin's
right palm. The game calls these three actions "Sword" even though forest
Robin carries a quarterstaff. The exporter derives the staff rotation from
the wrist after grounding each pose. The bent-knee unconscious pose shares
the final fall sample exactly. The straight-legged rest has its own grip
and body controls.

```sh
export FOREST_BEFORE_KNOCKBACK="$FOREST_BACK"
export FOREST_KNOCKBACK=../knockback/RobinHood.glb
python "$tools/forest_knockback.py" "$FOREST_BEFORE_KNOCKBACK" ../clean/RobinHood.glb "$FOREST_KNOCKBACK"
python -m unittest test_forest_knockback
python "$tools/staff_tip_trace.py" "$FOREST_KNOCKBACK" FallingBackSword BeingUnconsciousSword BeingDeadFallenBackSword
```

In the last pose the staff crosses the chest and right thigh in projection.
Check the side view as well as the tip measurements. The hand must stay
closed around the wood and the quiver must clear the hip at all times.

For the bow fall, the handle follows the left palm. Its axis and size
come from the fitted loading pose. The motion controls store only the
roll of the bow in the hand. Both ends of the string follow the actual
tips of the bent wood. The turn uses extra samples between ticks 3 and 7
so the lower tip passes clear of the shin and the upper tip clears the
staff. The bow action holds the last image for one tick.

```sh
export FOREST_BEFORE_BOW_FALL="$FOREST_KNOCKBACK"
export FOREST_BOW_FALL=../bow-fall/RobinHood.glb
python "$tools/forest_bow_fall.py" "$FOREST_BEFORE_BOW_FALL" ../clean/RobinHood.glb "$FOREST_BOW_FALL"
python -m unittest test_forest_bow_fall test_staff_tip_trace
python "$tools/staff_tip_trace.py" "$FOREST_BOW_FALL" FallingBackBow BeingUnconsciousBow BeingDeadFallenBackBow
```

The tip report measures the staff on the back. A nearby bow can look
like a short staff in a single view. When the initial estimate is missing
or unusually short, the tracer tries a longer straight line and requires
independent agreement on each endpoint. The playback test checks the bow
separately using its handle, axis and direction of curvature.

#### Recover from the back with the staff stowed

`StandingUp` starts at the last pose of `BeingUnconscious`. Keep the
staff between the two quiver straps as Robin arches over his shoulders.
Inspect his right knee beside the bowstring and the left elbow beside
the shaft. Checking the ten displayed poses alone can miss crossings.

```sh
export FOREST_BEFORE_RISE="$FOREST_BOW_FALL"
export FOREST_RISE=../rise/RobinHood.glb
python "$tools/forest_rise.py" "$FOREST_BEFORE_RISE" ../clean/RobinHood.glb "$FOREST_RISE"
python -m unittest test_forest_rise
python "$tools/staff_tip_trace.py" "$FOREST_RISE" StandingUp
```

The fitted controls use eight samples per tick. While the heels lift,
the back of the quiver briefly contacts the ground. Both palms then
support the tuck. From tick 11 to tick 15 the body travels independently
of the lowest hand or foot. The exporter follows the fitted vertical
path during flight, checks the support surface between quaternion keys
and preserves the sound cue at the landing.

#### Recover with the staff in hand

`StandingUpSword` starts in `BeingUnconsciousSword` and ends in the
two-handed `WaitingSword` guard. The first pose lasts one tick longer
than in the empty-handed recovery. Robin catches the shaft with his
left hand when his feet land at tick 16.

```bash
export FOREST_BEFORE_RISE_STAFF="$FOREST_RISE"
export FOREST_RISE_STAFF=../rise-staff/RobinHood.glb
python "$tools/forest_rise_staff.py" "$FOREST_BEFORE_RISE_STAFF" ../clean/RobinHood.glb "$FOREST_RISE_STAFF"
python -m unittest test_forest_rise_staff
python "$tools/staff_tip_trace.py" "$FOREST_RISE_STAFF" StandingUpSword
```

In all 16 directions, sprite poses 1 through 5 repeat the unarmed
recovery with the staff on the back. The GLB keeps the staff in the
right palm during the vault. The left hand carries it alone in poses 7
and 8 while the right hand drops below the face. Both hands close on it
in pose 9. Compare the shaft endpoints in pose 0 and poses 6 through 9
separately. During continuous playback inspect the clearance around
the face, the bowstring and the supporting arm.

#### Recover with the bow in hand

Start at the last pose of `BeingUnconsciousBow`. The right palm
supports the body while the left hand carries the bow past the
knees. Check the string against both boots during the kick, then
compare both hands and the quiver mount with the start of
`TransitionLoadingBow`.

```bash
export FOREST_BEFORE_RISE_BOW="$FOREST_RISE_STAFF"
export FOREST_RISE_BOW=../rise-bow/RobinHood.glb
python "$tools/forest_rise_bow.py" "$FOREST_BEFORE_RISE_BOW" ../clean/RobinHood.glb "$FOREST_RISE_BOW"
python -m unittest test_forest_rise_bow
python "$tools/staff_tip_trace.py" "$FOREST_RISE_BOW" StandingUpBow
```

Poses 1 through 5 reuse the empty-handed recovery in all 16 views.
The continuous motion keeps the bow in the left hand through those
poses to avoid two abrupt changes of equipment. Compare the staff
tips throughout the clip. Check the bow against poses 0 and 6 through
9, where the sprites show it in hand.

#### Struggle under the net

The game holds the first pose while Robin waits. Each struggle
alternates the raised knee and the opposite hand. Both middle poses
match in all 16 directions, so travel along the same curve twice,
using the frame waits to control speed. The last interval returns
to the first pose. Keep the net separate from the character.

```bash
export FOREST_BEFORE_NET="$FOREST_RISE_BOW"
export FOREST_NET=../net/RobinHood.glb
python "$tools/forest_net.py" "$FOREST_BEFORE_NET" ../clean/RobinHood.glb "$FOREST_NET"
python -m unittest test_forest_net
python "$tools/staff_tip_trace.py" "$FOREST_NET" WriggleUnderNet
```

Inspect the right glove as it passes the lower bow limb in both
directions. The tests sample the exported tracks between keys,
including the equipment, ground contacts and head-to-tail join.

#### Roll down a slope

The four poses in `Rolling` span eight ticks. The actor can repeat the
motion as the terrain changes. Keep the final pose equal to the first
with continuous quaternion signs through the full turn. The game moves
the character down the slope. The standalone preview stays centered.

```bash
export FOREST_BEFORE_ROLL="$FOREST_NET"
export FOREST_ROLL=../roll/RobinHood.glb
python "$tools/forest_roll.py" "$FOREST_BEFORE_ROLL" ../clean/RobinHood.glb "$FOREST_ROLL"
python -m unittest test_forest_roll
python "$tools/staff_tip_trace.py" "$FOREST_ROLL" Rolling
```

In `forest_roll.json`, `phase` gives the angular correction in degrees
to a uniform turn about X. The center and local hip offset use native
pixels. Reconstruct the staff from the right wrist and the signed grip
distance along the shaft. Check the end near the arrow feathers before
the second pose. With nearly identical tips, a tracker can reverse the
shaft and still match the four silhouettes while missing the hand motion.
The contacts mark two points on the quiver and the landing on the boots.
Between them the center of mass follows short arcs under gravity.

#### Turning staff finisher

The melee slot is called `ExecutingSword`. Forest Robin uses his staff.
The action spans 43 ticks at 25 Hz. Preserve the sound on pose 8 and
the completion event on pose 10. Poses 9 and 10 show the same impact
in all sixteen views. Hold it from tick 33 through 35 before bringing
the hands and boots back to the first pose of `WaitingSword`.

```bash
export FOREST_BEFORE_EXECUTE="$FOREST_ROLL"
export FOREST_EXECUTE=../execute/RobinHood.glb
python "$tools/forest_execute.py" "$FOREST_BEFORE_EXECUTE" ../clean/RobinHood.glb "$FOREST_EXECUTE"
python -m unittest test_forest_execute
python "$tools/staff_tip_trace.py" "$FOREST_EXECUTE" ExecutingSword
```

In `forest_execute.json`, `phase` is the unwrapped turn around Y, in
degrees. Combine it with the residual hip rotation. Each `staff` row
contains the midpoint between the grips in native pixels, the signed
unit direction toward the left hand and the distances of the left and
right grips along the shaft from its center. Both palms stay closed
while they slide. The bow and quiver move in the spine frame.

Check the overhead swing and the recovery at full scale. Watch where
the lower bow limb passes the right knee and the staff clears the left
shin. Checking individual poses for triangle intersections can miss a
leg passing through the bow between poses. The playback test also
checks the opening spanned by the bow and string.

### Shade round equipment

Run this pass once after attaching equipment. With one argument it lists
the number of round sections on each prop. With a destination it splits
the rim between the flat cap and the curved side. This removes long
lighting streaks from staffs and segmented bows in both the GLB and the
sprite renderer. The pass touches only rigid, vertex-colored rods. Triangle
positions, corner colors, skinning and motion stay unchanged.

```sh
python "$tools/prop_normals.py" "$FOREST_GAIT"
export PROP_INPUT="$FOREST_GAIT" PROP_OUTPUT=../round/RobinHood.glb
python "$tools/prop_normals.py" "$PROP_INPUT" "$PROP_OUTPUT"
python -m unittest test_prop_normals
```

#### Restore Soldier A's uniform colors

Use the shared six-uniform GLB with the restored body and fitted
shield. The red uniform supplies a mask for the white fabric and
the painted lion. Keep that uniform intact. Check directions 0, 4,
8 and 11 of `WaitingUpright` in the sprites before painting.

```sh
export SHIELD_SOURCE="../uniforms/Soldier A.glb"
export SHIELD_LIVERY="../livery/Soldier A.glb"
python "$tools/shield_livery.py" "$SHIELD_SOURCE" "$SHIELD_LIVERY"
python -m unittest test_shield_livery
```

In the full-size view, 00 through 03 retain the white bands. Check
the flat black coat and muted silver lion on 04, then the green coat,
blue lining and warmer metal on 05. Inspect the hem above both knees.
The lining and thigh plates occupy the same range of heights, so
the dye follows their separate UV islands. Only the two coat maps
and the black shield map change. The tests compare the remaining
buffer views byte for byte, including geometry and all clip samples.

For the game-scale pass, start from that file and keep its materials.

```sh
export SHIELD_SPRITE="../finished/Soldier A.glb"
python "$tools/shield_palette.py" "$SHIELD_LIVERY" "$SHIELD_SPRITE"
python -m unittest test_shield_palette test_fastbake
```

The sprite renderer reads `_SPRITE_TINT` by default. A selected
material with `extras.spriteTintSlot` equal to 3 reads
`_SPRITE_TINT_3` on that primitive. All streams use the same opaque
byte format. This keeps the red uniform's dark leg armor distinct
from the lighter three variants without duplicating a mesh or clip.
The shield has its own mapping. Check the paint and the back of the
shield as you turn, including after switching uniforms several times
in the [offline viewer](../README.md#package-an-offline-3d-viewer).

Compare all directions of both idle poses, then inspect other actions
such as `ClimbingLadderUp`, `TransitionRaisingSword`, `ParryingShield`
and `FallingBackUpright`. Tally color errors on shared pixels, keep
foreground and shadow masks identical and check how much of the
original contrast remains in creases and along the edges.

#### Hang the sword from Soldier A’s belt

The scabbard swings clear of the legs while walking and running. It
hangs almost vertically at rest. Apply the belt pass to the shared
playback GLB after the uniform pass. The 17 fitted actions cover 128
native poses across idle, looking, turning, travel and transitions.
The draw, return and alert poses need a separate hand fit.

```sh
export SHIELD_BELT="../belt/Soldier A.glb"
python "$tools/shield_scabbard.py" "$SHIELD_SPRITE" "$SHIELD_BELT"
python "$tools/scabbard_trace.py" "$SHIELD_BELT" > ../belt/tips.csv
SHIELD_SAMPLES=10 python -m unittest test_shield_scabbard
```

The trace uses all 16 views at the game's frame anchors. It searches
near the hip for a thin brown shaft ending in a dark tip. Enlarge
directions 0, 1, 2, 8, 9 and 15 and review the lowest margins first.
The margin measures separation from the best competing location over
2.7 pixels away. Check the toe behind the shield in the remaining
views. The error column measures 3D distance in native pixel units.

In `shield_scabbard.json`, `targets` are these tip estimates. Each
`samples` row holds the fitted mouth, the toe and the roll in degrees
on the stored clock. Keep the 24.012 pixel length fixed, move the
blade with the case and roll the guard behind the left arm. Smooth
by elapsed time, especially around the walk loop where the final two
intervals contain extra keys. The leather hanger follows a patch of
belt vertices as the upper leg flexes. The tests check contact at both
ends, clearance from the soldier’s body and shield, and preservation
of all unrelated tracks, event times and uniform mappings.

#### Finish a forged sword and its case

Use the fitted GLB for this character. Both the one-handed sword
and the greatsword use the lofts from `reconstruct_sheath_mesh.py`.
The case can have a separate leather tab or a folded officer’s hanger.

```sh
export SWORD_SOURCE="$SHIELD_BELT"
export SWORD_FINISH="../finish/Soldier A.glb"
python "$tools/sword_surface.py" "$SWORD_SOURCE" "$SWORD_FINISH"
python -m unittest test_sword_surface
```

The pass unwraps the grip, pommel, guard, blade bevels, leather
and metal fittings into a shared color map and a smaller roughness
and metal map. It smooths only the sides of the round sections.
Keep the source for any other sword layout. Marian and the trainer
have different weapons. The tests check for collapsed UV triangles,
charts crossing a seam, and changes to the rig, timing, vertices,
indices or sprite color attributes.

Inspect the blade edge in guard and during the draw. Turn to the
back to check the hilt, stitched leather, tip and belt attachment.
At sprite scale, compare the same poses before and after the
material change. Silhouette and shadow coverage should stay fixed.

#### Fit the grips inside Soldier A's gauntlets

Start with the textured six-uniform bank. The leather on the back of
the shield belongs to its second mesh primitive. Both windings need
space inside the fingers even when the grip axes already agree.

```sh
export SHIELD_FINISH="$SWORD_FINISH"
export SHIELD_GRIPS="../grips/Soldier A.glb"
python "$tools/shield_grips.py" "$SHIELD_FINISH" "$SHIELD_GRIPS"
python -m unittest test_shield_grips
```

In the closed hand frame the limiting radii are about 0.44 native
pixels on the left and 0.55 on the right. The fitted leather reaches
0.39 and 0.49 pixels respectively. Check the raised wraps as the hands
turn. Keep the metal brackets, pommel and crossguard at their existing
locations so the same sword still fits the case. The export test
compares every animation channel, body attribute, skin, image and
uniform mapping against the input.

#### Fit the shield fighter's backward falls

```sh
export SHIELD_FALLS="../falls/Soldier A.glb"
python "$tools/shield_falls.py" "$SHIELD_GRIPS" "$SHIELD_FALLS"
SHIELD_STEPS=4 python -m unittest test_shield_falls
```

In `shield_falls.json` the two falls each cover 15 game ticks in
half-tick steps. Measure the position and orientation of the shield
using both the rim and the lion on the painted face across all sixteen
views. A silhouette alone can accept a rotated crest. The stored shield
point is the center of the grip. The case uses its mouth and the drawn
sword uses its hilt. Each point in native pixels is followed by a unit
quaternion in glTF XYZW order. Joint rotations are local rotation
vectors in degrees.

The right boot supports the first eight ticks. The body then rolls onto
the hips. In a GLB viewer the travel follows those points of support.
The sprite renderer follows the registration marker so the game retains
its own movement. Keep the two hand fits independent. In the upright
fall the sword stays in the scabbard. In the armed fall the right hand
holds the hilt throughout. Each last pose is reused verbatim for the
unconscious hold. Both fatal landings have their own flatter legs.

The tests measure the shield, blade and leather tip at the original keys.
They check the exported mesh between keys for floor contact, glove and
equipment clearance, a seated sword and a leather tab reaching the belt.
Use `SHIELD_STEPS=4` to include quarter points of every GLB interval.

#### Recover with the shield and settle into the standing loops

```sh
export SHIELD_RISE="../rise/Soldier A.glb"
python "$tools/shield_rise.py" "$SHIELD_FALLS" "$SHIELD_RISE"
SHIELD_STEPS=4 python -m unittest test_shield_rise
```

Feed the equipped backward falls into this stage. In each sequence the
first row comes from the previous action. The upright recovery keeps
the sword seated. During the armed recovery the blade sweeps across the
top edge of the shield before the pommel approaches the floor. Inspect
this turn from above and from the sword side. The first interval lasts
only 40 ms. The two cues in the upright action and the single cue in
the armed action stay on their respective game clocks.

`shield_rise.json` continues the fall controls at eighth-tick spacing
through tick 2, then half-tick spacing through tick 23. The fall and
recovery share a world frame whose origin is the final standing pose.
Check the bracing hand from ticks 4 to 8. The left foot takes the
weight next, then the right. With the sword drawn the right boot stays
planted while the left steps back. With it sheathed the right foot
takes one more step to bring the boots together.

The final recovery pose is also the first pose of its standing loop.
In both loops the six native drawings visit poses 0, 1, 2, 3, 2 and 1
before returning to 0. Fit the three new poses to the moving crest,
exposed blade and upper body with the boots fixed. Sample the return
on its own timing. The tests compare the exported joint and equipment
channels at the joins and check all original timestamps and cues.

#### Fit the two forward falls

```sh
export SHIELD_FORWARD="../forward/Soldier A.glb"
python "$tools/shield_forward.py" "$SHIELD_RISE" "$SHIELD_FORWARD"
SHIELD_STEPS=4 python -m unittest test_shield_forward
```

In `DyingSword` the right foot starts well ahead of the left. Trace both
feet in the opening drawing before fitting the shield. The first step
pivots on the right toe. In `DyingUpright` the left boot supports a
much narrower stance. Both actions land on the knees, then on the right
forearm. Check the inside of the shield as the elbow folds. Its metal
bracket needs clearance from the shoulder even when the grip fits
between the fingers.

The last seven drawings match across the two actions in all sixteen
directions. The armed opening shows the blade, and the later drawings
give no reliable position for it. For the 3D version the soldier opens
his fingers, releases the sword and lets it come to rest beside him.
The three poses under `drop` in `shield_forward.json` are the world
position of the hilt in native pixels and its XYZW quaternion at the
start, at release and at rest. The balance point follows a parabola
until contact with the floor. Keep the final sword fixed in world
space as the body pitches forward. The sheathed version keeps the
sword seated throughout.

The body uses half-tick controls. Both versions use the same controls
from tick 9.5 onward. Each landing supplies the entire resting pose
for its own hold, including the registration marker and equipment.

#### Close the lining inside the shield fighter's tunic

```sh
export SHIELD_HEM="../hem/Soldier A.glb"
python "$tools/shield_hem.py" "$SHIELD_FORWARD" "$SHIELD_HEM"
SHIELD_STEPS=4 python -m unittest test_shield_hem
```

Run this last, after any stages that use the original body vertex
numbers. It cuts out a folded internal lining, uses the existing UV
corners to close the two sides and removes unused vertices. It also
blends weights across three small creases and matches the two copies
of a seam on the shield wrist. All retained bind positions, normals,
tangents, UVs and sprite colors stay unchanged.

The test checks the repaired area at every exported key and midpoint
across the bank, compares all animations with the input and verifies
that every directed edge has exactly one reverse edge after welding
seam copies. Inspect the back of the tunic from slightly below during
the crouch and the last stride of `StandingUpSword`.

#### Keep the Archer's bow in both forward falls

Start from the restored Archer with the articulated fingers, two
string meshes and all six uniform variants.

```sh
export ARCHER_SOURCE="../restored/Archer.glb"
export ARCHER_FORWARD="../forward/Archer.glb"
python "$tools/archer_forward.py" "$ARCHER_SOURCE" "$ARCHER_FORWARD"
ARCHER_STEPS=4 python -m unittest test_archer_forward
```

Use the tips, grip and fletching across all sixteen headings to
distinguish the bow from the quiver when the two overlap. The median
tip span across 53 distinct poses was 44.77 native pixels. The fitted
bow uses 1.071 times the original length and 0.838 times the depth to
sit across the back in `DyingUpright`. In `DyingSword` and `DyingBow`,
the left hand stays closed on the grip while the right folds toward
the chest. The two armed actions have the same drawings and timing.

The controls are spaced half a tick apart. The exporter inserts keys
during fast turns to keep both ends of the string on the nocks. Each
resting pose inherits the complete landing. Check the exported motion
between keys for sliding knees, floor contact, intersections and gaps
between the string, wood and hand.

#### Land on the back with the Archer's equipment

```sh
export ARCHER_FALLS="../back/Archer.glb"
python "$tools/archer_falls.py" "$ARCHER_FORWARD" "$ARCHER_FALLS"
ARCHER_STEPS=4 python -m unittest test_archer_falls
```

In the upright fall the quiver sits between the wood and the string.
In both armed versions the bow stays in the left hand as the lower
tip swings past the right fingers. The right boot braces the start
of the fall. The bow and case can support the back when the torso
rolls onto them, so use the lowest point of all three meshes to set
the floor. The registration marker follows that correction separately
from the game's recorded travel.

The unconscious holds are exact copies of their landings. The fatal
poses use separate drawings with straighter legs. Compare them from
above and check the gear from below. Test the exported intervals at
quarter spacing, especially near tick 7.43 where the bow can catch
the free hand between samples.

#### Match the Archer's two waiting stances

```sh
export ARCHER_STANCE="../stance/Archer.glb"
python "$tools/archer_stance.py" "$ARCHER_FALLS" "$ARCHER_STANCE"
ARCHER_STEPS=4 python -m unittest test_archer_stance
```

In the two upright loops the hands rest at the belt and the bow sits
across the back. In `WaitingSword` the Archer fights with his bow.
The bright glove pixels across the sixteen views place the hands
about 17 native pixels apart. The right hand closes on the riser and
the left holds the curved lower limb. Project the palm centers to
that curve and align each grip with its local tangent. Using a single
straight line through both fists leaves a visible gap at the left hand.

Each loop visits four distinct poses in the order 0, 1, 2, 3, 2, 1
and closes on pose 0. Keep the two boots fixed while the shoulders
move. Check the fingertips, bow tips, string and quiver in between
the long holds as well as at the original times.

#### Recover with the Archer's equipment

```sh
export ARCHER_RISE="../rise/Archer.glb"
python "$tools/archer_rise.py" "$ARCHER_STANCE" "$ARCHER_RISE"
ARCHER_STEPS=4 python -m unittest test_archer_rise
```

Keep the first sample of each recovery identical to the corresponding
unconscious hold. In `StandingUp` the bow stays across the back. The
Archer braces with his left hand, plants the left boot, brings the
right knee under him and returns to the upright belt pose.

The armed paths share seven drawings through tick 20. The right hand
supports the body while the left holds the bow. At the split the right
boot is planted. In `StandingUpSword` the left hand slides onto the
curved limb. Use the chord through the glove to get past the leather
winding without the thumb passing through it. Bring the right palm
around the string and close the fingers on the riser. Compare the
final sample against `WaitingSword`.

In `StandingUpBow` the Archer pivots into the loading stance. Check
the arrow tips in the side and rear views. Their bright highlights
can coincide with the helmet in a single view. The right hand is
still empty when this action finishes. Keep the arrow pickup in
the separate loading action.

#### Finish the six Archer uniforms

```sh
export ARCHER_PALETTE="../finished/Archer.glb"
python "$tools/archer_palette.py" "$ARCHER_RISE" "$ARCHER_PALETTE"
python -m unittest test_archer_palette
```

Apply the finish once, keeping the previous GLB for motion and material
comparisons. The Archer00 and Archer05 coats and boots have separate
blue and green dyes. Bind positions projected into the UV atlas protect
the belt, trim, face and hands. The other four full-size base colors,
all normal and metal maps, body vertices and animation tracks stay
unchanged. Each uniform also has a sprite palette for its own fabric
and equipment colors.

Check the full-size figure from behind and above. The five feathered
arrows extend into the open quiver. The outer rings and nocks still
determine where it can touch the ground. To check for intersections on
the finished model, point the four clearance tests at that file.

```sh
(
  export ARCHER_FORWARD="$ARCHER_PALETTE" ARCHER_FALLS="$ARCHER_PALETTE"
  export ARCHER_STANCE="$ARCHER_PALETTE" ARCHER_RISE="$ARCHER_PALETTE"
  ARCHER_STEPS=4 python -m unittest \
    test_archer_forward.Export.test_floor_and_clearance \
    test_archer_falls.Export.test_floor_and_clearance \
    test_archer_stance.Export.test_clearance \
    test_archer_rise.Export.test_floor_and_clearance
)
```

#### Switch the Archer's grip

```sh
export ARCHER_EQUIP="../equip/Archer.glb"
python "$tools/archer_equip.py" "$ARCHER_PALETTE" "$ARCHER_EQUIP"
ARCHER_STEPS=4 python -m unittest test_archer_equip
```

In the first drawing of both `TransitionRaisingSword` and
`TransitionEquipBow`, the Archer already holds his bow near his belt.
For close guard he brings the right hand around the string and takes
the bow in both hands. To prepare for loading, he steps back and turns
the left hand outward. Keep the left grip on the wood through both
motions.

The second drawing in each action matches drawing 7 of the corresponding
armed recovery, counting from zero. Copy the remaining recovery poses
including the samples between drawings. Reverse each path for the return,
preserving each return action's own delays, cues and last hold.

#### Aim and shoot with the Archer

```sh
export ARCHER_SHOOT="../shoot/Archer.glb"
python "$tools/archer_shoot.py" "$ARCHER_EQUIP" "$ARCHER_SHOOT"
ARCHER_STEPS=4 python -m unittest test_archer_stave test_archer_shoot
```

The three aim poses are also the opening poses of the three shots. Keep
the exact same pose through the join. The middle drawing of each change
of elevation occurs one tick after the first drawing, in both directions.
Retain the return clock when reversing the path.

The longbow shares the body skin. The original joints and weights on the
body stay in place. Six joints on each limb let the wood flex around a
rigid grip. The angle of the bend follows the distance from the grip to
the drawing hand. Both cord lengths stay fixed. The arrow sits just above
the index finger and passes over the left hand alongside the grip.
Sample the actual skin when checking contacts with the bent limbs.

The first drawing can be held while the Archer turns. On release the
fingers open and the thumb moves aside before the cord overtakes the
hand. The projectile takes over on drawing 1, counting from zero. Keep
the arrow scale on step interpolation so the shaft keeps its full length
until the cue. Check the cord at the horns, at the arrow nock and between
the exported keys, including the rapid change of angle after the shot.

#### Load the Archer's bow and return the arrow

```sh
export ARCHER_LOAD="../load/Archer.glb"
python "$tools/archer_load.py" "$ARCHER_SHOOT" "$ARCHER_LOAD"
ARCHER_STEPS=4 python -m unittest test_archer_load
```

Start at the last drawing of `TransitionEquipBow`. The right hand closes
above the quiver on drawing 1, counting from zero. Keep the point in the
central channel until it clears the rim. The two facing feathers must
leave room for the point to swing through the gap. Bring the shaft over
the helmet with a fixed lateral reference to avoid a sudden spin.

On drawing 4 the arrow is above the grip and the string is still straight.
Let the nock slide through the hand, seat it on the string, then draw back
for drawings 5 and 6. The last pose matches `AimingWithBow`. Unloading
uses drawings 6, 3, 2, 1 and 0, so compress the intermediate poses into
the first interval on the return. Check the string, fingers and shaft
between keys as well as at the shared poses.

#### Preserve the bow and arrow at sprite size

```sh
export ARCHER_PIXELS="../pixels/Archer.glb"
python "$tools/archer_pixels.py" "$ARCHER_LOAD" "$ARCHER_PIXELS"
python -m unittest test_sprite_props test_fastbake test_archer_pixels
```

Use the resulting GLB for both views. The export only appends sprite
parameters and four opaque tint attributes. The tests compare the old
binary buffer and all full-size materials, geometry and tracks.

At 57 pixels high some parts of the arrow and string can pass between
the four samples of a pixel. The rasterizer applies each material's
`spriteOutset` along the normals on upload. The Archer uses less than
0.19 pixel per side. Inspect the shaft above the helmet on drawing 3 of
`TransitionLoadingBow`, facing 9, then check both tips in all three aims.
The `spriteBow` setting reduces visible flex on the sprite copy of the
joint matrices. The two strings follow the tips while their shared end
stays at the arrow's nock. The full draw remains visible in 3D.

All six uniforms share the `spriteView` camera and light. The bank
still supplies shadow projection, edge colors and palette. Rebuild the
viewer when upgrading an existing installation. Compare native pixels
from the gallery and the browser at the same facing, frame and height.

#### Finish the articulated crossbow

Run this on the shared, restored Crossbowman GLB after fitting the
hands, strings, bolt and uniform variants. It includes the round rim
pass. Keep the unmodified source to compare all six colors.

```sh
export STOCK_SURFACE_INPUT=../uniforms/Crossbowman.glb
export STOCK_SURFACE_OUTPUT=../finished/Crossbowman.glb
python "$tools/stock_surface.py" "$STOCK_SURFACE_INPUT" "$STOCK_SURFACE_OUTPUT"
python -m unittest test_stock_surface
```

The atlas follows the beveled stock, rails, stirrup and eighteen bow
segments. A fixed seed keeps the grain, bindings and rivets consistent
across exports. The moving bolt and strings retain their materials.
Each surface has a single color balance across every facing and tunic.
Check the full-size grip and the front attachment in `WaitingUpright`
and `AimingWithBow`. Then compare additional walking, reloading and
shooting poses at sprite size. Check the original game anchor for
each direction. The tests compare the triangle corners, uniform
selection, original images, event data and every animation sampler.

#### Sprite and world placement

The empty `SpriteOrigin` node records the projection origin in world metres.
Its parent `MapOrigin` changes in a single step when the actor changes map
anchors at a ledge. For sprites subtract the world position of `SpriteOrigin`
once from the character and equipment before projecting the body and shadow.
For a 3D actor positioned by the map, subtract just `MapOrigin`. Leave both
markers alone when previewing the continuous motion in a GLB viewer.

Two optional children of `SpriteOrigin` describe the surface under the
character. A zero scale on `SpriteFloor` removes the ground shadow during
climbs, jumps and carries. A visible `SpriteLedge` marks the height and
depth where the floor starts. The floor extends along local positive Z.
Test the camera ray against that surface before resolving the sprite.
This hides the dangling boot from above while keeping it visible from
behind. Both nodes use stepped keys. The full-size mesh stays intact.

For actors without these markers, `contour_bake.py` and `spatial_review.py`
check each native frame of a possible airborne action. They suppress the
ground cast only if all 16 headings show at most a thin shadow-key fringe.

### Package the cast

To package GLBs after the audit, run this from the repository root.
The optional viewer check compares every embedded model byte for byte.

```sh
tools="$PWD/scripts/sprite_trace/campaign"
export CAST_DATA="$PWD/datadirs/fullgame_gog_hackable/Data"
cd output/cast
python "$tools/model_archive.py" --viewer CastViewer
```

## Render the showcase

Use the same working directory and variables. Install ModernGL with EGL,
FFmpeg including libx264 and ffprobe, Chromium, Playwright for Python,
Requests and the export dependencies. Set `CAST_FONTS` to the directory
containing NotoSerif-Regular.ttf, NotoSans-Regular.ttf and NotoSans-Bold.ttf
if they are outside /usr/share/fonts/noto.

The showcase uses the full set of GLBs in `models/`, the matching
`campaign.csv`, the viewer, and local art from the reference gallery.
Extract the gallery's `portraits/` directory with its index.json and hud.json,
and `redo/balanced/` with the five revised frontal PNGs. Each index maps bank
names to image filenames relative to the portraits directory.

```sh
export OPENBLAS_NUM_THREADS=1 LP_NUM_THREADS=2
mkdir -p film
python "$tools/filmposes.py"
python "$tools/filmturn.py" RobinHood
python "$tools/filmturn.py" Knight03
python "$tools/reel.py"
python "$tools/filmcompare.py"
python "$tools/filmviewer.py"
python "$tools/showfilm.py" open faces chapter ui knight end
python "$tools/smooth_story.py" double
python "$tools/ranks.py"
```

The in-game sequence uses the CastPatrol forest ambush. Run a fresh game
with the campaign ZIP enabled and `--mission CastPatrol --start-paused
--http-server 17849`. The recorder centers the camera on the road and sends
the four heroes down the road toward six approaching allied soldiers.
It saves 110 ticks and the film plays each frame twice. Use an empty
`film/game/` directory. The original convoy stays active.

The hero and military sections play the original sprites above the matching
models. Their timelines combine actions and transitions. Each clip can be
retimed to fit the comparison, while looping motions retain the native delays.
The comparison shows individual characters without other actors or detached
props. The camera moves through intermediate angles on each frame and the
sprite switches to the nearest native view. The roster uses longer sequences
for the fighting units.

```sh
python "$tools/filmgame.py" --port 17849
python "$tools/showfilm.py" game
python "$tools/assemble.py" ../../datadirs/fullgame_gog/DATA/Musics/Sherwood.wav
```

The final file is `Campaign-Showcase.mp4` with 11 chapters. The assembler
checks each scene's format and frame count. To rebuild an encoded scene,
move its MP4 out of `film/` before rerunning that step. Keep source data,
generated frames, music, and archives in the local working directory.

Run the lightweight archive and scene tests with
`python -m unittest discover -s "$tools" -p test_showcase.py`.

## Calibrate a new sprite pass

Start in `output/cast` with a completed inverse fit. Keep its `models`,
`results`, `pixels`, `incremental`, `roster.json` and comparison pages intact.
The new directory must be on the same filesystem because rejected assets
are linked to the previous snapshot. Use the Python environment above.

```bash
tools=../../scripts/sprite_trace/campaign
export PYTHONPATH="../..:$tools" OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
python "$tools/contour_campaign.py" ../inverse ../calibration Crossbowman00 RobinHood LittleJohn Knight03
python "$tools/reconstruct_report.py" ../inverse ../calibration
```

Omit bank names to process the entire roster in a fresh directory. Open
`index.html` there and check the worst frames and largest regressions
against the original. Drag to turn, then step through neighboring poses.
Inspect the grip on Soldier B's roll and the shield throughout Soldier A's
ladder entry, climb and exit. Check lift and drop in both directions.

The fit estimates contours and albedo, then camera projection, light,
shadow coverage and sampling. The edge fit learns from separate actions
and preserves transparency, shadow keys and interior colors. Each clip
uses one continuous set of tracks across facings. A whole bank reverts
if overlap falls, color or shadow error rises, or foreground loss fails
to improve. Individual views can still regress. The final audit decodes
the ZIPs at game anchors, including the original hidden foliage.

For a separate native release, build the shared GLBs from a complete
snapshot. Keep the output directory empty before conversion.

```bash
python "$tools/variant_glb.py" ../calibration/models ../calibration/shared
python "$tools/variant_glb.py" ../calibration/models ../calibration/shared --verify
python ../../scripts/third_person/actors.py --source ../calibration --shared ../calibration/shared --destination ../calibration/compact/cast
```

Numbered banks keep their textures and gameplay profiles. They share the
first bank's mesh, skin and clips in each family. Review those defaults
before deploying the compact directory, since independently fitted banks
can have different joint weights and poses.

## Run the Crossbowman spatial pilot

From `output/cast`, use the environment above with ModernGL, EGL and OpenGL
4.3 compute support. The commands below assume the phase2 snapshot and its
inverse lighting baseline. Use a separate output directory for each experiment.

```bash
python "$tools/spatial_pilot.py" ../phase2/models ../spatial
python "$tools/spatial_pilot.py" ../phase2/models ../spatial --full
for fit in control spatial full; do
    python "$tools/spatial_review.py" "../spatial/$fit"
done
```

Check the reported GL renderer to distinguish hardware from software runs.
Each invocation first compares the unweighted shader with CPU splats and
tests the spatial gradient by finite differences. Both pilot fits use the
same initial rig and the same twelve headings. The spatial fit adds a
distance-weighted contour loss and a pooled 4×4 coverage loss. Both retain
the existing timing, foot and grip constraints. Ladder endpoints are fixed.

Compare the `every_fourth` sections in the control and spatial summaries
for the four withheld headings. The starting assets had previously been
fitted to all headings, so this measures generalization of the incremental
correction only. The full pass uses all headings. Review `guard.json`,
per-action scores and enlarged images before promoting a model. Each image
shows the source, installed and trial poses from top to bottom.

The separate color experiment fits on selected walking, waiting and running
frames. Its `color.json` rows list overlap pixels, prior and trial mean absolute
errors, and prior and trial contrast errors for the other actions on every
fourth heading. The proposed color correction remains outside the GLB and
the main pose scores.

### Crossbowman mesh, grip and bank experiments

Run these commands from the same campaign workspace after the full GPU
pilot. Use fresh scratch directories. A rejected mesh trial writes a report
only. Check the report before passing its model to the next step.

```sh
bank=Crossbowman00.glb
python "$tools/spatial_mesh.py" "$work/full/$bank" "$work/surface"
python "$tools/stock_fit.py" "$work/surface/$bank" "$work/coupled"
python "$tools/spatial_review.py" "$work/coupled" --whole-bank
python "$tools/spatial_bank.py" "$work/coupled/$bank" "$work/trial"
python "$tools/spatial_review.py" "$work/trial" --whole-bank
python "$tools/spatial_bank.py" "$work/coupled/$bank" "$work/accepted" --select "$work/trial"
python "$tools/stock_lift.py" "$work/accepted/$bank" "$work/passenger"
python "$tools/spatial_review.py" "$work/passenger" --whole-bank
```

Set `work` to the pilot output directory. Whole-bank review replaces the
summary and scores in its input directory. It measures the full set of
eligible clips at all sixteen headings and produces enlarged facing-8 sheets.
Check that both gloves stay on the stock through the round and semiround
strikes, especially at full extension. In the lift, follow the left hand
as the passenger settles on Little John’s shoulders. Check `guard.json` against the installed model and `selection.json` for
unchanged clips before using an export. No command installs a model.

The mesh solver takes a median of regularized spline fits from shuffled
batches, then checks triangle orientation, distortion and silhouette change
on separate actions. Run `crown_fit.py` or `prod_fit.py` with an input GLB and
a separate directory for optional helmet or bow thickness sweeps. Inspect
thin limbs carefully because reducing their visibility can improve overall
silhouette scores.

The stock solver uses cool highlights on sleeves and warm wood as soft
position cues. Set `--strength 0` for the silhouette control. Each iteration
keeps both wrists close to their original locations in weapon space.
The bank pass preserves pilot tracks, checks individual key losses and
rechecks motion after assembling the selected clips. The passenger pass
uses a single right-hand grip and the same three weapon transforms across
the lift, carry and reversed drop.

### Passenger equipment and offline comparison

`passenger_gear.py` handles missing weapon assemblies during lifting,
carrying and dropping. Give it a fresh output directory and all palette
variants together. Within a class, the first sorted bank supplies the bow
or scabbard trace, and each bank still uses its own body and arm tracks.
The greatsword and shield use shared multiview measurements. Check the
four enlarged views, `guard.json` and per-action scores in each directory.

```sh
python "$tools/passenger_gear.py" "$work/passengers" Archer0{0..5} \
    "Soldier A0"{0..5} "Soldier B0"{0..5} Crossbowman0{0..5} RobinTown
```

For the offline viewer, stage reviewed GLBs together in a flat directory.
Use the full pilot candidate for Crossbowman00. The gallery scores its
whole bank and the passenger actions for the other models. Use a fresh
gallery directory for each set so earlier comparisons stay separate.

```sh
python "$tools/gear_gallery.py" "$work/candidates" "$work/gallery" --jobs 3
python "$tools/gear_gallery.py" "$work/candidates" "$work/gallery" --html "$work/review.html"
```

The HTML embeds lossless frames at the original anchors. It needs no server
or model download. Drag to turn, toggle shadows or silhouette errors, and
step through frames with the arrow keys. The preview uses relative frame
durations with a 100 ms tick. Ground shadow suppression for carried actors
requires confirmation across all source headings, as for lifts and drops.

### Refinement, backward falls and shared uniforms

Run from the cast directory with the same environment as the pilot.
Start with a scored full bank including the passenger corrections.
Use a fresh directory at each step. The selector needs both score archives.

```sh
src="$work/balanced/Crossbowman00.glb"
python "$tools/spatial_bank.py" "$src" "$work/trial" --refine
python "$tools/spatial_review.py" "$work/trial" --whole-bank
python "$tools/spatial_bank.py" "$src" "$work/accepted" --select "$work/trial"
python "$tools/stock_fall.py" "$work/accepted/Crossbowman00.glb" "$work/fallen"
python "$tools/spatial_review.py" "$work/fallen" --whole-bank
python "$tools/uniform_review.py" "$work/fallen/Crossbowman00.glb" "$work/uniform" --jobs 3
```

Refinement preserves passenger tracks and restored falls. Selection requires
improved foreground loss, no decline in silhouette overlap and less than
0.006 loss increase on each key averaged over headings. Motion checks
compare the assembled result against both the input and installed bank.
Inspect selection.json for rejected changes. The fall pass restores the
crossbow through the three matching backward falls and their resting poses.
Check the first key for both grips and subsequent keys for release by the
left hand while the right stays on the stock.

The uniform experiment packs one KHR_materials_variants GLB and scores
separate copies of the master with the other uniforms' embedded images.
Compare each bank's summary.json, guard.json and per-clip scores.npz to
its own installed model. Review shadow error separately from foreground.
The packed file is for testing in viewers that support material variants.

For a further pass, score the restored model and repeat the refine,
review and select commands with new directories. Two-key transitions
use upper-body corrections with the root fixed and predicted wrist motion
limited to 0.45 native pixels per pass. Review repeated passes against
the installed baseline as well as the previous result.

After body refinement, run the wall lean correction before packing uniforms.

```sh
python "$tools/stock_fall.py" "$work/refined/Crossbowman00.glb" "$work/lean" --lean
python "$tools/spatial_review.py" "$work/lean" --whole-bank
python "$tools/uniform_review.py" "$work/lean/Crossbowman00.glb" "$work/shared" --jobs 3
```

The lean uses measured stirrup and limb positions for both transition
directions. The right elbow bends down and back to keep it stable as the
stock swings. The left hand leaves the stock to reach over the wall.
Inspect these transitions from the side and front. In the gallery the
other crossbow uniforms include these clips, falls and passenger actions.

### Repeated poses, gestures and paired actions

A sprite pose can recur across several actions. The match pass compares
all sixteen encoded frames plus their offsets. It copies tracks only for
compatible visible props. Keep this pass separate from selection. Two
keys can have the same silhouette and still need different joint twists
to reach their respective neighbors.

```sh
src="$work/refined/Crossbowman00.glb"
python "$tools/pose_matches.py" "$src" "$work/matches"
python "$tools/spatial_review.py" "$work/matches" --whole-bank
python "$tools/spatial_bank.py" "$src" "$work/selected" --select "$work/matches"
python "$tools/stock_alert.py" "$work/selected/Crossbowman00.glb" "$work/alert"
python "$tools/spatial_review.py" "$work/alert" --whole-bank
```

The optional `--nearby` match pass limits local rotations to 36 degrees
and marker displacement to 2.5 pixels. Run it on a scored result for a
second round. The alert pass fits the right-hand gesture and checks that
the left hand supports the stock. Check the forward and return animations
individually because their gesture timing differs. To relinearize a body
fit several times before selection use `spatial_bank.py --refine --iterations 3`.

```sh
python "$tools/spatial_lift.py" "$work/alert/Crossbowman00.glb" "$work/lift" --iterations 18
python "$tools/paired_depth.py" "$work/lift/Crossbowman00.glb" "$work/pairs"
```

Passenger fitting checks the source images, fits the lift once and uses
the same keys for the hold and reversed drop. Review the entire triplet
together. Try fewer iterations if the grip or speed checks fail.
The depth experiment displays the original pair, the passenger over the
carrier and a depth composite, in groups of three rows. The passenger
uses the same key and position as the carrier with a quarter-turn offset.
The report compares RGB error on common foreground and on changed pixels.
Positive margin gains indicate lower summed RGB error when the carrier
must be at least that many native depth units in front. These comparisons
are offline and leave runtime rendering unchanged.

Use `paired_depth.py --margins 6 12` to preview the occlusion setting for
Little John and MerryManC. On a staged copy, `contour_bake.py --paired`
uses those thresholds during synchronized lifts and drops. Make both
carrier GLBs available in the staging models folder. The test removes a
passenger pixel only when the carrier covers it and is sufficiently far
in front. The moving carry uses one passenger pose with several different
carrier frames, so it remains intact.

For a new shared bank try `uniform_review.py --shared-camera --paired
--retexture`. The geometry, animation and projection come from the master.
Each uniform has its own diffuse fit and color transform. This run also
scores the master. Inspect every guard and score before using the packed GLB.

### Crossbowman contact and footwork pass

Start with a selected native bank after fitting the crossbow, gestures and
passenger tracks. Run from the campaign workspace with the GPU solver enabled.
Use fresh directories for each pass so the prior scores and textures remain
available. The animation names are shared across classes, but the measured
positions and even the actions can differ. For instance, the crossbowman
kicks during `StrikingStraightStrongSword`.

```sh
src="$work/selected/Crossbowman00.glb"
for stage in clearance rise punch extract lean ladder landing kick rungs stance stride swing close passenger
do
    python "$tools/stock_$stage.py" "$src" "$work/$stage" || exit 1
    src="$work/$stage/Crossbowman00.glb"
done
python "$tools/spatial_review.py" "$work/passenger" --whole-bank --paired
python "$tools/hand_intersections.py" "$src" "$work/contacts.json"
```

In the enlarged views, check the lookout glove against the brow, the free
hand against the ground through the fall and rise, and the supporting boot
through the kick. Step through both ladder joins and the complete strafe
loop. During the charge, check the raised knee and both hands on the stock.
On stairs, compare each planted toe to the frame travel through the loop.
Check that both gloves stay on the stock through the round and semiround
strikes, especially at full extension. In the lift, follow the left hand
as the passenger settles on Little John’s shoulders. Check `guard.json` and the contact report before packing.

To repeat the texture experiment, keep a previous scored review of the
kick stage with each numbered GLB and its `scores.npz` in a separate
subdirectory. Supply that directory as `base`. The fit uses the poses from
that review, then transfers the images to the passenger bank. The exclusions
apply to this texture pass and include identical poses in other clips.

```sh
base="$work/kick-uniforms"
python "$tools/uniform_review.py" "$src" "$work/passenger-uniforms" \
    --jobs 3 --paired --shared-camera --retexture \
    --texture-source "$base" --texture-scores "$base" \
    --hold-out WalkingUpright StandingUpSword ParryingSword \
    StrikingStraightStrongSword TransitionWaitingAlertedLeaningOut \
    DyingUpright DrinkingAle BeingTied TransitionLoadingBow StrafingRightSword \
    WaitingAlerted TransitionEquipBow FallingBackBow RunningUpright
python "$tools/stock_playback.py" "$work/passenger-uniforms/Crossbowman.glb" \
    "$work/playback/Crossbowman.glb"
```

Compare RGB error on the excluded actions with a control using the same
motion and texture source without `--retexture`, `--texture-scores` or
`--hold-out`. Use the native bank for sprite rendering. The playback
export adds samples for glTF viewers and verifies native transforms,
hand intersections, sustained grips and string drift before saving.

For a further geometry pass, use the scored passenger bank as the starting
point. Each round fits a different batch of contours. Glove weights lock
nearby control points, and the face checks compare against the initial mesh
throughout. The first unsuccessful validation ends the fit.

```sh
base="$work/passenger-uniforms"
python "$tools/contour_shape.py" "$base/Crossbowman00" "$work/contours" \
    Crossbowman00 --refine-rounds 3
python "$tools/uniform_review.py" "$work/contours/Crossbowman00.glb" \
    "$work/refined" --jobs 3 --paired --shared-camera --retexture \
    --texture-source "$base" --texture-scores "$base" --interior-weighting \
    --hold-out WalkingUpright StandingUpSword ParryingSword \
    StrikingStraightStrongSword TransitionWaitingAlertedLeaningOut \
    DyingUpright DrinkingAle BeingTied TransitionLoadingBow StrafingRightSword \
    WaitingAlerted TransitionEquipBow FallingBackBow RunningUpright
```

Interior weighting samples up to 208 ranked poses plus the baseline set.
Pixels on either silhouette boundary contribute 18% of the usual weight.
Check changes in brightness and contrast in the enlarged sprites, especially
the thin stock and sleeves. Recheck hand intersections and export playback
from the new packed GLB after any geometry change.

### Crossbow grip and visibility

Run this pass once on the refined uniforms. It keeps both arms fixed and
slides the weapon, live strings and bolt together along the stock. Each
action uses one offset for its entire duration, including the loop seam.
The offset table comes from testing zero through four native pixels on the
even headings and checking the odd headings separately. The grip check
rejects changes to which palms hold the stock. For a different rig, repeat
the sweep and inspect the hand positions before using these values.

```sh
base="$work/refined"
python "$tools/stock_seat.py" "$base/Crossbowman00/Crossbowman00.glb" "$work/seated"
python "$tools/uniform_review.py" "$work/seated/Crossbowman00.glb" \
    "$work/finished" --texture-source "$base" --finish-stock \
    --jobs 3 --paired --shared-camera
python "$tools/stock_playback.py" "$work/finished/Crossbowman.glb" \
    "$work/finished-playback/Crossbowman.glb"
```

Apply the vertex colors after transferring each uniform so the material
compatibility check still compares the same equipment. The finish changes
the limb and stirrup radii around their existing centerlines. Inspect the
stirrup in side views and the string tips during loading. Compare the
paired lift and drop scores separately because the carrier obscures some
of these pixels.

### One-handed pickup and recovery

```sh
base="$work/finished"
python "$tools/stock_pickup.py" "$base/Crossbowman00/Crossbowman00.glb" "$work/pickup"
python "$tools/uniform_review.py" "$work/pickup/Crossbowman00.glb" \
    "$work/equipped" --texture-source "$base" --ale-bottle \
    --jobs 3 --paired --shared-camera
python "$tools/stock_playback.py" "$work/equipped/Crossbowman.glb" \
    "$work/equipped-playback/Crossbowman.glb"
```

The crossbow stays in the left hand during the reach. The first key swings
the butt below the knee in a single tick. Check both stock endpoints against
the traced path before accepting that speed. The right hand takes the ale
bottle at the action event on zero-based key 3. Visibility uses a step track.
The playback export follows the palm between keys and checks its distance
from the bottle. Searching and waking use the matching poses without the
bottle, and the alerted glance retains its two-handed grip.

### Combat reactions

```sh
base="$work/equipped"
python "$tools/stock_reaction.py" "$base/Crossbowman00/Crossbowman00.glb" "$work/reactions"
python "$tools/uniform_review.py" "$work/reactions/Crossbowman00.glb" \
    "$work/combat" --texture-source "$base" --jobs 3 --paired --shared-camera
python "$tools/stock_playback.py" "$work/combat/Crossbowman.glb" \
    "$work/combat-playback/Crossbowman.glb"
```

In the low parry both boots leave the ground for the two peak frames and
the left foot lands first. The weakness sequence rocks over two planted
feet. The two struggle clips use identical sprite poses and keep separate
event tracks. Between keys 9 and 10 the playback solver slides the right
hand back while the left closes. Check the maximum gap to the nearer palm
through this transfer as well as the usual sustained grips.

### Guard shape, upright transitions and bottle pickup

Run in `output/cast`. Set `base` to the folder containing the six scored,
finger-rigged guard variants. Each subfolder must still contain its GLB and
`scores.npz`. Use a separate working folder per class. Change `family` to
`Guard B` for the spearman.

```sh
family="Guard A"
bank="${family}00"
python "$tools/contour_shape.py" "$base/$bank" "$work/body" "$bank" --refine-rounds 3
source_dir="$base"
for pass in first second; do
    python "$tools/uniform_review.py" "$work/body/$bank.glb" "$work/$pass" \
        --texture-source "$source_dir" --texture-scores "$source_dir" \
        --jobs 2 --paired --shared-camera --retexture --interior-weighting \
        --hold-out WalkingUpright StandingUpSword ParryingSword \
        StrikingStraightStrongSword LeaningOut DyingUpright DrinkingAle \
        BeingTied ParryingLowSword StrafingRightSword WaitingAlerted \
        LookingRightAlerted FallingBackSword RunningUpright
    source_dir="$work/$pass"
done
python "$tools/guard_idle.py" "$work/first/$bank/$bank.glb" "$work/idle"
python "$tools/guard_pickup.py" "$work/idle/$bank.glb" "$work/reach"
python "$tools/guard_reach.py" "$work/reach/$bank.glb" "$work/ground"
native="$work/ground/$bank.glb"
if [ "$family" = "Guard B" ]; then
    python "$tools/spear_extract.py" "$native" "$work/pull"
    native="$work/pull/$bank.glb"
fi
python "$tools/uniform_review.py" "$native" "$work/equipped" \
    --texture-source "$work/second" --ale-bottle --jobs 2 --paired --shared-camera
python "$tools/halberd_playback.py" "$work/equipped/$family.glb" \
    "$work/playback/$family.glb"
```

The first texture fit uses the previous geometry. The second uses the reshaped
surface and its new scores. Compare the held-out actions after both passes.
The standing pose can replace keys only when all sixteen sprite images and
their offsets match. Check the motion into each shared pose for foot sliding,
wrist flips and equipment contact.

At the pickup event on key 3, the halberd guard takes the bottle in his left
hand and the spearman uses his right. Inspect the front and both sides at
enlarged pixel scale. Check the spearman's free hand between keys 0 and 1
where it passes underneath the hand supporting the spear.

For the spearman's combat injury, check the arrow against the left palm
from key 3 through key 5. The tip starts in the wound, follows the hand
during the pull, then drops in front of the boots. The right hand keeps
the spear steady. The playback check measures the distance to the finite
arrow shaft between native keys as well as the sustained spear grip.

### Archer uniforms, grip and playback

Use a fresh working directory on a machine with EGL. Run from the cast
directory. The pose search compares passes at 9 and 24 iterations, fits
the bow family separately, then checks the assembled transition seams.
All six variants share the same rig and clips.

```sh
export SPATIAL_EGL=1 OPENBLAS_NUM_THREADS=1
a="$work/archer"
python "$tools/archer_bank.py" "$a"
python "$tools/contour_shape.py" "$a/screened" "$a/shape" Archer00 --refine-rounds 3
python "$tools/archer_motion.py" "$a/shape/Archer00.glb" "$a/motion/Archer00.glb" "$a/late/Archer00.glb"
python "$tools/archer_bank.py" "$a" --passengers
python "$tools/archer_melee.py" "$a/passengers/Archer00.glb" "$a/combat/Archer00.glb" "$a/late/Archer00.glb"
python "$tools/archer_motion.py" --strides "$a/combat/Archer00.glb" "$a/strides/Archer00.glb"
python "$tools/archer_clearance.py" "$a/strides/Archer00.glb" "$a/clear/Archer00.glb"
```

The measured bow axes depend on this rig's mesh, node origins and scale.
When changing the mesh, recheck both tips and the handle across 16 headings.
Check the draw against the quiver, the string against both limb tips and
the arrow against the right palm. The three shots release on key 1, counting
from zero. The game takes over flight at the release event. Check the
left hand sliding along the limb as the archer starts running. The combat
clips with sword names use the bow for close attacks.

Fit the texture on the earlier rig to keep the appearance experiment
independent of later motion changes. Exclude both the named actions and
any identical poses from training.

```sh
python "$tools/uniform_review.py" "$a/screened/Archer00.glb" "$a/base" --paired --shared-camera
python "$tools/uniform_review.py" "$a/shape/Archer00.glb" "$a/tint" --paired --shared-camera \
  --retexture --texture-source "$a/base" --texture-scores "$a/base" --interior-weighting \
  --hold-out WalkingUpright StandingUpSword ParryingSword StrikingStraightStrongSword \
  LeaningOut DrinkingAle BeingTied ParryingLowSword StrafingRightSword WaitingAlerted \
  LookingRightAlerted FallingBackSword RunningUpright ShootingWithBow
python "$tools/uniform_review.py" "$a/clear/Archer00.glb" "$a/first" --paired --shared-camera --texture-source "$a/tint"
python "$tools/uniform_review.py" "$a/clear/Archer00.glb" "$a/second" --paired --shared-camera \
  --retexture --texture-source "$a/first" --texture-scores "$a/first" --interior-weighting \
  --hold-out WalkingUpright StandingUpSword ParryingSword StrikingStraightStrongSword \
  LeaningOut DrinkingAle BeingTied ParryingLowSword StrafingRightSword WaitingAlerted \
  LookingRightAlerted FallingBackSword RunningUpright ShootingWithBow
python "$tools/archer_refine.py" "$a/second/Archer00/Archer00.glb" "$a/refined/Archer00.glb"
python "$tools/uniform_review.py" "$a/refined/Archer00.glb" "$a/poses" --paired --shared-camera --texture-source "$a/second"
python "$tools/archer_swing.py" "$a/refined/Archer00.glb" "$a/swing/Archer00.glb"
python "$tools/contour_shape.py" "$a/swing" "$a/detail" Archer00 --refine-rounds 1 --reference "$a/screened" --first-round 3
python "$tools/uniform_review.py" "$a/detail/Archer00.glb" "$a/native" --paired --shared-camera \
  --retexture --fine-tune --interior-weighting --texture-source "$a/poses" --texture-scores "$a/poses" --archer-gear \
  --hold-out WalkingUpright StandingUpSword ParryingSword StrikingStraightStrongSword \
  LeaningOut DrinkingAle BeingTied ParryingLowSword StrafingRightSword WaitingAlerted \
  LookingRightAlerted FallingBackSword RunningUpright ShootingWithBow
python "$tools/archer_clearance.py" --pack "$a/native" "$a/play/Archer.glb"
python "$tools/gear_gallery.py" "$a/native/Archer00" "$a/review" --paired --profile Archer00
python "$tools/gear_gallery.py" "$a/native/Archer00" "$a/review" --compact --html "$a/review.html"
```

All three texture passes keep the same holdout set. The last pass uses
a finer UV grid after the fourth shape adjustment. Supply the original
screened mesh to check cumulative triangle distortion. The equipment
pass adjusts the quiver, bow grip and both halves of the string once.
The pose refinement
allows short transition endpoints to move, checks repeated poses against
all 16 headings and tests the resulting joins against each uniform.
In the lookout sequence check the raised palm near the brow and the bow
on the back. The two transitions use the same poses in reverse order.

Use `native/Archer.glb` for sprite sampling and `play/Archer.glb` for smooth
playback. Check every uniform's `guard.json` and `scores.npz` before promoting
a build. Inspect both the per-clip RGB error and the silhouette. Playback
validation resamples eight times per exported interval and checks native
key equality, hand intersections and bow contact during draws and runs.
For other clips the playback pass finds palms within two native pixels
of the curved bow on consecutive keys. It interpolates their positions
along the limb, smooths elbow turns, and checks the exported tracks again.
A hand that releases between keys is outside this sustained-grip check.

### Refining equipped guard and crossbow transitions

Start with the complete native bank after adding the props. Set `base`
to the directory containing the six scored uniforms and `family` to
`Guard A`, `Guard B` or `Crossbowman`. Run each family in its own folder.

```sh
bank="${family}00"
python "$tools/soldier_transitions.py" "$base/$bank/$bank.glb" "$work/mobile/$bank.glb"
python "$tools/uniform_review.py" "$work/mobile/$bank.glb" "$work/checked" \
    --texture-source "$base" --jobs 2 --paired --shared-camera
playback=halberd_playback
if [ "$family" = Crossbowman ]; then playback=stock_playback; fi
python "$tools/$playback.py" "$work/checked/$family.glb" "$work/smooth/$family.glb"
```

Check the per-clip scores against both the previous fit and the installed
models. The hand projection uses the finger curl to distinguish a grip from
a release. Verify playback after fitting the polearms. A good score at the
native keys can still hide a hand separating from the shaft between keys.

### Two-handed swordsmen

Run from the cast directory with EGL. The three trials vary endpoint
mobility and iteration count. Selection checks the joined clips against
all six uniforms. The contour fit stops when a round fails validation.
The passenger pass uses the same keys for lifting and dropping. Resolve
the free arm before adding fingers so it can leave the sword to punch,
swat or pull an arrow.

```sh
export SPATIAL_EGL=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=2
b="$work/greatsword"
m="Soldier B00.glb"
python "$tools/greatsword_bank.py" "$b"
python "$tools/contour_shape.py" "$b/screened" "$b/shape" "Soldier B00" --refine-rounds 3
python "$tools/greatsword_bank.py" "$b" --passengers
python "$tools/greatsword_motion.py" "$b"
python "$tools/greatsword_hands.py" "$b/motion/$m" "$b/fingers/$m"
python "$tools/uniform_review.py" "$b/fingers/$m" "$b/base" --paired --shared-camera
```

For a fresh build, start the texture fit from the scored base. A previous
review with the same UVs and clip layout can also supply the textures
and scores. The measured trials used earlier pose fits as the donors.
Keep a fixed holdout set when comparing successive passes.

```sh
previous="$b/base"
for pass in first second native; do
  # Reserve the smaller texture adjustments for the last pass.
  tune=
  if [ "$pass" = native ]; then tune=--fine-tune; fi
  python "$tools/uniform_review.py" "$b/fingers/$m" "$b/$pass" --paired --shared-camera \
    --retexture $tune --interior-weighting --texture-source "$previous" --texture-scores "$previous" \
    --hold-out WalkingUpright StandingUpSword ParryingSword StrikingStraightStrongSword \
    ExtractingArrowUpright DrinkingAle BeingTied ParryingLowSword StrafingRightSword \
    WaitingAlerted LookingRightAlerted FallingBackSword RunningUpright StrikingRightSword
  previous="$b/$pass"
done
python "$tools/halberd_playback.py" "$b/native/Soldier B.glb" "$b/play/Soldier B.glb" --steps 12
python "$tools/gear_gallery.py" "$b/native/Soldier B00" "$b/review" --paired --profile "Soldier B00"
python "$tools/gear_gallery.py" "$b/native/Soldier B00" "$b/review" --compact --html "$b/review.html"
```

Inspect the blade during both contact frames of `Hitting` and the left
hand during `ExtractingArrowUpright` and `ExtractingArrowSword`. The palm
tracks the shaft on keys 5–8 and returns to the sword on key 9, counting
from zero. The playback pass checks all native times and transforms,
finger intersections and sustained grips between keys. Review each
uniform’s `guard.json` and per-action scores separately before release.
Compare the final two passes on the held-out clips across all six uniforms.
Sum the RGB absolute differences over shared foreground pixels and divide by
three times their count. A texture-only pass should preserve the silhouette,
shadow and contact checks. Inspect the individual outliers even when the
aggregate improves.

### Soldier A passenger shield

From the campaign workspace, seed Little John's pickup from the equipped
ladder pose. Keep Peasant C's original equipment tracks as the starting
point for the second pickup.

```sh
export SPATIAL_EGL=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=2
s="$work/shield"
python "$tools/passenger_gear.py" "$s/seed" "Soldier A00"
python "$tools/spatial_lift.py" "$s/seed/Soldier A00/Soldier A00.glb" \
  "$s/lifts" --iterations 28 --shield
```

The shield pass fits all 16 directions with a rigid board. It penalizes
the head and left arm crossing the board, then reuses verified pickup
keys for carry and drop. Review the paired images and `guard.json`. Check
Peasant C's side view at facing 4 and shield face at facing 12. The
carrier hides different parts of the passenger in each view.

### Soldier A combat and playback

Use the same workspace and shell variables as the passenger pass. The
three full pose trials are independent of the lifts. To repeat selection
from saved scores, use `select` in place of `screen`.

```sh
m="Soldier A00.glb"
python "$tools/shield_bank.py" "$s" screen
python "$tools/shield_bank.py" "$s" combat
python "$tools/shield_hands.py" "$s/combat/$m" "$s/fingers/$m"
python "$tools/contour_shape.py" "$s/fingers" "$s/shape" "Soldier A00" --refine-rounds 3
python "$tools/shield_bank.py" "$s" passengers
python "$tools/uniform_review.py" "$s/combined/$m" "$s/base" --paired --shared-camera
python "$tools/shield_playback.py" "$s/base/Soldier A.glb" "$s/play/Soldier A.glb"
for bank in base play; do
  python "$tools/shield_mount.py" "$s/$bank/Soldier A.glb" "$s/$bank/finished/Soldier A.glb"
done
```

Inspect the painted face during the last two keys of `ParryingShield`.
Check the hilt crossing the shield during `TransitionRaisingSword` in
both side views. The hand solver treats the shield and sword independently.
The playback export keeps the original poses, bends the arm paths between
keys where gloves intersect, and follows both closed palms with the props.
It rejects sampled hand intersections, changed native transforms and
sustained grip errors above 0.45 native pixels. If a new pose fit changes
those paths, refit the affected arcs and recheck the interpolated result.
Add the leather grip after packing uniforms so the board and its handle
share a rigid transform and the livery switch affects only the painted face.

### Soldier A movement, gestures and equipment

Run this after the passenger merge above. Use fresh review folders. The
first fit changes the body pose, then the second fits the shield around
the new shoulder. It retains the ladder joins and the two-key hold during
the punch. Check the fist from facing 4 and the shield from facings 0 and
12. Check the change of grip during the fourth frame of `DrinkingAle`.

```sh
python "$tools/shield_refine.py" "$s"
hold=(WalkingUpright StandingUpSword ParryingSword StrikingStraightStrongSword
      ExtractingArrowUpright DrinkingAle BeingTied ParryingLowSword StrafingRightSword
      WaitingAlerted LookingRightAlerted FallingBackSword RunningUpright StrikingRightSword)
python "$tools/uniform_review.py" "$s/refined/$m" "$s/colors" --shared-camera --paired \
  --retexture --interior-weighting --texture-scores "$s/base" --hold-out "${hold[@]}"
python "$tools/uniform_review.py" "$s/refined/$m" "$s/equipped" --shared-camera --paired \
  --texture-source "$s/colors" --texture-scores "$s/colors" --hold-out "${hold[@]}" \
  --retexture --interior-weighting --fine-tune --ale-bottle
python "$tools/shield_playback.py" "$s/equipped/Soldier A.glb" "$s/smooth/Soldier A.glb" --refined
for bank in equipped smooth; do
  python "$tools/shield_mount.py" "$s/$bank/Soldier A.glb" "$s/$bank/finished/Soldier A.glb"
done
```

The example fits fresh textures against the current pose bank. Reusing an
earlier review as the texture source can give different colors. Keep
the same held-out clips across trials. Use the refined playback arcs with
this movement bank only. The bottle appears on the pickup event, follows
the palm between keys and disappears at the end of the clip. Finger curl
during that gesture has no effect on the sheathed sword.

### Archer gestures and arrow removal

Use the equipped Archer bank from the uniform pass above as the source.
The glove positions are in native sprite pixels. During arrow extraction
the left palm carries the bow and the right palm pulls the shaft on keys
5 through 7. Check the repeated recoil on keys 0 through 4, then watch the
shaft fall on key 8 at facing 4. In the drinking clip the bow moves to the
back and the right palm takes the bottle at the pickup event.

```sh
python "$tools/archer_gestures.py" "$a/native/Archer00/Archer00.glb" "$a/gestures/Archer00.glb"
python "$tools/uniform_review.py" "$a/gestures/Archer00.glb" "$a/equipped" --paired --shared-camera \
  --texture-source "$a/native" --ale-bottle
python "$tools/archer_clearance.py" --pack "$a/equipped" "$a/play-gestures/Archer.glb"
```

Check every uniform's `guard.json` and compare the three changed clips
against the previous scores. The smooth export checks the shaft and bottle
against the same palm positions between the original frames.

### Archer quiver, fingers and release

Start from the gesture pass before adding the bottle. Keep the six
texture donors from the uniform pass. The body and quiver fits use the
same input pose so a quiver adjustment cannot pull the shoulders with
it. Leave partially hidden quivers with the body fit.

```sh
mkdir -p "$a/balanced" "$a/hands"
python "$tools/archer_balance.py" "$a/gestures/Archer00.glb" "$a/balanced/Archer00.glb"
python "$tools/archer_fingers.py" "$a/balanced/Archer00.glb" "$a/hands/Archer00.glb"
python "$tools/uniform_review.py" "$a/hands/Archer00.glb" "$a/grips" --paired --shared-camera \
  --texture-source "$a/native" --ale-bottle
python "$tools/archer_clearance.py" --pack "$a/grips" "$a/play-grips/Archer.glb"
```

Check the aiming pose from both sides. The shaft should run over the
knuckles beside the bow. Watch the draw hand open during unloading and
the bow hand drop after the leaning shot. The export checks the arrow
mesh against the bow and support glove between keys. It checks the draw
hand against the nock separately because the fingers touch the string.
The firing event stays on key 1 for all three shot directions.

To remove the seams between individual cylinders, run the continuous bow
pass on both packed files. It keeps the string anchors and the handle
radius. Running it after packing lets the uniform pass compare the same
mesh layout against each original texture donor.

```sh
python "$tools/archer_bow.py" "$a/grips/Archer.glb" "$a/curved/native/Archer.glb"
python "$tools/archer_bow.py" "$a/play-grips/Archer.glb" "$a/curved/smooth/Archer.glb"
```

### RobinTown cloak and archery

Start with the paired RobinTown bank after the lift pass. Keep the standing
reference fixed because its foot height sets the floor across all actions.
The body fit uses separate settings for planted feet, free motion, locked
endpoints and upper-body corrections. Score the reshaped mesh before
refitting its texture. Run from `output/cast` with the campaign tools on
`PYTHONPATH` and the spatial renderer available.

```sh
t=../spatial/town
mkdir -p "$t/balanced" "$t/shape" "$t/archery" "$t/native" "$t/smooth"
python "$tools/town_balance.py" "$work/passengers/RobinTown/RobinTown.glb" "$t/balanced/RobinTown.glb"
python "$tools/contour_shape.py" "$t/balanced" "$t/shape" RobinTown --refine-rounds 4
python "$tools/spatial_review.py" "$t/shape" --bank RobinTown --whole-bank --paired
python "$tools/town_archery.py" "$t/shape/RobinTown.glb" "$t/archery/RobinTown.glb" --retexture
python "$tools/town_recovery.py" "$t/archery/RobinTown.glb" "$t/recovery/RobinTown.glb" ../phase2/models/RobinTown.glb
python "$tools/town_climb.py" "$t/recovery/RobinTown.glb" "$t/climb/RobinTown.glb" ../phase2/models/RobinTown.glb
python "$tools/town_field.py" "$t/climb/RobinTown.glb" "$t/field/RobinTown.glb" ../phase2/models/RobinTown.glb
python "$tools/town_outline.py" "$t/field/RobinTown.glb" "$t/cloth/RobinTown.glb"
python "$tools/spatial_review.py" "$t/cloth" --bank RobinTown --whole-bank --paired
python "$tools/town_color.py" "$t/cloth/RobinTown.glb" "$t/color/RobinTown.glb"
python "$tools/town_execution.py" "$t/color/RobinTown.glb" "$t/execution/RobinTown.glb"
python "$tools/town_jump.py" "$t/execution/RobinTown.glb" "$t/jump/RobinTown.glb"
python "$tools/town_melee.py" "$t/jump/RobinTown.glb" "$t/native/RobinTown.glb"
python "$tools/spatial_review.py" "$t/native" --bank RobinTown --whole-bank --paired
python "$tools/town_playback.py" "$t/native/RobinTown.glb" "$t/smooth/RobinTown.glb" --steps 12 --samples 8
```

The cloak fit expects the original section counts from `hood_fit.py`.
The two fitted displacement fields adjust the hem and shoulders. The
color pass uses visible triangles in the overlapping foreground and
reserves four directions per pose. The draw hand closes around the
nock, and the shaft passes over the support glove. The high and level
shots release at key 1 and have five poses each in the hooded bank.

The final contour pass adjusts the hood and both cape shapes while
pinning the neckline. It checks triangle area and orientation, refreshes
the colors under the updated normals, then stitches a green lining into
the open cape. A separate fold follows the drawing arm, with a second
color fit restricted to that fold. Run this pass once on the unlined
mesh from the field pass.

The body color pass uses the cloth review scores to select aligned poses.
It gives extra weight to the upright stance, roll and sword execution.
Check the twelve reserved actions and four unused directions per pose
before keeping the new texture.

For `ExecutingSword`, inspect keys 2 through 7 from headings 0, 4, 8 and 12.
The right hand sweeps low then rises above shoulder height. The blade
search stays near this arc to avoid following the slung bow or belt.
Keys 8 and 9 hold the same pose through the action event.

For vertical jumps, inspect the hand path across each takeoff and landing.
The shoulder boost has a larger height offset than the standing jump.
Check the wrist displacement both relative to the hips and in world space.

The final melee pass refits held strikes and jump transitions. Compare
the left round strike at keys 1, 3, 5 and 7, then check the vertical
blade in the middle of the parry transition. The palm should follow
the hilt through both actions and between the exported keys.

Inspect `WaitingCape` from behind for exposed shoulders. Watch the hands
reach around the hood during both bow transitions. In the smooth file the
cape opens between the first two keys so the hands can emerge through
the slit. Playback checks the exported triangles for intersections
between the cloth, hands and equipment, and checks the arrow against
the bow and support hand. Keep using the native file for sprite baking.

The recovery pass starts the bow roll from matching unarmed poses and
uses the ready stance from bow loading to fit the landing. Inspect the
overhead swing on key 6. The wall and jump fits preserve the animation
timings and limit changes at the adjoining poses.

For sword strikes, the solver scores the same 3D blade against thin edges
and pale highlights in all 16 views. The action list in `town_blade.py`
limits that search to motions where the blade is visible enough to help.
The glove fit also covers the other drawn poses. Inspect the first reach
and the reverse transfer in the lowering action. The glove closes while
the hilt is still on the belt and the blade slides through the sheath.
Smooth playback resamples the grip, checks for intersecting gloves, and
rejects sustained gaps over half a sprite pixel.

The climb pass fits ten transitions, with separate hand and ankle targets
for the vault over a crenel. Inspect the green sleeves on keys 4 to 7.
The raised boot and the hand can occupy the same image region. Check
from the side as well as the back. Keep the vertical offset at the
action event in the sprite bank. The actor changes map position there,
so a stationary GLB viewer shows a vertical jump.

The last pass fits unhooded archery. Watch the left hand catch the
upper bow limb and slide down to the grip. During unloading the nock
stays at the fingers until the arrow disappears. The unhooded shots
have four keys and release on key 1. Check both the low and high shots
in the smooth export, including the first moment of recoil.

#### Seat the town sword

Start with the clean town rig after the sword surface pass. Keep the
input for comparison. The new scabbard uses the same leather atlas.
Its lining tapers to the blade point, and the rolled lip clears the
guard at a grip height of 0.1181 m above the scabbard origin. The
`SpriteOrigin` marker lets later falls move the actor and equipment
together while retaining the original frame anchors.

```sh
export TOWN_SOURCE="$t/textured/RobinTown.glb" TOWN_CASE="$t/case/RobinTown.glb"
mkdir -p "$t/case"
python "$tools/town_case.py" "$TOWN_SOURCE" "$TOWN_CASE"
PYTHONPATH="$tools:$PYTHONPATH" python -m unittest test_town_case test_sword_surface.Surfaces
```

The tests slide the blade through 121 positions, check the UVs and
normals on the exported mesh and compare the other meshes with the input.

#### Fit the town idle turn

The twelve drawings of `WaitingUpright` contain seven unique poses.
Each view of each return pose matches one on the outward sweep. Use
one set of controls for both passes. The long pauses end three ticks
before the next drawing so the head and shoulders can turn smoothly.

```sh
export TOWN_STANCE="$t/stance/RobinTown.glb"
python "$tools/town_stance.py" "$TOWN_CASE" "$TOWN_STANCE"
PYTHONPATH="$tools:$PYTHONPATH" python -m unittest test_town_stance
```

In the close-up, check both planted boots, the hand beside the guard
and the lower half of the bowstring behind the hip. The export tests
sample the moving triangles at quarter ticks. They also check the
string pins, sword seating, loop seam, original action clock and pauses.
Compare drawing 1 with the last drawing of `StandingUp` in all 16 views.

#### Seat the feather on the right of the town hat

Triangulating the red pixels in the standing views places the feather
on Robin's right. In a straight front view that is the viewer's left.
This step closes the old socket, turns the feather and stitches it to
the opposite brim. It keeps the rest of the crown and the face intact.
It also adjusts the hat's position under the hood and preserves the
sprite scale independently of the new tip height.

```sh
export TOWN_FEATHER="$t/feather/RobinTown.glb"
python "$tools/town_feather.py" "$TOWN_STANCE" "$TOWN_FEATHER"
PYTHONPATH="$tools:$PYTHONPATH" python -m unittest test_town_feather
```

The seam test welds UV duplicates before counting incident faces. The
hood test checks all 431 hooded samples. Check hands and weapons in
motion separately, especially when Robin brings the blade overhead.

#### Fit the town sword stance and circular sweeps

The six strikes share drawings across all 16 directions. Each full
sweep and its corresponding half sweep use identical local motion.
Keep both action IDs, the cue at drawing 3 and the action marker at
drawing 5. The game can hold that drawing and turn the actor in place.
Baking another turn into the skeleton would rotate him twice.

The short cuts reuse drawings 1, 2, 3, 4 and 9 of the longer swings.
Their own drawing 4 needs a different foot placement. The pose table
also has intermediate controls for the elbows, blade and back gear.
The sword follows one fixed socket in the right hand. During the left
sweep, the left hand catches the pommel at drawing 3 and holds it
through drawing 7. Check drawings 2 through 4 of the short left cut
for the corresponding grip.

```sh
export TOWN_SWEEPS="$t/sweeps/RobinTown.glb"
python "$tools/town_sweeps.py" "$TOWN_FEATHER" "$TOWN_SWEEPS"
PYTHONPATH="$tools:$PYTHONPATH" TOWN_SAMPLES=3 python -m unittest test_town_sweeps
```

Inspect the guard and tip from the front and both sides. The tests
compare their positions with the reconstructed blade path and check
the hands, blade, bowstring and feet between stored keys. Check the
recovery from the right sweep at full size for forearm clearance.

### Forest Robin

Use the forest sprites for this bank. The shared action names can hide
different body proportions, equipment and poses. In particular, Robin
wields a staff in the forest actions named `Sword`. From `output/cast`,
use the same Python environment and spatial renderer as for RobinTown.

```sh
f=../spatial/forest
mkdir -p "$f/balanced" "$f/shape"
python "$tools/forest_balance.py" ../phase2/models/RobinHood.glb "$f/balanced/RobinHood.glb"
python "$tools/contour_shape.py" "$f/balanced" "$f/shape" RobinHood --refine-rounds 4
python "$tools/spatial_review.py" "$f/shape" --bank RobinHood --whole-bank --paired
```

The second fit keeps the ends of the strides fixed and increases the
penalty for moving planted toes. The idle pass also preserves both leg
chains and the hips throughout the clip. Check the idle loop boundary,
then compare foot height in the walk and run before adjusting the mesh.

Use the scores from the shape review to choose texture observations. The
staff pass fits separate gloves, holds the hand order through strikes,
and projects the wrists back onto their grip targets after each body
correction. Keep the unmodified model as the reference for the final
motion and contact checks.

```sh
python "$tools/forest_staff.py" "$f/shape/RobinHood.glb" "$f/staff/RobinHood.glb" ../phase2/models/RobinHood.glb --retexture
python "$tools/spatial_review.py" "$f/staff" --bank RobinHood --whole-bank --paired
```

In the overhead block, look for a wider grip as the left hand moves
down the shaft. Check that the left hand releases in the long jump and
changes sides when stowing the staff. This pass targets native keys.
Check interpolated motion separately before publishing a playback GLB.

```sh
python "$tools/forest_playback.py" "$f/staff/RobinHood.glb" "$f/native/RobinHood.glb" "$f/smooth/RobinHood.glb" ../phase2/models/RobinHood.glb
python "$tools/spatial_review.py" "$f/native" --bank RobinHood --whole-bank --paired
```

The playback pass separates intersecting gloves at native keys first.
It then inserts samples between those keys for continuous staff contact
and for free hands passing close together. Use the native output for
sprite rendering and the smooth output for interpolation. Validation
compares every retained key and tests the skinned hand surfaces at
eight samples per exported interval.

Fit the remaining transitions and recoveries against the separated
native model. The lift pass verifies that all sixteen source views share
the carry pose and reverse the lift for the drop. It uses the same
solution for those keys and allows the passenger’s feet to leave the
ground. Review the archer's hand during arrow extraction and the two
identical impact keys in `ExecutingSword`. Rebuild interpolation after
the new poses have passed review.

```sh
python "$tools/forest_recovery.py" "$f/native/RobinHood.glb" "$f/recovery/RobinHood.glb" ../phase2/models/RobinHood.glb
python "$tools/spatial_review.py" "$f/recovery" --bank RobinHood --whole-bank --paired
python "$tools/forest_finish.py" "$f/recovery/RobinHood.glb" "$f/finish/RobinHood.glb"
python "$tools/forest_sling.py" "$f/finish/RobinHood.glb" "$f/sling/RobinHood.glb"
python "$tools/forest_archery.py" "$f/sling/RobinHood.glb" "$f/archery/RobinHood.glb" ../phase2/models/RobinHood.glb
python "$tools/forest_equip.py" "$f/archery/RobinHood.glb" "$f/equip/RobinHood.glb" ../phase2/models/RobinHood.glb
python "$tools/forest_playback.py" "$f/equip/RobinHood.glb" "$f/final/RobinHood.glb" "$f/playback/RobinHood.glb" ../phase2/models/RobinHood.glb
python "$tools/forest_contacts.py" "$f/playback/RobinHood.glb" --samples 3
python "$tools/spatial_review.py" "$f/final" --bank RobinHood --whole-bank --paired
```

The finish pass uses recovery scores to select well-aligned poses for
texture fitting. It gives extra weight to the wall transitions, roll, staff
idle and right strike. Reserve the walking, running and parry clips listed
in `town_color.EXCLUDE` for evaluation. The quiver scales along its own
long axis to preserve its tilt and skin weights. Check the back view in
`WalkingSword` and the side view in `WaitingUpright` for equipment alignment.

The optional sling fit requires the Python `vtk` package for voxelizing
the animated body. It fits the stowed bow in staff idle, forward and
backward walks, both strafes, parry and both parry transitions. It samples
thin brown pixels in all sixteen directions, excludes the projected staff
and penalizes intersections with the body and quiver. Playback reconnects
both string segments to the bow tips between keys. Check both strafes in
slow motion where the left shoulder rises and the right thigh approaches
the lower string. Other staff actions still lack a stowed bow. Skip the
sling step and pass the finish model to archery to compare them without
the change in equipment visibility.

Run `python "$tools/sling_clearance.py" "$f/playback/RobinHood.glb" --samples 2`
after including the sling. This checks every exported pose plus the midpoint
between each pair, including string connectivity and triangle intersections
against the body, staff and quiver.

The archery pass covers level and high aim, both shots, the transitions
between elevations, loading and unloading. It checks all sixteen source images before
sharing poses. The hand and arrow coordinates in `forest_archery.ANCHORS`
are specific to this rig. Refit those coordinates after changing the
glove shape. The drawing fingers follow the nock between keys, while
the supporting hand stays on the grip. During release the arrow moves
forward until the game takes over on the second pose. Inspect both
the arrow's path over the glove and the lower string by the forearm.
Use the native file for sprite baking and the playback file for real-time
inspection. The contact checker expects the added playback samples.

For forest Robin, unloading uses loading poses 5, 3, 2, 1 and 0 in that
order. Preserve this shorter sequence and the original action events.
`forest_load.py` adds a spine joint for the quiver, leaving the other
actions in their previous bind pose. During playback the case tilts as
the torso turns. The arrow crosses the shoulder along a path selected
from exposed glove vertices, with penalties for body contact and jumps
between consecutive samples. The same path runs in reverse during loading.
Inspect the reach from the side and behind, especially where the arrow
tip leaves the case. The checker allows the arrow inside the quiver,
tests the case against the body and staff, and checks arrow contact
with the string and rest only once the arrow is nocked. Rerun it after
changing the hand, quiver, bow geometry or playback sampling rate.

The forest equip pass uses ten poses. Robin catches the upper limb on
pose 2, slides down to the handle by pose 6 and ends on the first loading
pose. Stowing plays poses 8 through 1 in reverse. The pass verifies these
matches in all sixteen views before sharing the curves.

`forest_equip.json` contains fitted local joint and prop controls. Each row
starts with a time in 48ths of a native frame, followed by a translation
in the node's local units, a scale, or a quaternion in xyzw order. The
`reach` array retimes simple channels between poses 1 and 2. Extra knots
steer the glove around the string and keep the case clear of the shoulder.
After the catch, derive the bow position from the left grasp and
`forest_limb`. Rebuild both string halves from the tips and the shared
nock. When changing the rig, inspect the side view during the catch and
the rear view as the bow clears the cap. Run the contact check on the
smooth export to catch intersections between native poses.

### Stowed staff clearance during archery

For a free camera, add the optional clearance pass after fitting the bow
catch. Keep the earlier export for sprite comparison. Moving the staff
behind the calf and shoulder costs a few points of silhouette overlap in
some directions.

```sh
python "$tools/forest_playback.py" "$f/equip/RobinHood.glb" "$f/clear/RobinHood.glb" "$f/clear-playback/RobinHood.glb" ../phase2/models/RobinHood.glb --clear-staff
python "$tools/forest_contacts.py" "$f/clear-playback/RobinHood.glb" --staff --samples 3
```

The optional pass is calibrated for the forest Robin rig. In
`forest_carry.json`, `poses` holds local transforms at unique native poses.
Shared endpoints reuse the same controls. Each staff row has a time in
48ths of a frame, a translation and an xyzw quaternion. Nock rows give
the string meeting point in world units during the catch. The curves
come from fitting the shaft and skeleton jointly, then displacing the
shaft along the separation normals of nearby triangles between poses.
The catch keeps both wrists and the case in place while the torso moves.
The elbow follows a smoothed path as the arm passes overhead.

Inspect the bottom of the shaft during recoil and the bowstring near
the shoulder during equip. The extra check tests the staff against the
skin, bow, cord and visible arrow throughout the ten actions. It allows
the arrow inside the case during loading and unloading. Use the smooth
GLB for interpolation and the native GLB for sprite baking.

### Pulling out an arrow

Pass `--extract` to the same playback command to include the staff pass
and `ExtractingArrowBow`. Run the usual staff check plus

```sh
python "$tools/forest_contacts.py" "$f/clear-playback/RobinHood.glb" --extraction-only --samples 3
```

The ten poses include a repeated recoil and end in the loading stance.
`forest_pull.json` stores seven unique poses and a staff curve. Local
rotations use xyzw order. The left palm carries the bow and the right
hand grasps the embedded shaft on pose 5. The wrist rises over the bow
limb before turning the arrow down. The fingers open on pose 8 and
visibility switches off on pose 9. Inspect the sleeve and upper string
during the pull, then the arrow tip during release. The checker requires
a single withdrawal, checks the grasp along the moving shaft, and tests
the arrow against the limbs and cord even while embedded.
