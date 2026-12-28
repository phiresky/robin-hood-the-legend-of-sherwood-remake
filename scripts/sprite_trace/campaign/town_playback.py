"""Export and check RobinTown's hooded archery between native sprite frames."""

import argparse
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

from archer_contacts import LOAD, SHOT, UNLOAD, palm_positions
from archer_playback import arrow_collisions
from armfit import align
from carryfit import subset
from halberd import prop_scale
from hand_intersections import HandSurfaces, regions
from hand_intersections import contacts as mesh_contacts
from reconstruct_bow import _axes, _put
from repair_cast import append_track, save, tracks_for
from stock_playback import sample_tracks, world_matrices, write_samples
from town_archery import CLIPS
from town_contacts import OPEN_REST, PLAIN, REST, limb_offset


def field_shot(c, tr):
    return c.name in PLAIN and ("LeftCurl1", "rotation") in tr


def fold_tracks(a, tr):
    """Match the drawing arm at every sample, opening with the mantle."""
    M = world_matrices(a, tr)[:, a.names["RightArm"]]
    S = np.linalg.norm(M[:, :3, :3], axis=1)
    on = np.any(tr["Open cape", "scale"], axis=1)
    return {
        "scale": S * on[:, None],
        "translation": M[:, :3, 3],
        "rotation": Rotation.from_matrix(M[:, :3, :3] / S[:, None, :]).as_quat(),
    }


