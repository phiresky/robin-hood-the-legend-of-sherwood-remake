"""Package an unpacked character bank as an offline, single-file tracing app."""
import argparse
import base64
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent


def load_bank(bank):
    manifest = json.loads((bank / "manifest.json").read_text())
    profile, = manifest["profiles"]
    actions = {}
    for row in profile["rows"]:
        action = row["action"]
        direction = row["direction"]
        views = actions.setdefault(action, [None] * 16)
        if views[direction] is not None:
            raise ValueError(f"duplicate {action} direction {direction}")
        folder = bank / row.get("path", f"{action}/dir_{direction:02}")
        frames = []
        for f in row["frames"]:
            png = (folder / f["file"]).read_bytes()
            if not png.startswith(b"\x89PNG\r\n\x1a\n"):
                raise ValueError(f"expected PNG in {folder}")
            frames.append([f["offset_x"] - profile["center_x"],
                           f["offset_y"] - profile["center_y"], f["delay"],
                           f["distance"], f["sound_id"], base64.b64encode(png).decode()])
        views[direction] = {"done": row["action_done"], "frames": frames}
    for action, views in actions.items():
        if not all(views) or len({len(v["frames"]) for v in views}) != 1:
            raise ValueError(f"{action} needs 16 aligned directions")
    return actions, manifest["pixel_format"] == "legacy_color_keys"


def compare(original, replacement, destination):
    reference, keyed = load_bank(original)
    candidate, other_keyed = load_bank(replacement)
    if not keyed or not other_keyed or reference.keys() != candidate.keys():
        raise ValueError("Comparison requires matching actions and legacy color keys")
    rows = []
    for name, views in reference.items():
        pairs = []
        for left, right in zip(views, candidate[name], strict=True):
            if left["done"] != right["done"]:
                raise ValueError(f"{name} has different action events")
            frames = []
            for a, b in zip(left["frames"], right["frames"], strict=True):
                if a[2:5] != b[2:5]:
                    raise ValueError(f"{name} has different timing, travel or sound")
                frames.append([a[2], [a[0], a[1], a[5]], [b[0], b[1], b[5]]])
            pairs.append(frames)
        rows.append([name, pairs])
    html = (HERE / "comparison.html").read_text()
    html = html.replace("/*groups*/", (HERE / "groups.js").read_text())
    payload = json.dumps(rows, separators=(",", ":")).replace("<", "\\u003c")
    destination.write_text(html.replace("/*rows*/", payload))
    print(f"{destination}: {len(rows)} matched actions")


def package(bank, destination, sample=None):
    actions, keyed = load_bank(bank)
    data = dict(bank=bank.name, keyed=keyed,
                actions=actions, sample=json.loads(sample.read_text()) if sample else None)
    html = (HERE / "index.html").read_text()
    for name in ["geometry", "groups", "app"]:
        html = html.replace(f"/*{name}*/", (HERE / f"{name}.js").read_text())
    payload = json.dumps(data, separators=(",", ":")).replace("<", "\\u003c")
    destination.write_text(html.replace("/*bank*/", payload))
    print(f"{destination}: {len(actions)} actions, {sum(len(v[0]['frames']) for v in actions.values())} poses")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bank", type=Path)
    parser.add_argument("output", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--sample", type=Path)
    mode.add_argument("--compare", type=Path, metavar="REPLACEMENT_BANK")
    args = parser.parse_args()
    if args.compare:
        compare(args.bank, args.compare, args.output)
    else:
        package(args.bank, args.output, args.sample)
