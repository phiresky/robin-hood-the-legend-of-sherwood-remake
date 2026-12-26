"""Refine melee poses by registering the rig to 16 silhouette views.

A damped point fit uses the existing animation as a prior. Each iteration
moves rigid samples through the skeletal Jacobian, with separate constraints
for the planted feet, sword hands and traced tip. Keep the existing blade
orientation and attach props to their fitted hands.
"""

from functools import lru_cache

import numpy as np
from scipy import ndimage as nd
from scipy.spatial import cKDTree
from scipy.spatial.transform import Rotation as R

from armfit import align, arm_pose, unit
from batches import height
from repair_soldiers import catalog, field, proj, trace

BONES = (
    "Spine02",
    "Spine",
    "neck",
    "LeftUpLeg",
    "LeftLeg",
    "RightUpLeg",
    "RightLeg",
    "LeftArm",
    "LeftForeArm",
    "RightArm",
    "RightForeArm",
)
VIEWS = proj


@lru_cache(maxsize=1)
def samples(actor):
    # A vertex's dominant joint suffices for the small angular increments
    # here. Sample both torso and extremities independently of mesh density.
    cloud = np.round(actor.v * 24).astype(int)
    ids = np.unique(cloud, axis=0, return_index=True)[1]
    ids = np.random.default_rng(42).choice(ids, min(420, len(ids)), replace=False)
    skin = actor.j[ids, np.argmax(actor.w[ids], axis=1)]
    joints = np.asarray(actor.ids)[skin]
    local = np.einsum("ijk,ik->ij", actor.inv[skin], actor.coords[ids])
    return joints, local


def world(actor, tracks, k):
    return actor.transforms({key: v[k] for key, v in tracks.items()})


def distances(bank, action_id, k):
    masks = field(bank, action_id, k)[1] > 0.37
    result = []
    for mask in masks:
        y, x = np.nonzero(mask)
        if not len(y):
            continue
        nearest = nd.distance_transform_edt(
            ~mask, return_distances=False, return_indices=True
        )
        result.append((nearest, np.c_[x, y] + 0.5))
    return result


def error(points, fields, phase):
    # Closest foreground in each direction pulls stray limbs back. The
    # reverse term discourages shrinking the body into the visible core.
    residual = np.zeros_like(points)
    for (nearest, target), camera in zip(fields[phase::2], VIEWS[phase::2]):
        xy = points @ camera.T + [61, 80]
        x, y = np.clip(xy, [0, 0], [121, 109]).astype(int).T
        delta = nearest[::-1, y, x].T + 0.5 - xy
        dist, ix = cKDTree(xy).query(target[::2])
        weights = (np.minimum(1.0, dist / 2) * np.minimum(1.0, 9 / (0.01 + dist)))[
            :, None
        ]
        np.add.at(delta, ix, 0.38 * weights * (target[::2] - xy[ix]))
        residual += delta @ camera
    return residual * (3 / len(fields))