def dense(a, c, tr, px, steps):
    d = sample_tracks(a, c, tr, steps)
    field = field_shot(c, tr)
    if field and c.name == UNLOAD:
        # Keep holding the nock until it disappears into the quiver.
        for key in d:
            if key[0].startswith("RightCurl"):
                d[key][2 * steps : 3 * steps] = tr[key][2]
    name = c.name.removesuffix("Anonymous")
    if name == "TransitionEquipBow":
        # Open the slit before the hands leave the waiting pose.
        for key in d:
            if key[0] in ("Open cape", "Fastened cape"):
                d[key][1:steps] = tr[key][1]
            elif key[0].startswith(("Left", "Right")):
                d[key][1] = tr[key][0]
    if name in ("TransitionUnequipBow", "TransitionEquipBow"):
        start = 3 if name == "TransitionUnequipBow" else 2
        w = world_matrices(a, d)
        for i in range(start * steps + 1, (start + 1) * steps):
            t = i / steps - start
            # Sweep the glove around the outside of the hood.
            shoulder = w[i, a.names["LeftShoulder"], :3, :3]
            turn = Rotation.from_rotvec(
                np.sin(np.pi * t) * np.array([0.03, 0.39, -0.55])
            )
            key = "LeftArm", "rotation"
            q = Rotation.from_matrix(
                np.linalg.solve(shoulder, turn.as_matrix() @ shoulder)
            )
            d[key][i] = (q * Rotation.from_quat(d[key][i])).as_quat()
            if start == 3:
                d["Bow", "rotation"][i] = Rotation.from_euler(
                    "yxz", [1.39 + 2.9 * t, 0.17 * (1 - t), -0.12 * (1 - t)]
                ).as_quat()
        closing = name == "TransitionUnequipBow"
        first = 5 * steps if closing else 1
        last = 6 * steps if closing else steps
        angles = (-0.39, -0.43) if closing else (-0.50, -0.58)
        for i in range(first + 1, last):
            t = (i - first) / (last - first)
            for side, angle in zip(("Left", "Right"), angles, strict=True):
                shoulder = w[i, a.names[side + "Shoulder"], :3, :3]
                turn = Rotation.from_rotvec(
                    np.sin(np.pi * t)
                    ** (0.50 if not closing and side == "Left" else 1.0)
                    * np.array([angle, 0.0, 0.0])
                )
                key = side + "Arm", "rotation"
                q = Rotation.from_matrix(
                    np.linalg.solve(shoulder, turn.as_matrix() @ shoulder)
                )
                d[key][i] = (q * Rotation.from_quat(d[key][i])).as_quat()
    if name == UNLOAD:
        for i in range(2 * steps + 1, 3 * steps):
            t = i / steps - 2
            d["Arrow", "rotation"][i] = _axes(
                np.array([-0.63, 0.32, 0.5 - 1.25 * t]), np.array([0.0, 1.0, 0.0])
            )
    # Delay recoil until the projectile has cleared the bow.
    if name.startswith(SHOT):
        for node, kind in d:
            if (
                node.startswith("Left")
                or node == "Bow"
                or (field and node.startswith(("Spine", "Hips")))
            ):
                key = node, kind
                for i in range(1, steps):
                    t = i / steps
                    f = max(0, (t - 0.55) / 0.45)
                    if kind == "rotation":
                        u, v = Rotation.from_quat(tr[key][:2])
                        d[key][i] = (
                            u * Rotation.from_rotvec(f * (u.inv() * v).as_rotvec())
                        ).as_quat()
                    else:
                        d[key][i] = (1 - f) * tr[key][0] + f * tr[key][1]
    w = world_matrices(a, d)
    for i, m in enumerate(w[:-1]):
        if not i % steps:
            continue
        B = m[a.names["Bow"]]
        if not B[:3, :3].any():
            continue
        t = i / steps
        pos = palm_positions(m, a.names, "Left", opening=True)
        d["Bow", "translation"][i] = pos
        up, front = B[:3, 1], B[:3, 2]
        rest = pos - 0.129 * 1.78 * front
        nock = rest
        if m[a.names["Arrow"], :3, :3].any():
            draw = palm_positions(m, a.names, "Right", opening=True)
            if name.startswith(SHOT):
                draw = tr["Arrow", "translation"][0].copy()
                ray = Rotation.from_quat(tr["Arrow", "rotation"][0]).apply(
                    [0.0, 1.0, 0.0]
                )
                draw += ray * (51 * t) / px
                d["Arrow", "rotation"][i] = tr["Arrow", "rotation"][0]
                nock = rest + (draw - rest) * np.clip(
                    (rest - draw) @ front * px / 3, 0, 1
                )
            else:
                u = t if name == LOAD else 4 - t if name == UNLOAD else 5
                if u >= 3:
                    factor = np.clip(u - 3, 0, 1)
                    target = (
                        pos
                        + B[:3, :3]
                        @ (
                            (OPEN_REST if field else REST) * factor
                            + np.array([-2.4, 3.8, 0]) * (1 - factor)
                        )
                        / px
                    )
                    # Pass the moving arrow around the riser before nocking.
                    if field and u < 4:
                        q = Rotation.from_quat(
                            tr["Arrow", "rotation"][3 if name == LOAD else 1]
                        )
                        initial = q.apply([0.0, 1.0, 0.0])
                        nxt = target - draw
                        nxt /= np.linalg.norm(nxt)
                        mid = (1 - factor) * initial + factor * nxt
                        mid[0] -= 0.28 * np.sin(np.pi * factor)
                        d["Arrow", "rotation"][i] = _axes(mid, up)
                    else:
                        d["Arrow", "rotation"][i] = _axes(target - draw, up)
                    nock = rest + (draw - rest) * factor
                elif u > 2:
                    # Carry the shaft around the outside of the hood.
                    v = Rotation.from_quat(d["Arrow", "rotation"][i]).apply(
                        [0.0, 1.0, 0.0]
                    )
                    v[0] -= np.sin(np.pi * (u - 2)) * (0.4 if field else 0.7)
                    d["Arrow", "rotation"][i] = _axes(v, up)
            d["Arrow", "translation"][i] = draw
        for node, sign in (("Upper string", 1), ("Lower string", -1)):
            tip = rest + sign * 0.356 * 1.78 * up
            delta = nock - tip
            _put(
                d,
                node,
                i,
                tip,
                _axes(delta, B[:3, 0]),
                [1.75, np.linalg.norm(delta) / 1.79, 1.75],
            )
    if ("Mantle fold", "scale") in d:
        for kind, values in fold_tracks(a, d).items():
            d["Mantle fold", kind][:] = values
    return d


def held_intervals(closed, steps):
    """Only constrain the open interval between two confirmed grip keys."""
    i = np.arange((len(closed) - 1) * steps)
    k = i // steps
    return i[(i % steps != 0) & closed[k] & closed[k + 1]]


