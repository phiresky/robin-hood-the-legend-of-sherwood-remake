"""Officer B rest, gesture and transition arm corrections.

Run from the campaign staging directory with the full models/ present.
Write model and sprite patches to offrest/ for merge_poses.py.
"""

import copy
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from carryfit import iou, native, rendered, save, subset
from fastbake import Fast, height, renderer
from PIL import Image
from roster import source
from scipy.spatial.transform import Rotation as Rot
from wealthfit import Arms, align, blend, unit

NAMES = [f"Officier B{i:02d}" for i in range(5)]
IDLE = "WaitingUpright"
ALERT = "WaitingAlerted"
FOLD = IDLE + "Bored"
DRAW = ("TransitionRaisingSword", "TransitionLoweringSword")
TRANSITIONS = {}
for start, end in [
    (IDLE, FOLD),
    (IDLE, ALERT),
    (IDLE, "Special"),
    (IDLE, "Sitting"),
    (ALERT, "LeaningOut"),
    (ALERT, "RunningAlerted"),
    (ALERT, "WalkingAlerted"),
    (IDLE, "WalkingUpright"),
    (IDLE, "RunningUpright"),
]:
    TRANSITIONS["Transition" + start + end] = (start, end)
    TRANSITIONS["Transition" + end + start] = (end, start)
TRANSITIONS["TransitionWaitingAlertedWaitingUprightOfficer"] = (ALERT, IDLE)
ACTIONS = (
    IDLE,
    ALERT,
    FOLD,
    FOLD + "Random",
    "LookingRight",
    "LookingLeft",
    "LookingRightAlerted",
    "LookingLeftAlerted",
    "Pointing",
    "GatheringSoldiers",
    "Special",
    "Sitting",
    *TRANSITIONS,
    *DRAW,
)


class Officer(Arms):
    def gesture(self, side, h, mode, k, n, M):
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

        def down():
            # The left hand hangs just outside the sheathed sword.
            outside = max(0.19, (0.173 - h * shoulder[0]) / a)
            return rotate(
                [h * outside, -1, -0.14], [-h * 0.05, -1, 0.27], [-h * 0.02, -1, 0.12]
            )

        def folded():
            # The forearms overlap in front of the chain mail.
            return reach(
                [-0.048 * h, 0.188 + 0.028 * h, 0.146 - 0.008 * h],
                [h, -0.5, 0.4],
                [-h, 0.13, -0.41],
            )

        def state(action):
            if action == IDLE:
                return down()
            if action == ALERT:
                return (
                    down()
                    if h < 0
                    else reach([0.154, 0.09, 0.097], [1, 0, -0.7], [-0.7, -0.47, 0.15])
                )
            if action == FOLD:
                return folded()
            if action == "Sitting":
                return reach(
                    [h * 0.139, 0.041, 0.161], [h, -0.8, -0.4], [-h * 0.17, -0.37, 1]
                )
            if action == "Special":
                return reach(
                    [h * 0.086, 0.263, 0.137], [h, -1, 0.4], [-h * 0.24, 0.89, -0.42]
                )
            # Keep the moving end of locomotion and leaning transitions intact.
            return Rot.from_matrix(M[[i, j, l], :3, :3]).as_matrix()

        if mode in DRAW:
            frame = k if mode == DRAW[0] else n - 1 - k
            if frame == 0:
                return down()
            if frame == 7:
                return state("combat")
            if h > 0:
                brace = reach(
                    [0.159, 0.062, 0.015], [1, -0.4, -0.5], [-0.64, -0.81, 0.15]
                )
                return blend(brace, state("combat"), max(0, (frame - 4) / 3))
            goal = [
                [-0.053, 0.066, 0.132],
                [0.076, 0.084, 0.111],
                [0.054, 0.112, 0.156],
                [-0.042, 0.239, 0.251],
                [-0.154, 0.379, 0.277],
                [-0.248, 0.233, 0.275],
            ][frame - 1]
            return reach(goal, [-1, -0.46, 0.1], [0.48, 0.21, 0.65])
        if mode in TRANSITIONS:
            start, end = TRANSITIONS[mode]
            t = k / (n - 1)
            if FOLD in (start, end):
                t = t if end == FOLD else 1 - t
                # Lift the elbows before crossing the arms, clear of the belt.
                midway = rotate(
                    [h * 0.22, -1, 0.42], [-h * 0.46, 0.26, 1], [-h, 0.14, 0.5]
                )
                return (
                    blend(down(), midway, t * 2)
                    if t <= 0.5
                    else blend(midway, folded(), 2 * t - 1)
                )
            if n == 2:
                t = (k + 0.5) / n
            return blend(state(start), state(end), t)
        if mode.startswith("Looking"):
            return state(ALERT if mode.endswith("Alerted") else IDLE)
        if mode == FOLD + "Random":
            if h < 0:
                return down()
            rub = reach([0.112, 0.294, 0.047], [1, -0.83, -0.2], [-0.21, 0.70, -0.47])
            return blend(
                down(), rub, [0, 0.48, 0.9, 1, 0.92, 1, 0.92, 0.78, 0.32, 0][k]
            )
        if mode in ("Pointing", "GatheringSoldiers"):
            if h > 0:
                return down()
            if mode == "Pointing":
                weight = [0, 0.24, 0.71, 0.99, 1, 0.74, 0.28, 0][k]
                signal = rotate([0.19, -0.09, 1], [0.09, 0.24, 1], [0.09, 0.26, 1])
            else:
                weight = [0, 0.10, 0.41, 0.83, 1, 1, 0.83, 0.49, 0.21, 0][k]
                signal = rotate([-0.46, 0.36, 1], [0.12, 1, 0.08], [0.14, 1, 0.09])
            return blend(down(), signal, weight)
        return state(mode)

    def apply(self, m, clip, n):
        super().apply(m, clip, n)
        if clip.name not in DRAW:
            return
        # Follow the newly posed wrist during the draw. Keep the sheathed
        # and weapon-ready endpoints so the adjacent clips meet exactly.
        tracks = {
            (c.target.node, c.target.path): clip.samplers[c.sampler]
            for c in clip.channels
        }
        old = {key: m.get(s.output) for key, s in tracks.items()}
        sword = self.ids["Sword"]
        xyz = old[sword, "translation"].copy()
        quat = old[sword, "rotation"].copy()
        for k in range(n):
            frame = k if clip.name == DRAW[0] else n - 1 - k
            if frame < 2 or frame == 7:
                continue
            M = m.transforms(
                {(m.nodes[j].name, p): track[k] for (j, p), track in old.items()}
            )
            wrist = M[self.ids["RightHand"], :3, 3]
            elbow = M[self.ids["RightForeArm"], :3, 3]
            xyz[k] = wrist + 0.032 * self.H * unit(wrist - elbow)
            axis = [
                [0.11, -0.71, -0.69],
                [0.25, -0.68, -0.70],
                [0.69, -0.65, -0.25],
                [0.86, -0.41, 0.2],
                [0.53, 0.61, 0.58],
            ][frame - 2]
            quat[k] = Rot.from_matrix(align([0, 1, 0], axis)).as_quat()
        for k in range(1, len(quat)):
            if quat[k] @ quat[k - 1] < 0:
                quat[k] *= -1
        for path, values in [("translation", xyz), ("rotation", quat)]:
            sampler = tracks[sword, path]
            acc = copy.deepcopy(m.a.accessors[sampler.output])
            view = copy.deepcopy(m.a.bufferViews[acc.bufferView])
            view.byteOffset = len(m.data)
            view.byteLength = values.nbytes
            m.data.extend(values.tobytes())
            acc.bufferView = len(m.a.bufferViews)
            acc.byteOffset = 0
            sampler.output = len(m.a.accessors)
            m.a.bufferViews.append(view)
            m.a.accessors.append(acc)


