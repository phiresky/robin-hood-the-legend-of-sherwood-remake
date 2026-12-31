"""Drive Robin's fingers from shared sprite poses and animated prop grips."""

import json
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

import forest_hoist
from forest_stow import interpolate
from sprite_clock import game_keys
from wrist_join import smoothstep

RELAX = (0.25, 0.29)


def poses():
    # Key by unique pose. Reverse clips, stair frames and transitions use
    # the same handshape when the original sprite is shared.
    result = {}

    def add(first, *pairs):
        for i, pair in enumerate(pairs, first):
            if i in result:
                raise ValueError(f"Duplicated gesture {i}")
            result[i] = pair

    add(13, RELAX)
    add(18, RELAX)
    add(20, (0.31, 0.32))
    for k in range(20):
        reach = np.sin((k - 1) * np.pi / 10)
        add(21 + k, (0.34 + 0.055 * reach, 0.37 - 0.055 * reach))

    add(
        41,
        (0.59, 0.61),
        (0.89, 0.87),
        (0.84, 0.80),
        (0.72, 0.74),
        (0.50, 0.62),
        (0.38, 0.47),
        (0.32, 0.33),
    )
    for k in range(16):
        reach = np.sin((k + 0.5) * np.pi / 8)
        add(48 if not k else 52 + k, (0.92 + 0.045 * reach, 0.94 - 0.045 * reach))
    add(49, (0.76, 0.81), (0.62, 0.67), (0.49, 0.53), (0.38, 0.45))

    add(68, (0.31, 0.35), (0.48, 0.41), (0.68, 0.46))
    add(71, *[(0.88, 0.41)] * 5)
    add(76, *[(0.83, 0.48)] * 14)
    add(90, (0.32, 0.37), (0.44, 0.48))
    add(
        92,
        (0.68, 0.74),
        (0.64, 0.62),
        (0.53, 0.58),
        (0.44, 0.49),
        (0.33, 0.31),
        (0.28, 0.29),
        (0.34, 0.32),
        (0.58, 0.42),
    )
    for start, low, high in ((100, 0.20, 0.71), (134, 0.37, 0.98)):
        cycle = [high, high, 0.5 * (low + high), low, low, 0.5 * (low + high)] + [
            high
        ] * 6
        add(start, *zip(cycle, cycle[6:] + cycle[:6]))
    add(112, (0.43, 0.44), (0.38, 0.38), (0.26, 0.26), (0.14, 0.14))
    add(116, (0.63, 0.43), (0.52, 0.38), (0.35, 0.34), (0.23, 0.22))
    add(120, (0.29, 0.34), (0.61, 0.41), (0.19, 0.21))
    add(123, (0.46, 0.45), (0.55, 0.54), (0.36, 0.34), (0.44, 0.45), (0.55, 0.58))
    add(
        128,
        (0.42, 0.45),
        (0.31, 0.37),
        (0.25, 0.23),
        (0.25, 0.26),
        (0.29, 0.32),
        (0.46, 0.51),
    )

    add(
        380,
        (0.38, 0.42),
        (0.40, 0.41),
        (0.41, 0.38),
        (0.43, 0.39),
        (0.41, 0.37),
        (0.38, 0.42),
        (0.41, 0.38),
        (0.41, 0.37),
    )
    add(388, (0.40, 0.56), (0.22, 0.65))
    # Right-hand values here blend from a loose curl to a punching fist.
    add(
        390,
        (0.0, 0.51),
        (0.42, 0.74),
        (0.84, 0.89),
        (1.0, 0.96),
        (1.0, 1.0),
        (0.51, 0.74),
    )
    add(
        396,
        (0.65, 0.39),
        (1.0, 0.52),
        (1.0, 0.46),
        (0.06, 0.34),
        (0.18, 0.30),
        (1.0, 0.40),
        (0.125, 0.32),
        (0.25, 0.29),
    )
    add(404, (0.19, 0.41), (0.78, 0.45))
    add(
        410,
        (0.32, 0.33),
        (0.36, 0.38),
        (0.47, 0.52),
        (0.63, 0.51),
        (0.48, 0.39),
        (0.35, 0.34),
    )
    add(416, *[(0.35, 0.34)] * 7)
    add(423, (0.41, 0.44), (0.29, 0.32), (0.24, 0.25), (0.40, 0.42), (0.31, 0.35))
    add(431, (0.69, 0.67), (0.61, 0.63), (0.45, 0.44), (0.35, 0.36))
    add(436, (0.46, 0.46))
    add(
        437, (0.33, 0.35), (0.49, 0.26), (0.62, 0.63), (0.68, 0.66), (0.46, 0.46), RELAX
    )
    return result


class Gestures:
    def __init__(self, calibration):
        self.fit = calibration
        data = json.loads(Path(__file__).with_name("forest_stow.json").read_bytes())
        self.clips = data["clips"]
        self.lifts, _ = forest_hoist.paths(data)
        self.pose = poses()

    def __call__(self, a, clip, side, times):
        name = clip["name"]
        fit = self.fit[side]
        i = ("Right", "Left").index(side)
        reference = np.deg2rad(fit["bendDegrees"])
        if name in self.clips:
            extras = clip["extras"]
            native = times[game_keys(extras, times)]
            keys, grid, t, _ = forest_hoist.samples(
                self.clips, self.lifts, name, native, times
            )
            values = np.array([self.pose[k][i] for k in keys])
            amount = interpolate(
                values[:, None], "translation", grid, t, extras["loop"]
            ).ravel()
        elif name == "WaitingUpright":
            amount = np.full(len(times), RELAX[i])
        elif side == "Left" and name in (
            "ExtractingArrowUpright",
            "ExtractingArrowCrouched",
        ):
            pose = 71 if name.endswith("Crouched") else 13
            amount = np.full(len(times), self.pose[pose][i])
        else:
            target = {"node": a.names[side + "Curl1"], "path": "rotation"}
            channel = next((c for c in clip["channels"] if c["target"] == target), None)
            if channel is None:
                raise ValueError(f"No {side} grip or gesture for {name}")
            curve = a.get(clip["samplers"][channel["sampler"]]["output"])
            close = Rotation.from_quat(curve).magnitude() / fit["shut"]
            rest = self.pose[71][i] if name == "ExtractingArrowCrouched" else RELAX[i]
            amount = rest + (1 - rest) * close
        if side == "Right" and name == "Hitting":
            relaxed = 0.49 * reference
            closed = np.deg2rad(fit["fistDegrees"])
            pose = relaxed + amount[:, None, None] * (closed - relaxed)
            # Sweep the thumb around the index finger as the knuckles fold.
            # Linear interpolation here cuts through the side of the finger.
            pose[:, 6, 2] += np.deg2rad(22) * 4 * amount * (1 - amount)
            return pose
        pose = amount[:, None, None] * reference
        if side == "Right" and name in ("ThrowingPurse", "Paying"):
            pinch = np.deg2rad(fit["pouchDegrees"])
            pose += smoothstep((amount - 0.49) / 0.51)[:, None, None] * (
                pinch - reference
            )
        return pose
