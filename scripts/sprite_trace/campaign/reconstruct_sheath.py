"""Keep the sword, belt mount, and scabbard aligned through a draw."""

from shutil import copyfile

import numpy as np
from carryfit import subset
from reconstruct_sheath_mesh import scabbard, sword
from repair_cast import append_track, save, tracks_for, validate
from repair_robin import _reach
from scipy.spatial.transform import Rotation

BANKS = {
    *(f"Soldier {team}0{i}" for team in "AB" for i in range(6)),
    *(f"Officer0{i}" for i in range(2, 6)),
    *(f"Officier B0{i}" for i in range(6)),
    "RobinTown",
    "MerryManA",
    "Sherif",
    "sherif",
    "Guisbourne",
    "Longchamp",
}
_TWO_HAND = {
    "WaitingUpright",
    "WaitingUprightBored",
    "WalkingUpright",
    "RunningUpright",
    "WaitingAlerted",
    "WalkingAlerted",
    "RunningAlerted",
    "WaitingSword",
    "WalkingSword",
    "WalkingBackwardsSword",
    "TransitionRaisingSword",
    "TransitionLoweringSword",
}
_DRAW = {"TransitionRaisingSword", "TransitionLoweringSword", "TransitionCharging"}


def _mesh(doc, blob, actor, name, arrays):
    # Reuse the primitive and material. Both renderers take linear RGB from
    # the rigid mesh and sample its existing animation node.
    node = actor.nodes[actor.names[name]]
    primitive = doc["meshes"][node.mesh]["primitives"][0]
    for key, array in zip(
        ("POSITION", "NORMAL", "COLOR_0", "indices"), arrays, strict=True
    ):
        index = primitive[key] if key == "indices" else primitive["attributes"][key]
        item = doc["accessors"][index]
        view = doc["bufferViews"][item["bufferView"]]
        if view.get("byteStride") or item.get("byteOffset", 0):
            raise ValueError(f"{name} requires tightly packed attributes")
        view.update(byteOffset=len(blob), byteLength=array.nbytes)
        item["count"] = len(array)
        for k, fn in [("min", np.min), ("max", np.max)]:
            if k in item or key == "POSITION":
                item[k] = np.atleast_1d(fn(array, axis=0)).tolist()
        blob.extend(array.tobytes())
        blob.extend(bytes(-len(blob) % 4))


def _unit(a):
    return a / np.linalg.norm(a)


def _draw(action, tracks, n, height):
    if ("Scabbard", "translation") not in tracks:
        return
    for i in range(n):
        if not (
            tracks["Sword", "scale"][i].all() and tracks["Scabbard", "scale"][i].all()
        ):
            continue
        axis = Rotation.from_quat(tracks["Sword", "rotation"][i]).as_matrix()[:, 1]
        mount = Rotation.from_quat(tracks["Scabbard", "rotation"][i]).as_matrix()
        belt = tracks["Scabbard", "translation"][i]
        grip = tracks["Sword", "translation"][i]
        offset = grip - belt
        distance = np.linalg.norm(offset)
        along = offset @ mount[:, 1]
        # An action may include a fully seated sword, a partially withdrawn
        # blade, and free motion. Keep the pivot on the belt in all three.
        seated = (
            axis @ mount[:, 1] < -0.93
            and np.linalg.norm(offset - along * mount[:, 1]) < 0.05 * height
            and distance < 0.115 * height
        )
        drawing = (
            action in _DRAW
            and distance < height * 0.46 * tracks["Sword", "scale"][i, 1]
            and along > 0.75 * distance
            and axis @ mount[:, 1] < -0.6
        )
        if not (seated or drawing):
            continue
        out = mount[:, 1] if seated else _unit(offset)
        normal = _unit(np.cross(mount[:, 0], out))
        across = np.cross(out, normal)
        tracks["Scabbard", "rotation"][i] = Rotation.from_matrix(
            np.column_stack((across, out, normal))
        ).as_quat()
        # The blade's broad face follows the flat opening as the case pivots.
        tracks["Sword", "rotation"][i] = Rotation.from_matrix(
            np.column_stack((-across, -out, normal))
        ).as_quat()
        depth = height * 0.066 * tracks["Sword", "scale"][i, 1]
        grip[:] = belt + out * (max(depth, distance) if drawing else depth)


