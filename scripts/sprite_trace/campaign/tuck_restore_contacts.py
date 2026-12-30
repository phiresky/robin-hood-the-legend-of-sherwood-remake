"""Fit intermediate paths of Tuck's mace and hands by rotating native keys.

The robe deforms along with the animation. At each sampled time the solver
uses the nearby garment surface as a separate obstacle. The right cuff is
tested in the forearm frame so that rotating the arm does not give a false
clearance from the weapon.
"""

import numpy as np
import torch
from scipy.spatial.transform import Rotation

from repair_cast import save, tracks_for
from soldier_restore_arms import norm
from soldier_restore_skin import bounded
from stock_playback import sample_tracks, world_matrices
from tuck_restore import timeline, write_track
from tuck_restore_clearance import masks, planes
from tuck_restore_hand import SIDES
from tuck_restore_playback import blend, matrix, update
from tuck_restore_posture import px

# First keys of intervals where interpolated triangles intersect. The solve
# adjusts both endpoints while testing adjacent intervals for new contacts.
INTERVALS = {
    "Right": {
        "TransitionWalkingUprightWaitingUpright": [0],
        "TransitionRunningUprightWaitingUpright": [5],
        "TransitionCrouchingDown": [0],
        "TransitionCrouchingUp": [3],
        "TransitionWalkingUprightWalkingCrouched": [0],
        "ExtractingArrowUpright": [0, 3, 4, 8],
        "StandingUp": [2],
        "ExtractingArrowCrouched": [1, 4],
        "TransitionRaisingSword": [1],
        "TransitionLoweringSword": [4, 5],
        "FallingBackSword": [5],
        "ThrowingWaspNest": [0, 7],
        "DroppingAle": [1, 9],
        "Tying": [0],
        "UnlockingTrap": [0, 9],
        "ExecutingSword": [4, 5],
        "BeingWeakSword": [3, 4],
        "StandingUpSword": [1, 2],
    },
    "Left": {
        "TransitionWaitingUprightBoredWaitingUpright": [0],
        "TransitionWaitingUprightWaitingUprightBored": [2],
        "TransitionWaitingCrouchedWalkingCrouched": [0],
        "TransitionWalkingCrouchedWaitingCrouched": [0],
        "TransitionWalkingCrouchedWalkingUpright": [1],
        "TransitionRunningUprightWalkingCrouched": [5],
        "TransitionWaitingUprightClimbingLadderUp": [0],
        "TransitionClimbingLadderDownWaitingUpright": [0],
        "ExtractingArrowCrouched": [0, 8, 9],
        "ExtractingArrowSword": [5],
        "Eating": [0, 1, 2],
        "TransitionWaitingCapeWaitingUpright": [1],
        "HandlingTarget": [6],
    },
}


def tensor(x):
    return torch.as_tensor(x, dtype=torch.float64)


def sq(x):
    return (x * x).sum()


def rotate(Q, v):
    return (Q @ v[..., None])[..., 0]


def arm_curves(a, wt, side, clip, rate):
    chain = [a.names[side + j] for j in ("Shoulder", "Arm", "ForeArm", "Hand")]
    b = a.transforms()
    nodes = wt[:, chain]
    arm = nodes[:, 1, :3, 3] * px(a)
    A = nodes[:, :, :3, :3] @ np.linalg.inv(b[chain, :3, :3])
    ori = A[::rate]
    local = ori[:, :-1].transpose(0, 1, 3, 2) @ ori[:, 1:]
    quat = tensor(
        Rotation.from_matrix(local.reshape(-1, 3, 3)).as_quat().reshape(-1, 3, 4)
    )
    n = len(ori)
    u = np.arange(len(wt)) / rate
    first = np.floor(u).astype(int)
    last = first + 1
    last[last == n] = 0 if clip.extras["loop"] else n - 1
    s = tensor(u - first)[:, None, None]
    sign = torch.sign((quat[first] * quat[last]).sum(-1, keepdim=True))
    sign = torch.where(sign == 0, 1.0, sign)
    parent = tensor(A[:, 0])
    S, L, U = tensor(b[chain[1:], :3, 3] * px(a))
    sh = tensor(arm)

    def pose(x):
        inc = update(quat, x * tensor([0.043, 0.061, 0.092])[None, :, None])
        q, dot = blend(inc, first, last, s, sign)
        mat = matrix(q)
        upper = parent @ mat[:, 0]
        fore = upper @ mat[:, 1]
        hand = fore @ mat[:, 2]
        wrist = sh + upper @ (L - S) + fore @ (U - L)
        return upper, fore, hand, wrist, dot, inc

    return pose


