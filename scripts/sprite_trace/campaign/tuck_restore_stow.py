"""Restore the mace hanging from Tuck’s belt while his hands are free.

Run on the restored Tuck guard fit before foot_heading, with CastViewer
available. The hand-held and stowed props share one mesh. No original
skin, animation sampler or material is edited.
"""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from scipy.ndimage import gaussian_filter1d
from scipy.spatial import cKDTree
from scipy.spatial.transform import Rotation

from carryfit import subset
from repair_cast import save
from repair_staff import images, silver
from soldier_restore_arms import norm, unit
from tuck_restore import NAME, timeline, write_track
from tuck_restore_belt import sling
from tuck_restore_clearance import masks
from tuck_restore_posture import px
from tuck_restore_stow_fit import (
    HEAD,
    LENGTH,
    constraints,
    frame,
    project,
    shaft,
    weights,
)

# In the carried, covered and prone poses there is no visible belt weapon.
# The two draw clips need a separate handoff.
OMIT = (
    "BeingUnconsciousSword",
    "BeingDeadFallenBackSword",
    "WaitingCape",
    "WaitingHidden",
    "BeingDead",
    "BeingDeadSword",
    "BeingCarriedLittleJohn",
    "BeingCarriedPeasantC",
    "BeingLiftedLittleJohn",
    "BeingDroppedLittleJohn",
    "BeingDroppedPeasantC",
    "BeingLiftedPeasantC",
    "Rolling",
    "TransitionRaisingSword",
    "TransitionLoweringSword",
)
LOOPS = (
    "WalkingUpright",
    "RunningUpright",
    "WalkingCrouched",
    "ClimbingLadderUp",
    "ClimbingLadderDown",
    "WaitingUpright",
)
REACH = (
    "ExtractingArrowCrouched",
    "TakingCrouched",
    "UnlockingTrap",
    "DroppingAle",
    "StandingUp",
    "Tying",
)
LADDER = (
    "TransitionClimbingLadderUpWaitingCrouched",
    "TransitionWaitingCrouchedClimbingLadderDown",
)
CROUCH = (
    "TransitionCrouchingUp",
    "TransitionCrouchingDown",
    "WalkingCrouched",
    "DyingCrouched",
    "TransitionWalkingCrouchedRunningUpright",
)


def select(held, spans):
    use = ~held
    for name in OMIT:
        use[spans[name]] = False
    for name in ["DyingUpright", "DyingCrouched", "DyingSword"]:
        sl = spans[name]
        use[sl.start + 3 : sl.stop] = False
    use[spans["TransitionWaitingCapeWaitingUpright"].start] = False
    use[spans["TransitionWaitingHiddenWaitingUpright"].start] = False
    return use


def observations(active, spans):
    obs = np.full((len(active), 3), np.nan)
    for name, sl in spans.items():
        for k in np.flatnonzero(active[sl]):
            head = silver(list(images(NAME, name, int(k))))
            if head is not None:
                obs[sl.start + k] = head
    if np.isfinite(obs[:, 0]).sum() < len(obs[active]) * 0.65:
        raise ValueError("Insufficient silver head measurements")
    return obs


def centers(hip, Q, spans, obs):
    """Use a hip-relative prior when the highlights belong to an arrow or sleeve."""
    local = ((obs - hip)[:, None] @ Q)[:, 0]
    prior = np.tile([-1.4, -2.6, 11.4], (len(hip), 1))
    prior[:, 1] += 2.7 * np.clip((20 - hip[:, 1]) / 7, 0, 1)
    q = np.where((norm(local - prior) < 5.4)[:, None], local, prior)
    q = 0.25 * prior + 0.75 * q
    for sl in spans.values():
        q[sl] = gaussian_filter1d(q[sl], 0.75, axis=0, mode="nearest")
    return q


