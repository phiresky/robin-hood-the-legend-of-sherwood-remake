"""Repair Lady Marian's cloak and gown on the restored, intact body.

Run from output/cast with the repository and this directory on PYTHONPATH.
Use restore_body.py --original-skin first to recover the uncut costume.
This pass needs the installed 16-view sprite references used by SpriteTrace.
It only adds animation channels for the new cloth and boot joints.
"""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

import marian_cloak_fit as reference
import numpy as np
from carryfit import subset
from marian_cloak_mesh import BODY, BOOT, CAPE, LINING, SLEEVE, check_closed, make, unit
from repair_cast import append_track, save, tracks_for, validate
from restore_body import compile_views
from scipy import sparse
from scipy.ndimage import gaussian_filter1d, maximum_filter1d
from scipy.spatial import cKDTree
from scipy.spatial.transform import Rotation
from stock_playback import world_matrices

# Two lateral controls per ring allow a changing stride width without scaling bones.
levels = np.array([reference.PIN[1], 0.924, 0.695, 0.455, 0.198, 0.068])
cape_names = ["Cloak" + str(i) for i in range(len(levels))]

ring_heights = np.array([0.10, 0.195, 0.27, 0.39, 0.552, 0.685, 0.803, 0.935, 1.036])
dress_names = [
    "Gown" + s + str(i) for i in range(len(ring_heights)) for s in ("Left", "Right")
]
parents = {**{s: "Spine02" for s in cape_names}, **{s: "Hips" for s in dress_names}}
parents.update({"Mantle" + s: "Spine02" for s in ("Left", "Right")})
parents.update({"Boot" + s: s + "Leg" for s in ("Left", "Right")})


def smooth(x):
    x = np.clip(x, 0, 1)
    return x * x * (3 - 2 * x)


