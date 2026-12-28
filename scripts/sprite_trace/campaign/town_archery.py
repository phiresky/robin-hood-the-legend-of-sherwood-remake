"""Recover RobinTown's hooded draw, two-handed release and cloth colors."""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

import numpy as np
from scipy.spatial.transform import Rotation

from archer_bow import replace
from archer_contacts import LOAD, UNLOAD, palm_positions
from armfit import align
from carryfit import subset
from contour_bake import contour_grade
from fastbake import STYLES, Fast, height
from greatsword_hands import fit_grip
from halberd import prop_scale
from halberd_hands import articulate
from halberd_hands import frame as hand_frame
from hand_intersections import audit
from paired_depth import SIDE, canvas
from pixel_cast import read, transform
from pixel_guard import rejected
from reconstruct_bow import _axes, _put
from reconstruct_color import _projector, _solve
from reconstruct_score import _reference, _rendered
from repair_cast import refit, save
from stock_playback import world_matrices
from town_cloak import cloak, write
from town_contacts import ACTIONS, REST

CLIPS = ACTIONS | {"TransitionEquipBowAnonymous", "TransitionUnequipBowAnonymous"}


def reach(a, m, tr, k, px, side, goal):
    arm, fore = [a.names[side + x] for x in ("Arm", "ForeArm")]
    start = m[arm, :3, 3] * px
    mid = m[fore, :3, 3] * px
    current = palm_positions(m, a.names, side) * px
    if np.linalg.norm(goal - current) < 0.001:
        return
    u, v = mid - start, current - mid
    length = np.clip(
        np.linalg.norm(goal - start),
        abs(np.linalg.norm(u) - np.linalg.norm(v)) + 0.04,
        np.linalg.norm(u) + np.linalg.norm(v) - 0.04,
    )
    axis = (goal - start) / np.linalg.norm(goal - start)
    along = (u @ u - v @ v + length**2) / (2 * length)
    pole = u - axis * (u @ axis)
    elbow = axis * along + pole / np.linalg.norm(pole) * np.sqrt(
        max(0, u @ u - along**2)
    )
    U = align(u, elbow) @ m[arm, :3, :3]
    V = align(v, axis * length - elbow) @ m[fore, :3, :3]
    tr[side + "Arm", "rotation"][k] = Rotation.from_matrix(
        np.linalg.solve(m[a.names[side + "Shoulder"], :3, :3], U)
    ).as_quat()
    tr[side + "ForeArm", "rotation"][k] = Rotation.from_matrix(
        np.linalg.solve(U, V)
    ).as_quat()


def loose_hands(b, c, a, tr, orig):
    """Route the empty hands around the hood on the way to and from the quiver."""
    px = prop_scale(a, b)

    w = world_matrices(a, tr)
    n = len(c.extras["frames"])
    for k, m in enumerate(w[:n]):
        if not m[a.names["Open cape"], :3, :3].any():
            continue
        equip = c.name.startswith(("TransitionEquip", "TransitionUnequip"))
        stage = (k if c.name.startswith("TransitionEquip") else 6 - k) if equip else -1
        goals = []
        if stage in (1, 2):
            goals.append(
                (
                    "Left",
                    (
                        np.array([13.5, 50.0, -5.0])
                        if stage == 2
                        else np.array([14.5, 46.0, 3.5])
                    ),
                )
            )
        R = palm_positions(m, a.names, "Right") * px
        if not m[a.names["Arrow"], :3, :3].any():
            if stage in (1, 2, 3):
                R += np.array([-2.0, 0, 1.8])
            elif stage == 4:
                R += np.array([-2.3, 1.0, 1.0])
            elif stage == 5:
                R = np.array([-12.0, 42.0, 0.4])
            elif (
                stage == 6
                or (c.name.startswith("Shooting") and k == 4)
                or (c.name.startswith(LOAD) and k == 0)
                or (c.name.startswith(UNLOAD) and k == 4)
            ):
                R = np.array([-10.75, 45.0, -8.0])
            elif c.name.startswith("Shooting"):
                R = np.array([-12.0, 43.25, 1.7 - k])
            else:
                continue
            goals.append(("Right", R))
        for side, goal in goals:
            reach(a, m, tr, k, px, side, goal)


