# Intro Duel

Launch `IntroDuel` from the custom mission list. From the repository root
with the Leicester demo installed, you can also run

```sh
cargo build -p robin_rs --bin robin
ROBINHOOD_DATA_DIR="$PWD/datadirs/demo_leicester_ecoste" target/debug/robin --mission IntroDuel
```

Select Robin and issue orders with the normal hero controls. He can
walk, run, crouch, draw his bow and fight the Commander in melee. Restart
the mission to try another approach.

## Using the characters

The mod copies Robin Hood's playable profile to `Intro Robin` and
assigns it a separate sprite bank. The ten standard characters keep their
profiles and artwork. The level spawns the new profile in slot 10. If
another installed mod extends `character_order` first, adjust the level's
numeric spawn profile to match the combined order. The Commander uses
the `intro_commander` soldier profile.

The banks contain 1,056 frames for Robin and 704 for the Commander across
16 directions. Each pose has directional lighting and a shadow projected
from the body and equipment. The game darkens the terrain under that
silhouette. The meshes were generated from reconstructed full-body portraits
with Tripo H3.5 on fal. Meshy supplied the skeletons, walk, run, slash and
parry. Other motions use variations posed on these skeletons. The game
loads the compressed sprites directly and needs no external services.

The sprites retain the base profiles' movement, sound and combat timing.
Some actions such as climbing reuse nearby poses. The cape uses joint
weights and can follow the legs during a stride. The terrain is shared
with the multi-team demos.
