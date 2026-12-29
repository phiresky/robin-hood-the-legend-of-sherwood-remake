"""Level Tuck's gaze and keep his lower robe from rotating rigidly with his shins.

Run on the restored Tuck arm fit before foot_heading. Each thigh gets a
separate cloth joint so the original hip, leg and foot tracks stay intact.
"""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from scipy.spatial.transform import Rotation

from batches import height, reference_height
from carryfit import subset
from repair_cast import save
from soldier_restore import slot
from soldier_restore_arms import norm, unit
from soldier_restore_skin import smoothstep
from tuck_restore import NAME, timeline, write_track


def px(a):
    return height(NAME) / reference_height(a.a.asset.extras, np.ptp(a.v[:, 1]))


def adjust_head(a, m, delta):
    """Turn near the base of the skull, sharing the motion with the neck."""
    pivot, forward, lower, depth = 40.4, 0.48, 0.12, 1.35
    out = m.copy()
    h = a.names["Head"]
    j = a.names["neck"]
    bind = a.transforms()
    basis = m[..., h, :3, :3] @ np.linalg.inv(bind[h, :3, :3])
    center0 = np.array([-0.10, pivot, depth]) / px(a)
    center = m[..., h, :3, 3] + basis @ (center0 - bind[h, :3, 3])
    move = np.stack(
        [
            np.zeros_like(delta),
            -lower * np.asarray(delta) / 25.0,
            forward * np.asarray(delta) / 25.0,
        ],
        axis=-1,
    ) / px(a)
    for node, weight in [
        (j, 0.37),
        (h, 1),
        (a.names["head_end"], 1),
        (a.names["headfront"], 1),
    ]:
        theta = unit(basis[..., 0]) * np.radians(delta * weight)[..., None]
        R = (
            Rotation.from_rotvec(theta.reshape(-1, 3))
            .as_matrix()
            .reshape(*theta.shape[:-1], 3, 3)
        )
        v = m[..., node, :3, 3]
        out[..., node, :3, :3] = R @ m[..., node, :3, :3]
        out[..., node, :3, 3] = (
            center + (R @ (v - center)[..., None])[..., 0] + weight * move
        )
    return out


def fabric(a, m, weight):
    """Keep some shin rotation in the cloth to lift the rear hem during kicks."""
    up, down, travel, upward = 0.35, 0.21, 0.56, 0.74
    neutral, kick_gain, anchor, onset, spread = -0.072, 0.73, 5.25, 0.04, 0.63
    b = a.transforms()
    p = px(a)
    out = m.copy()
    hip = a.names["Hips"]
    hips = m[..., hip, :, :] @ np.linalg.inv(b[hip])
    R = hips[..., :3, :3]
    X = Rotation.from_euler("x", neutral).as_matrix()
    center = R @ X

    def rot(v):
        return (
            Rotation.from_rotvec(v.reshape(-1, 3))
            .as_matrix()
            .reshape(*v.shape[:-1], 3, 3)
        )

    def diff(r, x):
        return (
            Rotation.from_matrix((np.swapaxes(r, -2, -1) @ x).reshape(-1, 3, 3))
            .as_rotvec()
            .reshape(*x.shape[:-2], 3)
        )

    def blend(r, x, t):
        return r @ rot(diff(r, x) * np.asarray(t)[..., None])

    def mul(r, v):
        return (r @ v[..., None])[..., 0]

    for side, sign in [("Left", 1), ("Right", -1)]:
        upper = a.names[side + "UpLeg"]
        q = m[..., upper, :, :] @ np.linalg.inv(b[upper])
        A = blend(center, q[..., :3, :3], up)
        A = blend(q[..., :3, :3], A, weight)
        out[..., upper, :3, :3] = A @ b[upper, :3, :3]
        for name in ("Hem1", "Hem2"):
            j = a.names[side + name]
            joint = m[..., j, :, :] @ np.linalg.inv(b[j])
            prev = joint[..., :3, :3]
            pos = joint[..., :3, 3]
            pitch = np.arcsin((-prev[..., 1, 2]).clip(-1, 1))
            kick = smoothstep((pitch - onset) / spread)
            target = blend(center, prev, down + (1 - down) * kick * kick_gain)
            tgt = blend(prev, target, weight)
            # Lower cloth follows the shin partially, varying by vertical band.
            pivot = np.array([5.8 * sign, anchor, 0.3]) / p
            raw = mul(prev, pivot) + pos
            high = b[upper, :3, 3]
            waist = m[..., upper, :3, 3]
            drape = mul(A, pivot - high) + waist
            local = mul(np.swapaxes(R, -2, -1), raw - drape)
            fraction = travel + (1.0 - travel) * (0.28 + 0.7 * kick)
            scale = np.stack(
                [fraction, upward + (1.0 - upward) * kick, fraction], axis=-1
            )
            wish = drape + mul(R, local * scale)
            pt = raw + np.asarray(weight)[..., None] * (wish - raw)
            out[..., j, :3, :3] = tgt @ b[j, :3, :3]
            out[..., j, :3, 3] = pt + mul(tgt, b[j, :3, 3] - pivot)
    return out