def weights(a, attrs, labels, faces):
    """Keep the old head, hand and toe rig. Split materials at each new seam."""
    pos = attrs["POSITION"]
    x, y, z = pos.T
    N = len(x)
    names = [a.nodes[i].name for i in a.ids] + list(parents)
    J = {n: i for i, n in enumerate(names)}
    w = np.zeros((N, len(names)))
    for k in range(4):
        w[np.arange(N), attrs["JOINTS_0"][:, k]] += attrs["WEIGHTS_0"][:, k]
    out = np.zeros_like(w)
    # A vertex seam split at the cloak binding cannot carry elbow weights.
    _, i, j = np.unique(pos, axis=0, return_index=True, return_inverse=True)
    w = w[i[j.ravel()]]
    missing = w.sum(1) < 0.01
    _, near = cKDTree(a.v).query(pos[missing])
    w[missing] = w[near]
    amount = smooth((y - 1.165) / 0.12)
    amount[(labels == BOOT)] = 0
    for i, name in enumerate(cape_names):
        out[:, J[name]] = (
            np.interp(y, levels[::-1], np.eye(len(levels))[i, ::-1])
            * (labels == CAPE)
            * np.clip((1.12 - y) / 0.07, 0, 1)
        )
    body = labels != CAPE

    blend = smooth((1.12 - y) / 0.084)
    for k in range(len(ring_heights)):
        weight = np.interp(y, ring_heights, np.eye(len(ring_heights))[k]) * body * blend
        left = np.clip(0.5 + x / 0.46, 0, 1)
        out[:, J[dress_names[2 * k]]] = weight * left
        out[:, J[dress_names[2 * k + 1]]] = weight * (1 - left)
    out[:, J["Spine02"]] = np.maximum(0, 1 - out.sum(1))
    out = w * amount[:, None] + out * (1 - amount[:, None])

    bind_pose = a.transforms()
    for s, sign in [("Left", 1), ("Right", -1)]:
        sel = (labels == SLEEVE) & (x * sign > 0)
        arm = bind_pose[a.names[s + "Arm"], :3, 3]
        elbow = bind_pose[a.names[s + "ForeArm"], :3, 3]
        axis = unit(arm - elbow)
        height = (pos[sel] - elbow) @ axis
        blend = smooth((height + 0.047) / 0.105)
        hand = w[sel, J[s + "Hand"]]
        sleeve = np.zeros_like(out[sel])
        sleeve[:, J[s + "Arm"]] = blend
        sleeve[:, J[s + "ForeArm"]] = (1 - hand) * (1 - blend)
        sleeve[:, J[s + "Hand"]] = hand * (1 - blend)
        q = smooth((y[sel] - 1.205) / 0.057)[:, None]
        out[sel] = (1 - q) * sleeve + q * out[sel]
    for s, sign in [("Left", 1), ("Right", -1)]:
        sel = (labels == BOOT) & (x * sign > 0)
        out[sel] = 0
        calf = smooth((y[sel] - 0.115) / 0.112)
        toe = w[sel, J[s + "ToeBase"]] * smooth((0.14 - y[sel]) / 0.05)
        out[sel, J[s + "ToeBase"]] = toe * (1 - calf)
        out[sel, J[s + "Foot"]] = (1 - toe) * (1 - calf)
        out[sel, J["Boot" + s]] = calf

    area = (
        smooth((np.abs(x) - 0.042) / 0.14)
        * smooth((y - 0.72) / 0.39)
        * smooth((1.282 - y) / 0.099)
    )
    area *= smooth((0.142 - z) / 0.08)
    area *= (labels == CAPE) | ((labels != SLEEVE) & (y >= 1.12)) | (y >= 1.262)
    for name, f in [("Left", 1), ("Right", -1)]:
        sel = (x * f > 0) & (area > 0)
        out[sel] *= 1 - area[sel, None]
        out[sel, J["Mantle" + name]] = area[sel]

    # Diffuse across sewn edges only. The lining can touch the gown in the
    # bind pose and still be free to slide past it during movement.
    _, src, iv = np.unique(
        np.column_stack([pos, out]), axis=0, return_index=True, return_inverse=True
    )
    iv = iv.ravel()
    e = iv[faces].ravel()
    dst = np.roll(iv[faces], 1, 1).ravel()
    dist = np.linalg.norm(pos[src[e]] - pos[src[dst]], axis=1)
    raw = sparse.coo_matrix(
        (1.0 / np.maximum(0.002, dist) ** 1.56, (e, dst)), shape=(len(src),) * 2
    ).tocsr()
    M = sparse.diags(1.0 / np.maximum(1, raw.sum(axis=1).A.ravel())) @ raw
    amount = (smooth((y[src] - 0.94) / 0.136) * smooth((1.481 - y[src]) / 0.129))[
        :, None
    ]
    orig = out[src]
    copy = orig
    for _ in range(9):
        copy = orig * (1 - 0.91 * amount) + amount * 0.91 * (
            0.19 * copy + 0.81 * (M @ copy)
        )
    out = copy[iv]
    j = np.argsort(-out, axis=1, kind="stable")[:, :4]
    w = np.take_along_axis(out, j, axis=1)
    if w.sum(1).min() <= 0.65:
        raise ValueError("Insufficient skin support under the costume")
    w /= w.sum(1, keepdims=True)
    j[w < 1.0e-6] = 0
    w[w < 1.0e-6] = 0
    w /= w.sum(1, keepdims=True)
    attrs["JOINTS_0"] = j.astype("u1")
    attrs["WEIGHTS_0"] = w.astype("<f4")


def bind(a, d, attrs, f):
    """Start each helper at its parent's bind pose and reuse its inverse bind."""
    p = d["meshes"][0]["primitives"][0]
    skin = d["skins"][0]
    inv = list(a.get(skin["inverseBindMatrices"]))
    helpers = {}
    for name, parent in parents.items():
        pid = a.names[parent]
        node = len(d["nodes"])
        d["nodes"].append({"name": name})
        d["nodes"][pid].setdefault("children", []).append(node)
        skin["joints"].append(node)
        inv.append(inv[a.ids.index(pid)])
        helpers[name] = node
    edits = {}

    def update(index, values):
        ac = d["accessors"][index]
        view = ac["bufferView"]
        if view in edits or d["bufferViews"][view].get("byteStride"):
            raise ValueError("Expected separate, tightly packed body attributes")
        ac.update(count=len(values), byteOffset=0)
        edits[view] = values.tobytes()
        for key, fun in [("min", np.min), ("max", np.max)]:
            if key in ac:
                ac[key] = fun(values, axis=0).tolist()

    update(skin["inverseBindMatrices"], np.array(inv))
    for k, z in attrs.items():
        update(p["attributes"][k], z)
    if f.max() > np.iinfo(a.faces.dtype).max:
        raise ValueError("Expanded body exceeds its index buffer format")
    update(p["indices"], f.astype(a.faces.dtype).reshape(-1, 1))
    return compile_views(SimpleNamespace(doc=d, view=a.view), edits), helpers


