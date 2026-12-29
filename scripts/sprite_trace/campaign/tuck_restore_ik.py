"""Constrain Tuck's arms to the unmodified robe and the traced mace head."""

import numpy as np
import torch

from soldier_restore_arms import norm
from soldier_restore_skin import bounded
from tuck_restore_hand import BASIS, CENTER, PIVOTS, SIDES

# Bind-pose collision spheres (x, y, z, radius), in native sprite pixels.
OPEN = np.array(
    [
        [-18.45, 25.3, 5.3, 1.05],
        [-18.46, 25.34, 6.48, 1.09],
        [-18.92, 24.15, 5.7, 0.98],
        [-18.87, 24, 7.23, 1.03],
        [-19.2, 22.64, 5.85, 0.89],
        [-19.26, 22.16, 7.42, 0.97],
        [-17.79, 23.75, 7.61, 0.80],
    ]
)
FIST = np.array(
    [
        [-18.45, 25.3, 5.3, 1.05],
        [-18.46, 25.34, 6.48, 1.09],
        [-18.1, 24.1, 5.56, 1.58],
        [-18.18, 24.18, 7.12, 1.64],
        [-17.8, 23.58, 5.9, 1.37],
        [-17.88, 23.78, 7.35, 1.44],
        [-16.68, 24.4, 7.57, 0.79],
    ]
)


def supports(a, w, scale):
    """Build separate support planes for the torso and head at each key."""
    i = np.arange(98)
    y = (i + 0.5) * 2 / len(i) - 1
    phi = i * 2.39996323
    z = np.sqrt(1 - y * y)
    normals = np.r_[
        np.stack([z * np.sin(phi), y, z * np.cos(phi)], axis=1), np.eye(3), -np.eye(3)
    ]
    arm = np.zeros(len(a.v), dtype=bool)
    for side in SIDES:
        joints = [
            a.ids.index(a.names[side + bone]) for bone in ("Arm", "ForeArm", "Hand")
        ]
        joints.extend(
            i
            for i, node in enumerate(a.ids)
            if (a.nodes[node].name or "").startswith(side + "Curl")
        )
        arm |= (a.w * np.isin(a.j, joints)).sum(1) > 0.08
    v = a.skin(a.transforms()) * scale
    torso = (~arm) & (v[:, 1] > 7) & (v[:, 1] < 39.44)
    head = (~arm) & (v[:, 1] > 37.3) & (abs(v[:, 0]) < 4.2)
    support = []
    for m in [torso, head]:
        pts = np.flatnonzero(m)
        # Skin one representative per spatial cell to bound memory use.
        _, sel = np.unique(np.round(v[pts] / 1.3), axis=0, return_index=True)
        use = pts[sel]
        s = []
        for step in range(0, len(w), 96):
            M = (w[step : step + 96, a.ids] @ a.inv)[:, :, :3]
            Q = (
                np.einsum("nkijl,ki,kl->nkj", M[:, a.j[use]], a.w[use], a.coords[use])
                * scale
            )
            s.append((Q @ normals.T).max(1))
        support.append(np.concatenate(s))
    return normals, np.stack(support, 1)