def control(a, w, spans):
    """Suppress upward drift in neutral actions but preserve combat, falls and eating."""
    h = a.names["Hips"]
    j = a.names["Head"]
    bind = a.transforms()
    hip = w[:, h, 1, 3] * px(a)

    def turn(node):
        return w[:, node, :3, :3] @ np.linalg.inv(bind[node, :3, :3])

    tilt = np.degrees(np.arccos(turn(h)[:, 1, 1].clip(-1, 1)))
    pitch = np.degrees(np.arcsin(turn(j)[:, 1, 2].clip(-1, 1)))
    correction = 0.89 * np.maximum(pitch - 6.5, 0)
    correction *= smoothstep((hip - 15) / 5) * smoothstep((33 - tilt) / 12)
    active = np.zeros(len(w))
    weight = smoothstep((hip - 14) / 6) * smoothstep((36 - tilt) / 16)
    for name, sl in spans.items():
        if name.startswith(
            (
                "Walking",
                "WaitingUpright",
                "Running",
                "Turning",
                "Transition",
                "Pointing",
                "Paying",
                "Taking",
                "Dropping",
                "Throwing",
                "Unlocking",
            )
        ):
            active[sl] = 1.0
        if name.startswith(
            (
                "Being",
                "Dying",
                "Falling",
                "Rolling",
                "Standing",
                "WaitingCape",
                "Climbing",
                "Wriggle",
            )
        ):
            weight[sl] = 0
        # During ladder contact or the compressed part of a crouch transition,
        # keep the skinned opening attached to the raised sandal.
        if "ClimbingLadder" in name:
            weight[sl] = 0
        if name == "TransitionRunningUprightWalkingCrouched":
            weight[sl][5:] = 0
        if name == "TransitionWalkingCrouchedRunningUpright":
            weight[sl][:3] = 0
    correction *= active
    head = adjust_head(a, w, correction)
    head[correction < 1.0e-5] = w[correction < 1.0e-5]
    cloth = fabric(a, head, weight)
    return cloth, correction, weight


def build(src, dst):
    if src.name != NAME + ".glb" or dst.name != src.name:
        raise ValueError("Expected Friar Tuck.glb")
    if src.resolve() == dst.resolve() or dst.exists() and dst.samefile(src):
        raise ValueError("Use a separate output directory")
    a, d = subset(src, ("",))
    if len(a.v) != 34384 or "RightGrasp" not in a.names or "LeftDrape" in a.names:
        raise ValueError("Expected the restored Tuck wrist and mace fit")
    w, spans = timeline(a)
    motion, delta, weight = control(a, w, spans)
    binary = bytearray(a.data)

    def write(node, parent, bone, active, rotation_only=False):
        local = np.linalg.solve(parent, motion[:, bone])
        rot = local[:, :3, :3]
        Q = Rotation.from_matrix(
            rot / norm(rot.transpose(0, 2, 1))[:, None, :]
        ).as_quat()
        write_track(d, binary, node, "rotation", Q, spans, act=active)
        if not rotation_only:
            write_track(
                d, binary, node, "translation", local[:, :3, 3], spans, act=active
            )

    for b, p in [("neck", "Spine"), ("Head", "neck")]:
        node = a.names[b]
        write(node, motion[:, a.names[p]], node, delta > 0)
    j = a.j.copy()
    joints = list(a.ids)
    inv = list(a.inv)
    for side in ("Left", "Right"):
        thigh = a.names[side + "UpLeg"]
        child = len(d["nodes"])
        old = joints.index(thigh)
        d["nodes"][thigh].setdefault("children", []).append(child)
        d["nodes"].append({"name": side + "Drape"})
        j[j == old] = len(joints)
        joints.append(child)
        inv.append(a.inv[old])
        write(child, w[:, thigh], thigh, weight > 0, True)
        for k in ("Hem1", "Hem2"):
            node = a.names[side + k]
            write(node, w[:, a.names[side + "Leg"]], node, weight > 0)
    attr = d["meshes"][0]["primitives"][0]["attributes"]
    offset = slot(a, d, attr["JOINTS_0"], j)
    binary[offset : offset + j.nbytes] = j.tobytes()
    skin = d["skins"][0]
    skin["joints"] = joints
    acc = d["accessors"][skin["inverseBindMatrices"]]
    mat = np.asarray(inv, dtype="<f4").transpose(0, 2, 1)
    acc["count"] = len(inv)
    d["bufferViews"][acc["bufferView"]] = {
        "buffer": 0,
        "byteOffset": len(binary),
        "byteLength": mat.nbytes,
    }
    binary.extend(mat.tobytes())
    dst.parent.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(dir=dst.parent) as tmp:
        staged = Path(tmp) / dst.name
        save(staged, d, binary)
        b, _ = subset(staged, ("",))
        result, _ = timeline(b)
        if not np.allclose(a.skin(a.transforms()), b.skin(b.transforms()), atol=2.0e-6):
            raise ValueError("Bind geometry changed")
        for bone in (
            "Mace",
            "LeftFoot",
            "RightFoot",
            "LeftUpLeg",
            "RightUpLeg",
            "LeftHand",
            "RightHand",
        ):
            if not np.array_equal(result[:, b.names[bone]], w[:, a.names[bone]]):
                raise ValueError(f"{bone} moved during the cloth pass")
        staged.replace(dst)
    print(
        f"Tuck adjusted gaze on {np.count_nonzero(delta)} keys and hem on {np.count_nonzero(weight)} keys"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("dst", type=Path)
    build(**vars(parser.parse_args()))
