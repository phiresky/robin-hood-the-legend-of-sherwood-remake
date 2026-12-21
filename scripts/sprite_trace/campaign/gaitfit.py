"""Fit mounted action targets from sixteen orthographic views of the red knight."""

import argparse
import json
from pathlib import Path

import numpy as np
from PIL import Image
from scipy.ndimage import gaussian_filter1d, uniform_filter

# Native pixels at the withers, estimated from side views after pitch correction.
HEIGHT = 48
ANGLES = np.arange(16) * np.pi / 8
SP, CP = np.sin(np.deg2rad(33)), np.cos(np.deg2rad(33))
# Longitudinal pixel estimates from the two side views, used only to label
# legs through crossings. The far pair in view 4 is the horse's left.
WALK_FORE = [
    18,
    29,
    40,
    40,
    39,
    39,
    39,
    36,
    31,
    28,
    26,
    22,
    19,
    14,
    12,
    9,
    9,
    5,
    5,
    2,
    8,
    13,
]
WALK_HIND = [
    -4,
    -10,
    -12,
    -14,
    -15,
    -18,
    -18,
    -22,
    -26,
    -26,
    -29,
    -30,
    -33,
    -41,
    -38,
    -35,
    -35,
    -31,
    -16,
    -3,
    -4,
    -4,
]
RUN_FORE = [41, 43, 41, 33, 24, 19, 14, 8, 4, 7, 11, 16, 18, 25, 30, 35]
RUN_HIND = [-17, -24, -31, -37, -49, -45, -40, -32, -24, -17, -11, -6, -3, -3, -6, -12]


def labels(fore, hind, lag):
    return np.column_stack((fore, np.roll(fore, lag), hind, np.roll(hind, lag)))


WALK = labels(WALK_FORE, WALK_HIND, 11)
RUN = labels(RUN_FORE, RUN_HIND, 4)
SIDE = labels([17, 24, 37, 30, 25, 11], [-17, -20, -36, -23, -19, -10], 3)
REST = np.array([19, 26, -17, -30])
GUARD = np.array([21, 18, -16, -23])
PRIORS = np.vstack([REST, GUARD, WALK, RUN, SIDE])


def load_fit(path):
    return json.loads(Path(path).read_text())


def observations(root, profile, rows, k):
    dark = np.zeros((16, 164, 168), np.float32)
    moments = []
    for i, row in enumerate(rows):
        f = row["frames"][k]
        with Image.open(root / row["path"] / f["file"]) as image:
            rgb = np.asarray(image.convert("RGB")).astype("int16")
        x = round(f["offset_x"] - profile["center_x"])
        y = round(f["offset_y"] - profile["center_y"])
        r, g, b = rgb.transpose(2, 0, 1)
        # The caparison spans the torso and neck. A red mask suppresses
        # silver armour, black hooves, blue projected shadows and green key.
        yy, xx = np.nonzero((r > 63) & (r > 1.65 * g) & (r > 1.65 * b))
        if not len(xx):
            raise ValueError(
                f"{row['action']} view {i} frame {k} lacks red horse pixels"
            )
        moments.append(
            (
                yy.mean() + y + 0.5,
                xx.var(),
                ((xx - xx.mean()) * (yy - yy.mean())).mean(),
            )
        )
        yy, xx = np.nonzero(r + g + b < 185)
        v, u = yy + y + 110, xx + x + 84
        valid = (u >= 0) & (u < 168) & (v >= 0) & (v < 164)
        dark[i, v[valid], u[valid]] = 1
    return np.asarray(moments).T, uniform_filter(dark, size=(1, 3, 3))


def body(moments):
    y, width, cov = moments
    # The projected longitudinal variance is a sinusoid at twice the
    # viewing frequency. Its phase gives heading modulo half a turn.
    yaw = np.arctan2(-width @ np.sin(2 * ANGLES), -width @ np.cos(2 * ANGLES)) / 2
    inclination = np.arctan2(-cov @ np.sin(ANGLES - yaw) / 8, width.max() * CP)
    return yaw, -np.mean(y) / CP, inclination


def evidence(dark, yaw):
    # Sum footprint agreement and reward a clear boundary immediately below it.
    # Each lateral slice samples world height and longitudinal displacement.
    y, z = np.mgrid[-2:17, -55:56]
    score = np.zeros((2, *y.shape))
    for side, x in enumerate((5, -5)):
        for d, t in enumerate(ANGLES - yaw):
            u = np.rint(-np.cos(t) * x + np.sin(t) * z + 83.5).astype(int)
            v = np.rint(
                -np.sin(t) * SP * x - CP * y - np.cos(t) * SP * z + 109.5
            ).astype(int)
            score[side] += dark[d, v, u] - 0.87 * dark[d, v + 4, u]
    return score


