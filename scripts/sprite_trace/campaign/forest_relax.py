"""Draw Robin's staff, rest on it, look around and return it to his back.

The four sprite rows visit the same poses on different clocks. Body and
equipment transforms are shared. The release key at the end of each
transition brings the character to the first pose of the following idle.
"""

import argparse
import json
from itertools import pairwise
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

import forest_fingers
import forest_stage
import forest_transfer as transfer
from carryfit import subset
from forest_draw import pack
from forest_grasp import Arm
from forest_transfer import smooth
from guard_restore_playback import read_tracks
from halberd import prop_scale
from stock_playback import world_matrices

REST = "WaitingUprightBored"
LOOK = "WaitingUprightBoredRandom"
RETURN = "TransitionWaitingUprightBoredWaitingUpright"
DRAW = "TransitionWaitingUprightWaitingUprightBored"
CLASP = "Quiver clasp"
STEPS = 16
END = 6 * STEPS
# The last draw pose doubles as the far glance. Seven additional poses
# finish the breathing and head-turn cycles.
CENTER = END + 1
COUNT = CENTER + 7
ORDER = {
    REST: (97, 98, 99, 100, 99, 98, 97),
    LOOK: (97, 101, 102, 101, 97, 103, 96, 103, 97),
    RETURN: (80, 64, 48, 32, 16, 0),
    DRAW: (0, 16, 32, 48, 64, 80, 96, 97),
}


def controls():
    return json.loads(Path(__file__).with_suffix(".json").read_bytes())


def clasp(actor, doc, binary):
    """Release the lower stud while its strap end stays planted on the belt."""
    if any(v.get("name") == CLASP for v in doc["nodes"]):
        raise ValueError("The quiver already has a clasp")
    (prim,) = [
        p
        for p in doc["meshes"][0]["primitives"]
        if doc["materials"][p["material"]]["name"] == "Quiver and arrows"
    ]
    mount = actor.names["Quiver mount"]
    (skin,) = doc["skins"]
    slot = skin["joints"].index(mount)
    attr = prim["attributes"]
    j = actor.get(attr["JOINTS_0"]).copy()
    w = actor.get(attr["WEIGHTS_0"])
    stud = np.arange(798, 832)
    if j.shape != (900, 4) or w.shape != j.shape:
        raise ValueError("Expected the two forest quiver studs")
    base = stud[j[stud, 0] == slot]
    if len(base) != 17 or not np.all(w[base, 0] == 1) or 801 in base:
        raise ValueError("Pin the quiver studs to the restored body first")
    # No bind offset. Prior clips and the resting model keep the exact case pose.
    joint = len(doc["nodes"])
    doc["nodes"].append({"name": CLASP})
    doc["nodes"][mount].setdefault("children", []).append(joint)
    j[base, 0] = len(skin["joints"])
    skin["joints"].append(joint)
    index = skin["inverseBindMatrices"]
    inv = actor.get(index)
    forest_fingers.replace(actor, doc, binary, index, np.vstack([inv, inv[slot]]))
    forest_fingers.replace(actor, doc, binary, attr["JOINTS_0"], j)


def rows(data, count, width):
    x = np.asarray(data, dtype=float)
    if x.shape != (count, width) or not np.isfinite(x).all():
        raise ValueError(f"Expected {count} poses of width {width}")
    return x


def articulate(chain, tracks, hand, curve, pose, reach, grip, spread=1.0):
    """Drive the finger chains independently of the physical wrist rotation."""
    basis = (
        Rotation.from_quat(pose.reshape(-1, 4)).as_matrix().reshape(len(pose), 4, 3, 3)
    )
    weight = np.column_stack([1 - reach, reach - grip, grip])
    bends = weight @ rows([hand["angles"][0], curve["open"], curve["grasp"]], 3, 12)
    offset = np.r_[curve["offset"], 0.0]
    marker = (chain.palm + reach[:, None] * offset) @ chain.frame.T
    chain.write(tracks, basis, marker, grip[:, None] * hand["curl"], bends * spread)


def arms(actor, tracks, px, data, phase):
    world = world_matrices(actor, tracks)
    hands = transfer.controls()
    for side in ("Right", "Left"):
        curve = data[side]
        chain = Arm(actor, world, side, px)
        pose = rows(curve["arm"], COUNT, 16)
        spread = 1.0
        if side == "Right":
            reach = smooth(phase, 0.23, 0.62) * (1 - smooth(phase, 4.48, 4.88))
            grip = smooth(phase, 0.87, 1.04) * (1 - smooth(phase, 4.04, 4.19))
        else:
            reach = smooth(phase, 3.21, 3.54)
            grip = smooth(phase, 3.87, 4)
        if side == "Right":
            # Relax the fingertips as the heel of the hand settles on the hip.
            spread = np.repeat(
                [0.84, 1.3, 0.84, 0.84, 1.3, 0.84, 1.0, 1.0], [1] * 6 + [3, 3]
            )
            spread = 1 - 0.52 * smooth(phase, 5, 6)[:, None] * spread
        articulate(chain, tracks, hands[side], curve, pose, reach, grip, spread)


