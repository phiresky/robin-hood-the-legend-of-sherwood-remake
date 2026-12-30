"""Refit the seven existing officer mantle panels after the arm and foot passes.

Supply a directory of completed GLBs and the untouched orange uniform as the
cutting pattern. Only cloth animations and the two small stitches under the
skirt change. Existing vertices, sample clocks and textures are preserved.
"""

import argparse
from itertools import pairwise
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

import numpy as np
from scipy import sparse
from scipy.spatial import cKDTree
from scipy.spatial.transform import Rotation, Slerp

from batches import height, reference_height
from carryfit import subset
from cast_export import export, game_keys
from leg_posture import leg_tracks
from marian_cloak_mesh import check_closed, trails
from officer_cloak import (
    filter_keys,
    mix,
    pattern,
    pitch,
    positions,
    sampler,
    smooth,
    turns,
)
from officer_poses import aliases
from repair_cast import append_track, save, validate
from restore_body import compile_views
from stock_playback import world_matrices

BANKS = tuple(f"Officer{i:02}" for i in range(2, 6))


def close_loops(a, d, px, panels, reference):
    """Unpin the mantle from the skirt at the two accidental waist stitches."""
    v, uv, original, (u, cut, border) = reference
    if not (np.array_equal(a.v[: len(v)], v) and np.array_equal(a.uv[: len(v)], uv)):
        raise ValueError("Body and cloak pattern must share positions and UVs")
    p = d["meshes"][0]["primitives"][0]
    attrs = {k: a.get(i).copy() for k, i in p["attributes"].items()}
    f = a.faces.copy()
    initial = f[: len(original)]
    if not np.array_equal(a.v[initial], v[original]):
        raise ValueError("Panel order differs from intact mantle")
    cape = np.zeros(len(a.v), bool)
    cape[initial[cut]] = True
    # Fixed UV twins along a fused seam already have separate vertex indices.
    body = np.zeros(len(cape), bool)
    body[initial[~cut]] = True
    _, *lower = trails(border)
    if sorted(map(len, lower)) != [3, 4] or any(
        np.max(u[loop, 1]) >= 27.0 for loop in lower
    ):
        raise ValueError("Unexpected seams at the lower back")
    flat = np.unique(v, axis=0)
    caps = []
    for loop in lower:
        for index, section in enumerate((body, cape)):
            rim = []
            for point in flat[loop]:
                match = (a.v == point).all(1) & section
                rim.append(np.flatnonzero(match)[0])
            if index:
                rim.reverse()
            caps.extend([[rim[0], x, y] for x, y in pairwise(rim[1:])])
    if len(f) != 58824:
        raise ValueError("Expected the officer pose pass with the original skirt joins")
    f = np.vstack([f, np.asarray(caps, dtype=f.dtype)])

    # Replace the mixed cloth/leg influences only near those two connections.
    # The mantle follows its panel heights, the skirt borrows nearby leg weights.
    xyz = a.v * px
    near = np.linalg.norm(xyz - [2.1, 22.7, -4.7], axis=1) < 4.5
    if (near & body & cape).any():
        raise ValueError("Expected disjoint UV twins")
    J = attrs["JOINTS_0"]
    W = attrs["WEIGHTS_0"]
    amount = (W * np.isin(J, panels)).sum(1)
    cloth = cape & near
    skin = np.zeros((len(a.v), len(a.ids)))
    np.add.at(skin, (np.arange(len(J))[:, None], J), W)
    t = np.interp(-xyz[cloth, 1], -positions, np.arange(len(panels)))
    skin[cloth] = 0.0
    skin[np.ix_(cloth, panels)] = np.clip(
        1.0 - abs(t[:, None] - np.arange(len(panels))), 0.0, 1.0
    )
    changed = near & body & (amount > 0)
    normal = body & (amount == 0.0)
    dist, ids = cKDTree(xyz[normal]).query(xyz[changed], k=12)
    coeff = 1.0 / (0.02 + dist**2)
    skin[changed] = np.sum(skin[normal][ids] * coeff[:, :, None], axis=1)
    changed |= cloth
    keep = np.argsort(-skin[changed], axis=1, kind="stable")[:, :4]
    used = np.take_along_axis(skin[changed], keep, axis=1)
    J[changed] = np.where(used > 0, keep, 0)
    W[changed] = used / used.sum(1, keepdims=True)
    check_closed(attrs, f)
    edits = {}
    for i, val in [
        (p["indices"], f.reshape(-1, 1)),
        (p["attributes"]["JOINTS_0"], J),
        (p["attributes"]["WEIGHTS_0"], W),
    ]:
        acc = d["accessors"][i]
        view = acc["bufferView"]
        if view in edits or d["bufferViews"][view].get("byteStride"):
            raise ValueError("Expected separate tightly packed attributes")
        acc["count"] = len(val)
        acc["byteOffset"] = 0
        edits[view] = val.tobytes()
        for key, fn in [("min", np.min), ("max", np.max)]:
            if key in acc:
                acc[key] = fn(val, axis=0).tolist()
    data = compile_views(SimpleNamespace(doc=d, view=a.view), edits)
    return data, attrs, cape