def obstacle(region, coords, pivot, orientation, index, view, margin):
    """Return contact points in the hand frame and candidate separating planes."""
    near = region[norm(region - coords.mean(0)) < 6.6]
    if not len(near):
        return None
    bounds = (near @ view.T).max(0)
    projection = coords @ view.T
    gap = projection.min(0) - bounds
    if gap.max() > 1.5:
        return None
    top = gap.argsort()[-12:]
    ids = np.unique(projection.argmin(0))
    return index, (coords[ids] - pivot) @ orientation, view[top], bounds[top], margin


def pack(samples):
    if not samples:
        return None
    i, x, v, b, m = zip(*samples)
    size = max(map(len, x))
    pts = np.stack([np.pad(p, [(0, size - len(p)), (0, 0)], mode="edge") for p in x])
    return np.array(i), tensor(pts), tensor(np.stack(v)), tensor(np.stack(b)), tensor(m)


def prepare(a, w, side, regions, live):
    fingers, torso = regions
    off = SIDES.index(side)
    ids = [a.ids.index(a.names[side + j]) for j in ("Arm", "ForeArm", "Hand")]
    arm = (a.w * np.isin(a.j, ids)).sum(1) > 0.29
    arm &= ~fingers[off]
    normals = planes(226)
    prim = a.a.meshes[1].primitives[0]
    base = a.get(prim.attributes.POSITION)
    p = px(a)
    grip = w[:, a.names["Mace"]]
    h = a.names[side + "Hand"]
    e = a.names[side + "ForeArm"]
    bind = a.transforms()
    wrist = w[:, h, :3, 3] * p
    H = w[:, h, :3, :3] @ np.linalg.inv(bind[h, :3, :3])
    E = w[:, e, :3, :3] @ np.linalg.inv(bind[e, :3, :3])
    hands = []
    gear = []
    sleeves = []
    # Split the weapon into overlapping handle, shaft and spiked head.
    y = base[:, 1] * p
    segments = (y < 3, (y > 2) & (y < 7.5), y >= 7.4)
    for i in np.flatnonzero(live):
        verts = a.skin(w[i]) * p
        body = verts[torso]
        hand = verts[fingers[off]]
        g = obstacle(body, hand, wrist[i], H[i], i, normals, 0.16)
        if g:
            hands.append(g)
        if off or norm(grip[i, :3, 1]) < 0.5:
            continue
        sleeve = verts[arm]
        mace = (base @ grip[i, :3, :3].T + grip[i, :3, 3]) * p
        for seg in segments:
            if not seg.any():
                continue
            g = obstacle(body, mace[seg], wrist[i], H[i], i, normals, 0.19)
            if g:
                gear.append(g)
            g = obstacle(sleeve, mace[seg], wrist[i], H[i], i, normals, 0.19)
            if g:
                _, points, v, bounds, margin = g
                sleeves.append((i, points, v @ E[i], bounds - v @ wrist[i], margin))
    return list(map(pack, (hands, gear, sleeves)))


