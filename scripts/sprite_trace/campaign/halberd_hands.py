"""Articulate both guards' finger chains and fit both hands over the native timeline.

Run in output/cast on Guard A00 after guard_strafe and optional retexturing.
Use spear_contacts for the full Guard B00 sequence. Both use the spatial
renderer for pose refinement and CPU PyTorch for grip derivatives.
"""

import argparse
import itertools
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import torch
from scipy.optimize import minimize
from scipy.spatial.transform import Rotation
from scripts.sprite_trace.campaign.temporal_audit import neighbors
from scripts.third_person.actors import Model, animation

from armfit import unit
from carryfit import subset
from guard_bank import solve
from guard_parry import tighten
from guard_rest import collapse_grips, fit_collapse, fit_rest, settle_hands
from guard_stride import decelerate
from guard_turn import grip
from halberd import prop_scale
from pixel_guard import rejected
from precision_feet import place_boot
from repair_cast import append_track, refit, save, validate
from repair_mounted import _dimensions
from spatial_splat import Renderer


def fit_fall(src, dst, gpu):
    def fit(bank, c, a, tr, orig):
        dims = _dimensions(a, bank)
        if len(c.extras["frames"]) != 5:
            raise ValueError("Unexpected fall duration")
        # Ground clearance and stride from dark boot pixels across all views.
        px = dims[2]
        spear = bank == "Guard B00"
        targets = [
            ([-4, 7, 5], [4, 2, -9]),
            ([-5, 4, 13], [4, 2, -6]),
            ([-6, 1, 13], [4, 3, -4]),
            ([-6, 0, 9], [5, 1, -2]),
            ([-6, 0, 7], [6, 1, -1]),
        ]

        if spear:
            targets[1:4] = [
                ([-5, 4, 13], [4, 2, -7]),
                ([-6, 1, 13], [4, 4, -5]),
                ([-6, 0, 9], [4, 2, -3]),
            ]
        offsets = (-5, 13) if spear else (7, -15)

        def plant():
            for k, p in enumerate(targets):
                for side, xyz in zip(["Right", "Left"], p):
                    place_boot(a, tr, k, side, xyz, px, None)

        def pose():
            for k in range(5):
                grip(a, tr, k, dims, *offsets)
                for _ in range(4):
                    tighten(a, tr, k, px)

        for key in tr:
            if key[0].startswith(("Spine", "Head", "neck")) or key[0].endswith(
                "Shoulder"
            ):
                tr[key][:5] = orig[key][0]
        pose()
        plant()
        solve(gpu, bank, c, a, tr, 16)
        plant()
        solve(gpu, bank, c, a, tr, 6)
        pose()
        solve(gpu, bank, c, a, tr, 6)
        for k in range(5):
            for _ in range(4):
                tighten(a, tr, k, px)

    refit(src, dst, only={"FallingInHole"}, hook=fit)


def frame(side):
    f = 1 if side == "Right" else -1
    return Rotation.from_rotvec([0, f * 0.37, 0]).as_matrix()


SIDES = ("Right", "Left")
BENDS = [(3.25, 67), (5.05, 70), (6.30, 55)]


SPEAR_BENDS = [(3.05, 67), (4.75, 70), (5.95, 55)]


def weights(local, f, bends=BENDS):
    x, y, z = local.T
    # Bend the four fingers together. Leave the thumb on the opposite
    # side of the haft and feather its boundary with the palm.
    thumb = np.clip((x * f - 0.05) * 2.5, 0, 1) * np.clip((z - 1.6) * 2, 0, 1)
    bend = np.column_stack(
        [np.clip(-y - start + 0.50, 0, 1) * (1 - thumb) for start, _ in bends]
    )
    return -np.diff(
        np.column_stack([np.ones(len(local)), bend, np.zeros(len(local))]), axis=1
    )


def grip_center(side, spear=False):
    f = 1 if side == "Right" else -1
    return frame(side) @ np.array([0.32 * f, -3.00 if spear else -3.20, 0.95])


@dataclass(frozen=True)
class Palm:
    """Grip offset in bind space, finger bends in pixels/degrees and lateral pivots."""

    center: np.ndarray
    bends: tuple
    lateral: tuple = (-0.95, -0.95, -0.95)


