"""Reconstruct grounded get-ups using the source timing and sixteen-view alignment.

Run from the campaign staging directory with an optional list of bank names.
With no names, resume from completed per-bank JSON scores. Use a fresh
staging directory after changing inputs or pass the affected names.
Only improved actions are published to rise/banks/ as partial manifests and
row patches. Matching GLBs in rise/models/ include all original actions.
"""

import argparse
import copy
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from carryfit import iou, native, rendered, save, solve, subset
from common import J, Rot, aim, idle, mix, rotate, unit
from fall import _arms, _legs, _torso
from fastbake import Fast, height, renderer
from PIL import Image
from retarget import Equipment, Export, actors, arsenal, fix, motion, rig_path, template
from roster import source

# Ground, prop on elbow, sit, draw knee in, tuck under, kneel, push, settle.
# Tuples use the pose conventions of fall.py. During the push the right knee
# stays behind the hips while the left foot moves under the center of mass.
STAGES = [
    ((-89, -89, -89), (-99, -80, -64), (-117, -65, -55), (-82, -87), (-95, -107)),
    ((-64, -49, -29), (-92, -73, -58), (-124, -42, -23), (3, -14), (-83, -112)),
    ((-41, -19, 1), (-92, -63, -52), (-138, -33, -10), (26, 16), (-61, -114)),
    ((-18, 12, 25), (-87, -35, -16), (-133, -5, 0), (31, 18), (-50, -93)),
    ((15, 37, 35), (-67, 64, 32), (-112, 3, 0), (9, -19), (-25, -68)),
    ((21, 44, 26), (0, 84, 54), (-89, 1, 1), (4, -12), (-10, -58)),
    ((18, 37, 21), (4, 67, 48), (-60, 9, 1), (-6, -18), (-9, -54)),
    ((13, 23, 9), (3, 39, 24), (-38, 10, 1), (6, -14), (-4, -53)),
    ((2, 7, 5), (0, 14, 4), (-12, 3, 0), (9, -15), (6, -18)),
]
DEFAULT = {
    6: [1, 3, 5, 6, 7.5, 8],
    7: [0, 1.8, 3, 4.2, 5.6, 7, 8],
    8: [0, 1.1, 2.4, 3.2, 4.6, 6.1, 7.4, 8],
    9: [0, 1.2, 2.4, 4, 5, 6, 7, 7.8, 8],
    10: [0, 1.1, 2.4, 3.3, 4.7, 6, 7.7, 8, 8, 8],
    11: [0, 1.2, 2.5, 4, 5, 6, 7, 7.8, 8, 8, 8],
    12: [0, 1.1, 2.4, 3.3, 4.7, 6, 7.7, 8, 8, 8, 8, 8],
}


def phase(who, k, n):
    if n == 1:
        return 8
    if who == "WillScarlet":
        return [0, 0.9, 2, 2.8, 4.1, 5.3, 8 if n == 7 else 7, 7.6, 8][k]
    if who.startswith("Soldier B"):
        return [0, 0.9, 1.8, 2.9, 4.5, 5.5, 6.4, 7, 7.5, 8, 8, 8][k]
    if who.startswith("Crossbowman"):
        return [0, 1.7, 2.9, 4.2, 5.8, 7.1, 7.9, 8, 8][k]
    if who.startswith("Archer") or who in ("LittleJohn", "MerryManC", "Scatlock"):
        return [0, 1.5, 2.4, 3.9, 5, 5.8, 7, 8, 8, 8, 8][k]
    if who in ("LadyMarian", "MarianneWedding"):
        return [0, 1, 2.5, 3.4, 5, 6, 7.5, 8, 8, 8][k]
    if who in ("Allan", "Longchamp", "Friar Tuck", "Priest"):
        return [0, 1.7, 2.9, 4.1, 5.7, 7.3, 8, 8][k]
    return DEFAULT[n][k]


def position(who, name, i):
    R, r = idle()
    torso, right, left, arm, other = STAGES[i]
    fighting = name != "StandingUp"
    spread = 0.28 if who in ("Friar Tuck", "LittleJohn", "MerryManC") else 0.17
    if fighting and i >= 7:
        torso = (7, 15, 4)
        right = (4, 27, 9)
        left = (-31, 6, 0)
        arm = (-8, -81)
        other = (-35, -93)
    _torso(R, *torso, twist=9 if 1 <= i <= 5 else 0)
    _legs(R, (*right, spread), (*left, spread))
    if who.startswith(("Guard", "Crossbowman", "Soldier B")) or who in (
        "MerryManStaff",
        "MerryManB",
    ):
        arm = (-42, -124) if i < 3 else (-8, -104)
        other = (-58, -119) if i < 3 else (-37, -83)
    _arms(R, (*arm, 0.45, 0.15), (*other, 0.36, 0.27))
    return R, r


