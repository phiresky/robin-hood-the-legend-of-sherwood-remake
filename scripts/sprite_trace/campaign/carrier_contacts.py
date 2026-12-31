"""Audit exported pairs at the original clocks, all extra keys and midpoints."""

import argparse
from pathlib import Path

import numpy as np
from scipy.spatial import cKDTree
from scipy.spatial.transform import Rotation, Slerp

from carrier_hoist import ACTIONS, HOLD, LOWER, RAISE, WALK
from carrier_stride import Stride
from carryfit import subset
from forest_sling import quiver
from guard_restore_playback import read_tracks
from halberd import prop_scale
from hand_intersections import HandClearance, hand_mask
from leg_posture import orientation
from merry_restore_playback import grip
from mesh_contacts import intersects
from skin import skin_frames, skin_rows
from sling_clearance import prop
from sprite_clock import game_keys
from stock_playback import world_matrices

# Both actors use one map position. The passenger faces four of the sixteen
# directions behind the carrier. Convert passenger rows to the carrier frame.
QUARTER = np.array([[0.0, 0.0, -1.0], [0.0, 1.0, 0.0], [1.0, 0.0, 0.0]])
PASSENGER = {
    RAISE: "BeingLifted",
    HOLD: "BeingCarried",
    WALK: "BeingCarried",
    LOWER: "BeingDropped",
}


def common_clock(action, a, b):
    """Only the carrier progresses through the walking cycle."""
    if action in (HOLD, WALK):
        if len(b) != 2:
            raise ValueError("Expected one resting passenger pose")
        times = a
    else:
        if a[0] != b[0] or a[-1] != b[-1]:
            raise ValueError("Different pickup or release durations")
        times = np.union1d(a, b)
    return np.sort(np.r_[times, (times[1:] + times[:-1]) * 0.5])


def evaluate(actor, source, times):
    t, tracks, modes = source
    result = {}
    for key, v in tracks.items():
        if modes[key] == "STEP":
            result[key] = v[np.searchsorted(t, times, side="right") - 1]
        elif modes[key] != "LINEAR":
            raise ValueError(f"Unknown interpolation for {key}")
        elif key[1] == "rotation":
            result[key] = Slerp(t, Rotation.from_quat(v))(times).as_quat()
        else:
            result[key] = np.column_stack([np.interp(times, t, u) for u in v.T])
    return world_matrices(actor, result)


class Pair:
    def __init__(self, path, passenger):
        self.name = path.stem
        self.suffix = {"MerryManC": "PeasantC", "LittleJohn": "LittleJohn"}[self.name]
        self.actor, carriers = subset(path, ())
        self.other, passengers = subset(passenger, ())
        self.clips = {c["name"]: c for c in carriers["animations"]}
        self.paired = {c["name"]: c for c in passengers["animations"]}
        self.px = prop_scale(self.actor, self.name)
        self.unit = prop_scale(self.other, "RobinHood")
        self.boots = Stride(self.actor, self.px)
        self.gloves = {
            s: HandClearance(self.actor, s, forearm=True) for s in ("Left", "Right")
        }
        self.rows = skin_rows(self.actor, np.arange(len(self.actor.v)))
        self.passenger_rows = skin_rows(self.other, np.arange(len(self.other.v)))
        self.equipment = "Club" if self.name == "MerryManC" else "Staff"
        self.body = self.actor.faces
        if self.equipment == "Club":
            fingers = hand_mask(self.actor, "Right")
            self.body = self.body[~fingers[self.body].any(1)]

    def samples(self, action):
        c = self.clips[action]
        p = self.paired[PASSENGER[action] + self.suffix]
        a = read_tracks(self.actor, c)
        b = read_tracks(self.other, p)
        nk = a[0][game_keys(c["extras"], a[0])]
        pk = b[0][game_keys(p["extras"], b[0])]
        if action in (RAISE, LOWER) and not np.array_equal(nk, pk):
            raise ValueError("Mismatched paired frame boundaries")
        times = common_clock(action, a[0], b[0])
        stationary = action in (HOLD, WALK)
        targets = np.zeros_like(times) if stationary else times
        return (
            times,
            np.isin(times, nk),
            evaluate(self.actor, a, times),
            evaluate(self.other, b, targets),
        )

    def unsupported(self, skin, passenger):
        """Check contact on the original poses, allowing for the vertex spacing."""
        target = cKDTree(passenger @ QUARTER)
        for side, glove in self.gloves.items():
            if self.equipment == "Club" and side == "Right":
                continue
            d, _ = target.query(skin[glove.vertices], distance_upper_bound=0.75)
            if not np.isfinite(d).any():
                yield f"{side} hand and forearm off passenger"

    def collision(self, m, skin, w, passenger):
        for side, glove in self.gloves.items():
            if glove.first(skin, m) is not None:
                return f"{side} hand or forearm against carrier"
        gear = prop(self.actor, m, self.equipment, self.px)
        frame = orientation(m[self.actor.names[self.equipment]])
        if intersects(*gear, frame, skin, self.body):
            return "equipment against carrier"
        target = passenger @ QUARTER
        if intersects(*gear, frame, target, self.other.faces):
            return "equipment against passenger"
        if intersects(skin, self.actor.faces, np.eye(3), target, self.other.faces):
            return "body against passenger"
        for name, (v, f) in (
            ("staff", prop(self.other, w, "Staff", self.unit)),
            ("quiver", quiver(self.other, w, self.unit)),
        ):
            v = v @ QUARTER
            if intersects(v, f, np.eye(3), skin, self.actor.faces):
                return f"passenger {name} against carrier"
            if intersects(v, f, np.eye(3), *gear):
                return f"passenger {name} against equipment"
        return None

    def audit(self, action):
        times, native, world, other = self.samples(action)
        failures = []
        soles = self.boots.soles(world)[:, :, 1].min(1)
        for k in np.flatnonzero((soles < -0.01) | (soles > 0.1)):
            failures.append((times[k], f"boot height {soles[k]:.3f}"))
        if self.equipment == "Club":
            palm, axis = grip(self.actor, self.px, world, self.name, "Right")
            club = world[:, self.actor.names["Club"]]
            error = np.linalg.norm(club[:, :3, 3] * self.px - palm, axis=1)
            angle = np.linalg.norm(orientation(club)[:, :, 1] - axis, axis=1)
            for k in np.flatnonzero((error > 0.025) | (angle > 0.01)):
                failures.append((times[k], "club grip"))
        carrier = skin_frames(self.actor, world, self.px, self.rows)
        passenger = skin_frames(self.other, other, self.unit, self.passenger_rows)
        for t, key, m, v, w, p in zip(
            times, native, world, carrier, other, passenger, strict=True
        ):
            issue = self.collision(m, v, w, p)
            if issue:
                failures.append((t, issue))
            if key:
                failures.extend((t, reason) for reason in self.unsupported(v, p))
        return len(times), failures


def verify(carrier, passenger):
    pair = Pair(carrier, passenger)
    failures = []
    for action in ACTIONS:
        count, issues = pair.audit(action)
        print(f"{action}  {len(issues)} issues in {count} samples", flush=True)
        for t, issue in issues:
            failures.append(f"{action} at {t:.6f}s  {issue}")
    if failures:
        raise ValueError("\n".join(failures))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("carrier", type=Path)
    parser.add_argument("passenger", type=Path)
    verify(**vars(parser.parse_args()))
