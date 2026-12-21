"""Refit rich civilians' arm tracks and render their matching sprite patches.

Run in the campaign staging directory with refinement/new/models present.
All measurements are in body heights relative to each rig's own hip joint.
"""

import argparse
import copy
import json
from pathlib import Path

import numpy as np
from carryfit import iou, native, rendered, save, subset
from fastbake import Fast, height
from PIL import Image
from roster import source
from scipy.spatial.transform import Rotation as Rot

IDLE = "WaitingUpright"
WALK = "WalkingUpright"
RUN = "RunningUpright"
BORED = "WaitingUprightBored"
TRANSITIONS = {
    "Transition" + a + b: (a, b)
    for a, b in (
        (IDLE, BORED),
        (BORED, IDLE),
        (WALK, IDLE),
        (IDLE, WALK),
        (RUN, IDLE),
        (IDLE, RUN),
        (WALK, RUN),
        (RUN, WALK),
    )
}
ACTIONS = (
    IDLE,
    BORED,
    BORED + "Random",
    WALK,
    "WalkingStairs",
    "Turning",
    RUN,
    "Pointing",
    *TRANSITIONS,
)
SIDES = (("Right", -1), ("Left", 1))


def unit(v):
    return v / np.linalg.norm(v)


def align(a, b):
    a, b = unit(a), unit(b)
    return Rot.from_quat([*np.cross(a, b), 1 + np.dot(a, b)]).as_matrix()


def blend(a, b, t):
    return (
        Rot.from_rotvec(
            t * Rot.from_matrix(b @ a.transpose(0, 2, 1)).as_rotvec()
        ).as_matrix()
        @ a
    )


