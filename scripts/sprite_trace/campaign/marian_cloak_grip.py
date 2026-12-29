"""Fit Marian's hands and weapons after the independent moving costume pass.

Keep this native output for sprite rendering. The optional marian_cloak_playback
pass adds in-between samples for smooth standalone glTF playback.
Use --match-poses from output/cast with the local sprite references to align
repeated actions, the low parry and the return to standing with a bow.
"""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

import marian_cloak_targets as poses
import numpy as np
from carryfit import subset
from marian_cloak_fit import PIXELS_PER_METRE
from marian_cloak_hands import basis, cuff_pose, parallel, pose, rig
from marian_cloak_mesh import unit
from repair_cast import append_track, save, validate
from scipy.spatial.transform import Rotation
from stock_playback import world_matrices

# Dimensions of the local weapon geometry, before node transforms.
STRING_LENGTH = 1.68
ARROW_HALF = 0.54
ARROW_REST = 0.067
SHAFT_OFFSET = 0.021


def bows(a, w, name, tr, write):
    """Align the nock, string joint and drawing hand. Preserve the release key."""
    if ("Bow", "scale") not in tr or name.startswith("Extracting"):
        return {}
    string = ("Top string", "Bottom string")
    adjusted = {
        k: v.copy() for k, v in tr.items() if k[0] in (*string, "ExtractionArrow")
    }
    grip = {}
    for i, m in enumerate(w[:-1]):
        M = m[a.names["Bow"]]
        if np.linalg.norm(M[:3, 1]) < 0.001:
            continue
        for n in string:
            adjusted[n, "scale"][i, [0, 2]] = 0.68
        n = "ExtractionArrow"
        if (n, "scale") not in tr or not np.any(tr[n, "scale"][i]):
            continue
        if name == "TransitionLoadingBow" and i < 4:
            continue
        if name == "TransitionUnloadBow" and i > 0:
            continue
        wrist = m[a.names["RightHand"], :3, 3]
        fore = unit(wrist - m[a.names["RightForeArm"], :3, 3])
        bow = M[:3, 3]
        up = unit(M[:3, 1])
        out = unit(np.cross(up, bow - wrist))
        off = unit(fore + 0.9 * unit(bow - wrist))
        tip = bow + ARROW_REST * up - SHAFT_OFFSET * out
        p = wrist + 0.081 * unit(off - up * (off @ up)) + 0.035 * up
        axis = unit(tip - p)
        grip[i] = (p, up)
        adjusted[n, "translation"][i] = p + 0.72 * axis
        adjusted[n, "rotation"][i] = Rotation.from_matrix(
            basis(up, axis)[:, [1, 2, 0]]
        ).as_quat()
        adjusted[n, "scale"][i] = [0.73, 0.72 / ARROW_HALF, 0.73]
        for n in string:
            start = m[a.names[n], :3, 3]
            direction = unit(p - start)
            adjusted[n, "rotation"][i] = Rotation.from_matrix(
                basis(out, direction)[:, [1, 2, 0]]
            ).as_quat()
            adjusted[n, "scale"][i, 1] = np.linalg.norm(p - start) / STRING_LENGTH
    for (n, key), v in adjusted.items():
        if not np.array_equal(v[:-1], tr[n, key][:-1]):
            write(n, key, v)
    return grip


# Selected grip and tip measurements from the 16 facings, in camera pixels
# converted to 3D. A two-bone reach keeps the measured blade directions
# without stretching the arm to satisfy an unreachable grip.
TRACES = {
    "StrikingLeftSmalltalk": {2: [11.3, 34.1, 19.2, 12.2, 55.1, 13.1]},
    "ParryingRightSmalltalk": {
        2: [4.5, 28.4, 7.4, -9.2, 40.2, 19.5],
        3: [0.3, 30.7, 5.2, -14.4, 34.9, 20.8],
        4: [0.3, 30.7, 5.2, -14.4, 34.9, 20.8],
    },
    "ParryingLowRightSmalltalk": {
        2: [2.2, 16.5, 12.3, -5.1, 31.9, 26.0],
        3: [2.3, 14.5, 9.5, -7.8, 28.0, 23.4],
        4: [2.3, 14.5, 9.5, -7.8, 28.0, 23.4],
        5: [1.5, 19.4, 13.9, -3.7, 35.8, 27.5],
    },
    "StrikingStraightStrongSword": {2: [-2.0, 27.6, 6.9, -3.5, 44.4, 20.6]},
    "StrikingRoundRightSword": {1: [-13.1, 36.3, 12.4, -13.4, 58.1, 12.5]},
}


