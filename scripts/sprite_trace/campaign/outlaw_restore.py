"""Refine Will's shield clearance, weapon transfers and the two outlaws' free hands.

Run from output/cast on dense, foot-corrected GLBs before the arm twist pass.
Use separate input and output paths with the original bank name as filename.
"""

import argparse
from pathlib import Path
import numpy as np
from scipy.ndimage import gaussian_filter1d
from scipy.spatial.transform import Rotation, Slerp
from carryfit import subset
from cast_export import game_keys
from civilian_clearance import NORMALS
from duelist_grips import solve_arm
from guard_restore_ik import turn, unit, norm
from guard_restore_playback import insert
from halberd import prop_scale
from hand_intersections import HandSurfaces
from john_restore_playback import read, sample
from repair_cast import append_track, save
from restore_outlaws import geometry, GRIPS
from restore_outlaws_playback import grip, repair_links
from stock_playback import world_matrices

FREE = ("DyingUpright", "DyingCrouched", "DyingSword", "BeingDead", "BeingDeadSword")
COLLISIONS = {
    "WillScarlet": (*FREE, "Strangling", "HittingTarget"),
    "Stuteley": (
        *FREE,
        "WaitingUprightBoredRandom",
        "TransitionWaitingUprightBoredWaitingUpright",
        "TransitionWaitingUprightWaitingUprightBored",
        "Provoking",
        "UnlockingDoor",
        "FallingInHole",
        "TransitionWaitingUprightSimulatingBeggar",
        "TransitionSimulatingBeggarWaitingUpright",
    ),
}


def hand_points(w, skin, px):
    matrices = (w[:, skin.nodes] @ skin.inv)[:, :, :3]
    return (
        skin.weights @ matrices.transpose(1, 3, 0, 2).reshape(len(skin.nodes) * 4, -1)
    ).reshape(-1, len(w), 3).transpose(1, 0, 2) * px


def spread(a, tr, im, skin, px, loop):
    # Displace only open hands. A correction at a midpoint acts on both
    # adjoining keys so interpolation cannot reintroduce the same intersection.
    n = len(next(iter(tr.values())))
    for _ in range(10):
        mid = sample(tr, im)
        w = world_matrices(a, {k: np.vstack([v, mid[k]]) for k, v in tr.items()})
        ids = np.array([i for i, _ in skin.intersections(w, px)], int)
        if not len(ids):
            return
        points = hand_points(w[ids], skin, px)
        left, right = [points[:, s] @ NORMALS.T for s in skin.vertices]
        distance = left.min(1) - right.max(1)
        normal = NORMALS[distance.argmax(1)]
        amount = np.minimum(4, np.maximum(0.0, 0.48 - distance.max(1)))
        active = []
        for side in ("Left", "Right"):
            key = side + "Curl1", "rotation"
            active.append(
                np.linalg.norm(tr[key][:, :3], axis=1) < 0.01
                if key in tr
                else np.ones(n, bool)
            )
        for index, side in enumerate(("Left", "Right")):
            shift = np.zeros((n, 3))
            weights = np.zeros(n)
            for k in (
                np.where(ids < n, ids, ids - n),
                np.where(ids < n, ids, ids - n + 1),
            ):
                scale = np.where(active[1 - index][k], 0.5, 1.0) * active[index][k]
                np.add.at(shift, k, normal * (amount * scale)[:, None])
                np.add.at(weights, k, 1)
            shift /= np.maximum(1, weights[:, None])
            if index:
                shift *= -1
            shift = (
                gaussian_filter1d(shift, 0.58, axis=0, mode="nearest")
                * active[index][:, None]
            )
            chain = [a.names[side + j] for j in ("Shoulder", "Arm", "ForeArm", "Hand")]
            W = w[:n, chain]
            center = W[:, 3, :3, 3] * px + unit(W[:, 3, :3, 3] - W[:, 2, :3, 3]) * 2.4
            levers = center[:, None] - W[:, 1:3, :3, 3] * px
            eye = np.eye(3)
            jac = np.cross(eye[None, None], levers[:, :, None]).reshape(n, 6, 3)
            jac[:, :3] *= 0.68
            turn = np.linalg.solve(
                jac.transpose(0, 2, 1) @ jac + eye * 5, shift[..., None]
            )
            delta = (jac @ turn).reshape(n, 2, 3)
            delta[:, 0] *= 0.68
            for j, name in enumerate(("Arm", "ForeArm")):
                key = side + name, "rotation"
                local = np.linalg.solve(
                    W[:, j, :3, :3]
                    / np.linalg.norm(W[:, j, :3, :3], axis=1, keepdims=True),
                    delta[:, j, :, None],
                )[:, :, 0]
                rot = Rotation.from_rotvec(local) * Rotation.from_quat(tr[key])
                tr[key] = rot.as_quat()
                tr[key][-1] = tr[key][0 if loop else -2]


