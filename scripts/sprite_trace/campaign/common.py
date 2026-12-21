"""World-space joint rotations, normalized root positions and forward kinematics."""

# Shared pose vocabulary used by the per-character routines.
import json
from pathlib import Path

from fit import (
    B,
    J,
    Rot,
    a,
    align,
    bind,
    calc,
    feet,
    norm,
    np,
    pi,
    rotate,
    sides,
    target,
    unit,
)

__all__ = [
    "B",
    "J",
    "Path",
    "Rot",
    "a",
    "aim",
    "align",
    "bind",
    "calc",
    "feet",
    "fk",
    "guard",
    "idle",
    "json",
    "mix",
    "norm",
    "np",
    "pi",
    "rotate",
    "sides",
    "target",
    "unit",
    "walk",
]


def aim(R, b, c, v):
    R[J[b]] = align(bind[J[c]] - bind[J[b]], np.array(v, float))


def idle():
    R = np.tile(np.eye(3), (len(B), 1, 1))
    for s, h in [("Left", 1), ("Right", -1)]:
        aim(R, s + "Arm", s + "ForeArm", [0.23 * h, -1, -0.09])
        aim(R, s + "ForeArm", s + "Hand", [0.02 * h, -1, 0.3])
        R[J[s + "Hand"]] = R[J[s + "ForeArm"]]
    return R, bind[a.hip].copy()


def guard():
    R, r = idle()
    aim(R, "RightArm", "RightForeArm", [-0.5, -1, 0.3])
    aim(R, "RightForeArm", "RightHand", [0.2, 0.35, 1])
    return R, r


def walk(t):
    M = calc(t * 22)
    return M[:, :3, :3] @ np.linalg.inv(a.bind[:, :3, :3]), (
        M[a.hip, :3, 3] - a.origin
    ) / a.height


def mix(u, v, t):
    R, r = u
    S, s = v
    return Rot.from_rotvec(
        Rot.from_matrix(S @ R.transpose(0, 2, 1)).as_rotvec() * t
    ).as_matrix() @ R, r * (1 - t) + s * t


def fk(R, root):
    M = a.bind.copy()
    M[:, :3, :3] = R @ a.bind[:, :3, :3]
    M[a.hip, :3, 3] = root * a.height + a.origin

    def visit(i):
        for j in a.nodes[i].children:
            M[j, :3, 3] = M[i, :3, 3] + M[i, :3, :3] @ a.nodes[j].translation
            visit(j)

    visit(a.hip)
    return M