def resting(a, px, w, bind, panels, points, act, q):
    """Gravity-oriented hem clearance plus an allowance for momentum."""
    T = w[:, a.names["Spine01"]] @ np.linalg.inv(bind[a.names["Spine01"]])
    H = w[:, a.names["Hips"]] @ np.linalg.inv(bind[a.names["Hips"]])
    R = T[:, :3, 2] * 0.7 + H[:, :3, 2] * 0.3
    R[:, 1] = 0.0
    # A fully supine torso can point straight up. Its projected heading is
    # undefined, and the zero gravity blend keeps the existing drape there.
    R[np.linalg.norm(R, axis=1) < 1e-6] = [0.0, 0.0, 1.0]
    R /= np.linalg.norm(R, axis=1)[:, None]
    U = np.tile([0.0, 1.0, 0.0], (len(w), 1))
    basis = np.stack([np.cross(U, R), U, R], 2)
    O = H[:, :3, 3] * px + H[:, :3, :3] @ np.array([0.22, 34.0, 2.5])
    center = np.column_stack(
        [np.full(len(panels), 0.22), positions, np.full(len(panels), -6.0)]
    )
    c = q[:, :, :3, 3] * px + (q[:, :, :3, :3] @ center[None, :, :, None])[..., 0]
    G = q.copy()
    # Vertical by default, broaden trailing arc with running speed.
    strength = smooth((T[:, 1, 1] - 0.23) / 0.51) * smooth((H[:, 1, 1] - 0.19) / 0.49)
    if strength.max() < 1.0e-4:
        return G
    fall = (34.0 - positions).clip(0.0)
    speed = 0.04
    if "Walking" in act:
        speed = 0.09
    if "Running" in act:
        speed = 0.41
    if "Climbing" in act:
        speed = 0.0
    local = (points - O[:, None]) @ basis
    x, y, z = local.transpose(2, 0, 1)
    needed = np.where(abs(x) < 13.0, 1.62 + 0.025 * x * x - z, -20.0)
    y0 = c[:, :, 1] - O[:, None, 1]
    near = np.maximum(np.abs(y0[:, :, None] - y[:, None, :]) - 2.25, 0.0)
    clearance = (needed[:, None, :] - 0.84 * near).max(2)
    desired = 8.15 + speed * fall
    safe = np.maximum(desired, clearance)
    safe = np.maximum(safe, np.maximum.accumulate(safe, axis=1) - 1.0)
    depth = (c - O[:, None]) @ basis
    shift = -safe - depth[:, :, 2]
    shift[:, 0] *= 0.12
    shift[:, 1] *= 0.72
    # Pull an exaggerated flare back under the shoulders. Preserve extended running fabric.
    delta = (shift.clip(-2.0, 15.0))[:, :, None] * R[:, None]
    target = c + delta
    # Preserve length where the fabric would otherwise collapse.
    for j in range(2, len(positions)):
        span = positions[j - 1] - positions[j]
        dy = target[:, j - 1, 1] - target[:, j, 1]
        dz = safe[:, j] - safe[:, j - 1]
        extend = np.sqrt(np.maximum(0.0, span * span - dz * dz)) - dy
        target[:, j, 1] -= np.clip(extend, -0.25, 1.25) * 0.66
    free = "Climbing" in act
    if not free:
        # Fold the lower edge when seated. Terminal ring radius ~3.2px.
        for j in range(3, len(positions)):
            target[:, j, 1] = np.maximum(target[:, j, 1], 3.7)
        fold = smooth((28.0 - O[:, 1]) / 10.0)
        target[:, 5] += R * (0.9 * fold)[:, None]
        target[:, 6] -= R * (1.9 * fold)[:, None]
    # Turn lower cloth towards the local tangent.
    for j in range(len(positions)):
        k = max(1, j - 1)
        t = min(len(positions) - 1, j + 1)
        if j > 1:
            tangent = target[:, k] - target[:, t]
            theta = np.arctan2(
                np.sum(tangent * R, axis=1), np.maximum(2.0, tangent[:, 1])
            )
            rot = basis @ pitch(theta)
            G[:, j, :3, :3] = mix(
                q[:, j, :3, :3], rot, strength * (0.64 if j < 4 else 0.8)
            )
        new = c[:, j] + (target[:, j] - c[:, j]) * strength[:, None]
        G[:, j, :3, 3] = (new - G[:, j, :3, :3] @ center[j]) / px
    return G


