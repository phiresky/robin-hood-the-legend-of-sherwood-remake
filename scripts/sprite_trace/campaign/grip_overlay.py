"""Write model landmarks for projection onto the campaign comparison sprites."""

import argparse
import json
from pathlib import Path

import numpy as np
from weapon_audit import WEAPONS, geometry, scale

from scripts.third_person.actors import Model, animation


def landmarks(path):
    model = Model(path)
    actions = {
        c["name"]: {"id": c["extras"]["actionId"], "poses": len(c["extras"]["frames"])}
        for c in model.doc["animations"]
    }
    spans, _, world = animation(model, actions)
    px = scale(model, path.stem)
    names = {node["name"]: j for j, node in enumerate(model.nodes)}
    props = {
        j: geometry(model, j)
        for j in model.props
        if model.nodes[j]["name"] in WEAPONS
        or "arrow" in model.nodes[j]["name"].lower()
    }
    xyz = world[:, :, :3, 3] * px
    tips = []
    for side in ("Right", "Left"):
        if side + "Hand" in names and side + "ForeArm" in names:
            hand = xyz[:, names[side + "Hand"]]
            delta = hand - xyz[:, names[side + "ForeArm"]]
            tips.append(
                hand
                + 1.8
                * delta
                / np.maximum(np.linalg.norm(delta, axis=1, keepdims=True), 1e-6)
            )
    feet = [
        xyz[:, j] for name, j in names.items() if name.endswith(("ToeBase", "Hoof"))
    ]
    result = {}
    for key, span in spans.items():
        track = []
        for k in range(span.start, span.stop):
            weapons = {}
            for j, local in props.items():
                matrix = world[k, j]
                if np.any(matrix[:3, :3]):
                    weapons[model.nodes[j]["name"]] = (
                        ((local @ matrix[:3, :3].T + matrix[:3, 3]) * px)
                        .round(3)
                        .tolist()
                    )
            track.append(
                [
                    [p[k].round(3).tolist() for p in tips],
                    [p[k].round(3).tolist() for p in feet],
                    weapons,
                ]
            )
        result[int(key)] = track
    return result


def write(root, bank):
    folder = root / "landmarks"
    folder.mkdir(exist_ok=True, parents=True)
    data = landmarks(root / "models" / (bank + ".glb"))
    text = json.dumps([bank, data], allow_nan=False, separators=(",", ":"))
    (folder / (bank.encode().hex() + ".js")).write_text(f"receiveLandmarks({text})")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    args = parser.parse_args()
    for path in sorted((args.root / "models").glob("*.glb")):
        write(args.root, path.stem)
