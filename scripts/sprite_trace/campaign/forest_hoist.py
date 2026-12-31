"""Sample a shared lift, shoulder rest and set-down for a carried passenger."""

import numpy as np
from scipy.interpolate import PchipInterpolator
from scipy.spatial.transform import Rotation

from leg_posture import orientation


def bounded(samples, bound):
    return np.isfinite(samples).all() and (np.abs(samples) <= bound).all()


def paths(data):
    """Share one definition across the root, limbs, fingers and registration."""
    lifts = {}
    paired = set()
    suspended = set(data.get("suspended", ()))
    for who, controls in data.get("lifts", {}).items():
        path = Lift(who, controls, data["clips"])
        if (
            not suspended.issuperset(path.keys)
            or paired.intersection(path.keys)
            or any(name in data["offsets"] for name in path.names)
        ):
            raise ValueError(f"Conflicting lift controls for {who}")
        lifts.update(dict.fromkeys(path.names, path))
        paired.update(path.keys)
    if paired - set(map(int, data.get("origin", {}))):
        raise ValueError("Missing paired passenger registration")
    return lifts, paired


def samples(clips, lifts, name, native, refined):
    lift = lifts.get(name)
    if lift is None:
        return clips[name]["keys"], native, refined, None
    phase = np.interp(refined, native, np.arange(len(native)))
    frame, t = lift.sample(name, phase)
    return lift.keys, lift.ticks, t, frame


class Lift:
    """Parameterize both directions by the same measured poses and pickup clock."""

    def __init__(self, who, controls, clips):
        self.up = "BeingLifted" + who
        self.hold = "BeingCarried" + who
        self.down = "BeingDropped" + who
        self.names = (self.up, self.hold, self.down)
        pickup, hold, drop = (clips[name] for name in self.names)
        self.keys = pickup["keys"]
        end = self.end = len(self.keys) - 1
        if (
            end < 1
            or any(c["loop"] for c in (pickup, hold, drop))
            or hold["keys"] != [self.keys[-1]]
            or drop["keys"] != self.keys[::-1]
            or len(pickup["wait"]) != len(self.keys)
            or np.any(np.asarray(pickup["wait"]) < 0)
            or drop["wait"] != pickup["wait"][::-1]
            or len(hold["wait"]) != 1
        ):
            raise ValueError(f"Inconsistent paired lift for {who}")
        self.ticks = np.r_[0, np.cumsum(np.asarray(pickup["wait"]) + 1)]

        # The passenger pivots up over the carrier. Clearance offsets have
        # to vanish at each native pose, including the shoulder rest.
        arc = np.asarray(controls["arc"], float)
        if (
            arc.ndim != 2
            or arc.shape[1] != 3
            or len(arc) <= end
            or (len(arc) - 1) % end
            or not bounded(arc, 12)
            or arc[:: (len(arc) - 1) // end].any()
        ):
            raise ValueError(f"Invalid passenger path for {who}")
        self.arc = PchipInterpolator(np.linspace(0, end, len(arc)), arc)
        # Clear the ground and the passenger's own gear in the first turn.
        gear = np.asarray(controls["gear"], float)
        if (
            gear.ndim != 2
            or gear.shape[1] != 3
            or len(gear) < 2
            or not bounded(gear, 4)
            or np.any(np.diff(gear[:, 0]) <= 0)
            or gear[0, 0] != 0
            or gear[-1, 0] != 1
            or gear[[0, -1], 1:].any()
        ):
            raise ValueError(f"Invalid gear path for {who}")
        self.gear = PchipInterpolator(gear[:, 0], gear[:, 1:])
        self.knee = None
        if "knee" in controls:
            angles = np.asarray(controls["knee"], float)
            if (
                angles.ndim != 1
                or len(angles) < 3
                or not bounded(angles, 25)
                or angles[[0, -1]].any()
            ):
                raise ValueError(f"Invalid knee clearance for {who}")
            self.knee = PchipInterpolator(
                np.linspace(0, 1, len(angles)), np.deg2rad(angles)
            )

    def sample(self, name, phase):
        # The last interval is a hold. Reversing raw elapsed time would
        # start with this hold and move the set-down off the carrier's beat.
        frame = np.minimum(phase, self.end)
        if name == self.down:
            frame = self.end - frame
        elif name == self.hold:
            frame = np.full_like(frame, self.end)
        elif name != self.up:
            raise ValueError(f"Unknown passenger clip {name}")
        return frame, np.interp(frame, np.arange(len(self.ticks)), self.ticks)

    def adjust(self, actor, tracks, frame, px):
        tracks["Hips", "translation"] += self.arc(frame) * (100 / px)
        t = np.minimum(frame, 1.0)
        bind = actor.transforms()
        if self.knee is not None:
            k = "RightLeg", "rotation"
            axis = -orientation(bind[actor.names[k[0]]])[0]
            turn = Rotation.from_rotvec(self.knee(t)[:, None] * axis)
            tracks[k] = (Rotation.from_quat(tracks[k]) * turn).as_quat()
        back = -orientation(bind[actor.names["Spine"]])[2]
        staff, quiver = self.gear(t).T / px
        tracks["Staff", "translation"] += staff[:, None] * back
        tracks["Quiver mount", "translation"] += quiver[:, None] * back * 100
