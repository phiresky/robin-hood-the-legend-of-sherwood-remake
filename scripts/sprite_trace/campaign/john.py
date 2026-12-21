"""Little John's raised shoulders, asymmetric stride and lifting actions."""

import crouch
from common import (
    J,
    a,
    aim,
    align,
    bind,
    feet,
    fk,
    idle,
    mix,
    norm,
    np,
    rotate,
    sides,
    unit,
)
from fit import target
from stride import _RUN, _arm, _plant, _torso


def stance(height=0.553, lean=8, yaw=0, roll=0, width=0.116, step=0, look=0, nod=5):
    R, r = idle()
    r[:] = [0, height, -0.015]
    _torso(R, lean, yaw, roll, look, nod)
    return _plant(R, r, {s: (h * width, step * h, 0, 0, h * 13) for s, h, _ in sides})


def wait(stage=0, breath=0, look=0):
    # Right hand at the belt, then both forearms folded high across the chest.
    R, r = stance(
        0.555 + 0.003 * breath,
        9 - 9 * stage + breath,
        5 - stage * 3,
        1,
        look=look,
        nod=6 - stage * 4,
    )
    if stage == 0:
        _arm(R, "Right", [-0.74, -1, -0.28], [0.77, -0.7, 0.85])
        _arm(R, "Left", [0.56, -1, -0.15], [-0.26, -1, 0.48])
    elif stage == 1:
        _arm(R, "Right", [-0.42, -0.8, 0.22], [0.79, 0.15, 0.93])
        _arm(R, "Left", [0.56, -0.92, 0.17], [-0.83, -0.25, 0.78])
    else:
        _arm(R, "Right", [-0.23, -0.52, 1], [1, 0.21, 0.03])
        _arm(R, "Left", [0.17, -0.87, 1], [-1, 0.17, 0.21])
    return R, r


def motion(t, running=False, load=False):
    R, r = idle()
    u = t * 2 * np.pi
    w = np.sin(u)
    r[:] = [
        0.015 * np.cos(u),
        0.567 - 0.072 * w * w if running else 0.548 - 0.024 * w * w,
        -0.03 if running else -0.012,
    ]
    R[a.hip] = rotate("y", (13 if running else 7) * w)
    _torso(
        R,
        (25 + 4 * w if running else 10 + 4 * w),
        (-26 if running else -16) * w,
        -3 * np.cos(u),
        -4 * w,
        10 if running else 7,
    )
    goals = {}
    for s, h, _ in sides:
        phase = (t + (0.5 if h > 0 else 0)) % 1
        if running:
            z, pitch_angle, y = _RUN[round(16 * phase) % 16]
        else:
            F, p = target(s, h, phase * 22)
            pitch_angle = np.rad2deg(np.arctan2(F[2, 1], F[1, 1]))
            z = p[2] * (0.84 if load else 1.07)
            y = max(0, p[1] + (feet[s] @ F[1]).min())
        goals[s] = (0.069 * h, z, pitch_angle, y, h * 6)
        drive = h * w
        # The right forearm curls toward the chest. The left arm reaches
        # farther with its palm down, then trails on the return stroke.
        if h < 0:
            _arm(
                R,
                s,
                [-0.48, -1, -0.27 + drive * (1.12 if running else 0.81)],
                [0.21 + 0.51 * drive, -0.26 + 0.83 * drive, 0.87],
            )
        else:
            _arm(
                R,
                s,
                [0.48, -1, -0.22 + drive * (1.17 if running else 0.96)],
                [-0.16 - 0.46 * drive, -0.79 + 0.21 * drive, 0.55 + 0.46 * drive],
            )
    return _plant(R, r, goals)


def boost(stage, cycle=None):
    if cycle is not None:
        R, r = motion(cycle, load=True)
        _torso(R, 7, 0, 0, 0, 6)
    else:
        R, r = stance(
            [0.461, 0.502, 0.551][stage],
            [29, 19, 7][stage],
            width=0.136,
            nod=[19, -10, 5][stage],
        )
    for s, h, _ in sides:
        if stage == 0:
            _arm(R, s, [-0.16 * h, -1, 0.33], [-0.75 * h, -0.56, 0.85])
        elif stage == 1:
            _arm(R, s, [0.38 * h, -0.5, 1], [-0.4 * h, 0.88, 1])
        else:
            _arm(R, s, [0.63 * h, 0.02, 1], [-0.48 * h, 1, -0.5])
    return R, r