def fit(actor, tracks, k, fields, scale, goal, two):
    M = world(actor, tracks, k)
    lookup = actor.names
    joints, local = samples(actor)
    points = np.einsum("ijk,ik->ij", M[joints, :3], local) * scale
    anchors = ["RightHand", "LeftHand", "LeftFoot", "RightFoot"]
    extra = np.array([lookup[name] for name in anchors])
    # Include the shield as a rigid extension of the left wrist.
    if not two:
        node = actor.nodes[lookup["Shield"]]
        mesh = actor.a.meshes[node.mesh].primitives[0]
        v = actor.get(mesh.attributes.POSITION)
        v = v[np.linspace(0, len(v) - 1, 70, dtype=int)]
        rot = R.from_quat(tracks["Shield", "rotation"][k])
        shield = (
            rot.apply(v * tracks["Shield", "scale"][k])
            + tracks["Shield", "translation"][k]
        )
        points = np.vstack([points, shield * scale])
        joints = np.r_[joints, np.full(len(shield), extra[1])]
    n = len(points)
    names = [lookup[b] for b in BONES]
    points = np.vstack([points, M[extra, :3, 3] * scale, M[names, :3, 3] * scale])
    joints = np.r_[joints, extra, names]

    def descendants(j):
        yield j
        for child in actor.nodes[j].children:
            yield from descendants(child)

    support = [np.flatnonzero(np.isin(joints, list(descendants(j)))) for j in names]
    # Accumulate changes in world axes for each joint. Translation is in
    # source pixels and angular variables in radians.
    x = np.zeros(3 + 3 * len(names))
    penalty = np.full(3, 1.3)
    penalty = np.r_[penalty, np.repeat([24, 30, 18, 18, 14, 18, 14, 15, 12, 15, 12], 3)]
    weights = np.ones((n + 4, 3))
    weights[n : n + (2 if two else 1)] = 6
    weights[n + 2 :] = [1, 6, 1]
    weights = weights.ravel()
    target = points[n : n + 4].copy()
    target[: (2 if two else 1)] += goal
    current = points.copy()
    J = np.zeros((len(points), 3, len(x)))
    J[:, :, :3] = np.eye(3)
    for step_index in range(6):
        for j, ids in enumerate(support):
            # Cross product of each world axis with the lever arm.
            lever = current[ids] - current[n + 4 + j]
            J[ids, :, 3 + 3 * j : 6 + 3 * j] = np.cross(
                np.eye(3), lever[:, None, :]
            ).transpose(0, 2, 1)
        rhs = (
            np.vstack(
                [
                    error(current[:n], fields, step_index % 2),
                    target - current[n : n + 4],
                ]
            ).ravel()
            * weights
        )
        A = J[: n + 4].reshape(-1, len(x)) * weights[:, None]
        step = np.linalg.solve(
            A.T @ A + np.diag(penalty**2), A.T @ rhs - penalty**2 * x
        )
        step[3:] = step[3:].clip(-0.12, 0.12)
        current += J @ step
        x += step
    return x


def grip_fit(actor, tracks, k, M, blade, H):
    # Correct separation left by independent arm rotations. Preserve existing
    # elbow poles and forearm twist, touching only hands outside the hilt.
    origin = tracks["Sword", "translation"][k]
    for side, sign in [("Left", 1), ("Right", -1)]:
        arm, elbow, hand = [actor.names[side + n] for n in ("Arm", "ForeArm", "Hand")]
        shoulder = M[arm, :3, 3]
        upper = M[elbow, :3, 3] - shoulder
        lower = M[hand, :3, 3] - M[elbow, :3, 3]
        palm = M[hand, :3, 3] + unit(lower) * 0.03 * H
        target = origin + sign * 0.04 * H * blade
        if np.linalg.norm(target - palm) < 0.018 * H:
            continue
        a = np.linalg.norm(upper)
        b = np.linalg.norm(lower) + 0.03 * H
        axis = unit(target - shoulder)
        r = np.clip(
            np.linalg.norm(target - shoulder), abs(a - b) + 0.002 * H, a + b - 0.001 * H
        )
        h = (a * a + r * r - b * b) / (2 * r)
        pole = upper - axis * (axis @ upper)
        if np.linalg.norm(pole) < 1.0e-6:
            continue
        new_upper = axis * h + unit(pole) * np.sqrt(max(0, a * a - h * h))
        new_lower = axis * r - new_upper
        A = align(upper, new_upper) @ M[arm, :3, :3]
        B = align(lower, new_lower) @ M[elbow, :3, :3]
        parent = M[actor.names[side + "Shoulder"], :3, :3]
        tracks[side + "Arm", "rotation"][k] = R.from_matrix(
            np.linalg.solve(parent, A)
        ).as_quat()
        tracks[side + "ForeArm", "rotation"][k] = R.from_matrix(
            np.linalg.solve(A, B)
        ).as_quat()


def apply(actor, tracks, k, x, scale, two):
    M = world(actor, tracks, k)
    idx = actor.names
    root = M[idx["Armature"], :3, :3]
    tracks["Hips", "translation"][k] += np.linalg.solve(root, x[:3] / scale)
    parents = {
        child: j for j, node in enumerate(actor.nodes) for child in node.children
    }
    for b, v in zip(BONES, x[3:].reshape(-1, 3)):
        parent = M[parents[idx[b]], :3, :3]
        delta = R.from_matrix(
            np.linalg.solve(parent, R.from_rotvec(v).as_matrix() @ parent)
        )
        track = tracks[b, "rotation"]
        track[k] = (delta * R.from_quat(track[k])).as_quat()
    after = world(actor, tracks, k)

    def shift(name):
        return after[idx[name], :3, 3] - M[idx[name], :3, 3]

    right = shift("RightHand")
    left = shift("LeftHand")
    tracks["Sword", "translation"][k] += (left + right) * 0.5 if two else right
    if two:
        blade = R.from_quat(tracks["Sword", "rotation"][k]).as_matrix()[:, 1]
        grip_fit(actor, tracks, k, after, blade, np.ptp(actor.v[:, 1]))
    else:
        tracks["Scabbard", "translation"][k] += shift("Hips")
        tracks["Shield", "translation"][k] += left


