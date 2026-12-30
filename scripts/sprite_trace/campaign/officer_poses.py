"""Refit all nine officer banks at their game keys and interpolate weapon contact.

Run in the cast workspace with leg-restored native GLBs as the source directory.
The separately supplied intact Officer02 mesh provides missing cape triangles.
The sprite offsets and images in CastViewer/assets identify matching action keys.
"""

import argparse
from collections import defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from scipy.spatial.transform import Rotation

from armfit import arm_pose
from batches import height, reference_height
from carryfit import subset
from cast_export import export
from fidelity import embedded_frames
from guard_restore_ik import exp, log, norm, transpose, turn, unit
from leg_posture import leg_tracks, relocate
from officer_cloak import dress, pattern
from officer_gear import apply_mount, rotation, sampler_body, sling
from officer_grip import fit, free_arm, guide_arrow, pull
from officer_hands import rig
from officer_playback import play
from officer_surface import BANKS
from repair_cast import append_track, save, validate
from stock_playback import world_matrices


def matches(bank, d):
    """Identify identical poses across actions by comparing all sixteen anchored views."""
    groups = defaultdict(list)
    for c in d["animations"]:
        frames = embedded_frames(
            Path("CastViewer/assets"), bank, c["extras"]["actionId"]
        )
        if len(frames) != 16:
            raise ValueError("The sixteen officer views are required")
        for i, entries in enumerate(zip(*frames, strict=True)):
            key = tuple(tuple(row) for row in entries)
            groups[key].append((c["name"], i))
    return [t for t in groups.values() if len(t) > 1]


# Hilt and tip triangulated from all available angles, in native pixels.
FALL = np.array(
    [
        [-10.538, 28.186, 3.409, 10.831, 32.289, 21.438],
        [-7.733, 40.284, 13.47, 6.298, 64.147, 5.874],
        [-6.357, 51.436, 1.855, -10.209, 54.601, -26.691],
        [-4.312, 45.2, -1.456, 1.308, 47.621, -29.641],
        [-3.234, 29.344, -3.249, 13.675, 35.853, -25.669],
        [-0.023, 17.072, -9.789, 15.212, 12.439, -34.578],
        [0.893, 12.867, -10.786, 11.336, 10.811, -36.935],
    ]
)


def recover(tr, c, px):
    """Sword across the body and over the face as the officer falls backward."""
    if c["name"] != "FallingBackSword":
        return
    p = FALL[:, :3]
    vector = FALL[:, 3:] - p
    length = np.linalg.norm(vector, axis=1)
    if len(c["extras"]["frames"]) != len(p):
        raise ValueError("Unexpected fall key count")
    axis = vector / length[:, None]
    S = tr["Sword", "scale"].copy()
    S[:-1, :] = 1.0
    S[:-1, 1] = length / 27.6
    q = Rotation.from_quat(tr["Sword", "rotation"][0])
    R = [q.as_matrix()]
    for d in axis:
        R.append(
            Rotation.from_rotvec(turn(R[-1][None, :, 1], d[None])[0]).as_matrix()
            @ R[-1]
        )
    tr["Sword", "translation"][:-1] = p / px
    tr["Sword", "rotation"][:-1] = Rotation.from_matrix(np.array(R[1:])).as_quat()
    tr["Sword", "scale"] = S