def trans(R, point, anchor):
    v = np.tile(np.eye(4), (len(R), 1, 1))
    v[:, :3, :3] = R
    v[:, :3, 3] = point - R @ anchor
    return v


def cape_turns(a, clip, w, base, sample, verts):
    """Filter in spine-local space and integrate the tangent down the drape."""
    m = w[:, a.names["Spine02"]] @ np.linalg.inv(base[a.names["Spine02"]])
    pin = (m @ np.r_[reference.PIN, 1.0])[:, :3]
    R = Rotation.from_matrix(m[:, :3, :3])
    target = m[:, :3, :3].copy()
    if clip.name != "WaitingHidden":
        target[:-1] = reference.fit(
            clip.extras["actionId"], pin[:-1], target[:-1], verts
        )
        target[-1] = target[0 if clip.extras["loop"] else -2]
    arc = (R.inv() * Rotation.from_matrix(target)).as_rotvec()
    arc[:-1] = gaussian_filter1d(
        arc[:-1], 0.58, axis=0, mode="wrap" if clip.extras["loop"] else "nearest"
    )
    arc[-1] = arc[0 if clip.extras["loop"] else -2]
    arc /= np.maximum(1, np.linalg.norm(arc, axis=1, keepdims=True) / 1.31)
    # ensure clearance behind the folds over the spine
    erect = smooth((m[:, 1, 1] - 0.06) / 0.55)
    move = np.minimum(0.095, 0.064 * erect + 0.021)
    if clip.name.startswith(("Walking", "Running")):
        move += 0.033
    arc[:, 0] += move
    point = pin.copy()
    last = m[:, :3, :3]
    matrices = []
    centers = []
    for i in range(len(cape_names)):
        soft = np.array([0, 0.79, 1.15, 1.2, 1.19, 1.17])[i]
        aft = np.array([0, -0.015, -0.046, -0.024, 0.055, 0.12])[i]
        bend = arc * soft
        bend[:, 0] += aft * erect
        tilt = (R * Rotation.from_rotvec(bend)).as_matrix()
        if i:
            mid = (levels[i] - levels[i - 1]) * 0.5 * (tilt[:, :, 1] + last[:, :, 1])
            point = point + mid
        matrices.append(tilt)
        centers.append(point)
        last = tilt
    spread = matrices[-1][:, 1]
    pred = (
        centers[-1][:, 1] - 0.335 * np.abs(spread[:, 0]) - 0.135 * np.abs(spread[:, 2])
    )
    floor = np.clip(
        np.minimum(w[:, a.names["LeftFoot"], 1, 3], w[:, a.names["RightFoot"], 1, 3])
        - 0.116,
        -0.105,
        0,
    )
    lift = np.maximum(0, floor - pred)
    if "ClimbingLadder" in clip.name:
        lift[:] = 0
    output = []
    for i, point in enumerate(centers):
        t = (levels[0] - levels[i]) / (levels[0] - levels[-1])
        raised = point.copy()
        raised[:, 1] += lift * t**1.25
        output.append(raised)

    delta = need(sample, output, matrices)
    loop = clip.extras["loop"]
    shift = gaussian_filter1d(
        0.85 * delta + 0.28 * maximum_filter1d(delta, size=3, axis=1, mode="nearest"),
        0.66,
        axis=1,
        mode="nearest",
    )
    shift[:-1] = gaussian_filter1d(
        shift[:-1], 0.69, axis=0, mode="wrap" if loop else "nearest"
    )
    shift = np.maximum(shift, delta * 1.04) + 0.011
    shift = np.minimum(shift, [0.009, 0.070, 0.152, 0.219, 0.285, 0.293])
    shift[-1] = shift[0 if loop else -2]
    floor = np.clip(np.min(sample[:, :, 1], axis=1) - 0.087, -0.167, -0.037)
    surface = []
    for i in range(len(cape_names)):
        corrected = output[i] - matrices[i][:, :, 2] * shift[:, i, None]
        # Limit the hem dropping through the ground when she lies on her back.
        y = matrices[i][:, 1]
        radius = (
            np.abs(y[:, 0]) * (0.39 - 0.125 * levels[i])
            + np.maximum(0, y[:, 2]) * (0.146 - 0.101 * levels[i])
            + np.maximum(0, -y[:, 2]) * (0.138 - 0.062 * levels[i])
        )
        if "ClimbingLadder" not in clip.name:
            corrected[:, 1] += np.clip(
                floor + radius - corrected[:, 1],
                0,
                [0.01, 0.066, 0.132, 0.170, 0.225, 0.241][i],
            )
        surface.append(corrected)
    # A prone character may already extend below ground. Keep her cloak beneath the gown.
    clearance = need(sample, surface, matrices)
    for i, name in enumerate(cape_names):
        toward_ground = smooth((matrices[i][:, 1, 2] - 0.47) / 0.33)
        back = np.clip(clearance[:, i], 0, [0, 0.02, 0.05, 0.09, 0.13, 0.14][i]) * (
            1 - 0.64 * toward_ground
        )
        pushed = surface[i] - matrices[i][:, :, 2] * back[:, None]
        yield name, trans(matrices[i], pushed, np.array([0, levels[i], -0.065]))


