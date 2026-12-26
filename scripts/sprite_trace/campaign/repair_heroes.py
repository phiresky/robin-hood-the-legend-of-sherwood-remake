"""Triangulate hero weapons in native pixels, then solve the wielding arm.

Only opaque metal visible in multiple original directions is evidence. The
sword fits a line, the axe fits a head and grip, and the flail fits a hanging
or trailing ball with fixed handle and chain lengths. Keep the existing pose
where the evidence is weak. Input is the original CastViewer sprite export.
"""

import json
from functools import lru_cache
from pathlib import Path

import numpy as np
from batches import height
from fidelity import embedded_frames, load
from scipy.ndimage import distance_transform_edt, gaussian_filter
from scipy.spatial.distance import cdist
from scipy.spatial.transform import Rotation

# Match the direction convention and elevation used by the campaign renderer.
_theta = (8 - np.arange(16)) * np.pi / 8
_c, _s = np.cos(_theta), np.sin(_theta)
_proj = np.array(
    [[_c, 0 * _c, _s], [-0.54464 * _s, 0 * _c - 0.83867, 0.54464 * _c]]
).transpose(2, 0, 1)


@lru_cache(maxsize=1)
def _catalog():
    base = Path.cwd()
    if not (base / "CastViewer/assets").is_dir():
        base = Path(__file__).resolve().parents[3] / "output/cast"
    roster = base / "work/roster.json"
    if not roster.is_file():
        roster = base / "roster.json"
    return base / "CastViewer/assets", json.loads(roster.read_bytes())


def _evidence(bank, action, frame):
    root, catalog = _catalog()
    key = catalog[bank]["actions"][action]["id"]
    views = embedded_frames(root, bank, key)
    masks = np.zeros((16, 160, 160, 4), "f")
    for d, row in enumerate(views[:16]):
        x, y, _ = row[frame]
        c, m = load((root, bank, key, d, frame, x, y))
        r, g, b = c[:, :, :3].astype(int).transpose(2, 0, 1)
        diff = np.ptp(c[:, :, :3], axis=2)
        metal = (diff < 32) & (b > 129) & (g > 138) & m
        if bank == "LadyMarian":
            # Ignore broad, neutral folds of the skirt.
            metal &= (g < 217) & (distance_transform_edt(m) < 1.6)
        hand = m & (g > 160) & (r > 205) & (r > b + 40)
        shaft = m & (r > 110) & (g > 85) & (b > 55) & (diff < 85)
        yy, xx = np.nonzero(m)
        u, v = xx + 80 + round(x), yy + 80 + round(y)
        ok = (v >= 0) & (v < 160) & (u >= 0) & (u < 160)
        masks[d, v[ok], u[ok]] = np.stack([m, metal, hand, shaft], 2)[yy[ok], xx[ok]]
    masks[:, :, :, 1:] = gaussian_filter(masks[:, :, :, 1:], (0, 0.68, 0.68, 0))
    return masks


def _sample(masks, v):
    p = (v @ _proj.transpose(0, 2, 1) + 80).astype("i").clip(0, 159)
    return masks[np.arange(16)[:, None], p[:, :, 1], p[:, :, 0]]


def _grid(lo, hi, step):
    return np.stack(
        np.meshgrid(*[np.arange(a, b, step) for a, b in zip(lo, hi)]), -1
    ).reshape(-1, 3)


_coarse = _grid([-44, -4, -44], [44, 78, 44], 2)
_local = _grid([-1.5] * 3, [1.6] * 3, 0.5)


@lru_cache(maxsize=1)
def _coarse_indices():
    p = (_coarse @ _proj.transpose(0, 2, 1) + 80).astype("i").clip(0, 159)
    return (np.arange(16, dtype="i")[:, None] * 160 + p[:, :, 1]) * 160 + p[:, :, 0]


def _votes(masks, hand, sword):
    # Avoid a dense subpixel search over the entire actor volume.
    def score(p):
        if p is _coarse:
            planes = masks.reshape(-1, 4)
            indices = _coarse_indices()
            votes = planes[:, 1][indices].mean(0) - 0.2 * (
                1 - planes[:, 0][indices].mean(0)
            )
        else:
            hit = _sample(masks, p).mean(0)
            votes = hit[:, 1] - 0.2 * (1 - hit[:, 0])
        if sword:
            votes -= 0.012 * np.maximum(0, hand[1] - p[:, 1] - 10)
        return votes

    seeds = _coarse[score(_coarse).argsort()[-32:]]
    p = np.unique((seeds[:, None] + _local).reshape(-1, 3), axis=0)
    return p, score(p)


