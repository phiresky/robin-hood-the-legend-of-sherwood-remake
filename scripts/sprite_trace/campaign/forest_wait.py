"""Calibrated forest idle, plus two flexible mounts for Robin's quiver.

The cloth ends of the studs follow the diagonal strap. The other ends follow
the case, so moving the case clear of the stowed staff leaves both ties attached.
Units for translations are native to each node (metres for the staff at the
scene root, centimetres for the skeleton and the mount under Spine).
"""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from batches import height, reference_height
from carryfit import subset
from cast_export import export, game_keys
from forest_body import patch
from forest_sling import quiver
from leg_posture import leg_tracks, solve
from mesh_contacts import intersects
from repair_cast import append_track, save, validate
from skin import skin_frames
from sling_clearance import prop
from stock_playback import sample_tracks, world_matrices

IDLE = "WaitingUpright"
# The reverse halves are exact repeats in every direction, including the shadow.
ORDER = (0, 1, 2, 3, 2, 1, 0, 4, 5, 6, 5, 4, 0)
# Stud vertex range, vertex on the strap, slide along the case in sprite pixels.
STUDS = ((832, 7512, -0.57), (798, 25920, 1.30))


def curves():
    """Expand seven fitted poses and the explicit return to the first pose."""
    data = json.loads(Path(__file__).with_suffix(".json").read_text())
    out = {}
    for channel, details in data.items():
        name, path = channel.rsplit(" ", 1)
        if len(details) != 7:
            raise ValueError(f"{channel}: incomplete idle")
        out[name, path] = validate(np.array(details)[list(ORDER)], path, 12, True)
    return out


def attach(v, j, w, src, px):
    """Align the cap center and give the whole cap the nearby strap's weights."""
    for start, vertex, slide in STUDS:
        cap = np.arange(start, start + 34)
        tip = cap[(v[cap, 2] - v[start, 2]) > 0.028]
        base = np.setdiff1d(cap, tip)
        if len(tip) != 17 or start + 3 not in tip:
            raise ValueError("Unexpected quiver stud layout")
        center = v[tip].mean(0)
        if np.linalg.norm(src.v[vertex] - center) * px > 10.0:
            raise ValueError("Strap attachment is outside the mounting area")
        v[base] += np.array([0.518, -0.856, 0.0]) * slide / px
        v[tip] = src.v[vertex] + (v[tip] - center) * 0.89
        j[tip] = src.j[vertex]
        w[tip] = src.w[vertex]


def pin_mounts(actor, doc, px):
    """Change just the two existing attachments, leaving the body unchanged."""
    (prim,) = [
        p
        for p in doc["meshes"][0]["primitives"]
        if doc["materials"][p["material"]]["name"] == "Quiver and arrows"
    ]
    keys = [prim["attributes"][k] for k in ("POSITION", "JOINTS_0", "WEIGHTS_0")]
    data = [actor.get(i).copy() for i in keys]
    if len(data[0]) != 900:
        raise ValueError("Expected forest quiver with two studs")
    attach(*data, actor, px)
    binary = bytearray(actor.data)
    for i, arr in zip(keys, data, strict=True):
        patch(actor, doc, binary, i, arr)
    actor.data = bytes(binary)
    return binary


def pose(actor, clip, px):
    times = actor.get(clip["samplers"][0]["input"])
    if (
        clip["name"] != IDLE
        or not clip["extras"]["loop"]
        or len(times) != 13
        or not np.array_equal(game_keys(clip["extras"], times), np.arange(13))
    ):
        raise ValueError("Expected the twelve-frame forest idle")
    tracks = leg_tracks(actor, clip)
    tracks.update(curves())
    solve(actor, tracks, px)
    return tracks


def fixed_quiver(q, faces, skin):
    """Return rigid faces and the worst strap attachment gap in sprite pixels."""
    if len(q) != 900:
        raise ValueError("Expected forest quiver with two studs")
    fixed = faces[np.all((faces < 798) | (faces >= 866), axis=1)]
    gap = max(np.linalg.norm(skin[vertex] - q[start + 3]) for start, vertex, _ in STUDS)
    return fixed, float(gap)


def check(actor, m, px, skin=None):
    """Allow strap contacts only on the two flexible studs."""
    if skin is None:
        skin = actor.skin(m) * px
    q, faces = quiver(actor, m, px)
    fixed, gap = fixed_quiver(q, faces, skin)
    axis = np.linalg.svd(q - q.mean(0), full_matrices=False)[2].T
    staff = prop(actor, m, "Staff", px)
    shaft = m[actor.names["Staff"], :3, :3]
    hits = []
    if intersects(*staff, shaft, skin, actor.faces):
        hits.append("staff/body")
    if intersects(q, fixed, axis, skin, actor.faces):
        hits.append("quiver/body")
    # A thin box around the staff rejects nearly all quiver faces at once.
    if intersects(*staff, shaft, q, faces):
        hits.append("quiver/staff")
    return gap, hits


def verify(path, samples=12):
    a, _ = subset(path, (IDLE,))
    (clip,) = [c for c in a.a.animations if c.name == IDLE]
    px = height("RobinHood") / reference_height(a.a.asset.extras, np.ptp(a.v[:, 1]))
    from repair_cast import tracks_for

    t = sample_tracks(a, clip, tracks_for(a, clip), samples)
    w = world_matrices(a, t)
    gaps = []
    for i, skin in enumerate(skin_frames(a, w, px)):
        gap, hits = check(a, w[i], px, skin)
        if hits or gap > 0.0001:
            raise ValueError((i, gap, hits))
        gaps.append(gap)
    return {"samples": len(w), "max_gap": max(gaps)}


def preview(src, dst):
    """Build an isolated idle clip. Other actions need separate case motion."""
    if src.resolve() == dst.resolve() or (dst.exists() and dst.samefile(src)):
        raise ValueError("Keep the full motion bank intact")
    a, d = subset(src, ())
    px = height("RobinHood") / reference_height(a.a.asset.extras, np.ptp(a.v[:, 1]))
    (clip,) = [c for c in d["animations"] if c["name"] == IDLE]
    d["animations"] = [clip]
    d["asset"]["extras"].pop("playbackSubdivisions", None)
    tr = pose(a, clip, px)
    binary = pin_mounts(a, d, px)
    for (node, path), v in tr.items():
        append_track(
            d, binary, clip, (a.names[node], path), validate(v, path, 12, True)
        )
    dst.parent.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(dir=dst.parent) as tmp:
        staged = Path(tmp) / dst.name
        save(staged, d, binary)
        export(staged, dst)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("dst", type=Path)
    args = parser.parse_args()
    preview(args.src, args.dst)
    print(verify(args.dst))
