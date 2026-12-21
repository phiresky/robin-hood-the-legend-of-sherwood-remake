# Sherwood Character Creation Guide

Use this guide to reproduce **Intro Robin, the fighting Commander and King Richard** for the Rust port. Richard has two sprite banks. One reveals his face on movement and the other keeps the hood up. The game loads compressed directional sprites. The 3D meshes and rigs are production assets.

**Choose the starting point before spending money.** For an exact match in game, reuse the four [checked-in sprite banks](../mods/intro_duel/Data/Characters). For animation changes, look for the original rigged GLBs first. If you need new geometry, start from the three PNGs below. The same model and settings can produce different meshes on a new run.

## 1. Match the three references

These are the actual 1024 × 1536 inputs. Open a thumbnail to get the full PNG. Submit each file separately.

| Robin Hood | Fighting Commander | King Richard |
| --- | --- | --- |
| [<img src="sherwood-characters/robin.png" width="220" alt="Robin in his green cap and belted tunic">](sherwood-characters/robin.png) | [<img src="sherwood-characters/commander.png" width="220" alt="Moustached Commander in mail, red cape and lion surcoat">](sherwood-characters/commander.png) | [<img src="sherwood-characters/richard.png" width="220" alt="White-bearded Richard with a brown cloak over a red tunic">](sherwood-characters/richard.png) |
| Preserve the feather, narrow silhouette and diagonal strap. | Use the bareheaded fighter from the intro. Check the moustache and red lion. | Use the outro face. Leave the head visible so the hood can move independently. |

If an input is missing, extract face, costume and side views from the supplied film. Use the intro for Robin and the Commander and the outro for Richard. To extract a specific zero-based frame, replace the two shell variables below.

```sh
ffmpeg -i "$FILM" -vf "select=eq(n\\,$FRAME)" -frames:v 1 reference.png
```

Use a reference-conditioned image editor to prepare one clean view. This is a **replacement prompt**. The original PNGs take precedence.

> Preserve the person’s face, age, hairline, build, costume colours and heraldry from the supplied stills. Show one full-length figure facing the camera in a relaxed A-pose, hands empty and clear of the hips, feet separated, both boots fully visible. Keep the cloak behind the arms. Use even diffuse lighting and a plain light background. Leave margin around the silhouette. Omit the weapon, scenery, text and cast shadow.

Show the reference to the requester before a paid generation if they asked to review it. Check that the hands, cloak and tunic have distinct edges. A fused silhouette is much cheaper to correct here than after rigging.

## 2. Generate the mesh

We used **Tripo H3.5 Image to 3D** for all three bodies and **Meshy Rigging** for skeletons and motion. **fal.ai was the API provider used for these runs.** Other providers or direct vendor APIs can be used. Match the model version, settings and output files, and translate field names for the selected API.

The following JSON examples reproduce the requests sent through fal. Replace the uppercase placeholders with accessible file URLs or supported data URIs. The original jobs used base64 PNG and GLB data URIs. Keep credentials out of the document, terminal output and Git. Record the provider, model ID, input checksum, settings and request ID locally so an interrupted job can be resumed without submitting it twice.

