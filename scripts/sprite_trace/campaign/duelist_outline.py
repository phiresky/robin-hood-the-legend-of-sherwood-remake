"""Fit Scatlock's upper body and gripped axe together to all sixteen facings.

Run on the dense output of duelist_playback.py before exporting native keys.
Use --assets for the directory containing the CastViewer sprite bank folders.
Keep weapon release, multi-prop and unarmed clips untouched.
"""

import argparse
from pathlib import Path

import numpy as np
from scipy.ndimage import binary_erosion, gaussian_filter1d
from scipy.spatial import cKDTree
from scipy.spatial.transform import Rotation

from batches import height
from carryfit import iou, rendered, subset
from cast_export import game_keys
from civilian_clearance import Regions, evaluate
from duelist_grips import GRIPS, seat
from fastbake import Fast
from fidelity import embedded_frames, load
from halberd import prop_scale
from hand_intersections import HandSurfaces
from john_restore_playback import read, sample
from restore_outlaws import geometry
from repair_cast import append_track, save
from repair_civilians import ASSETS, PROJ
from stock_playback import world_matrices


def boundary(assets, key, k):
    edges = []
    references = []
    for d, row in enumerate(embedded_frames(assets, "Scatlock", key)):
        x, y = row[k][:2]
        mask = load((assets, "Scatlock", key, d, k, x, y))[1]
        references.append((mask, int(x), int(y), None, int(mask.sum())))
        v, u = np.nonzero(mask & ~binary_erosion(mask))
        edges.append(np.c_[u + x + 0.5, v + y + 0.5, np.full(len(v), d * 512)])
    return np.vstack(edges), references


def sample_cloud(a, px):
    # Voxel sampling keeps fine facial detail from dominating the limbs.
    idx = np.unique(np.rint(a.v * px / 2.35), axis=0, return_index=True)[1]
    bits = np.zeros((len(a.nodes), 2))

    def mark(i, j):
        bits[i, j] = 1
        for child in a.nodes[i].children:
            mark(child, j)

    mark(a.names["Spine02"], 0)
    for side in ("Left", "Right"):
        mark(a.names[side + "Arm"], 1)
    weights = a.w[idx]
    bones = a.j[idx]
    influence = np.einsum("ij,ijk->ik", weights, bits[np.array(a.ids)[bones]])
    attr = a.a.meshes[a.nodes[a.names["Axe"]].mesh].primitives[0].attributes
    axe = a.get(attr.POSITION)
    # Include the shaft even on models tessellated only at the two ends.
    shaft = np.zeros((26, 3))
    shaft[:, 1] = np.arange(-9, 17) / px
    weapon = np.vstack([axe, shaft])

    def cloud(w):
        body = np.einsum(
            "vijk,vi,vk->vj", (w[a.ids] @ a.inv)[bones, :3], weights, a.coords[idx]
        )
        m = w[a.names["Axe"]]
        prop = weapon @ m[:3, :3].T + m[:3, 3]
        return np.vstack((body, prop)) * px, np.vstack(
            (influence, np.ones((len(prop), 2)))
        )

    return cloud


def pivots(a, w):
    anchor = w[..., a.names["Spine02"], :3, 3]
    left = w[..., a.names["LeftArm"], :3, 3]
    axis = w[..., a.names["RightArm"], :3, 3] - left
    return anchor, left, axis / np.linalg.norm(axis, axis=-1, keepdims=True)


