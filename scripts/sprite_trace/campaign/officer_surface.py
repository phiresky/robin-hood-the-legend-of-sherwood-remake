"""Optional officer material masks for sprite rendering only.

``labels(actor, bank)`` and ``masks(actor, bank)`` index body vertices. Rigid
equipment uses separate primitives with its own materials. ``uv_labels`` returns
an 8-bit atlas in the same index order, with 255 for unused texels.
``sprite_atlas`` provides a separate RGB image for distant renders. None of these
functions modifies the actor, its texture, or any glTF attributes.
"""

import numpy as np
from PIL import Image, ImageDraw

from batches import height, reference_height

BANKS = {
    *(f"Officer{i:02}" for i in range(2, 6)),
    *(f"Officier B{i:02}" for i in range(5)),
}
REGIONS = (
    "head",
    "chest",
    "sleeves",
    "bracers",
    "gauntlets",
    "sash",
    "skirt",
    "knees",
    "boots",
    "cloak",
)


def labels(a, n):
    """Partition a restored officer body into regions in bind coordinates."""
    if n not in BANKS:
        raise ValueError(f"Unknown officer bank {n!r}")
    px = height(n) / reference_height(a.a.asset.extras, np.ptp(a.v[:, 1]))
    x, y, z = a.v.T * px
    X = abs(x)
    cape = n.startswith("Officer")
    names = [a.nodes[i].name for i in a.ids]

    def support(keys):
        ids = [i for i, name in enumerate(names) if any(s in name for s in keys)]
        return (a.w * np.isin(a.j, ids)).sum(1)

    shoulder = support(("Shoulder", "Arm", "Hand", "Curl"))
    palm = support(("Hand", "Curl"))
    cloth = support(("Cape",))
    collar = support(("Head", "head", "neck"))
    hand = (palm > 0.41) & (y < 34.2) & (X > 10.9)
    arm = (((shoulder > 0.34) & (X > 6.05)) | ((X > 8.6) & (y > 36.0))) & (y < 47.8)
    arm |= (X > 10.6) & (y > 28.5) & (y < 39.0)
    foot = y < 13.7
    head = (y > 51.25) & (X < 5.2) | ((collar > 0.58) & (y > 49.0) & (X < 3.0))
    belt = (y > 33.45) & (y < (36.65 if cape else 35.9)) & (X < 9.0) | (
        (x > 2.65)
        & (x < 5.85)
        & (y > 18.7)
        & (y < 34.0)
        & (z > (6.35 if cape else 5.2))
    )
    back = np.zeros(len(y), bool)
    if cape:
        back = (
            (cloth > 0.01)
            | ((X > 9.2) & (z < -1.2) & (y < 37.8))
            | ((z < -4.7) & (y < 44.0))
            | ((y < 20.0) & (X > 9.8) & (z < 2.1))
        )
        back |= (y > 45.7) & (y < 52.6) & ~head
        back |= (y > 40.5) & ((z < -1.7) | ((X > 7.8) & (y > 41.8)))
    out = np.full(len(y), REGIONS.index("chest"), np.uint8)
    for name, ids in [
        ("skirt", y < 33.7),
        ("knees", y < 22.5),
        ("sash", belt),
        ("boots", foot),
        ("sleeves", arm),
        ("bracers", arm & (y < 39.0)),
        ("gauntlets", hand),
        ("cloak", back),
        ("head", head),
    ]:
        out[ids] = REGIONS.index(name)
    return out


def masks(a, n):
    """Return mutually exclusive named vertex masks for material control."""
    idx = labels(a, n)
    return {key: idx == i for i, key in enumerate(REGIONS)}


