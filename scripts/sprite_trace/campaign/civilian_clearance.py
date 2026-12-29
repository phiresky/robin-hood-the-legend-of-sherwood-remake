"""Fit civilian arms to the outer surface of their clothing at native pose keys."""

import argparse
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

from armfit import align, arm_pose
from batches import height, reference_height
from carryfit import subset
from repair_cast import append_track, save, tracks_for, validate


def world_matrices(a, tracks):
    """Evaluate the body hierarchy across the whole pose bank at once."""
    n = len(next(iter(tracks.values())))
    world = np.broadcast_to(np.eye(4), (n, len(a.nodes), 4, 4)).copy()

    def visit(i, parent):
        node = a.nodes[i]
        m = world[:, i]
        m[:, :3, 3] = tracks.get(
            (node.name, "translation"), node.translation or [0] * 3
        )
        r = tracks.get((node.name, "rotation"), node.rotation or [0, 0, 0, 1])
        m[:, :3, :3] = Rotation.from_quat(r).as_matrix() * np.asarray(
            node.scale or [1] * 3
        )
        m[:] = parent @ m
        for child in node.children:
            visit(child, m)

    for i in a.a.scenes[0].nodes:
        visit(i, np.eye(4))
    return world


BANKS = (
    "Allan",
    "Godwin",
    "Priest",
    "TaxeCollector",
    "Ranulph",
    "PrinceJohn",
    "MarianneWedding",
)
TOWNSPEOPLE = (
    "Child",
    "Mendicant",
    "ManCivilianFriend",
    "ManCivilianOld",
    "ManCivilianPoor",
    "ManCivilianRich",
    "WomanCivilianFriend",
    "WomanCivilianPoor",
    "WomanCivilianRich",
)
SIDES = ("Left", "Right")
BONES = [s + n for s in SIDES for n in ("Arm", "ForeArm", "Hand")]
PARENTS = [s + n for s in SIDES for n in ("Shoulder", "Arm", "ForeArm")]


def directions():
    # Opposite directions come in pairs so both hands use the same planes.
    points = np.mgrid[-2:3, -2:3, -2:3].reshape(3, -1).T
    points = points[(np.abs(points) == 2).any(1)]
    return points / np.linalg.norm(points, axis=1)[:, None]


NORMALS = directions()


class Regions:
    """Precompute the linear skinning map for representative surface vertices."""

    def __init__(self, a):
        labels = np.array([a.nodes[i].name for i in a.ids])[
            a.j[np.arange(len(a.j)), a.w.argmax(1)]
        ]
        groups = [["Hips", "Spine", "Spine01", "Spine02", "neck"], ["Head"]]
        groups += [[s + "UpLeg", s + "Hem1"] for s in SIDES]
        groups += [[s + n] for s in SIDES for n in ("ForeArm", "Hand")]
        self.spans = []
        chosen = []
        for group in groups:
            threshold = 0.70 if len(group) == 1 else 0.36
            ids = np.flatnonzero(np.isin(labels, group) & (a.w.max(1) > threshold))
            # Retain thin extremities as well as a sample of the interior.
            support = (a.v[ids] @ NORMALS.T).argmax(0)
            sel = np.unique(
                np.r_[support, np.linspace(0, len(ids) - 1, 130, dtype=int)]
            )
            self.spans.append(slice(len(chosen), len(chosen) + len(sel)))
            chosen.extend(ids[sel])
        mat = np.zeros((len(chosen), len(a.ids), 4))
        np.add.at(
            mat,
            (np.arange(len(chosen))[:, None], a.j[chosen]),
            a.w[chosen, :, None] * a.coords[chosen, None, :],
        )
        self.weights = mat.reshape(len(mat), -1)

    def skin(self, a, w, px):
        transforms = (w[:, a.ids] @ a.inv)[:, :, :3]
        xyz = (
            self.weights @ transforms.transpose(1, 3, 0, 2).reshape(len(a.ids) * 4, -1)
        ).reshape(len(self.weights), len(w), 3).transpose(1, 0, 2) * px
        return [xyz[:, span] for span in self.spans]