def rig(a, doc, data, bind, px, spear, *, palms=None):
    if any(side + "Grasp" in a.names for side in SIDES):
        raise ValueError("This rig already has grip markers")
    skin = doc["skins"][0]
    skin["joints"] = list(skin["joints"])
    inv = list(a.inv)
    nodes = doc["nodes"]
    j = a.j.copy()
    w = a.w.copy()
    xyz = a.skin(bind)
    joints = {}
    for side, f in zip(SIDES, [1, -1]):
        palm = (
            palms[side]
            if palms is not None
            else Palm(grip_center(side, spear), tuple(SPEAR_BENDS if spear else BENDS))
        )
        layout = palm.bends
        if len(layout) != 3 or len(palm.lateral) != 3:
            raise ValueError("Expected three finger pivots")
        h = a.names[side + "Hand"]
        n = a.ids.index(h)
        root = bind[h]
        wrist = root[:3, 3]
        local = (xyz - wrist) @ frame(side) * px
        matrix = np.linalg.inv(root[:3, :3]) / px
        nodes[h].setdefault("children", []).append(len(nodes))
        nodes.append(
            {
                "name": side + "Grasp",
                "translation": (matrix @ palm.center).tolist(),
            }
        )
        parent = h
        prev = wrist
        bends = []
        for i, (start, angle) in enumerate(layout):
            pivot = (
                wrist + frame(side) @ np.array([palm.lateral[i] * f, -start, 0]) / px
            )
            child = len(nodes)
            nodes[parent].setdefault("children", []).append(child)
            nodes.append(
                {
                    "name": side + "Curl" + str(i + 1),
                    "translation": np.linalg.solve(root[:3, :3], pivot - prev).tolist(),
                }
            )
            T = root.copy()
            T[:3, 3] = pivot
            inv.append(np.linalg.solve(T, root @ a.inv[n]))
            axis = unit(matrix @ frame(side)[:, 2]) * f
            bends.append((child, np.deg2rad(angle) * axis))
            skin["joints"].append(child)
            parent, prev = child, pivot
        joints[side] = bends
        idx = np.where((w * (j == n)).sum(1) > 0)[0]
        prob = weights(local[idx], f, layout)
        for k, channels in zip(idx, prob):
            if channels[0] == 1:
                continue
            base = w[k, j[k] == n].sum()
            new = np.r_[w[k] * (j[k] != n), channels * base]
            ids = np.r_[j[k], n, np.arange(len(inv) - 3, len(inv))]
            top = np.argsort(-new)[:4]
            w[k] = new[top] / new[top].sum()
            j[k] = ids[top]
    j[w == 0] = 0
    attr = doc["meshes"][0]["primitives"][0]["attributes"]
    for k, arr in [(attr["JOINTS_0"], j), (attr["WEIGHTS_0"], w)]:
        acc = doc["accessors"][k]
        view = doc["bufferViews"][acc["bufferView"]]
        start = view.get("byteOffset", 0) + acc.get("byteOffset", 0)
        if (
            acc["componentType"] not in (5121, 5123, 5126)
            or arr.nbytes != a.get(k).nbytes
        ):
            raise ValueError("Unexpected skin attribute layout")
        data[start : start + arr.nbytes] = arr.tobytes()
    acc = doc["accessors"][skin["inverseBindMatrices"]]
    inv = np.array(inv, dtype="<f4").transpose(0, 2, 1)
    doc["bufferViews"][acc["bufferView"]] = {
        "buffer": 0,
        "byteOffset": len(data),
        "byteLength": inv.nbytes,
    }
    data.extend(inv.tobytes())
    acc["count"] = len(inv)
    return joints


def batch(src, doc):
    model = Model(src)
    actions = {
        c["name"]: {"id": c["extras"]["actionId"], "poses": len(c["extras"]["frames"])}
        for c in doc["animations"]
    }
    ranges, _, world = animation(model, actions)
    spans = {n: ranges[v["id"]] for n, v in actions.items()}
    edge = []
    for c in doc["animations"]:
        name = c["name"]
        span = spans[name]
        for k in range(span.start, span.stop - 1):
            edge.append((k, k + 1))
        if c["extras"]["loop"] and span.stop - span.start > 1:
            edge.append((span.stop - 1, span.start))
        a, b = neighbors(name, set(spans), src.stem)
        if a in spans:
            edge.append((spans[a].stop - 1, span.start))
        if b in spans:
            edge.append((span.stop - 1, spans[b].start))
    return world, spans, np.array(edge).T


