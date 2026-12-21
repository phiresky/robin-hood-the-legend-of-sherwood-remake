# Character Creation Guide

This guide is for coding agents creating playable heroes or NPCs from game cinematics (or other sources). I only spent around ~30min on this total, so treat it accordingly.

Robin, the fighting Commander and King Richard illustrate the decisions along the way. Choose the character, appearance, abilities and animation set for your own mod.

**Film frames → generated frontal image → textured 3D mesh → animated rig → in-game sprites**

We used two separate generation steps. First, we gave selected cinematic frames to an image generator and asked it to create a new, front-facing, full-body portrait in a neutral pose. Then we sent **that generated portrait** to Tripo H3.5 as its single image input. The original film frames supplied the character’s appearance. The portrait supplied the pose and complete silhouette for 3D generation.

## 1. Find the character in the footage

Start by identifying the character’s role and the costume you want. Check whether an existing player or soldier already has suitable abilities and animation timing. A new character can borrow that profile while keeping a separate appearance.

1. Scrub the source film or make a contact sheet. We found Robin and the fighting Commander in `Intro.vid` and Richard in `Outro.vid`.
2. Collect complementary frames. Look for a sharp face, a wider view of the outfit and a side or rear view that explains the silhouette. Use action shots for equipment and movement. Check adjacent frames when a weapon or another actor hides a detail.
3. Record the filename and zero-based frame number. Note what the film shows and what you need to infer. If the requester wants to review the source material, show the selected stills here.

This example extracts one of the Commander frames. Set `FILM` and `FRAME` for each still. The path is for the local full-game installation.

```sh
FILM=datadirs/fullgame_gog/2047/data/Cinematics/Intro.vid
FRAME=985
ffmpeg -i "$FILM" -vf "select=eq(n\\,$FRAME)" -frames:v 1 "frame-$FRAME.png"
```

## 2. Generate a front view before making the mesh

Give the selected stills of **one character** to a reference-guided image generator. We used ChatGPT image generation to create a separate 1024 × 1536 PNG per character. This step fills in areas missing from the footage and removes foreshortening, occlusions and action poses that can confuse the 3D model.

The left column shows one example from each set of source frames. The middle column shows the actual generated PNG submitted to Tripo. Open either image for the full resolution.

| Film still | Generated frontal image sent to Tripo | What to check |
| --- | --- | --- |
| [![Robin in the intro with a sword across his body](sherwood-characters/intro-3250.png)](sherwood-characters/intro-3250.png) **Robin** · Intro 3250 | [<img src="sherwood-characters/robin.png" width="180" alt="Generated full-body Robin with empty hands">](sherwood-characters/robin.png) | Keep the pointed beard, green tunic and diagonal strap. The sword crosses the torso in the film. Remove it from the portrait and attach it later. |
| [![Low-angle view of the fighting Commander](sherwood-characters/intro-0985.png)](sherwood-characters/intro-0985.png) **Commander** · Intro 985 | [<img src="sherwood-characters/commander.png" width="180" alt="Generated Commander facing forward at eye level">](sherwood-characters/commander.png) | Preserve the mail, red cape and lion emblem. Use a clearer face shot to check the moustache. Correct the low camera angle and separate the arms from the cape. |
| [![Richard after lowering his hood in the outro](sherwood-characters/outro-1887.png)](sherwood-characters/outro-1887.png) **Richard** · Outro 1887 | [<img src="sherwood-characters/richard.png" width="180" alt="Generated full-body Richard with hood lowered">](sherwood-characters/richard.png) | Keep the white beard and red tunic. This shot cuts off the lower body. Cross-check the belt and boots against wider shots and flag any guesses. Leave the face exposed for the removable hood. |

Adapt this example prompt to the character. It summarises the approach we used.

> Use the attached film frames as views of the same person. Preserve the face, age, build, costume colours and distinctive details, especially [list the features visible in the stills]. Create one full-length, front-facing portrait at eye level in a relaxed A-pose. Keep the hands empty and clear of the hips, both boots visible and the feet apart. Keep fabric behind the arms. Use even diffuse light, a plain light background and margin around the silhouette. Leave out any removable equipment, scenery, text and cast shadows.

**Review the generated portrait beside the stills before paying for a mesh.** Check identity, costume, hand separation and the outline at small size. Correct missing details in the portrait. Save the source stills and the approved portrait separately so another agent can trace the decisions.

## 3. Generate the mesh from the approved portrait

Set `image_url` to the **generated full-body PNG from step 2**. Keep the film stills from step 1 for visual comparison.