def constraints(groups, pivots, axes):
    # For each pair, the plane with the widest gap estimates how far the
    # hand or forearm must move. Linearize that gap about the affected joints.
    proj = [g @ NORMALS.T for g in groups]
    hi = [p.max(1) for p in proj]
    lo = [p.min(1) for p in proj]
    batch = np.arange(len(pivots))
    rows = []
    gaps = []
    # Groups 0–3 are trunk, head and two thighs. Groups 4–7 contain
    # left then right forearm and hand. Skip shared elbow/wrist surfaces.
    for i in range(4, 8):
        for j in range(4 if i < 6 else 6):
            sep = lo[i] - hi[j]
            d = sep.argmax(1)
            gap = sep[batch, d]
            row = np.zeros_like(pivots)
            for part, sign, func in ((i, 1, np.argmin), (j, -1, np.argmax)):
                if part < 4:
                    continue
                start = (part - 4) // 2 * 3
                span = slice(start, start + 2 + part % 2)
                k = func(proj[part][batch, :, d], axis=1)
                point = groups[part][batch, k]
                grad = np.cross(point[:, None] - pivots[:, span], NORMALS[d, None, :])
                row[:, span] += sign * np.einsum("bni,bnij->bnj", grad, axes[:, span])
            rows.append(row.reshape(len(batch), -1))
            # Loose sleeves compress against the robe. Requiring full
            # separation there pushes the elbows outward on wide builds.
            sleeve = i in (4, 6) or j in (4, 6)
            gaps.append(gap + (1.55 if sleeve else 0))
    return np.stack(rows, 1), np.stack(gaps, 1)


def plant_hands(a, bank, clips, spans, tracks, px):
    """Align the clasped hands at the belt before testing the wide sleeves."""
    if bank not in ("Priest", "TaxeCollector"):
        return
    w = world_matrices(a, tracks)
    bind = a.transforms()
    for c, span in zip(clips, spans):
        for k in range(span.start, span.stop):
            strength = 0
            if c.name in ("WaitingUpright", "WaitingUprightBored", "Special") or (
                "Bored" in c.name and "Random" not in c.name
            ):
                strength = 1
            elif c.name == "WaitingUprightBoredRandom":
                strength = max(0, 1 - min(k - span.start, span.stop - 1 - k) / 3)
            elif c.name.startswith("TransitionWaitingUpright"):
                strength = 1 - (k - span.start + 1) / (span.stop - span.start + 1)
            elif c.name.startswith("Transition") and c.name.endswith("WaitingUpright"):
                strength = (k - span.start + 1) / (span.stop - span.start + 1)
            if not strength:
                continue
            for sign, side in zip((1, -1), SIDES):
                target = (
                    np.array([sign * 4, 34 + sign * 0.75, 10.5])
                    if bank == "Priest"
                    else np.array([sign * 6, 31.0, 9.5])
                )
                arm = arm_pose(
                    a,
                    w[k],
                    bind,
                    height(bank) / px,
                    side,
                    target / px,
                    np.array([sign * 0.94, -1, -0.38]),
                )
                for (i, kind), m in arm.items():
                    key = a.nodes[i].name, kind
                    old = Rotation.from_quat(tracks[key][k])
                    delta = Rotation.from_matrix(m) * old.inv()
                    tracks[key][k] = (
                        Rotation.from_rotvec(strength * delta.as_rotvec()) * old
                    ).as_quat()


def evaluate(a, region, tracks, px):
    w = world_matrices(a, tracks)
    pivots = w[:, :, :3, 3][:, [a.names[b] for b in BONES]] * px
    axes = w[:, [a.names[b] for b in PARENTS], :3, :3]
    axes /= np.linalg.norm(axes, axis=2, keepdims=True)
    return constraints(region.skin(a, w, px), pivots, axes)


def midpoints(tracks, nxt):
    """Match shortest-arc glTF rotation interpolation at t = 0.5."""
    out = {}
    for key, v in tracks.items():
        other = v[nxt]
        if key[1] == "rotation":
            same = (v * other).sum(1, keepdims=True) >= 0
            value = v + np.where(same, other, -other)
            out[key] = value / np.linalg.norm(value, axis=1, keepdims=True)
        else:
            out[key] = (v + other) * 0.5
    return out


