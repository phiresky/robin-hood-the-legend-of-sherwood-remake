"""Balance the Soldier A armor, cloth and shield for distant sprites."""

import argparse
from pathlib import Path

import numpy as np
from scripts.third_person.actors import material_index, variant_names

from carryfit import subset
from forest_palette import append, samples
from merge_poses import write_glb

# Bind heights in native pixels. The three light variants share the same
# boots, plates, belt and lining. Blend through the joins in the cloth.
RAMP = (
    (0, 1.14, 1.10, 1.04),
    (4, 1.45, 1.38, 1.20),
    (8, 1.75, 1.70, 1.37),
    (14, 1.69, 1.62, 1.25),
    (17, 1.46, 1.42, 1.21),
    (19, 1.61, 1.52, 1.20),
    (22, 1.75, 1.68, 1.14),
    (23, 1.75, 1.67, 1.33),
    (24.5, 1.36, 1.32, 1.30),
    (26, 1.20, 1.22, 1.32),
    (27.5, 1.00, 1.02, 1.04),
    (29, 0.72, 0.74, 0.76),
    (30, 0.64, 0.65, 0.66),
    (32, 0.95, 0.96, 0.96),
    (34, 1, 1, 1),
    (35, 1.23, 1.23, 1.24),
    (38, 1.24, 1.26, 1.29),
    (40.5, 1.09, 1.19, 1.26),
    (43, 1, 1.09, 1.12),
    (45, 1, 1.03, 1.06),
    (47, 0.95, 0.95, 0.95),
    (49, 0.69, 0.65, 0.65),
)


def body_gain(joints, xyz, base, slot):
    """Use one common neutral plate sample for all the numbered uniforms."""
    y = xyz[:, 1]
    group = np.array([s.removeprefix("Left").removeprefix("Right") for s in joints])
    metal = group == "Head"
    torso = np.isin(group, ("Shoulder", "Hips", "Spine", "Spine01", "Spine02"))
    thigh, shin, foot = (group == s for s in ("UpLeg", "Leg", "Foot"))
    leg = thigh | shin | foot
    arm = (group == "Arm") | (group == "ForeArm")
    gain = np.ones_like(xyz, dtype=float)
    stops, *channels = np.array(RAMP).T
    gain[torso | leg] = np.column_stack(
        [np.interp(y[torso | leg], stops, c) for c in channels]
    )
    gain[metal] = (1.19, 1.20, 1.16)
    gain[arm] = (1.11, 1.14, 1.14)
    gain[(group == "Arm") & (y <= 42)] = (1.29, 1.32, 1.29)
    gain[group == "ToeBase"] = 0.94

    # Reduce the difference between specular rivets and dark plate recesses
    # at sprite size. Keep fingers, neck and the outline of the visor clear.
    value = base.mean(1)
    for mask, mid in (
        (metal, 87),
        (arm, 58),
        (shin | foot | (thigh & (y < 20)), 45),
        (thigh & (y >= 20) & (y < 22), 53),
    ):
        weight = ((mid + 26) / (value[mask] + 26)) ** 0.47
        gain[mask] *= np.clip(weight, 0.76, 1.32)[:, None]

    tunic = torso | (thigh & (y >= 25.5))
    lower = leg & (y < 22.5)
    hem = thigh & (y >= 22) & (y < 26)
    if slot in (0, 1, 2):
        gain[metal] *= 1.05
        gain[arm] *= (1.03, 1.04, 1.05)
        gain[hem] *= 1.09
        gain[tunic & (y > 46.5)] *= 0.97
    elif slot == 3:
        gain[lower] *= (0.68, 0.74, 0.82)
        gain[metal & (y < 52.6)] *= 0.87
        gain[arm] *= 0.95
        gain[tunic & (y < 33)] *= (1.38, 1.21, 1.22)
        gain[tunic & (y > 34) & (y < 42)] *= (1.5, 1.28, 1.26)
        gain[tunic & (y >= 42)] *= (1.28, 0.90, 0.91)
        gain[hem] *= (1.04, 1.06, 1.12)
    elif slot == 4:
        gain[metal] *= (1.60, 1.64, 1.66)
        gain[arm] *= (1.12, 1.15, 1.22)
        gain[lower] *= 1.13
        gain[hem] *= 0.68
        gain[tunic & (y < 44)] *= 0.80
    elif slot == 5:
        gain[metal & (y > 52.5)] *= (1.12, 1.14, 1.21)
        gain[leg & (y > 20) & (y < 23)] *= 0.74
        gain[tunic & (y > 34)] *= (0.83, 0.87, 0.82)
    else:
        raise ValueError(f"Unknown Soldier A uniform {slot}")
    return gain.clip(0.5, 1.75)


def board_gain(normals, slot):
    """Shade the inner face and the outer paint independently of pose."""
    face = normals[:, 2]
    result = np.ones_like(normals, dtype=float)
    result[face < -0.32] = (0.54, 0.56, 0.58)
    result[face > 0.32] = (1.01, 1.03, 1.11)
    if slot == 4:
        result[face > 0.32] = (0.91, 0.94, 0.94)
        result[abs(face) <= 0.32] = 0.83
        result[face < -0.32] = (0.69, 0.75, 0.81)
    elif slot == 5:
        result[face > 0.32] = (1.02, 1.10, 1.22)
    return result


def variants(doc, binary, primitive, paint, slots):
    choices = [material_index(doc, primitive, i) for i in range(6)]
    if len(set(choices)) != 6 or choices[0] != primitive["material"]:
        raise ValueError("Expected distinct materials and a default of Soldier A00")
    append(doc, binary, primitive, paint(0))
    for slot in slots:
        extras = doc["materials"][choices[slot]].setdefault("extras", {})
        if "spriteTintSlot" in extras:
            raise ValueError("An existing material palette would be overwritten")
        append(doc, binary, primitive, paint(slot), slot=slot)
        extras["spriteTintSlot"] = slot


def build(src, dst):
    if dst.resolve() == src.resolve() or (dst.exists() and dst.samefile(src)):
        raise ValueError("Keep the full-size source intact")
    actor, doc = subset(src, ())
    if actor.v.shape != (34027, 3) or variant_names(doc, "Soldier A") != [
        f"Soldier A{i:02}" for i in range(6)
    ]:
        raise ValueError("Expected the restored Soldier A uniforms")
    body = doc["meshes"][0]["primitives"][0]
    board, grip = doc["meshes"][actor.nodes[actor.names["Shield"]].mesh]["primitives"]
    if doc["materials"][grip["material"]]["name"] != "Leather shield grip":
        raise ValueError("Expected the mounted shield and handgrip")
    neutral = samples(actor, "Soldier A00")
    normals = actor.get(board["attributes"]["NORMAL"])
    binary = bytearray(actor.data)
    variants(doc, binary, body, lambda slot: body_gain(*neutral, slot), (3, 4, 5))
    variants(doc, binary, board, lambda slot: board_gain(normals, slot), (4, 5))
    append(doc, binary, grip, (0.71, 0.75, 0.83))
    for name, color in (
        ("Sword", (0.86, 0.87, 0.91)),
        ("Scabbard", (0.85, 0.96, 1.08)),
    ):
        (primitive,) = doc["meshes"][actor.nodes[actor.names[name]].mesh]["primitives"]
        append(doc, binary, primitive, color)
    dst.parent.mkdir(parents=True, exist_ok=True)
    write_glb(dst, doc, binary)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("dst", type=Path)
    build(**vars(parser.parse_args()))