def lift(k, cycle=None):
    if cycle is not None:
        R, r = motion(cycle, load=True)
        _torso(R, 18, -6, 3, 0, 8)
    else:
        R, r = stance(
            [0.456, 0.459, 0.468, 0.48, 0.54][k],
            [43, 36, 55, 49, 18][k],
            [17, 26, -13, -20, -6][k],
            [8, -13, -19, -12, 3][k],
            0.128,
            [0.02, -0.09, -0.145, -0.113, 0][k],
            nod=[29, 24, 29, 25, 8][k],
        )
    right = [
        ([-0.31, -1, 0.06], [0.35, -1, 0.29]),
        ([-1, 0.22, 0.33], [-0.41, 0.84, 0.83]),
        ([-0.54, -1, 0.19], [0.65, 0.83, 0.2]),
        ([-1, -0.36, -0.46], [0.55, 0.18, 0.89]),
        ([-1, -0.23, -0.39], [0.06, -0.86, 0.8]),
    ]
    left = [
        ([0.29, -1, 0.36], [-0.37, -1, 0.48]),
        ([0.75, 0.12, 1], [-0.27, 0.16, 1]),
        ([0.36, -1, -0.23], [-0.46, 0.21, 1]),
        ([0.44, -1, -0.33], [-0.66, -0.28, 0.97]),
        ([0.48, -1, -0.12], [-0.48, -0.7, 0.81]),
    ]
    _arm(R, "Right", *right[k])
    _arm(R, "Left", *left[k])
    return R, r


def wake(k):
    if k == 0 or k >= 12:
        return wait(2 if k == 13 else 1)
    if k >= 10:
        k = 11 - k + 1
    R, r = crouch.kneel()
    r[1] += {1: 0.175, 2: 0.066}.get(k, 0.009)
    r[2] = -0.045
    crouch.leg(R, r, "Right", -1, -0.155, 63, width=0.094, spread=0.29)
    crouch.leg(R, r, "Left", 1, 0.19, 0, width=0.12, spread=0.3)
    _torso(
        R,
        [0, 16, 30, 47, 45, 43, 35, 34, 46, 46][k],
        [0, 4, 0, 21, 34, -26, -35, -16, 27, 34][k],
        -4,
        nod=17,
    )
    _arm(R, "Left", [0.43, -1, 0.12], [-0.29, -0.74, 0.81])
    if k in (4, 9):
        _arm(R, "Right", [-1, 0.36, -0.33], [-1, 0.53, -0.42])
    elif k in (5, 8):
        _arm(R, "Right", [-0.34, -1, 0.16], [0.73, -0.84, 0.87])
    elif k in (6, 7):
        _arm(R, "Right", [-0.2, -1, 0.57], [1, 0.18, 0.32])
    else:
        _arm(R, "Right", [-0.35, -1, -0.33], [0.22, -0.92, 0.72])
    return R, r


def lever_axis(k):
    return unit(
        np.array(
            [
                (1, 1, 0.7),
                (1, 1, 0.87),
                (0.98, 0.75, -0.72),
                (0.04, 1, 1),
                (0.24, 1, 0.47),
                (0.19, 1, -1),
                (0.03, 1, -0.48),
                (0.03, 1, -0.41),
                (0, 1, -0.06),
            ][min(k, 17 - k)],
            float,
        )
    )


def grip(R, r, k):
    # Fit both arms to a common staff axis, with the right hand above the left.
    P = (fk(R, r)[:, :3, 3] - a.origin) / a.height
    center = np.array([0.0, 0.65, [0.157, 0.185, 0.205, 0.226][k - 5]])
    for s, h, _ in sides:
        i, j, l = [J[s + b] for b in ("Arm", "ForeArm", "Hand")]
        target = center - 0.046 * h * lever_axis(k)
        delta = target - P[i]
        axis = unit(delta)
        u, v = bind[j] - bind[i], bind[l] - bind[j]
        outward = np.array([h * 0.73, -1, 0])
        pole = unit(outward - axis * (outward @ axis))
        d = (norm(delta) ** 2 + u @ u - v @ v) / (2 * norm(delta))
        upper = axis * d + pole * np.sqrt(max(0, u @ u - d * d))
        _arm(R, s, upper, delta - upper)


def lever(k):
    if k == 15:
        return wait()
    i = min(k, 17 - k)
    R, r = stance(
        0.49,
        [19, 22, 25, 17, 17, 19, 31, 34, 37][i],
        [22, 32, 49, 57, 51, 22, 6, 6, 3][i],
        [0, -5, -16, -18, -16, -7, 0, 0, 0][i],
        0.075,
        -0.13,
        nod=12,
    )
    if i < 2:
        _arm(R, "Right", [-0.83, -0.11, -0.54], [0.43, 0.97, -0.54])
        _arm(R, "Left", [0.58, -0.34, 0.83], [-0.33, -0.57, 0.96])
    elif i < 5:
        _arm(R, "Right", [-1, 0.36, -0.31], [-1, i * 0.61 - 1.6, 0.24 * i - 0.45])
        _arm(R, "Left", [0.47, -0.37, 0.99], [-0.24, -0.31, 1])
    else:
        grip(R, r, i)
    return R, r


