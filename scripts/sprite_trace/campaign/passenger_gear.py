"""Transport equipment assemblies on the passenger's animated skeleton."""

import argparse
import re
from functools import partial
from pathlib import Path

import numpy as np
from scipy.ndimage import binary_opening, distance_transform_edt, gaussian_filter
from scipy.optimize import minimize
from scipy.spatial.transform import Rotation

from batches import height, reference_height
from inverse_lift import ACTIONS, CARRY, DROP, LIFT
from lift_john import PHASES
from pixel_pose import _world
from reconstruct_bow import _initialize
from reconstruct_score import _reference
from repair_cast import refit, tracks_for
from sequence_fit import cameras
from spatial_review import review
from stock_fit import lookup
from stock_lift import fit as crossbow_fit

SOURCE = "ClimbingLadderUp"
BOW = ("Bow", "Upper string", "Lower string")


def frame(actor, world, bone):
    anchor = world[:, actor.names[bone]].copy()
    anchor[:, :3, :3] /= np.linalg.norm(anchor[:, :3, 0], axis=1)[:, None, None]
    return anchor


def transport(actor, tr, source, n, bone, props):
    anchor = frame(actor, _world(actor, tr, n), bone)
    ref = frame(actor, _world(actor, source, 1), bone)[0]
    change = anchor @ np.linalg.inv(ref)
    for name in props:
        _initialize(tr, name, n)
        scale = source[name, "scale"][0]
        if not scale.all():
            raise ValueError(name)
        tr[name, "scale"][:n] = scale
        tr[name, "translation"][:n] = (
            change[:, :3, :3] @ source[name, "translation"][0] + change[:, :3, 3]
        )
        rot = Rotation.from_quat(source[name, "rotation"][0])
        tr[name, "rotation"][:n] = (
            Rotation.from_matrix(change[:, :3, :3]) * rot
        ).as_quat()


def evidence(bank, key, k):
    salient = []
    fields = np.zeros((16, 160, 160), "f")
    for d, layer in enumerate(fields):
        rgb, m, x, y = _reference(bank, key, d, k)
        r, g, b = rgb.astype(float).transpose(2, 0, 1)
        gold = (r - b > 40) & (r - g > 12) & (g - b > 8) & m
        core = binary_opening(m, iterations=2)
        thin = gold & (distance_transform_edt(~core) > 1.42)
        ys, xs = np.nonzero(thin)
        salient.extend(
            (d, u + x + 0.5, v + y + 0.5) for u, v in zip(xs, ys, strict=True)
        )
        for mask, weight in ((m, 1.3), (gold, 1.0)):
            if not mask.any():
                continue
            img = np.ones_like(layer)
            yy, xx = np.nonzero(mask)
            img[yy + y + 80, xx + x + 80] = 0
            dist = distance_transform_edt(img)
            layer += weight * gaussian_filter(np.minimum(dist, 7), 0.68)
    return fields, np.array(salient).reshape(-1, 3)


def trace(bank, key, k, base, rot):
    field, salient = evidence(bank, key, k)
    t = np.linspace(-1, 1, 43)
    points = np.column_stack([t * 0, 0.356 * t, -0.129 * t**2]) * height(bank)
    sheath = bank.startswith("Soldier A")
    if sheath:
        points = np.column_stack([t * 0, 12 * t - 12, t * 0])
    axes = cameras().reshape(-1, 3)

    def objective(x):
        r = Rotation.from_rotvec(x[3:]).as_matrix() @ rot
        pos = base + x[:3] + points @ r.T
        v, _ = lookup(pos[None], field[None], axes)
        uv = (pos @ axes.T).reshape(len(t), 16, 2)
        offset = uv[:, salient[:, 0].astype(int)] - salient[None, :, 1:]
        dist = np.min(np.sum(offset**2, axis=-1), axis=0)
        recall = np.sum(1 - np.exp(-dist / 12)) / max(60, len(dist))
        return (
            (1.3 if sheath else 3.8) * recall
            + v / (len(t) * 16)
            + (0.07 if sheath else 0.006) * np.sum(x[:3] ** 2)
            + 0.18 * np.sum(x[3:] ** 2)
        )

    guesses = [
        np.zeros(6),
        np.r_[0.0, 0.0, 0.0, rot[:, 2] * 0.67],
        np.r_[0.0, 0.0, 0.0, rot[:, 2] * -0.67],
    ]
    result = min(
        (
            minimize(
                objective,
                guess,
                method="L-BFGS-B",
                bounds=[(-6.0, 6.0)] * 3 + [(-0.68, 0.68)] * 3,
                options={"maxiter": 40},
            )
            for guess in guesses
        ),
        key=lambda r: r.fun,
    )
    if not np.isfinite(result.fun):
        raise ValueError(bank)
    print(bank, k, result.fun, result.x.round(2), flush=True)
    return base + result.x[:3], Rotation.from_rotvec(result.x[3:]).as_matrix() @ rot