def fit(a, w, px, cloud, target):
    """Solve a small rotation at the waist and one common shoulder swing."""
    edge, refs = target
    mask = np.zeros((16, 200, 200), bool)
    for i, (ref, x, y, _, _) in enumerate(refs):
        h, b = ref.shape
        mask[i, 100 + y : 100 + y + h, 100 + x : 100 + x + b] = ref
    waist, shoulder, axis = pivots(a, w)
    points, influence = cloud(w)
    lever = points - waist * px
    swing = np.cross(axis, points - shoulder * px) * influence[:, 1, None]
    theta = np.zeros(4)
    projected = np.empty((16, len(points), 3))
    projected[:, :, 2] = np.arange(16)[:, None] * 512
    # The third coordinate keeps correspondences within each facing.
    targets = cKDTree(edge)
    for _ in range(5):
        loc = (
            points
            + np.cross(theta[:3], lever) * influence[:, 0, None]
            + theta[3] * swing
        )
        projected[:, :, :2] = loc @ PROJ.transpose(0, 2, 1)
        flat = projected.reshape(-1, 3)
        dist, near = cKDTree(flat).query(edge)
        use = dist > 1.55
        ids = near[use]
        offset = edge[use, :2] - flat[ids, :2]
        # Penalize the source cloud outside the target, without pulling the
        # interior towards the boundaries.
        u, v = np.clip(np.floor(flat[:, :2] + 100).astype(int), 0, 199).T
        outside = np.flatnonzero(~mask[(flat[:, 2] / 512).astype(int), v, u])
        _, hits = targets.query(flat[outside])
        ids = np.r_[ids, outside]
        offset = np.vstack((offset, edge[hits, :2] - flat[outside, :2]))
        length = np.maximum(1e-5, np.linalg.norm(offset, axis=1))
        normal = np.einsum(
            "ij,ijk->ik", offset / length[:, None], PROJ[ids // len(points)]
        )
        vertex = ids % len(points)
        J = np.c_[
            np.cross(lever[vertex], normal) * influence[vertex, :1],
            (swing[vertex] * normal).sum(1),
        ]
        prior = np.diag([9000, 9000, 9000, 6000])
        r = np.maximum(
            0, length - np.where(np.arange(len(length)) < use.sum(), 0.85, 0.5)
        )
        weight = np.minimum(1, 3 / length)
        theta += np.linalg.solve(
            J.T @ (weight[:, None] * J) + prior, J.T @ (weight * r) - prior @ theta
        )
        theta[:3] *= min(1, 0.16 / max(np.linalg.norm(theta[:3]), 1e-8))
        theta[3] = np.clip(theta[3], -0.18, 0.18)
    return theta


def transform(a, w, tr, theta):
    # Swing about the line through both upper arm pivots, then turn the
    # whole upper body about the waist. The free axe node receives both
    # rotations in world space so the hand-to-weapon transforms stay fixed.
    waist, shoulder, axis = pivots(a, w)
    base = Rotation.from_rotvec(theta[:, :3])
    swing = Rotation.from_rotvec(axis * theta[:, 3, None])
    for name, parent, turn in (
        ("Spine02", "Hips", base),
        ("LeftArm", "LeftShoulder", swing),
        ("RightArm", "RightShoulder", swing),
    ):
        m = w[:, a.names[parent], :3, :3]
        local = Rotation.from_matrix(np.linalg.solve(m, turn.as_matrix() @ m))
        q = Rotation.from_quat(tr[name, "rotation"])
        tr[name, "rotation"] = (local * q).as_quat()
    key = ("Axe", "translation")
    tr[key] = waist + base.apply(shoulder - waist + swing.apply(tr[key] - shoulder))
    tr["Axe", "rotation"] = (
        base * swing * Rotation.from_quat(tr["Axe", "rotation"])
    ).as_quat()


def score(a, renderer, w, targets):
    scores = []
    for pose, (_, refs) in zip(w, targets, strict=True):
        pose = pose.copy()
        for prop in ("Shield", "ExtractionArrow"):
            j = a.names[prop]
            if not np.any(pose[j, :3, :3]):
                pose[j, :3, 3] = 0
        matrices = np.concatenate([pose[a.ids] @ a.inv, pose]).astype("f")
        scores.append(
            [
                iou(src, rendered(new))
                for src, new in zip(refs, renderer.render(matrices), strict=True)
            ]
        )
    return np.asarray(scores)


def solve(a, clip, assets, px, cloud, renderer):
    t, tr, _ = read(a, clip)
    ids = game_keys(clip["extras"], t)
    if ("Axe", "rotation") not in tr or np.min(tr["Axe", "scale"]) < 0.5:
        return None
    if any(
        (name, "scale") in tr and np.max(tr[name, "scale"]) > 0
        for name in ("ExtractionArrow", "Shield")
    ):
        return None
    w = world_matrices(a, tr)
    targets = [
        boundary(assets, clip["extras"]["actionId"], k) for k in range(len(ids) - 1)
    ]
    samples = w[ids[:-1]]
    angles = np.array(
        [
            fit(a, pose, px, cloud, target)
            for pose, target in zip(samples, targets, strict=True)
        ]
    )
    loop = clip["extras"]["loop"]
    angles = gaussian_filter1d(angles, 0.65, axis=0, mode="wrap" if loop else "nearest")
    angles = np.vstack((angles, angles[0 if loop else -1]))
    theta = np.array([np.interp(t, t[ids], col) for col in angles.T]).T
    transform(a, w, tr, theta)
    before = score(a, renderer, samples, targets)
    after = score(a, renderer, world_matrices(a, tr)[ids[:-1]], targets)
    return theta, before, after, targets


def improved(clip, before, after):
    # A long hold should not get worse just because several fast frames
    # improve. Check both raw and duration-weighted scores.
    ticks = np.asarray([f[0] + 1 for f in clip["extras"]["frames"]])
    gain = (after - before).mean(axis=1)
    return gain.mean() > 0 and gain @ ticks > 0


class Clearance:
    def __init__(self, a, px):
        self.a = a
        self.px = px
        self.regions = Regions(a)
        self.surfaces = HandSurfaces(a)
        self.hands = {
            s: (None, *geometry(a, "Scatlock", s, GRIPS)) for s in ("Right", "Left")
        }

    def gaps(self, tr, mid):
        dense = {k: np.vstack([v, mid[k]]) for k, v in tr.items()}
        # Keep the existing palm clearance from the trunk, head and thighs.
        distances = evaluate(self.a, self.regions, dense, self.px)[1]
        return np.minimum(distances[:, [4, 5, 6, 7, 14, 15, 16, 17]], 0)

    def safe(self, tr, updated, interp):
        mid = sample(updated, interp)
        if np.max(self.gaps(tr, sample(tr, interp)) - self.gaps(updated, mid)) > 0.6:
            return False
        # The transformation is rigid at every key, but independent glTF
        # interpolation of each joint can still move a palm between keys.
        if any(
            True
            for _ in self.surfaces.intersections(world_matrices(self.a, mid), self.px)
        ):
            return False
        active = {}
        for side in self.hands:
            curl = (side + "Curl1", "rotation")
            if curl not in tr:
                active[side] = np.zeros(len(mid["Axe", "rotation"]), dtype=bool)
                continue
            closed = np.linalg.norm(tr[curl][:, :3], axis=1) > 0.999 * np.sin(
                GRIPS["Scatlock", side][2][0] / 2
            )
            active[side] = closed[:-1] & closed[1:]
        shift, angle = seat(self.a, "Scatlock", mid, self.px, self.hands, active)
        return shift.max() < 0.255 and angle.max() < 0.052


def damped(times, ids, loop, delta):
    """Use the worst palm penetration in each native interval at both ends.

    Restrict edits to native key times to avoid introducing little twitches
    at the extra playback keys. Preserve both loop closures and terminal holds.
    """
    n = len(times)
    d = np.maximum(delta[:n], np.maximum(np.r_[0, delta[n:]], np.r_[delta[n:], 0]))
    scale = np.array(
        [min(1, 0.43 / max(0.1, d[i : j + 1].max())) for i, j in zip(ids, ids[1:])]
    )
    end = scale[-1] if loop else scale[0]
    start = scale[0] if loop else scale[-1]
    strength = np.minimum(np.r_[end, scale], np.r_[scale, start])
    if not loop:
        strength[-1] = strength[-2]
    return np.interp(times, times[ids], strength)


def retry(a, clip, theta, clearance, renderer, before, targets):
    times, tr, interp = read(a, clip)
    ids = game_keys(clip["extras"], times)
    w = world_matrices(a, tr)
    moved = tr.copy()
    transform(a, w, moved, theta)
    gap0 = clearance.gaps(tr, sample(tr, interp))
    delta = np.max(gap0 - clearance.gaps(moved, sample(moved, interp)), axis=1)
    if delta.max() <= 0.6:
        return None
    scale = damped(times, ids, clip["extras"]["loop"], delta)
    reduced = theta * scale[:, None]
    moved = tr.copy()
    transform(a, w, moved, reduced)
    after = score(a, renderer, world_matrices(a, moved)[ids[:-1]], targets)
    if improved(clip, before, after):
        return reduced
    return None


def apply(a, d, data, clip, theta, clearance):
    _, original, interp = read(a, clip)
    tr = original.copy()
    transform(a, world_matrices(a, tr), tr, theta)
    if not clearance.safe(original, tr, interp):
        return False
    for node, kind in [
        ("Spine02", "rotation"),
        ("LeftArm", "rotation"),
        ("RightArm", "rotation"),
        ("Axe", "rotation"),
        ("Axe", "translation"),
    ]:
        append_track(d, data, clip, (a.names[node], kind), tr[node, kind].astype("<f4"))
    return True


def build(path, output, assets=ASSETS):
    a, d = subset(path, ())
    data = bytearray(a.a.binary_blob())
    px = prop_scale(a, "Scatlock")
    cloud = sample_cloud(a, px)
    clearance = Clearance(a, px)
    renderer = Fast("Scatlock", height("Scatlock"), 1, model=a)
    for clip in d["animations"]:
        result = solve(a, clip, assets, px, cloud, renderer)
        if result is None:
            continue
        theta, before, after, targets = result
        if not improved(clip, before, after):
            continue
        if not apply(a, d, data, clip, theta, clearance):
            reduced = retry(a, clip, theta, clearance, renderer, before, targets)
            if reduced is not None:
                apply(a, d, data, clip, reduced, clearance)
    save(output, d, data)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("path", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--assets", type=Path, default=ASSETS)
    build(**vars(p.parse_args()))