def _sword(mask, h):
    v, w = _votes(mask, h, True)
    # Vote on pairs of separated metallic points along a 19 pixel blade.
    best = v[w.argsort()[-190:]]
    far = cdist(best, best)
    i, j = np.where(np.triu((far > 8) & (far < 22)))
    if not len(i):
        return None
    if len(i) > 1200:
        idx = np.random.default_rng(42).choice(len(i), 1200, False)
        i, j = i[idx], j[idx]
    d = best[j] - best[i]
    d /= np.linalg.norm(d, axis=1, keepdims=True)
    mid = (best[i] + best[j]) / 2
    z = mid[:, None] + d[:, None] * np.linspace(-8, 8, 13)[None, :, None]
    values = _sample(mask, z.reshape(-1, 3)).reshape(16, -1, 13, 4)
    score = (values[:, :, :, 1] - 0.25 * (1 - values[:, :, :, 0])).mean((0, 2))
    idx = score.argmax()
    if score[idx] < 0.145:
        return None
    axis = d[idx]
    center = mid[idx]
    if axis @ (center - h) < 0:
        axis = -axis
    grip = center - axis * 10
    if grip[1] < 15 or np.linalg.norm(grip - h) > 28:
        return None
    return grip, axis


def _head(mask, h, flail):
    v, w = _votes(mask, h, False)
    score = w - 0.004 * np.abs(np.linalg.norm(v - h, axis=-1) - 8)
    peak = score.argmax()
    if w[peak] < (0.47 if flail else 0.205):
        return None
    use = np.linalg.norm(v - v[peak], axis=1) < 2
    return np.average(v[use], 0, np.maximum(w[use], 0.01) ** 3)


def _unit(v):
    return v / max(1e-8, np.linalg.norm(v))


def _turn(a, b):
    a, b = _unit(a), _unit(b)
    axis = np.cross(a, b)
    if a @ b < -0.99999:
        axis = _unit(np.cross(a, np.eye(3)[np.argmin(abs(a))]))
        return Rotation.from_rotvec(axis * np.pi)
    return Rotation.from_quat([*axis, 1 + a @ b])


def _reach(actor, tracks, k, side, target, px, world, bank):
    # Two link IK with a pole derived from the existing elbow.
    shoulder, arm, fore, hand = [
        actor.names[side + s] for s in ("Shoulder", "Arm", "ForeArm", "Hand")
    ]
    a, b, c = world[[arm, fore, hand], :3, 3] * px
    l = np.linalg.norm(b - a)
    r = np.linalg.norm(c - b) + 0.028 * height(bank)
    delta = target - a
    axis = _unit(delta)
    d = np.clip(np.linalg.norm(delta), abs(l - r) + 0.1, l + r - 0.1)
    along = (l * l - r * r + d * d) / (2 * d)
    pole = _unit((b - a) - axis * (axis @ (b - a)))
    elbow = a + axis * along + pole * np.sqrt(max(0, l * l - along * along))
    grip = a + axis * d
    upper = _turn(b - a, elbow - a)
    lower = _turn(c - b, grip - elbow)
    for name, parent, rot in [
        (side + "Arm", shoulder, upper),
        (side + "ForeArm", arm, upper.inv() * lower),
    ]:
        key = (name, "rotation")
        base = Rotation.from_matrix(
            world[parent, :3, :3] / np.linalg.norm(world[parent, :3, 0])
        )
        tracks[key][k] = (
            base.inv() * rot * base * Rotation.from_quat(tracks[key][k])
        ).as_quat()
    return grip


def _orient(tracks, k, name, v):
    key = (name, "rotation")
    old = Rotation.from_quat(tracks[key][k])
    tracks[key][k] = (_turn(old.as_matrix()[:, 1], v) * old).as_quat()


def _axe(mask, head, hand):
    # Search a sphere of possible handle directions near the inferred fist.
    i = np.arange(360)
    y = (i + 0.5) / 180 - 1
    r = np.sqrt(1 - y * y)
    d = np.stack([r * np.cos(i * 2.4), y, r * np.sin(i * 2.4)], axis=1)
    points = head - d * 7
    evidence = _sample(mask, points).mean(0)
    handle = _sample(mask, head - d * 3.5).mean(0)
    score = (
        evidence[:, 2]
        + 0.3 * evidence[:, 0]
        + 0.5 * handle[:, 3]
        - 0.017 * np.linalg.norm(points - hand, axis=1)
    )
    return points[score.argmax()]


