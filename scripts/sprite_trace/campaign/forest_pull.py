"""Reconstruct the embedded arrow, right-hand withdrawal and discard for forest Robin."""

import json
from pathlib import Path

import numpy as np
from scipy.interpolate import PchipInterpolator
from scipy.spatial.transform import Rotation, Slerp

from armfit import align
from forest_archery import strings
from forest_equip import STEPS, curve
from forest_staff import hold
from halberd_hands import frame
from stock_playback import world_matrices

ACTION = "ExtractingArrowBow"
ARROW = "ExtractionArrow"
ORDER = [0, 1, 2, 1, 0, 3, 4, 5, 6]
# Additional axial turns in degrees to pass the cord around the sleeve.
TURN = [
    [192, 0],
    [205, -6],
    [215, -19],
    [224, -31],
    [229, -31],
    [239, -17],
    [248, -10],
    [254, -15],
    [264, -23],
    [270, -21],
    [278, -16],
    [288, -6],
    [302, -3],
    [333, -5],
    [354, -11],
    [367, -9],
    [384, 0],
    [432, 0],
]


def sample(values, rotation):
    times = np.arange(len(values))
    x = np.arange((len(values) - 1) * STEPS + 1) / STEPS
    if rotation:
        return Slerp(times, Rotation.from_quat(values))(x).as_quat()
    return np.array([np.interp(x, times, v) for v in values.T]).T


def catch(a, t, px):
    # Raise the wrist clear of the upper limb as the arrow comes out.
    w = world_matrices(a, t)
    g = w[:-1].copy()
    i = a.names["RightHand"]
    phase = np.linspace(0, np.pi, 33)
    g[240:273, i, :3, 3] += np.sin(phase[:, None]) ** 2 * [-2.0, 6.0, 1.0] / px
    hold(a, t, g, px, ["Right"])
    w = world_matrices(a, t)
    axis = np.linalg.solve(a.transforms()[i, :3, :3], frame("Right")[:, 2])
    for k in range(240, 385):
        m = w[k]
        direction = m[i, :3, :3] @ axis
        direction /= np.linalg.norm(direction)
        A = m[a.names[ARROW], :3, :3]
        reach = np.interp(k / STEPS, [5, 7, 8], [0.24, 0.24, 0.04])
        t[ARROW, "translation"][k] = m[a.names["RightGrasp"], :3, 3] + direction * reach
        t[ARROW, "rotation"][k] = Rotation.from_matrix(
            align(A[:, 1], direction) @ A
        ).as_quat()
    # Continue at the measured release velocity, with gravity, until the
    # last sprite switches the arrow off. A scale step keeps it full length.
    u = np.arange(1, 49) / STEPS
    pos = t[ARROW, "translation"]
    pos[385:433] = (
        pos[384] + np.column_stack([1.66 * u, -11.53 * u - 2 * u * u, -5.07 * u]) / px
    )
    t[ARROW, "rotation"][385:433] = t[ARROW, "rotation"][384]
    for path in ("rotation", "translation"):
        t[ARROW, path][433:] = t[ARROW, path][432]


def motion(a, load, px):
    data = json.loads(Path(__file__).with_suffix(".json").read_text())
    t = {key: np.tile(v[0].astype(float), (481, 1)) for key, v in load.items()}
    for name, rows in data["poses"].items():
        key = tuple(name.rsplit(" ", 1))
        if len(rows) == 1:
            t[key][:432] = rows[0]
        else:
            values = np.vstack([np.asarray(rows)[ORDER], t[key][-2:]])
            t[key] = sample(values, key[1] == "rotation")
    shaft = curve(data["staff"], np.arange(STEPS + 1), False)
    t["Staff", "rotation"][:433] = Rotation.from_quat(shaft[:, 3:]).as_quat()
    t["Staff", "translation"][:433] = shaft[:, :3]
    for key, v in t.items():
        if key[0].startswith("RightCurl"):
            v[384:433] = v[384 + np.minimum(np.arange(49) * 8, 48)]
    t[ARROW, "scale"][:432] = 1
    w = world_matrices(a, t)
    rotation = PchipInterpolator(*np.asarray(TURN).T)
    for k, m in enumerate(w[:432]):
        R = Rotation.from_quat(t["Bow", "rotation"][k])
        if k > 192:
            R = R * Rotation.from_euler("y", rotation(k), degrees=True)
            t["Bow", "rotation"][k] = R.as_quat()
        B = R.as_matrix() * t["Bow", "scale"][k]
        pos = m[a.names["LeftGrasp"], :3, 3]
        t["Bow", "translation"][k] = pos
        rest = pos - 8.19 * B[:, 2] / px
        strings(t, k, B, rest, rest, px)
    catch(a, t, px)
    return t


def visibility(a, doc):
    for channel in doc["channels"]:
        node = channel["target"]
        if a.nodes[node["node"]].name == ARROW and node["path"] == "scale":
            doc["samplers"][channel["sampler"]]["interpolation"] = "STEP"
            return
    raise ValueError("Missing arrow visibility track")
