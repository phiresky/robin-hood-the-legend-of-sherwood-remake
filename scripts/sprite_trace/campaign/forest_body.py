"""Adapt forest Robin's clean rig to the traced staff and bow animations.

Build from the unmodified high-resolution body. Change only the boot and
stocking profile and the feather. Retain the face, clothing atlas and the
original timing of the hand closures. Run from output/cast.
"""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from batches import height
from carryfit import subset
from repair_cast import save
from restore_body import build as restore
from scipy.interpolate import PchipInterpolator
from scipy.spatial.transform import Rotation


def leg_shape(V):
    """Reposition the cuffs using sections measured perpendicular to each shin."""
    level = 6.9
    # Median centerlines in bind space. X and Z include the outward angle of each foot.
    h = [
        3.0,
        4.0,
        5.0,
        6.0,
        7.0,
        9.0,
        10.5,
        12.0,
        14.0,
        15.0,
        16.0,
        17.0,
        18.0,
        19.0,
        21.0,
    ]
    left = [
        [6.9, -1.42],
        [6.62, -2.5],
        [6.48, -2.58],
        [6.42, -2.23],
        [6.36, -2.16],
        [6.2, -2.12],
        [6.04, -2.18],
        [5.98, -2.19],
        [5.83, -2.18],
        [5.64, -2.02],
        [5.53, -1.84],
        [5.43, -1.52],
        [5.19, -1.04],
        [5.08, -0.25],
        [4.83, 0.0],
    ]
    right = [
        [-7.0, 1.43],
        [-6.99, -0.15],
        [-6.95, -0.8],
        [-6.92, -1.23],
        [-6.94, -1.6],
        [-6.81, -2.00],
        [-6.63, -2.06],
        [-6.49, -2.11],
        [-6.33, -2.11],
        [-6.14, -1.87],
        [-5.98, -1.77],
        [-5.82, -1.4],
        [-5.55, -0.89],
        [-5.27, -0.14],
        [-4.8, 0.0],
    ]
    out = V.copy()
    # Boot shaft, cuff and stocking. A monotone map keeps their order fixed.
    src = [
        2.0,
        3.35,
        4.0,
        5.0,
        8.0,
        10.45,
        11.3,
        13.55,
        14.18,
        14.9,
        15.9,
        17.4,
        18.6,
        20.0,
    ]
    dst = [
        2.0,
        3.35,
        3.98,
        4.35,
        level - 2.35,
        level - 1.91,
        level - 1.48,
        level - 0.49,
        level,
        level + 2.10,
        13.0,
        17.0,
        18.6,
        20.0,
    ]
    width = [
        1.0,
        1.0,
        1.0,
        1.02,
        0.95,
        0.90,
        0.83,
        0.84,
        0.74,
        0.69,
        0.923,
        0.976,
        1.0,
        1.0,
    ]
    for side, center in [(1, left), (-1, right)]:
        use = (V[:, 1] > src[1]) & (V[:, 1] < src[-2]) & (V[:, 0] * side > 0)
        q = V[use]
        line = PchipInterpolator(h, center)
        y = q[:, 1]
        Y = PchipInterpolator(src, dst)(y)
        xz = (q[:, [0, 2]] - line(y)) * PchipInterpolator(src, width)(y)[
            :, None
        ] + line(Y)
        profile = PchipInterpolator(
            [4.0, 5.5, 6.8, 9.0, 12.0, 14.0, 16.0, 17.3, 18.6],
            [0.0, 0.0, 0.05, 0.17, 0.35, 0.47, 0.38, 0.16, 0.0],
        )

        line0 = line(Y)
        # Relax surface noise on the old leather shaft, which is much shorter now.
        # Keep the seam and the crisp overhang of the folded cuff.
        around = xz - line0
        qx = PchipInterpolator(
            [3.5, 4.0, 4.7, 5.25, 5.7, 6.9, 8.0, 9.8, 11.8, 13.8, 16.0, 18.6],
            [1.75, 1.71, 1.78, 1.84, 2.1, 1.78, 1.61, 1.71, 1.95, 2.10, 2.17, 2.04],
        )(Y)
        qz = PchipInterpolator(
            [3.5, 4.0, 4.7, 5.25, 5.7, 6.9, 8.0, 9.8, 11.8, 13.8, 16.0, 18.6],
            [2.65, 2.43, 2.10, 2.11, 2.42, 1.98, 1.90, 2.0, 2.26, 2.39, 2.49, 2.55],
        )(Y)
        radius = np.column_stack([qx, qz])
        strength = PchipInterpolator(
            [3.5, 4.0, 5.1, 6.0, 9.4, 10.4, 11.0, 13.9, 14.4, 15.2, 16.9, 17.4, 18.6],
            [0.0, 0.0, 0.20, 0.26, 0.26, 0.03, 0.0, 0.0, 0.58, 0.72, 0.44, 0.10, 0.0],
        )(y)
        xz += (
            around
            * (1 / np.linalg.norm(around / radius, axis=1) - 1)[:, None]
            * strength[:, None]
        )
        xz[:, 1] += profile(Y.clip(4.0, 18.6))

        out[use] = np.column_stack([xz[:, 0], Y, xz[:, 1]])
    return out