def _shield(tracks, k, action, world, actor, px):
    # The shield is carried on the right arm. Frame zero of the draw matches
    # the upright stance, then it swings over the right shoulder, point down.
    key = "Shield"

    def put(pos, yaw, pitch, roll):
        tracks[key, "translation"][k] = pos / px
        tracks[key, "rotation"][k] = Rotation.from_euler(
            "YXZ", [yaw, pitch, roll], degrees=True
        ).as_quat()

    f = 4
    if action in ("RaisingShield", "LoweringShield"):
        f = k if action == "RaisingShield" else 4 - k
    if f <= 0:
        q = world[actor.names["Spine"], :3, :3]
        q = q / np.linalg.norm(q[:, 0])
        tracks[key, "translation"][k] = world[actor.names["Spine"], :3, 3] + 1.79 * (
            q @ [-0.013, -0.115, -0.122]
        )
        tracks[key, "rotation"][k] = Rotation.from_matrix(
            q @ Rotation.from_euler("YXZ", [180, -10, 30], degrees=True).as_matrix()
        ).as_quat()
        return
    if f == 1:
        target = np.array([-11.0, 42.0, -1.0])
        angles = (-90, -33, 34)
    else:
        # Preserve the body's rise and fall through the shield gait.
        target = tracks[key, "translation"][k] * px + [-6, 3, -4]
        angles = (-16, -22, 14)
        if f == 2:
            target = np.array([-8.0, 41.0, 16.0])
            angles = (-36, -32, -26)
        elif action == "ParryingShield":
            angles = (-6, -43, 0)
    normal = Rotation.from_euler("YXZ", angles, degrees=True).as_matrix()[:, 2]
    grip = _reach(
        actor, tracks, k, "Right", target - normal * 2, px, world, "WillScarlet"
    )
    put(grip + normal * 2, *angles)


def _flail(tracks, k, side, ball, world, actor, px, shield):
    scale = height("WillScarlet")
    shaft, chain = scale * 0.226, scale * 0.154

    def axis(name):
        return Rotation.from_quat(tracks[name, "rotation"][k]).as_matrix()[:, 1]

    a, b = axis("Flail"), axis("Chain")
    # The source rig stores an antiparallel Y alignment as identity.
    # A stationary chain hangs toward the ground.
    if b[1] > 0.99999:
        b = np.array([0.0, -1.0, 0.0])
    if shield:
        a, b = _unit(np.array([0.18, -0.4, -1.0])), np.array([0.0, -1.0, 0.0])
    h = world[actor.names[side + "Hand"], :3, 3] * px
    if ball is None:
        ball = h + shaft * a + chain * b
    target = ball - shaft * a - chain * b
    low_guard = b[1] < -0.93 and not shield
    if low_guard:
        # Project the wrist toward the intended eye before solving the arm.
        shoulder = world[actor.names[side + "Arm"], :3, 3] * px
        target = 0.6 * target + 0.4 * (ball - chain * b) - np.array([0.0, 3.0, 0.0])
        target = shoulder + _unit(target - shoulder) * 20
    # Do not let a noisy observation pull the wrist across the body.
    delta = target - h
    grip = _reach(
        actor,
        tracks,
        k,
        side,
        target
        if low_guard
        else h + delta * min(0.85, 13 / max(0.01, np.linalg.norm(delta))),
        px,
        world,
        "WillScarlet",
    )
    # In the low guard the shoulder-to-ball distance nearly exhausts the
    # arm, shaft and chain. Keep the chain vertical rather than stretching
    # it into a second rigid handle to hit the last couple of sprite pixels.
    if low_guard:
        eye = grip + shaft * _unit(ball - chain * b - grip)
        tracks["Flail", "translation"][k] = grip / px
        tracks["Chain", "translation"][k] = eye / px
        _orient(tracks, k, "Flail", eye - grip)
        _orient(tracks, k, "Chain", b)
        return
    v = ball - grip
    direction = _unit(v)
    length = np.clip(np.linalg.norm(v), shaft - chain + 0.1, shaft + chain - 0.1)
    along = (shaft * shaft - chain * chain + length * length) / (2 * length)
    bend = a - b
    bend = _unit(bend - direction * (direction @ bend))
    eye = (
        grip + direction * along + bend * np.sqrt(max(0, shaft * shaft - along * along))
    )
    tracks["Flail", "translation"][k] = grip / px
    tracks["Chain", "translation"][k] = eye / px
    _orient(tracks, k, "Flail", eye - grip)
    _orient(tracks, k, "Chain", grip + length * direction - eye)