def flight(w, g, act, px, panels):
    """Lift the hem along the line measured in opposing side views.

    Positions are the rear z and height y in sprite pixels. Each distinct
    running pose is held for two native keys. Pin the shoulders and let the
    intervening fabric sag along the path to the moving lower edge.
    """
    running = np.array(
        [
            [-32, 22],
            [-33, 24],
            [-34, 25],
            [-35, 27],
            [-35, 29],
            [-34, 29],
            [-34, 31],
            [-34, 31],
            [-34, 31],
            [-34, 31],
            [-34, 30],
            [-34, 29],
            [-34, 28],
            [-34, 27],
            [-34, 24],
            [-32, 22],
        ],
        dtype=float,
    )
    if act == "RunningUpright":
        trail = np.repeat(running, 2, axis=0)
        blend = np.ones(32)
    elif act.startswith("TransitionRunning") and "Waiting" in act:
        trail = np.array(
            [[-32, 17], [-27, 13], [-20, 6], [-14, 5], [-13, 5], [-13, 6], [-9, 7]],
            float,
        )
        blend = np.array([1.0, 1.0, 0.8, 0.5, 0.3, 0.2, 0.0])
    elif act.startswith("TransitionRunning") and "Walking" in act:
        trail = np.array([[-24, 14], [-16, 8], [-8, 10]], float)
        blend = np.array([1.0, 0.75, 0.0])
    elif act.startswith("Transition") and "Running" in act:
        trail = np.array([[-9, 8], [-21, 10]], float)
        blend = np.array([0.0, 1.0])
    else:
        return g
    if len(w) != len(trail) + 1:
        raise ValueError(f"Unexpected number of running poses in {act}")
    x = np.arange(len(w)) % len(trail)
    x[-1] = 0 if act == "RunningUpright" else len(trail) - 1
    trail = trail[x]
    blend = blend[x]
    center = np.column_stack(
        [np.full(len(panels), 0.22), positions, np.full(len(panels), -6.0)]
    )
    c = g[:, :, :3, 3] * px + (g[:, :, :3, :3] @ center[None, :, :, None])[..., 0]
    start = c[:, 0]
    end = start.copy()
    end[:, [2, 1]] = trail
    end[:, 0] = c[:, -1, 0] * 0.5 + start[:, 0] * 0.5
    output = g.copy()
    s = ((39.0 - positions) / 34.0)[None, :, None]
    slip = np.sin(np.pi * s)
    curve = (
        start[:, None] + (end - start)[:, None] * s + slip * np.array([0.0, -2.25, 1.8])
    )
    tangent = (
        start[:, None]
        - end[:, None]
        - np.pi * np.cos(np.pi * s) * np.array([0.0, -2.25, 1.8])
    )
    Y = tangent / np.linalg.norm(tangent, axis=2, keepdims=True)
    Z = np.cross(np.array([1.0, 0.0, 0.0]), Y)
    Z /= np.linalg.norm(Z, axis=2, keepdims=True)
    turns = np.stack([np.cross(Y, Z), Y, Z], axis=3)
    for j in range(len(positions)):
        factor = blend * (0.16 if j == 0 else 0.7 if j == 1 else 1.0)
        output[:, j, :3, :3] = mix(g[:, j, :3, :3], turns[:, j], factor)
        target = c[:, j] + (curve[:, j] - c[:, j]) * blend[:, None]
        output[:, j, :3, 3] = (target - output[:, j, :3, :3] @ center[j]) / px
    return output