# The broadside views establish shaft slope and hand spacing. The end views
# distinguish the forward reach from changes in grip height. All lengths are
# fractions of standing height and each axis points from right hand to left.
_READY = (0.055, 0.061, 0.275, 0.82, -0.47, 0.47, 21, 21, 0.481)
_BLOCK = (-0.019, 0.11, 0.215, 1, -0.286, -0.058, 0, -6, 0.449)
_TURN = (0.005, 0.129, 0.274, 1, -0.46, 0.06, 13, 9, 0.478)
_SIDE_BLOCKS = {
    "ParryingRightSmalltalk": (-0.048, 0.09, 0.235, 0.52, -0.96, 0.02, 32, 28, 0.457),
    "ParryingLeftSmalltalk": (0.019, 0.102, 0.244, 0.78, 0.70, -0.09, 26, -32, 0.457),
    "ParryingLowRightSmalltalk": (-0.024, 0.018, 0.236, 0.13, -1, -0.19, 30, 30, 0.452),
    "ParryingLowLeftSmalltalk": (0.068, 0.038, 0.211, 0.19, 1, -0.54, 26, -28, 0.452),
}
# Ground clearance at push-off, the repeated airborne pose, and landing.
PARRY_LIFT = (0, 0, 0.064, 0.245, 0.245, 0.066, 0)


def staff_block(name, k):
    if name == "WaitingSword":
        return _READY
    if name == "ParryingSword":
        return _BLOCK
    if name == "TransitionWaitingSwordParryingSword":
        return (_READY, _TURN, _BLOCK)[k]
    if name == "TransitionParryingSwordWaitingSword":
        return (_TURN, _READY)[k]
    if name in _SIDE_BLOCKS:
        t = (0, 0.34, 0.73, 1, 1, 0.46)[k]
        return np.array(_READY) * (1 - t) + np.array(_SIDE_BLOCKS[name]) * t
    if name == "ParryingLowSword":
        return (
            _BLOCK,
            (-0.045, 0.21, 0.264, 1, -0.32, 0.02, 10, 0, 0.423),
            (-0.06, 0.242, 0.28, 1, -0.40, -0.16, 18, 0, 0.446),
            (-0.035, 0.251, 0.31, 1, -0.29, -0.10, 34, 2, 0.49),
            (-0.035, 0.251, 0.31, 1, -0.29, -0.10, 34, 2, 0.49),
            (0.026, 0.19, 0.30, 1, -0.32, 0.28, 24, 7, 0.407),
            _READY,
        )[k]
    return None


def block_body(spec, tuck):
    lean, yaw, height = spec[6:]
    R, r = stance(height, lean, yaw, 0, 0.079, -0.108, nod=8)
    if tuck:
        for side, h, _ in sides:
            foot, toe = J[side + "Foot"], J[side + "ToeBase"]
            aim(R, side + "UpLeg", side + "Leg", [h * 0.35, 0.30, 1])
            aim(R, side + "Leg", side + "Foot", [0.02 * h, -1, -0.63])
            R[foot] = R[toe] = rotate("x", 38)
    return R, r


def fit_staff(export, mat, spec):
    """Solve both hands on the actual rig, including palm length in the reach."""
    H = export.height
    center = mat[export.hip, :3, 3] + H * np.array(spec[:3])
    direction = unit(np.array(spec[3:6]))
    for side, h, _ in sides:
        i, j, w = [export.m.names[side + p] for p in ("Arm", "ForeArm", "Hand")]
        shoulder, elbow, wrist = mat[[i, j, w], :3, 3].copy()
        delta = center + h * 0.143 * H * direction - shoulder
        axis = unit(delta)
        u = elbow - shoulder
        v = wrist - elbow
        upper = norm(u)
        lower = norm(v) + 0.028 * H
        reach = np.clip(
            norm(delta), abs(upper - lower) + 0.001 * H, upper + lower - 0.001 * H
        )
        outward = np.array([0.59 * h, -1, -0.28])
        pole = unit(outward - axis * (outward @ axis))
        along = (upper**2 - lower**2 + reach**2) / (2 * reach)
        arm = axis * along + pole * np.sqrt(max(0, upper**2 - along**2))
        forearm = axis * reach - arm
        mat[i, :3, :3] = align(u, arm) @ mat[i, :3, :3]
        twist = align(v, forearm)
        mat[j, :3, :3] = twist @ mat[j, :3, :3]
        mat[w, :3, :3] = twist @ mat[w, :3, :3]
        mat[j, :3, 3] = shoulder + arm
        mat[w, :3, 3] = shoulder + arm + unit(forearm) * norm(v)