def groups_for(who):
    bank = source(who)
    profile = json.loads((bank / "manifest.json").read_bytes())["profiles"][0]
    groups = {
        key: sorted(
            [r for r in profile["rows"] if r["action"] == key],
            key=lambda r: r["direction"],
        )
        for key in ACTIONS
    }
    for key, rows in groups.items():
        if [r["direction"] for r in rows] != list(range(16)):
            raise ValueError((who, key))
    return bank, profile, groups


DEST = Path("offrest")


def build(who):
    _, _, groups = groups_for(who)
    m, doc = subset(Path("models", who + ".glb"), ACTIONS)
    m.data = bytearray(m.data)
    arms = Officer(m, who)
    clips = {a.name: a for a in m.a.animations}
    for key, rows in groups.items():
        arms.apply(m, clips[key], len(rows[0]["frames"]))
    (DEST / "models").mkdir(exist_ok=True, parents=True)
    save(DEST / "models" / (who + ".glb"), m, doc, m.data)
    print("model", who, flush=True)


def bake(who):
    bank, profile, groups = groups_for(who)

    def actor(folder):
        return Fast(
            who, height(who), 1, model=subset(folder / (who + ".glb"), ACTIONS)[0]
        )

    after = actor(DEST / "models")
    before = actor(Path("models"))
    root = DEST / "banks" / f"Cast {who}.rhs.d"
    (root / "frames").mkdir(exist_ok=True, parents=True)
    scores = {}
    for key, rows in groups.items():
        n = len(rows[0]["frames"])
        stats = []
        for k, (old, new) in enumerate(
            zip(before.matrices(key, n), after.matrices(key, n), strict=True)
        ):
            prev = list(before.render(old))
            for d, frame in enumerate(after.render(new)):
                raw, w, h, x, y = frame
                truth = native(bank, profile, rows[d], k)
                stats.append(
                    (iou(truth, rendered(prev[d])), iou(truth, rendered(frame)))
                )
                filename = f"offrest-{key}-{k}-{d}.png"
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
        print(who, key, np.round(scores[key], 3), flush=True)
    (root / "patch.json").write_text(json.dumps(groups))
    (DEST / (who + ".json")).write_text(json.dumps(scores))


if __name__ == "__main__":
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(build, NAMES))
        renderer()
        list(pool.map(bake, NAMES))
