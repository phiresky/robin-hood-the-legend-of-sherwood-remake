"""Restore a natural grip and retain native sprite timing on a clean crossbowman.

Run in output/cast after restore_body.build. Use a separate output path. The
solve uses the Crossbowman00 reference sprites, CPU PyTorch and EGL compute.
The shared grip follows the weapon across the entire bank. Detailed pose
fitting is limited to the actions in solve() and their aliases. For the
playback checks, set STOCK_RESTORE_INPUT and STOCK_RESTORE_OUTPUT to these
two GLBs and run python -m unittest test_stock_restore in the same directory.
"""

import argparse
from pathlib import Path

import numpy as np
from armfit import align, unit
from batches import height, reference_height
from carryfit import subset
from reconstruct_bow import _axes, _loose
from repair_cast import append_track, save, tracks_for, validate
from scipy.spatial.transform import Rotation, Slerp
from stock_hands import SIDES
from stock_playback import sample_tracks, sampled_distances, world_matrices
from stock_restore_melee import (
    FAST,
    FIGHT,
    MATCHED,
    SWEEP,
    WIDE,
    elbow_offset,
    join_poses,
    swing,
)
from stock_restore_rig import replace_weapon, rig, sleeve_tracks

BANK = "Crossbowman00"
STOCK = "Crossbow"
PARTS = ("Crossbow bolt", "Left crossbow string", "Right crossbow string")

CARRY = (
    "WaitingUpright",
    "WaitingAlerted",
    "WalkingUpright",
    "WalkingAlerted",
    "RunningUpright",
    "WalkingStairs",
    "Turning",
    "TransitionEquipBow",
    "TransitionUnequipBow",
    "AimingWithBowLeaningOut",
    "ShootingWithBowLeaningOut",
)
GAIT = (
    "TransitionWaitingUprightWalkingUpright",
    "TransitionWalkingUprightWaitingUpright",
    "TransitionWalkingUprightRunningUpright",
    "TransitionWaitingUprightRunningUpright",
    "TransitionRunningUprightWalkingUpright",
    "TransitionRunningUprightWaitingUpright",
    "TransitionWaitingAlertedWalkingAlerted",
    "TransitionWalkingAlertedWaitingAlerted",
    "TransitionWalkingAlertedRunningAlerted",
    "TransitionWaitingAlertedRunningAlerted",
    "TransitionRunningAlertedWalkingAlerted",
    "TransitionRunningAlertedWaitingAlerted",
    "TurningAlerted",
    "WalkingStairsAlerted",
)
ALERT = (
    "TransitionLoadingBow",
    "TransitionLoweringBowLeaningOut",
    "TransitionRaisingSword",
    "TransitionLoweringSword",
    "WalkingSword",
    "WalkingBackwardsSword",
    "StrafingRightSword",
    "StrafingLeftSword",
    "WaitingUprightBoredRandom",
    "TransitionWaitingAlertedWaitingUprightOfficer",
    "LookingRight",
    "LookingLeft",
    "LookingRightAlerted",
    "LookingLeftAlerted",
)


def clock(a, c):
    """Playback files can have extra samples between native frames."""
    native = np.r_[0, np.cumsum([f[0] + 1 for f in c.extras["frames"]]) * 0.04]
    t = a.get(c.samplers[0].input).ravel()
    ids = abs(native[:, None] - t).argmin(1)
    if np.max(abs(native - t[ids])) > 1e-4 or any(
        not np.array_equal(t, a.get(s.input).ravel()) for s in c.samplers
    ):
        raise ValueError(f"{c.name}: missing native key or mixed sample clocks")
    return t, ids


def solve(a, px):
    import torch
    from sequence_fit import masks
    from spatial_splat import Renderer
    from stock_restore_fit import HandSolve

    torch.set_num_threads(1)
    clips = {c.name: c for c in a.a.animations}
    backend = Renderer(directions=[i for i in range(16) if i % 4 != 3])
    table = {}
    try:
        for name in (*CARRY, "ShootingWithBow", *GAIT, *ALERT, *FIGHT):
            c = clips[name]
            _, indices = clock(a, c)
            w = world_matrices(a, tracks_for(a, c))[indices[:-1]]
            cases = masks(BANK, c)
            if name == "ShootingWithBow":
                w = w[[0, 2]]
                cases = cases[[0, 2]]
            print(f"Fitting {name} ({len(w)} poses)", flush=True)
            solver = HandSolve(
                a, px, w, cases, backend, action=name, loop=c.extras["loop"]
            )
            short = (
                name in (*GAIT, *ALERT, *FIGHT) or name.endswith("BowLeaningOut")
            ) and name != "TransitionRunningAlertedWalkingAlerted"
            table[name] = solver.solve((44, 40, 44)) if short else solver.solve()
    finally:
        backend.close()
    return table


