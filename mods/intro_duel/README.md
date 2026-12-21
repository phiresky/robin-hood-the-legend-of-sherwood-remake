# Intro Duel and The King's Return

Choose **KingsReturn** in Custom Missions to play Richard in the forest.
This mission uses the full game. From the repository root, launch it with

```sh
ROBINHOOD_DATA_DIR="$PWD/datadirs/fullgame_gog" target/debug/robin --mission KingsReturn
```

Dismiss the briefing and wait for the opening camera pan to finish.
Then select Richard and give him a move order.
Richard starts hidden in the mission’s Spy posture (WaitingCape, 134).
The first move plays TransitionWaitingCapeWaitingUpright (135).
He stays uncovered during ordinary movement, combat and idle animations.
Robin accompanies him in a standard launch.

| Mission | Playable character | Setting |
| --- | --- | --- |
| KingsReturn | King Richard | Forest convoy ambush on Croisement01 |
| IntroDuel | Robin Hood | Duel with the Commander on Open Battlefield |
| HoodedTraveller | Richard with his hood up throughout | Duel with the Commander on Open Battlefield |

Both duels also work with the Leicester demo. The demo lacks characters
and scenery required by the forest ambush.

## Mod files

The forest mission adapts Emb01_FoA_EC, retaining its wagon, patrols,
script, terrain, sight lines and navigation. The mission descriptor pins
its level, mission and script files by SHA-256. Update the corresponding
digest when editing any of those files.

The mod copies Robin's profile for the three playable variants and assigns
each a separate sprite bank. The ten standard characters retain their
profiles and artwork. The new slots are 10 for Intro Robin, 11 for King
Richard and 12 for Hooded Richard. Mods that insert earlier slots require
adjusting the duel spawn profiles and the forest mission's first spawn
override. The Commander uses the intro_commander soldier profile.

Robin can use his bow. Richard can punch and throw a purse. Both versions
of Richard inherit Robin's interface portrait and sounds. The banks contain
1,152 frames for Richard, 1,056 for the permanently hooded traveller,
8,145 for Intro Robin and 704 for the Commander. All cover 16 directions with
directional lighting and projected shadows.

Tripo H3.5 on fal generated the base meshes from full-body references.
Meshy supplied the skeletons and initial walk, run, slash and parry clips.
Intro Robin’s upright walk uses a new 22-pose loop traced across the
directional sprites and fitted to the 3D rig. The bank shares identical images across 13,472 entries in 142 actions. The other body
poses were estimated from enlarged sprite views and fitted to the same rig.
The staff tracks both hands during combat, including actions named Sword.
WaitingHidden retains the leaf pile. Timing, movement and sound cues follow
the player profile. Hand contact and equipment changes are approximate.
The staff disappears when dropped during the combat death animation.
The hood is a separate mesh skinned to Richard's rig. His reveal uses
the standard five-frame transition. Some actions such as climbing reuse
nearby poses. The cloaks can follow the legs during a stride. The game
loads compressed sprites directly and needs no external services.