def setup(a, w, spans, scale):
    """Record the two arm chains before moving the wrist pivots."""
    bind = a.transforms()
    arms = [
        [a.names[side + name] for side in SIDES] for name in ("Arm", "ForeArm", "Hand")
    ]
    sh = w[:, :, :3, 3][:, arms[0]] * scale
    A, E, H = [w[:, ids, :3, :3] @ np.linalg.inv(bind[ids, :3, :3]) for ids in arms]
    S, L = [bind[ids, :3, 3] * scale for ids in arms[:2]]
    axis = w[:, a.names["Mace"], :3, 1]
    active = norm(axis) > 0.5
    mace = w[:, a.names["Mace"], :3, 3] * scale
    s = OPEN.copy()
    s[:, 0] *= -1
    s[:, 2] -= 0.42
    palm = np.tile(np.stack([OPEN, s]), (len(w), 1, 1, 1))
    palm[active, 0] = FIST
    sleeve = np.array(
        [
            [[-16.0, 28.4, 3.8, 2.38], [-14.0, 31.0, 1.48, 2.31]],
            [[15.9, 28.25, 3.4, 2.38], [13.7, 30.82, 1.03, 2.31]],
        ]
    )
    mace_line = np.array([-2.47, 1.87, 4, 6.2, 8.85])
    gear = CENTER + BASIS[:, 2] * mace_line[:, None]
    links = []
    for clip in a.a.animations:
        if clip.name not in spans:
            continue
        sl = spans[clip.name]
        for k in range(sl.start + 1, sl.stop):
            links.append([k - 1, k])
        if clip.extras["loop"] and sl.stop - sl.start > 2:
            links.append([sl.stop - 1, sl.start])
    planes, hull = supports(a, w, scale)
    return {
        "A": A,
        "E": E,
        "H": H,
        "sh": sh,
        "S": S,
        "L": L,
        "palm": palm,
        "sleeve": sleeve,
        "gear": gear,
        "active": active,
        "mace": mace,
        "axis": axis,
        "planes": planes,
        "hull": hull,
        "links": np.array(links),
    }


