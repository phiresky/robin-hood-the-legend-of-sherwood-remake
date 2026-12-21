"""Mux the showcase scenes, chapter markers and the supplied game soundtrack."""

import argparse
import json
import subprocess
from pathlib import Path

# All scenes are 25 fps. Keeping exact frame counts catches interrupted captures.
SCENES = [
    ("open", 150, "The campaign cast"),
    ("double", 125, "Two versions of Robin"),
    ("faces", 500, "Portraits and models"),
    ("chapter", 75, "Movement in detail"),
    ("../Cast", 600, "Signature abilities"),
    ("comparison", 225, "Sprite comparisons"),
    ("ui", 150, "The animation viewer"),
    ("ranks", 2540, "Campaign roster"),
    ("knight", 150, "Horse and rider"),
    ("game", 220, "Forest patrol"),
    ("end", 125, "Credits"),
]


def probe(path):
    result = subprocess.check_output(
        [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_streams",
            "-of",
            "json",
            str(path),
        ]
    )
    return json.loads(result)["streams"][0]


def assemble(music, output):
    folder = Path("film")
    manifest = folder / "scenes.txt"
    chapters = folder / "chapters.txt"
    metadata = [";FFMETADATA1", "title=The campaign cast in 3D"]
    files = []
    duration = 0
    for name, frames, title in SCENES:
        path = folder / (name + ".mp4")
        video = probe(path)
        if (
            video["codec_name"],
            video["width"],
            video["height"],
            video["r_frame_rate"],
            int(video["nb_frames"]),
        ) != ("h264", 1920, 1080, "25/1", frames):
            raise ValueError(f"Unexpected format or duration for {path}")
        files.append(f"file '{name}.mp4'")
        metadata.extend(
            [
                "[CHAPTER]",
                "TIMEBASE=1/1000",
                f"START={duration}",
                f"END={duration + frames * 40}",
                f"title={title}",
            ]
        )
        duration += frames * 40
    chapters.write_text("\n".join(metadata) + "\n")
    manifest.write_text("\n".join(files) + "\n")
    seconds = duration / 1000
    temp = output.with_suffix(".partial.mp4")
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(manifest),
            "-i",
            str(music),
            "-f",
            "ffmetadata",
            "-i",
            str(chapters),
            "-map",
            "0:v:0",
            "-map",
            "[score]",
            "-map_metadata",
            "2",
            "-map_chapters",
            "2",
            "-c:v",
            "copy",
            "-filter_complex",
            (
                "[1:a]asplit=2[first][repeat];"
                "[first][repeat]acrossfade=d=4,"
                f"afade=in:d=1,afade=out:st={seconds - 4}:d=4[score]"
            ),
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-t",
            str(seconds),
            "-movflags",
            "+faststart",
            str(temp),
        ],
        check=True,
    )
    if int(probe(temp)["nb_frames"]) * 40 != duration:
        raise ValueError("Unexpected frame count after muxing")
    temp.replace(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "music", type=Path, help="Sherwood.wav from the game music directory"
    )
    parser.add_argument("--output", type=Path, default=Path("Campaign-Showcase.mp4"))
    args = parser.parse_args()
    assemble(args.music, args.output)
