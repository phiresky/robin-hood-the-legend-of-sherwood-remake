"""Fit forest Robin's hands, nock and bow to the level and high shots."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from scipy.spatial.transform import Rotation

from carryfit import subset
from fidelity import embedded_frames
from forest_staff import PALMS, hold
from greatsword_hands import fit_grip
from guard_bank import solve
from halberd_hands import batch, frame, prop_scale
from pixel_guard import rejected
from pose_matches import signature
from reconstruct_bow import _axes, _put
from repair_cast import refit, tracks_for
from spatial_splat import Renderer
from stock_playback import sample_tracks, world_matrices
from town_contacts import PLAIN

LEVEL = "AimingWithBow"
HIGH = LEVEL + "Up"
SHOT = "ShootingWithBow"
RAISE = "TransitionRaisingBow"
LOWER = "TransitionLoweringBow"
ACTIONS = {LEVEL, HIGH, SHOT, SHOT + "Up", RAISE, LOWER}
REST = np.array([-1.27, 2.78, 0])
FLIGHT = 52.0
# Wrist rotation corrections (radians), wrist and nock in native pixel units.
# Chosen from multiview fits with the nock touching the outside of the fingers.
ANCHORS = {
    LEVEL: (
        [-0.5140643, 0.4225954, 0.3490453],
        [-6.449401, 43.554391, 3.176830],
        [-5.601565, 44.685738, 7.766164],
    ),
    RAISE: (
        [0.1348495, 0.3981612, -0.0351027],
        [-6.212831, 42.314218, 3.874415],
        [-5.616406, 42.97234, 8.159791],
    ),
    HIGH: (
        [0.0842715, 0.2586418, 0.2430457],
        [-5.313178, 42.261396, 3.128966],
        [-5.543066, 43.692402, 7.455436],
    ),
}


def source(name, k):
    if name in (RAISE, LOWER):
        return [(LEVEL, 0), (RAISE, 1), (HIGH, 0)][k if name == RAISE else 2 - k]
    if name.startswith(SHOT):
        if k == 0:
            return (LEVEL if name == SHOT else HIGH, 0)
        if k == 3:
            return SHOT, 3
    return name, k


def verify(bank, clips):
    refs = {
        n: embedded_frames(Path("CastViewer/assets"), bank, clips[n].extras["actionId"])
        for n in ACTIONS
    }
    for name in ACTIONS:
        if name.startswith(SHOT) and clips[name].extras["actionDone"] != 1:
            raise ValueError(f"{name} release timing changed")
        for k in range(len(clips[name].extras["frames"])):
            n, j = source(name, k)
            if signature(refs[n], j) != signature(refs[name], k):
                raise ValueError(f"{name} key {k} no longer matches {n} key {j}")


def support(actor, doc, src, px, names=ACTIONS):
    w, spans, edges = batch(src, doc)
    mask = np.zeros(len(w), bool)
    for name in names:
        mask[spans[name]] = True
    bow = w[:, actor.names["Bow"]]
    bind = actor.transforms()
    axis = bow[:, :3, 1].copy()
    h = actor.names["LeftHand"]
    along = w[:, h, :3, :3] @ np.linalg.solve(bind[h, :3, :3], frame("Left")[:, 2])
    axis /= np.linalg.norm(axis, axis=1, keepdims=True).clip(min=1e-8)
    axis[(axis * along).sum(1) < 0] *= -1
    _, turn = fit_grip(
        actor,
        w,
        edges,
        bind,
        px,
        "Left",
        False,
        mask,
        bow[:, :3, 3] * px,
        axis,
        0.0,
        palm_offset=PALMS["Left"].center,
        lock_axis=True,
    )
    return {name: turn[spans[name]] for name in names}


def strings(tr, k, B, rest, nock, px):
    for sign, node in ((1, "Top string"), (-1, "Bottom string")):
        tip = rest + sign * 21.42 * B[:, 1] / px
        delta = nock - tip
        _put(
            tr,
            node,
            k,
            tip,
            _axes(delta, B[:, 0]),
            [1.75, np.linalg.norm(delta) * px / 63, 1.75],
        )


def arrow(tr, k, B, pos, draw, px):
    axis = pos - draw + B @ REST / px
    axis /= np.linalg.norm(axis)
    _put(
        tr,
        "ExtractionArrow",
        k,
        draw + 0.815 * axis,
        _axes(axis, B[:, 1]),
        [1, 0.815 / 0.54, 1],
    )


def prepare(a, c, turn, ref, px):
    name = c.name
    n = len(turn)
    tr = {key: v.copy() for key, v in tracks_for(a, c).items()}
    for j, key in enumerate(["Shoulder", "Arm", "ForeArm", "Hand"]):
        v = tr["Left" + key, "rotation"]
        v[:n] = (Rotation.from_quat(v[:n]) * Rotation.from_matrix(turn[:, j])).as_quat()
    for key in ref:
        if key[0].startswith("LeftCurl"):
            tr[key] = np.tile(ref[key][0], (n + 1, 1))
        if key[0].startswith("RightCurl"):
            tr[key] = np.tile([0.0, 0.0, 0.0, 1.0], (n + 1, 1))
            if name in ANCHORS:
                tr[key][int(name == RAISE)] = Rotation.from_rotvec(
                    0.80 * Rotation.from_quat(ref[key][0]).as_rotvec()
                ).as_quat()
    if name in ANCHORS:
        i = int(name == RAISE)
        rotation, wrist, nock = ANCHORS[name]
        w = world_matrices(a, tr)[:-1]
        h = a.names["RightHand"]
        w[i, h, :3, :3] = Rotation.from_rotvec(rotation).as_matrix() @ w[i, h, :3, :3]
        w[i, h, :3, 3] = np.asarray(wrist) / px
        hold(a, tr, w, px, ["Right"])
    if name == SHOT:
        # Keep the returning lower string outside the inner forearm.
        q = Rotation.from_quat(tr["Bow", "rotation"][1]) * Rotation.from_euler(
            "y", 0.22
        )
        tr["Bow", "rotation"][1] = q.as_quat()
    for k, m in enumerate(world_matrices(a, tr)[:-1]):
        if source(name, k) != (name, k):
            continue
        pos = m[a.names["LeftGrasp"], :3, 3]
        tr["Bow", "translation"][k] = pos
        B = m[a.names["Bow"], :3, :3]
        rest = pos - 8.19 * B[:, 2] / px
        draw = rest
        if name in ANCHORS:
            draw = np.asarray(nock) / px
            arrow(tr, k, B, pos, draw, px)
        strings(tr, k, B, rest, draw, px)
    return tr


def release(tr, px):
    """Keep the arrow moving forward until its stepped visibility switches off."""
    rotation = tr["ExtractionArrow", "rotation"]
    position = tr["ExtractionArrow", "translation"]
    ray = Rotation.from_quat(rotation[0]).as_matrix()[:, 1]
    rotation[1:] = rotation[0]
    position[1:] = position[0] + ray * FLIGHT / px


def assemble(src, base, dst):
    a, d = subset(src, ("",))
    clips = {c.name: c for c in a.a.animations}
    verify(src.stem, clips)
    px = prop_scale(a, src.stem)
    turn = support(a, d, src, px)
    ref = tracks_for(a, clips["WaitingSword"])
    poses = {n: prepare(a, clips[n], turn[n], ref, px) for n in ACTIONS if n != LOWER}

    def apply(b, c, actor, tr, orig):
        n = len(c.extras["frames"])
        for k in range(n):
            donor, j = source(c.name, k)
            for key, v in poses[donor].items():
                if key not in tr:
                    if "Curl" not in key[0]:
                        raise ValueError(key)
                    tr[key] = np.tile([0.0, 0.0, 0.0, 1.0], (n + 1, 1))
                tr[key][k] = v[j]
        if c.name.startswith(SHOT):
            release(tr, px)

    refit(base, dst, only=ACTIONS, hook=apply)


def dense(a, c, tr, steps, px):
    t = sample_tracks(a, c, tr, steps)
    shot = c.name.startswith(SHOT)
    if shot:
        # Delay recoil until the shaft passes over the rest.
        for node, kind in t:
            if node.startswith(("Left", "Spine", "Hips", "Bow")):
                key = node, kind
                for i in range(1, steps):
                    phase = max(0, (i / steps - 0.6) / 0.4)
                    u, v = tr[key][:2]
                    if kind == "rotation":
                        u, v = Rotation.from_quat([u, v])
                        t[key][i] = (
                            u * Rotation.from_rotvec(phase * (u.inv() * v).as_rotvec())
                        ).as_quat()
                    else:
                        t[key][i] = u + phase * (v - u)
    w = world_matrices(a, t)
    if not shot:
        axis = tr["ExtractionArrow", "rotation"]
        draws = (
            tr["ExtractionArrow", "translation"]
            - 0.815 * Rotation.from_quat(axis).as_matrix()[:, :, 1]
        )
        finger = np.isin(
            a.j,
            [
                i
                for i, j in enumerate(a.ids)
                if (a.nodes[j].name or "").startswith("RightCurl")
                or a.nodes[j].name == "RightHand"
            ],
        )
        ids = (finger * a.w).sum(1) > 0.55
        # Follow the nearest surface points on the two endpoint gloves.
        fingers = []
        for key in range(3):
            skin = a.skin(w[key * steps])[ids] * px
            index = np.linalg.norm(skin - draws[key] * px, axis=1).argmin()
            fingers.append((index, draws[key] * px - skin[index]))
        desired = w[:-1].copy()
        anchor = {}
        for i, m in enumerate(w[:-1]):
            k, phase = divmod(i, steps)
            if not phase or k == 2:
                continue
            u = phase / steps
            draw = draws[k] * (1 - u) + draws[k + 1] * u
            draw[0] -= 0.8 * np.sin(np.pi * u) / px
            anchor[i] = draw
            skin = a.skin(m)[ids] * px
            near = []
            for key in [k, k + 1]:
                index, offset = fingers[key]
                near.append(skin[index] + offset)
            desired[i, a.names["RightHand"], :3, 3] += (
                draw - ((1 - u) * near[0] + u * near[1]) / px
            )
            if (k == 0) == (c.name == "TransitionRaisingBow"):
                desired[i, a.names["RightHand"], :3, 3] -= (
                    np.sin(np.pi * u) ** 3 * np.array([-0.20, 0.0, 0.20]) / px
                )
        hold(a, t, desired, px, ["Right"])
        for key in t:
            t[key][::steps] = tr[key]
        w = world_matrices(a, t)
    for i, m in enumerate(w):
        if i % steps == 0 or i >= steps * (3 if shot else 2):
            continue
        pos = m[a.names["LeftGrasp"], :3, 3]
        t["Bow", "translation"][i] = pos
        B = m[a.names["Bow"]]
        front = B[:3, 2]
        rest = pos - 8.19 * front / px
        if not shot:
            draw = anchor[i]
            arrow(t, i, B[:3, :3], pos, draw, px)
            nock = draw
        elif i < steps:
            t["ExtractionArrow", "rotation"][i] = tr["ExtractionArrow", "rotation"][0]
            ray = Rotation.from_quat(tr["ExtractionArrow", "rotation"][0]).as_matrix()[
                :, 1
            ]
            t["ExtractionArrow", "translation"][i] = (
                tr["ExtractionArrow", "translation"][0] + ray * i / steps * FLIGHT / px
            )
            draw = t["ExtractionArrow", "translation"][i] - 0.815 * ray
            nock = rest + (draw - rest) * np.clip((rest - draw) @ ray * px / 3, 0, 1)
        else:
            nock = rest
        strings(t, i, B[:3, :3], rest, nock, px)
    return t


def refine(src, dst, installed):
    if (
        src.name != "RobinHood.glb"
        or dst.name != src.name
        or len({p.resolve() for p in (src, dst, installed)}) != 3
    ):
        raise ValueError(
            "Provide separate input, output and installed forest Robin files"
        )
    dst.parent.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(dir=dst.parent) as tmp:
        stage = Path(tmp) / "poses" / src.name
        result = Path(tmp) / "aim" / src.name
        gpu = Renderer()

        def step(b, c, a, tr, orig):
            solve(gpu, b, c, a, tr, 44, mobile=True)

        try:
            # Include neighboring load poses in the velocity constraints.
            refit(src, stage, only=PLAIN, hook=step)
        finally:
            gpu.close()
        assemble(stage, src, result)
        from forest_load import refine as load_bow

        loaded = Path(tmp) / "loaded" / src.name
        load_bow(stage, result, loaded)
        bad = rejected(src.stem, installed, loaded)
        if bad:
            raise ValueError(bad)
        loaded.replace(dst)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("src", "dst", "installed"):
        p.add_argument(name, type=Path)
    refine(**vars(p.parse_args()))