def smoothstep(t):
    x = np.clip(t, 0.0, 1.0)
    return x * x * (3 - 2 * x)


def leg_weights(a, source, after):
    """Move the toe and knee envelopes with the surface and soften the ankle."""

    j = a.j.copy()
    w = a.w.copy()
    for sign, side in [(1, "Left"), (-1, "Right")]:
        use = (source[:, 0] * sign > 0) & (source[:, 1] > 3.35) & (source[:, 1] < 18.6)
        H = source[use, 1]
        Y = after[use, 1]
        am = smoothstep((H - 3.35) / 1.32) * smoothstep((18.6 - H) / 2.5)
        ids = [
            a.ids.index(a.names[side + name])
            for name in ("Foot", "ToeBase", "Leg", "UpLeg")
        ]
        orig = np.array([np.sum((a.j[use] == idx) * a.w[use], axis=1) for idx in ids]).T
        if np.min(orig.sum(1)) < 0.999:
            raise ValueError("Unexpected shin influences")
        steps = np.arange(3.5, 19, 0.25)
        avg = np.array(
            [
                np.average(orig, axis=0, weights=np.exp(-0.5 * ((H - k) / 0.28) ** 2))
                for k in steps
            ]
        )
        avg[avg < 1e-7] = 0.0
        desired = PchipInterpolator(steps, avg)(Y.clip(3.5, 18.75))
        leg = PchipInterpolator(
            [1.0, 2.4, 3.8, 5.25, 7.0, 9.0, 10.5, 12.5],
            (
                [0.0, 0.04, 0.16, 0.37, 0.66, 0.89, 0.97, 1.0]
                if sign < 0
                else [0.0, 0.06, 0.22, 0.46, 0.74, 0.92, 0.99, 1.0]
            ),
        )(Y.clip(1.0, 12.5))
        desired[:, 0] = np.maximum(1.0 - leg - desired[:, 1], 0.0)
        desired[:, 2] = np.maximum(leg - desired[:, 3], 0.0)
        joint = orig * (1 - am[:, None]) + am[:, None] * desired
        joint = joint.clip(0, 1)
        joint[joint < 1e-6] = 0.0
        w[use] = joint / joint.sum(1, keepdims=True)
        j[use] = ids
    j[w == 0] = 0
    return j, w


def patch(a, d, binary, i, values):
    """Replace a fixed-size attribute without changing any shared offsets."""
    acc = d["accessors"][i]
    view = d["bufferViews"][acc["bufferView"]]
    start = view.get("byteOffset", 0) + acc.get("byteOffset", 0)
    orig = a.get(i)
    if (
        orig.shape != values.shape
        or orig.dtype != values.dtype
        or not np.isfinite(values).all()
    ):
        raise ValueError(f"Invalid replacement for accessor {i}")
    binary[start : start + orig.nbytes] = values.tobytes()
    for k, fun in [("min", np.min), ("max", np.max)]:
        if k in acc:
            acc[k] = fun(values, axis=0).tolist()