def shelter(a, w, g, px, c, angles, front):
    """Estimate a smooth initial turn of the skirt around the left-side sheath."""
    case = w[:, a.names["Scabbard"]]
    line = (
        case[:, None, :3, 3] * px
        - case[:, None, :3, 1] * np.linspace(1.0, 24.75, 22)[None, :, None]
    )
    need = np.zeros((len(w), len(positions)))
    for j, h in enumerate(positions):
        matrix = g[:, j]
        locations = (line - matrix[:, None, :3, 3] * px) @ matrix[:, :3, :3]
        x, y, z = locations.transpose(2, 0, 1)
        thick = np.interp(x, angles, front[j], left=-80.0, right=-80.0)
        clearance = thick + 1.58 - z - 1.05 * np.maximum(0.0, np.abs(y - h) - 2.25)
        dx = (clearance / np.maximum(x + 5.0, 8.5)).max(1)
        need[:, j] = dx.clip(0.0, 0.33)
    enabled = np.linalg.norm(case[:, :3, 1], axis=1) > 0.1
    need *= enabled[:, None]
    need[:, 0] *= 0.1
    need[:, 1] *= 0.56
    for _ in range(2):
        need[:, 1:] = np.maximum(need[:, 1:], need[:, :-1] - 0.085)
        need[:, :-1] = np.maximum(need[:, :-1], need[:, 1:] - 0.085)
    for j in range(len(positions)):
        angle = need[:, j] * 0.55 + 0.45 * filter_keys(need[:, j], c)
        yrot = Rotation.from_rotvec(
            np.column_stack([np.zeros(len(w)), angle, np.zeros(len(w))])
        ).as_matrix()
        prior = g[:, j, :3, :3].copy()
        g[:, j, :3, :3] = prior @ yrot
        g[:, j, :3, 3] += (prior - g[:, j, :3, :3]) @ np.array([-5.0, 0.0, -5.3]) / px
    return g


def line_profile(points):
    """Sample the inside of the mantle at the height of each cloth panel."""
    grid = np.arange(1.0, 18.0, 0.25)
    x, y, z = points.T
    result = []
    for h in positions:
        result.append(
            [
                np.max(z[(abs(y - h) < 3.0) & (abs(x - t) < 1.1)], initial=-70.0)
                for t in grid
            ]
        )
    return grid, np.array(result)