def aliases(table):
    """Share identical waiting and drawn poses across action boundaries."""
    result = table.copy()
    canonical = {
        "WaitingUpright": ("LookingRight", "LookingLeft", "WaitingUprightBoredRandom"),
        "WaitingAlerted": ("LookingRightAlerted", "LookingLeftAlerted"),
    }
    for source, actions in canonical.items():
        for name in actions:
            if source in table and name in table:
                result[name] = table[name].copy()
                result[name][[0, -1]] = table[source][0]
    if "WaitingAlerted" in table:
        for name, k in (("TransitionRaisingSword", -1), ("TransitionLoweringSword", 0)):
            if name in table:
                result[name] = table[name].copy()
                result[name][k] = table["WaitingAlerted"][0]
    # These boundaries repeat the same pose across every native view.
    # Preserve the stride endpoints of the other run and walk transitions.
    for mode in ("Upright", "Alerted"):
        idle = "Waiting" + mode
        if idle not in table:
            continue
        edges = [
            (f"Transition{idle}Walking{mode}", 0),
            (f"TransitionWalking{mode}{idle}", -1),
            (f"TransitionRunning{mode}{idle}", -1),
        ]
        if mode == "Upright":
            edges.append(("TransitionRunningUprightWalkingUpright", -1))
        for name, key in edges:
            if name in table:
                result[name] = table[name].copy()
                result[name][key] = table[idle][0]
    if "TransitionRunningUprightWaitingUpright" in table:
        # All sixteen facings repeat the first five braking poses. Stop
        # before the recovery keys and keep the fall's own event clock.
        result["FallingInHole"] = table["TransitionRunningUprightWaitingUpright"][:5]
    if "WaitingUpright" in table:
        standby = table["WaitingUpright"]
        result["WaitingUprightBored"] = result["Weeping"] = standby
        result["GatheringSoldiers"] = standby[:1]
        for name in (
            "TransitionWaitingUprightBoredWaitingUpright",
            "TransitionWaitingUprightWaitingUprightBored",
        ):
            result[name] = standby[[0, 0]]
    if "WaitingAlerted" in table:
        alert = table["WaitingAlerted"]
        result["WaitingSword"] = alert
        if "ShootingWithBow" in table:
            # The frozen aiming pose also holds through the action event.
            # Only the next key shows the discharged string and empty rail.
            aim, release = table["ShootingWithBow"]
            shot = np.stack([aim, aim, release, alert[0]])
            for suffix in ("", "Up"):
                result["AimingWithBow" + suffix] = shot[:1]
                result["ShootingWithBow" + suffix] = shot
            for name in ("TransitionRaisingBow", "TransitionLoweringBow"):
                result[name] = shot[:1]
            if "TransitionLoweringBowLeaningOut" in table:
                # The downward shot starts in the lowered hold, then
                # returns to level. The raise retraces the same three keys.
                low = table["AimingWithBowLeaningOut"][0]
                mid = table["TransitionLoweringBowLeaningOut"][1]
                transition = np.stack([aim, mid, low])
                result["TransitionLoweringBowLeaningOut"] = transition
                result["TransitionRaisingBowLeaningOut"] = transition[::-1]
                fired = table["ShootingWithBowLeaningOut"][2]
                result["ShootingWithBowLeaningOut"] = np.stack([low, low, fired, aim])
            if "TransitionLoadingBow" in table:
                # The last loaded frame is the held shot. Unloading uses
                # the same motions in reverse, skipping the cocking keys.
                loaded = table["TransitionLoadingBow"].copy()
                loaded[-1] = aim
                result["TransitionLoadingBow"] = loaded
                result["TransitionUnloadBow"] = loaded[
                    [15, 14, 13, 12, 11, 10, 2, 1, 0]
                ]
    result.update(join_poses(table))
    return result