def equipment(idle, px, data, count, take):
    """Hold the equipment on the last calibrated key during extra body poses."""
    tracks = {
        k: np.repeat(v[:1], len(take), axis=0).astype(float) for k, v in idle.items()
    }
    for name, q in data["body"].items():
        if len(q) == count:
            rotation = rows(q, count, 4)[take]
        else:
            rotation = rows(q, len(take), 4)
        tracks[name, "rotation"] = rotation
    tracks["Hips", "translation"] = rows(data["hips"], count, 3)[take]
    tracks["SpriteOrigin", "translation"] = rows(data["origin"], count, 3)[take] / px
    staff = rows(data["staff"], count, 7)[take]
    tracks["Staff", "translation"] = staff[:, :3] / px
    tracks["Staff", "rotation"] = staff[:, 3:]
    case = rows(data["quiver"], count, 10)[take]
    tracks["Quiver mount", "translation"] = case[:, :3]
    tracks["Quiver mount", "rotation"] = case[:, 3:7]
    bow = rows(data["bow"], count, 10)[take]
    transfer.rig_bow(
        tracks,
        px,
        bow[:, :3],
        Rotation.from_quat(bow[:, 3:7]),
        tracks["Bow", "scale"],
        bow[:, 7:],
    )
    for name in ("Top string", "Bottom string"):
        tracks[name, "scale"][:, [0, 2]] *= 0.45
    return tracks, case[:, 7:]


def master(actor, clips, px, data):
    if not 34.44 < px < 34.47 or "Arrow nock" not in actor.names:
        raise ValueError("Use the articulated forest model after the bow pass")
    _, idle, _ = read_tracks(actor, clips[transfer.IDLE])
    take = np.minimum(np.arange(COUNT), END)
    tracks, latch = equipment(idle, px, data, END + 1, take)
    arms(actor, tracks, px, data, take / STEPS)
    for k, v in idle.items():
        first = tracks[k][0]
        if k[1] == "rotation" and first @ v[0] < 0:
            first = -first
        if not np.allclose(v[0], first, atol=2e-5, rtol=0):
            raise ValueError(f"Staff draw breaks the standing pose at {k}")
    tracks[CLASP, "translation"] = latch
    return tracks


def motion(actor, tracks, count=CENTER):
    """Measure hand and tip travel to pace the rapid pickup between native keys."""
    plain = {k: x[:count] for k, x in tracks.items() if k[0] != CLASP}
    w = world_matrices(actor, plain)
    joints = [actor.names[s + n] for s in ("Right", "Left") for n in ("Hand", "Grasp")]
    p = w[:, joints][:, :, :3, 3]
    pole = w[:, actor.names["Staff"]]
    ends = pole[:, None, :3, 3] + pole[:, None, :3, 1] * np.array([[-1.06], [1.06]])
    delta = np.diff(np.concatenate([p, 0.45 * ends], axis=1), axis=0)
    return np.sqrt(np.sum(delta**2, axis=(1, 2)))


def clock(name, native, distance):
    order = ORDER[name]
    if len(native) != len(order) or not np.all(np.diff(native) > 0):
        raise ValueError(f"{name} has unexpected timing")
    pairs = []
    for i, (start, stop) in enumerate(pairwise(order)):
        span = native[i + 1] - native[i]
        if max(start, stop) <= END:
            # Traverse the same physical path in both directions. Each interval
            # keeps the duration allocated by its own action's wait table.
            sign = 1 if stop > start else -1
            ix = np.arange(start, stop, sign)
            path = distance[np.minimum(ix, ix + sign)]
            if len(ix) != STEPS or np.sum(path) <= 0:
                raise ValueError("Invalid staff motion interval")
            dt = 0.32 / STEPS + 0.68 * path / path.sum()
            u = np.r_[0, np.cumsum(dt[:-1])]
            pairs.extend(
                zip(native[i] + u * span, ix, ix, np.zeros(STEPS), strict=True)
            )
        else:
            # Long head-turn waits hold the gaze, then ease into the next
            # direction. Breathing uses the entire interval.
            hold = max(0.0, span - 0.14) if name == LOOK else 0.0
            if hold > 0:
                pairs.append((native[i], start, start, 0.0))
            for u in np.arange(8) / 8:
                pairs.append(
                    (
                        native[i] + hold + u * (span - hold),
                        start,
                        stop,
                        smooth(u, 0.0, 1.0),
                    )
                )
    pairs.append((native[-1], order[-1], order[-1], 0.0))
    time, lo, hi, amount = map(np.asarray, zip(*pairs, strict=True))
    return time.astype("<f4"), lo, hi, amount[:, None]


def sample(tracks, lo, hi, u):
    result = {}
    for k, v in tracks.items():
        a, b = v[lo], v[hi]
        if k[1] == "rotation":
            b = b * np.where((a * b).sum(1, keepdims=True) < 0, -1.0, 1.0)
        value = (1 - u) * a + u * b
        if k[1] == "rotation":
            value /= np.linalg.norm(value, axis=1, keepdims=True)
        result[k] = value
    return result


def build(src, bank, dst):
    if any(
        dst.resolve() == p.resolve() or (dst.exists() and dst.samefile(p))
        for p in (src, bank)
    ):
        raise ValueError("Keep the preview and full motion bank intact")
    actions = forest_stage.actions(bank, ORDER)
    actor, doc = subset(src, ())
    clips = {c["name"]: c for c in doc["animations"]}
    tracks = master(actor, clips, prop_scale(actor, "RobinHood"), controls())
    distance = motion(actor, tracks)
    binary = bytearray(actor.data)
    clasp(actor, doc, binary)
    for name in ORDER:
        times, lo, hi, u = clock(name, actions[name][1], distance)
        forest_stage.append(
            doc, binary, name, actions[name], times, sample(tracks, lo, hi, u)
        )
    pack(doc, binary, dst)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("bank", type=Path)
    parser.add_argument("dst", type=Path)
    build(**vars(parser.parse_args()))
