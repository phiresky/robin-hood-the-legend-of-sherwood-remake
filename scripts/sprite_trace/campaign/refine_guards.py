"""Refine melee silhouettes against the visual hull while constraining the grips."""

from functools import lru_cache

import numpy as np
from scipy.spatial import cKDTree
from scipy.spatial.transform import Rotation

from batches import height
from repair_guards import VIEWER, catalog, cloud, embedded_frames

# In the melee stance the forward foot, trunk and head move considerably
# between adjacent poses. Keep restrictive priors on the knee and hip turns.
JOINTS = (
    "Hips",
    "Spine02",
    "neck",
    "LeftUpLeg",
    "RightUpLeg",
    "LeftLeg",
    "RightLeg",
    "LeftArm",
    "RightArm",
    "LeftForeArm",
    "RightForeArm",
)
WIDTH = 3 + len(JOINTS) * 3


@lru_cache(maxsize=600)
def hull(bank, action, i):
    group = embedded_frames(VIEWER, bank, catalog()[bank]["actions"][action]["id"])
    pts, w = cloud([row[i] for row in group])
    # Isolated sword or shaft samples should not pull the torso toward the tip.
    pts = pts[w < 0.31]
    if len(pts) < 100:
        return None
    ids = np.linspace(0, len(pts) - 1, min(len(pts), 1200)).astype(int)
    return cKDTree(pts), pts[ids]


def setup(actor):
    names = actor.names
    parents = {j: i for i, n in enumerate(actor.nodes) for j in n.children}
    ids = [names[j] for j in JOINTS]
    # Sample the bind surface by triangle area, independently of mesh density.
    tri = actor.v[actor.faces]
    area = np.linalg.norm(
        np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]), axis=1
    )
    rng = np.random.default_rng(16)
    faces = actor.faces[rng.choice(len(area), 500, p=area / area.sum())]
    samples = faces[:, 0]
    bones = np.array(actor.ids)[actor.j[samples, actor.w[samples].argmax(1)]]
    ancestry = np.zeros((len(actor.nodes), len(ids)))
    for i in range(len(ancestry)):
        k = i
        while k is not None:
            if k in ids:
                ancestry[i, ids.index(k)] = 1
            k = parents.get(k)
    return ids, parents, samples, ancestry[bones], ancestry


def jacobian(points, pivots, mask):
    # A small world-space turn moves every descendant by omega cross radius.
    delta = (points[:, None] - pivots) * mask[:, :, None]
    x, y, z = delta.transpose(2, 0, 1)
    J = np.zeros((len(points), 3, WIDTH))
    J[:, :, :3] = np.eye(3)
    J[:, 0, 4::3], J[:, 0, 5::3] = z, -y
    J[:, 1, 3::3], J[:, 1, 5::3] = -z, x
    J[:, 2, 3::3], J[:, 2, 4::3] = y, -x
    return J