def interpolate(values, kind, t, idx):
    if len(idx) == len(t):
        return values
    if kind == "rotation":
        return Slerp(t[idx], Rotation.from_quat(values))(t).as_quat()
    return np.column_stack([np.interp(t, t[idx], y) for y in values.T])


def pose_tracks(a, c, tr, poses):
    """Reconstruct the local channels with the original child visibility."""
    t, idx = clock(a, c)
    if len(poses) + 1 != len(idx):
        raise ValueError(f"{c.name}: native pose count changed")
    poses = np.concatenate([poses, poses[[0 if c.extras["loop"] else -1]]])
    parent = {child: i for i, node in enumerate(a.nodes) for child in node.children}
    keys = {}
    for i in a.ids:
        name = a.nodes[i].name
        m = np.linalg.solve(poses[:, parent[i]], poses[:, i])
        if (name, "rotation") in tr:
            keys[name, "rotation"] = Rotation.from_matrix(m[:, :3, :3]).as_quat()
        if (name, "translation") in tr:
            keys[name, "translation"] = m[:, :3, 3]

    m = poses[:, a.names[STOCK]]
    scale = np.linalg.norm(m[:, :3, :3], axis=1)
    if np.any(scale < 1e-6) or np.any(tr[STOCK, "scale"] < 1e-6):
        raise ValueError(f"{c.name}: cannot fit a hidden crossbow")
    keys[STOCK, "translation"] = m[:, :3, 3]
    keys[STOCK, "rotation"] = Rotation.from_matrix(
        m[:, :3, :3] / scale[:, None, :]
    ).as_quat()
    keys[STOCK, "scale"] = scale
    result = tr.copy()
    for key, values in keys.items():
        result[key] = interpolate(values, key[1], t, idx)
    # Transport the original string halves and bolt in the stock's local
    # frame. This preserves draw length, release, and intermediate samples.
    old = Rotation.from_quat(tr[STOCK, "rotation"])
    new = Rotation.from_quat(result[STOCK, "rotation"])
    ratio = result[STOCK, "scale"] / tr[STOCK, "scale"]
    for part in PARTS:
        if (part, "rotation") not in tr:
            continue
        rel = old.inv().apply(tr[part, "translation"] - tr[STOCK, "translation"])
        result[part, "translation"] = result[STOCK, "translation"] + new.apply(
            rel * ratio
        )
        if part != "Crossbow bolt":
            result[part, "scale"] = tr[part, "scale"] * ratio
        result[part, "rotation"] = (
            new * old.inv() * Rotation.from_quat(tr[part, "rotation"])
        ).as_quat()
    if c.name.startswith("ShootingWithBow"):
        _loose(result, "Crossbow bolt", len(t) - 1)
    return result


def closure(a, px, tr, w):
    if (STOCK, "rotation") not in tr:
        return np.zeros((len(w), 2))
    axis = Rotation.from_quat(tr[STOCK, "rotation"]).as_matrix()
    gap = sampled_distances(a, w, tr, axis, px)
    # Ease the fingers open as a hand lets go. Do not bend the bind mesh.
    x = np.clip((4.8 - gap) / 2.8, 0, 1)
    return x * x * (3 - 2 * x)


def reach(a, w, side, target, hand, offset, follow=False):
    """Move a wrist while retaining the elbow plane and both segment lengths."""
    chain = [a.names[side + x] for x in ("Shoulder", "Arm", "ForeArm", "Hand")]
    shoulder, arm, fore, _ = chain
    start, elbow, wrist = w[chain[1:], :3, 3]
    upper = elbow - start
    lower = wrist - elbow
    axis = unit(target - start)
    length = np.linalg.norm(target - start)
    if length <= 1e-8:
        raise ValueError("Degenerate wrist target")
    along = (upper @ upper + length**2 - lower @ lower) / (2 * length)
    h2 = upper @ upper - along**2
    if h2 <= 0:
        raise ValueError("Interpolated wrist is beyond reach")
    pole = upper + offset
    tip = start + along * axis + unit(pole - (pole @ axis) * axis) * np.sqrt(h2)
    u = align(upper, tip - start) @ w[arm, :3, :3]
    if follow:
        # Preserve the local wrist roll. Keeping the old forearm in world
        # space here can twist the glove by a half turn in a wide sweep.
        turn = hand @ np.linalg.inv(w[chain[-1], :3, :3])
        f = align(turn @ lower, target - tip) @ turn @ w[fore, :3, :3]
    else:
        f = align(lower, target - tip) @ w[fore, :3, :3]
    for name, p, r in zip(
        ("Arm", "ForeArm", "Hand"),
        (w[shoulder, :3, :3], u, f),
        (u, f, hand),
        strict=True,
    ):
        yield (side + name, "rotation"), Rotation.from_matrix(
            np.linalg.solve(p, r)
        ).as_quat()


