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
