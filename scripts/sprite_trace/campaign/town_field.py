"""Fit RobinTown's uncovered bow poses and transfer the grip from the upper limb."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from scipy.spatial.transform import Rotation

from archer_contacts import LOAD, SHOT, UNLOAD
from carryfit import subset
from greatsword_hands import fit_grip
from guard_bank import solve
from halberd import prop_scale
from halberd_hands import batch
from halberd_hands import frame as hand_frame
from hand_intersections import audit
from pixel_guard import rejected
from reconstruct_bow import _axes, _put
from repair_cast import refit, tracks_for
from spatial_splat import Renderer
from stock_playback import world_matrices
from town_contacts import OPEN_REST, PLAIN, limb_offset

EQUIP = "TransitionEquipBow"
UNEQUIP = "TransitionUnequipBow"
ACTIONS = PLAIN | {EQUIP, UNEQUIP}


def pose(src, dst):
    gpu = Renderer()

    def step(b, c, a, tr, orig):

        if c.name == "TransitionEquipBow":
            solve(gpu, b, c, a, tr, 12, upper_only=True)
        else:
            solve(gpu, b, c, a, tr, 12, mobile=True)
        if c.name == "TransitionUnequipBow":
            for key in tr:
                tr[key][-2] = orig[key][-2]

    try:
        refit(src, dst, only=ACTIONS, hook=step)
    finally:
        gpu.close()


def hands(src, dst):
    a, d = subset(src, ("",))
    px = prop_scale(a, src.stem)
    w, spans, edges = batch(src, d)
    bind = a.transforms()
    names = ACTIONS | {"DyingBow", "FallingBackBow", "ExtractingArrowBow"}
    ref = tracks_for(
        a, next(c for c in a.a.animations if c.name == "AimingWithBowAnonymous")
    )

    def held(side):
        node = "Bow" if side == "Left" else "Arrow"
        mask = np.zeros(len(w), bool)
        for n in names:
            z = spans[n]
            mask[z] = np.linalg.norm(w[z, a.names[node], :3, 1], axis=1) > 0.05
            if n == "TransitionEquipBow":
                mask[z][:2] = False
            if n == "TransitionUnequipBow":
                mask[z][7:] = False
        O = w[:, a.names[node], :3, 3] * px
        if side == "Left":
            for name, ids in (
                ("TransitionEquipBow", (2, 3)),
                ("TransitionUnequipBow", (6,)),
            ):
                for k in ids:
                    i = spans[name].start + k
                    B = w[i, a.names[node]]
                    O[i] += px * limb_offset(B, name, k)
        if side == "Right":
            for name in (LOAD, UNLOAD):
                O[spans[name]][2] = [-5, 55, -10]
                O[spans[name]][3 if name == LOAD else 1] = [-7, 44, 3]
        D = w[:, a.names["Bow"], :3, 1].copy()
        hand = a.names[side + "Hand"]
        along = w[:, hand, :3, :3] @ np.linalg.solve(
            bind[hand, :3, :3], hand_frame(side)[:, 2]
        )
        D /= np.linalg.norm(D, axis=1, keepdims=True).clip(1e-8)
        D[(D * along).sum(1) < 0] *= -1
        return mask, fit_grip(a, w, edges, bind, px, side, False, mask, O, D, 0.0)[1]

    fits = {s: held(s) for s in ("Left", "Right")}

    def step(b, c, a, tr, orig):
        z = spans[c.name]
        n = z.stop - z.start
        name = c.name

        for side, (mask, T) in fits.items():
            if not mask[z].any():
                continue
            for j, key in enumerate(["Shoulder", "Arm", "ForeArm", "Hand"]):
                v = tr[side + key, "rotation"]
                v[:n] = (
                    Rotation.from_quat(v[:n]) * Rotation.from_matrix(T[z, j])
                ).as_quat()
            for key in ref:
                if key[0].startswith(side + "Curl"):
                    tr[key] = np.tile([0.0, 0.0, 0.0, 1.0], (n + 1, 1))
                    tr[key][:n][mask[z]] = ref[key][0]
        w = world_matrices(a, tr)
        for k, m in enumerate(w[:n]):
            if not fits["Left"][0][z][k]:
                continue
            S = m[a.names["Bow"]]
            pos = m[a.names["LeftGrasp"], :3, 3]
            if (name == "TransitionEquipBow" and k in (2, 3)) or (
                name == "TransitionUnequipBow" and k == 6
            ):
                pos = pos - limb_offset(S, name, k)
            draw = m[a.names["RightGrasp"], :3, 3]
            tr["Bow", "translation"][k] = pos
            up, front = S[:3, 1], S[:3, 2]

            rest = pos - 0.129 * 1.78 * front
            nock = rest
            if m[a.names["Arrow"], :3, :3].any():
                tr["Arrow", "translation"][k] = draw
                if (name == LOAD and k < 4) or (name == UNLOAD and k > 0):
                    if (name == LOAD and k == 2) or (name == UNLOAD and k == 2):
                        tr["Arrow", "rotation"][k] = _axes(
                            np.array([0.2, -1.0, -0.07]), up
                        )
                    else:
                        tr["Arrow", "rotation"][k] = _axes(
                            np.array([-0.48, -0.3, 1]),
                            up,
                        )
                else:
                    tr["Arrow", "rotation"][k] = _axes(
                        pos - draw + (S[:3, :3] @ OPEN_REST) / px, up
                    )
                    nock = draw
            for node, sign in (("Upper string", 1), ("Lower string", -1)):
                tip = rest + sign * 0.356 * 1.78 * up
                delta = nock - tip
                _put(
                    tr,
                    node,
                    k,
                    tip,
                    _axes(delta, S[:3, 0]),
                    [1.75, np.linalg.norm(delta) / 1.79, 1.75],
                )

    refit(src, dst, only=names, hook=step)


def joins(src, dst):
    """Reuse shared poses without changing a clip's event or duration."""
    a, _ = subset(src, ("",))
    poses = {c.name: tracks_for(a, c) for c in a.a.animations}
    level = ("AimingWithBow", 0)
    high = ("AimingWithBowUp", 0)
    ready = (LOAD, 0)
    changes = {
        EQUIP: [(9, ready)],
        "StandingUpBow": [(9, ready)],
        SHOT: [(0, level), (3, ready)],
        SHOT + "Up": [(0, high), (3, ready)],
        LOAD: [(6, level)],
        "TransitionRaisingBow": [(0, level), (2, high)],
        "TransitionLoweringBow": [
            (0, high),
            (1, ("TransitionRaisingBow", 1)),
            (2, level),
        ],
    }

    def step(b, c, a, tr, orig):
        if c.name == "TransitionEquipBow":
            v = tr["LeftForeArm", "rotation"]
            q = Rotation.from_quat(v[:2])
            v[1] = (
                q[0] * Rotation.from_rotvec(0.92 * (q[0].inv() * q[1]).as_rotvec())
            ).as_quat()
        for k, (n, i) in changes[c.name]:
            donor = poses[n]
            for key in set(tr) | set(donor):
                if key not in tr and "Curl" in key[0]:
                    tr[key] = np.tile(
                        [0.0, 0.0, 0.0, 1.0], (len(c.extras["frames"]) + 1, 1)
                    )
                if key in tr and key in donor:
                    tr[key][k] = donor[key][i]
                elif key in tr and "Curl" in key[0]:
                    tr[key][k] = [0.0, 0.0, 0.0, 1.0]

    refit(src, dst, only=set(changes), hook=step)


def refine(src, dst, installed):
    if (
        src.name != "RobinTown.glb"
        or dst.name != src.name
        or dst.resolve() in (src.resolve(), installed.resolve())
    ):
        raise ValueError("Provide separate RobinTown.glb files")
    with TemporaryDirectory() as temp:
        path = Path(temp)
        mid = path / "pose" / src.name
        armed = path / "grip" / src.name
        result = path / "joined" / src.name
        pose(src, mid)
        hands(mid, armed)
        joins(armed, result)
        bad = rejected(src.stem, installed, result)
        if bad:
            raise ValueError(bad)
        hits = audit(result)
        if hits:
            raise ValueError(hits[:12])
        dst.parent.mkdir(exist_ok=True, parents=True)
        dst.write_bytes(result.read_bytes())


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("src", type=Path)
    p.add_argument("dst", type=Path)
    p.add_argument("installed", type=Path)
    args = p.parse_args()
    refine(args.src, args.dst, args.installed)