def playback(a, c, tr, px, steps=4):
    """Keep both wrists on the stock between the original sprite poses."""
    t, idx = clock(a, c)
    dense = sample_tracks(a, c, tr, steps)
    w = world_matrices(a, dense)
    times = np.interp(np.arange(len(w)) / steps, np.arange(len(t)), t).astype("<f4")
    basis = Rotation.from_quat(dense[STOCK, "rotation"]).as_matrix()
    origin = dense[STOCK, "translation"]
    # Ease the butt forward as it comes out from under the pauldron.
    arc = np.zeros(len(w))
    if c.name in ("ShootingWithBow", "ShootingWithBowUp"):
        phase = (times - t[idx[2]]) / (t[idx[3]] - t[idx[2]])
        arc = np.maximum(0, 4 * phase * (1 - phase))
        origin += (basis @ np.array([-0.15, -0.25, 1.6])) * (arc[:, None] / px)
    if c.name in ("TransitionLoadingBow", "TransitionUnloadBow"):
        # Clear the breastplate on the first downward sweep, and on the
        # corresponding return stroke when the bolt has been taken out.
        n = 0 if c.name == "TransitionLoadingBow" else len(idx) - 3
        phase = (times - t[idx[n]]) / (t[idx[n + 1]] - t[idx[n]])
        lift = np.maximum(0, 4 * phase * (1 - phase))
        origin += basis[:, :, 2] * (0.50 * lift[:, None] / px)
    if c.name in (
        "TransitionWaitingUprightWalkingUpright",
        "TransitionRunningUprightWaitingUpright",
        "TransitionRunningUprightWalkingUpright",
    ):
        # As the stock swings back across the chest, lead with the elbow
        # so the leather cap clears the inside of the sleeve.
        n = 0 if c.name.startswith("TransitionWaiting") else len(idx) - 3
        phase = (times - t[idx[n]]) / (t[idx[n + 1]] - t[idx[n]])
        arc = np.maximum(0, 3 * phase * (1 - phase))
    # Earlier repairs may already have inserted auxiliary samples. They
    # retain the timing, but their old wrist positions are not new anchors.
    knots = idx * steps
    for k in range(len(w) - 1):
        j = np.searchsorted(knots, k, side="right")
        i, end = knots[j - 1], knots[j]
        if k == i:
            continue
        f = (times[k] - times[i]) / (times[end] - times[i])
        if c.name in WIDE:
            swing(a, c.name, w, origin, basis, k, i, end, f, px)
        if c.name == "BeingStunnedSword" and i == knots[1]:
            # Push forward as the arms drop so the cap clears the right cuff.
            origin[k] += basis[k, :, 2] * (0.9 * 4 * f * (1 - f) / px)

        def carry(v, i=i, end=end, k=k, f=f):
            u = basis[i].T @ (v[i] - origin[i])
            d = basis[end].T @ (v[end] - origin[end])
            return origin[k] + basis[k] @ ((1 - f) * u + f * d)

        # Slerping the halves independently separates them. Move their
        # common nock with the shaft until the string reaches its brace.
        visible = dense.get(("Crossbow bolt", "scale"))
        held = visible is not None and visible[i].any()
        loose = held and not visible[end].any() and c.name.startswith("Shooting")
        phase = 0.449 / 0.95 if loose else 1.0
        for part in PARTS[1:]:
            tip = dense[part, "translation"]
            tip[k] = carry(tip)
            nock = carry(tip + w[:, a.names[part], :3, 1], f=min(f / phase, 1.0))
            delta = nock - tip[k]
            dense[part, "rotation"][k] = _axes(delta, basis[k, :, 1])
            dense[part, "scale"][k, 1] = np.linalg.norm(delta)
        if held:
            bolt = dense["Crossbow bolt", "translation"]
            bolt[k] = (
                nock
                if f <= phase
                else nock + (bolt[end] - nock) * ((f - phase) / (1.0 - phase))
            )
        for side, _ in SIDES:
            j = a.names[side + "Hand"]
            target = carry(w[:, j, :3, 3])
            orientation = basis[k] @ basis[i].T @ w[i, j, :3, :3]
            if c.name in WIDE:
                pole = elbow_offset(a, c.name, side, w, carry, basis, k, i, end, f, px)
            else:
                pole = -basis[k, :, 0] * 1.8 * arc[k] / px if side == "Right" else 0
            follow = side == "Left" and c.name in SWEEP
            for key, q in reach(a, w[k], side, target, orientation, pole, follow):
                dense[key][k] = q
    if c.name in ("TransitionLoadingBow", "TransitionUnloadBow"):
        # A hidden bolt still supplies the end of the last LINEAR segment.
        # Keep its origin on the rail until visibility switches off.
        string = PARTS[1]
        rod = Rotation.from_quat(dense[string, "rotation"]).as_matrix()[:, :, 1]
        dense["Crossbow bolt", "translation"] = (
            dense[string, "translation"] + rod * dense[string, "scale"][:, 1:2]
        )
    return dense, times