def transfers(a, b, clips0, templates):
    """Retarget matching standing arm gestures while retaining each body and root."""
    A = a.transforms()
    B = b.transforms()
    keys = {
        "WaitingUprightBored",
        "WaitingUprightBoredRandom",
        "TransitionWaitingUprightBoredWaitingUpright",
        "TransitionWaitingUprightWaitingUprightBored",
        "WaitingAlerted",
        "TransitionWaitingAlertedWaitingUprightOfficer",
        "TransitionWaitingUprightWaitingAlerted",
        "TransitionWaitingAlertedWaitingUpright",
        "LookingLeftAlerted",
        "LookingRightAlerted",
    }

    def chain(rig, side):
        return [rig.names[side + x] for x in ("Shoulder", "Arm", "ForeArm", "Hand")]

    for key in sorted(keys):
        tr = clips0[key]
        source = templates[key]
        w = world_matrices(a, tr)
        if len(source) != len(w):
            raise ValueError("Retarget frame count mismatch")
        rA = rotation(w[:, a.names["Spine"]])
        rB = rotation(source[:, b.names["Spine"]])
        torso = (
            rA
            @ rotation(A[a.names["Spine"]]).T
            @ rotation(B[b.names["Spine"]])
            @ transpose(rB)
        )
        for side in ["Left", "Right"]:
            ids = chain(a, side)
            orig = chain(b, side)
            parent = rA
            for i, (id0, id1) in enumerate(zip(ids, orig)):
                g = torso @ rotation(source[:, id1]) @ rotation(B[id1]).T
                if i < 3:
                    va = A[ids[i + 1], :3, 3] - A[id0, :3, 3]
                    vb = B[orig[i + 1], :3, 3] - B[id1, :3, 3]
                    corr = Rotation.from_rotvec(
                        turn(unit(va[None]), unit(vb[None]))[0]
                    ).as_matrix()
                    g = g @ corr
                g = g @ rotation(A[id0])
                tr[a.nodes[id0].name, "rotation"] = Rotation.from_matrix(
                    transpose(parent) @ g
                ).as_quat()
                parent = g


def aliases(n, d):
    """Prefer the sustained pose over a matching key in an adjacent transition."""
    priority = [
        "WaitingSword",
        "WaitingAlerted",
        "WaitingUpright",
        "WaitingUprightBored",
        "FallingBackSword",
        "TransitionRaisingSword",
        "StandingUpSword",
        "DyingSword",
    ]

    def rank(row):
        key, _k = row
        return priority.index(key) if key in priority else len(priority)

    for group in matches(n, d):
        src = min(group, key=rank)
        targets = [pair for pair in group if pair != src]
        yield src, targets


def mirror(tracks, links):
    """Copy shared poses and create missing finger or equipment channels on demand."""
    for (name, k), dest in links:
        src = tracks[name]
        for target, j in dest:
            tr = tracks[target]
            for (bone, path), val in src.items():
                key = (bone, path)
                if key not in tr:
                    if bone not in ["Sword", "Scabbard"] and "Curl" not in bone:
                        continue
                    ident = (
                        np.array([0.0, 0.0, 0.0, 1.0])
                        if path == "rotation"
                        else np.zeros(3)
                    )
                    count = len(next(iter(tr.values())))
                    tr[key] = np.tile(ident, (count, 1))
                tr[key][j] = val[k]


def prepared(a, d, bank, px, template):
    tracks = {}
    for c in d["animations"]:
        tr = {k: v.copy() for k, v in leg_tracks(a, c).items()}
        recover(tr, c, px)
        tracks[c["name"]] = tr
    links = list(aliases(bank, d))
    if bank.startswith("Officer"):
        transfers(a, template[0], tracks, template[1])
    posture(a, tracks, bank, px)
    mirror(tracks, links)
    sample = sampler_body(a, px)
    for c in d["animations"]:
        tr = tracks[c["name"]]
        end = 0 if c["extras"]["loop"] else -2
        for val in tr.values():
            val[-1] = val[end]
        apply_mount(a, px, c, tr, world_matrices(a, tr), sample)
    return tracks, links


