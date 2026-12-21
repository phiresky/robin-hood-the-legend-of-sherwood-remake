"""Generate an offline, synchronized comparison of selected pose repairs."""

import argparse
import base64
import json
from pathlib import Path

from fidelity import embedded_frames
from lift import lift_png

EXAMPLES = [
    ("Sherif", "WaitingUprightBoredRandom", "Sheriff · idle"),
    ("ManCivilianRich", "WalkingUpright", "Wealthy man · walk"),
    ("WomanCivilianRich", "Pointing", "Wealthy woman · point"),
    ("WomanCivilianRich", "WalkingUpright", "Wealthy woman · walk"),
    ("Archer03", "StandingUpBow", "Archer · stand with bow"),
    ("Guard A03", "StandingUpSword", "Guard · recover"),
    ("Soldier B00", "Special", "Soldier · guard stance"),
    ("LadyMarian", "StandingUp", "Marian · stand up"),
    ("MerryManB", "ExecutingSword", "Merry man · fork attack"),
    (
        "WillScarlet",
        "TransitionWaitingCrouchedClimbingWallDownCrenel",
        "Will · wall descent",
    ),
    ("Guard A03", "TakingNet", "Guard · net"),
    ("Soldier B00", "LeaningOut", "Soldier · lean out"),
    ("Guard A03", "TransitionWaitingUprightSitting", "Guard · sit down"),
    ("LadyMarian", "BeingTied", "Marian · tied"),
]


def rows(folder, action):
    profile = json.loads((folder / "manifest.json").read_bytes())["profiles"][0]
    return sorted(
        [row for row in profile["rows"] if row["action"] == action],
        key=lambda row: row["direction"],
    ), profile


def build(args):
    examples = []
    for bank, action, label in EXAMPLES:
        folder = f"Cast {bank}.rhs.d"
        old = args.base / folder
        baseline, p = rows(old, action)
        target = next(
            root / folder
            for root in args.patches
            if (root / folder / "manifest.json").is_file()
        )
        updated, q = rows(target, action)
        source = embedded_frames(args.viewer / "assets", bank, baseline[0]["action_id"])
        views = []
        for d, (prev, new) in enumerate(zip(baseline, updated, strict=True)):
            timeline = []
            for image, left, right in zip(
                source[d], prev["frames"], new["frames"], strict=True
            ):
                x, y, png = image
                cells = [[x, y, png]]
                for frame, path, profile in [(left, old, p), (right, target, q)]:
                    raw = (path / "frames" / frame["file"]).read_bytes()
                    if path == target:
                        raw = lift_png(raw)
                    cells.append(
                        [
                            frame["offset_x"] - profile["center_x"],
                            frame["offset_y"] - profile["center_y"],
                            base64.b64encode(raw).decode(),
                        ]
                    )
                timeline.append([left["delay"] + 1, cells])
            views.append(timeline)
        examples.append([label, action, views])
    html = Path(__file__).with_suffix(".html").read_text()
    args.output.write_text(
        html.replace('"__REVIEW_DATA__"', json.dumps(examples, separators=(",", ":")))
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--viewer", type=Path, default=Path("CastViewer"))
    parser.add_argument("--base", type=Path, default=Path("fitted"))
    parser.add_argument("--patches", type=Path, nargs="+", required=True)
    parser.add_argument("--output", type=Path, default=Path("Pose-Review.html"))
    build(parser.parse_args())