def _draw_bow(actor, tracks, k, stage, world, px):
    # The first two reaching frames show empty hands. Marian swings the
    # stave across her waist before lifting the left limb past her shoulder.
    # Rotate the undrawn strings together with the stave.
    parts = ("Bow", "Top string", "Bottom string")
    if stage <= 2:
        for part in parts:
            tracks[part, "scale"][k] = 0
    if not 1 <= stage <= 5:
        return
    grip, axis = {
        1: ([4, 30, 6], None),
        2: ([5, 29, 9], None),
        3: ([10, 31, 5], [0.68, 0.22, -0.72]),
        4: ([3, 34, 10], [0.57, 0.29, 0.77]),
        5: ([-4, 37, 12], [0.36, 0.77, 0.52]),
    }[stage]
    position = (
        _reach(actor, tracks, k, "Left", np.array(grip), px, world, "LadyMarian") / px
    )
    if axis is None:
        return
    origin = tracks["Bow", "translation"][k].copy()
    old = Rotation.from_quat(tracks["Bow", "rotation"][k])
    turn = _turn(old.as_matrix()[:, 1], np.array(axis))
    for part in parts:
        pos = tracks[part, "translation"][k]
        pos[:] = position + turn.apply(pos - origin)
        q = tracks[part, "rotation"][k]
        q[:] = (turn * Rotation.from_quat(q)).as_quat()


def _upright(actor, tracks, k):
    idle = next(c for c in actor.a.animations if c.name == "WaitingUpright")
    for chan in idle.channels:
        key = actor.nodes[chan.target.node].name, chan.target.path
        if key in tracks:
            tracks[key][k] = actor.get(idle.samplers[chan.sampler].output)[0]


def repair(bank, action, actor, tracks):
    weapons = {
        "LadyMarian": ("Sword", 1.68),
        "Stuteley": ("Hatchet", 1.59),
        "WillScarlet": ("Flail", 1.79),
    }
    if bank not in weapons:
        return
    weapon, size = weapons[bank]
    if bank == "LadyMarian" and action in (
        "TransitionEquipBow",
        "TransitionUnequipBow",
    ):
        for k in range(len(tracks["Bow", "translation"]) - 1):
            stage = k if action == "TransitionEquipBow" else 8 - k
            world = actor.transforms({key: v[k] for key, v in tracks.items()})
            _draw_bow(actor, tracks, k, stage, world, height(bank) / size)
        return
    if (weapon, "translation") not in tracks:
        return
    px = height(bank) / size
    shield = "Shield" in action
    combat = (
        "Sword" in action
        or "Smalltalk" in action
        or action in ("Provoking", "HittingTarget")
    )
    if weapon == "Flail" and not (shield or combat):
        return
    n = _catalog()[1][bank]["actions"][action]["poses"]
    for k in range(n):
        # These endpoints are identical to the first upright sprite in all views.
        if bank == "WillScarlet" and (
            (k == 0 and action in ("TransitionRaisingSword", "RaisingShield"))
            or (k == n - 1 and action in ("TransitionLoweringSword", "LoweringShield"))
        ):
            _upright(actor, tracks, k)
            continue
        pos = tracks[weapon, "translation"][k]
        h = pos * px
        world = actor.transforms({key: v[k] for key, v in tracks.items()})
        mask = _evidence(bank, action, k)
        if weapon == "Flail":
            if shield:
                _shield(tracks, k, action, world, actor, px)
            side = (
                "Left"
                if shield
                else min(
                    ("Left", "Right"),
                    key=lambda s: np.linalg.norm(
                        world[actor.names[s + "Hand"], :3, 3] - pos
                    ),
                )
            )
            ball = _head(mask, h, True)
            if ball is not None or shield:
                _flail(tracks, k, side, ball, world, actor, px, shield)
            continue
        if weapon == "Sword":
            if (action == "TransitionRaisingSword" and k < 4) or (
                action == "TransitionLoweringSword" and k >= 3
            ):
                tracks[weapon, "scale"][k] = 0
                continue
            result = _sword(mask, h)
            # In this windup the nearly vertical sword is hidden by the cloak
            # from behind. Two orthogonal views establish the guard.
            if action == "StrikingRightSword" and k == 0:
                result = np.array([-13.0, 33.0, 12.0]), np.array([0.0, 1.0, 0.0])
            if result is None:
                continue
            grip, direction = result
        else:
            head = _head(mask, h, False)
            if head is None:
                if action in ("TransitionRaisingSword", "TransitionLoweringSword"):
                    tracks[weapon, "scale"][k] = 0
                continue
            grip = _axe(mask, head, h)
            direction = _unit(head - grip)
        actual = _reach(actor, tracks, k, "Right", grip, px, world, bank)
        pos[:] = actual / px
        _orient(tracks, k, weapon, direction)
