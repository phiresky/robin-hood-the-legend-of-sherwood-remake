# Intro Duel

Launch `IntroDuel` from the custom mission list. From the repository root
with the Leicester demo installed, you can also run

```sh
cargo build -p robin_rs --bin robin
ROBINHOOD_DATA_DIR="$PWD/datadirs/demo_leicester_ecoste" target/debug/robin --mission IntroDuel
```

Robin and the Commander approach each other on Open Battlefield and fight
automatically. Enable **Control Tactical Units** to issue orders to Robin.
This is a combat sandbox. Restart the mission to repeat the fight.

## Using the characters

Use `intro_robin` and `intro_commander` as soldier profile IDs in levels
in this mod. Robin uses the Soldier B04 combat profile and the Commander
uses Officier B04. Robin fights with a sword and has no campaign hero skills.
The mission-scoped banks leave other missions' characters alone.

Each bank contains 704 rendered frames in 16 directions. The meshes were
generated from reconstructed full-body portraits with Tripo H3.5 on fal.
Meshy supplied the skeletons, walk, run, right-handed slash and sword parry.
The idle, recoil and fall are variations posed on these skeletons. The
sprites use the base profiles' movement, sound and combat timing. The game
loads the compressed sprites directly and needs no external services.

The seven cycles cover the duel. Other actions such as climbing reuse nearby
poses. The cape uses joint weights and can follow the legs during a stride.
The terrain is shared with the multi-team demos.
