"""Treat extreme flexion and leg reversals after kneel_contact and before trunk_posture."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from scipy.spatial.transform import Rotation as R

from carryfit import subset
from cast_export import export, game_keys
from guard_restore_playback import insert, midpoint, write_tracks
from leg_posture import ease, orientation, unit
from repair_cast import save
from stock_playback import world_matrices

CLIMB = "TransitionClimbingWallUpWaitingCrouchedCrenel"
EXECUTE = "ExecutingSword"


def local_bridge(curves, times, start, end):
    # During the staff pivot the pelvis itself turns through almost half a
    # revolution. A second spin at the hip makes the boots cross.
    if end <= start + 1:
        return
    fraction = (times[start + 1 : end] - times[start]) / (times[end] - times[start])
    for part in (
        "LeftUpLeg",
        "LeftLeg",
        "LeftFoot",
        "RightUpLeg",
        "RightLeg",
        "RightFoot",
    ):
        key = part, "rotation"
        q = curves[key].copy()
        a, b = R.from_quat(q[[start, end]])
        q[start + 1 : end] = (
            a * R.from_rotvec((a.inv() * b).as_rotvec() * fraction[:, None])
        ).as_quat()
        curves[key] = q


def clear_wall(actor, tracks, ids):
    # The foot is airborne and the knee nearly straight. Choose the swivel
    # closest to both adjoining poses about the hip-to-ankle line.
    i = ids[4]
    world = world_matrices(actor, tracks)[i]
    p, h, f = [actor.names[n] for n in ("Hips", "LeftUpLeg", "LeftFoot")]
    axis = unit(world[h, :3, 3] - world[f, :3, 3])
    q = tracks["LeftUpLeg", "rotation"].copy()
    swivel = R.from_rotvec(np.linspace(-np.pi, np.pi, 361)[:, None] * axis)
    parent = R.from_matrix(orientation(world[p]))
    trial = parent.inv() * swivel * parent * R.from_quat(q[i])
    prev, nxt = R.from_quat(q[ids[[3, 5]]])
    rest = R.from_quat(actor.nodes[h].rotation)
    cost = (
        (prev.inv() * trial).magnitude() ** 2
        + (nxt.inv() * trial).magnitude() ** 2
        + 0.65 * (rest.inv() * trial).magnitude() ** 2
    )
    q[i] = trial[cost.argmin()].as_quat()
    tracks["LeftUpLeg", "rotation"] = q


def flexion_correction(legs):
    # Preserve the flexion branch as a knee passes the vertical. A principal
    # rotation vector would change sign at 180 degrees in deep folded poses.
    offsets = []
    for q in legs:
        x, _, _, w = q.as_quat().T
        angle = np.mod(np.degrees(2 * np.arctan2(-x, w)), 360)
        high = ease((angle - 125) / 35) * ease((260 - angle) / 45)
        folded = ease((np.degrees(q.magnitude()) - 138) / 26)
        sagittal = ease((np.abs(x) - 0.46) / 0.28)
        limit = 32 + 14 * ease((angle - 164) / 34)
        offsets.append(high * folded * sagittal * limit)
    return np.maximum(*offsets)


def shifted(src, amount, bind, children):
    turn = (
        bind.inv()
        * R.from_rotvec(
            np.column_stack([-np.radians(amount), np.zeros((len(amount), 2))])
        )
        * bind
    )
    out = {
        ("Hips", "rotation"): (R.from_quat(src["Hips", "rotation"]) * turn).as_quat()
    }
    inv = turn.inv()
    for part in children:
        out[part, "rotation"] = (inv * R.from_quat(src[part, "rotation"])).as_quat()
        out[part, "translation"] = inv.apply(src[part, "translation"])
    for k, v in out.items():
        v[amount == 0] = src[k][amount == 0]
    return out


def refine(src, times, inter, amount, bind, children):
    fitted = shifted(src, amount, bind, children)
    for _ in range(8):
        middle = {k: midpoint(src[k], k[1] == "rotation", "LINEAR") for k in fitted}
        weight = (amount[1:] + amount[:-1]) / 2
        expected = shifted(middle, weight, bind, children)
        needs = np.zeros(len(weight), bool)
        for k, v in fitted.items():
            interp = midpoint(v, k[1] == "rotation", "LINEAR")
            if k[1] == "translation":
                needs |= np.linalg.norm(interp - expected[k], axis=1) > 0.022
            else:
                needs |= (
                    R.from_quat(interp).inv() * R.from_quat(expected[k])
                ).magnitude() > 0.0004
        if not needs.any():
            break
        times = insert(times, (times[1:] + times[:-1]) / 2, needs)
        amount = insert(amount, weight, needs)
        src = {
            k: insert(v, midpoint(v, k[1] == "rotation", inter.get(k, "LINEAR")), needs)
            for k, v in src.items()
        }
        fitted = {k: insert(v, expected[k], needs) for k, v in fitted.items()}
    for k, v in fitted.items():
        fit = v.astype("<f4")
        if k[1] == "rotation":
            flip = (fit[:-1] * fit[1:]).sum(1) < 0
            fit[1:][np.cumsum(flip) % 2 == 1] *= -1
        src[k] = fit
    return times, src


def update(a, doc, data, c, bank, bind, children):
    refs = {
        (a.nodes[ch["target"]["node"]].name, ch["target"]["path"]): c["samplers"][
            ch["sampler"]
        ]
        for ch in c["channels"]
    }
    times = a.get(c["samplers"][0]["input"]).ravel()
    ids = game_keys(c["extras"], times)
    original = {k: a.get(s["output"]) for k, s in refs.items()}
    inter = {k: s.get("interpolation", "LINEAR") for k, s in refs.items()}
    tracks = dict(original)
    if bank == "RobinTown" and c["name"] == CLIMB:
        clear_wall(a, tracks, ids)
    elif bank == "LittleJohn" and c["name"] == EXECUTE:
        local_bridge(tracks, times, ids[4], ids[5])
    pelvis = bind["Hips"]
    legs = [
        pelvis * R.from_quat(tracks[n, "rotation"]) * bind[n].inv()
        for n in ("LeftUpLeg", "RightUpLeg")
    ]
    amount = flexion_correction(legs)
    dense = times
    if amount.any():
        for name in children:
            node = a.nodes[a.names[name]]
            for kind, default in [
                ("rotation", [0, 0, 0, 1]),
                ("translation", [0, 0, 0]),
            ]:
                key = name, kind
                if key not in tracks:
                    value = getattr(node, kind) or default
                    tracks[key] = np.broadcast_to(
                        np.array(value, dtype="f"), (len(times), len(value))
                    )
                    original[key] = tracks[key]
        dense, tracks = refine(tracks, times, inter, amount, pelvis, children)
    if not any(original[k] is not v for k, v in tracks.items()):
        return None
    game_keys(c["extras"], dense)
    extra = write_tracks(a, doc, data, c, times, original, dense, tracks)
    return float(amount.max()), extra


def build(src, dst):
    if src.resolve() == dst.resolve() or (dst.exists() and dst.samefile(src)):
        raise ValueError("Keep separate output")
    a, doc = subset(src, ())
    rest = a.transforms()
    bind = {
        n: R.from_matrix(orientation(rest[a.names[n]]))
        for n in ["Hips", "LeftUpLeg", "RightUpLeg"]
    }
    children = [a.nodes[i].name for i in a.nodes[a.names["Hips"]].children]
    data = bytearray(a.data)
    changes = {}
    for c in doc["animations"]:
        result = update(a, doc, data, c, src.stem, bind, children)
        if result is not None:
            changes[c["name"]] = result
    dst.parent.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(dir=dst.parent) as tmp:
        path = Path(tmp) / dst.name
        save(path, doc, data)
        export(path, dst)
    return changes


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("dst", type=Path)
    print(build(**vars(parser.parse_args())))