def _frame(name, k, n):
    block = staff_block(name, k)
    if block is not None:
        return block_body(block, name == "ParryingLowSword" and k in (3, 4))
    t = k / n
    w = np.sin(2 * np.pi * t)
    if name == "WaitingUpright":
        return wait(0, w, 5 * w)
    if name == "WaitingUprightBored":
        return wait(2, w, 4 * w)
    if name == "WaitingUprightBoredRandom":
        R, r = wait(2, w, [0, -12, -23, -17, 0][k])
        if k in (1, 2, 3):
            _arm(R, "Right", [-0.27, -0.55, 1], [0.85, [0.56, 0.91, 0.39][k - 1], 0.13])
        return R, r
    if name == "TransitionWaitingUprightBoredWaitingUpright":
        return wait(2 - k)
    if name == "TransitionWaitingUprightWaitingUprightBored":
        return wait(k)
    if name in ("WalkingUpright", "WalkingStairs", "Turning"):
        return motion(t)
    if name == "RunningUpright":
        return motion(t, True)
    if name == "TransitionWaitingUprightWalkingUpright":
        return mix(wait(), motion(0), k / 2)
    if name == "TransitionWalkingUprightWaitingUpright":
        return mix(motion(0), wait(), k / 2)
    if name == "TransitionWaitingUprightRunningUpright":
        return mix(wait(), motion(0, True), k / 3)
    if name == "TransitionWalkingUprightRunningUpright":
        return mix(motion(0), motion(0, True), k / 2)
    if name in (
        "TransitionRunningUprightWaitingUpright",
        "TransitionRunningUprightWalkingUpright",
        "FallingInHole",
    ):
        u = k / (7 if name == "FallingInHole" else n - 1)
        return mix(
            motion(round(u * 8) / 16, True),
            wait() if name.endswith("WaitingUpright") else motion(0),
            u * u,
        )
    if name in (
        "TransitionWaitingUprightHelpingClimbing",
        "TransitionHelpingClimbingWaitingUpright",
    ):
        f = k if name.startswith("TransitionWaiting") else n - 1 - k
        return mix(wait(), boost(0), f / 3)
    if name == "WaitingHelpingClimbing":
        return boost(0)
    if name == "TransitionHelpingClimbingUp":
        return boost(max(0, k - 3))
    if name == "TransitionHelpingClimbingDown":
        return boost(max(0, 2 - k))
    if name == "WaitingCarryingOnShoulders":
        return boost(2)
    if name == "TransitionWaitingCarryingOnShouldersWaitingUpright":
        return boost(2 - k) if k < 2 else wait(3 - k)
    if name == "WalkingCarryingOnShoulders":
        return boost(2, (t + 0.68) % 1)
    if name == "TransitionWaitingUprightCarryingCorpse":
        return lift(k)
    if name == "TransitionCarryingCorpseWaitingUpright":
        return lift(4 - k)
    if name == "WaitingWithCorpse":
        return lift(4)
    if name == "WalkingWithCorpse":
        return lift(4, (t - 0.095) % 1)
    if name == "WakingUp":
        return wake(k)
    if name == "UsingLever":
        return lever(k)
    if name == "Whistling":
        f = min(k, n - 1 - k)
        if f == 0:
            return wait()
        R, r = stance(lean=7 - f * 2, nod=10 - f * 3)
        for s, h, _ in sides:
            _arm(
                R,
                s,
                [h * (0.4 - 0.14 * f), -1 + 0.16 * f, 0.71],
                [-0.65 * h, -0.33 + 0.36 * f, 1 - 0.28 * f],
            )
        return R, r
    return None


def pose(name, k, n, base):
    pair = _frame(name, k, n)
    if pair is None:
        return None
    R, r = pair
    if name.startswith("Transition") or name in (
        "WalkingUpright",
        "RunningUpright",
        "Turning",
    ):
        P = (fk(R, r)[:, :3, 3] - a.origin) / a.height
        floor = min(
            P[J[s + "Foot"], 1] + (feet[s] @ R[J[s + "Foot"], 1]).min()
            for s, h, _ in sides
        )
        r[1] -= min(
            0,
            floor
            - (
                0.0035 if name in ("WalkingUpright", "RunningUpright", "Turning") else 0
            ),
        )
    return R, r