def plane_frame(axis, normal):
    z = unit(normal)
    x = unit(np.cross(axis, z))
    return Rotation.from_matrix(np.stack([x, np.cross(z, x), z], axis=2))


def ik(a, tr, px, w, side, keys, goal, axis):
    hand = (None, *geometry(a, "WillScarlet", side))
    changes = solve_arm(
        a,
        side,
        w[keys],
        px,
        hand,
        (np.ones(len(keys), bool), goal, axis),
        np.arange(len(keys)),
    )
    for name, delta in changes.items():
        key = name, "rotation"
        tr[key][keys] = (
            Rotation.from_quat(tr[key][keys]) * Rotation.from_rotvec(delta)
        ).as_quat()


def shield(a, px, tr, t, ids, name):
    w = world_matrices(a, tr)
    s = w[:, a.names["Shield"]]
    center = s[:, :3, 3] * px
    axis = s[:, :3, 1].copy()
    normal = s[:, :3, 2].copy()
    moving = name == "RaisingShield"
    if moving:
        keys = ids[:-1]
        # Draw clear of the right shoulder, then tip the top away from the head.
        center[keys[1:]] = [
            [-18.5, 35, 5],
            [-13, 31.7, 22.6],
            [-4, 24.6, 22.6],
            [-0.9, 24, 20.6],
        ]
        normal[keys[1:]] = [
            [-0.98, -0.21, 0.04],
            [-0.19, 0.43, 0.87],
            [0, 0.24, 0.97],
            [-0.04, 0.16, 0.98],
        ]
        axis[keys[1:]] = [
            [0.51, 0.67, -0.54],
            [0.63, 0.73, -0.27],
            [0.07, 0.95, -0.31],
            [0.1, 0.98, -0.17],
        ]
        # Guide the wrist around the outside of the shoulder instead of
        # letting a large pronation carry the board through the forearm.
        k = (keys[1] + keys[2]) // 2
        center[k] = [-19, 35, 14]
        axis[k] = [0.45, 0.84, -0.36]
        normal[k] = [-0.83, 0.1, 0.54]
        # Keep the elbow below the shoulder during the catch.
        for node in ("RightArm", "RightForeArm", "RightHand"):
            v = tr[node, "rotation"]
            low, high = keys[0] + 1, keys[2]
            v[low : high + 1] = v[keys[2]]
        w = world_matrices(a, tr)
        # Catch the grip while the board still rests against his back.
        start, end = keys[:2]
        catch = start + round((end - start) * 0.38)
        side = start + round((end - start) * 0.68)
        center[catch] = [-11, 31, -8.5]
        normal[catch] = [-0.38, -0.08, -0.92]
        axis[catch] = [0.57, 0.82, -0.1]
        center[side] = [-16.4, 32, -5.7]
        normal[side] = [-0.73, -0.28, -0.62]
        axis[side] = [0.52, 0.79, -0.35]
        ids = np.sort(np.append(ids, [catch, side, k]))

    else:
        keys = ids[:-1]
        normal[:] = [-0.04, 0.17, 0.98]
        axis[:] = [0.08, 0.98, -0.18]
        center += [1.25, 0, 1.9]
    frame = plane_frame(axis, normal)
    valid = keys
    if moving:
        begin, end = sorted([catch, keys[-1]])
        valid = np.arange(begin, end + 1)
        knots = ids[(ids >= begin) & (ids <= end)]
        phase = t[valid]
        center[valid] = np.column_stack(
            [np.interp(phase, t[knots], x[knots]) for x in center.T]
        )
        frame[valid] = Slerp(t[knots], frame[knots])(phase)
        ids = np.union1d(ids, valid)
    ik(
        a,
        tr,
        px,
        w,
        "Right",
        valid,
        center[valid] - frame.as_matrix()[valid, :, 2] * 2.2,
        frame.as_matrix()[valid, :, 1],
    )
    tr["Shield", "rotation"][valid] = frame.as_quat()[valid]
    for node in ("RightShoulder", "RightArm", "RightForeArm", "RightHand", "Shield"):
        q = tr[node, "rotation"]
        q[-1] = q[-2 if moving else 0]
        tr[node, "rotation"] = Slerp(t[ids], Rotation.from_quat(q[ids]))(t).as_quat()
    if moving:
        end = catch
        ramp = np.arange(min(start, end), max(start, end) + 1)
        u = ((t[ramp] - t[start]) / (t[end] - t[start]))[:, None]
        tr["Shield", "translation"][ramp] = (
            (1 - u) * center[start] + u * center[end]
        ) / px
        for (node, kind), v in tr.items():
            if node.startswith("RightCurl") and kind == "rotation":
                v[valid] = v[keys[1]]
                v[ramp] = Slerp([0, 1], Rotation.from_quat(v[[start, catch]]))(
                    u[:, 0]
                ).as_quat()