def blend(a, b, t):
    return a + (b - a) * t


def between(a, b, t):
    x = Rotation.from_matrix(a)
    rot = (x.inv() * Rotation.from_matrix(b)).as_rotvec()
    return (x * Rotation.from_rotvec(t * rot)).as_matrix()


def dress_turns(a, w, base):
    """Drape through the knee and foot pairs without twisting during a roll."""
    hips = w[:, a.names["Hips"]] @ np.linalg.inv(base[a.names["Hips"]])
    hipR = hips[:, :3, :3]

    def pos(joint):
        return w[:, [a.names[s + joint] for s in ("Left", "Right")]][:, :, :3, 3]

    knee, foot = pos("Leg"), pos("Foot")
    body = (hips @ np.array([0, 1.036, 0.068, 1]))[:, :3]
    crouch = smooth(
        (0.755 - np.sum((body - foot.mean(1)) * hipR[:, :, 1], axis=1)) / 0.53
    )
    upright = unit(0.68 * hipR[:, :, 1] + 0.32 * unit((knee - foot).mean(1)))
    upright = unit(
        blend(
            upright,
            np.array([0.0, 1.0, 0.0]),
            0.72 * smooth((hipR[:, 1, 1] - 0.31) / 0.36)[:, None] * crouch[:, None],
        )
    )
    K = np.mean(knee, axis=1)
    P = np.mean(foot, axis=1)
    K += upright * (crouch * ((0.54 * body + 0.46 * P - K) * upright).sum(1))[:, None]
    P -= 0.012 * upright

    def ring(pair, height):
        # A positive local X component prevents flips where the feet cross.
        half = (pair[:, 0] - pair[:, 1]) * 0.5
        X = hipR[:, :, 0]
        ortho = half - np.sum(half * X, axis=1, keepdims=True) * X
        R = unit(
            ortho
            + X * np.maximum(0.104, 0.052 + np.sum(half * X, axis=1, keepdims=True))
        )
        F = unit(np.cross(R, upright))
        Y = unit(np.cross(F, R))
        U = np.stack([R, Y, F], axis=2)
        width = np.linalg.norm(half, axis=1)
        scale = np.clip((width + 0.095) / (0.21 if height < 0.4 else 0.18), 0.85, 1.72)
        return U, scale

    A, scaleK = ring(knee, 0.552)
    A = between(A, hipR, 0.15)

    samples = []
    for h in ring_heights:
        if h < 0.552:
            t = max(0.0, (h - 0.14) / 0.412)
            pair = blend(foot, knee, t)
            target = blend(P, K, t)
            M, width = ring(pair, h)
            # center close to underlying shin
            M = between(M, A, 0.07 * t)
            if h < 0.14:
                target += M[:, :, 1] * (h - 0.14)
            z = blend(0.043, 0.067, t)
        else:
            t = min(1.0, (h - 0.552) / (1.036 - 0.552))
            M = between(A, hipR, t)
            target = blend(K, body, t)
            width = blend(scaleK, 1.0, t)
            z = blend(0.067, 0.068, t)
        samples.append((M, target, width, z))
    for i, h in enumerate(ring_heights):
        M, target, width, z = samples[i]
        if i > 0 and i < len(samples) - 1:
            t = (h - ring_heights[i - 1]) / (ring_heights[i + 1] - ring_heights[i - 1])
            B, T, W, _ = samples[i - 1]
            C, U, V, _ = samples[i + 1]
            amt = np.array([0, 0.17, 0.48, 0.64, 0.78, 0.6, 0.35, 0.30, 0])[i]
            M = between(M, between(B, C, t), amt)
            target = blend(target, blend(T, U, t), amt)
            width = blend(width, blend(W, V, t), amt)
        for side in range(2):
            move = 0.23 * (1 - 2 * side) * (width - 1)
            yield dress_names[2 * i + side], trans(
                M, target + M[:, :, 0] * move[:, None], np.array([0, h, z])
            )


