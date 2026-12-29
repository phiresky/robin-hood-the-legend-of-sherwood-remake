"""Limit extreme head and neck turns in the cast's humanoid playback rigs."""

import argparse
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from scipy.spatial.transform import Rotation as R

from cast_export import Model, pack
from merge_poses import write_glb
from repair_cast import append_track
from town_contacts import PLAIN


def ease(x):
    x = np.clip(x, 0, 1)
    return x * x * (3 - 2 * x)


def solve(lower, upper):
    """Adjust two bind-relative rotations in the same anatomical frame."""
    gaze = lower * upper
    rv = gaze.as_rotvec(degrees=True)
    # A head can turn farther sideways than it can tilt towards the shoulder.
    # Compress only the tail, leaving ordinary gazes and the direction intact.
    amount = np.linalg.norm(rv / [64, 83, 48], axis=1)
    scale = np.where(
        amount > 0.89,
        (0.89 + 0.11 * np.tanh((amount - 0.89) / 0.11)) / np.maximum(amount, 0.89),
        1,
    )
    adjusted_rv = rv * scale[:, None]
    # At extreme twists a large roll can point the face into the shoulder.
    # Return the ear towards upright while retaining the side of the turn.
    adjusted_rv[:, 2] *= 1 - 0.8 * ease((amount - 1.24) / 0.76)
    adjusted = R.from_rotvec(adjusted_rv, degrees=True)
    # Large opposing local rotations can hide behind a modest net gaze.
    # Distribute the turn along the neck before the joints fold back.
    strength = np.maximum.reduce(
        [
            ease((amount - 0.85) / 0.38),
            ease((np.degrees(lower.magnitude()) - 53) / 22),
            ease((np.degrees(upper.magnitude()) - 46) / 22),
        ]
    )
    ideal = R.from_rotvec(0.57 * adjusted.as_rotvec())
    neck = lower * R.from_rotvec((lower.inv() * ideal).as_rotvec() * strength[:, None])
    return neck, neck.inv() * adjusted, strength > 0


def fix(model):
    doc = model.doc
    nodes = model.nodes
    by_name = {q.get("name"): i for i, q in enumerate(nodes)}
    if not {"Spine", "neck", "Head"} <= by_name.keys():
        return {}
    spine, neck, head = (by_name[n] for n in ("Spine", "neck", "Head"))
    if neck not in nodes[spine]["children"] or head not in nodes[neck]["children"]:
        raise ValueError("Unexpected neck rig")
    parents = {j: i for i, q in enumerate(nodes) for j in q.get("children", [])}

    def local(i):
        return nodes[i].get("rotation", [0.0, 0.0, 0.0, 1.0])

    def bind(i):
        r = R.from_quat(local(i))
        return bind(parents[i]) * r if i in parents else r

    torso, collar, skull = map(bind, (spine, neck, head))
    data = bytearray(model.data)
    changes = {}
    # The town disguise has an independently animated hood. Preserve those
    # fitted keys, including duplicates at the ends of adjoining actions.
    protected = set()
    close_draw = set()
    jobs = []
    for c in doc["animations"]:
        n = doc["accessors"][c["samplers"][0]["input"]]["count"]
        tracks = {
            ch["target"]["node"]: model.get(c["samplers"][ch["sampler"]]["output"])
            for ch in c["channels"]
            if ch["target"]["path"] == "rotation"
            and ch["target"]["node"] in (neck, head)
        }
        for i in (neck, head):
            tracks.setdefault(i, np.broadcast_to(local(i), (n, 4)))
        lower = torso * R.from_quat(tracks[neck]) * collar.inv()
        upper = collar * R.from_quat(tracks[head]) * skull.inv()
        keys = [
            row.tobytes()
            for row in np.column_stack(
                [lower.as_quat(canonical=True), upper.as_quat(canonical=True)]
            )
            .round(6)
            .astype("f")
            + 0.0
        ]
        if "Town hood" in by_name and ("Anonymous" in c["name"] or "Cape" in c["name"]):
            protected.update(keys)
        if "Town hood" in by_name and c["name"] in PLAIN:
            close_draw.update(keys)
        jobs.append((c, lower, upper, keys, tracks))
    for c, lower, upper, keys, tracks in jobs:
        a, b, mask = solve(lower, upper)
        if close_draw:
            # With the open cape the glove passes very close to the jaw.
            # Keep its fitted neck pivot. Limit only the last few degrees
            # of the head turn to preserve the cheek and string clearance.
            fitted = np.array([key in close_draw for key in keys])
            gaze = lower * upper
            angle = np.degrees(gaze.magnitude())
            mask[fitted] = angle[fitted] > 84
            use = fitted & mask
            if use.any():
                a[use] = lower[use]
                cap = 84 + 5 * np.tanh((angle[use] - 84) / 5)
                b[use] = lower[use].inv() * R.from_rotvec(
                    gaze[use].as_rotvec() * (cap / angle[use])[:, None]
                )
        if protected:
            mask &= np.array([key not in protected for key in keys])
        if not mask.any():
            continue
        changes[c["name"]] = int(mask.sum())
        for i, r in [
            (neck, torso.inv() * a * collar),
            (head, collar.inv() * b * skull),
        ]:
            v = tracks[i].astype("<f4")
            v[mask] = r.as_quat()[mask]
            flip = (v[:-1] * v[1:]).sum(1) < 0
            v[1:][np.cumsum(flip) % 2 == 1] *= -1
            append_track(doc, data, c, (i, "rotation"), v)
    model.data = memoryview(data)
    return changes


def build(src, dst):
    if src.resolve() == dst.resolve() or (dst.exists() and dst.samefile(src)):
        raise ValueError("Keep the motion source intact")
    model = Model(src)
    changes = fix(model)
    dst.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=dst.parent) as tmp:
        path = Path(tmp) / dst.name
        if changes:
            write_glb(path, *pack(model))
        else:
            shutil.copyfile(src, path)
        path.replace(dst)
    return changes


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("dst", type=Path)
    print(build(**vars(parser.parse_args())))
