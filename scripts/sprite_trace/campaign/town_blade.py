"""Locate RobinTown's blade in all sixteen views, then lock the glove to its grip."""

import numpy as np
from scipy.ndimage import distance_transform_edt, gaussian_filter, uniform_filter
from scipy.optimize import differential_evolution
from scipy.spatial.transform import Rotation

from armfit import align
from carryfit import subset
from greatsword_hands import fit_grip
from halberd import prop_scale
from halberd_hands import batch
from halberd_hands import frame as hand_frame
from paired_depth import canvas
from reconstruct_score import _reference
from repair_cast import refit, tracks_for
from sequence_fit import cameras
from stock_playback import world_matrices

# Actions where the thin, pale blade signal improved the complete silhouette.
# Keep the existing blade path on walks, sheath transfers and partial releases.
TRACE = {
    "ExecutingSword",
    "StrikingLeftSword",
    "StrikingLowRightSmalltalk",
    "BeingWeakSword",
    "HittingTarget",
    "ParryingLeftSmalltalk",
    "ParryingLowRightSmalltalk",
    "ParryingLowSword",
    "ParryingRightSmalltalk",
    "Provoking",
    "StandingUpSword",
    "StrikingLeftSmalltalk",
    "StrikingLowLeftSmalltalk",
    "StrikingRightSmalltalk",
    "StrikingRightSword",
    "StrikingSemiroundRightSword",
    "StrikingStraightStrongSword",
}


def trace(bank, c, k, grip, axis, elbow, *, local=False):
    """Reward lines supported from multiple angles and penalize unreachable hilts."""
    P = cameras().reshape(16, 2, 3)
    rng = np.random.default_rng([413, c.extras["actionId"], k])
    tip = grip + 26.22 * axis
    vals = []
    for d in range(16):
        ref = canvas(*_reference(bank, c.extras["actionId"], d, k))
        mask = ref[:, :, 3] > 0
        rgb = ref[:, :, :3].astype(float)
        white = np.clip((rgb.min(2) - 65) / 105, 0, 1) * np.exp(
            -np.ptp(rgb, axis=2) / 72
        )
        thin = np.clip(1 - uniform_filter(mask.astype(float), 5), 0, 1)
        v = gaussian_filter(mask * (0.2 + thin**2 * 1.1 + white * 2.7), 0.76)
        vals.append(v - 0.11 * np.minimum(5, distance_transform_edt(~mask)))
    field = np.array(vals)
    dist = np.arange(4, 27, 2)

    grip_weight, tip_weight = (0.0011, 0.00055) if local else (0.00045, 0.0001)

    def loss(x):
        x = x.T
        O = x[:, :3]
        V = x[:, 3:] - O
        length = np.linalg.norm(V, axis=1)
        D = V / length[:, None].clip(1e-6)
        tip2 = O + 26.22 * D
        u = np.einsum("ni,dji->ndj", O, P)
        v = np.einsum("ni,dji->ndj", D, P)
        pos = u[:, :, None, :] + dist[None, None, :, None] * v[:, :, None, :] + 95.5
        i, j = pos.transpose(3, 0, 1, 2)
        ix = i.astype(int).clip(0, 190)
        iy = j.astype(int).clip(0, 190)
        d = np.arange(16)[None, :, None]
        f = field[d, iy, ix]
        g = field[d, iy + 1, ix]
        q = f + (i - ix) * (field[d, iy, ix + 1] - f)
        z = g + (i - ix) * (field[d, iy + 1, ix + 1] - g)
        a = (q + (j - iy) * (z - q)) * np.linalg.norm(v, axis=2)[:, :, None]
        return (
            -a.mean((1, 2))
            + grip_weight * ((O - grip) ** 2).sum(1)
            + tip_weight * ((tip2 - tip) ** 2).sum(1)
            + 0.001 * (length - 26.22) ** 2
            + 0.02 * np.maximum(np.linalg.norm(O - elbow, axis=1) - 15, 0) ** 2
        )

    x = np.r_[grip, tip]
    diff = np.repeat([5, 8] if local else [9, 21], 3)
    result = differential_evolution(
        loss,
        list(zip(x - diff, x + diff)),
        x0=x,
        vectorized=True,
        updating="deferred",
        seed=rng,
        popsize=10,
        maxiter=45,
        polish=False,
        tol=0.0002,
    )
    pos = result.x[:3]
    D = result.x[3:] - pos
    D /= np.linalg.norm(D)
    return pos, D