def shell(v, goal, hip, Q):
    """Score nearby positions and shaft angles against the front surface."""
    roi = (abs(v[:, 0]) < 11) & (v[:, 1] > -19) & (v[:, 1] < 8) & (v[:, 2] > 0)
    pts = v[roi]
    if len(pts) < 18:
        raise ValueError("Expected a visible robe front")
    tree = cKDTree(pts[:, :2])

    def support(x, y, r):
        q = np.stack([x, y], -1)
        d, idx = tree.query(q, k=18 if r > 1 else 8)
        return np.where(
            d < r, pts[idx, 2] + np.sqrt(np.maximum(0, r * r - d * d)), -30.0
        ).max(-1)

    dx, dy = np.meshgrid([0.0, -1.0, 1.0], [0.0, -0.8, 0.8])
    dx = dx.ravel()
    dy = dy.ravel()
    x = goal[0] + dx
    y = goal[1] + dy
    z = support(x, y, 2.1)
    sx, angle = np.meshgrid(
        [0.0, -11.0, 11.0], [-15.0, -8.0, 0.0, 8.0, 15.0, 23.0, 31.0, 40.0, 52.0, 64.0]
    )
    sx, angle = np.radians(sx.ravel()), np.radians(angle.ravel())
    dirs = np.stack(
        [np.sin(sx) * np.cos(angle), -np.cos(sx) * np.cos(angle), np.sin(angle)], 1
    )
    u = dirs[:, None] * np.linspace(1.7, LENGTH + 0.01, 16)[:, None]
    needs = (
        support(
            x[:, None, None] + u[None, :, :, 0],
            y[:, None, None] + u[None, :, :, 1],
            0.81,
        )
        - u[None, :, :, 2]
    )
    dz = np.maximum(0, needs.max(-1) - z[:, None])
    position = z[:, None] + dz
    start = np.stack(np.broadcast_arrays(x[:, None], y[:, None], position), 2)
    foot = hip + ((start + dirs[None] * (LENGTH + 0.01)) @ Q.T)
    cost = (dx**2 + dy**2)[:, None] + 0.59 * (position - goal[2]) ** 2 + 9 * dz**2
    cost += (
        3.8 * angle[None] ** 2
        + 7 * sx[None] ** 2
        + 12 * np.maximum(0, 0.35 - foot[:, :, 1]) ** 2
    )
    cost += 300 * np.maximum(0, 4 - z[:, None]) ** 2
    i, j = np.unravel_index(cost.argmin(), cost.shape)
    return start[i, j], dirs[j]


def rough(a, w, spans, active, body, hip, Q, target):
    p = px(a)
    tip = target.copy()
    down = np.tile([0.0, -1.0, 0.0], (len(w), 1))
    for k in np.flatnonzero(active):
        v = (a.skin(w[k])[body] * p - hip[k]) @ Q[k]
        tip[k], down[k] = shell(v, target[k], hip[k], Q[k])
    for name, sl in spans.items():
        if not active[sl].any():
            continue
        mode = "wrap" if name in LOOPS else "nearest"
        raw = tip[sl]
        recent = gaussian_filter1d(raw, 0.77, axis=0, mode=mode)
        tip[sl, :2] = 0.70 * recent[:, :2] + 0.3 * raw[:, :2]
        tip[sl, 2] = 0.4 * recent[:, 2] + 0.6 * raw[:, 2]
        avg = gaussian_filter1d(down[sl], 1.03, axis=0, mode=mode)
        down[sl] = unit(0.78 * avg + 0.22 * down[sl])
    world = hip + (Q @ tip[..., None])[..., 0]
    Rb = shaft(down, Q)
    return world - Rb[:, :, 1] * HEAD, Rb


def guides(hip, Q, spans, G, Rb):
    """Angle the shaft over the knee while crouching and away from the working hand.

    Each entry gives the native key, head center and lateral and outward travel
    of the shaft end relative to the head, in the stabilized hip frame.
    """

    def edit(name, table):
        for k, x, y, z, dx, dz in table:
            i = spans[name].start + k
            dy = -np.sqrt(LENGTH**2 - dx**2 - dz**2)
            Rb[i] = shaft(np.array([dx, dy, dz]), Q[i])
            G[i] = hip[i] + Q[i] @ np.array([x, y, z]) - HEAD * Rb[i, :, 1]

    edit(
        "TakingCrouched",
        [
            (0, -1.0, 1.0, 13.4, 1.0, 1.0),
            (1, -0.4, 1.3, 13.4, 4.7, 1.6),
            (2, 0.0, 1.5, 13.6, 4.6, 1.8),
            (3, -0.4, 1.1, 13.4, 2.4, 0.8),
            (4, -1.2, 0.7, 12.9, 1.0, 0.4),
            (5, -0.4, 1.1, 13.4, 2.5, 0.9),
            (6, 0.0, 1.4, 13.6, 4.9, 1.9),
            (7, -0.4, 0.9, 13.4, 2.9, 1.9),
            (8, -1.0, 0.4, 13.4, 0.8, -1.0),
        ],
    )
    edit(
        "ExtractingArrowCrouched",
        [
            (4, -1.8, 1.5, 13.2, 0.0, 1.4),
            (5, -1.5, 0.9, 13.4, 0.1, 2.4),
            (6, -1.1, 0.8, 13.6, -1.8, 3.2),
            (7, -0.8, 1.5, 13.5, -1.8, 3.3),
        ],
    )

    edit(
        "StandingUp",
        [
            (1, -2.0, 0.8, 14.4, 0.0, 6.4),
            (2, -2.5, 8.4, 12.0, -2.0, 11.9),
            (3, -2.0, 2.0, 13.9, -1.7, 5.1),
        ],
    )
    edit(
        "DroppingAle",
        [
            (4, 1.3, -4.5, 12.0, 3.0, 1.0),
            (5, 1.7, -3.3, 15.0, 3.2, 0.0),
            (6, 1.9, -3.1, 14.9, 3.8, 0.0),
            (7, 1.5, -3.0, 14.9, 2.4, 0.0),
        ],
    )