def deficit(state, sample, cuff):
    i, x, v, b, margin = sample
    _, fore, hand, wrist, *_ = state
    y = x @ hand[i].transpose(-1, -2)
    if cuff:
        y = y @ fore[i]
    else:
        y = y + wrist[i, None]
    support = (y @ v.transpose(-1, -2)).min(1).values
    dist = (support - b).max(1).values
    return margin - dist


def windows(count, intervals, loop):
    focus = np.array(intervals)
    if not len(focus) or np.any(focus < 0) or np.any(focus >= count - int(not loop)):
        raise ValueError("Invalid contact intervals")
    anchors = np.zeros(count, bool)
    anchors[focus] = True
    anchors[(focus + 1) % count] = True
    live = anchors | np.roll(anchors, -1)
    if not loop:
        live[-1] = anchors[-1]
    return anchors, live


def polish(a, m, clip, side, reg, rate=8):
    tr = sample_tracks(a, clip, tracks_for(a, clip), rate)
    w = world_matrices(a, tr)[:-1]
    anchors, live = windows(len(m), INTERVALS[side][clip.name], clip.extras["loop"])
    obs = prepare(a, w, side, reg, live.repeat(rate))
    maskx = tensor(anchors)[:, None, None]
    pose = arm_curves(a, w, side, clip, rate)
    zero = torch.zeros((len(w) // rate, 3, 3), dtype=torch.float64)
    base = pose(zero)
    if side == "Right":
        ref = w[:, a.names["Mace"]]
        held = norm(ref[:, :3, 1]) > 0.5
        marker = tensor(
            (ref[:, :3, 3] - w[:, a.names["RightHand"], :3, 3]) * px(a)
            + 8.85 * ref[:, :3, 1]
        )
        local = rotate(base[2].transpose(-1, -2), marker)

    def cost(u):
        x = tensor(u.reshape(zero.shape)).requires_grad_()
        state = pose(x * maskx)
        _, _, hand, wrist, dot, inc = state
        f = 0.25 * sq(x) + 0.05 * sq(x[1:] - x[:-1])
        f += 0.21 * sq(wrist - base[3]) / rate
        # Preserve the interpolation hemisphere and limit wrist bend to about 64 degrees.
        f += 10000 * sq(torch.relu(0.0003 - dot))
        f += 200000 * sq(torch.relu(0.85 - inc[:, 2, 3].abs()))
        if side == "Right":
            offset = wrist - base[3] + rotate(hand, local) - marker
            f += sq(offset[held]) / rate + 32.0 * sq(offset[::rate][held[::rate]])
        for k, r in enumerate(obs):
            if r is not None:
                f += (
                    (480 if k == 2 else 158)
                    * sq(torch.relu(deficit(state, r, k == 2)))
                    / rate
                )
        f.backward()
        return f.item(), x.grad.numpy().ravel()

    x = bounded(cost, zero.numpy().ravel(), None, 145)
    state = pose(tensor(x.reshape(zero.shape)) * maskx)
    bind = a.transforms()
    for node, Q in zip(("Arm", "ForeArm", "Hand"), state[:3]):
        j = a.names[side + node]
        m[:, j, :3, :3] = Q[::rate].numpy() @ bind[j, :3, :3]


def fit(a, d, dst):
    m, spans = timeline(a)
    regions = masks(a)
    binary = bytearray(a.data)
    clips = {c.name: c for c in a.a.animations}
    for side, items in INTERVALS.items():
        use = np.zeros(len(m), bool)
        for act in items:
            polish(a, m[spans[act]], clips[act], side, regions)
            use[spans[act]] = True
        for bone, parent in [
            ("Arm", "Shoulder"),
            ("ForeArm", "Arm"),
            ("Hand", "ForeArm"),
        ]:
            i = a.names[side + bone]
            rot = np.linalg.solve(m[:, a.names[side + parent], :3, :3], m[:, i, :3, :3])
            write_track(
                d,
                binary,
                i,
                "rotation",
                Rotation.from_matrix(rot).as_quat(),
                spans,
                act=use,
            )
    save(dst, d, binary)