def refine(src, dst, installed):
    a, d = subset(src, ("",))
    px = prop_scale(a, src.stem)
    w, spans, edges = batch(src, d)
    bind = a.transforms()
    sword = w[:, a.names["Sword"]]
    sc = w[:, a.names["Scabbard"]]
    D = sword[:, :3, 1].copy()
    O = sword[:, :3, 3] * px
    new = {}
    for c in a.a.animations:
        if c.name in TRACE:
            z = spans[c.name]
            new[c.name] = [
                trace(src.stem, c, k, O[i], D[i], w[i, a.names["RightArm"], :3, 3] * px)
                for k, i in enumerate(range(z.start, z.stop))
            ]
            O[z], D[z] = zip(*new[c.name])
    base, _ = subset(installed, ("StrikingLeftSword",))
    rest = tracks_for(
        base, next(c for c in base.a.animations if c.name == "StrikingLeftSword")
    )
    held = (np.linalg.norm(D, axis=1) > 0.05) & (
        np.linalg.norm(D + sc[:, :3, 1], axis=1) > 0.002
    )
    D /= np.linalg.norm(D, axis=1, keepdims=True).clip(1e-8)
    hand = a.names["RightHand"]
    along = w[:, hand, :3, :3] @ np.linalg.solve(
        bind[hand, :3, :3], hand_frame("Right")[:, 2]
    )
    D[(D * along).sum(1) < 0] *= -1
    ref = tracks_for(
        a, next(c for c in a.a.animations if c.name == "AimingWithBowAnonymous")
    )
    names = {n for n, z in spans.items() if held[z].any()}

    _, T = fit_grip(a, w, edges, bind, px, "Right", False, held, O, D, 0.0)

    def hook(b, c, a, tr, orig):
        z = spans[c.name]
        n = z.stop - z.start
        for j, key in enumerate(
            ["RightShoulder", "RightArm", "RightForeArm", "RightHand"]
        ):
            v = tr[key, "rotation"]
            v[:n] = (
                Rotation.from_quat(v[:n]) * Rotation.from_matrix(T[z, j])
            ).as_quat()
        for k, (o, axis) in enumerate(new.get(c.name, [])):
            old = Rotation.from_quat(orig["Sword", "rotation"][k])
            rot = (
                Rotation.from_matrix(align(old.apply([0.0, 1.0, 0.0]), np.array(axis)))
                * old
            )
            tr["Sword", "rotation"][k] = rot.as_quat()
            tr["Sword", "translation"][k] = np.array(o) / px
        for key in ref:
            if key[0].startswith("RightCurl"):
                tr[key] = np.tile([0.0, 0.0, 0.0, 1.0], (n + 1, 1))
                tr[key][:n][held[z]] = ref[key][0]
        handpos = world_matrices(a, tr)[:-1, a.names["RightGrasp"], :3, 3]
        # Keep the slung bow in its original position as the sword passes it.
        if c.name == "StrikingLeftSword":
            for node in ("Bow", "Upper string", "Lower string"):
                tr[node, "translation"][2] = rest[node, "translation"][2]
        tr["Sword", "translation"][:-1][held[z]] = handpos[held[z]]

    refit(src, dst, only=names, hook=hook)


def draw(src, dst):
    """Fit the fingers from the first reach until the blade clears the belt."""
    a, d = subset(src, ("",))
    px = prop_scale(a, src.stem)
    w, spans, edges = batch(src, d)
    sword = w[:, a.names["Sword"]]
    sc = w[:, a.names["Scabbard"]]
    bind = a.transforms()
    D = sword[:, :3, 1].copy()
    O = sword[:, :3, 3] * px
    held = np.zeros(len(O), bool)
    actions = {"TransitionRaisingSword", "TransitionLoweringSword"}
    for name in actions:
        z = spans[name]
        ix = np.arange(z.start, z.stop)
        if name == "TransitionLoweringSword":
            ix = ix[::-1]
        held[ix[1:]] = True
        for i in ix[4:6]:
            delta = sc[i, :3, 3] * px - O[i]
            D[i] = delta / np.linalg.norm(delta)
    hand = a.names["RightHand"]
    along = w[:, hand, :3, :3] @ np.linalg.solve(
        bind[hand, :3, :3], hand_frame("Right")[:, 2]
    )
    D[(D * along).sum(1) < 0] *= -1
    _, T = fit_grip(a, w, edges, bind, px, "Right", False, held, O, D, 0.0)

    def step(b, c, a, tr, orig):
        z = spans[c.name]
        n = z.stop - z.start
        for j, key in enumerate(
            ["RightShoulder", "RightArm", "RightForeArm", "RightHand"]
        ):
            v = tr[key, "rotation"]
            v[:n] = (
                Rotation.from_quat(v[:n]) * Rotation.from_matrix(T[z, j])
            ).as_quat()
        for key in tr:
            if key[0].startswith("RightCurl"):
                tr[key][:n][held[z]] = tr[key][
                    0 if c.name == "TransitionLoweringSword" else n - 1
                ]
        handpos = world_matrices(a, tr)[:-1, a.names["RightGrasp"], :3, 3]
        ix = np.arange(n)
        if c.name == "TransitionLoweringSword":
            ix = ix[::-1]

        for k in ix[1:6]:
            key = "Scabbard", "translation"
            if k in ix[1:4]:
                tr[key][k] += handpos[k] - tr["Sword", "translation"][k]
            else:
                vector = handpos[k] - tr[key][k]
                new = vector / np.linalg.norm(vector)
                turn = Rotation.from_matrix(align(sc[z][k, :3, 1], new))
                for node in ("Scabbard", "Sword"):
                    q = tr[node, "rotation"]
                    q[k] = (turn * Rotation.from_quat(q[k])).as_quat()
        tr["Sword", "translation"][:-1][held[z]] = handpos[held[z]]

    refit(src, dst, only=actions, hook=step)
