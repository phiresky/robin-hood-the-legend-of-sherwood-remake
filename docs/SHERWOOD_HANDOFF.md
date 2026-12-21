# Sherwood · From film to playable characters

Start with the Rust port, full game data and the supplied intro and outro. For a head start, use `intro_duel.zip` for the mod, `King-Richard-assets.zip` for rigged models and `Sherwood-intro-v2.zip` for the Blender project and scripts. Only new model and rig generation needs a paid fal.ai account.

## 1 · Build the cast

1. Extract clear front, profile and action frames with FFmpeg. Use the intro for Robin and the fighting Commander, and the outro for Richard. Check the costume and silhouette with the team before generating a clean, full-body reference with visible hands and feet.
2. On fal.ai, send each reference to **Tripo H3.5** for a textured GLB. Use **Meshy** to rig the characters and generate walk, run, slash and parry clips. Import into Blender 4.5. Attach weapons to the hand bones, skin the hood to the rig and check foot contact, cloak clipping and loop seams.

## 2 · Make a playable mod

1. Render transparent sprites from **16 evenly spaced directions** with a fixed orthographic camera, directional light and projected ground shadows. Keep the feet anchored when cropping. Start with four idle frames and eight each for walk, run and attack.
2. Copy the action timing and directions from the unpacked `RobinHood` sprite manifest for a player or `Officier B04` for the Commander. Map each frame to its PNG and save the crop offsets in `manifest.json`. Pack the bank with `encode_mod_sprites SOURCE DESTINATION` from the port’s modding tools.
3. Follow `mods/intro_duel/Data/Configuration/profiles.patch.json` to give each character a separate profile and sprite bank. In `KingsReturn.level.json`, follow the mission data link to the first spawn. It uses Richard’s slot 11 in the forest ambush `Emb01_FoA_EC`. Refresh the SHA-256 pins if you edit the linked files.
4. Assign hooded poses to the bored idle, animate the hood moving back over five transition frames and use uncovered poses for movement and combat. Zip the mod with `details.json` and `Data/` at the archive root.

## 3 · Test the result

Use the checked-in mod or extract the mod ZIP into `mods/intro_duel/`. Run from the repository root with the full game installed at the path below.

```sh
cargo build -p robin_rs --bin robin
ROBINHOOD_DATA_DIR="$PWD/datadirs/fullgame_gog" target/debug/robin --mission KingsReturn
```

Dismiss the briefing, wait for the camera pan, then move Richard. Check that he lowers his hood and stays uncovered when he stops. Launch `IntroDuel` to test Robin against the Commander. Richard still uses Robin’s portrait and voice.

## 4 · Recreate and compare the intro

Unpack the Blender ZIP and open `Aligned.blend`. Follow the 85 ranges in `shot-list.csv`. Source frame 0 maps to Blender frame 1. Stage the actors, house and cameras at 25 fps. Follow the included README to render a draft, run `register.py` and `aligned.py`, then render again and run `compare.py`. Open `review.html` beside the videos to inspect all 4,292 frames. Check faces and contact points by eye. Camera alignment alone leaves visible differences.

**20 MiB export** · For this 171.68-second comparison, use FFmpeg with two-pass libx265 at 850 kb/s, stereo AAC at 112 kb/s, tag `hvc1` and preserve chapters. If oversized, lower the video bitrate and retry. Fill the remaining space with an MP4 `free` box including its 8-byte header. Verify 20,971,520 bytes and decode the entire file.
