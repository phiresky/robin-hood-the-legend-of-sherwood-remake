"""Write local, on-demand comparison sheets from two accepted campaign passes."""

import argparse
import base64
import csv
import json
from pathlib import Path

from fidelity import embedded_frames
from roster import source


def build(bank, prior, root, *, changes=False, fallback=None):
    folder = f"Cast {bank}.rhs.d"
    base = (fallback or prior / "base") / folder
    old = prior / "patch" / folder
    new = root / "patch" / folder
    dest = (root / "changes" if changes else root) / "comparisons" / bank.encode().hex()
    if changes:
        with (root / "decisions" / (bank + ".csv")).open() as stream:
            accepted = {
                r["action"] for r in csv.DictReader(stream) if int(r["accepted"])
            }
        if not accepted:
            return
    dest.mkdir(parents=True, exist_ok=True)
    profiles = [
        json.loads((d / "manifest.json").read_bytes())["profiles"][0]
        for d in (source(bank), old, new)
    ]
    groups = {}
    for rows in zip(*(p["rows"] for p in profiles), strict=True):
        key = rows[0]["action_id"]
        for field in ("action", "action_id", "direction"):
            if len({r[field] for r in rows}) != 1:
                raise ValueError(f"{bank}/{key}: mismatched {field} in comparison")
        if not changes or rows[0]["action"] in accepted:
            groups.setdefault(key, []).append(rows)
    for key, entries in groups.items():
        native = embedded_frames(Path("CastViewer/assets"), bank, key)
        png = {}
        views = {}
        for rows in entries:
            d = rows[0]["direction"]
            frames = views[d] = []
            for k, triplet in enumerate(zip(*(r["frames"] for r in rows), strict=True)):
                if len({f["delay"] for f in triplet}) != 1:
                    raise ValueError(f"{bank}/{key}: mismatched timing")
                points = []
                for p, r, f, directory in zip(
                    profiles, rows, triplet, (source(bank), old, new), strict=True
                ):
                    x, y = [f["offset_" + axis] - p["center_" + axis] for axis in "xy"]
                    if directory == source(bank) and d < len(native):
                        u, v, data = native[d][k]
                        if (u, v) != (x, y):
                            raise ValueError(f"{bank}/{key}: mismatched anchor")
                        name = f"ref-{d}-{k}"
                        png[name] = data
                    else:
                        name = f"{len(points)}-{r['path']}/{f['file']}"
                        if name not in png:
                            path = directory / r["path"] / f["file"]
                            if not path.exists():
                                path = base / r["path"] / f["file"]
                            png[name] = base64.b64encode(path.read_bytes()).decode()
                    points.append([x, y, name])
                frames.append([triplet[0]["delay"] + 1, points])
        (dest / f"{key}.js").write_text(
            "receiveFrames("
            + json.dumps([bank, key, views, png], separators=(",", ":"))
            + ")"
        )
    print(bank, len(groups), flush=True)


def index(root, *, changes=False):
    catalog = json.loads(Path("work/roster.json").read_bytes())
    roster = {
        b: [
            b.encode().hex(),
            {
                a: r["id"]
                for a, r in c["actions"].items()
                if not changes
                or (root / "comparisons" / b.encode().hex() / f"{r['id']}.js").is_file()
            },
        ]
        for b, c in catalog.items()
        if (root / "comparisons" / b.encode().hex()).is_dir()
    }
    html = Path(__file__).with_suffix(".html").read_text()
    tracks = (root.parent if changes else root) / "landmarks"
    if tracks.is_dir():
        html = html.replace("/*LANDMARKS*/null", json.dumps("../landmarks/" if changes else "landmarks/"))
    if changes:
        if not roster:
            raise ValueError("No accepted changes to compare")
        html = (
            html.replace('href="inventory.html"', 'href="../inventory.html"')
            .replace('href="../cast/', 'href="../../cast/')
            .replace("Campaign frame comparison", "Updated clips")
            .replace("'Soldier B00'", "'RobinHood'")
            .replace("'ExecutingSword'", "'AimingWithBowUp'")
        )
    (root / "compare.html").write_text(
        html.replace("/*ROSTER*/", json.dumps(roster).replace("<", "\\u003c"))
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("banks", nargs="*")
    parser.add_argument("--prior", type=Path, required=True)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument(
        "--base", type=Path, help="Fallback directory for unchanged sprites"
    )
    parser.add_argument(
        "--changes",
        action="store_true",
        help="Compare only accepted edits in the changes subdirectory",
    )
    args = parser.parse_args()
    for bank in args.banks:
        build(bank, args.prior, args.root, changes=args.changes, fallback=args.base)
    index(args.root / "changes" if args.changes else args.root, changes=args.changes)