def fabric(a, attrs, panels, px):
    """Sample the deformed cloth so the hem can clear the floor and scabbard."""
    J = attrs["JOINTS_0"]
    W = attrs["WEIGHTS_0"]
    points = attrs["POSITION"]
    masked = (W * np.isin(J, panels)).sum(1) > 0.88
    valid = np.flatnonzero(masked & (points[:, 1] * px < 35.5))
    ids = valid[np.unique(points[valid], axis=0, return_index=True)[1]]
    p = np.column_stack([points[ids], np.ones(len(ids))])
    graph = sparse.coo_matrix(
        (
            (p[:, None, :] * W[ids, :, None]).ravel(),
            (
                np.repeat(np.arange(len(ids)), 16),
                (4 * J[ids, :, None].astype(int) + np.arange(4)[None, None, :]).ravel(),
            ),
        ),
        shape=(len(ids), len(a.ids) * 4),
    ).tocsr()
    h = points[ids, 1] * px
    near = np.argmin(abs(h[:, None] - positions), axis=1)

    def projector(w, mat):
        skin = w[:, a.ids] @ a.inv
        skin[:, panels] = mat
        v = graph @ skin[:, :, :3, :].transpose(1, 3, 0, 2).reshape(len(a.ids) * 4, -1)
        return v.reshape(len(ids), len(w), 3).transpose(1, 0, 2) * px

    return projector, near


def enforce(a, w, mat, px, c, body, project):
    """Clear the sampled cloth surface on the sword side and gather at the floor."""
    view, near = project
    case = w[:, a.names["Scabbard"]]
    enabled = np.linalg.norm(case[:, :3, 1], axis=1) > 0.2
    floor = np.minimum(0.0, body[:, :, 1].min(1))
    # Work in the local case frame. The closest clearance direction is
    # perpendicular to the blade and away from the back of the wearer.
    for _ in range(2):
        v = view(w, mat)
        q = (v - case[:, None, :3, 3] * px) @ case[:, :3, :3]
        x, y, z = q.transpose(2, 0, 1)
        n = (-mat[:, :, :3, 2]) @ case[:, :3, :3]
        dx = n[:, :, 0][:, near] / 1.18
        dz = n[:, :, 2][:, near] / 0.92
        length = np.maximum(0.25, np.hypot(dx, dz))
        forward = (x * dx / 1.18 + z * dz / 0.92) / length
        side = (x * dz / 1.18 - z * dx / 0.92) / length
        penetration = (np.sqrt(np.maximum(0.0, 1.4 - side**2)) - forward) / length
        active = (
            enabled[:, None]
            & (abs(side) < 1.17)
            & (forward > -3.5)
            & (y < 0.3)
            & (y > -25.1)
        )
        delta = np.where(active, penetration, 0.0).clip(0.0, 2.8)
        delta = np.column_stack(
            [
                np.max(delta[:, near == j], axis=1, initial=0.0)
                for j in range(len(positions))
            ]
        )
        for j in range(1, len(positions)):
            delta[:, j] = np.maximum(delta[:, j], delta[:, j - 1] * 0.6)
        for j in range(len(positions) - 2, -1, -1):
            delta[:, j] = np.maximum(delta[:, j], delta[:, j + 1] * 0.6)
        for j in range(1, len(positions)):
            bias = np.maximum(delta[:, j] * 0.85, filter_keys(delta[:, j], c))
            bias *= min(1.0, 0.5 * j)
            # Turn about the opposite side so that only the occupied edge folds away.
            angle = bias / 22.0
            turn = Rotation.from_rotvec(
                np.column_stack([np.zeros(len(w)), angle, np.zeros(len(w))])
            ).as_matrix()
            prior = mat[:, j, :3, :3].copy()
            mat[:, j, :3, :3] = prior @ turn
            mat[:, j, :3, 3] += (
                (prior - mat[:, j, :3, :3]) @ np.array([-9.0, 0.0, -5.3]) / px
            )
    v = view(w, mat)
    under = (floor[:, None] + 0.1 - v[:, :, 1]).clip(0.0, 6.0)
    lift = np.column_stack(
        [
            np.max(under[:, near == j], axis=1, initial=0.0)
            for j in range(len(positions))
        ]
    )
    for step in (range(1, len(positions)), range(len(positions) - 2, -1, -1)):
        direction = step.step
        for j in step:
            lift[:, j] = np.maximum(lift[:, j], lift[:, j - direction] * 0.69)
    for j in range(1, len(positions)):
        adjust = np.maximum(lift[:, j], filter_keys(lift[:, j], c))
        mat[:, j, 1, 3] += adjust * min(1.0, 0.5 * j) / px
    return mat