def gesture_rows():
    # Key, pelvis yaw, chest and gaze YXZ, free palm and elbow pole (native pixels).
    return {
        "StrikingLeftSword": [
            (1, 34, (90, 31, 9), (20, 13, 0), (11, 34, -8), (1, -0.4, -1)),
            (2, 49, (118, 23, 9), (43, 7, 0), (10, 32, -10), (0.1, -0.5, -1)),
            (3, 60, (132, 17, 5), (54, 6, 0), (10, 34, -13), (0.15, -0.5, -1)),
            (5, 40, (100, 36, 23), (26, 16, 6), (10, 35, -6), (0.2, -0.4, -1)),
        ],
        "StrikingRightSword": [
            (7, 34, (95, 28, 21), (20, 13, 0), (19, 41, 0), (0.1, 0.2, -1)),
        ],
        "StrikingRoundRightSword": [
            (6, 43, (111, 26, 17), (39, 10, 0), (17, 49, -6), (0.2, 0.8, -1)),
            (7, 54, (125, 17, 11), (51, 3, 0), (12, 54, -7), (0.1, 0.8, -1)),
            (8, 49, (123, 23, 10), (50, 4, 0), (15, 52, -6), (0.1, 0.8, -1)),
        ],
        "ExecutingSword": [
            (1, 16, (35, 30, 7), (3, 12, -10), (13, 32, -4), (1, -0.4, -1)),
            (2, 9, (21, 29, 8), (-4, 14, -4), (13, 32, -2), (1, -0.4, -1)),
            (3, 1, (-6, 22, 6), (-1, 15, -5), (11, 34, 6), (1, -0.4, -1)),
            (4, -18, (-50, 16, 13), (-4, 10, 1), (3, 40, 9), (1, -0.7, 0.1)),
            (5, -26, (-63, 9, 10), (-1, 6, 4), (1, 41, 11), (1, -0.7, 0.1)),
            (6, -20, (-48, 3, 13), (2, 8, 2), (4, 42, 12), (1, -0.7, 0.1)),
            (7, 5, (14, 26, 6), (3, 19, -9), (13, 35, 3), (1, -0.5, -1)),
            (8, 24, (86, 49, 26), (18, 34, 0), (20, 44, -6), (0.3, 0.5, -1)),
            (10, 38, (108, 48, 22), (32, 34, 0), (21, 43, -5), (0.3, 0.5, -1)),
            (11, 30, (99, 44, 21), (28, 29, 0), (19, 42, -5), (0.2, 0.5, -1)),
            (12, 25, (78, 33, 19), (10, 25, -5), (17, 39, -4), (0.1, 0.3, -1)),
        ],
        "ExtractingArrowSword": [
            (0, 10, (30, 8, 0), (8, 9, 0), (13, 37, 5), (1, -0.5, -1)),
            (1, 21, (61, 25, 11), (43, 11, 0), (12, 35, -3), (0.6, -0.6, -1)),
            (2, 21, (63, 20, 11), (43, 15, 0), (11, 37, -3), (0.6, -0.6, -1)),
            (4, 21, (65, 29, 17), (40, 15, 0), (11, 44, 6), (0.6, -0.6, -1)),
        ],
        "ExtractingArrowUpright": [
            (1, 18, (57, 17, 7), (43, 9, 0), (11, 34, -3), (0.6, -0.6, -1)),
            (2, 18, (65, 18, 8), (43, 13, 0), (11, 35, -3), (0.6, -0.6, -1)),
        ],
        "StandingUpSword": [
            (5, 14, (56, 49, 8), (20, 42, 0), (14, 27, -4), (1, -0.6, -1)),
        ],
    }


def bounded_turn(a, b, weight=1.0, angle=None):
    raw = log(transpose(a) @ b)
    if angle is not None:
        raw *= np.minimum(1.0, np.deg2rad(angle) / np.maximum(norm(raw), 1.0e-6))
    return a @ exp(raw * weight)


def adjust_sword(tr, k, px, origin=None, tip=None, offset=None):
    p = tr["Sword", "translation"][k] * px
    q = Rotation.from_quat(tr["Sword", "rotation"][k]).as_matrix()
    r = p + q[:, 1] * tr["Sword", "scale"][k, 1] * 27.6
    if offset is not None:
        p += offset
        r += offset
    if origin is not None:
        p = np.asarray(origin)
    if tip is not None:
        r = np.asarray(tip)
    v = r - p
    change = turn(q[None, :, 1], unit(v[None]))[0]
    tr["Sword", "translation"][k] = p / px
    tr["Sword", "rotation"][k] = Rotation.from_matrix(
        exp(change[None])[0] @ q
    ).as_quat()
    tr["Sword", "scale"][k, 1] = np.linalg.norm(v) / 27.6