def uv_labels(a, n):
    """Rasterise by face majority and pad uncovered chart edges for mipmapping."""
    from scipy.ndimage import maximum_filter

    vertex = labels(a, n)
    corners = vertex[a.faces]
    v0, v1, v2 = corners.T
    chosen = np.where(v1 == v2, v1, v0)
    width = min(2048, a.pic.width)
    size = width, round(width * a.pic.height / a.pic.width)
    uv = np.floor(a.uv * size).astype(int)
    image = Image.new("L", size)
    draw = ImageDraw.Draw(image)
    for points, index in zip(
        uv[a.faces].reshape(-1, 6).tolist(), chosen.tolist(), strict=True
    ):
        draw.polygon(points, fill=index + 1)
    ids = np.asarray(image)
    # The dilation fills unused edges only, leaving adjacent charts untouched.
    edges = np.where(ids == 0, maximum_filter(ids, size=5), ids)
    return Image.fromarray(edges - np.uint8(1)).resize(
        a.pic.size, Image.Resampling.NEAREST
    )


# Midtone targets (sRGB bytes) inside the visible garment regions. The final
# renderer still applies the frame's directional light, contrast and outline.
#                            chest  sleeves  bracer gloves  skirt knees boots cloak
_MIDTONES = {
    "Officer02": "533d2c 70401c 512010 4f0907 4e3019 654e37 490d08 813a09",
    "Officer03": "492e21 611815 380c08 1f0a08 4d2417 54351d 230e09 731015",
    "Officer04": "201d18 11110e 0b0b09 090909 181611 262118 0a0909 0b0a09",
    "Officer05": "555b38 395b44 2b3327 16201c 45532d 707143 132123 2d5448",
    "Officier B00": "49483f 353f43 212632 101218 302f2a 4f4e3e 171a20",
    "Officier B01": "48443e 63370f 470e07 380403 422d16 4d483e 420806",
    "Officier B02": "48443b 62340e 460d08 370403 40281a 4e4831 430905",
    "Officier B03": "514631 6b3520 341b11 110909 512619 49381e 170c09",
    "Officier B04": "21201b 13110c 0e0b0a 090809 1f1913 27221b 09090a",
}


def palette(bank):
    """Return optional garment targets. Head and belts retain their own hues."""
    regions = ["chest", "sleeves", "bracers", "gauntlets", "skirt", "knees", "boots"]
    if bank.startswith("Officer"):
        regions.append("cloak")
    return {
        key: tuple(bytes.fromhex(value))
        for key, value in zip(regions, _MIDTONES[bank].split(), strict=True)
    }


def sprite_atlas(a, n, *, targets=None, strength=1.0):
    """Create a separate sprite colour map. Keep the clean GLB atlas untouched."""
    if not 0.0 <= strength <= 1.0:
        raise ValueError("strength must be between zero and one")
    if strength == 0.0:
        return a.pic.copy()
    targets = palette(n) if targets is None else targets
    regions = np.asarray(uv_labels(a, n))
    image = np.array(a.pic.convert("RGB"))
    # Calibrate the midtone on the same vertex masks exposed to the renderer,
    # independent of the texel density of the different UV islands.
    uv = np.clip(a.uv * np.array(a.pic.size), 0, np.array(a.pic.size) - 1).astype(int)
    texel = image[uv[:, 1], uv[:, 0]].astype(float)
    masks0 = masks(a, n)
    for name, color in targets.items():
        hit = masks0[name]
        if not np.any(hit):
            continue
        choice = regions == REGIONS.index(name)
        mid = max(6.0, np.median(texel[hit].mean(1)))
        target = np.array(color, dtype=np.float32)
        old = image[choice].astype(np.float32)
        lum = old.mean(1, keepdims=True)
        desired = target * (lum / mid) ** 0.88
        # The strongest highlights on the embossed armor are nearly neutral.
        if name in ("chest", "knees", "skirt", "sleeves"):
            high = ((lum - mid * 1.65) / 68.0).clip(0.0, 1.0)
            desired = desired * (1.0 - high * 0.48) + np.minimum(255.0, lum * 1.16) * (
                high * 0.48
            )
        weight = 0.98 if name in ("gauntlets", "boots") else 0.81
        if n.endswith("04"):
            weight = 0.965
        updated = old + (desired - old) * (strength * weight)
        image[choice] = np.clip(updated + 0.5, 0.0, 255.0).astype("uint8")
    return Image.fromarray(image)