def lower_shield(a, d, px, tr, t, ids):
    # The return uses the same five poses in reverse, with its own waits
    # and body motion. Carry the local arm solution back along that path
    # to avoid flipping the elbow to the opposite IK branch.
    raise_clip = next(c for c in d["animations"] if c["name"] == "RaisingShield")
    clock, draw, _ = read(a, raise_clip)
    native = game_keys(raise_clip["extras"], clock)
    draw = {k: v.astype(float) for k, v in draw.items()}
    shield(a, px, draw, clock, native, "RaisingShield")
    phase = np.interp(t, t[ids[:-1]], clock[native[-2::-1]])
    for (node, kind), v in tr.items():
        if node not in (
            "RightShoulder",
            "RightArm",
            "RightForeArm",
            "RightHand",
            "Shield",
        ) and not node.startswith("RightCurl"):
            continue
        src = draw[node, kind]
        if kind == "rotation":
            v[:] = Slerp(clock, Rotation.from_quat(src))(phase).as_quat()
        elif kind == "translation":
            v[:] = np.column_stack([np.interp(phase, clock, x) for x in src.T])


def hatchet(a, tr, px, ids, name):
    # The axe is absent in the middle sprite. Keep its haft in the palm
    # throughout the draw instead of spinning up from the world origin.
    lower = name == "TransitionLoweringSword"
    if lower:
        for (node, kind), v in tr.items():
            if (
                node in ("LeftShoulder", "LeftArm", "LeftForeArm", "LeftHand")
                and kind == "rotation"
            ):
                v[ids[2]] = Slerp([0, 1], Rotation.from_quat(v[ids[2:4]]))(
                    0.86
                ).as_quat()
    w = world_matrices(a, tr)
    palm, _ = grip(a, px, w, "Stuteley", "Right")
    rot = tr["Hatchet", "rotation"]
    key = ids[0 if lower else -2]
    base = Rotation.from_quat(rot[key])
    wrist = Rotation.from_matrix(
        unit(w[:, a.names["RightHand"], :3, :3].transpose(0, 2, 1)).transpose(0, 2, 1)
    )
    rot[:] = (wrist * wrist[key].inv() * base).as_quat()
    tr["Hatchet", "translation"][:] = palm / px