def closed_fists(a, d, binary, joints):
    """Move each already closed hand as a unit using the grip channel.

    The markers and prop curves stay in their authored wrist frames. The
    original hand is a fist, so curling each knuckle again folds the mesh
    back through the palm. Pivot the fist to meet the same marker instead.
    """
    bind = a.transforms()
    inv = a.inv.copy()
    owners = {}
    for c in d["animations"]:
        for channel in c["channels"]:
            target = channel["target"]
            index = c["samplers"][channel["sampler"]]["output"]
            owners.setdefault(index, set()).add((target["node"], target["path"]))
    for side, sign, center, angle, maxbend in [
        ("Right", 1, [-0.030, -0.121, 0.04], 0.61, 1.36401),
        ("Left", -1, [0.021, -0.124, 0.033], 0.65, 1.35226),
    ]:
        hand = a.names[side + "Hand"]
        grip = a.names[side + "Grasp"]
        joint = a.names[side + "Curl1"]
        if joint not in a.nodes[hand].children:
            raise ValueError(f"{side} grip is not parented to the hand")
        goal = bind[grip, :3, 3] - bind[hand, :3, 3]
        axis = Rotation.from_rotvec([0, sign * 0.37, 0]).as_matrix()[:, 2] * sign
        turn = Rotation.from_rotvec(axis * angle).as_matrix()
        pivot = np.linalg.pinv(np.eye(3) - turn, rcond=0.0001) @ (goal - turn @ center)
        frame = bind[hand].copy()
        d["nodes"][joint]["translation"] = np.linalg.solve(
            frame[:3, :3], pivot
        ).tolist()
        frame[:3, 3] += pivot
        inv[a.ids.index(joint)] = np.linalg.solve(
            frame, bind[hand] @ inv[a.ids.index(hand)]
        )
        joints[joints == a.ids.index(hand)] = a.ids.index(joint)
        local = unit(np.linalg.solve(bind[hand, :3, :3], axis))
        for index, channels in owners.items():
            if (joint, "rotation") not in channels:
                continue
            if len(channels) != 1:
                raise ValueError("Shared grip and body animation accessor")
            amount = Rotation.from_quat(a.get(index)).magnitude() / maxbend
            if amount.max() > 1.001:
                raise ValueError("Grip bend exceeds the calibrated range")
            q = Rotation.from_rotvec((amount * angle)[:, None] * local).as_quat()
            patch(a, d, binary, index, q.astype("<f4"))
    patch(
        a,
        d,
        binary,
        d["skins"][0]["inverseBindMatrices"],
        inv.transpose(0, 2, 1).reshape(-1, 16),
    )


def unit(x):
    return x / np.linalg.norm(x)


def feather_fit(
    v,
    red,
    root=(-0.093, 1.677, 0.065),
    aim=(-0.21, 0.42, -0.89),
    length=0.217,
    wide=0.065,
    roll=-26,
):
    t = v.copy()
    origin = np.array([-0.073, 1.711, -0.046])
    pts = v[red] - origin
    _, axes = np.linalg.eigh(np.cov(pts.T))
    long = axes[:, 2] * np.sign(axes[1, 2])
    across = axes[:, 1] * np.sign(axes[0, 1])
    A = np.column_stack([long, across, np.cross(long, across)])
    u, b, h = (pts @ A).T
    u /= u.max()
    forward = unit(np.array(aim))
    broad = unit(np.cross(forward, [0, 0, 1.0]))
    broad = Rotation.from_rotvec(forward * np.radians(roll)).apply(broad)
    normal = np.cross(forward, broad)
    t[red] = (
        np.array(root)
        + (u * length)[:, None] * forward[None, :]
        + (b * wide / 0.033)[:, None] * broad[None, :]
        + (h * 1.35)[:, None] * normal[None, :]
    )
    J = (
        np.column_stack(
            [forward * length / (pts @ long).max(), broad * wide / 0.033, normal * 1.35]
        )
        @ A.T
    )
    return t, J


def seal(vertices, uv, tri, ids, part):
    """Close both six-edge loops in the winding of the removed triangles."""
    rings = tri[(part[tri].sum(1) > 0) & (part[tri].sum(1) < 3)]
    cut = part[tri].sum(1) % 3 == 0
    caps = []
    for t in (False, True):
        edges = np.vstack(
            [np.column_stack([rings[:, k], rings[:, (k + 1) % 3]]) for k in range(3)]
        )
        edges = edges[(part[edges] == t).all(1)]
        outgoing = {ids[i]: j for i, j in edges}
        if len(edges) != 6 or len(outgoing) != len(edges):
            raise ValueError("Expected a single six-sided feather seam")
        ring = [edges[0, 0]]
        for i in range(len(edges) - 1):
            ring.append(outgoing[ids[ring[-1]]])
        if ids[outgoing[ids[ring[-1]]]] != ids[ring[0]] or len(
            np.unique(ids[ring])
        ) != len(ring):
            raise ValueError("Feather seam does not close")
        ring = np.array(ring)
        q = vertices[ring]
        n = np.sum(np.cross(q - q.mean(0), np.roll(q, -1, axis=0) - q.mean(0)), axis=0)
        scores = []
        for i in range(len(ring)):
            R = np.roll(ring, i)
            fan = np.column_stack([np.full(len(ring) - 2, R[0]), R[1:-1], R[2:]])
            pts = vertices[fan]
            area = np.cross(pts[:, 1] - pts[:, 0], pts[:, 2] - pts[:, 0]) @ n
            scores.append(
                (
                    min(area),
                    -np.max(np.linalg.norm(uv[fan] - uv[fan[:, :1]], axis=2)),
                    i,
                )
            )
        strength, _, i = max(scores)
        if strength <= 0:
            raise ValueError("Cannot cap a non-convex seam with a fan")
        R = np.roll(ring, i)
        caps.append(np.column_stack([np.full(len(ring) - 2, R[0]), R[1:-1], R[2:]]))
    return np.vstack([tri[cut], *caps])


