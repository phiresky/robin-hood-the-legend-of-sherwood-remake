"""Add the loose arrow pulled from a wound and released during extraction."""

import numpy as np
from scipy.spatial.transform import Rotation

from armfit import align, unit
from arsenal import ash, blade, box, ivory, stick, trimesh
from batches import height
from carryfit import subset
from repair_cast import save

PROP = "ExtractionArrow"


def select(bank, actions):
    clips = {a for a in actions if a.startswith("ExtractingArrow")}
    if bank == "MerryManStaff":
        clips.discard("ExtractingArrowBow")
    if bank.startswith("Knight"):
        clips.clear()
    return clips, repair, ()


def prepare(bank, src, dest):
    """Append a rigid, initially invisible arrow with its origin at the tip."""
    if src.resolve() == dest.resolve():
        raise ValueError("Use a separate output directory")
    actor, doc = subset(src, ())
    data = bytearray(actor.data)
    if (
        PROP in actor.names
        or not select(bank, {a["name"] for a in doc["animations"]})[0]
    ):
        save(dest, doc, data)
        return
    parts = [
        stick(-0.54, -0.035, 0.008, ash),
        blade(-0.044, 0.044, 0.017),
        box(0.026, 0.073, 0.006, ivory, -0.494),
        box(0.006, 0.073, 0.026, ivory, -0.494),
    ]
    mesh = trimesh.util.concatenate([o for o, _ in parts])
    rgb = np.vstack([np.tile(c, (len(o.vertices), 1)) for o, c in parts])

    def attribute(array, indices=False):
        a = np.asarray(array, dtype="<u2" if indices else "<f4")
        entry = {
            "bufferView": len(doc["bufferViews"]),
            "componentType": 5123 if indices else 5126,
            "count": len(a),
            "type": "SCALAR" if indices else "VEC3",
            "min": np.atleast_1d(a.min(axis=0)).tolist(),
            "max": np.atleast_1d(a.max(axis=0)).tolist(),
        }
        doc["bufferViews"].append(
            {
                "buffer": 0,
                "byteOffset": len(data),
                "byteLength": a.nbytes,
                "target": 34963 if indices else 34962,
            }
        )
        data.extend(a.tobytes())
        data.extend(bytes(-len(data) % 4))
        doc["accessors"].append(entry)
        return len(doc["accessors"]) - 1

    attrs = {
        "POSITION": attribute(mesh.vertices),
        "NORMAL": attribute(mesh.vertex_normals),
        "COLOR_0": attribute(rgb),
    }
    primitive = {
        "attributes": attrs,
        "indices": attribute(mesh.faces.ravel(), True),
        "material": len(doc["materials"]),
    }
    doc["materials"].append(
        {
            "name": PROP,
            "doubleSided": True,
            "pbrMetallicRoughness": {"metallicFactor": 0.1, "roughnessFactor": 0.66},
        }
    )
    doc["scenes"][doc.get("scene", 0)]["nodes"].append(len(doc["nodes"]))
    doc["nodes"].append({"name": PROP, "mesh": len(doc["meshes"]), "scale": [0, 0, 0]})
    doc["meshes"].append({"name": PROP, "primitives": [primitive]})
    save(dest, doc, data)


# Nock landmarks in sprite units. The first five poses recoil, repeat and
# recover. The shaft then turns with the hand before dropping downwards.
_BASE = [
    (13, 48, 5),
    (17, 43, -5),
    (17, 43, -6),
    (17, 43, -5),
    (13, 48, 5),
    (12, 37, 15),
    (1, 30, 21),
    (-12, 42, 18),
    (-12, 18, 16),
]
_GUARD = [
    (-19, 37, 1),
    (-21, 36, -1),
    (-22, 35, -4),
    (-22, 34, 5),
    (-19, 32, 16),
    (15, 36, 21),
    (8, 13, 20),
]
_SHIELD = [(-1, 38, 16), (-12, 38, 12), (-10, 33, 18), (-18, 15, 19)]


def path_for(bank, action, n):
    if action.endswith("Sword"):
        if bank.startswith("Guard "):
            return np.array(_GUARD, float)
        if bank.startswith("Soldier A"):
            return np.array(_SHIELD, float)
    path = np.array(_BASE, float)
    if action.endswith("Crouched"):
        path[:, 1] -= 15
        if n == 11:
            path = np.vstack(([10, 21, 17], path))
    else:
        path[:, 1] += height(bank) - 58
    if bank.startswith(("Guard A", "Crossbowman", "Soldier A")) or bank in (
        "Scatlock",
        "Allan",
        "Guisbourne",
        "sherif",
        "Sherif",
        "Longchamp",
        "Trainer",
        "MerryManB",
        "MerryManA",
    ):
        path[:, 0] *= -1
    if action.endswith("Bow") and bank in (
        "RobinHood",
        "RobinTown",
        "LadyMarian",
        "MerryManA",
    ):
        path = np.array(
            [
                (1, 46, 13),
                (12, 44, 7),
                (13, 44, 7),
                (12, 44, 7),
                (1, 46, 13),
                (-11, 42, 15),
                (-19, 29, 9),
                (-18, 40, -6),
                (-20, 17, -6),
            ],
            float,
        )
    if action.endswith("Sword") and bank in (
        "Stuteley",
        "MerryManA",
        "Trainer",
        "Sherif",
        "sherif",
    ):
        path = np.array(
            [
                (-1, 35, 16),
                (-12, 35, 12),
                (-13, 36, 9),
                (-12, 35, 12),
                (-1, 35, 16),
                (-13, 32, 14),
                (7, 29, 20),
                (19, 36, 14),
                (18, 13, 12),
            ],
            float,
        )
    if action.endswith("Sword") and bank in ("Guisbourne", "Longchamp"):
        path = np.array(
            [
                (12, 47, 11),
                (3, 39, 20),
                (-6, 36, 21),
                (3, 39, 20),
                (-16, 18, 22),
                (-10, 4, 18),
            ],
            float,
        )
    return path[:n]