def solve(a, w, spans, active, obs):
    hip, Q = frame(a, w)
    target = centers(hip, Q, spans, obs)
    _, body = masks(a)
    skin = weights(a)
    G, Rb = rough(a, w, spans, active, body, hip, Q, target)

    def refine(rate, names=None, floor=False):
        mask = active.copy()
        if names is not None:
            for name, sl in spans.items():
                if name not in names:
                    mask[sl] = False
        rows = constraints(a, spans, mask, G, Rb, body, skin, rate, floor)
        G[:] += project(rows, spans, mask, 2.3 if floor else 0.81)

    refine(4)
    refine(8, REACH + LADDER)
    guides(hip, Q, spans, G, Rb)
    for rate in (4, 8):
        refine(rate, REACH + CROUCH, True)
    return G, Rb


def emit(a, d, w, spans, dst, active, G, Rb):
    b = bytearray(a.data)
    idx = len(d["nodes"])
    prop = a.names["Mace"]
    d["nodes"].append(
        {"name": "BeltMace", "mesh": d["nodes"][prop]["mesh"], "scale": [0, 0, 0]}
    )
    d["scenes"][d.get("scene", 0)]["nodes"].append(idx)
    for path, val in [
        ("translation", G / px(a)),
        ("rotation", Rotation.from_matrix(Rb).as_quat()),
        ("scale", np.repeat(active[:, None], 3, 1).astype(float)),
    ]:
        write_track(d, b, idx, path, val, spans, act=active)
    for clip in d["animations"]:
        for ch in clip["channels"]:
            if ch["target"] == {"node": idx, "path": "scale"}:
                clip["samplers"][ch["sampler"]]["interpolation"] = "STEP"
    sling(a, d, b, idx, w, spans, active, G, Rb)
    save(dst, d, b)


def build(src, dst):
    if src.name != NAME + ".glb" or dst.name != src.name:
        raise ValueError("Expected Friar Tuck.glb")
    if src.resolve() == dst.resolve() or dst.exists() and dst.samefile(src):
        raise ValueError("Use a separate output directory")
    a, d = subset(src, ("",))
    if (
        len(a.v) != 34384
        or len(a.ids) != 34
        or "BeltMace" in a.names
        or not {"RightGrasp", "Mace", "RightDrape", "LeftDrape"}.issubset(a.names)
    ):
        raise ValueError("Expected the restored Tuck guard fit without a belt weapon")
    w, spans = timeline(a)
    if len(w) != 726:
        raise ValueError("Expected Tuck’s 726 native keys")
    active = select(norm(w[:, a.names["Mace"], :3, 1]) > 0.5, spans)
    if active.sum() != 424:
        raise ValueError("Unexpected hand-held mace visibility")
    obs = observations(active, spans)
    G, Rb = solve(a, w, spans, active, obs)
    dst.parent.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(dir=dst.parent) as tmp:
        result = Path(tmp) / dst.name
        emit(a, d, w, spans, result, active, G, Rb)
        result.replace(dst)
    print(f"Tuck stowed the mace at {active.sum()} native keys")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("src", type=Path)
    p.add_argument("dst", type=Path)
    build(**vars(p.parse_args()))