def draw_string(a, c, tr, px, steps):
    """Release the supporting glove, cock the bow and return to the stock."""
    w = world_matrices(a, tr)
    _, idx = clock(a, c)
    knots = idx * steps
    phase = np.interp(np.arange(len(w)), knots, np.arange(len(idx)))
    # The nock travels on frames 4 through 9. Take two native poses on
    # either side to open the fingers and swing the hand around the rail.
    grip = np.interp(phase, [2, 4, 9, 11], [0.0, 1.0, 1.0, 0.0])
    amount = 1 - 0.9 * np.sin(np.pi * grip) ** 0.83
    weight = grip**2 * (3 - 2 * grip)
    stock = Rotation.from_quat(tr[STOCK, "rotation"]).as_matrix()
    cord, palm = a.names[PARTS[1]], a.names["LeftHand"]
    for k in range(knots[2] + 1, knots[11]):
        v = weight[k]
        basis, origin = stock[k], tr[STOCK, "translation"][k]
        tip = (w[k, cord, :3, 3] - origin) @ basis * px
        nock = tip + w[k, cord, :3, 1] @ basis * px
        # Seat the curl a third of the way along the left string half.
        # Roll with the changing angle to keep the wrist behind the pull.
        z = unit(tip - nock)
        x = unit(np.cross([0, 1, 0], z))
        angle = -0.8 * np.clip((phase[k] - 5) / 4, 0, 1)
        frame = (
            np.column_stack([x, np.cross(z, x), z])
            @ Rotation.from_rotvec([0, 0, angle]).as_matrix()
        )
        hook = nock + (tip - nock) * 0.33 + frame @ [3.6, -2.2, 1.0]
        wrist = (w[k, palm, :3, 3] - origin) @ basis * px
        target = (1 - v) * wrist + v * hook + 4 * v * (1 - v) * np.array([2, -2, -1])
        turn = Rotation.from_rotvec(Rotation.from_matrix(frame).as_rotvec() * v)
        hand = basis @ turn.as_matrix() @ basis.T @ w[k, palm, :3, :3]
        for key, q in reach(a, w[k], "Left", origin + basis @ target / px, hand, 0):
            tr[key][k] = q
    return amount


def brace_stirrup(a, c, tr, steps):
    """Pitch the braced end forward just enough to clear the right boot."""
    w = world_matrices(a, tr)
    _, idx = clock(a, c)
    knots = idx * steps
    angle = np.interp(np.arange(len(w)), knots[[3, 4, 6, 7]], [0, -0.057, -0.057, 0])
    basis = Rotation.from_quat(tr[STOCK, "rotation"])
    for k in range(knots[3] + 1, knots[7]):
        turn = basis[k] * Rotation.from_rotvec([angle[k], 0, 0]) * basis[k].inv()
        pivot = w[k, a.names[STOCK], :3, 3]
        for part in (STOCK, *PARTS):
            pos, rot = tr[part, "translation"], tr[part, "rotation"]
            pos[k] = pivot + turn.apply(pos[k] - pivot)
            rot[k] = (turn * Rotation.from_quat(rot[k])).as_quat()
        for side, _ in SIDES:
            palm = w[k, a.names[side + "Hand"]]
            wrist = pivot + turn.apply(palm[:3, 3] - pivot)
            hand = turn.as_matrix() @ palm[:3, :3]
            for key, q in reach(a, w[k], side, wrist, hand, 0):
                tr[key][k] = q