def contacts(P, O, D, spans, side, spear):
    gap = np.linalg.norm(np.cross(P - O, D), axis=1)
    # Proximity alone confuses the free hand with the gripping hand on
    # ladders and can pick up the blade after a weapon has been dropped.
    held = (gap < 2.65) & np.any(D, axis=1)
    for name, span in spans.items():
        if name.startswith("ClimbingLadder") or name == "WriggleUnderNet":
            held[span] = side == ("Left" if spear else "Right")
        if name in ("SleepingUpright", "BeingTied", "RunningUpright", "FallingInHole"):
            held[span] = True
        if name == "Placeholder161":
            held[span.stop - 1] = True
        if name == "TransitionSleepingWaitingUpright":
            held[span.start] = True
        if name in ("DyingUpright", "DyingSword"):
            held[span.start : span.start + len(collapse_grips(spear))] = True
            if not spear:
                held[span.start + 5 : span.stop] = False
        if (
            "ClimbingLadder" in name
            and side == ("Right" if spear else "Left")
            and name.startswith("Transition")
        ):
            held[span] &= ((P[span] - O[span]) * D[span]).sum(1) < 19
    return held & np.any(D, axis=1)


def grip_pins(spans, side, spear):
    """Distances along the shaft in native pixels, paired with arm regularization."""
    right = side == "Right"
    for name in ("DyingUpright", "DyingSword"):
        span = spans[name]
        if span.stop - span.start != 8:
            raise ValueError(name)
        for k, pair in enumerate(collapse_grips(spear)):
            yield span.start + k, pair[0 if right else 1], 0.22 if spear else 0.2
    if spear:
        for name in ("StrikingRoundRightSword", "StrikingSemiroundRightSword"):
            yield spans[name].start + 6, -8 if right else 2, 0.22
    # The sleeping loop and the two transitions share one leaning pose.
    sleeping = spans["SleepingUpright"]
    v = (9 if right else 18) if spear else (11 if right else 1)
    for i in range(sleeping.start, sleeping.stop):
        yield i, v, 0.3
    yield spans["Placeholder161"].stop - 1, v, 0.3
    yield spans["TransitionSleepingWaitingUpright"].start, v, 0.3
    tied = (5 if right else 14) if spear else (14 if right else 4)
    yield spans["BeingTied"].start, tied, 0.2


