"""Recolor a scarlet campaign infantry bank, keeping the target's animation data.


tint(image, name) also accepts full-sized RGB albedo maps.
"""

from functools import lru_cache

import numpy as np
from PIL import ImageFilter

FAMILIES = (
    "Archer",
    "Crossbowman",
    "Officer",
    "Officier B",
    "Soldier A",
    "Soldier B",
    "Guard A",
    "Guard B",
)


# Shadow, midtone and sunlit cloth sampled against the campaign color range.
# Input intensity is red-dominant cloth value with the achromatic part removed.
CLOTH = {
    0: [(30, 43, 61), (130, 172, 206), (220, 239, 255)],
    1: [(77, 41, 5), (227, 151, 6), (255, 228, 46)],
    2: [(77, 31, 5), (206, 93, 3), (255, 163, 23)],
    4: [(10, 9, 10), (30, 27, 24), (63, 56, 49)],
    5: [(39, 49, 5), (143, 166, 5), (219, 238, 29)],
}
LEATHER = {
    0: (0.50, 0.72, 1.02),
    1: (1.43, 0.85, 0.28),
    2: (1.28, 0.61, 0.19),
    4: (0.32, 0.27, 0.24),
    5: (0.43, 0.82, 0.73),
}


def variant(name):
    family = name[:-2]
    if family not in FAMILIES or name[-2:] not in ("00", "01", "02", "03", "04", "05"):
        raise ValueError(f"Unknown campaign grade {name!r}")
    return family, int(name[-2:])


def smooth(lo, hi, x):
    t = np.clip((x - lo) / (hi - lo), 0, 1)
    return t * t * (3 - 2 * t)


@lru_cache(maxsize=12)
def palette(grade, officer):
    # Pillow interpolates RGB cubes in native code. Generate once for a whole
    # bank rather than evaluating material masks on every texture or sprite.
    size = 41
    axis = np.linspace(0, 255, size, dtype=np.float32)
    b, g, r = np.meshgrid(axis, axis, axis, indexing="ij")
    rgb = np.stack((r, g, b), axis=-1)
    light = 0.299 * r + 0.587 * g + 0.114 * b
    spread = rgb.max(-1) - rgb.min(-1)
    # Hue of scarlet stays close to zero through lighting, unlike warm skin,
    # leather or gold. Include the burgundy regions of the officer's mantle.
    red = r - np.maximum(g, b)
    warmth = (g - b) / np.maximum(r - b, 1)
    cloth = (
        smooth(6, 23, red)
        * smooth(0.14, 0.37, red / np.maximum(r, 1))
        * (1 - smooth(0.075, 0.24, warmth))
        * smooth(-0.45, -0.18, warmth)
    )
    leather = (
        smooth(0.24, 0.385, warmth)
        * (1 - smooth(0.68, 0.92, warmth))
        * smooth(10, 39, r - b)
        * (1 - smooth(80, 131, r))
    )
    metal = (1 - smooth(0.08, 0.31, spread / np.maximum(r, 1))) * smooth(9, 43, light)

    def blend(other, weight):
        rgb[:] += (other - rgb) * weight[..., None]

    if grade == 4:
        # Keep steel highlights and separation between folds in the black kit.
        falloff = 0.48 + 0.43 * smooth(110, 250, light)
        blend(light[..., None] * falloff[..., None] * [1, 0.98, 0.95], metal)
    elif grade in (0, 5):
        tone = [0.95, 1, 1.08] if grade == 0 else [1.12, 1.03, 0.79]
        blend(light[..., None] * tone, metal * 0.58)
    blend(
        light[..., None] * LEATHER[grade], leather * (0.53 if grade in (1, 2) else 0.83)
    )
    value = np.clip(r - 0.68 * np.minimum(g, b), 0, 255)
    ramp = np.array([(0, 0, 0), *CLOTH[grade]])
    dyed = np.stack(
        [np.interp(value, [0, 56, 157, 243], channel) for channel in ramp.T], axis=-1
    )
    if officer and grade == 5:
        # The cape is deep blue-green. The brighter sash remains lime.
        blend_cape = 1 - smooth(92, 152, value)
        dyed += (value[..., None] * [0.28, 0.65, 0.59] - dyed) * blend_cape[..., None]
    dyed += np.minimum(g, b)[..., None] * (0.43 if grade == 4 else 0.75)
    blend(dyed, cloth)
    return ImageFilter.Color3DLUT(size, np.clip(rgb / 255, 0, 1))


def tint(image, name):
    """Return a new PIL RGB image for the named grade. Inputs are never modified."""
    family, grade = variant(name)
    if image.mode != "RGB":
        raise ValueError(f"tint expects RGB, received {image.mode}")
    if grade == 3:
        return image.copy()
    return image.filter(palette(grade, family == "Officer"))
