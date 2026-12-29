"""Limit hand crossings between Tuck's native keys using local quaternion interpolation."""

import numpy as np
import torch
from scipy.spatial.transform import Rotation

from repair_cast import tracks_for
from soldier_restore_skin import bounded
from stock_playback import sample_tracks, world_matrices
from tuck_restore_hand import BASIS, CENTER, PIVOTS, SIDES


def frames(a, scale, rate):
    """Keep the original shoulder arcs while polishing forearm and wrist rotations."""
    samples = []
    links = []
    total = 0
    for c in a.a.animations:
        tr = sample_tracks(a, c, tracks_for(a, c), rate)
        w = world_matrices(a, tr)[:-1]
        samples.append(w)
        steps = len(w) // rate
        t = np.arange(steps * rate) / rate
        start = np.floor(t).astype(int)
        end = start + 1
        end[end == steps] = 0 if c.extras["loop"] else steps - 1
        links.extend(zip(total + start, total + end, t - start))
        total += steps
    W = np.concatenate(samples)
    ids = [a.names[side + "Shoulder"] for side in SIDES]
    parent = W[:, ids, :3, :3] @ np.linalg.inv(a.transforms()[ids, :3, :3])
    sh = W[:, :, :3, 3][:, [a.names[side + "Arm"] for side in SIDES]] * scale
    return parent, sh, np.array(links)


def polish(a, scale, rotations, arr, rate=12):
    """Only move endpoints where the intervening arc can bring the hands close."""
    parent, sh, links = frames(a, scale, rate)
    Q = np.stack(rotations, 2)
    normpose = np.concatenate([parent[::rate, :, None], Q], 2)
    local = normpose[:, :, :-1].transpose(0, 1, 2, 4, 3) @ Q
    quat = (
        Rotation.from_matrix(local.reshape(-1, 3, 3)).as_quat().reshape(*Q.shape[:3], 4)
    )
    n = len(Q)

    def t(x):
        return torch.as_tensor(x, dtype=torch.float64)

    def sq(x):
        return (x * x).sum()

    def norm(x):
        return torch.linalg.vector_norm(x, dim=-1)

    def rotate(Q, v):
        return (Q @ v[..., None])[..., 0]

    def matrix(q):
        x, y, z, w = q.unbind(-1)
        return torch.stack(
            [
                1 - 2 * (y * y + z * z),
                2 * (x * y - z * w),
                2 * (x * z + y * w),
                2 * (x * y + z * w),
                1 - 2 * (x * x + z * z),
                2 * (y * z - w * x),
                2 * (x * z - y * w),
                2 * (y * z + w * x),
                1 - 2 * (x * x + y * y),
            ],
            -1,
        ).reshape(*q.shape[:-1], 3, 3)

    def update(q, v):
        a, b = q[..., :3], q[..., 3:]
        return torch.cat(
            [a + b * v + torch.cross(a, v, dim=-1), b - (a * v).sum(-1, keepdim=True)],
            -1,
        ) / torch.sqrt(1 + (v * v).sum(-1, keepdim=True))

    def blend(q, first, last, s, sign):
        a = q[first]
        b = q[last] * sign
        dot = (a * b).sum(-1, keepdim=True)
        angle = torch.acos(dot.clamp(-0.999999, 0.999999))
        out = (a * torch.sin(angle * (1 - s)) + b * torch.sin(angle * s)) / torch.sin(
            angle
        )
        return out / norm(out)[..., None], dot

    quat = t(quat)
    full = np.ones(len(links), bool)
    scales = t([0.038, 0.042, 0.071])[None, None, :, None]
    S, L = t(arr["S"]), t(arr["L"])
    handed = t(PIVOTS)
    wrist = t(arr["palm"][:, :, :, :3]) - handed[None, :, None]
    radius = t(arr["palm"][:, :, :, 3])
    visible = arr["active"]
    # Use the same wrist and hand landmarks as the native fit.
    normals = t(arr["planes"])
    hull = t(arr["hull"])

    def setup(sel):
        first, last = links[sel, :2].astype(int).T
        s = t(links[sel, 2])[:, None, None, None]
        sign = torch.sign((quat[first] * quat[last]).sum(-1, keepdim=True))
        sign = torch.where(sign == 0, 1.0, sign)
        parent1 = t(parent[sel])
        anchor = t(sh[sel])
        WP = wrist[first] + (wrist[last] - wrist[first]) * s
        rad = radius[first] + (radius[last] - radius[first]) * s[:, :, :, 0]

        def pose(v):
            q = update(quat, v * scales)
            q1, dot = blend(q, first, last, s, sign)
            mat = matrix(q1)
            arm = parent1 @ mat[:, :, 0]
            fore = arm @ mat[:, :, 1]
            h = fore @ mat[:, :, 2]
            tip = anchor + rotate(arm, L - S) + rotate(fore, handed - L)
            P = tip[:, :, None] + WP @ h.transpose(-1, -2)
            D = (
                norm(P[:, 0, :, None] - P[:, 1, None])
                - rad[:, 0, :, None]
                - rad[:, 1, None]
            )
            mace = tip[:, 0] + rotate(
                h[:, 0], t(CENTER - PIVOTS[0] + 8.85 * BASIS[:, 2])
            )
            return arm, fore, h, P, D, dot, mace, tip

        return pose, first, last

    zero = t(np.zeros((n, 2, 3, 3)))
    pose, _, _ = setup(full)
    D = pose(zero)[4]
    gap = D.amin((1, 2)).numpy()
    near = gap.reshape(-1, rate).min(1) < 2.1
    keep = near | np.r_[near[1:], False] | np.r_[False, near[:-1]]
    keep = keep.repeat(rate)
    if not np.any(keep):
        return rotations
    pose, first, last = setup(keep)
    base = pose(zero)
    key = links[keep, 2] == 0
    indices = first[key]
    area = visible[first] & visible[last]
    pred = base[6]
    pad = radius[indices]

    def clearance(P):
        proj = P[key].flatten(1, 2) @ normals.T
        gap = torch.max(proj[:, None] - hull[indices, :, None], dim=-1).values
        return torch.min(gap, dim=1).values - pad.flatten(1)

    r = torch.relu

    def loss(z):
        x = t(z.reshape(zero.shape)).requires_grad_()
        _, _, _, P, D, dot, mace, _ = pose(x)
        cost = (
            0.25 * sq(x)
            + 0.05 * sq(x[first[key]] - x[last[key]])
            + 0.2 * sq(P[key] - base[3][key])
        )
        cost += 150 * sq(r(0.61 - D)) / rate
        cost += 48 * sq(r(0.075 - clearance(P)))
        cost += 2.6 * sq(mace[area] - pred[area]) / rate
        cost += 50 * sq(mace[key & visible[first]] - pred[key & visible[first]])
        # Keep quaternion hemispheres fixed so an update cannot flip the arc.
        cost += 60000 * sq(r(0.0003 - dot))
        cost.backward()
        return cost.item(), x.grad.numpy().ravel()

    x = bounded(loss, zero.numpy().ravel(), None, 125)
    pose, _, _ = setup(links[:, 2] == 0)
    A, E, H, *_ = pose(t(x.reshape(zero.shape)))
    return A.numpy(), E.numpy(), H.numpy()
