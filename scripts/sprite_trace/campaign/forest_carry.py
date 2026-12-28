"""Optional stowed staff clearance for forest Robin's ten connected bow clips."""

import json
from pathlib import Path

import numpy as np
from scipy.ndimage import gaussian_filter1d
from scipy.spatial.transform import Rotation, Slerp

import forest_archery as bow
import forest_equip as equip
import forest_load as load
import forest_pull
from carryfit import subset
from forest_staff import hold
from halberd_hands import prop_scale
from repair_cast import refit, tracks_for
from stock_playback import world_matrices

STEPS = equip.STEPS
ACTIONS = bow.ACTIONS | set(load.ORDER) | set(equip.ORDER)


def source(name, index):
    """The last shot, the start of loading and the end of equip share a stance."""
    if name in equip.ORDER:
        key = equip.ORDER[name][index]
        return (bow.SHOT, 3) if key == 9 else (equip.EQUIP, key)
    if name in load.ORDER:
        key = load.ORDER[name][index]
        return {0: (bow.SHOT, 3), 6: (bow.LEVEL, 0)}.get(key, (load.LOAD, key))
    return bow.source(name, index)


def staff_curve(data, name, tr):
    """Apply the fitted path around the moving shin between the native poses."""
    points = data["staff"][bow.RAISE if name == bow.LOWER else name]
    path = equip.curve(points, np.arange(STEPS + 1), False)
    if name == bow.LOWER:
        path = path[::-1]
    if len(path) != len(tr["Staff", "translation"]) - STEPS:
        raise ValueError(f"Unexpected staff curve length for {name}")
    rot = path[:, 3:]
    rot /= np.linalg.norm(rot, axis=1)[:, None]
    for key, values in (("translation", path[:, :3]), ("rotation", rot)):
        tr["Staff", key][:-STEPS] = values
        tr["Staff", key][-STEPS:] = values[-1]


def smooth_catch(a, t, px):
    """Keep the elbow on a continuous path as the left arm straightens overhead."""
    start = 3 * STEPS
    end = start + STEPS
    segment = {k: v[start : end + 1].copy() for k, v in t.items()}
    goal = world_matrices(a, segment)[:-1]
    for _ in range(12):
        for node in ("LeftShoulder", "LeftArm", "LeftForeArm"):
            v = segment[node, "rotation"]
            rot = Rotation.from_quat(v)
            ang = (rot[:-1].inv() * rot[1:]).as_rotvec()
            q = np.cumsum(np.vstack([np.zeros(3), ang]), axis=0)
            step = gaussian_filter1d(q, 2, axis=0) - q
            step[: STEPS // 3] = 0
            step[-1] = 0
            v[:] = (rot * Rotation.from_rotvec(step)).as_quat()
        hold(a, segment, goal, px, ["Left"])
    for node in ("LeftShoulder", "LeftArm", "LeftForeArm", "LeftHand"):
        key = node, "rotation"
        t[key][start + 1 : end] = segment[key][1:-1]


def retarget(a, t, target, px, data):
    """Preserve both wrists and the quiver while shifting the torso and legs."""
    before = world_matrices(a, t)
    keys = np.arange(len(equip.ORDER[equip.EQUIP]) + 1)
    times = np.arange(len(before)) / STEPS
    for key, new in target.items():
        old = t[key][::STEPS]
        if key[1] == "rotation":
            delta = Rotation.from_quat(new) * Rotation.from_quat(old).inv()
            t[key] = (Slerp(keys, delta)(times) * Rotation.from_quat(t[key])).as_quat()
        else:
            t[key] += np.array([np.interp(times, keys, col) for col in (new - old).T]).T
    hold(a, t, before[:-1], px, ["Left", "Right"])
    w = world_matrices(a, t)
    mount = np.linalg.solve(w[:, a.names["Spine"]], before[:, a.names["Quiver mount"]])
    t["Quiver mount", "translation"] = mount[:, :3, 3]
    t["Quiver mount", "rotation"] = Rotation.from_matrix(mount[:, :3, :3]).as_quat()
    for key, values in target.items():
        t[key][::STEPS] = values
        t[key][-STEPS:] = values[-1]
    smooth_catch(a, t, px)
    staff_curve(data, equip.EQUIP, t)
    # Use one shared meeting point to keep both halves attached to the limb tips.
    nock = equip.curve(data["nock"], np.arange(STEPS + 1), False)
    for i, joint in enumerate(nock[:-1]):
        B = w[i, a.names["Bow"]]
        bow.strings(t, i, B[:3, :3], B[:3, 3] - 8.19 * B[:3, 2] / px, joint, px)
    return {name: equip.segment(t, order, 1) for name, order in equip.ORDER.items()}


def fit(src, dst, extract=False):
    data = json.loads(Path(__file__).with_suffix(".json").read_text())
    a, _ = subset(src, tuple(ACTIONS))
    px = prop_scale(a, src.stem)
    poses = {
        c.name: {k: v.copy() for k, v in tracks_for(a, c).items()}
        for c in a.a.animations
        if c.name in ACTIONS
    }
    dense = equip.playback(a, STEPS, px)
    if not dense:
        raise ValueError("Fit the overhead bow catch before the stowed staff")
    # Local joint controls fitted against all sixteen views, with the staff
    # constrained outside the skin. Preserve invisible arrow paths per action.
    controls = {(n, i): v for n, rows in data["poses"].items() for i, v in rows}
    for name, tr in poses.items():
        for i in range(len(tr["Staff", "rotation"]) - 1):
            for channel, value in controls[source(name, i)].items():
                tr[tuple(channel.rsplit(" ", 1))][i] = value
        if name.startswith(bow.SHOT):
            bow.release(tr, px)
    target = poses[equip.EQUIP]
    for key, values in target.items():
        values[-2:] = poses[load.LOAD][key][0]
    routes = retarget(a, dense[equip.EQUIP], target, px, data)
    if extract:
        routes[forest_pull.ACTION] = forest_pull.motion(a, poses[load.LOAD], px)

    def apply(bank, c, actor, tr, orig):
        if c.name in routes:
            tr.update({k: v[::STEPS] for k, v in routes[c.name].items()})
        else:
            tr.update(poses[c.name])

    refit(src, dst, only=ACTIONS | set(routes), hook=apply)
    return data, routes