def weapon_samples(a, c, tr, steps):
    recovery = "Bow" in c.name
    key = ("LeftCurl1" if recovery else "RightCurl1", "rotation")
    if key not in tr:
        return None
    closed = Rotation.from_quat(tr[key][:-1]).magnitude() > 0.46
    idx = held_intervals(closed, steps)
    if not len(idx):
        return None
    d = sample_tracks(a, c, tr, steps)
    if c.name == "StrikingSemiroundRightSword":
        # Sweep the free glove around the hilt during the follow-through.
        j = np.arange(5 * steps + 1, 6 * steps)
        arc = Rotation.from_euler("y", -0.12 * np.sin(np.pi * (j[:, None] / steps - 5)))
        q = d["LeftArm", "rotation"]
        q[j] = (arc * Rotation.from_quat(q[j])).as_quat()
    w = world_matrices(a, d)
    if recovery:
        # Close only when the hand has reached the limb.
        for k in np.flatnonzero(closed[1:] != closed[:-1]):
            for name, kind in d:
                if name.startswith("LeftCurl"):
                    d[name, kind][k * steps + 1 : (k + 1) * steps] = tr[name, kind][
                        k + int(closed[k])
                    ]
        B = w[idx, a.names["Bow"]]
        center = w[idx, a.names["LeftGrasp"], :3, 3] - limb_offset(
            B, c.name, idx / steps
        )
        d["Bow", "translation"][idx] = center
        rest = center - 0.129 * 1.78 * B[:, :3, 2]
        for node, sign in (("Upper string", 1), ("Lower string", -1)):
            for i, m, p in zip(idx, B, rest, strict=True):
                delta = sign * 0.356 * 1.78 * m[:3, 1]
                d[node, "translation"][i] = p + delta
                d[node, "rotation"][i] = _axes(-delta, m[:3, 0])
    else:
        if c.name in ("DyingSword", "FallingBackSword"):
            # Open the fingers before the dropped sword leaves the hand.
            j = np.arange(steps + 1, steps * 2)
            for name, kind in d:
                if name.startswith("RightCurl"):
                    d[name, kind][j] = tr[name, kind][2]
        hilt = d["Sword", "translation"]
        hilt[idx] = w[idx, a.names["RightGrasp"], :3, 3]
        if c.name in ("TransitionRaisingSword", "TransitionLoweringSword"):
            # Keep the glove open until it reaches the sheathed hilt.
            raising = c.name == "TransitionRaisingSword"
            for name, kind in d:
                if name.startswith("RightCurl"):
                    if raising:
                        d[name, kind][:steps] = tr[name, kind][0]
                    else:
                        d[name, kind][6 * steps + 1 :] = tr[name, kind][7]
            belt = d["Scabbard", "translation"]
            for i in idx:
                stage = i / steps
                if c.name == "TransitionLoweringSword":
                    stage = 7 - stage
                if stage >= 5:
                    continue
                axis = w[i, a.names["Scabbard"], :3, 1]
                delta = hilt[i] - belt[i]
                if stage < 3:
                    belt[i] = hilt[i] - axis * 0.1181
                else:
                    axis = delta / np.linalg.norm(delta)
                for node, sign in (("Scabbard", 1), ("Sword", -1)):
                    q = d[node, "rotation"]
                    old = Rotation.from_quat(q[i])
                    turn = Rotation.from_matrix(
                        align(old.apply([0.0, 1.0, 0.0]), sign * axis)
                    )
                    q[i] = (turn * old).as_quat()
    return d


def export(src, dst, steps):
    if src.name != "RobinTown.glb" or src.resolve() == dst.resolve() or steps < 2:
        raise ValueError(
            "Provide RobinTown.glb, a separate output and at least two samples"
        )
    a, d = subset(src, ("",))
    binary = bytearray(a.data)
    px = prop_scale(a, src.stem)
    docs = {c["name"]: c for c in d["animations"]}

    for c in a.a.animations:
        n = len(c.extras["frames"])
        if n == 1:
            continue
        tr = tracks_for(a, c)
        if c.name in CLIPS or field_shot(c, tr):
            work = dense(a, c, tr, px, steps)
        else:
            work = weapon_samples(a, c, tr, steps)
            if work is None:
                continue
        idx = np.r_[np.arange((n - 1) * steps + 1), n * steps]
        write_samples(a, d, binary, c, docs[c.name], work, idx, steps)
        # Pin hidden transforms so interpolation cannot drag a still-visible limb through the hood.
        if c.name in (
            "TransitionUnequipBowAnonymous",
            "TransitionUnloadBowAnonymous",
        ) or (c.name == UNLOAD and field_shot(c, tr)):
            last, gear = (
                (4, ("Bow", "Upper string", "Lower string"))
                if c.name.startswith("TransitionUnequip")
                else (3, ("Arrow",))
            )
            for node in gear:
                for kind in ("rotation", "translation"):
                    vals = work[node, kind][idx].astype("<f4")
                    vals[last * steps :] = vals[last * steps - 1]
                    if c.name == UNLOAD and kind == "translation":
                        # The arrow remains visible until the next scale key.
                        w = world_matrices(a, work)
                        vals[last * steps :] = w[
                            last * steps, a.names["RightGrasp"], :3, 3
                        ]
                    append_track(d, binary, docs[c.name], (a.names[node], kind), vals)
    d["asset"].setdefault("extras", {})["playbackSubdivisions"] = steps
    save(dst, d, binary)