def trace(bank, clip, path):
    from scipy.ndimage import maximum_filter, uniform_filter

    from fidelity import load
    from repair_guards import VIEWER, P, embedded_frames

    idx = clip.extras["actionId"]
    frames = embedded_frames(VIEWER, bank, idx)
    # Find the pale fletching in all views, penalising thick surfaces such
    # as a light sleeve, the face, and glints on a helmet.
    offsets = np.indices((17, 17, 17)).reshape(3, -1).T - 8
    for i, guess in enumerate(path):
        maps = np.zeros((16, 160, 160), dtype="f")
        for d, row in enumerate(frames):
            x, y, _ = row[i]
            rgba, mask = load((VIEWER, bank, idx, d, i, x, y))
            r, g, b = rgba[:, :, :3].astype("f").transpose(2, 0, 1)
            thin = 1 - uniform_filter(mask.astype("f"), 7, mode="constant")
            value = (r + g + b) / 765
            score = (
                thin**3
                * mask
                * np.clip((value - 0.27) * 2.5, 0, 1)
                * np.clip(1.6 - abs(b - r) / 58, 0, 1)
            )
            h, w = mask.shape
            maps[d, int(y + 97) : int(y + 97) + h, int(x + 80) : int(x + 80) + w] = (
                score
            )
        xy = ((guess + offsets) @ P.reshape(32, 3).T).reshape(-1, 16, 2)
        u, v = np.floor(xy + [80, 97]).astype(int).transpose(2, 0, 1)
        m = maps[np.arange(16), v, u]
        ms = maximum_filter(maps, size=(1, 3, 3))[np.arange(16), v, u]
        weights = (m + 0.8 * ms).sum(1) - 0.023 * np.sum(offsets**2, 1)
        if weights.max() > 1.5:
            path[i] += offsets[weights.argmax()]
    return path


def repair(bank, clip, actor, tracks, original):
    n = len(clip.extras["frames"])
    path = trace(bank, clip, path_for(bank, clip.name, n))
    bind = actor.transforms()
    px = height(bank) / np.ptp(actor.skin(bind)[:, 1])
    positions = np.zeros((n + 1, 3), dtype="f")
    quats = np.tile(np.array([0, 0, 0, 1], dtype="f"), (n + 1, 1))
    scales = np.zeros((n + 1, 3), dtype="f")
    for k, nock in enumerate(path):
        world = actor.transforms({key: t[k] for key, t in tracks.items()})

        def point(name, world=world):
            return world[actor.names[name], :3, 3] * px

        if k < len(path) - 3:
            chest = point("Spine02") + [0, 6, 2]
            # Bury the iron point in the nearer shoulder.
            tip = chest + [np.clip(nock[0] * 0.30, -5, 5), 0, 1]
        elif k == len(path) - 1:
            # Release. The shaft tips over as it falls away.
            tip = nock + [-np.sign(nock[0]) * 13, -7, -7]
        else:
            hands = []
            for side in ("Left", "Right"):
                hand = point(side + "Hand")
                hands.append(hand + 1.6 * unit(hand - point(side + "ForeArm")))
            # During the guard's pull the arrow crosses the pole hand.
            # The left hand keeps hold while the right supports the pole.
            if bank.startswith("Guard ") and clip.name == "ExtractingArrowSword":
                hand = hands[0]
            else:
                hand = min(hands, key=lambda h: np.linalg.norm(h - nock))
            tip = hand + 4 * unit(hand - nock)
        # A fixed-length shaft passes through the exposed fletching and
        # the hand. Once the hand releases it, keep the nock on its fall arc.
        direction = unit(tip - nock)
        length = 17.5
        if k in (len(path) - 3, len(path) - 2):
            distance = np.linalg.norm(hand - nock)
            nock = hand - np.clip(distance, 2, length - 2) * direction
        positions[k] = (nock + length * direction) / px
        if direction[1] < -0.999999:
            quats[k] = [1, 0, 0, 0]
        else:
            quats[k] = Rotation.from_matrix(align([0, 1, 0], direction)).as_quat()
        scales[k] = [1.4, length / (px * 0.54), 1.4]
    # Do not interpolate a shrinking prop back through the actor's feet.
    positions[len(path) :] = positions[len(path) - 1]
    quats[len(path) :] = quats[len(path) - 1]
    tracks[PROP, "translation"] = positions
    tracks[PROP, "rotation"] = quats
    tracks[PROP, "scale"] = scales