def samples(m, clock, native):
    """Interpolate panel channels on the existing display clock."""
    q = Rotation.from_matrix(m[:, :3, :3]).as_quat()
    p = m[:, :3, 3]
    if len(clock) == len(native):
        return q, p
    times = clock[native]
    p = np.column_stack([np.interp(clock, times, axis) for axis in p.T])
    q = Slerp(times, Rotation.from_quat(q))(clock).as_quat()
    return q, p


def redrape(src, dst, intact, reference=None):
    """Refit one caped model without changing its non-cloth animation data."""
    if dst.resolve() in (src.resolve(), intact.resolve()):
        raise ValueError("Preserve the motion source")
    if src.stem not in BANKS:
        raise ValueError("Expected a caped officer")
    a, d = subset(src, ())
    px = height(src.stem) / reference_height(a.a.asset.extras, np.ptp(a.v[:, 1]))
    if reference is None:
        reference = pattern(intact, px)
    panels = [i for i, j in enumerate(a.ids) if "Cape" in a.nodes[j].name]
    if len(panels) != len(positions):
        raise ValueError("Expected seven panel joints")
    root = a.names["Hips"]
    bind = a.transforms()
    data, attrs, cape = close_loops(a, d, px, panels, reference)
    sample = sampler(a, attrs, cape, px)
    project = fabric(a, attrs, panels, px)
    profile = line_profile(attrs["POSITION"][cape] * px)
    keyed = {}
    clocks = {}
    for c in d["animations"]:
        act = c["name"]
        times = a.get(c["samplers"][0]["input"]).ravel()
        native = game_keys(c["extras"], times)
        clocks[act] = (times, native)
        tr = {k: v[native] for k, v in leg_tracks(a, c).items()}
        w = world_matrices(a, tr)
        points, hem = sample(w)
        g0 = np.stack(list(turns(a, c, w, bind, px, (points, hem))), axis=1)
        g = resting(a, px, w, bind, panels, points, act, g0)
        g = flight(w, g, act, px, panels)
        g = shelter(a, w, g, px, c, *profile)
        g = enforce(a, w, g, px, c, points, project)
        keyed[act] = np.linalg.solve(w[:, None, root], g @ bind[root])
    for (name, k), dest in aliases(src.stem, d):
        for target, j in dest:
            keyed[target][j] = keyed[name][k]
    for c in d["animations"]:
        act = c["name"]
        clock, native = clocks[act]
        row = keyed[act]
        loop = c["extras"]["loop"]
        row[-1] = row[0 if loop else -2]
        for j, index in enumerate(panels):
            values = samples(row[:, j], clock, native)
            for path, val in zip(("rotation", "translation"), values, strict=True):
                append_track(
                    d,
                    data,
                    c,
                    (a.ids[index], path),
                    validate(val, path, len(clock) - 1, loop),
                )
    dst.parent.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(dir=dst.parent) as tmp:
        staged = Path(tmp) / dst.name
        save(staged, d, data)
        export(staged, dst)
    return reference


def build(src, out, intact, only=None):
    reference = None
    for name in only or BANKS:
        path = src / (name + ".glb")
        reference = redrape(path, out / path.name, intact, reference)
        print(name, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--intact", type=Path, default=Path("../Officer02.glb"))
    parser.add_argument("--only", nargs="+", choices=BANKS)
    build(**vars(parser.parse_args()))
