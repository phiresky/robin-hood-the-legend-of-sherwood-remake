"""One downhill tumble for forest Robin on the four game poses.

Measure the tuck in a turning frame to keep the back, wrists and knees on
continuous arcs. The palm carries the staff through a complete turn. The
game supplies travel along the slope and can repeat the roll.
"""

import argparse
import json
from pathlib import Path

import numpy as np
from scipy.interpolate import CubicSpline
from scipy.spatial.transform import Rotation

import forest_fall as fall
from forest_combat import checked
from forest_flight import center_of_mass
from forest_knockback import grip
from forest_rise import support
from forest_stance import register
from skin import skin_rows
from stock_playback import world_matrices

ROLL = "Rolling"
ACTIONS = {ROLL: (127, [[1, 5, 0], [1, 5, 0], [1, 5, 0], [1, 5, 40]])}
END = 8
RATE = 25
SAMPLES = 24


def controls():
    return json.loads(Path(__file__).with_suffix(".json").read_bytes())


def path(data):
    """Fit the residual to a constant turn, avoiding a sign jump at 180°."""
    steps = data["steps"]
    if not isinstance(steps, int) or steps < 1:
        raise ValueError("Expected a positive number of controls per tick")
    n = END * steps
    local = fall.rows({**data, "travel": np.zeros((n, 2))}, n, external_staff=True)
    offsets = checked(data["center"], (n, 3))
    angle = checked(data["phase"], (n,))
    station = checked(data["grip"], (n,))
    if np.any(local[:, -1] != 1):
        raise ValueError("Keep the right hand closed around the staff")
    control = np.column_stack((offsets, angle, station, local))
    curve = CubicSpline(
        np.arange(n + 1) / steps,
        np.vstack((control, control[0])),
        bc_type="periodic",
        extrapolate=False,
    )

    def evaluate(ticks):
        ticks = np.asarray(ticks)
        value = curve(ticks)
        turn = Rotation.from_euler(
            "x", (value[:, 3] - ticks * (360 / END))[:, None], degrees=True
        )
        pose = value[:, 5:].copy()
        pose[:, 2:5] = value[:, :3] + turn.apply(pose[:, 2:5])
        root = Rotation.from_rotvec(pose[:, 11:14], degrees=True)
        pose[:, 11:14] = (turn * root).as_rotvec(degrees=True)
        return pose, value[:, 4]

    return evaluate


def arc(t, contacts, heights, px):
    """Join consecutive impacts with ballistic motion, including the seam."""
    t = np.asarray(t)
    times = np.r_[contacts, contacts[0] + END]
    y = np.r_[heights, heights[0]]
    time = np.where(t < times[0], t + END, t)
    k = np.searchsorted(times, time, side="right") - 1
    k = np.minimum(k, len(contacts) - 1)
    since = (time - times[k]) / RATE
    until = (times[k + 1] - time) / RATE
    return np.interp(time, times, y) + 0.5 * 9.81 * px * since * until


def motions(actor, first, px, data):
    controls = data[ROLL]
    contacts = np.asarray(controls["contacts"], dtype=float)
    if (
        contacts.ndim != 1
        or not len(contacts)
        or not np.isfinite(contacts).all()
        or contacts[0] < 0
        or contacts[-1] >= END
        or np.any(np.diff(contacts) <= 0)
    ):
        raise ValueError("Expected ordered contacts inside one roll")
    t = np.union1d(np.arange(SAMPLES * END + 1) / SAMPLES, contacts)
    pose, station = path(controls)(t)
    tr, _, _ = fall.pose(actor, first, px, pose)
    grip(actor, first, tr, offset=station / px)
    world = world_matrices(actor, tr)
    center = center_of_mass(actor, world) * px
    impacts = np.searchsorted(t, contacts)
    skin = skin_rows(actor, np.arange(len(actor.v)))
    heights = center[impacts, 1] - support(actor, world[impacts], px, skin)
    height = arc(t, contacts, heights, px)

    # Keep the center of mass still in XZ in a looping preview. Attach the
    # camera marker to the same translation so the native poses stay aligned.
    register(tr, center[:, 1] - height, px, travel=-center[:, [0, 2]])
    for (node, kind), values in tr.items():
        end = values[0]
        if kind == "rotation" and end @ values[-1] < 0:
            end = -end
        if not np.allclose(end, values[-1], atol=2e-5, rtol=2e-6):
            raise ValueError(f"Unclosed roll channel {node} {kind}")
        values[-1] = end
    return {ROLL: (t, tr)}


def build(src, bank, dst):
    fall.append_falls(src, bank, dst, ACTIONS, motions, controls(), hold=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("bank", type=Path)
    parser.add_argument("dst", type=Path)
    build(**vars(parser.parse_args()))
