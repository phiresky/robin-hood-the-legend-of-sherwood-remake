# Intro Duel

Choose a duel from the custom mission list. The three missions use the same
battlefield and Commander so you can compare the playable characters.

| Mission | Playable character |
| --- | --- |
| IntroDuel | Robin Hood |
| KingsReturn | King Richard |
| HoodedTraveller | Richard in his travelling hood |

Select the hero and issue normal movement and combat orders. Approach the
Commander for a sword fight. Robin also carries a bow. Richard can punch
and throw a purse. Choose the other mission to change his costume.

With the Leicester demo installed, launch from the repository root with

```sh
cargo build -p robin_rs --bin robin
ROBINHOOD_DATA_DIR="$PWD/datadirs/demo_leicester_ecoste" target/debug/robin --mission KingsReturn
```

## Using the characters

The mod copies Robin Hood's playable profile and assigns each copy a separate
sprite bank. The ten standard characters keep their profiles and artwork.
The three levels use slots 10, 11 and 12 respectively. If another installed
mod extends `character_order` first, adjust the levels' numeric spawn profiles
to match the combined order. The Commander uses the `intro_commander` soldier
profile. The new heroes inherit interface and sound data from Robin.

Each playable bank has 1,056 frames across 16 directions. The Commander has
704. The sprites have directional lighting and projected shadows. Tripo H3.5
on fal generated the base meshes from reconstructed full-body references.
Meshy supplied the skeletons and walk, run, slash and parry animations.
The travelling hood is a separate mesh skinned to Richard's rig. The game
loads compressed sprites directly and needs no external services.

The sprites retain the base profiles' movement, sound and combat timing.
Some actions such as climbing reuse nearby poses. The cloaks use joint
weights and can follow the legs during a stride.