def solve_arm(a, world, spans, edges, bind, px, side, spear):
    arm, elbow, hand = [a.names[side + k] for k in ("Arm", "ForeArm", "Hand")]
    pole = world[:, a.names["Pole"]]
    U, E, W = [world[:, j, :3, 3] * px for j in (arm, elbow, hand)]

    def normal(x):
        return x / np.linalg.norm(x, axis=1, keepdims=True).clip(1e-8)

    D = normal(pole[:, :3, 1])
    O = pole[:, :3, 3] * px
    P = W + normal(W - E) * 1.8
    held = contacts(P, O, D, spans, side, spear)
    ids = np.flatnonzero(held)
    # Corrections multiply on the right of each local joint rotation.
    J = world[:, [arm, elbow, hand], :3, :3]
    R = J / np.linalg.norm(J, axis=2, keepdims=True)
    offsets = np.stack([E - U, W - E], axis=1)
    bone = np.einsum("nkji,nkj->nki", R[:, :2], offsets)
    local = R.copy()
    local[:, 1:] = R[:, :-1].transpose(0, 1, 3, 2) @ R[:, 1:]
    hand_base = np.linalg.inv(bind[hand, :3, :3])
    palm = hand_base @ grip_center(side, spear)
    along = hand_base @ frame(side)[:, 2]
    targets = O + D * np.sum((P - O) * D, axis=1, keepdims=True)
    fall = spans["FallingInHole"]
    targets[fall] = O[fall] + D[fall] * (7 if side == "Right" else -11.5)
    if spear:
        targets[fall] = O[fall] + D[fall] * (-5 if side == "Right" else 13)
    run = spans["RunningUpright"]
    slide = (
        (-5 if side == "Right" else 13) if spear else (7 if side == "Right" else -14)
    )
    targets[run] = O[run] + D[run] * slide
    relax = np.ones((len(E), 1))
    relax[fall] = 0.13
    relax[run] = 0.25
    if spear:
        # Keep the adjacent hand clear of the lodged arrow during extraction.
        relax[spans["ExtractingArrowUpright"].start + 2] = 8
    pins = []
    for i, v, weight in grip_pins(spans, side, spear):
        pins.append(i)
        relax[i] = weight
        targets[i] = O[i] + D[i] * v
    relax = torch.from_numpy(relax)

    def tensor(x):
        return torch.as_tensor(x, dtype=torch.float64)

    r = tensor(local)
    arm0, el0, w0, dirs, goal, seg = [tensor(x) for x in (U, E, W, D, targets, bone)]
    center = tensor(palm * np.linalg.norm(J[:, 2, :, 0], axis=1)[:, None])
    axis = tensor(unit(along))
    A, B = edges
    local0 = tensor(
        np.concatenate(
            [
                np.linalg.solve(
                    world[:, a.names[side + "Shoulder"], :3, :3], world[:, arm, :3, :3]
                )[:, None],
                local[:, 1:],
            ],
            axis=1,
        )
    )
    hips = tensor(world[:, a.names["Hips"], :3, 3] * px)

    def travel(w):
        return torch.linalg.vector_norm((w - hips)[A] - (w - hips)[B], dim=1)

    limit = travel(w0).clamp(min=8.5)

    def speeds(rotation):
        return (rotation[A] - rotation[B]).square().sum((2, 3))

    before = speeds(local0).clamp(min=2.7)

    if spear:
        before = before.clamp(max=7)
    lower, upper = (-23, 22.8) if spear else (-32, 15.5)

    def loss(x, contact):
        delta = torch.tensor(x.reshape(-1, 3, 4), requires_grad=True)
        q = torch.zeros((*r.shape[:2], 4), dtype=delta.dtype)
        q[:, :, 3] = 1
        q[ids] = delta
        q = q / torch.linalg.vector_norm(q, dim=-1, keepdim=True).clamp(min=1e-8)
        b, c, d, t = q.unbind(-1)
        z = b * 0
        K = torch.stack([z, -d, c, d, z, -b, -c, b, z], -1).view(-1, 3, 3, 3)
        T = torch.eye(3) + 2 * (K * t[:, :, None, None] + K @ K)
        u, e, h = (r @ T).unbind(1)
        e = u @ e
        h = e @ h
        el = arm0 + (u @ seg[:, 0, :, None]).squeeze(-1)
        w = el + (e @ seg[:, 1, :, None]).squeeze(-1)
        diff = w + (h @ center[:, :, None]).squeeze(-1) - goal
        slide = (diff * dirs).sum(1, keepdim=True)
        miss = diff - slide * dirs

        def sq(a):
            return a.square().sum()

        cost = (
            contact * sq(miss[ids])
            + 0.24 * sq(slide[ids])
            + 35 * sq((h @ axis - dirs)[ids])
        )
        axial = ((w + (h @ center[:, :, None]).squeeze(-1) - tensor(O)) * dirs).sum(1)
        cost += (
            contact
            * (sq(torch.relu(axial[ids] - upper)) + sq(torch.relu(lower - axial[ids])))
            + 12 * sq(slide[fall])
            + 3 * sq(slide[run])
            + 6 * sq(slide[pins])
        )
        cost += (
            0.42 * sq((w - w0) * relax)
            + 0.75 * sq((el - el0) * relax)
            + 0.2 * sq(torch.linalg.vector_norm(delta, dim=-1) - 1)
        )
        cost += 0.75 * sq(T[A] - T[B]) + 0.18 * sq(T - torch.eye(3))
        cost += 0.25 * sq(((w - w0)[A] - (w - w0)[B]) * relax[A])
        cost += (70 if spear else 32) * sq(torch.relu(speeds(local0 @ T) - before))
        cost += (85 if spear else 12) * sq(torch.relu(travel(w) - limit))
        cost += 2200 * sq(torch.relu(0.984 - ((h @ axis) * dirs).sum(1)[ids]))
        cost.backward()
        return cost.item(), delta.grad.numpy().ravel()

    x = np.tile([0.0, 0.0, 0.0, 1.0], len(ids) * 3)
    # Start with a soft constraint so the elbow can swivel before locking
    # the palm to the shaft. Keep the fingers below the raised metal collar.
    for contact in (2.0, 32.0, 180.0):
        res = minimize(
            loss,
            x,
            args=(contact,),
            jac=True,
            method="L-BFGS-B",
            options={"maxiter": 175},
        )
        if res.status not in (0, 1) or not np.isfinite(res.fun):
            raise ValueError(f"Failed {side} grip fit: {res.message}")
        x = res.x
    q = np.tile([0.0, 0.0, 0.0, 1.0], (len(world), 3, 1))
    q[ids] = x.reshape(-1, 3, 4)
    T = Rotation.from_quat(q.reshape(-1, 4)).as_matrix().reshape(-1, 3, 3, 3)
    return held, T