def replace_clock(d, binary, clip, t):
    idx = len(d["accessors"])
    d["accessors"].append(
        {
            "bufferView": len(d["bufferViews"]),
            "type": "SCALAR",
            "componentType": 5126,
            "count": len(t),
            "min": [float(t[0])],
            "max": [float(t[-1])],
        }
    )
    d["bufferViews"].append(
        {"buffer": 0, "byteOffset": len(binary), "byteLength": t.nbytes}
    )
    binary.extend(t.tobytes())
    for sampler in clip["samplers"]:
        sampler["input"] = idx


def export(a, d, px, table, dst):
    binary = bytearray(a.data)
    bind = a.transforms()
    fingers, sleeves = rig(a, d, binary, px)
    replace_weapon(a, d, binary, px)
    for c, doc in zip(a.a.animations, d["animations"], strict=True):
        tr = tracks_for(a, c)

        def add(i, path, v, doc=doc):
            v = validate(v, path, len(v) - 1, doc["extras"]["loop"])
            append_track(d, binary, doc, (i, path), v)

        fitted = c.name in table
        draw = None
        if fitted:
            new = pose_tracks(a, c, tr, table[c.name])
            steps = 1
            if "playbackSubdivisions" in (a.a.asset.extras or {}) and c.name in (
                *GAIT,
                *ALERT,
                *FIGHT,
                *MATCHED,
                "FallingInHole",
                "TransitionUnloadBow",
                "TransitionRaisingBowLeaningOut",
                "ShootingWithBow",
                "ShootingWithBowUp",
                "ShootingWithBowLeaningOut",
                "WalkingStairs",
                "Turning",
                "TransitionEquipBow",
                "TransitionUnequipBow",
            ):
                steps = 24 if c.name.startswith("Shooting") else 4
                if c.name in FAST:
                    steps = 8
                new, t = playback(a, c, new, px, steps)
                replace_clock(d, binary, doc, t)
            if c.name == "TransitionLoadingBow":
                draw = draw_string(a, c, new, px, steps)
                brace_stirrup(a, c, new, steps)
            for key, values in new.items():
                if values is not tr[key]:
                    add(a.names[key[0]], key[1], values)
            tr = new
        w = world_matrices(a, tr)
        amount = closure(a, px, tr, w)
        if draw is not None:
            amount[:, 1] = draw
        if c.name in (
            "TransitionWaitingCrouchedClimbingLadderDown",
            "TransitionWaitingUprightClimbingLadderDownAlerted",
        ):
            # Keep the free fingers curled until the left hand has passed
            # the other glove. Opening on release cuts across its palm.
            t, idx = clock(a, c)
            hold = np.interp(t, t[idx[[0, 1, 3, 4]]], [0.0, 1.0, 1.0, 0.0])
            amount[:, 1] = np.maximum(amount[:, 1], hold)
        for k, (side, _) in enumerate(SIDES):
            if fitted:
                for i, q in sleeve_tracks(a, bind, w, side, sleeves[side]):
                    add(i, "rotation", q)
            if amount[:, k].any():
                for i, axis in fingers[side]:
                    add(
                        i,
                        "rotation",
                        Rotation.from_rotvec(amount[:, k, None] * axis).as_quat(),
                    )
    save(dst, d, binary)


def build(src, dst):
    if src.resolve() == dst.resolve() or not src.stem.startswith("Crossbowman"):
        raise ValueError("Use a restored crossbowman and a separate output path")
    a, d = subset(src, ("",))
    px = height(BANK) / reference_height(a.a.asset.extras, np.ptp(a.v[:, 1]))
    table = aliases(solve(a, px))
    export(a, d, px, table, dst)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("src", type=Path)
    p.add_argument("out", type=Path)
    args = p.parse_args()
    build(args.src, args.out)