def cage(attrs, labels):
    """Sample 24 radial extrema in each 52 mm slice of the moving gown."""
    pos = attrs["POSITION"]
    shell = (
        ((labels == BODY) | (labels == LINING))
        & (pos[:, 1] > 0.09)
        & (pos[:, 1] < 1.11)
    )
    E = np.arange(24) * np.pi / 12
    axes = np.stack([np.cos(E), np.sin(E)], axis=0)
    ids = []
    for h in np.arange(0.12, 1.10, 0.052):
        here = np.flatnonzero(shell & (np.abs(pos[:, 1] - h) < 0.037))
        ids.extend(here[np.argmax(pos[here][:, [0, 2]] @ axes, axis=0)])
    ids = np.unique(ids)
    return (
        np.column_stack([pos[ids], np.ones(len(ids))]),
        attrs["JOINTS_0"][ids],
        attrs["WEIGHTS_0"][ids],
    )


def predicted(a, w, dress, points):
    """Skin the support points before solving clearance for the outer layer."""
    pos, joint, amt = points
    m = np.concatenate(
        [
            w[:, a.ids] @ a.inv,
            np.zeros((len(w), len(cape_names), 4, 4)),
            np.stack([v for _, v in dress], axis=1),
        ],
        axis=1,
    )
    return sum(
        (m[:, joint[:, k], :3] * pos[None, :, None, :]).sum(3) * amt[None, :, k, None]
        for k in range(4)
    )


def need(sample, centers, matrices):
    """Estimate how far each tier must move back to clear a convex envelope."""
    delta = []
    for h, c, R in zip(levels, centers, matrices):
        x, y, z = ((sample - c[:, None]) @ R).transpose(2, 0, 1)
        height = h + y
        minimum = np.interp(
            height,
            [0.12, 0.2, 0.3, 0.55, 0.72, 0.90, 1.05],
            [-0.103, -0.090, -0.08, -0.075, -0.04, -0.015, 0.002],
        )
        edge = np.abs(x)
        flap = smooth((edge - (0.251 - 0.116 * (height - 0.2)) + 0.017) / 0.045)
        reach = minimum + (0.085 - 0.043 * height - minimum) * flap
        weight = (
            smooth((0.20 - np.abs(y)) / 0.135)
            * smooth((0.39 - 0.123 * height - edge) / 0.06)
            * smooth((1.14 - height) / 0.08)
            * smooth((height - 0.04) / 0.04)
        )
        offset = ((reach + 0.065 - z) + 0.01) * weight
        delta.append(offset.max(1).clip(min=0))
    return np.stack(delta, axis=1)