def articulate(src, dst, *, solver=solve_arm, include_shoulder=False, palms=None):
    torch.set_num_threads(1)
    a, doc = subset(src, ("WaitingUpright",))
    bind = a.transforms()
    px = prop_scale(a, src.stem)
    world, spans, edges = batch(src, doc)
    data = bytearray(a.data)
    spear = src.stem == "Guard B00"
    joints = rig(a, doc, data, bind, px, spear, palms=palms)
    for side in SIDES:
        held, T = solver(a, world, spans, edges, bind, px, side, spear)
        chain = [side + joint for joint in ("Shoulder", "Arm", "ForeArm", "Hand")]
        if include_shoulder:
            shoulder = a.names[chain[0]]
            parent = next(n.name for n in a.nodes if shoulder in (n.children or []))
            chain.insert(0, parent)
        for c in doc["animations"]:
            name = c["name"]
            span = spans[name]
            n = span.stop - span.start
            if not held[span].any():
                continue

            def add(i, q, n=n, c=c):
                v = validate(np.vstack([q, q[:1]]), "rotation", n, c["extras"]["loop"])
                append_track(doc, data, c, (i, "rotation"), v)

            for i, angle in joints[side]:
                add(i, Rotation.from_rotvec(held[span, None] * angle).as_quat())
            for k, (parent, child) in enumerate(itertools.pairwise(chain)):
                i = a.names[child]
                rot = np.linalg.solve(
                    world[span, a.names[parent], :3, :3], world[span, i, :3, :3]
                )
                add(i, Rotation.from_matrix(rot @ T[span, k]).as_quat())
    save(dst, doc, data)


def run(src, out):
    dst = out / src.name
    if src.stem not in ("Guard A00", "Guard B00") or src.resolve() == dst.resolve():
        raise ValueError(
            "Use a Guard A00 or Guard B00 master and a separate output directory"
        )
    out.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(dir=out) as folder:
        fall = Path(folder) / src.name
        gpu = Renderer()
        try:
            fit_fall(src, fall, gpu)
            if src.stem == "Guard A00":
                walk = Path(folder) / "walk" / src.name
                decelerate(fall, walk, gpu)
                rest = Path(folder) / "rest" / src.name
                fit_rest(walk, rest, gpu)
                fall = Path(folder) / "collapse" / src.name
                fit_collapse(rest, fall, gpu)
        finally:
            gpu.close()
        trial = Path(folder) / "grip" / src.name
        articulate(fall, trial)
        if src.stem == "Guard A00":
            settled = Path(folder) / "settled" / src.name
            gpu = Renderer()
            try:
                settle_hands(trial, settled, gpu)
            finally:
                gpu.close()
            trial = settled
        bad = rejected(src.stem, src, trial)
        if bad:
            raise ValueError(f"Unstable hand fit: {bad}")
        trial.replace(dst)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("src", type=Path)
    p.add_argument("out", type=Path)
    args = p.parse_args()
    run(args.src, args.out)
