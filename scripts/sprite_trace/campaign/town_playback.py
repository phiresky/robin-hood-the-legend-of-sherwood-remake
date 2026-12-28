"""Export and check RobinTown's hooded archery between native sprite frames."""

import argparse
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

from archer_contacts import LOAD, SHOT, UNLOAD, palm_positions
from archer_playback import arrow_collisions
from carryfit import subset
from halberd import prop_scale
from hand_intersections import contacts as mesh_contacts
from hand_intersections import regions
from reconstruct_bow import _axes, _put
from repair_cast import append_track, save, tracks_for
from stock_playback import sample_tracks, world_matrices, write_samples
from town_archery import CLIPS
from town_contacts import REST


def dense(a, c, tr, px, steps):
    d = sample_tracks(a, c, tr, steps)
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
            if node.startswith("Left") or node == "Bow":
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
                        @ (REST * factor + np.array([-2.4, 3.8, 0]) * (1 - factor))
                        / px
                    )
                    d["Arrow", "rotation"][i] = _axes(target - draw, up)
                    nock = rest + (draw - rest) * factor
                elif u > 2:
                    # Carry the shaft around the outside of the hood.
                    v = Rotation.from_quat(d["Arrow", "rotation"][i]).apply(
                        [0.0, 1.0, 0.0]
                    )
                    v[0] -= np.sin(np.pi * (u - 2)) * 0.7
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
        if c.name not in CLIPS:
            continue
        n = len(c.extras["frames"])
        if n == 1:
            continue
        tr = tracks_for(a, c)
        work = dense(a, c, tr, px, steps)
        idx = np.r_[np.arange((n - 1) * steps + 1), n * steps]
        write_samples(a, d, binary, c, docs[c.name], work, idx, steps)
        # Pin hidden transforms so interpolation cannot drag a still-visible limb through the hood.
        if c.name in ("TransitionUnequipBowAnonymous", "TransitionUnloadBowAnonymous"):
            last, gear = (
                (4, ("Bow", "Upper string", "Lower string"))
                if c.name.startswith("TransitionUnequip")
                else (3, ("Arrow",))
            )
            for node in gear:
                for kind in ("rotation", "translation"):
                    vals = work[node, kind][idx].astype("<f4")
                    vals[last * steps :] = vals[last * steps - 1]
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

    def mesh(n):
        p = a.a.meshes[a.nodes[a.names[n]].mesh].primitives[0]
        return a.get(p.attributes.POSITION), a.get(p.indices).reshape(-1, 3)

    cloth = ("Town hood", "Open cape", "Fastened cape")
    gear = ("Upper string", "Lower string", "Arrow", "Bow")
    meshes = {n: mesh(n) for n in cloth + gear}
    for c in a.a.animations:
        if c.name not in CLIPS:
            continue
        tr = tracks_for(a, c)
        w = world_matrices(a, sample_tracks(a, c, tr, samples))[:-1]
        for k, part in arrow_collisions(a, w, px):
            yield c.name, k, "Arrow", part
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