def flap_turns(a, w, base, dress):
    """Lift the mantle over a swinging elbow and tuck boot tops under the hem."""
    spine = w[:, a.names["Spine02"]] @ np.linalg.inv(base[a.names["Spine02"]])
    for side, f in [("Left", 1), ("Right", -1)]:
        node = a.names[side + "ForeArm"]
        elbow = np.linalg.solve(spine, w[:, node])[:, :3, 3]
        wrist = np.linalg.solve(spine, w[:, a.names[side + "Hand"]])[:, :3, 3]
        pressure = np.maximum(0.075 - elbow[:, 2], (0.084 - wrist[:, 2]) * 0.69)
        offset = np.clip(pressure, 0, 0.184)
        adj = spine.copy()
        adj[:, :3, 3] += spine[:, :3, 0] * (f * 0.078 * offset[:, None]) - spine[
            :, :3, 2
        ] * (1.19 * offset[:, None])
        yield "Mantle" + side, adj
        # Keep the boot's upper rim below the linen while the foot is planted.
        ankle = a.names[side + "Foot"]
        shin = a.names[side + "Leg"]
        p = w[:, ankle, :3, 3]
        K = w[:, shin] @ np.linalg.inv(base[shin])
        point = np.array([0.135 * f, 0.246, 0.05, 1])
        ring = sum(
            M * (0.5 + 0.295 * f if k % 2 == 0 else 0.5 - 0.295 * f)
            for k, (_, M) in enumerate(dress)
            if k in (4, 5)
        )
        top = (ring @ point)[:, :3]
        up = unit(top - p)
        a0 = unit(K[:, :3, 1])
        spin = np.cross(a0, up)
        angle = np.arctan2(np.linalg.norm(spin, axis=1), np.sum(a0 * up, axis=1))
        shift = Rotation.from_rotvec(
            unit(spin) * np.minimum(0.92, 0.93 * angle)[:, None]
        )
        R = shift.as_matrix() @ K[:, :3, :3]
        g = trans(R, p, base[ankle, :3, 3])
        # Tuck the shaft under the gown when a leg reaches the end of a stride.
        expected = (g @ np.r_[base[ankle, :3, 3] + [0, 0.104, 0], 1])[:, :3]
        delta = top - expected
        length = np.linalg.norm(delta, axis=1, keepdims=True)
        g[:, :3, 3] += unit(delta) * np.minimum(
            0.042, 0.49 * np.maximum(length - 0.04, 0)
        )
        yield "Boot" + side, g


def motion(a, d, binary, helpers, points):
    base = a.transforms()
    verts = reference.points(a)
    for c, raw in zip(a.a.animations, d["animations"], strict=True):
        w = world_matrices(a, tracks_for(a, c))
        frames = len(c.extras["frames"])
        if frames + 1 != len(w):
            raise ValueError(f"Unexpected timeline for {c.name}")
        dress = list(dress_turns(a, w, base))
        sample = predicted(a, w, dress, points)
        for group in (
            dress,
            cape_turns(a, c, w, base, sample, verts),
            flap_turns(a, w, base, dress),
        ):
            for name, m in group:
                p = a.names[parents[name]]
                local = np.linalg.solve(w[:, p], m @ base[p])
                axes = local[:, :3, :3]
                scale = np.linalg.norm(axes, axis=1)
                cols = [
                    (
                        "rotation",
                        Rotation.from_matrix(axes / scale[:, None, :]).as_quat(),
                    ),
                    ("translation", local[:, :3, 3]),
                ]
                if not np.allclose(scale, 1, atol=1.0e-5):
                    raise ValueError(f"Unexpected scale at {c.name} {name}")
                for kind, values in cols:
                    track = validate(values, kind, frames, c.extras["loop"])
                    append_track(d, binary, raw, (helpers[name], kind), track)


def build(path, output):
    if path.resolve() == output.resolve() or (
        output.exists() and path.samefile(output)
    ):
        raise ValueError("Use a separate output for the moving costume")
    if path.stem != "LadyMarian":
        raise ValueError("Expected the LadyMarian character bank")
    a, d = subset(path, ("",))
    # This cut and the texture coordinates are calibrated on the intact bank.
    if len(a.v) != 35633 or len(a.faces) != 59448 or parents.keys() & a.names.keys():
        raise ValueError(
            "Restore LadyMarian with --original-skin before fitting the cloak"
        )
    attrs, f, labels = make(a, d)
    weights(a, attrs, labels, f)
    check_closed(attrs, f)
    binary, helpers = bind(a, d, attrs, f)
    motion(a, d, binary, helpers, cage(attrs, labels))
    output.parent.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(dir=output.parent) as tmp:
        staged = Path(tmp) / output.name
        save(staged, d, binary)
        staged.replace(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    parser.add_argument("output", type=Path)
    build(**vars(parser.parse_args()))
