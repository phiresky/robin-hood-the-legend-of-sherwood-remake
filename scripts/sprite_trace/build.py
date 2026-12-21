"""Package an unpacked character bank as an offline, single-file tracing app."""
import argparse
import base64
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent


def package(bank, destination, sample=None):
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
    data = dict(bank=bank.name, keyed=manifest["pixel_format"] == "legacy_color_keys",
                actions=actions, sample=json.loads(sample.read_text()) if sample else None)
    html = (HERE / "index.html").read_text()
    for name in ["geometry", "app"]:
        html = html.replace(f"/*{name}*/", (HERE / f"{name}.js").read_text())
    payload = json.dumps(data, separators=(",", ":")).replace("<", "\\u003c")
    destination.write_text(html.replace("/*bank*/", payload))
    print(f"{destination}: {len(actions)} actions, {sum(len(v[0]['frames']) for v in actions.values())} poses")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bank", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--sample", type=Path)
    args = parser.parse_args()
    package(args.bank, args.output, args.sample)