def pose(who, name, k, n):
    t = phase(who, k, n)
    i = int(t)
    R, r = mix(position(who, name, i), position(who, name, min(8, i + 1)), t - i)
    gear = motion(who, name, k, n)[2]
    if who == "LittleJohn":
        if name == "StandingUp":
            # The staff stays slung. The free arm balances his weight.
            if k >= 6:
                _arms(R, (4, -17, 0.26, 0.12), (-4, -58 if k == 7 else -20, 0.3, 0.2))
        else:
            axis = rotate("x", [-88, -47, -46, -3, 24, -4, -7, 84][k])[:, 1]
            if k in (3, 4):
                _arms(R, (3, -18, 0.32, 0.11), (-14, -53, 0.37, 0.09))
            if k in (5, 6):
                _arms(R, (-12, -58, 0.32, 0.17), (-17, -98, 0.39, 0.29))
            return R, r, ("staff", axis, 0.58)
    if who.startswith("Archer") and name == "StandingUpBow":
        # Carry the bow across the knees before opening into a side-on stance.
        blend = max(0, (k - 6) / (n - 7))
        if blend:
            end = R.copy()
            _torso(end, 3, 6, 6)
            _legs(end, (-8, 8, 2, 0.29), (-10, 6, 0, 0.29))
            end = rotate("y", -66) @ end
            for bone in ("Head", "neck", "head_end", "headfront"):
                end[J[bone]] = rotate("x", 5)
            aim(end, "LeftArm", "LeftForeArm", [0, -0.55, 1])
            aim(end, "LeftForeArm", "LeftHand", [0.1, -0.25, 1])
            aim(end, "RightArm", "RightForeArm", [-0.75, -1, -0.6])
            aim(end, "RightForeArm", "RightHand", [-0.35, 1, 0.6])
            for side in ("Left", "Right"):
                end[J[side + "Hand"]] = end[J[side + "ForeArm"]]
            R, r = mix((R, r), (end, r), blend)
        direction = unit(np.array([-0.18, 0.18 + blend * 0.7, 1 - blend * 0.9]))
        return R, r, ("bow", direction)
    if isinstance(gear, tuple):
        if gear[0] == "bow":
            gear = ("bow", unit(np.array([-1, 0.1, 0.08 + 0.07 * t])))
        elif gear[0] == "staff":
            gear = ("staff", unit(np.array([-0.25, 0.1 + 0.11 * t, 1.0])), 0.58)
    return R, r, gear


def tracks(e, row):
    e.action(row, pose)
    clip = e.clip
    e.m.data = e.binary
    values = {
        (c.target.node, c.target.path): e.m.get(clip.samplers[c.sampler].output).copy()
        for c in clip.channels
    }
    if e.who.startswith("Guard"):
        # Raise the polearm from beside the body. Slide the grip along the
        # shaft so its butt clears the ground during the kneeling transition.
        pole = e.equipment.ids["Pole"]
        xyz = values[pole, "translation"]
        q = values[pole, "rotation"]
        melee = row["action"] == "StandingUpSword"
        angles = [-89, -54, -6, 39, 26, 54 if melee else 12, 88 if melee else 0]
        long = e.who.startswith("Guard A")
        for k, angle in enumerate(angles):
            axis = rotate("x", angle)[:, 1]
            old = Rot.from_quat(q[k]).as_matrix()[:, 1]
            shift = 0.057 if melee else 0.063 if long else -0.045
            xyz[k] += e.height * shift * (axis - old)
            reach = 0.715 if long else 0.54
            lift = e.low + e.height * reach * axis[1] - xyz[k, 1]
            if lift > 0:
                xyz[k] += axis * min(0.42 * e.height, lift / max(0.01, axis[1]))
            q[k] = Rot.from_matrix(arsenal.basis(axis, [1, 0, 0])).as_quat()
            if k and q[k] @ q[k - 1] < 0:
                q[k] *= -1
        xyz[-1], q[-1] = xyz[-2], q[-2]
    return values


def append(m, clip, values):
    """Make private output accessors without changing shared animation data."""
    for c in clip.channels:
        sampler = clip.samplers[c.sampler]
        acc = copy.deepcopy(m.a.accessors[sampler.output])
        data = values[c.target.node, c.target.path]
        if data.shape != m.get(sampler.output).shape or not np.isfinite(data).all():
            raise ValueError(clip.name)
        view = copy.deepcopy(m.a.bufferViews[acc.bufferView])
        view.byteOffset = len(m.data)
        view.byteLength = data.nbytes
        m.data.extend(data.tobytes())
        acc.bufferView = len(m.a.bufferViews)
        acc.byteOffset = 0
        if acc.min:
            acc.min = data.min(0).tolist()
        if acc.max:
            acc.max = data.max(0).tolist()
        sampler.output = len(m.a.accessors)
        m.a.bufferViews.append(view)
        m.a.accessors.append(acc)


def score(truth, frames):
    return float(
        np.mean([iou(u, rendered(f)) for u, f in zip(truth, frames, strict=True)])
    )