def draw_bow(b, c, a, tr, orig):
    px = prop_scale(a, b)
    name = c.name.removesuffix("Anonymous")
    play = name.startswith("Shooting")
    equip = name in ("TransitionEquipBow", "TransitionUnequipBow")
    w = world_matrices(a, tr)
    n = len(c.extras["frames"])
    for k, m in enumerate(w[:n]):
        S = m[a.names["Bow"]]
        if not S[:3, :3].any():
            continue
        L = palm_positions(m, a.names, "Left") * px
        R = palm_positions(m, a.names, "Right") * px
        stage = k if name == "TransitionEquipBow" else 6 - k if equip else -1
        load = k if name == LOAD else [5, 3, 2, 1, 0][k] if name == UNLOAD else -1
        visible = m[a.names["Arrow"], :3, :3].any()
        if stage == 3:
            L = np.array([4.0, 44.0, 15.0])
        elif stage in (4, 5):
            L = (
                np.array([2.0, 36.0, 17.0])
                if stage == 4
                else np.array([-0.8, 33.0, 18.0])
            )
        elif load in (0, 1, 2) or stage == 6 or (play and k == 4):
            L += np.array([-0.5, 0, 4.2])
        elif load == 3:
            L[2] += 2
        if visible:
            if load == 2:
                R += np.array([-3.0, 1.0, -1.0])
            elif load == 3:
                R[0] = -10
            elif load != 4:
                R[0] = -11.25
            else:
                R[0] -= 2
        elif play and k < 3:
            R[0] = -9.5
        # Rotate the existing elbow bend toward each target without stretching.
        for side, goal in [("Left", L), ("Right", R)]:
            reach(a, m, tr, k, px, side, goal)
    w = world_matrices(a, tr)
    for k, m in enumerate(w[:n]):
        S = m[a.names["Bow"]]
        if not S[:3, :3].any():
            continue
        pos = palm_positions(m, a.names, "Left")
        draw = palm_positions(m, a.names, "Right")
        tr["Bow", "translation"][k] = pos
        up, front = S[:3, 1], S[:3, 2]
        stage = k if name == "TransitionEquipBow" else 6 - k if equip else -1
        # Turn the limbs clear of the collar before rotating into the draw plane.
        if stage in (3, 4, 5):
            Q = (
                Rotation.from_euler(
                    "yxz",
                    [1.39 if stage == 3 else 1.12 if stage == 4 else 0.79, 0.17, -0.12],
                )
                * Rotation.from_quat(tr["Bow", "rotation"][k]).inv()
            )
        elif (
            (name == LOAD and k >= 4)
            or (name == UNLOAD and k == 0)
            or (name.startswith(("Aiming", "TransitionRaising", "TransitionLowering")))
            or (play and k == 0)
        ):
            Q = Rotation.from_matrix(align(front, pos - draw))
            unit = (pos - draw) / np.linalg.norm(pos - draw)
            Q = Rotation.from_rotvec(unit * -0.20) * Q
        else:
            Q = Rotation.identity()
        tr["Bow", "rotation"][k] = (
            Q * Rotation.from_quat(tr["Bow", "rotation"][k])
        ).as_quat()
        up, front = Q.apply([up, front])
        rest = pos - 0.129 * 1.78 * front
        nock = rest
        if m[a.names["Arrow"], :3, :3].any():
            tr["Arrow", "translation"][k] = draw
            if (name == LOAD and k < 4) or (name == UNLOAD and k > 0):
                if (name == LOAD and k == 2) or (name == UNLOAD and k == 2):
                    tr["Arrow", "rotation"][k] = _axes(np.array([-0.63, 0.32, 0.5]), up)
                else:
                    tr["Arrow", "rotation"][k] = _axes(
                        pos - draw + Q.apply(S[:3, :3] @ np.array([-2.4, 3.8, 0])) / px,
                        up,
                    )
            else:
                tr["Arrow", "rotation"][k] = _axes(
                    pos - draw + Q.apply(S[:3, :3] @ REST) / px, up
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


def grip(a, w, spans, edges, bind, px, side, spear):
    bow = w[:, a.names["Bow"]]
    held = np.zeros(len(w), dtype=bool)
    node = "Bow" if side == "Left" else "Arrow"
    for n, z in spans.items():
        if n in CLIPS:
            held[z] = np.linalg.norm(w[z, a.names[node], :3, 1], axis=1) > 0.05
    O = w[:, a.names[node], :3, 3] * px
    D = bow[:, :3, 1].copy()
    hand = a.names[side + "Hand"]
    along = w[:, hand, :3, :3] @ np.linalg.solve(
        bind[hand, :3, :3], hand_frame(side)[:, 2]
    )
    D /= np.linalg.norm(D, axis=1, keepdims=True).clip(1e-8)
    D[(D * along).sum(1) < 0] *= -1
    return fit_grip(a, w, edges, bind, px, side, spear, held, O, D, 0.0)


def lean(b, c, a, tr, orig):
    px = prop_scale(a, b)
    w = world_matrices(a, tr)
    n = len(c.extras["frames"])
    for k, m in enumerate(w[:n]):
        if not m[a.names["Open cape"], :3, :3].any():
            continue
        tilt = np.clip((m[a.names["LeftHand"], 1, 3] * px - 34) / 14, 0, 1)
        if c.name.startswith(("TransitionEquip", "TransitionUnequip")):
            tilt = 0.0
        shift = np.array([-1.0, -1.0 - 1.4 * tilt, 1.3 + 1.6 * tilt]) / px
        # Ease out of the lean to let the string and shaft pass the hood.
        weight = 1.0
        if c.name.startswith(("TransitionEquip", "TransitionUnequip")):
            weight = 0
        if c.name.startswith("TransitionLoading"):
            weight = [0.7, 0.7, 0.5, 0, 0, 0.7, 1.0][k]
        if c.name.startswith("TransitionUnload"):
            weight = [0.7, 0, 0.5, 0.7, 0.7][k]
        if c.name.startswith("Shooting"):
            weight = [1.0, 0.0, 0.0, 0.0, 0.7][k]
        shift *= weight
        tr["Head", "translation"][k] += np.linalg.solve(
            m[a.names["neck"], :3, :3], shift
        )
        tr["Town hood", "translation"][k] += shift
        tr["Open cape", "translation"][k] += np.array([0.15, 0.45, 0.6]) / px
        tr["Open cape", "scale"][k] *= [1.035, 1.0, 1.04]


def tint(
    src,
    dst,
    root,
    prior,
    *,
    gear=("Town hood", "Open cape", "Fastened cape", "Discarded cape")
):
    """Project shared foreground pixels onto lit triangles with a quarter of directions held out."""
    bank = src.stem
    a, doc = subset(src, ("",))
    names = {
        c.name for c in a.a.animations if "Anonymous" in c.name or "Cape" in c.name
    }

    params = read(prior, bank, "light")
    apply = transform(params, read(prior, bank, "surface")["lighting"]["lut"])
    coeff = json.loads((root / "edge" / (bank + ".json")).read_bytes())["coeff"]
    shadow = json.loads((root / "profiles" / (bank + ".json")).read_bytes())["shadow"]
    fast = Fast(bank, height(bank), 1, model=a, style=STYLES[params["style"]])
    data = bytearray(a.data)
    samples = {s: [] for s in gear}
    tables = {}
    for name in gear:
        p = a.a.meshes[a.nodes[a.names[name]].mesh].primitives[0]
        v = a.get(p.attributes.POSITION)
        f = a.get(p.indices).reshape(-1, 3)
        ids = np.flatnonzero(fast.bones[:, 0] == len(a.ids) + a.names[name])
        assert np.allclose(fast.v[ids, :3], v)
        begins = np.flatnonzero(np.isin(fast.faces[:, 0], ids))
        assert np.array_equal(fast.faces[begins] - ids.min(), f)
        tables[name] = p, SimpleNamespace(v=v, faces=f), begins.min()
    hits = np.empty((16, SIDE, SIDE, 5), "f")
    for action in sorted(names):
        if action.startswith(
            ("Shooting", "TransitionUnequip", "TransitionLowering", "TransitionUnload")
        ):
            continue
        c = fast.clips[action]
        for k, M in enumerate(fast.matrices(action, len(c.extras["frames"]))):
            if (
                k > 0
                and action.startswith(("TransitionEquip", "TransitionLoading"))
                and k % 2
            ):
                continue
            _projector().project_surface(
                len(fast.v),
                len(fast.faces),
                fast.v.ctypes.data,
                fast.faces.ctypes.data,
                fast.bones.ctypes.data,
                fast.weights.ctypes.data,
                M.ctypes.data,
                fast.zoom / 2,
                SIDE,
                hits.ctypes.data,
            )
            for d, frame in enumerate(fast.render(M, shadow=shadow)):
                if d % 4 == 1:
                    continue
                rgb, mask, x, y = _rendered(apply(frame) if apply else frame)
                if coeff is not None:
                    rgb = contour_grade.apply(rgb, mask, coeff)
                ref = canvas(*_reference(bank, c.extras["actionId"], d, k))
                pred = canvas(rgb, mask, x, y)
                ii, jj = np.nonzero(
                    (ref[:, :, 3] > 0) & (pred[:, :, 3] > 0) & (hits[d, :, :, 0] > 0)
                )
                face, u, v, norm, shine = hits[d, ii, jj].T
                delta = np.log(
                    (ref[ii, jj, :3].astype(float) + 18)
                    / (pred[ii, jj, :3].astype(float) + 18)
                )
                weights = np.abs(norm) / (1 + shine / 35)
                for name, (p, obj, start) in tables.items():
                    f = face.astype(int) - 1 - start
                    ok = (f >= 0) & (f < len(obj.faces)) & (weights > 0.13)
                    if ok.any():
                        samples[name].append(
                            (
                                f[ok],
                                np.array([1 - u - v, u, v]).T[ok],
                                delta[ok],
                                weights[ok],
                            )
                        )

    for name, (p, obj, _) in tables.items():
        comp = _solve(obj, samples[name])
        key = p.attributes.COLOR_0
        values = a.get(key).copy()

        values = np.clip(values * np.exp(2.2 * 1.35 * comp), 0, 1).astype("<f4")
        acc = doc["accessors"][key]
        buf = doc["bufferViews"][acc["bufferView"]]
        start = buf.get("byteOffset", 0) + acc.get("byteOffset", 0)
        assert values.nbytes == buf["byteLength"]
        data[start : start + values.nbytes] = values.tobytes()
        acc.update(min=values.min(0).tolist(), max=values.max(0).tolist())
    save(dst, doc, data)


def clear_sleeve(src, dst):
    """Draw the loose fabric away from the shooting wrist."""
    a, d = subset(src, ("WaitingCape",))
    data = bytearray(a.data)
    for name in ("Town hood", "Open cape"):
        p = a.a.meshes[a.nodes[a.names[name]].mesh].primitives[0]
        v = a.get(p.attributes.POSITION).copy() * 32
        x, y, z = v.T
        if name == "Open cape":
            pad = np.exp(-(((y - 37.25) / 4.3) ** 2)) * np.exp(
                -(((z + 0.65) / 5.8) ** 4)
            )
            pad2 = np.exp(-(((y - 26.5) / 6) ** 2)) * np.clip((z + 2) / 4, 0, 1)
            x += np.maximum(0, -x - 4.1) * np.clip(1.48 * pad + 0.62 * pad2, 0, 0.98)
        else:
            x += np.clip(-x / 6, 0, 1) * np.exp(-(((y - 3) / 3.2) ** 2)) * 1.24
        write(a, d, data, p, v / 32)

    save(dst, d, data)


def body_texture(src, dst, prior):
    """Reserve alternate locomotion, combat and transition clips for review."""
    from inverse_texture import prepare

    lighting = read(prior, src.stem, "light")
    lighting["lut"] = read(prior, src.stem, "surface")["lighting"]["lut"]
    prepare(
        src.stem,
        src,
        dst,
        lighting=lighting,
        scores=src.parent / "scores.npz",
        exclude=[
            "ClimbingLadderUp",
            "FallingBackSword",
            "ParryingLowSword",
            "ParryingSword",
            "RunningUpright",
            "ShootingWithBow",
            "StandingUpSword",
            "StrafingRightSword",
            "StrikingStraightStrongSword",
            "TransitionCrouchingUp",
            "WalkingCrouched",
            "WalkingUpright",
        ],
        interior_weighting=True,
        fine_tune=True,
    )


def refine(src, dst, root, prior, retexture=False):
    if src.name != "RobinTown.glb" or src.resolve() == dst.resolve():
        raise ValueError("Use RobinTown.glb and a separate output")
    dst.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=dst.parent) as work:
        if retexture:
            textured = Path(work) / src.name
            body_texture(src, textured, prior)
            source = textured
        else:
            source = src
        base, coat, bow, draw, hands, color = [
            Path(work) / name / src.name
            for name in ("base", "coat", "bow", "draw", "hands", "color")
        ]
        cloak(source, coat, base)
        replace(coat, bow)
        refit(bow, draw, only=CLIPS, hook=draw_bow)
        articulate(draw, hands, solver=grip, include_shoulder=True)
        tint(hands, color, root, prior)
        leaning = Path(work) / "leaning" / src.name
        reach_path = Path(work) / "reach" / src.name
        refit(color, leaning, only=CLIPS, hook=lean)
        refit(leaning, reach_path, only=CLIPS, hook=loose_hands)
        clear_sleeve(reach_path, dst)
    hits = audit(dst)
    bad = rejected(src.stem, src, dst)
    if bad or hits:
        raise ValueError((bad, hits))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("src", type=Path)
    p.add_argument("dst", type=Path)
    p.add_argument("--root", type=Path, default=Path("../phase2"))
    p.add_argument("--prior", type=Path, default=Path("../inverse"))
    p.add_argument(
        "--retexture",
        action="store_true",
        help="Use scores.npz beside the input to fit the body texture",
    )
    args = p.parse_args()
    refine(args.src, args.dst, args.root, args.prior, args.retexture)