def weapon(a, name, w, tr, write, table):
    action = name.replace("Semiround", "Round")
    if action not in table:
        return
    keys = [
        ("Sword", "rotation"),
        ("Sword", "translation"),
        ("RightArm", "rotation"),
        ("RightForeArm", "rotation"),
    ]
    for key in keys:
        tr[key] = tr[key].copy()
    ids = [
        a.names[k] for k in ("RightShoulder", "RightArm", "RightForeArm", "RightHand")
    ]
    for k, row in table[action].items():
        old = w[k]
        shoulder, arm, fore, _ = old[ids]
        A, E, W = old[ids[1:], :3, 3]
        up = np.linalg.norm(E - A)
        low = np.linalg.norm(W - E)
        grip, tip = np.array(row).reshape(2, 3) * (1 / PIXELS_PER_METRE)
        z = unit(tip - grip)
        side = grip - A
        projected = unit(side - z * (z @ side))
        wrist = grip - 0.083 * projected - 0.030 * z
        reach = np.clip(
            np.linalg.norm(wrist - A), abs(up - low) + 0.005, up + low - 0.005
        )
        line = unit(wrist - A)
        G = A + reach * line
        grip += G - wrist
        along = 0.5 * (up * up - low * low + reach * reach) / reach
        # Search the elbow circle for a close pose with room for a wrist.
        angle = np.arange(72) * (2 * np.pi / 72)
        radial = np.sqrt(up * up - along * along)
        pole = unit(E - A - (line @ (E - A)) * line)
        candidate = (
            A
            + along * line
            + radial
            * (
                np.cos(angle[:, None]) * pole
                + np.sin(angle[:, None]) * np.cross(line, pole)
            )
        )
        forearm = unit(G - candidate)
        palm = unit(grip - G)
        loss = np.sum((candidate - E) ** 2, axis=1)
        loss += 0.06 * np.maximum(0, 0.65 - forearm @ palm) ** 2
        loss += 0.13 * np.maximum(0, -0.3 - forearm @ z) ** 2
        elbow = candidate[np.argmin(loss)]
        rotate_upper = parallel(unit(E - A), unit(elbow - A)).as_matrix()
        rotate_fore = parallel(unit(W - E), unit(G - elbow)).as_matrix()
        upper = rotate_upper @ arm[:3, :3]
        lower = rotate_fore @ fore[:3, :3]
        tr[keys[2]][k] = Rotation.from_matrix(
            np.linalg.solve(shoulder[:3, :3], upper)
        ).as_quat()
        tr[keys[3]][k] = Rotation.from_matrix(np.linalg.solve(upper, lower)).as_quat()
        prev = Rotation.from_quat(tr[keys[0]][max(k - 1, 0)]).as_matrix()
        tr[keys[0]][k] = Rotation.from_matrix(
            basis(prev[:, 0], z)[:, [0, 2, 1]] @ np.diag([1.0, 1.0, -1.0])
        ).as_quat()
        tr[keys[1]][k] = grip
    for key in keys:
        write(*key, tr[key])
    w[:] = world_matrices(a, tr)


def stash_hidden(w, tr, write, prop, R, T, hand):
    """Place an invisible weapon at the wrist across the draw and stow boundary."""
    if (prop, "scale") not in tr:
        return
    visible = np.linalg.norm(tr[prop, "scale"], axis=1) > 0.001
    if np.all(visible[:-1]):
        return
    position = tr[prop, "translation"].copy()
    rot = tr[prop, "rotation"].copy()
    for i in np.flatnonzero(~visible[:-1]):
        choices = [j for j in (i - 1, i + 1) if 0 <= j < len(w) - 1 and visible[j]]
        if not choices:
            continue
        j = choices[0]
        offset = np.eye(4)
        offset[:3, :3] = Rotation.from_rotvec(R[j]).as_matrix()
        offset[:3, 3] = T[j]
        carry = w[i, hand] @ np.linalg.inv(w[j, hand] @ offset)
        position[i] = carry[:3, :3] @ position[j] + carry[:3, 3]
        rot[i] = (
            Rotation.from_matrix(carry[:3, :3]) * Rotation.from_quat(rot[j])
        ).as_quat()
    write(prop, "translation", position)
    write(prop, "rotation", rot)
    if prop == "Bow":
        for name in ("Top string", "Bottom string"):
            p = tr[name, "translation"].copy()
            p[~visible] = position[~visible]
            write(name, "translation", p)


