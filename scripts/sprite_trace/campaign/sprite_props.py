"""Adapt subpixel equipment when uploading a campaign sprite."""

import numpy as np


def sprite_view(view, shadow, calibrated):
    """Keep the bank's ground projection when the GLB specifies its own view."""
    if not isinstance(view, dict) or set(view) != {"camera", "light"}:
        raise ValueError("Invalid spriteView")
    for key, size in (("camera", 6), ("light", 4)):
        values = view[key]
        if (
            not isinstance(values, list)
            or len(values) != size
            or any(type(v) not in (int, float) or not np.isfinite(v) for v in values)
        ):
            raise ValueError(f"Invalid spriteView {key}")
    pitch, x, y, rotated, bias, coverage = view["camera"]
    azimuth, elevation, fill, edge = view["light"]
    if shadow is None:
        shadow = (0, 0.065, 3 if calibrated else 0)
    if len(shadow) not in (3, 9, 17):
        raise ValueError(f"Invalid render profile {shadow!r}")
    projection = tuple(shadow[:6]) if len(shadow) > 3 else (*shadow, 0, 0, 0)
    threshold = shadow[14] if len(shadow) == 17 else 2
    # Fast.render checks the ranges of the resulting profile before upload.
    return (
        *projection,
        fill,
        edge,
        coverage,
        pitch,
        x,
        y,
        azimuth,
        elevation,
        threshold,
        rotated,
        bias,
    )


def sprite_positions(positions, normals, extras):
    """Optional normal offset in metres on the sprite copy of a primitive."""
    if not extras or "spriteOutset" not in extras:
        return positions
    d = extras["spriteOutset"]
    if type(d) not in (int, float) or not 0 <= d <= 0.01:
        raise ValueError(f"Invalid spriteOutset {d!r}")
    return positions + normals * d


def bow_projector(actor):
    """Keep the arrow seated when reducing a bow's apparent flex at sprite size."""
    extras = actor.a.asset.extras or {}
    if "spriteBow" not in extras:
        return None
    data = extras["spriteBow"]

    def node(i):
        if type(i) is not int or not 0 <= i < len(actor.nodes):
            raise ValueError("Invalid spriteBow node")
        return i

    def joint(i):
        return actor.ids.index(node(i))

    if not isinstance(data, dict) or set(data) != {"grip", "bend", "strings"}:
        raise ValueError("Invalid spriteBow definition")
    grip = node(data["grip"])
    handle = joint(grip)
    limbs = [joint(child) for child in actor.nodes[grip].children or []]
    bend = data["bend"]
    if (
        not limbs
        or len({handle, *limbs}) != len(limbs) + 1
        or type(bend) not in (int, float)
        or not 0 <= bend <= 1
    ):
        raise ValueError("Invalid spriteBow limbs or bend")
    if not isinstance(data["strings"], list) or len(data["strings"]) != 2:
        raise ValueError("A sprite bow needs two strings")
    strings = []
    for cord in data["strings"]:
        if not isinstance(cord, dict) or set(cord) != {"node", "pin", "length"}:
            raise ValueError("Invalid spriteBow cord")
        end = node(cord["node"])
        pin = cord["pin"]
        length = cord["length"]
        if (
            actor.nodes[end].mesh is None
            or end in actor.ids
            or not isinstance(pin, list)
            or len(pin) != 3
            or not all(type(v) in (float, int) and np.isfinite(v) for v in pin)
            or type(length) not in (int, float)
            or not np.isfinite(length)
            or length <= 0
        ):
            raise ValueError("Invalid spriteBow string attachment")
        strings.append((len(actor.ids) + end, np.asarray(pin, dtype="f"), length))
    if strings[0][0] == strings[1][0]:
        raise ValueError("Duplicate spriteBow cord")

    def project(matrices):
        out = matrices.copy()
        base = out[handle]
        out[limbs] = base + (out[limbs] - base) * bend
        for index, pin, length in strings:
            cord = out[index]
            # Change the start of the segment while preserving its end
            # at the nock, even during intermediate samples of a shot.
            shift = (base[:3, 3] + base[:3, :3] @ pin - cord[:3, 3]) * (1.0 - bend)
            cord[:3, 3] += shift
            cord[:3, 1] -= shift / length
        return out

    return project