def midpoint_step(a, region, tracks, nxt, px, step, weight):
    # Both neighboring keys contribute to the interpolated wrist. Nudge
    # them in the same direction, then let the key constraints take priority.
    moving = np.flatnonzero(nxt != np.arange(len(nxt)))
    if not len(moving):
        return
    mid = {k: v[moving] for k, v in midpoints(tracks, nxt).items()}
    jac, gap = evaluate(a, region, mid, px)
    dst = nxt[moving]
    delta = (step[moving] + step[dst]) * 0.5
    for row, g in zip(jac.transpose(1, 0, 2), gap.T):
        error = np.maximum(0.06 - g - (row * delta).sum(1), 0)
        grad = row * weight
        shift = grad * (error / ((grad * row).sum(1) + 3))[:, None]
        step[moving] += 0.46 * shift
        step[dst] += 0.46 * shift
        delta += shift


def purse_center(surface, hidden, transitions):
    """Support the bag on the palm, following the retracting hand as it shrinks."""
    center = surface.mean(0)
    # Match the ellipsoid at the foot of the pouch. Keep a little
    # pressure on the leather even between native frames.
    radii = np.array([1.62, 1.55, 1.36])
    dist = (surface - center) / radii
    cross = 1 - dist[:, 0] ** 2 - dist[:, 2] ** 2
    ok = cross > 0
    center[1] = np.max(surface[ok, 1] + radii[1] * np.sqrt(cross[ok])) - 0.12
    if hidden:
        center[1] -= radii[1] + (0.67 if transitions else 0)
    return center


def rest_purse(a, tracks, px, action):
    """Cup the receiving hand and seat the purse against the skinned palm."""
    if action not in (
        "ReceivingPurse",
        "WaitingWithPurse",
        "TransitionWaitingWithPurseWaitingUpright",
        "WaitingUprightBored",
    ):
        return
    labels = np.array([a.nodes[i].name for i in a.ids])[
        a.j[np.arange(len(a.j)), a.w.argmax(1)]
    ]
    active = labels == "LeftHand"
    hand = a.names["LeftHand"]
    fore = a.names["LeftForeArm"]
    target = tracks["Purse", "translation"]
    transitions = action.startswith("Transition")
    for k in range(len(target)):
        if transitions and k not in (0, 1, len(target) - 1):
            continue
        pose = {key: v[k] for key, v in tracks.items()}
        world = a.transforms(pose)
        if not (transitions and k == 1):
            # Lower the elbow to put the palm just below the traced center.
            parent = world[a.names["LeftShoulder"], :3, :3]
            key = "LeftArm", "rotation"
            tilt = Rotation.from_rotvec([0.128, 0, 0]).as_matrix()
            tracks[key][k] = Rotation.from_matrix(
                np.linalg.solve(parent, tilt @ parent)
                @ Rotation.from_quat(pose[key]).as_matrix()
            ).as_quat()
            world = a.transforms(pose)
            wrist = world[hand, :3, 3]
            direction = a.skin(world)[active].mean(0) - wrist
            leveled = align(direction, np.array([-0.23, 0.02, 1])) @ world[hand, :3, :3]
            tracks["LeftHand", "rotation"][k] = Rotation.from_matrix(
                np.linalg.solve(world[fore, :3, :3], leveled)
            ).as_quat()
            world = a.transforms(pose)
        if action == "WaitingUprightBored" or transitions and k > 1:
            continue
        surface = a.skin(world)[active] * px
        hidden = not tracks["Purse", "scale"][k, 0]
        center = purse_center(surface, hidden, transitions)
        target[k] = center / px