def clip(a, d, raw, rigs, binary, donors=None, clear_bow=False):
    name = raw["name"]
    tr = {
        (a.nodes[channel["target"]["node"]].name, channel["target"]["path"]): a.get(
            raw["samplers"][channel["sampler"]]["output"]
        )
        for channel in raw["channels"]
    }

    def original_wrist(s):
        origin, h = rigs[s].grip, rigs[s].wrist
        channel = next(
            u for u in raw["channels"] if u["target"] == {"node": h, "path": "rotation"}
        )
        raw["channels"].append(
            {
                "sampler": channel["sampler"],
                "target": {"node": origin, "path": "rotation"},
            }
        )

    if not any((n, "scale") in tr for n in ("Sword", "Bow")):
        for s in rigs:
            original_wrist(s)
        return
    w = world_matrices(a, tr)
    count = len(w) - 1
    if count != len(raw["extras"]["frames"]):
        raise ValueError(f"Unexpected timeline for {name}")

    def write(node, key, value):
        if isinstance(node, str):
            node = a.names[node]
        append_track(
            d,
            binary,
            raw,
            (node, key),
            validate(value, key, count, raw["extras"]["loop"]),
        )

    table = TRACES
    if donors is not None and (
        name in donors or name in poses.SHIFTS or (clear_bow and name in poses.ROLL)
    ):
        poses.apply(a, name, tr, write, donors, clear_bow)
        w = world_matrices(a, tr)
        table = {**TRACES, **poses.TRACES}
    weapon(a, name, w, tr, write, table)
    nocks = bows(a, w, name, tr, write)
    for s, target in [("Left", "Bow"), ("Right", "Sword")]:
        hand = rigs[s]
        h = hand.wrist
        bridge = hand.bridge
        R = np.zeros((len(w), 3))
        T = R.copy()
        amount = np.zeros(len(w))
        for k, m in enumerate(w[:-1]):
            if s == "Right" and k in nocks:
                T[k], R[k], amount[k] = pose(m, hand, s, *nocks[k], True)
                continue
            W = m[a.names[target]]
            if (
                np.linalg.norm(W[:3, 1]) > 0.001
                and np.linalg.norm(W[:3, 3] - m[h, :3, 3]) < 0.161
            ):
                flip = name in ("FallingBackBow", "BeingDeadFallenBackBow")
                T[k], R[k], amount[k] = pose(
                    m, hand, s, W[:3, 3], W[:3, 1] * (-1 if flip else 1)
                )
        stash_hidden(w, tr, write, target, R, T, h)
        if not amount.any():
            original_wrist(s)
            continue

        sleeves = {
            node: (np.zeros_like(R), np.zeros_like(T)) for node, _, r in bridge.sleeve
        }
        for k in np.flatnonzero(amount):
            for node, rot, loc in cuff_pose(w[k], h, bridge, R[k], T[k]):
                sleeves[node][0][k] = rot
                sleeves[node][1][k] = loc
        for node, (rot, loc) in sleeves.items():
            write(node, "rotation", Rotation.from_rotvec(rot).as_quat())
            write(node, "translation", loc)
        q = tr[s + "Hand", "rotation"].copy()
        q[amount > 0] = a.nodes[h].rotation
        write(hand.grip, "rotation", q)
        for n, b in hand.bends:
            write(n, "rotation", Rotation.from_rotvec(amount[:, None] * b).as_quat())


def native(path, output, *, equipped):
    if path.resolve() == output.resolve() or (
        output.exists() and path.samefile(output)
    ):
        raise ValueError("Use a separate output for the new motion")
    if path.stem != "LadyMarian":
        raise ValueError("Expected the LadyMarian character bank")
    a, d = subset(path, ())
    if "playbackSubdivisions" in d["asset"].get("extras", {}):
        raise ValueError("Start from native frame keys")
    for side in ("Left", "Right"):
        if "Mantle" + side not in a.names or (side + "Grip" in a.names) != equipped:
            needed = "marian_cloak_grip" if equipped else "marian_cloak"
            raise ValueError(f"Run {needed} first")
    return a, d


def publish(output, d, binary):
    output.parent.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(dir=output.parent) as tmp:
        staged = Path(tmp) / output.name
        save(staged, d, binary)
        staged.replace(output)


def build(path, output, match_poses=False, clear_bow=False):
    a, d = native(path, output, equipped=False)
    donors = poses.prepare(a, d) if (match_poses or clear_bow) else None
    rigs, binary = rig(a, d)
    for raw in d["animations"]:
        clip(a, d, raw, rigs, binary, donors, clear_bow)
    publish(output, d, binary)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument(
        "--match-poses",
        action="store_true",
        help="Verify repeated frames against the installed sprites and correct sword and bow poses",
    )
    parser.add_argument(
        "--clear-bow",
        action="store_true",
        help="Include --match-poses and turn the unloaded bow to clear the body during falls and handoffs",
    )
    build(**vars(parser.parse_args()))