# Center and tip axis in native pixels inferred from exposed blade fragments.
# The greatsword is strapped to the passenger during both lifts.
SWORDS = {
    "BeingLiftedLittleJohn": (
        ((-17.06, 16.02, -8.79), (0.598, -0.366, -0.712)),
        ((-10.26, 32.72, 1.34), (0.606, -0.353, -0.713)),
        ((-6.87, 43.88, 10.10), (0.494, 0.049, -0.868)),
        ((-4.29, 45.48, 3.51), (-0.199, 0.149, -0.969)),
        ((2.74, 55.93, 2.35), (0.223, 0.321, -0.920)),
    ),
    LIFT: (
        ((-10.84, 44.11, 0.51), (0.017, 0.818, -0.575)),
        ((-1.05, 39.96, 13.23), (0.881, 0.464, 0.092)),
        ((-0.27, 51.83, 13.18), (0.969, 0.235, 0.075)),
    ),
}


def sword(actor, tr, px, lift, keys):
    from armfit import align, unit

    _initialize(tr, "Sword", len(keys))
    pr = actor.a.meshes[actor.nodes[actor.names["Sword"]].mesh].primitives[0]
    y = actor.get(pr.attributes.POSITION)[:, 1]
    midpoint = (y.min() + y.max()) / 2
    direction = np.array([0.0, 1.0, 0.0])
    rotation = np.eye(3)
    path = []
    for center, axis in SWORDS[lift]:
        axis = unit(np.array(axis))
        rotation = align(direction, axis) @ rotation
        path.append(
            (
                np.array(center) / px - midpoint * axis,
                Rotation.from_matrix(rotation).as_quat(),
            )
        )
        direction = axis
    for k, i in enumerate(keys):
        tr["Sword", "translation"][k], tr["Sword", "rotation"][k] = path[i]
        tr["Sword", "scale"][k] = 1.0


# Center and rotation vector of the shield fitted against the missing
# silhouette, with the painted side facing away from the forearm.
SHIELDS = (
    ((-13.77, 14.21, 6.33), (-2.04, -0.507, -2.01)),
    ((-12.54, 50.74, -3.05), (2.261, 2.337, 0.727)),
    ((10.56, 45.63, 17.41), (-0.118, -2.286, -2.86)),
    ((4.97, 32.71, 17.81), (0.087, 0.879, 1.144)),
    ((-0.59, 35.52, 15.79), (0.208, 0.226, 0.944)),
)


def reach_arm(actor, tr, k, world, bind, size, side, grip, *, pole=None):
    from armfit import align, arm_pose, unit

    arm, elbow = [world[actor.names[side + j], :3, 3] for j in ("Arm", "ForeArm")]
    if pole is None:
        pole = unit(elbow - arm)
    fitted = arm_pose(actor, world, bind, size, side, grip, pole)
    # Distribute twist by keeping each joint close to its prior orientation.
    # The limb axes determine the hand position, leaving axial roll free.
    correction = np.eye(3)
    for joint, child in (
        (side + "Arm", side + "ForeArm"),
        (side + "ForeArm", side + "Hand"),
    ):
        j = actor.names[joint]
        axis = actor.nodes[actor.names[child]].translation
        key = joint, "rotation"
        prior = Rotation.from_quat(tr[key][k]).as_matrix()
        desired = correction @ fitted[j, "rotation"]
        local = align(prior @ axis, desired @ axis) @ prior
        correction = local.T @ desired
        tr[key][k] = Rotation.from_matrix(local).as_quat()


