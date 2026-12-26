"""Build the offline motion review page beside the comparison viewer."""

import argparse
import csv
import json
from pathlib import Path


def build(root):
    with (root / "temporal.csv").open() as stream:
        clips = {(r["bank"], r["action"]): r for r in csv.DictReader(stream)}
    with (root / "inventory.csv").open() as stream:
        inventory = {(r["bank"], r["action"]): r for r in csv.DictReader(stream)}
    if clips.keys() != inventory.keys():
        raise ValueError("Motion and inventory clips differ")
    peaks = {}
    seen = set()
    with (root / "weapons.csv").open() as stream:
        for r in csv.DictReader(stream):
            key = r["bank"], r["action"]
            frame = int(r["frame"])
            if not 0 <= frame < int(clips[key]["poses"]):
                raise ValueError(f"{key} invalid pose {frame}")
            seen.add((*key, frame))
            for metric, direction in (
                ("worst_gap_px", "direction"),
                ("worst_angle_deg", "angle_direction"),
                ("grip_gap_px", None),
            ):
                if not r[metric] or (
                    not direction and r["attachment"] not in ("hand", "check_gap")
                ):
                    continue
                value = float(r[metric])
                saved = peaks.setdefault(key, {})
                if metric not in saved or value > saved[metric][0]:
                    saved[metric] = [
                        value,
                        r["weapon"],
                        frame,
                        int(r[direction]) if direction else 4,
                    ]
    if len(seen) != sum(int(c["poses"]) for c in clips.values()):
        raise ValueError("Missing weapon audit poses")
    data = []
    for key, c in clips.items():
        i = inventory[key]
        row = peaks.get(key, {})
        row["overlap"] = [
            round(float(i["final_fit"]) * 100, 2),
            "Silhouette",
            int(i["frame"]),
            int(i["direction"]),
        ]
        for metric, label, frame in (
            ("max_deg", "joint", c["frame"]),
            ("drift_px", "foot", c.get("drift_frame")),
            ("loop_relative_px", "loop_relative_marker", int(c["poses"]) - 1),
            ("entry_relative_px", "entry_relative_marker", 0),
            ("exit_relative_px", "exit_relative_marker", int(c["poses"]) - 1),
        ):
            if c.get(metric):
                row[metric] = [float(c[metric]), c[label], int(frame), 4]
        previous = c["previous"]
        last = int(clips[key[0], previous]["poses"]) - 1 if previous else None
        data.append([*key, row, previous, c["following"], last])
    html = Path(__file__).with_suffix(".html").read_text()
    payload = json.dumps(data, separators=(",", ":")).replace("<", "\\u003c")
    (root / "motion.html").write_text(html.replace("/*DATA*/", payload))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    build(parser.parse_args().root)