# Blade tip from the outer steel line in the sixteen silhouettes. The
# running sprite repeats each sample twice over a two-stride cycle.
_RUN_TIPS = [
    (0, 67.3, 21.9),
    (0.1, 66, 22.3),
    (0.5, 65, 19.8),
    (0.8, 64, 19.4),
    (2.1, 63.8, 22.2),
    (2.1, 64.9, 22.1),
    (0.6, 65, 19.7),
    (0.7, 66.7, 21),
    (0.7, 67.5, 21.9),
    (0.7, 66, 22.4),
    (0.3, 64.8, 20),
    (1.8, 63.9, 22),
    (1.6, 62.8, 21.8),
    (2, 63.9, 22),
    (0.3, 64, 19.7),
    (0.1, 66.6, 21.1),
]


def _greatsword(actor, tracks, n, height, action):
    for i in range(n):
        if not tracks["Sword", "scale"][i].all():
            continue
        pose = actor.transforms({key: v[i] for key, v in tracks.items()})
        world = {node.name: pose[index] for index, node in enumerate(actor.nodes)}
        grip = tracks["Sword", "translation"][i]
        axis = Rotation.from_quat(tracks["Sword", "rotation"][i]).as_matrix()[:, 1]
        tip = None
        if action in ("WaitingUpright", "WalkingUpright"):
            tip = grip + _unit(np.array((0.9, 0.35, -0.28))) * height * 0.62
        elif action == "RunningUpright" and n == 2 * len(_RUN_TIPS):
            tip = np.array(_RUN_TIPS[i // 2]) * height / 57
        if tip is not None:
            aim = _unit(tip - grip)
            if axis @ aim > 0.82:
                rot = Rotation.from_quat(tracks["Sword", "rotation"][i])
                align = Rotation.from_quat(np.r_[np.cross(axis, aim), 1 + axis @ aim])
                tracks["Sword", "rotation"][i] = (align * rot).as_quat()
                tracks["Sword", "scale"][i, 1] = (
                    1.01 if action != "RunningUpright" else 0.91
                )
                axis = aim
        hands = [world[side + "Hand"][:3, 3] for side in ("Left", "Right")]
        if max(np.linalg.norm(w - grip) for w in hands) > 0.16 * height:
            continue
        # Hold the blade at its traced angle. Space the palms along the
        # leather grip, leaving room below the guard and above the pommel.
        sign = 1 if (hands[0] - hands[1]) @ axis >= 0 else -1
        for side, wrist, s in zip(("Left", "Right"), hands, (sign, -sign), strict=True):
            target = grip + axis * s * 0.048 * height * tracks["Sword", "scale"][i, 1]
            fore = world[side + "ForeArm"][:3, 3]
            palm = wrist + _unit(wrist - fore) * 0.031 * height
            delta = target - palm
            if np.linalg.norm(delta) < 0.012 * height:
                continue
            goal = palm + delta * min(1, 0.035 * height / np.linalg.norm(delta))
            _reach(side, goal, world, tracks, i)


def prepare(bank, src, dest):
    if src.resolve() == dest.resolve():
        raise ValueError("Use a separate destination")
    if bank not in BANKS:
        copyfile(src, dest)
        return
    great = bank.startswith("Soldier B")
    prefixes = tuple(_TWO_HAND) if great else ("",)
    actor, doc = subset(src, prefixes)
    blob = bytearray(actor.data)
    blade = actor.a.meshes[actor.nodes[actor.names["Sword"]].mesh].primitives[0]
    height = actor.get(blade.attributes.POSITION)[:, 1].max() / (
        0.614 if great else 0.46
    )
    _mesh(doc, blob, actor, "Sword", sword(height, great))
    if not great:
        _mesh(doc, blob, actor, "Scabbard", scabbard(height))
    raw = {c["name"]: c for c in doc["animations"]}
    for clip in actor.a.animations:
        if great and clip.name not in _TWO_HAND:
            continue
        old = tracks_for(actor, clip)
        if ("Sword", "scale") not in old:
            continue
        tracks = {key: v.copy() for key, v in old.items()}
        n = len(clip.extras["frames"])
        if great:
            _greatsword(actor, tracks, n, height, clip.name)
        else:
            _draw(clip.name, tracks, n, height)
        for (name, kind), v in tracks.items():
            if np.array_equal(old[name, kind], v):
                continue
            data = validate(v, kind, n, clip.extras["loop"])
            append_track(doc, blob, raw[clip.name], (actor.names[name], kind), data)
    save(dest, doc, blob)