We used **Tripo H3.5 Image to 3D** for all three bodies and **Meshy Rigging** for skeletons and motion. **fal.ai was the API provider used for these runs.** Other providers or direct vendor APIs can be used. Match the model version, settings and output files, and translate field names for the selected API.

The following JSON examples reproduce the requests sent through fal. Replace the uppercase placeholders with accessible file URLs or supported data URIs. The original jobs used base64 PNG and GLB data URIs. Keep credentials out of the document, terminal output and Git. Record the provider, model ID, input checksum, settings and request ID locally so an interrupted job can be resumed without submitting it twice.

**[Tripo H3.5 request schema](https://fal.ai/models/tripo3d/h3.5/image-to-3d/api)** · `tripo3d/h3.5/image-to-3d`

```json
{
  "image_url": "GENERATED_FRONTAL_PNG_URL",
  "geometry_quality": "detailed",
  "texture_quality": "detailed",
  "orientation": "align_image",
  "face_limit": 60000
}
```

1. Submit one character. With the fal queue, POST to `https://queue.fal.run/<model-id>` using the provider’s authorization header. Save the request ID, poll the returned `status_url` and fetch `response_url` on completion. Stop on a terminal error and inspect the response before retrying.
2. Download `model_mesh.url` and save the untouched GLB. Check that the first four bytes spell `glTF`. Load it in a 3D viewer and orbit around the back. Inspect the fingers, gaps between limbs, cape lining, boots and emblem. Check the silhouette again at game size.
3. Work on a copy. The three exports needed a turn before rigging. In **glTF coordinates** we mapped `(x, y, z)` to `(-z, y, x)` for positions, normals and tangent directions. Preserve tangent handedness. Apply this only if the raw export has the same orientation. Verify upright Y and forward +Z after export. A second turn can make the rig face sideways.

![Generated Robin and Commander meshes viewed together before rigging](sherwood-characters/viewer.png)

*Mesh checkpoint. Robin’s strap, the Commander’s lion and both arm gaps should still read clearly. The sword and bow are separate props.*

## 4. Rig and share the motion clips

**[Meshy rigging request schema](https://fal.ai/models/meshy/rigging/api)** · `meshy/rigging`. Set the height to the intended scale in metres. Pick a clip that fits the character’s main action. For a group with compatible rigs, request different actions and retarget them across the group. The JSON below shows Richard’s settings, followed by the clip choices for all three examples.

```json
{
  "model_url": "ORIENTED_GLB_URL",
  "height_meters": 1.87,
  "enable_animation": true,
  "animation_action_id": 219
}
```

| Body | Height | Extra clip requested | Attack used | Guard used |
| --- | ---: | --- | --- | --- |
| Robin | 1.80 m | 219 · right-hand sword slash | Robin | Commander |
| Commander | 1.91 m | 147 · sword parry | Robin | Commander |
| Richard | 1.87 m | 219 · right-hand sword slash | Richard | Commander |

Save the rigged character, walking, running and extra animation GLBs from each result. Keep each character’s own walk and run. See the [Meshy animation library](https://docs.meshy.ai/en/api/animation-library) for action names. Idle, hit and fall were derived from the guard pose with additional joint and body motion. Robin’s bow and crouch poses were authored separately.

- **Retarget by joint name.** Check `Hips`, `RightHand`, shoulders and feet. For each joint in model space, apply `source_pose × inverse(source_bind) × target_bind` to transfer rotation. Convert back to local rotations if the target animation system expects them.
- **Keep locomotion in place.** Subtract the linear start-to-end drift in hip X/Z over each loop. Preserve vertical motion. Let the engine move the actor. Check the last-to-first step at normal playback speed.
- **Attach props to the appropriate bones.** For a right-handed sword fighter, parent the sword to the right hand. Align the grip to the palm and inspect the tip through the full swing. Check the cloak from behind at maximum stride. Adjust weights where the hem follows a boot.
- **Rig removable clothing separately on the same skeleton.** For Richard, fit the raised hood around the head and the folded hood around the shoulders. Animate the hands lifting it back. Keep the face, body scale and foot anchor identical across the two variants.

![Front and rear pose checks for Richard walking, running, guarding and swinging](sherwood-characters/posecheck.jpg)

*Pose checkpoint. Inspect the sword arc and the space between the boots and cloak. The blade reaches the edge of this preview, so allow extra room in the sprite render.*

## 5. When to try a different model or provider

These are researched options. The three production characters used the recipe above. Test a single character at the same render size before changing the whole cast.

| Problem | What to try | How to judge it |
| --- | --- | --- |
| The front matches, but the back of the cloak or armour is invented incorrectly. | Use [Tripo H3.5 Multiview](https://fal.ai/models/tripo3d/h3.5/multiview-to-3d/api) with two to four consistent views in front, left, back, right order. Use the same costume and pose in every view. | Compare the hem, straps and shoulder seams across all 16 directions. Conflicting action stills can make this worse. |
| Hands fuse into clothing or a bent pose keeps defeating the rig. | Clean up the PNG first. Then test [Meshy 7.5 Image to 3D](https://docs.meshy.ai/en/api/image-to-3d) with `ai_model: "meshy-7.5"`, `model_type: "standard"`, `pose_mode: "a-pose"` and textures enabled. | Compare elbow bends, wrist separation and cloak deformation using the same walk and slash. |
| The mesh looks right and only the provider or motion needs to change. | Keep the GLB. Use [Meshy’s direct rigging API](https://docs.meshy.ai/en/api/rigging) and feed its rig task ID to the [animation API](https://docs.meshy.ai/en/api/animation). A compatible local rig can also be retargeted. | Verify joint names, bind pose, scale and clip timing. Changing hosts alone does not require new geometry. |

### Trace a movement from a shipped sprite bank

Use [Sprite Trace](../scripts/sprite_trace/README.md) to study a specific action. Enlarge the pixels before marking joints. Trace the same anatomical landmark in several directions, skip occlusions, and check its projection in other views. Keep measured points separate from the fitted rig. Colors help distinguish overlaps, but cloth can still hide a joint.

For Intro Robin’s upright walk, we traced 18 body landmarks plus both heels across all 22 poses. We fitted those observations to the rig with fixed bone lengths, smoothed the loop and constrained the feet during stance. Render one sprite for each frame and direction of this action. Leave frame delays, motion distances and event indices intact. That produces 352 walk images. For the other actions, use enlarged side and front views to pose the limbs. Check a third direction for depth errors. Use the visible equipment as a guide. Robin holds a quarterstaff even in actions with `Sword` in the name. Constrain both grips to the shaft and check how the hands move during a swing.

The expanded Intro Robin bank uses 842 frame positions across 142 actions. Each position has 16 facings. Sharing identical PNGs reduces 13,472 entries to 8,145 stored images. This includes repeated poses, reversed transitions and the existing leaf pile for `WaitingHidden`. The timing, movement, sounds and action events stay aligned with the template. The compact settings below describe the initial pass for characters with fewer authored motions.

## 6. Render the sprite banks

The production pass used a Python orthographic renderer with ModernGL. Another renderer can reproduce the setup. Match the game’s projection and foot anchor before spending time on surface detail.

| Setting | Example settings |
| --- | --- |
| View | Fixed 32° pitch. For direction `d = 0…15`, use yaw `180° − 22.5° × d`. Keep the light fixed as the body turns. |
| Canvas | The initial pass used 640 × 640 downsampled to 160 × 160 with foot anchor (80, 112). The expanded Intro Robin pass used 512 × 512 downsampled to 192 × 192 with anchor (96, 140), or 224 × 224 with anchor (112, 172) for shoulder assists. |
| Light and shadow | Use a warm key from normalized `(-0.65, 1, 0.48)` with cooler ambient fill. For Intro Robin, project each posed vertex almost straight down to ground X/Z at `(x, z + 0.065y)` after turning the character. Compare the footprint against the source sprites at the same foot anchor. The cast shadow has a separate direction from the key light. Encode visible ground shadow as opaque blue `#0000ff` for `legacy_color_keys`. Keep the background transparent. |
| Core poses per direction | Idle 4, walk 8, run 8, attack 8, guard 4, hit 4, fall 8. Sample loops without repeating the endpoint. |
| Player additions | Bow 6, crouch 8, ready 4, stride 8, sprint 8. Preserve the player action rows even when an ability is disabled. |
| Attack timing | Sample phases `0, .16, .265, .36, .422, .53, .73, 1`. Map the fifth pose to the template row’s `action_done` event. |

Choose the closest existing role in the [unpacked game data](DATADIRS.md). We used `Data/Characters/RobinHood.rhs.d/manifest.json` as the player timing template and `Officier B04.rhs.d/manifest.json` for the soldier. Use the chosen profile to determine which additional actions your character needs. Keep the row order, directions, frame durations and events. Set each row’s path to `frames` and each frame’s file to its rendered PNG. Reuse identical PNGs across rows.

Crop to the non-empty bounding box, including the shadow. Reject any frame touching a canvas edge. If you shift a pose to fit, move the anchor by the same amount. For a crop starting at `(left, top)`, set `offset_x = center_x + left − anchor_x` and `offset_y = center_y + top − anchor_y`. Store the updated profile in `manifest.json` with `pixel_format` set to `legacy_color_keys`.

### Optional example · Give a character a hooded entrance

1. Set the player spawn’s initial `action` to **134** (`WaitingCape`). In [KingsReturn](../mods/intro_duel/Data/Levels/KingsReturn/KingsReturn.rhm.json) this is `beam_mes[0].action`. Refresh the mission data SHA-256 in the [level descriptor](../mods/intro_duel/Data/Levels/KingsReturn.level.json) after editing the mission.
2. Give `WaitingCape` one hooded pose per direction. The [mission loader](../crates/robin_engine/src/engine/level_loading.rs) starts the player in the hidden `Spy` posture with action state `Waiting`. This affects enemy detection as well as appearance.
3. Put five reveal frames per direction in **135** (`TransitionWaitingCapeWaitingUpright`). The [posture transition](../crates/robin_engine/src/engine/transitions.rs) plays them when the player leaves the disguise, for example on a move order. The engine then switches to `Upright`.
4. Keep the ordinary `WaitingUprightBored` idle, its random variants and both idle transitions uncovered. These rows can play again later. Using them for the entrance would let ordinary idling put the hood back up.

![In-game frames showing the hood up, hands raised, running and standing uncovered](sherwood-characters/forest-reveal.png)

*In-game checkpoint. Give the first move order after the opening camera pan. The hood should move before Richard runs and stay down when he stops.*

## 7. Pack and test your character

Create a working directory named after your sprite bank with `manifest.json` and `frames/` inside it. Build the [sprite encoder](../crates/robin_modding_tools/src/bin/encode_mod_sprites.rs) from the repository root. Replace the example bank name below. The destination must be new.

```sh
BANK="Forest Scout"
cargo build -p robin_modding_tools --features cli --bin encode_mod_sprites
mkdir -p work/packed
target/debug/encode_mod_sprites "work/$BANK.rhs.d" "work/packed/$BANK.rhs.d"
```

1. Copy the resulting `sprites.vq.zst` into your mod under `Data/Characters/<bank name>.rhs.d/`. Verify that the encoder accepted every frame you referenced. The number of unique frames depends on your poses and directions.
2. Follow the [example profile patch](../mods/intro_duel/Data/Configuration/profiles.patch.json). Copy a suitable character or soldier profile to a new name, point its `filename` at your bank and configure the abilities. For a playable hero, append the name to `character_order` and use the resulting index for the player spawn. For a soldier, use the soldier profile in the mission roster. See [both spawn types in one level](../mods/intro_duel/Data/Levels/IntroDuel.level.json).
3. Pick a test mission that spawns your new profile. Build the client and launch it with the full game data. Replace the sample mission ID with your own.

```sh
cargo build -p robin_rs --bin robin
export ROBINHOOD_DATA_DIR="$PWD/datadirs/fullgame_gog"
MISSION=IntroDuel
target/debug/robin --mission "$MISSION"
```

Check all 16 facings at native scale. Watch for foot sliding, shadow direction, clipped equipment and attacks that land before contact. Test the character’s specific abilities, transitions and return to idle. Report inherited portraits, voices and placeholder actions. Save an in-game screenshot alongside the original film stills, approved portrait, mesh and motion clips.

### Worked examples in the repository

The [example mod](../mods/intro_duel) shows how different roles and costume changes affect bank size. These counts describe the shipped examples. A new character can use a different action set.

| Bank | Role | Bank frames | What to inspect |
| --- | --- | ---: | --- |
| Intro Robin | Player | 8,145 | Bow, crouch and quarterstaff in IntroDuel |
| Intro Commander | Soldier | 704 | Guard, parry and attack in IntroDuel |
| King Richard | Player | 1,152 | Hood reveal in KingsReturn |
| Hooded Richard | Player | 1,056 | Fixed costume in HoodedTraveller |

**Local production files.** If present, `output/intro-duel/` and `output/richard/` contain the working GLBs and scripts. Inspect `faljob.py`, `rotate.py`, `rigz.py`, `motion.py`, `relight.py` and `packhero.py` in the corresponding directory. The expanded Robin pass uses `output/animation-study/full/`, including `bankgpu.py` and `bankpack.py`. Richard also uses `reveal.py` and `packcape.py`. These are local working files outside Git. Check their paths and cached jobs before running them. A fresh checkout includes the references and finished sprite banks.