def posture(a, tracks, n, px):
    caped = n.startswith("Officer")
    wait = tracks["WaitingSword"]
    bind = a.transforms()

    def node(name):
        return a.names[name]

    def reference(name):
        return rotation(bind[node(name)])

    def quat(t):
        return Rotation.from_matrix(t).as_quat()

    def euler(v):
        return Rotation.from_euler("YXZ", v, degrees=True).as_matrix()

    for name, presets in gesture_rows().items():
        tr = tracks[name]
        keys = np.array([row[0] for row in presets])
        if name == "ExecutingSword":
            for key, prior in wait.items():
                bone, kind = key
                if (
                    (
                        bone == "Hips"
                        or "Leg" in bone
                        or "Foot" in bone
                        or "ToeBase" in bone
                    )
                    and key in tr
                    and "Cape" not in bone
                ):
                    tr[key][1:8] = prior[0]
        for side in ["Left", "Right"]:
            for suffix in ["Shoulder", "Arm", "ForeArm", "Hand"]:
                key = (side + suffix, "rotation")
                tr[key][keys] = (
                    tracks["WaitingUpright"]
                    if name == "ExtractingArrowUpright"
                    else wait
                )[key][0]
        original = world_matrices(a, tr)[keys]
        H = node("Hips")
        hip = rotation(original[:, H]) @ reference("Hips").T
        Hp = Rotation.from_matrix(hip).as_euler("YXZ", degrees=True)
        Hp[:, 0] = [row[1] for row in presets]
        pelvis = euler(Hp)
        chest = bounded_turn(pelvis, euler([row[2] for row in presets]), angle=86.0)
        look = bounded_turn(chest, euler([row[3] for row in presets]), angle=73.0)
        parent = rotation(original[:, H]) @ transpose(
            Rotation.from_quat(tr["Hips", "rotation"][keys]).as_matrix()
        )
        path = [
            ("Hips", pelvis),
            ("Spine02", bounded_turn(pelvis, chest, 0.34)),
            ("Spine01", bounded_turn(pelvis, chest, 0.72)),
            ("Spine", chest),
            ("neck", bounded_turn(chest, look, 0.53)),
            ("Head", look),
        ]
        for bone, m in path:
            Q = m @ reference(bone)
            tr[bone, "rotation"][keys] = quat(transpose(parent) @ Q)
            parent = Q
        updated = world_matrices(a, tr)[keys]
        for side in ["Left", "Right"]:
            thigh, knee, foot = [node(side + s) for s in ["UpLeg", "Leg", "Foot"]]
            first = updated[:, thigh, :3, 3] * px
            delta = first - original[:, thigh, :3, 3] * px
            lower = original[:, foot, :3, 3] * px
            pole = original[:, knee, :3, 3] * px + delta
            r0 = rotation(original[:, thigh]) @ rotation(bind[thigh]).T
            r1 = rotation(original[:, knee]) @ rotation(bind[knee]).T
            up, down, _, _ = relocate(first, pole, lower + delta, r0, r1, lower)
            chain = [
                rotation(updated[:, H]),
                up @ rotation(bind[thigh]),
                down @ rotation(bind[knee]),
                rotation(original[:, foot]),
            ]
            for i, j in enumerate([thigh, knee, foot]):
                tr[a.nodes[j].name, "rotation"][keys] = quat(
                    transpose(chain[i]) @ chain[i + 1]
                )
        for pose, (key, _, _, _, target, pole) in zip(updated, presets, strict=True):
            if name == "ExtractingArrowUpright":
                r = arm_pose(
                    a,
                    pose,
                    bind,
                    1.85,
                    "Right",
                    np.array([3.0, 32.0, 10.0]) / px,
                    np.array([-0.7, -0.5, 0.4]),
                )
                for (id1, kind), val in r.items():
                    tr[a.nodes[id1].name, kind][key] = quat(val)
            settings = arm_pose(
                a, pose, bind, 1.85, "Left", np.array(target) / px, np.array(pole)
            )
            for (id0, kind), val in settings.items():
                tr[a.nodes[id0].name, kind][key] = quat(val)
    # Stage the reach in front of the belt before the palm closes.
    tr = tracks["TransitionRaisingSword"]
    row = world_matrices(a, tr)[1]
    command = arm_pose(
        a,
        row,
        bind,
        1.85,
        "Right",
        np.array([2.0, 34.0, 11.0]) / px,
        np.array([-0.8, -0.4, -0.17]),
    )
    for (i, key), val in command.items():
        tr[a.nodes[i].name, key][1] = quat(val)
    for k, off in [
        (0, [0.0, 0.0, 2.3]),
        (2, [0.0, 1.4, 0.0]),
        (3, [0.0, 2.75, 0.0]),
        (5, [0.0, 1.9, 0.0]),
        (6, [0.0, 3.7 if caped else 2.2, 0.0]),
    ]:
        adjust_sword(tracks["FallingBackSword"], k, px, offset=off)
    adjust_sword(
        tracks["ExtractingArrowSword"], 0, px, [-10.1, 27.8, 7.1], [-12.6, 34.5, 35.9]
    )
    adjust_sword(
        tracks["StandingUpSword"], 5, px, [9.0, 32.0, 20.5], [21.0, 58.5, 16.0]
    )
    if caped:
        adjust_sword(tracks["DyingSword"], 0, px, offset=[0.0, 0.0, 3.2])