def solve(a, bank, clips):
    px = height(bank) / reference_height(a.a.asset.extras, np.ptp(a.v[:, 1]))
    spans = []
    data = []
    n = 0
    for c in clips:
        t = tracks_for(a, c)
        size = len(c.extras["frames"])
        if any(len(v) != size + 1 for v in t.values()):
            raise ValueError(
                f"{bank}/{c.name}: expected native tracks plus terminal key"
            )
        spans.append(slice(n, n + size))
        data.append({k: v[:size] for k, v in t.items()})
        n += size
    tracks = {
        key: np.concatenate([t[key] for t in data])
        for key in set.intersection(*(set(t) for t in data))
    }
    plant_hands(a, bank, clips, spans, tracks, px)
    rot = [(b, "rotation") for b in BONES]
    if bank == "Mendicant":
        for c, span in zip(clips, spans):
            rest_purse(a, {k: v[span] for k, v in tracks.items()}, px, c.name)
    base = Rotation.from_quat(np.stack([tracks[k] for k in rot], 1).reshape(-1, 4))
    region = Regions(a)
    delta = np.zeros((n, 18))
    prev = np.maximum(np.arange(n) - 1, 0)
    nxt = np.minimum(np.arange(n) + 1, n - 1)
    for c, span in zip(clips, spans):
        prev[span.start] = span.stop - 1 if c.extras["loop"] else span.start
        nxt[span.stop - 1] = span.start if c.extras["loop"] else span.stop - 1
    cap = (
        np.array([0.36, 0.52, 0.52] * 2)
        if bank in ("Priest", "TaxeCollector", "PrinceJohn")
        else 0.60
    )
    for iteration in range(13):
        values = (
            (Rotation.from_rotvec(delta.reshape(-1, 3)) * base)
            .as_quat()
            .reshape(n, 6, 4)
        )
        for key, val in zip(rot, values.transpose(1, 0, 2)):
            tracks[key] = val
        jac, gap = evaluate(a, region, tracks, px)
        if iteration == 0:
            initial = np.count_nonzero(gap < 0)
        if iteration == 12:
            print(
                f"{bank}: {n} poses, sampled overlaps {initial} -> {np.count_nonzero(gap<0)}"
            )
            break
        # Project onto the linearized half spaces. Penalize sudden changes
        # between keys without mixing the two ends of a nonlooping clip.
        smooth = (delta[prev] + delta[nxt] + 2 * delta) * 0.25
        step = 0.84 * (smooth - delta) - 0.11 * delta
        weight = np.repeat([0.5, 1, 0.65] * 2, 3)
        if bank in TOWNSPEOPLE and iteration >= 5:
            midpoint_step(a, region, tracks, nxt, px, step, weight)
        grad = jac * weight
        gain = grad / ((grad * jac).sum(-1, keepdims=True) + 2)
        for _ in range(4):
            for k in range(gap.shape[1]):
                violation = 0.08 - gap[:, k] - (jac[:, k] * step).sum(1)
                step += gain[:, k] * np.maximum(violation, 0)[:, None]
        step = step.reshape(n, 6, 3)
        step *= np.minimum(
            1, 0.17 / (np.linalg.norm(step, axis=2, keepdims=True) + 1e-8)
        )
        if bank == "Mendicant":
            # Preserve the left arm's grip on the coin purse.
            step[:, :3] = 0
        delta += 0.82 * step.reshape(n, -1)
        d = delta.reshape(n, 6, 3)
        d *= np.minimum(
            1,
            np.asarray(cap).reshape(-1, 1)
            / (np.linalg.norm(d, axis=2, keepdims=True) + 1e-8),
        )
    output = rot + ([("Purse", "translation")] if bank == "Mendicant" else [])
    return {
        c.name: {k: tracks[k][span] for k in output} for c, span in zip(clips, spans)
    }


def apply(src, out):
    """Refit a native bank, preserving the mesh, legs and extraction action."""
    src, out = Path(src), Path(out)
    if src.resolve() == out.resolve() or src.stem not in BANKS + TOWNSPEOPLE:
        raise ValueError(src)
    a, doc = subset(src, ("",))
    binary = bytearray(a.data)
    # The extraction pose is already constrained by the arrow grip.
    clips = [c for c in a.a.animations if "ExtractingArrow" not in c.name]
    corrected = solve(a, src.stem, clips)
    for raw in doc["animations"]:
        for (bone, kind), v in corrected.get(raw["name"], {}).items():
            values = validate(
                np.vstack([v, v[-1]]), kind, len(v), raw["extras"]["loop"]
            )
            append_track(doc, binary, raw, (a.names[bone], kind), values)
    save(out, doc, binary)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("src", type=Path)
    p.add_argument("out", type=Path)
    args = p.parse_args()
    apply(args.src, args.out)