class Arms:
    def __init__(self, m, who):
        self.woman = who == "WomanCivilianRich"
        self.ids = m.names
        bind = m.transforms()
        H = self.H = np.ptp(m.skin(bind)[:, 1])
        self.rest = bind[:, :3, 3] / H
        # Hidden equipment has zero scale. Only joint matrices carry arm rotations.
        self.axes = np.zeros_like(bind[:, :3, :3])
        self.axes[m.ids] = Rot.from_matrix(bind[m.ids, :3, :3]).as_matrix()
        self.palm = {}
        for side, h in SIDES:
            j = m.names[side + "Hand"]
            select = np.where(m.j == m.ids.index(j), m.w, 0).sum(axis=1) > 0.55
            # Fit the finger axis in the bind pose. Neither rig has articulated
            # fingers, and the hand mesh isn't parallel to the forearm bone.
            points = m.skin(bind)[select] / H - self.rest[j]
            _, _, axes = np.linalg.svd(points, full_matrices=False)
            self.palm[side] = axes[0] * np.sign(np.dot(points.mean(0), axes[0]))

    def gesture(self, side, h, mode, k, n, M):
        if mode in TRANSITIONS:
            a, b = TRANSITIONS[mode]
            return blend(
                self.gesture(side, h, a, 0, 22, M),
                self.gesture(side, h, b, 0, 22, M),
                (k + 0.5) / n,
            )
        i, j, l = [self.ids[side + name] for name in ("Arm", "ForeArm", "Hand")]
        shoulder = (M[i, :3, 3] - M[self.ids["Hips"], :3, 3]) / self.H
        upper = self.rest[j] - self.rest[i]
        lower = self.rest[l] - self.rest[j]
        a, b = np.linalg.norm(upper), np.linalg.norm(lower)

        def rotate(u, v, fingers):
            U = align(upper, u)
            V = align(lower, v)
            F = align(V @ self.palm[side], fingers) @ V
            return np.stack((U, V, F)) @ self.axes[[i, j, l]]

        def reach(goal, pole, fingers):
            d = goal - shoulder
            axis = unit(d)
            dist = np.clip(np.linalg.norm(d), abs(a - b) + 0.002, a + b - 0.001)
            length = (a * a + dist * dist - b * b) / (2 * dist)
            bend = unit(pole - axis * np.dot(axis, pole))
            u = length * axis + np.sqrt(max(0, a * a - length * length)) * bend
            return rotate(u, dist * axis - u, fingers)

        def hip():
            return reach(
                [h * 0.119, 0.035, 0.038] if self.woman else [-0.116, 0.042, 0.030],
                [h, 0, -0.50],
                [-h * 0.74, -0.30, 0.64],
            )

        def clasp():
            # Stagger the fingers in height and depth over the skirt.
            return reach(
                [0.069 * h, -0.007 - 0.013 * h, 0.105 + 0.009 * h],
                [h, -0.3, -0.48],
                [-h, -0.22, 0.04],
            )

        def swing(wave):
            drive = h * wave
            # Clear the belt pouch during the forward shoulder turn. Preserve
            # the natural swing width once the hand travels past the tunic.
            clearance = max(0, 0.118 - h * shoulder[0]) * 8
            return rotate(
                [h * (0.32 + clearance), -1, -0.12 + 0.40 * drive],
                [-h * 0.035, -1, 0.37 + 0.48 * drive],
                [-h * 0.02, -1, 0.15 + 0.46 * drive],
            )

        def rest():
            if self.woman:
                return hip() if h > 0 else clasp()
            return hip() if h < 0 else swing(0.0)

        if mode in (IDLE, BORED):
            return rest()
        if mode == BORED + "Random":
            if self.woman == (h < 0):
                chin = reach(
                    [0.05 * h, 0.225, 0.112], [h, -0.9, 0.2], [-0.38 * h, 0.75, -0.35]
                )
                return blend(rest(), chin, np.sin(k * np.pi / (n - 1)) ** 1.25)
            return rest()
        if mode == "Pointing":
            if h > 0:
                return rest()
            point = rotate([0.01, -0.07, 1], [0.13, 0.14, 1], [0.09, 0.10, 1])
            return blend(rest(), point, [0, 0.25, 0.68, 0.94, 1, 0.86, 0.27, 0][k])
        if mode == RUN:
            drive = h * np.sin(2 * np.pi * (k // 2) / 16)
            if self.woman:
                return rotate(
                    [0.49 * h, -1, -0.30 + 0.7 * drive],
                    [0.12 * h, -0.53 + 0.46 * drive, 0.87],
                    [0.11 * h, -0.50 + 0.38 * drive, 1],
                )
            return rotate(
                [0.32 * h, -1, -0.25 + 0.94 * drive],
                [-h * (0.18 + 0.32 * drive), 0.10 + 0.73 * drive, 0.92],
                [-h * 0.21, 0.19 + 0.86 * drive, 1],
            )
        if self.woman:
            return clasp()
        phase = k / n if mode != "Turning" else [0, 2, 3, 4, 6, 8, 9, 10][k] / 12
        return swing(np.sin(2 * np.pi * phase))

    def apply(self, m, clip, n):
        tracks = {
            (c.target.node, c.target.path): clip.samplers[c.sampler]
            for c in clip.channels
        }
        old = {key: m.get(s.output) for key, s in tracks.items()}
        updated = {}
        for k in range(n):
            M = m.transforms(
                {(m.nodes[j].name, p): track[k] for (j, p), track in old.items()}
            )
            for side, h in SIDES:
                target = self.gesture(side, h, clip.name, k, n, M)
                parent = Rot.from_matrix(
                    M[self.ids[side + "Shoulder"], :3, :3]
                ).as_matrix()
                for suffix, world in zip(
                    ("Arm", "ForeArm", "Hand"), target, strict=True
                ):
                    idx = self.ids[side + suffix]
                    updated.setdefault(idx, []).append(
                        Rot.from_matrix(parent.T @ world).as_quat()
                    )
                    parent = world
        for j, seq in updated.items():
            seq.append(seq[0] if clip.extras["loop"] else seq[-1])
            keys = np.asarray(seq, dtype="f4")
            for k in range(1, len(keys)):
                if np.dot(keys[k], keys[k - 1]) < 0:
                    keys[k] *= -1
            sampler = tracks[j, "rotation"]
            acc = copy.deepcopy(m.a.accessors[sampler.output])
            if len(keys) != acc.count or not np.isfinite(keys).all():
                raise ValueError(clip.name)
            view = copy.deepcopy(m.a.bufferViews[acc.bufferView])
            view.byteOffset = len(m.data)
            view.byteLength = keys.nbytes
            m.data.extend(keys.tobytes())
            acc.bufferView = len(m.a.bufferViews)
            acc.byteOffset = 0
            sampler.output = len(m.a.accessors)
            m.a.bufferViews.append(view)
            m.a.accessors.append(acc)


def fit(who, models):
    dest = Path("wealth")
    bank = source(who)
    profile = json.loads((bank / "manifest.json").read_bytes())["profiles"][0]
    groups = {
        key: sorted(
            [r for r in profile["rows"] if r["action"] == key],
            key=lambda r: r["direction"],
        )
        for key in ACTIONS
    }
    m, doc = subset(models / (who + ".glb"), ACTIONS)
    m.data = bytearray(m.data)
    arms = Arms(m, who)
    clips = {a.name: a for a in m.a.animations}
    for key, rows in groups.items():
        if [r["direction"] for r in rows] != list(range(16)):
            raise ValueError(key)
        arms.apply(m, clips[key], len(rows[0]["frames"]))
    (dest / "models").mkdir(exist_ok=True, parents=True)
    save(dest / "models" / (who + ".glb"), m, doc, m.data)
    actor = Fast(
        who, height(who), 2, model=subset(dest / "models" / (who + ".glb"), ACTIONS)[0]
    )
    before = Fast(
        who,
        height(who),
        2,
        model=subset(models / (who + ".glb"), ACTIONS)[0],
    )
    root = dest / "banks" / f"Cast {who}.rhs.d"
    (root / "frames").mkdir(exist_ok=True, parents=True)
    scores = {}
    for key, rows in groups.items():
        n = len(rows[0]["frames"])
        stats = []
        for k, (old, new) in enumerate(
            zip(before.matrices(key, n), actor.matrices(key, n), strict=True)
        ):
            prev = list(before.render(old))
            for d, (raw, w, h, x, y) in enumerate(actor.render(new)):
                truth = native(bank, profile, rows[d], k)
                stats.append(
                    (
                        iou(truth, rendered(prev[d])),
                        iou(truth, rendered((raw, w, h, x, y))),
                    )
                )
                filename = f"wealth-{key}-{k}-{d}.png"
                target = root / "frames" / filename
                tmp = target.with_suffix(".tmp")
                Image.frombytes("RGB", (w, h), raw).save(tmp, "PNG", compress_level=1)
                tmp.replace(target)
                rows[d]["frames"][k].update(
                    file=filename,
                    offset_x=profile["center_x"] + x,
                    offset_y=profile["center_y"] + y,
                )
        for row in rows:
            row["path"] = "frames"
        scores[key] = np.mean(stats, axis=0).tolist()
        print(who, key, scores[key], flush=True)
    (root / "patch.json").write_text(json.dumps(groups))
    (dest / (who + ".json")).write_text(json.dumps(scores))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--models", type=Path, default=Path("refinement/new/models"))
    args = parser.parse_args()
    if args.models.resolve() == Path("wealth/models").resolve():
        parser.error("Use a separate input directory")
    for who in ("ManCivilianRich", "WomanCivilianRich"):
        fit(who, args.models)
