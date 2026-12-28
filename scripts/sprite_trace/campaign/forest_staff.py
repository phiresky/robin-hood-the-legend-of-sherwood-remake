"""Fit forest Robin's hands to the staff, including the draw, return and airborne release."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from scipy.spatial.transform import Rotation

from carryfit import subset
from greatsword_hands import fit_grip
from guard_bank import solve
from halberd_hands import Palm, articulate, frame, prop_scale
from pixel_guard import rejected
from repair_cast import refit, tracks_for
from spatial_splat import Renderer
from stock_playback import world_matrices
from town_jump import join_arm

# The gloves have distinct meshes. Fit each thumb gap and the three finger
# pivots independently, retaining the same weights throughout the animation.
PALMS = {
    "Right": Palm(
        frame("Right") @ np.array([0.59974, -3.15402, 0.6]),
        tuple(
            zip(
                (3.57262, 4.0911, 4.94249),
                np.degrees([1.36401, 1.31405, 1.25491]),
                strict=True,
            )
        ),
        (0.11982, -0.09642, -0.03065),
    ),
    "Left": Palm(
        frame("Left") @ np.array([-1.17778, -3.08831, 0.6]),
        tuple(
            zip(
                (3.66348, 4.7862, 5.64748),
                np.degrees([1.35226, 1.52863, 1.42576]),
                strict=True,
            )
        ),
        (0.18987, 0.37532, 0.06051),
    ),
}
ACTIONS = {
    "TransitionWaitingSwordParryingSword",
    "TransitionParryingSwordWaitingSword",
    "TransitionWaitingSwordJumpingLongSword",
    "TransitionJumpingLongSwordWaitingSword",
    "JumpingLongSword",
    "WaitingSword",
    "WalkingSword",
    "WalkingBackwardsSword",
    "StrafingRightSword",
    "StrafingLeftSword",
    "ParryingSword",
    "TransitionRaisingSword",
    "TransitionLoweringSword",
    "StrikingSemiroundLeftSword",
    "StrikingSemiroundRightSword",
    "StrikingStraightSword",
    "StrikingStraightStrongSword",
    "StrikingLeftSword",
    "StrikingRightSword",
    "StrikingRoundRightSword",
    "StrikingRoundLeftSword",
}
STRIKES = {n for n in ACTIONS if n.startswith("Striking")}


def offsets(right, left):
    """Retain the two-hand midpoint, preventing palm crossings during swings."""
    mid = (right + left) / 2
    half = np.clip((right - left) / 2, 3.4, 11.0)
    return mid + half, mid - half


def contacts(name, side, count):
    closed = np.ones(count, bool)
    if side == "Left" and "JumpingLongSword" in name:
        closed[:] = False
    if name == "TransitionRaisingSword":
        closed[: 1 if side == "Right" else 6] = False
    if name == "TransitionLoweringSword":
        closed[-1] = False
        if side == "Left":
            # The left hand releases, then catches above the right shoulder.
            closed[1] = False
    return closed


def fit(a, w, spans, edges, bind, px, side, spear):
    staff = w[:, a.names["Staff"]]
    origin = staff[:, :3, 3] * px
    axis = staff[:, :3, 1].copy()
    axis /= np.linalg.norm(axis, axis=1, keepdims=True).clip(min=1e-8)

    def project(arm):
        h = a.names[arm + "Hand"]
        point = w[:, h, :3, 3] * px + w[:, h, :3, :3] @ np.linalg.solve(
            bind[h, :3, :3], PALMS[arm].center
        )
        return ((point - origin) * axis).sum(1)

    right, left = project("Right"), project("Left")
    ordered = offsets(right, left)
    dist = right if side == "Right" else left
    held = np.zeros(len(w), bool)
    for n in ACTIONS:
        z = spans[n]
        held[z] = contacts(n, side, z.stop - z.start)
        if n in STRIKES:
            dist[z] = ordered[int(side == "Left")][z]
    if side == "Left":
        k = spans["TransitionWaitingSwordParryingSword"].start
        dist[k] += np.sign(dist[k]) * 1.15
    # Move the support hand farther down the staff as it rises over the head.
    sep = 0.0 if side == "Right" else -20.0
    dist[spans["ParryingSword"]] = sep
    for n in (
        "TransitionWaitingSwordParryingSword",
        "TransitionParryingSwordWaitingSword",
    ):
        z = spans[n]
        k = z.stop - 1 if n.startswith("TransitionWaiting") else z.start
        dist[k] = sep
        dist[z.start + 1] = 0.5 * (dist[z.start + 1] + sep)
    goal = origin + axis * dist[:, None]
    return fit_grip(
        a,
        w,
        edges,
        bind,
        px,
        side,
        spear,
        held,
        goal,
        axis,
        0.0,
        palm_offset=PALMS[side].center,
        lock_axis=True,
        speed_limit=5.7,
        speed_weight=90,
    )


def join_jump(src, dst):
    actor, _ = subset(src, ("WaitingSword",))
    ref = tracks_for(
        actor, next(c for c in actor.a.animations if c.name == "WaitingSword")
    )

    def join(b, c, a, tr, orig):
        join_arm(
            a,
            tr,
            ref,
            0,
            world_matrices(a, tr)[0],
            world_matrices(a, ref)[0],
            a.names["Hips"],
            (10.85, 15.5),
            prop_scale(a, b),
            "Left",
        )

    refit(src, dst, only={"TransitionWaitingSwordJumpingLongSword"}, hook=join)


def hold(a, tr, w0, px, held):
    """Project the pose back to each fixed wrist using damped least squares."""
    for side in held:
        bones = [side + t for t in ("Shoulder", "Arm", "ForeArm", "Hand")]
        ids = [a.names[b] for b in bones]
        parent = next(i for i, node in enumerate(a.nodes) if ids[0] in node.children)
        t = w0[:, ids[-1], :3, 3] * px
        world = world_matrices(a, tr)[:-1]
        m = world[:, ids][:, :, :3, :3]
        p = world[:, ids][:, :, :3, 3] * px
        old = np.linalg.solve(m[:, :3], np.diff(p, axis=1)[..., None])
        rel = np.linalg.solve(m[:, :2], m[:, 1:3])
        for _ in range(10):
            delta = t - p[:, 3]
            if np.linalg.norm(delta, axis=1).max() < 0.0002:
                break
            J = np.cross(
                np.eye(3)[None, None], (p[:, 3:] - p[:, :3])[:, :, None, :]
            ).reshape(len(p), 9, 3)
            J[:, :3] *= 0.32
            turn = J @ np.linalg.solve(
                J.transpose(0, 2, 1) @ J + np.eye(3) * 0.0004, delta[:, :, None]
            )
            turn[:, :3] *= 0.32
            q = (
                Rotation.from_rotvec(turn.reshape(-1, 3))
                .as_matrix()
                .reshape(len(p), 3, 3, 3)
            )
            for i in range(3):
                m[:, i] = q[:, i] @ (m[:, i] if i == 0 else m[:, i - 1] @ rel[:, i - 1])
                p[:, i + 1] = p[:, i] + (m[:, i] @ old[:, i]).squeeze(-1)
            rel = np.linalg.solve(m[:, :2], m[:, 1:3])
        m[:, 3] = w0[:, ids[3], :3, :3]
        for j, b in enumerate(bones):
            tr[b, "rotation"][:-1] = Rotation.from_matrix(
                np.linalg.solve(
                    world[:, parent, :3, :3] if j == 0 else m[:, j - 1], m[:, j]
                )
            ).as_quat()


def tighten(gpu, b, c, a, tr, orig):
    w0 = world_matrices(a, tr)[:-1]
    px = prop_scale(a, b)
    for _ in range(24):
        solve(
            gpu,
            b,
            c,
            a,
            tr,
            1,
            upper_only=False,
            mobile=True,
            toe_weight=100000,
            lock_ends=c.name.startswith("Transition"),
        )
        for key in tr:
            if key[0] == "Staff":
                tr[key][:] = orig[key]
        hold(
            a,
            tr,
            w0,
            px,
            ["Right"] if c.name.startswith("Transition") else ["Right", "Left"],
        )
    if "Striking" in c.name:
        from precision_feet import _place

        w = world_matrices(a, tr)[:-1]
        for side in ["Left", "Right"]:
            foot = side + "ToeBase"
            i = a.names[foot]
            for k, m in enumerate(w):
                delta = w0[k, i, :3, 3] - m[i, :3, 3]
                for key, q in _place(a, m, foot, delta).items():
                    tr[key][k] = q


def refine(src, dst, reference, *, retexture=False, prior=Path("../inverse")):
    if src.name != "RobinHood.glb" or dst.resolve() in (
        src.resolve(),
        reference.resolve(),
    ):
        raise ValueError("Provide forest Robin and a separate output")
    dst.parent.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(dir=dst.parent) as tmp:
        tmp = Path(tmp)
        if retexture:
            from town_archery import body_texture

            textured = tmp / src.name
            body_texture(src, textured, prior)
            src = textured
        seed = tmp / "seed" / src.name
        gripped = tmp / "gripped" / src.name
        joined = tmp / "joined" / src.name
        result = tmp / "result" / src.name
        gpu = Renderer()

        def strike(b, c, a, tr, orig):
            solve(gpu, b, c, a, tr, 24, upper_only=True, mobile=True)
            for key, v in tr.items():
                if key[0] == "Hips" or key[0].endswith(
                    ("Foot", "Leg", "ToeBase", "Hand")
                ):
                    v[:] = orig[key]

        try:
            refit(src, seed, only=STRIKES, hook=strike)
            articulate(seed, gripped, solver=fit, include_shoulder=True, palms=PALMS)
            join_jump(gripped, joined)
            targets = {
                "StrikingRightSword",
                "StrikingRoundRightSword",
                "StrikingSemiroundRightSword",
                "TransitionJumpingLongSwordWaitingSword",
            }
            refit(joined, result, only=targets, hook=lambda *args: tighten(gpu, *args))
        finally:
            gpu.close()
        bad = rejected(src.stem, reference, result)
        if bad:
            raise ValueError(bad)
        result.replace(dst)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("src", type=Path)
    p.add_argument("dst", type=Path)
    p.add_argument("reference", type=Path)
    p.add_argument("--retexture", action="store_true")
    args = p.parse_args()
    refine(args.src, args.dst, args.reference, retexture=args.retexture)