def store(a, d, data, results, out):
    mapping = {node["name"]: i for i, node in enumerate(d["nodes"])}
    for c in d["animations"]:
        n = len(c["extras"]["frames"])
        for (node, path), val in results.get(c["name"], {}).items():
            checked = validate(val, path, n, c["extras"]["loop"])
            append_track(d, data, c, (mapping[node], path), checked)
    save(out, d, data)


def template_of(path):
    b, d = subset(path, ())
    return b, {c["name"]: world_matrices(b, leg_tracks(b, c)) for c in d["animations"]}


def native(src, out, template):
    """Solve the hands, props and gross pose at native times before cloth fitting."""
    n = src.stem
    a, d = subset(src, ())
    px = height(n) / reference_height(a.a.asset.extras, np.ptp(a.v[:, 1]))
    data = bytearray(a.data)
    hands = rig(a, d, data, n, px)
    sling(a, d, data, px)
    tracks, links = prepared(a, d, n, px, template)
    changes = fit(a, d, px, hands, tracks)
    for name, row in changes.items():
        tracks[name].update(row)
    guide_arrow(tracks, px)
    pull(a, d, tracks["ExtractingArrowUpright"], px, hands["Right"])
    free_arm(a, d, px, hands["Left"], tracks)
    mirror(tracks, links)
    edited = {}
    for c in d["animations"]:
        prior = leg_tracks(a, c)
        row = tracks[c["name"]]
        delta = {
            k: v
            for k, v in row.items()
            if k not in prior or not np.array_equal(prior[k], v)
        }
        edited[c["name"]] = delta
    store(a, d, data, edited, out)
    return px


def build(src, out, intact, only=None):
    if src.resolve() == out.resolve():
        raise ValueError("Keep the clean officer sources intact")
    banks = only or sorted(BANKS)
    if any(n not in BANKS for n in banks):
        raise ValueError("Unknown officer bank")
    caped = any(n.startswith("Officer") for n in banks)
    template = template_of(src / "Officier B00.glb") if caped else None
    reference = None
    out.mkdir(exist_ok=True, parents=True)
    for n in banks:
        print(n, flush=True)
        dst = out / (n + ".glb")
        if dst.resolve() == intact.resolve():
            raise ValueError("Keep the intact cape source separate")
        with TemporaryDirectory(dir=out) as folder:
            motion = Path(folder) / "motion" / dst.name
            px = native(src / dst.name, motion, template)
            if n.startswith("Officer"):
                if reference is None:
                    reference = pattern(intact, px)
                dressed = Path(folder) / "cloak" / dst.name
                dress(motion, dressed, px, reference)
                motion = dressed
            smooth = Path(folder) / "smooth" / dst.name
            added = play(motion, px, smooth)
            export(smooth, dst)
            print(f"{n} added {added} interpolation samples", flush=True)


if __name__ == "__main__":
    import torch

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--intact", type=Path, default=Path("../Officer02.glb"))
    parser.add_argument("--only", nargs="+", choices=sorted(BANKS))
    torch.set_num_threads(1)
    build(**vars(parser.parse_args()))