def solve(arr, targets):
    """Jointly fit all arms, limiting angular velocity of the corrections."""

    def t(x):
        return torch.as_tensor(x, dtype=torch.float64)

    def sq(x):
        return (x * x).sum()

    def norm(x):
        return torch.linalg.vector_norm(x, dim=-1)

    def rotate(Q, v):
        return (Q @ v[..., None])[..., 0]

    def rotations(X):
        # Unit quaternion represented by Cayley rotation vector with w=1.
        x, y, z = X.unbind(-1)
        o = torch.zeros_like(x)
        skew = torch.stack([o, -z, y, z, o, -x, -y, x, o], dim=-1).reshape(
            *X.shape[:-1], 3, 3
        )
        return (
            torch.eye(3, dtype=X.dtype)
            + 2 * (skew + skew @ skew) / (1 + (X * X).sum(-1))[..., None, None]
        )

    r = torch.relu
    sh, A, E, H, S, L, palm, sleeve, gear, mace, axis, planes, hull = [
        t(arr[k])
        for k in (
            "sh",
            "A",
            "E",
            "H",
            "S",
            "L",
            "palm",
            "sleeve",
            "gear",
            "mace",
            "axis",
            "planes",
            "hull",
        )
    ]
    n = len(sh)
    active = np.flatnonzero(arr["active"])
    i, j = arr["links"].T

    sleeve_extra = np.array(
        [
            [-15.72, 22.64, 1.14, 2.1],
            [-16.14, 25.89, 0.52, 2.45],
            [-16.72, 25.25, 4.38, 1.68],
            [-17.0, 27.04, 3.0, 1.91],
        ]
    )
    sleeve2 = sleeve_extra.copy()
    sleeve2[:, 0] *= -1
    sleeve2[:, 2] -= 0.42
    sleeve = torch.cat([sleeve, t(np.stack([sleeve_extra, sleeve2]))], dim=1)
    obs, dirs, support = (t(x) if x is not None else None for x in targets)

    scale = t([0.075, 0.119, 0.205]).reshape(1, 1, 3, 1)
    handed = t(PIVOTS)
    wrist = palm[:, :, :, :3] - handed[None, :, None]
    sleeve_points = sleeve[:, :, :3] - handed[:, None]
    grip = gear - handed[0]
    radius = torch.cat(
        [palm[:, :, :, 3], sleeve[None, :, :, 3].expand(n, -1, -1)], dim=2
    )
    weapon = t([0.71, 0.82, 0.86, 1.08, 1.84])
    p = radius.shape[2] - sleeve.shape[1]
    # Bell sleeves may fold back against the robe. Fingers and the mace
    # must stay clear even as the arm swings past the opposite sleeve.
    weight = torch.cat(
        [
            torch.ones_like(radius[:, :, :p]),
            torch.ones_like(radius[:, :, p:]) * 0.00032,
        ],
        2,
    )
    sides = torch.ones((radius.shape[2], radius.shape[2]), dtype=radius.dtype)
    sides[p:, p:] = 0.003
    sides[p:, :p] = 0.22
    sides[:p, p:] = 0.22
    goal = mace + 8.85 * axis
    fix = A.transpose(-1, -2) @ E

    def pose(x):
        Q = rotations(x * scale)
        a = A @ Q[:, :, 0]
        e = a @ fix @ Q[:, :, 1]
        h = e @ Q[:, :, 2]
        arm = sh + rotate(a, L - S)
        tip = arm + rotate(e, handed - L)
        P = tip[:, :, None] + wrist @ h.transpose(-1, -2)
        B = tip[:, :, None] + sleeve_points @ e.transpose(-1, -2)
        C = tip[active, 0, None] + grip @ h[active, 0].transpose(-1, -2)
        return (a, e, h, tip), torch.cat([P, B], dim=2), C

    def clearance(v, rad, hull):
        proj = v @ planes.T
        gap = torch.max(proj[:, None] - hull[:, :, None], dim=-1).values
        return torch.min(gap, dim=1).values - rad

    def clashes(P, C):
        body = clearance(P.flatten(1, 2), radius.flatten(1), hull).reshape(radius.shape)
        mace = clearance(C, weapon, hull[active])
        pair = (
            norm(P[:, 0, :, None] - P[:, 1, None])
            - radius[:, 0, :, None]
            - radius[:, 1, None]
        )
        offhand = (
            norm(P[active, 1, :, None] - C[:, None])
            - radius[active, 1, :, None]
            - weapon
        )
        own = (
            norm(P[active, 0, p:, None] - C[:, None])
            - radius[active, 0, p:, None]
            - weapon
        )
        return body, pair, mace, offhand, own

    start = torch.zeros((n, 2, 3, 3), dtype=torch.float64)
    _, P0, _ = pose(start)
    no = np.ones((n, 2), bool)
    no[active, 0] = False

    def loss(z):
        x = t(z.reshape(start.shape)).requires_grad_()
        (_a, _e, h, tip), P, C = pose(x)
        body, pair, macehit, off, own = clashes(P, C)
        v = norm(x * scale)
        limit = t(np.tan(np.radians([34, 54, 62]) * 0.5))
        cost = 0.41 * sq(x) + 2500 * sq(r(v - limit))
        cost += 0.98 * sq(x[i] - x[j])
        cost += 0.009 * sq(P[:, :, :p] - P0[:, :, :p])
        cost += 0.31 * sq(h[no] - H[no])
        # The silver head triangulates reliably even when the grip is occluded.
        cost += 11 * sq(C[:, -1] - goal[active])
        hand = tip[active, 0] + rotate(h[active, 0], t(CENTER - PIVOTS[0]))
        cost += 0.34 * sq(hand - mace[active])
        cost += 66 * (weight * r(0.17 - body) ** 2).sum()
        cost += 68 * (sides * r(0.32 - pair) ** 2).sum()
        cost += 80 * (sq(r(0.21 - macehit)) + sq(r(0.22 - off)) + sq(r(0.13 - own)))
        center = P[:, :, :p, :].mean(2)
        diff = center - obs[:, :, :3]
        err = (diff * diff).sum(-1)
        # Saturate large color residuals caused by the crucifix, rope or face.
        cost += 0.98 * (obs[:, :, 3] * err / (1 + err / 53.0)).sum()
        if dirs is not None:
            edge = (
                (P.flatten(1, 2) @ dirs.T + radius.flatten(1)[:, :, None]).max(1).values
            )
            cost += 0.041 * sq(r(edge - support - 0.25))
        cost.backward()
        return cost.item(), x.grad.numpy().ravel()

    result = bounded(loss, start.numpy().ravel(), None, 185)
    final = pose(t(result.reshape(start.shape)))[0][:3]
    return tuple(q.numpy() for q in final)