**[Tripo H3.5 request schema](https://fal.ai/models/tripo3d/h3.5/image-to-3d/api)** · `tripo3d/h3.5/image-to-3d`

```json
{
  "image_url": "REFERENCE_PNG_URL",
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

## 3. Rig and share the motion clips

**[Meshy rigging request schema](https://fal.ai/models/meshy/rigging/api)** · `meshy/rigging`. This example is Richard’s request. Change the height and action for each character.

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
- **Attach the sword to the right hand.** Align the grip to the palm and inspect the tip through the full swing. Check the cloak from behind at maximum stride. Adjust weights where the hem follows a boot.
- **Build Richard’s hood on the same rig.** Fit the raised hood around the head and the folded hood around the shoulders. Animate the hands lifting it back. Keep the face, body scale and foot anchor identical across the two variants.

![Front and rear pose checks for Richard walking, running, guarding and swinging](sherwood-characters/posecheck.jpg)

*Pose checkpoint. Inspect the sword arc and the space between the boots and cloak. The blade reaches the edge of this preview, so allow extra room in the sprite render.*

## 4. When to try a different model or provider

These are researched options. The three production characters used the recipe above. Test a single character at the same render size before changing the whole cast.

| Problem | What to try | How to judge it |
| --- | --- | --- |
| The front matches, but the back of the cloak or armour is invented incorrectly. | Use [Tripo H3.5 Multiview](https://fal.ai/models/tripo3d/h3.5/multiview-to-3d/api) with two to four consistent views in front, left, back, right order. Use the same costume and pose in every view. | Compare the hem, straps and shoulder seams across all 16 directions. Conflicting action stills can make this worse. |
| Hands fuse into clothing or a bent pose keeps defeating the rig. | Clean up the PNG first. Then test [Meshy 7.5 Image to 3D](https://docs.meshy.ai/en/api/image-to-3d) with `ai_model: "meshy-7.5"`, `model_type: "standard"`, `pose_mode: "a-pose"` and textures enabled. | Compare elbow bends, wrist separation and cloak deformation using the same walk and slash. |
| The mesh looks right and only the provider or motion needs to change. | Keep the GLB. Use [Meshy’s direct rigging API](https://docs.meshy.ai/en/api/rigging) and feed its rig task ID to the [animation API](https://docs.meshy.ai/en/api/animation). A compatible local rig can also be retargeted. | Verify joint names, bind pose, scale and clip timing. Changing hosts alone does not require new geometry. |

## 5. Render the sprite banks

The production pass used a Python orthographic renderer with ModernGL. Another renderer can reproduce the setup. Match the game’s projection and foot anchor before spending time on surface detail.

| Setting | Reproduction target |
| --- | --- |
| View | Fixed 32° pitch. For direction `d = 0…15`, use yaw `180° − 22.5° × d`. Keep the light fixed as the body turns. |
| Canvas | Render at 640 × 640 and downsample to 160 × 160. The nominal foot anchor is (80, 112). |
| Light and shadow | Use a warm key from normalized `(-0.65, 1, 0.48)` with cooler ambient fill. Project each posed vertex to ground X/Z at `(x + 0.65y, z − 0.48y)`. Encode visible ground shadow as opaque blue `#0000ff` for `legacy_color_keys`. Keep the background transparent. |
| Core poses per direction | Idle 4, walk 8, run 8, attack 8, guard 4, hit 4, fall 8. Sample loops without repeating the endpoint. |
| Player additions | Bow 6, crouch 8, ready 4, stride 8, sprint 8. Preserve the player action rows even when an ability is disabled. |
| Attack timing | Sample phases `0, .16, .265, .36, .422, .53, .73, 1`. Map the fifth pose to the template row’s `action_done` event. |

Use the [unpacked game data](DATADIRS.md). Choose `Data/Characters/RobinHood.rhs.d/manifest.json` as the player timing template and `Officier B04.rhs.d/manifest.json` for the soldier. Keep the row order, directions, frame durations and events. Set each row’s path to `frames` and each frame’s file to its rendered PNG. Reuse identical PNGs across rows.

Crop to the non-empty bounding box, including the shadow. Reject any frame touching a canvas edge. If you shift a pose to fit, move the anchor by the same amount. For a crop starting at `(left, top)`, set `offset_x = center_x + left − anchor_x` and `offset_y = center_y + top − anchor_y`. Store the updated profile in `manifest.json` with `pixel_format` set to `legacy_color_keys`.

### Richard’s reveal

The player starts in the bored idle. Use the hooded bank for every `WaitingUprightBored*` row. Render five reveal poses per direction for `TransitionWaitingUprightBoredWaitingUpright`. For the reverse transition, sample the same poses backwards across the existing row length. Movement, ordinary waiting and combat use the uncovered bank. Returning to bored idle can raise the hood again.

![In-game frames showing the hood up, hands raised, running and standing uncovered](sherwood-characters/forest-reveal.png)

*In-game checkpoint. Give the first move order after the opening camera pan. The hood should move before Richard runs and stay down when he stops.*

## 6. Pack and verify

Build the [sprite encoder](../crates/robin_modding_tools/src/bin/encode_mod_sprites.rs) at the repository root. The example assumes the new uncompressed bank is in `work/King Richard.rhs.d/` with `manifest.json` and `frames/`. The destination must be new.

```sh
cargo build -p robin_modding_tools --features cli --bin encode_mod_sprites
mkdir -p work/packed
target/debug/encode_mod_sprites "work/King Richard.rhs.d" "work/packed/King Richard.rhs.d"
```

For a rebuild from the saved Richard frames, check for an exact match with the repository copy. This comparison passed for all 1,200 frames packed from `output/richard/new/King Richard.rhs.d`. A newly generated mesh will normally give different bytes.

```sh
cmp "work/packed/King Richard.rhs.d/sprites.vq.zst" \
    "mods/intro_duel/Data/Characters/King Richard.rhs.d/sprites.vq.zst"
```

Compare the verified frame count with the table. Install the resulting `sprites.vq.zst` under the matching bank in a test copy of [the mod](../mods/intro_duel). Follow the [profile patch](../mods/intro_duel/Data/Configuration/profiles.patch.json) for the binding. Slot numbers assume the normal ten player profiles load first.

| Bank | Profile | Unique frames | Test mission |
| --- | --- | ---: | --- |
| Intro Robin | Player 10 | 1,056 | IntroDuel |
| Intro Commander | Soldier | 704 | IntroDuel |
| King Richard | Player 11 | 1,200 | KingsReturn |
| Hooded Richard | Player 12 | 1,056 | HoodedTraveller |

Build the client, then run each mission separately with the full game data. Replace the data path if needed.

```sh
cargo build -p robin_rs --bin robin
export ROBINHOOD_DATA_DIR="$PWD/datadirs/fullgame_gog"
target/debug/robin --mission KingsReturn
```

Check all 16 facings, planted feet, shadow direction, sword contact, Robin’s bow and both hood behaviours. Compare at native game scale. Report any remaining substitutions. The existing Richard inherits Robin’s portrait and voice, and some uncommon actions such as climbing reuse walking poses.

**Local production files.** If present, `output/intro-duel/` and `output/richard/` contain the working GLBs and scripts. Inspect `faljob.py`, `rotate.py`, `rigz.py`, `motion.py`, `relight.py` and `packhero.py` in the corresponding directory. Richard also uses `reveal.py` and `addhood.py`. These are local working files outside Git. Check their paths and cached jobs before running them. A fresh checkout includes the references and finished sprite banks.