def shield(actor, tr, px, keys):
    from armfit import unit

    _initialize(tr, "Shield", len(keys))
    world = _world(actor, tr, len(keys))
    bind = actor.transforms()
    size = reference_height(actor.a.asset.extras, np.ptp(actor.v[:, 1]))
    for k, i in enumerate(keys):
        center, rot = SHIELDS[i]
        r = Rotation.from_rotvec(rot)
        if i == 0:
            r = r * Rotation.from_euler("z", np.pi)
        anchor = np.array(center) - r.apply([0, 0, 2.1])
        arm, elbow, hand = [
            world[k, actor.names["Left" + j], :3, 3] for j in ("Arm", "ForeArm", "Hand")
        ]
        reach = (
            np.linalg.norm(arm - elbow) + np.linalg.norm(elbow - hand) + 0.030 * size
        ) * px
        target = anchor + r.apply([0, 2.0, 0])
        delta = target - arm * px
        anchor -= unit(delta) * max(0, np.linalg.norm(delta) - reach)
        grip = (anchor + r.apply([0, 2.0, 0])) / px
        reach_arm(actor, tr, k, world[k], bind, size, "Left", grip)
        tr["Shield", "scale"][k] = 1
        tr["Shield", "translation"][k] = anchor / px
        tr["Shield", "rotation"][k] = r.as_quat()


def fit(bank, clip, actor, tr, original, *, cache):
    source = tracks_for(actor, next(c for c in actor.a.animations if c.name == SOURCE))
    n = len(clip.extras["frames"])
    if bank.startswith(("Archer", "Soldier B", "Soldier A")) or bank == "RobinTown":
        px = height(bank) / reference_height(
            actor.a.asset.extras, np.ptp(actor.v[:, 1])
        )
        lift = "BeingLiftedLittleJohn" if clip.name in PHASES else LIFT
        keys = (
            PHASES[clip.name]
            if clip.name in PHASES
            else {LIFT: (0, 1, 2), CARRY: (2,), DROP: (2, 1, 0)}[clip.name]
        )
        if len(keys) != n:
            raise ValueError(clip.name)
        if bank.startswith("Soldier B"):
            sword(actor, tr, px, lift, keys)
            return
        if bank.startswith("Soldier A"):
            shield(actor, tr, px, keys)
            assembly = ("Scabbard", "Sword")
            transport(actor, tr, source, n, "Hips", assembly)
        else:
            assembly = BOW
            transport(actor, tr, source, n, "Spine02", assembly)
        action = next(
            c.extras["actionId"] for c in actor.a.animations if c.name == lift
        )
        for k, key in enumerate(keys):
            base = tr[assembly[0], "translation"][k] * px
            rot = Rotation.from_quat(tr[assembly[0], "rotation"][k]).as_matrix()
            if (action, key) not in cache:
                cache[action, key] = trace(bank, action, key, base, rot)
            center, r = cache[action, key]
            change = r @ rot.T
            for name in assembly:
                v = tr[name, "translation"][k]
                orientation = Rotation.from_quat(tr[name, "rotation"][k])
                tr[name, "translation"][k] = (center + change @ (v * px - base)) / px
                tr[name, "rotation"][k] = (
                    Rotation.from_matrix(change) * orientation
                ).as_quat()


def run(bank, root, prior, out, cache=None):
    family = bank.rstrip("0123456789")
    if not re.fullmatch(r"(?:Soldier [AB]|Archer|Crossbowman)0[0-5]|RobinTown", bank):
        raise ValueError(bank)
    if cache is None:
        cache = {}
    solved = cache.setdefault(family, {})
    out.mkdir(parents=True, exist_ok=True)
    actions = set(PHASES)
    if bank == "RobinTown" or bank.startswith("Soldier B"):
        actions.update(ACTIONS)
    if family == "Crossbowman":
        actions = set(ACTIONS)
    file = bank + ".glb"
    refit(
        root / "models" / file,
        out / file,
        only=actions,
        hook=crossbow_fit if family == "Crossbowman" else partial(fit, cache=solved),
        references=(SOURCE,),
        isolated=True,
    )
    review(root, prior, out, bank=bank, only=actions, facings=(0, 4, 8, 12))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("out", type=Path)
    p.add_argument("banks", nargs="+")
    p.add_argument("--root", type=Path, default=Path("../phase2"))
    p.add_argument("--prior", type=Path, default=Path("../inverse"))
    a = p.parse_args()
    shared = {}
    for bank in sorted(a.banks):
        run(bank, a.root, a.prior, a.out / bank, shared)