def transfer(a, tr, px, t, ids, name):
    # The shaft slides out of the left palm into the right. Align both
    # wrists with it at the catch, six pixels apart along the handle.
    i, j = ids[1:3] if name == "TransitionRaisingSword" else ids[5:3:-1]
    k = (i + j) // 2
    w = world_matrices(a, tr)
    direction = unit(np.array([[1.0, 0.34, 0.12]]))
    right = np.array([[-4.5, 29.0, 10.4]])
    knots = np.sort([i, k, j])
    span = np.arange(min(i, j), max(i, j) + 1)
    for side, goal in (("Left", right + 6 * direction), ("Right", right)):
        ik(a, tr, px, w, side, np.array([k]), goal, direction)
        for (node, kind), v in tr.items():
            if kind != "rotation" or not node.startswith(side):
                continue
            if node.startswith(side + "Curl"):
                target = i if side == "Left" else j
                # A sliding grasp cannot close all the way.
                v[k] = Rotation.from_rotvec(
                    Rotation.from_quat(v[target]).as_rotvec()
                    * (0.88 if side == "Left" else 1.0)
                ).as_quat()
            elif node[len(side) :] not in ("Shoulder", "Arm", "ForeArm", "Hand"):
                continue
            v[span] = Slerp(t[knots], Rotation.from_quat(v[knots]))(t[span]).as_quat()
    right_side = (t - t[k]) * (j - i) >= 0
    return {("Flail", "Left"): ~right_side, ("Flail", "Right"): right_side}, np.clip(
        (t - t[i]) / (t[k] - t[i]), 0, 1
    ) * 6


STOWED = {
    "StandingUp",
    "ExtractingArrowUpright",
    "ExtractingArrowCrouched",
    "ExtractingArrowSword",
    "FallingInHole",
    "JumpingDown",
    "WriggleUnderNet",
    "Strangling",
    "BeingDroppedPeasantC",
    "TransitionWaitingCrouchedClimbingWallDownCrenel",
    "ExecutingSword",
}


def back_clearance(a, px, tr, loop):
    # Preserve the diagonal angle, moving only perpendicular to the shield
    # where the shoulders or bent torso emerge through the outer face.
    w = world_matrices(a, tr)
    vertices = np.unique(np.rint(a.v * px / 1.65), axis=0, return_index=True)[1]
    mats = np.zeros((len(vertices), len(a.ids), 4), dtype="f")
    np.add.at(
        mats,
        (np.arange(len(vertices))[:, None], a.j[vertices]),
        a.w[vertices, :, None] * a.coords[vertices, None, :],
    )
    B = (w[:, a.ids] @ a.inv)[:, :, :3]
    body = (
        mats.reshape(len(vertices), -1)
        @ B.transpose(1, 3, 0, 2).reshape(len(a.ids) * 4, -1).astype("f")
    ).reshape(len(vertices), -1, 3).transpose(1, 0, 2) * px
    shield = w[:, a.names["Shield"]]
    local = (body - shield[:, None, :3, 3] * px) @ shield[:, :3, :3]
    x, y, z = local.transpose(2, 0, 1)
    inside = (abs(x) < 7.8) & (y < 12.5 - abs(x) * 0.165) & (y > -12.5 + abs(x) * 1.09)
    dz = np.clip(np.where(inside, z, 0).max(1) - 0.55, 0, 4)
    dz = gaussian_filter1d(dz[:-1], 0.8, mode="wrap" if loop else "nearest")
    dz = np.append(dz, dz[0 if loop else -1])
    tr["Shield", "translation"] += dz[:, None] * shield[:, :3, 2] / px


def reseat(a, px, tr, bank, active, slide=None):
    w = world_matrices(a, tr)
    error = np.zeros(len(w))
    for (prop, side), held in active.items():
        if not held.any():
            continue
        point, axis = grip(a, px, w, bank, side)
        m = w[:, a.names[prop]]
        delta = turn(unit(m[:, :3, 1]), axis)
        q = Rotation.from_rotvec(delta) * Rotation.from_quat(tr[prop, "rotation"])
        if slide is not None and side == "Left":
            point -= slide[:, None] * axis
        if prop == "Shield":
            point += q.as_matrix()[:, :, 2] * 2.2
        e = np.maximum(norm(delta)[:, 0] * 5, norm(m[:, :3, 3] * px - point)[:, 0])
        error[held] = np.maximum(error[held], e[held])
        tr[prop, "rotation"][held] = q.as_quat()[held]
        tr[prop, "translation"][held] = point[held] / px
    if ("Flail", "translation") in tr:
        visible = norm(tr["Flail", "scale"])[:, 0] > 0.01
        error = np.maximum(error, repair_links(tr, px, visible))
    return error