def fit_feet(score, action, k, yaw):
    if action in ("WalkingUpright", "WalkingAlerted"):
        reference = WALK[k]
    elif action in ("RunningUpright", "RunningAlerted"):
        reference = RUN[k % 16]
    elif action == "TransitionCharging":
        reference = RUN[(k + 1) // 2]
    elif action in (
        "WalkingSword",
        "WalkingBackwardsSword",
        "StrafingRightSword",
        "StrafingLeftSword",
    ):
        reference = SIDE[k]
    elif "Walking" in action or "Running" in action or "Turning" in action:
        support = score.max(axis=1)
        best = support[[0, 1, 0, 1], PRIORS + 55].sum(axis=1).argmax()
        reference = PRIORS[best]
    else:
        reference = GUARD if yaw > 0.4 else REST
    y, z = np.mgrid[-2:17, -55:56]
    feet = []
    for j, seed in enumerate(reference):
        field = score[j % 2] - 0.075 * (z - seed) ** 2 - 0.07 * abs(y)
        weight = np.exp((field - field.max()) * 1.35)
        weight /= weight.sum()
        height = np.sum(y * weight)
        forward = np.sum(z * weight)
        feet.append([5 if j % 2 == 0 else -5, height, forward])
    return np.asarray(feet)


def plant(points, period, contacts):
    """Regularize measured ground contacts and clear the toe on each swing.

    Contacts are inclusive stance windows from the dark-foot tracks.
    Regress forward motion within each window to suppress subpixel jitter.
    """
    for limb, (start, stop) in enumerate(contacts):
        length = (stop - start) % period + 1
        for offset in range(0, len(points), period):
            ids = (start + offset + np.arange(period)) % len(points)
            stance = ids[:length]
            forward = points[stance, limb, 2]
            times = np.arange(length)
            points[stance, limb, 2] = np.polyval(np.polyfit(times, forward, 1), times)
            points[stance, limb, 1] = 0
            swing = ids[length:]
            clearance = 4 * np.sin(np.linspace(0, np.pi, len(swing) + 2)[1:-1])
            points[swing, limb, 1] = np.maximum(clearance, points[swing, limb, 1])


def fit_action(root, profile, rows):
    action = rows[0]["action"]
    count = len(rows[0]["frames"])
    if len(rows) != 16 or any(
        r["direction"] != i or len(r["frames"]) != count for i, r in enumerate(rows)
    ):
        raise ValueError(f"Incomplete facing set for {action}")
    curves = []
    points = []
    for k in range(count):
        moments, dark = observations(root, profile, rows, k)
        yaw, alt, slope = body(moments)
        curves.append([yaw, alt, slope])
        points.append(fit_feet(evidence(dark, yaw), action, k, yaw))
    mode = (
        "wrap"
        if action.startswith(("Walking", "Running", "Strafing", "Waiting", "Turning"))
        else "nearest"
    )
    curves = gaussian_filter1d(curves, 0.58, axis=0, mode=mode)
    points = gaussian_filter1d(points, 0.53, axis=0, mode=mode)
    points[:, :, 1] = np.maximum(0, points[:, :, 1] - 0.72)
    points[:, :, 1][points[:, :, 1] < 0.864] = 0
    if action in ("WalkingUpright", "WalkingAlerted"):
        plant(points, 22, [(4, 17), (15, 6), (20, 12), (9, 1)])
    elif action in ("RunningUpright", "RunningAlerted"):
        plant(points, 16, [(2, 6), (6, 10), (14, 3), (2, 7)])
    result = []
    for (yaw, alt, slope), feet in zip(curves, points, strict=True):
        # Remove the standing caparison's baseline inclination and centroid.
        lift = np.clip((alt - 38.05) / HEIGHT, -0.06, 0.40)
        pitch = np.clip((slope - 0.295) * 1.25, -0.16, 0.60)
        feet /= HEIGHT
        if lift > 0.095:
            # The rising forefeet leave the search slab in a rear.
            feet[:2, 1] += 1.75 * (lift - 0.095)
        elif action not in ("RunningUpright", "RunningAlerted", "TransitionCharging"):
            feet[:, 1] -= feet[:, 1].min()
        result.append(
            {
                "hooves": feet.round(5).tolist(),
                "lift": round(float(lift), 5),
                "pitch": round(float(pitch), 5),
                "yaw": round(float(yaw), 5),
                "seat": [0, round(float(1 + lift), 5), 0],
            }
        )
    return result


def fit(root):
    profile = json.loads((root / "manifest.json").read_text())["profiles"][0]
    actions = {}
    for row in profile["rows"]:
        actions.setdefault(row["action"], []).append(row)
    return {
        a: fit_action(root, profile, sorted(rows, key=lambda r: r["direction"]))
        for a, rows in actions.items()
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bank", type=Path, help="Path to Knight03.rhs.d")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    data = fit(args.bank)
    args.output.parent.mkdir(exist_ok=True, parents=True)
    args.output.write_text(json.dumps(data))
    print(len(data), "actions", sum(map(len, data.values())), "mounted poses")