def fit(who):
    dest = Path("rise")
    bank = source(who)
    data = json.loads((bank / "manifest.json").read_bytes())
    profile = data["profiles"][0]
    groups = {}
    for row in profile["rows"]:
        if row["action"].startswith("StandingUp"):
            groups.setdefault(row["action"], []).append(row)
    if not groups:
        return
    m, doc = subset(Path("models", who + ".glb"), ("StandingUp",))
    m.data = bytearray(m.data)
    actor = Fast(who, height(who), 1, model=m)
    # Only Robin and his town variant perform a kip-up. Retain that choreography.
    keep = who.startswith("Robin")
    if not keep:
        e = Export(template(who), rig_path(template(who)))
        e.who = who
        fix(e)
        e.equipment = Equipment(e) if who in actors else arsenal.Arsenal(e)
        if [node.name for node in e.doc.nodes] != [node.name for node in m.nodes]:
            raise ValueError(f"{who}: source rig differs from model")
    patch = {}
    summary = {}
    root = dest / "banks" / f"Cast {who}.rhs.d"
    for name, rows in groups.items():
        rows.sort(key=lambda r: r["direction"])
        if [row["direction"] for row in rows] != list(range(16)):
            raise ValueError(f"{who}/{name}: expected sixteen directions")
        n = len(rows[0]["frames"])
        clip = actor.clips[name]
        original = copy.deepcopy(clip.samplers)
        truth = [[native(bank, profile, row, k) for row in rows] for k in range(n)]
        old = [
            score(truth[k], actor.render(mat))
            for k, mat in enumerate(actor.matrices(name, n))
        ]
        if keep:
            values = {
                (c.target.node, c.target.path): m.get(
                    clip.samplers[c.sampler].output
                ).copy()
                for c in clip.channels
            }
        else:
            values = tracks(e, rows[0])
        mark = (len(m.a.accessors), len(m.a.bufferViews), len(m.data))
        append(m, clip, values)
        offsets = []
        for k, mat in enumerate(actor.matrices(name, n)):
            pairs = list(zip(truth[k], map(rendered, actor.render(mat)), strict=True))
            delta = solve(pairs)
            # Avoid apparent hovering or sinking as the ground contact changes.
            delta[1] = np.clip(delta[1], -1, 1)
            offsets.append(delta * 2 / actor.zoom)
        undo(m, clip, original, mark)
        parent = {c: i for i, node in enumerate(m.nodes) for c in node.children}
        bind = m.transforms()
        for (j, key), array in values.items():
            if key == "translation":
                base = bind[parent[j], :3, :3] if j in parent else np.eye(3)
                array += np.linalg.solve(base, np.vstack([offsets, offsets[-1]]).T).T
        append(m, clip, values)
        pictures = [list(actor.render(mat)) for mat in actor.matrices(name, n)]
        new = [score(truth[k], frames) for k, frames in enumerate(pictures)]
        summary[name] = {
            "before": old,
            "after": new,
            "included": bool(np.mean(new) > np.mean(old) + 0.005),
        }
        print(who, name, round(np.mean(old), 3), round(np.mean(new), 3), flush=True)
        if not summary[name]["included"]:
            undo(m, clip, original, mark)
            continue
        (root / "frames").mkdir(exist_ok=True, parents=True)
        for k, frames in enumerate(pictures):
            for d, (raw, w, h, x, y) in enumerate(frames):
                filename = f"rise-{name}-{k}-{d}.png"
                # The previous PNG may already have hard links in a merged bank.
                output = root / "frames" / filename
                tmp = output.with_suffix(".tmp")
                Image.frombytes("RGB", (w, h), raw).save(tmp, "PNG", compress_level=1)
                tmp.replace(output)
                rows[d]["path"] = "frames"
                rows[d]["frames"][k].update(
                    file=filename,
                    offset_x=profile["center_x"] + x,
                    offset_y=profile["center_y"] + y,
                )
        patch[name] = rows
    if patch:
        (dest / "models").mkdir(exist_ok=True, parents=True)
        save(dest / "models" / (who + ".glb"), m, doc, m.data)
        profile["rows"] = [r for r in profile["rows"] if r["action"] in patch]
        (root / "manifest.json").write_text(json.dumps(data))
        (root / "patch.json").write_text(json.dumps(patch))
    (dest / (who + ".json")).write_text(json.dumps(summary))


def undo(m, clip, original, mark):
    clip.samplers = copy.deepcopy(original)
    del m.a.accessors[mark[0] :]
    del m.a.bufferViews[mark[1] :]
    del m.data[mark[2] :]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("banks", nargs="*")
    parser.add_argument("--jobs", type=int, default=3)
    args = parser.parse_args()
    Path("rise").mkdir(exist_ok=True)
    names = args.banks or [
        p.stem
        for p in sorted(Path("models").glob("*.glb"))
        if not p.stem.startswith("Knight")
        and p.stem != "sherif"
        and not Path("rise", p.stem + ".json").exists()
    ]
    if any(who.startswith("Knight") for who in names):
        parser.error("mounted recovery requires the horse rig")
    renderer()
    with ThreadPoolExecutor(args.jobs) as pool:
        list(pool.map(fit, dict.fromkeys(names)))
