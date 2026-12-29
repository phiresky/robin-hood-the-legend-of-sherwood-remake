"""Triangulate Tuck's exposed hands and silhouette from all native sprite angles."""

import numpy as np
from scipy import ndimage

from repair_staff import P, images
from soldier_restore_arms import norm


def localize(views, prior, hull, planes):
    """Score each pair of viewing rays against all angles and the posed body."""
    proj = prior @ P.transpose(0, 2, 1)
    rows = []
    angle = np.arange(6) * np.pi / 3
    directions = np.stack([np.cos(angle), np.sin(angle)], axis=1)
    support = []
    for d, (off, rgb, mask) in enumerate(views):
        pix = np.argwhere(mask)[:, ::-1] + off
        support.extend(
            (pix @ directions.T).max(0) + 0.5 if len(pix) else np.full(len(angle), 99)
        )
        # Bright skin is a stronger clue than the dark robe. Rope and cross
        # highlights are rejected later by multi-view and depth agreement.
        red, green, blue = rgb[:, :, :3].astype(float).transpose(2, 0, 1)
        target = (
            mask
            & (red > 201)
            & (green > 144)
            & (red > 1.02 * green)
            & (blue < 199)
            & (green - blue > 22)
        )
        L, k = ndimage.label(target, np.ones((3, 3)))
        for i in range(k):
            q = np.argwhere(L == i + 1)[:, ::-1] + off
            if not 4 <= len(q) <= 60:
                continue
            center = q.mean(0)
            if norm(center - proj[d]).min() > 11:
                continue
            rows.append((d, *center))
    dirs = (directions @ P).reshape(-1, 3)
    points = np.zeros((2, 4))
    if len(rows) < 4:
        return points, dirs, np.array(support)
    rows = np.array(rows)
    di = rows[:, 0].astype(int)
    xy = rows[:, 1:]
    mat = P[di]
    a, b = np.triu_indices(len(di), k=1)
    ok = (di[a] != di[b]) & ((abs(di[a] - di[b]) % 16) > 1) & (abs(di[a] - di[b]) < 15)
    a, b = a[ok], b[ok]
    vec = np.concatenate([xy[a], xy[b]], 1)
    A = np.concatenate([mat[a], mat[b]], 1)
    inv = np.linalg.pinv(A)
    guess = (inv @ vec[:, :, None])[:, :, 0]
    ok = norm((A @ guess[:, :, None])[:, :, 0] - vec) < 1.9
    guess = guess[ok]
    if not len(guess):
        return points, dirs, np.array(support)
    scored = norm(guess[:, None] - prior)
    valid = np.min(scored, axis=1) < 11
    guess = guess[valid]
    scored = scored[valid]
    if not len(guess):
        return points, dirs, np.array(support)
    residual = guess @ planes.T
    skin = (residual[:, None] - hull[None]).max(2)
    valid = (skin[:, 0] > -3.85) & (skin[:, 1] > -0.87)
    guess = guess[valid]
    scored = scored[valid]
    if not len(guess):
        return points, dirs, np.array(support)
    pp = np.einsum("qij,bj->bqi", mat, guess)
    dist = norm(pp - xy)
    val = np.exp(-0.5 * (dist / 1.6) ** 2)
    votes = np.zeros((len(val), 16))
    for d in np.unique(di):
        votes[:, d] = val[:, di == d].max(1)
    count = votes.sum(1)
    rank = count[:, None] - 0.055 * scored**2
    for j in range(2):
        k = np.argmax(rank[:, j])
        if count[k] < 3.65 or rank[k, j] < 1.6:
            continue
        weighted = (rank[:, j] >= rank[k, j] - 1.9) & (norm(guess - guess[k]) < 2.1)
        points[j, :3] = np.average(
            guess[weighted], axis=0, weights=np.exp(rank[weighted, j])
        )
        points[j, 3] = min(1.0, (count[k] - 2.9) / 4.3)
    if points[0, 3] and points[1, 3] and norm(points[0, :3] - points[1, :3]) < 3:
        near = norm(prior - points[:, :3])
        points[np.argmax(near)] = 0
    return points, dirs, np.array(support)


def observations(data, spans):
    """Start near the animated fingers and the existing traced weapon marker."""
    prior = data["sh"] + np.einsum("nsij,sj->nsi", data["A"], data["L"] - data["S"])
    prior += np.einsum(
        "nsij,nsj->nsi", data["E"], data["palm"][:, :, :, :3].mean(2) - data["L"]
    )
    active = data["active"]
    prior[active, 0] = data["mace"][active]
    # The two idle variants rest on either side of the cross. Its silhouette
    # and highlights otherwise get mistaken for a third hand.
    prior[spans["WaitingUprightBored"]] = [[-9, 28.25, 6.6], [9, 28.25, 6.6]]
    prior[spans["WaitingUprightBoredRandom"]] = [[-5.15, 30.1, 9.3], [5.15, 30.1, 9.3]]
    obs = []
    support = []
    for action, sl in spans.items():
        for frame, k in enumerate(range(sl.start, sl.stop)):
            views = list(images("Friar Tuck", action, frame))
            if len(views) != 16:
                raise ValueError(f"Expected sixteen views in {action} frame {frame}")
            centroids, dirs, s = localize(
                views, prior[k], data["hull"][k], data["planes"]
            )
            if "Bored" in action and not action.startswith("Transition"):
                ambiguous = abs(centroids[:, 0]) < 2
                centroids[ambiguous, :3] = prior[k, ambiguous]
                centroids[ambiguous, 3] = 1
            obs.append(centroids)
            support.append(s)
    return np.array(obs), dirs, np.array(support)