def collisions(src, samples):
    """Check the exported triangles, including subframes interpolated by a viewer."""
    if samples < 1:
        raise ValueError("Provide at least one sample")
    a, _ = subset(src, ("",))
    px = prop_scale(a, src.stem)
    use, faces = regions(a)
    hands = HandSurfaces(a)

    def mesh(n):
        p = a.a.meshes[a.nodes[a.names[n]].mesh].primitives[0]
        return a.get(p.attributes.POSITION), a.get(p.indices).reshape(-1, 3)

    cloth = ("Town hood", "Open cape", "Fastened cape")
    if "Mantle fold" in a.names:
        cloth += ("Mantle fold",)
    gear = ("Upper string", "Lower string", "Arrow", "Bow")
    meshes = {n: mesh(n) for n in cloth + gear}
    for c in a.a.animations:
        tr = tracks_for(a, c)
        if c.name not in CLIPS and not field_shot(c, tr):
            bow = "Bow" in c.name
            side = "Left" if bow else "Right"
            key = side + "Curl1", "rotation"
            if key not in tr:
                continue
            closed = Rotation.from_quat(tr[key]).magnitude() > 0.46
            if not closed.any():
                continue
            w = world_matrices(a, sample_tracks(a, c, tr, samples))
            for k, count in hands.intersections(w, px):
                yield c.name, k, "gloves", count
            weapon = "Bow" if bow else "Sword"
            idx = np.r_[
                np.flatnonzero(closed) * samples, held_intervals(closed, samples)
            ]
            delta = (
                w[idx, a.names[side + "Grasp"], :3, 3] - w[idx, a.names[weapon], :3, 3]
            )
            if bow:
                steps = a.a.asset.extras.get("playbackSubdivisions", 1)
                delta -= limb_offset(
                    w[idx, a.names["Bow"]], c.name, idx / (steps * samples)
                )
            gap = np.linalg.norm(delta, axis=1) * px
            if gap.max() > 0.5:
                yield c.name, idx[gap.argmax()], weapon, gap.max()
            continue
        w = world_matrices(a, sample_tracks(a, c, tr, samples))[:-1]
        for k, part in arrow_collisions(a, w, px):
            yield c.name, k, "Arrow", part
        if field_shot(c, tr):
            for k, count in hands.intersections(w, px):
                yield c.name, k, "gloves", count
            for side, node in (("Left", "Bow"), ("Right", "Arrow")):
                visible = w[:, a.names[node], :3, :3].any(axis=(1, 2))
                if node == "Arrow" and c.name.startswith(SHOT):
                    visible[1:] = False
                delta = (
                    w[:, a.names[side + "Grasp"], :3, 3] - w[:, a.names[node], :3, 3]
                )
                gap = np.linalg.norm(delta, axis=1) * px * visible
                if gap.max() > 0.5:
                    yield c.name, gap.argmax(), node, gap.max()
            continue
        for k, m in enumerate(w):
            M = (m[a.ids] @ a.inv)[:, :3]
            v = np.einsum("vijk,vi,vk->vj", M[a.j[use]], a.w[use], a.coords[use])
            bodies = {s: v[f] for s, f in zip(("Left", "Right"), faces, strict=True)}
            for n in gear:
                S = m[a.names[n]]
                if not S[:3, :3].any():
                    continue
                u, g = meshes[n]
                bodies[n] = (u @ S[:3, :3].T + S[:3, 3])[g]
            for name in cloth:
                H = m[a.names[name]]
                if not H[:3, :3].any():
                    continue
                u, f = meshes[name]
                surface = (u @ H[:3, :3].T + H[:3, 3])[f]
                lo = surface.min(1)
                hi = surface.max(1)
                for other, tri in bodies.items():
                    near = ((hi >= tri.min((0, 1))) & (lo <= tri.max((0, 1)))).all(1)
                    if near.any() and mesh_contacts(tri * px, surface[near] * px):
                        yield c.name, k, name, other


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("src", type=Path)
    p.add_argument("dst", type=Path)
    p.add_argument("--steps", type=int, default=12)
    p.add_argument("--samples", type=int, default=3)
    args = p.parse_args()
    export(args.src, args.dst, args.steps)
    hits = list(collisions(args.dst, args.samples))
    if hits:
        raise ValueError(hits[:12])