def execution(actor, tracks, scale, two):
    """Recover obscured blade keys and avoid a spurious turn during the upswing."""
    bind = actor.transforms()
    H = np.ptp(actor.v[:, 1])
    if two:
        # The point strikes nearly flat at the bottom of the kneeling cut.
        overrides = {12: [-3, 8, 17, 0, -0.08, 1], 13: [-3, 8, 17, 0, -0.08, 1]}
    else:
        # The shield stays on the far side. Keep the stance from the entry
        # key and reposition both arms, instead of spinning through the guard.
        overrides = {
            1: [-2, 49, 12, 0.73, 0.59, -0.35],
            2: [4, 57, -6, -0.32, -0.7, -0.63],
            3: [-4, 44, 19, 0.79, 0.52, 0.32],
        }
        for track in tracks.values():
            track[1:4] = track[0]
    for k, row in overrides.items():
        M = world(actor, tracks, k)
        d = unit(np.array(row[3:]))
        targets = {"Right": np.array(row[:3]) / scale}
        if two:
            targets["Left"] = targets["Right"] + 0.042 * H * d
            targets["Right"] -= 0.042 * H * d
        else:
            targets["Left"] = np.array([10, 46 if k == 2 else 41, 12]) / scale
        for side, point in targets.items():
            sign = 1 if side == "Left" else -1
            r = arm_pose(
                actor, M, bind, H, side, point, np.array([sign * 0.7, -0.85, -0.37])
            )
            for (idx, path), rot in r.items():
                tracks[actor.nodes[idx].name, path][k] = R.from_matrix(rot).as_quat()
        M = world(actor, tracks, k)

        def palm(side, M=M):
            hand = M[actor.names[side + "Hand"], :3, 3]
            elbow = M[actor.names[side + "ForeArm"], :3, 3]
            return hand + unit(hand - elbow) * 0.031 * H

        left, right = palm("Left"), palm("Right")
        if not two:
            tracks["Shield", "translation"][k] = left + np.array([0.03, 0, 0.03]) * H
            tracks["Shield", "rotation"][k] = R.from_euler(
                "yx", [50, -45], degrees=True
            ).as_quat()
        tracks["Sword", "translation"][k] = (left + right) * 0.5 if two else right
        tracks["Sword", "rotation"][k] = R.from_matrix(align([0, 1, 0], d)).as_quat()
    return overrides


def repair(bank, action, actor, tracks):
    family = bank[:-2]
    if family not in ("Soldier A", "Soldier B"):
        return
    i = catalog()[bank]["actions"][action]["id"]
    if not (59 <= i <= 79 or i in (54, 96, 100, 152, 153, 154, 156)):
        return
    two = family == "Soldier B"
    scale = height(bank) / np.ptp(actor.v[:, 1])
    rows = trace(family, action)
    overrides = execution(actor, tracks, scale, two) if i == 75 else {}
    X = []
    for k, row in enumerate(rows):
        row = overrides.get(k, row)
        fields = distances(family + "03", i, k)
        if len(fields) != len(VIEWS):
            raise ValueError(f"Missing directions for {bank} {action} {k}")
        offset = np.zeros(3)
        if row is not None:
            offset = row[:3] - tracks["Sword", "translation"][k] * scale
            offset *= min(0.85, 8 / (np.linalg.norm(offset) + 0.001))
        X.append(fit(actor, tracks, k, fields, scale, offset, two))
    for k, x in enumerate(
        nd.gaussian_filter1d(np.asarray(X), 0.48, axis=0, mode="nearest")
    ):
        apply(actor, tracks, k, x, scale, two)