def feather(a, d, binary, new, J):
    """Relocate the plume at its stem without pulling the cap or face along."""
    v = a.v.astype(float)
    uv = np.clip((a.uv * np.array(a.pic.size)).astype(int), 0, np.array(a.pic.size) - 1)
    color = np.asarray(a.pic)[uv[:, 1], uv[:, 0]].astype(float)
    r, g, b = color.T
    _, inv = np.unique(a.v.round(5), axis=0, return_inverse=True)
    red = (r - g > 60) & (r - b > 55) & (v[:, 1] > 1.675)
    red = (np.bincount(inv, weights=red) > 0)[inv]
    if red.sum() != 145:
        raise ValueError("Expected the forest feather on the original atlas")
    t, deriv = feather_fit(v, red)
    new[red] = t[red]
    J[red] = deriv
    faces = seal(v, a.uv, a.faces, inv, red)
    i = d["meshes"][0]["primitives"][0]["indices"]
    idx = faces.reshape(-1, 1).astype(a.get(i).dtype)
    ac = d["accessors"][i]
    view = d["bufferViews"][ac["bufferView"]]
    start = view.get("byteOffset", 0) + ac.get("byteOffset", 0)
    if a.get(i).nbytes < idx.nbytes:
        raise ValueError("Cap triangles exceed the original index view")
    binary[start : start + idx.nbytes] = idx.tobytes()
    ac["count"] = len(idx)
    if "min" in ac:
        ac["min"] = [int(idx.min())]
    if "max" in ac:
        ac["max"] = [int(idx.max())]
    d["asset"].setdefault("extras", {})["spriteReferenceHeight"] = float(
        np.ptp(a.v[:, 1])
    )


def surface(a, d, binary, positions, gradient):
    """Transform tangent frames only on the retouched portions of the body."""
    attr = a.a.meshes[0].primitives[0].attributes
    result = positions.astype("<f4")
    changed = np.any(result != a.v, axis=1)
    jacobian = gradient[changed]
    if not np.all(np.linalg.det(jacobian) > 0):
        raise ValueError("Surface changed handedness")
    normal = a.get(attr.NORMAL).copy()
    tangent = a.get(attr.TANGENT).copy()
    if normal.dtype != np.float32 or tangent.dtype != np.float32:
        raise ValueError("Expected floating-point normals and tangents")

    def normalize(v):
        lengths = np.linalg.norm(v, axis=1, keepdims=True)
        if np.any(lengths < 1.0e-8):
            raise ValueError("Degenerate surface frame")
        return v / lengths

    normal[changed] = normalize(
        np.linalg.solve(jacobian.swapaxes(1, 2), normal[changed, :, None])[:, :, 0]
    )
    tangent[changed, :3] = normalize(
        np.einsum("nij,nj->ni", jacobian, tangent[changed, :3])
    )
    patch(a, d, binary, attr.POSITION, result)
    patch(a, d, binary, attr.NORMAL, normal)
    patch(a, d, binary, attr.TANGENT, tangent)


def adapt(path, output):
    a, d = subset(path, ())
    if (
        a.v.shape != (33678, 3)
        or len(a.faces) != 57644
        or not np.isclose(np.ptp(a.v[:, 1]), 1.8285756)
    ):
        raise ValueError("Unexpected forest body")
    px = height("RobinHood") / float(np.ptp(a.v[:, 1]))
    source = a.v.astype(float) * px
    after = leg_shape(source)
    offsets = np.eye(3) * 0.0001
    gradient = np.stack(
        [(leg_shape(source + h) - leg_shape(source - h)) / 0.0002 for h in offsets],
        axis=2,
    )
    joints, weights = leg_weights(a, source, after)
    binary = bytearray(a.data)
    closed_fists(a, d, binary, joints)
    attr = a.a.meshes[0].primitives[0].attributes
    patch(a, d, binary, attr.JOINTS_0, joints)
    patch(a, d, binary, attr.WEIGHTS_0, weights)
    positions = after / px
    feather(a, d, binary, positions, gradient)
    surface(a, d, binary, positions, gradient)
    save(output, d, binary)


def build(motion, originals, output):
    if motion.name != "RobinHood.glb" or output.name != motion.name:
        raise ValueError("Expected RobinHood.glb in separate directories")
    for p in (motion, originals / motion.name):
        if output.resolve() == p.resolve() or (output.exists() and output.samefile(p)):
            raise ValueError("Keep the motion source and the clean donor intact")
    output.parent.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(dir=output.parent) as temp:
        base = Path(temp) / motion.name
        restore(motion, originals, base, original_skin=True)
        adapt(base, output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("motion", type=Path)
    parser.add_argument("originals", type=Path)
    parser.add_argument("output", type=Path)
    build(**vars(parser.parse_args()))