def refine(actor, tracks, i, px, target, sword, draw, *, preserve_hands=False):
    tree, voxels = target
    if not hasattr(actor, "guard_refine"):
        actor.guard_refine = setup(actor)
    ids, parents, samples, mask, ancestry = actor.guard_refine

    def matrices():
        return actor.transforms({k: v[i] for k, v in tracks.items()})

    M = matrices()
    original = M.copy()
    bone = actor.names
    wrists = [bone["RightHand"]]
    if not sword:
        wrists.append(bone["LeftHand"])
    elbows = [parents[k] for k in wrists]
    feet = [bone["RightFoot"], bone["LeftFoot"]]
    controls = wrists + feet

    def anchors(M):
        p = M[controls, :3, 3].copy() * px
        v = p[: len(wrists)] - M[elbows, :3, 3] * px
        p[: len(wrists)] += v / np.linalg.norm(v, axis=1)[:, None] * 1.8
        return p

    initial = anchors(M)
    goal = initial.copy()
    if not preserve_hands:
        prop = "Sword" if sword else "Pole"
        grip = tracks[prop, "translation"][i] * px
        direction = Rotation.from_quat(tracks[prop, "rotation"][i]).as_matrix()[:, 1]
        if sword:
            if not draw:
                goal[0] = grip
        else:
            goal[:2] = grip + ((initial[:2] - grip) @ direction)[:, None] * direction
    stiffness = np.repeat([3, 91, 55, 80, 62, 62, 54, 54, 25, 25, 18, 18], 3)
    total = np.zeros(WIDTH)
    coords = actor.coords[samples]
    local_j = actor.j[samples]
    weights = actor.w[samples]
    for iteration in range(8):
        transforms = (M[actor.ids] @ actor.inv)[:, :3]
        surface = np.einsum("vijk,vi,vk->vj", transforms[local_j], weights, coords) * px
        pivots = M[ids, :3, 3] * px
        J = jacobian(surface, pivots, mask)
        _, ix = tree.query(surface)
        delta = tree.data[ix] - surface
        _, back = cKDTree(surface).query(voxels)
        error = voxels - surface[back]
        # Symmetric matching, using the outer surface to account for the fact
        # that the hull contains interior voxels and the mesh does not.
        pull = np.zeros_like(surface)
        np.add.at(pull, back, error)
        hits = np.bincount(back, minlength=len(surface))
        pull /= np.maximum(1, hits[:, None])
        d = delta + 0.45 * pull
        anchors_now = anchors(M)
        control = jacobian(anchors_now, pivots, ancestry[controls])
        residual = goal - anchors_now
        if sword and draw:
            # Follow the moving hilt until the blade clears the belt.
            pivot = original[ids[0], :3, 3] * px
            turn = M[ids[0], :3, :3] @ np.linalg.inv(original[ids[0], :3, :3])
            moving = pivots[0] + turn @ (initial[0] - pivot)
            residual[0] = moving - anchors_now[0]
            control[0] -= jacobian(moving[None], pivots, ancestry[ids[:1]])[0]
        lateral = 0.20 if iteration < 6 else 0.045
        control[-2:, [0, 2]] *= lateral
        residual[-2:, [0, 2]] *= lateral
        # Final two steps prioritize foot contact and grip accuracy.
        weight = 10 if iteration < 6 else 42
        j = np.vstack([J.reshape(-1, WIDTH), control.reshape(-1, WIDTH) * weight])
        r = np.r_[d.ravel(), weight * residual.ravel()]
        step = np.linalg.solve(
            j.T @ j + np.diag(stiffness**2), j.T @ r - stiffness**2 * total * 0.12
        )
        step *= min(
            1,
            2.7 / max(1, np.linalg.norm(step[:3])),
            0.16 / max(0.01, np.abs(step[3:]).max()),
        )
        total += step
        tracks["Hips", "translation"][i] += np.linalg.solve(
            M[parents[ids[0]], :3, :3], step[:3] / px
        )
        R = Rotation.from_rotvec(step[3:].reshape(-1, 3)).as_matrix()
        parent = M[[parents[k] for k in ids], :3, :3]
        q = Rotation.from_matrix(np.linalg.solve(parent, R @ M[ids, :3, :3])).as_quat()
        for key, val in zip(JOINTS, q):
            tracks[key, "rotation"][i] = val
        M = matrices()
    # Preserve the source ankle orientation, particularly on a flat sole.
    for joint in feet:
        rotation = np.linalg.solve(M[parents[joint], :3, :3], original[joint, :3, :3])
        tracks[actor.nodes[joint].name, "rotation"][i] = Rotation.from_matrix(
            rotation
        ).as_quat()
    if sword and not preserve_hands:
        # Attach scabbard and hilt in hip space until the blade clears it.
        old = original[ids[0]]
        new = M[ids[0]]
        turn = new[:3, :3] @ np.linalg.inv(old[:3, :3])

        def follow_belt(name):
            pos = tracks[name, "translation"][i]
            pos[:] = new[:3, 3] + turn @ (pos - old[:3, 3])
            rot = tracks[name, "rotation"][i]
            rot[:] = (Rotation.from_matrix(turn) * Rotation.from_quat(rot)).as_quat()

        if draw:
            # During extraction the hilt and the belt must travel together.
            follow_belt(prop)
        else:
            tracks[prop, "translation"][i] = anchors(M)[0] / px
        if ("Scabbard", "translation") in tracks:
            follow_belt("Scabbard")


def repair(bank, action, actor, tracks):
    if not action.startswith(
        (
            "WaitingSword",
            "Striking",
            "Executing",
            "Menacing",
            "ParryingSword",
            "ParryingLowSword",
            "TransitionRaisingSword",
            "TransitionLoweringSword",
            "TransitionWaitingSwordMenacing",
            "TransitionMenacingWaitingSword",
            "ParryingLowLeftSmalltalk",
            "ParryingLowRightSmalltalk",
        )
    ):
        return
    if action.startswith("Striking") and "Smalltalk" in action:
        return
    ref = bank[:-2] + ("02" if bank.startswith("Officer") else "00")
    if action not in catalog()[ref]["actions"]:
        return
    if not hasattr(actor, "guard_height"):
        actor.guard_height = np.ptp(actor.skin(actor.transforms())[:, 1])
    px = height(bank) / actor.guard_height
    for i in range(len(tracks["Hips", "translation"]) - 1):
        target = hull(ref, action, i)
        if target is not None:
            refine(
                actor,
                tracks,
                i,
                px,
                target,
                bank.startswith("O"),
                (action == "TransitionRaisingSword" and i <= 4)
                or (
                    action == "TransitionLoweringSword"
                    and len(tracks["Hips", "translation"]) - 2 - i <= 4
                ),
            )