def refine(a, bank, px, tr, t, im, active, slide=None):
    reseat(a, px, tr, bank, active, slide)
    for _ in range(8):
        mid = sample(tr, im)
        masks = {k: v[1:] & v[:-1] for k, v in active.items()}
        between = None
        if slide is not None:
            between = (slide[:-1] + slide[1:]) * 0.5
            masks["Flail", "Left"] = ~masks["Flail", "Right"]
        selected = reseat(a, px, mid, bank, masks, between) > 0.075
        if slide is not None:
            slide = insert(slide, between, selected)
        if not selected.any():
            return t, tr
        t = insert(t, (t[:-1] + t[1:]) * 0.5, selected)
        tr = {k: insert(v, mid[k], selected) for k, v in tr.items()}
        active = {k: insert(v, masks[k], selected) for k, v in active.items()}
    raise ValueError("Held object drift did not converge")


def write(a, d, data, c, tr, t):
    index = len(d["accessors"])
    d["accessors"].append(
        dict(
            bufferView=len(d["bufferViews"]),
            componentType=5126,
            count=len(t),
            type="SCALAR",
            min=[float(t[0])],
            max=[float(t[-1])],
        )
    )
    d["bufferViews"].append(dict(buffer=0, byteOffset=len(data), byteLength=t.nbytes))
    data.extend(t.tobytes())
    for s in c["samplers"]:
        s["input"] = index
    for (node, kind), v in tr.items():
        append_track(d, data, c, (a.names[node], kind), v.astype("<f4"))


def build(path, output):
    bank = path.stem
    if bank not in COLLISIONS or path.resolve() == output.resolve():
        raise ValueError("Provide separate output for a supported outlaw")
    a, d = subset(path, ())
    px = prop_scale(a, bank)
    data = bytearray(a.data)
    skin = HandSurfaces(a)
    # Read the draw before its samplers are replaced in the output.
    for c in sorted(d["animations"], key=lambda c: c["name"] != "LoweringShield"):
        name = c["name"]
        t, tr, im = read(a, c)
        ids = game_keys(c["extras"], t)
        tr = {k: v.astype(float) for k, v in tr.items()}
        if name in COLLISIONS[bank]:
            spread(a, tr, im, skin, px, c["extras"]["loop"])
        elif bank == "WillScarlet" and "Shield" in name and name != "ParryingShield":
            if name == "LoweringShield":
                lower_shield(a, d, px, tr, t, ids)
            else:
                shield(a, px, tr, t, ids, name)
            right = (
                Rotation.from_quat(tr["RightCurl1", "rotation"]).magnitude()
                > 0.999 * GRIPS[bank, "Right"][2][0]
            )
            active = {
                ("Shield", "Right"): right,
                ("Flail", "Left"): np.ones(len(t), bool),
            }
            t, tr = refine(a, bank, px, tr, t, im, active)
        elif name in ("TransitionRaisingSword", "TransitionLoweringSword"):
            if bank == "Stuteley":
                hatchet(a, tr, px, ids, name)
                active = {("Hatchet", "Right"): np.ones(len(t), bool)}
                t, tr = refine(a, bank, px, tr, t, im, active)
            else:
                active, slide = transfer(a, tr, px, t, ids, name)
                t, tr = refine(a, bank, px, tr, t, im, active, slide)
        elif bank != "WillScarlet" or name not in STOWED:
            continue
        if bank == "WillScarlet" and name in STOWED:
            back_clearance(a, px, tr, c["extras"]["loop"])
        write(a, d, data, c, tr, t)
    save(output, d, data)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("path", type=Path)
    p.add_argument("output", type=Path)
    build(**vars(p.parse_args()))
