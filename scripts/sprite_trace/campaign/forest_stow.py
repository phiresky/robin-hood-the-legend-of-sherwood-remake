"""Interpolate forest Robin's fitted locomotion, lifts and gestures.

Identical sprite frames use shared keyed poses. Interpolate the staff relative
to the spine to keep it seated when the torso turns, then convert it to the
scene root for glTF. The quiver already has a joint under the spine. The two
flexible studs must be applied once with forest_wait.pin_mounts before use.
"""

import json
from functools import cached_property
from pathlib import Path

import numpy as np
from scipy.interpolate import PchipInterpolator
from scipy.spatial.transform import Rotation

import forest_hoist
import kneel_contact
import ledge_contact
from cast_export import game_keys
from guard_restore_ik import apply as transform
from guard_restore_ik import exp, transpose, turn, unit
from guard_restore_playback import read_tracks, write_tracks
from halberd import prop_scale
from repair_cast import append_track, validate
from sprite_origin import add_map_origin, add_origin
from sprite_surface import Surfaces
from stock_playback import world_matrices

STAFF_T = ("Staff", "translation")
STAFF_R = ("Staff", "rotation")
STAFF_S = ("Staff", "scale")
MOUNT_T = ("Quiver mount", "translation")
# Cresting a ledge switches between lower and upper sprite anchors. A staff
# on the outside of the wall can extend below the upper one during the climb.
LEDGES = (
    "ClimbingWall",
    "ClimbingLadder",
    "JumpingUpWaitingCrouched",
    "WaitingCrouchedJumpingDown",
)


def clock(extras, times, steps, intervals=()):
    """Retain the original samples even where only one interval is subdivided."""
    times = np.asarray(times, dtype="<f4").ravel()
    if type(steps) is not int or steps < 1:
        raise ValueError("A positive number of steps is required")
    native = times[game_keys(extras, times)]
    frames = len(native) - 1
    end = frames if extras["loop"] else frames - 1
    # The final key of a non-looping action only holds the last visible pose.
    phase = np.interp(times, native, np.arange(frames + 1))
    candidates = np.arange(1, end * steps) / steps
    for i in intervals:
        if not 0 <= i < end:
            raise ValueError(f"No interval after frame {i}")
        candidates = np.union1d(candidates, i + np.arange(1, 16) / 16)
    idx = np.searchsorted(phase, candidates)
    spacing = np.minimum(candidates - phase[idx - 1], phase[idx] - candidates)
    extra = candidates[spacing > 1.0e-4]
    refined = np.sort(
        np.r_[times, np.interp(extra, np.arange(frames + 1), native)]
    ).astype("<f4")
    if not np.all(np.diff(refined) > 0) or not np.array_equal(
        refined[game_keys(extras, refined)], native
    ):
        raise ValueError("Unexpected frame timing after interpolation")
    coordinates = np.interp(refined, native, np.arange(frames + 1))
    return native, refined, coordinates


def interpolate(values, path, native, times, loop):
    """Use a continuous quaternion hemisphere, including across cyclic seams."""
    v = values.astype(float)
    if len(v) == 1:
        return np.repeat(v, len(times), axis=0)
    if path == "rotation":
        if np.max(abs(np.linalg.norm(v, axis=1) - 1.0)) > 0.0005:
            raise ValueError("Non-unit pose quaternion")
        for i in range(1, len(v)):
            if v[i - 1] @ v[i] < 0:
                v[i] *= -1
    if loop:
        sign = -1.0 if path == "rotation" and v[0] @ v[-1] < 0 else 1.0
        t = np.r_[native[-2] - native[-1], native, native[-1] + native[1]]
        v = np.vstack([v[-1] * sign, v, sign * v[:2]])
    else:
        t = native
        v = np.vstack([v, v[-1]])
    curve = PchipInterpolator(t, v)(times)
    if path == "rotation":
        curve = unit(curve)
    return curve


def swing_clear(a, tracks, phase, interval, degrees):
    """Bow the arm outward when a short stride skips the middle swing poses."""
    root = world_matrices(a, tracks)[:, a.names["RightShoulder"], :3, :3]
    middle = (phase > interval) & (phase < interval + 1)
    if not middle.any() or not 0 < degrees < 5:
        raise ValueError("Invalid right arm swing interval or angle")
    # Rotate about the forward axis, expressed in the shoulder frame. The
    # offset and its derivative vanish at both measured endpoints.
    angles = -np.deg2rad(degrees) * np.sin(np.pi * (phase[middle] - interval)) ** 2
    direction = unit(root[middle, 2])
    turn = Rotation.from_rotvec(direction * angles[:, None])
    arm = tracks["RightArm", "rotation"]
    arm[middle] = (turn * Rotation.from_quat(arm[middle])).as_quat()


def spine(a, tracks):
    w = world_matrices(a, tracks)[:, a.names["Spine"]]
    return w[:, :3, 3], transpose(unit(transpose(w[:, :3, :3])))


def local_staff(tracks, base, axes, reference):
    """Choose one roll about the shaft. Opposite detections imply the same line."""
    relative = transpose(axes) @ Rotation.from_quat(tracks[STAFF_R]).as_matrix()
    aim = relative[:, :, 1].copy()
    old = relative[reference]
    current = np.broadcast_to(old[:, 1], aim.shape)
    aim[(aim * current).sum(1) < 0] *= -1
    pose = exp(turn(current, aim)) @ old
    tracks[STAFF_R] = Rotation.from_matrix(pose).as_quat()
    tracks[STAFF_T] = transform(transpose(axes), tracks[STAFF_T] - base)


def unpack(data):
    ids = {int(i): j for j, i in enumerate(data["poses"])}
    matrix = np.asarray(list(data["poses"].values()), float)
    if len(matrix) != len(ids) or not np.isfinite(matrix).all():
        raise ValueError("Invalid stowed poses")
    tracks = {}
    start = 0
    for channel in data["channels"]:
        name, path = channel.rsplit(" ", 1)
        size = {"rotation": 4, "translation": 3}[path]
        tracks[name, path] = matrix[:, start : start + size]
        start += size
    if len(tracks) != len(data["channels"]) or matrix.shape != (len(ids), start):
        raise ValueError("Unexpected stowed pose dimensions")
    return ids, tracks


def offsets(changes, phase):
    """Sparse local corrections in pixels to clear the body between keys."""
    points = np.asarray(changes, float)
    if (
        points.ndim != 2
        or points.shape[1] != 7
        or not np.isfinite(points).all()
        or np.any(np.diff(points[:, 0]) <= 0)
        or points[0, 0] != 0
        or points[-1, 0] != phase[-1]
    ):
        raise ValueError("Invalid clearance knots")
    return PchipInterpolator(points[:, 0], points[:, 1:])(phase)


def ledge_origin(fit, extras, times, px):
    """The sprite's origin changes at the event while the hands stay put."""
    if "ledge" not in fit:
        return None
    split, before, after = fit["ledge"]
    delta = np.asarray([before, after], float)
    if (
        type(split) is not int
        or split != extras["actionDone"]
        or not 0 < split < len(extras["frames"])
        or extras["loop"]
        or delta.shape != (2, 3)
        or not np.isfinite(delta).all()
    ):
        raise ValueError("Unexpected ledge transition")
    change = game_keys(extras, times)[split]
    return np.where((np.arange(len(times)) < change)[:, None], delta[0], delta[1]) / px


class Stowed:
    def __init__(self, a, data=None):
        self.actor = a
        self.px = prop_scale(a, "RobinHood")
        if data is None:
            data = json.loads(Path(__file__).with_suffix(".json").read_bytes())
        self.clips = data["clips"]
        self.offsets = data["offsets"]
        self.ids, self.tracks = unpack(data)
        self.suspended = set(data.get("suspended", ()))
        self.lifts, paired = forest_hoist.paths(data)
        self.landings = {
            int(key): np.asarray(yz, float) / self.px
            for key, yz in data.get("landings", {}).items()
        }
        if (
            self.suspended & self.landings.keys()
            or (self.suspended | self.landings.keys()) - self.ids.keys()
        ):
            raise ValueError("Invalid floor pose selection")
        base, axes = spine(a, self.tracks)
        local_staff(self.tracks, base, axes, self.ids[data["idle"]])
        # Pose measurements use the game's anchor. Put planted boots on the
        # floor for 3D playback and retain the anchor for sprite projection.
        self.origin = np.zeros((len(self.ids), 3))
        for key, value in data.get("origin", {}).items():
            index = self.ids[int(key)]
            if int(key) in paired:
                # The carrier and passenger share one map position. Their
                # bodies also need room along the other two axes in 3D.
                delta = np.asarray(value, float)
                if (
                    delta.shape != (3,)
                    or not np.isfinite(delta).all()
                    or np.linalg.norm(delta) > 12
                ):
                    raise ValueError(f"Unexpected passenger offset for {key}")
                self.origin[index] = delta / self.px
            else:
                if not np.isscalar(value) or not np.isfinite(value) or abs(value) > 4:
                    raise ValueError(f"Unexpected floor offset for {key}")
                self.origin[index, 1] = value / self.px
        self.tracks["Hips", "translation"] += self.origin * 100

    @cached_property
    def supports(self):
        a = self.actor
        bind = a.transforms()
        limbs = {s: kneel_contact.leg(a, bind, s) for s in kneel_contact.SIDES}
        return bind, limbs, list(kneel_contact.hand_patches(a))

    def samples(self, name, native, refined):
        keys, grid, t, frame = forest_hoist.samples(
            self.clips, self.lifts, name, native, refined
        )
        return [self.ids[i] for i in keys], grid, t, frame

    def registration(self, name, extras, times):
        fit = self.clips[name]
        native = times[game_keys(extras, times)]
        ids, grid, t, frame = self.samples(name, native, times)
        origins = self.origin[ids]
        if not origins.any() and frame is None:
            return None
        curve = interpolate(origins, "translation", grid, t, fit["loop"])
        if frame is not None:
            curve += self.lifts[name].arc(frame) / self.px
        return validate(curve, "translation", len(times) - 1, fit["loop"])

    def solve(self, name, extras, times, steps=4):
        fit = self.clips[name]
        if (
            fit["wait"] != [f[0] for f in extras["frames"]]
            or len(fit["keys"]) != len(fit["wait"])
            or fit["loop"] != extras["loop"]
        ):
            raise ValueError(f"{name} has a different frame layout")
        # A sleeve or a boot can cross the staff in one fast turn. Spend
        # extra samples only where the exported linear motion needs them.
        close = {int(row[0]) for row in self.offsets.get(name, ()) if any(row[1:])}
        close.update(fit.get("dense", ()))
        hold = fit.get("handhold")
        if hold is not None:
            _, _, before, after = ledge_contact.span(hold, len(fit["keys"]))
            close.add(min(before, after))
        native, refined, phase = clock(extras, times, steps, sorted(close))
        ids, grid, t, frame = self.samples(name, native, refined)
        loop = fit["loop"]
        anchor = ledge_origin(fit, extras, native, self.px)
        tr = {}
        for key, values in self.tracks.items():
            poses = values[ids]
            if anchor is not None and key == ("Hips", "translation"):
                # Interpolate in a common space or the root shoots through
                # the entire wall between the two adjacent sprite keys.
                poses += 100 * anchor[:-1]
            tr[key] = interpolate(poses, key[1], grid, t, loop)
        if frame is not None:
            self.lifts[name].adjust(self.actor, tr, frame, self.px)
        if "swing" in fit:
            swing_clear(self.actor, tr, phase, *fit["swing"])
        if hold is not None:
            ledge_contact.refine(
                self.actor,
                tr,
                self.px,
                game_keys(extras, refined),
                refined,
                phase,
                hold,
            )
        if name in self.offsets:
            delta = offsets(self.offsets[name], phase)
            tr[STAFF_T] += delta[:, :3] / self.px
            tr[MOUNT_T] += delta[:, 3:] * 100 / self.px
        base, axes = spine(self.actor, tr)
        rot = axes @ Rotation.from_quat(tr[STAFF_R]).as_matrix()
        position = base + transform(axes, tr[STAFF_T])
        if not any(w in name for w in LEDGES):
            y = rot[:, 1, 1]
            lowest = (
                position[:, 1] * self.px
                - 36.54 * abs(y)
                - 0.819 * np.sqrt(np.maximum(0.0, 1 - y * y))
            )
            # Slide along the shaft first. A nearly horizontal staff also
            # needs a small vertical correction when its owner is lifted.
            lift = np.maximum(0.0, 0.09 - lowest)
            move = lift * np.sign(y) / np.maximum(0.32, abs(y))
            position += rot[:, :, 1] * move[:, None] / self.px
            position[:, 1] += (lift - y * move) / self.px
        tr[STAFF_T] = position
        tr[STAFF_R] = Rotation.from_matrix(rot).as_quat()
        tr[STAFF_S] = np.ones_like(position)
        if fit.get("ground"):
            refined, tr = kneel_contact.refine(
                self.actor,
                *self.supports,
                tr,
                self.px,
                {k: "LINEAR" for k in tr},
                refined,
                game_keys(extras, refined),
            )
        return refined, {
            key: validate(v, key[1], len(refined) - 1, loop) for key, v in tr.items()
        }

    def apply(self, doc, binary, steps=4):
        clips = {c["name"]: c for c in doc["animations"]}
        marker = map_marker = None
        surfaces = Surfaces()
        for name in self.clips:
            clip = clips[name]
            times, old, _ = read_tracks(self.actor, clip)
            refined, tracks = self.solve(name, clip["extras"], times, steps)
            if set(old) - set(tracks):
                raise ValueError(f"{name} has unexpected channels")
            if len(refined) == len(times):
                for (node, path), v in tracks.items():
                    append_track(doc, binary, clip, (self.actor.names[node], path), v)
            else:
                write_tracks(self.actor, doc, binary, clip, times, old, refined, tracks)
            origin = self.registration(name, clip["extras"], refined)
            anchor = ledge_origin(self.clips[name], clip["extras"], refined, self.px)
            keys = self.clips[name]["keys"]
            floor = [k not in self.suspended for k in keys]
            edges = [self.landings.get(k) for k in keys]
            surface = not all(floor) or any(p is not None for p in edges)
            if marker is None and (origin is not None or anchor is not None or surface):
                marker = add_origin(doc)
            if surface:
                surfaces.add(doc, binary, marker, clip, refined, floor, edges)
            if origin is not None:
                append_track(doc, binary, clip, (marker, "translation"), origin)
            if anchor is not None:
                if map_marker is None:
                    map_marker = add_map_origin(doc, marker)
                values = validate(anchor, "translation", len(refined) - 1, False)
                append_track(doc, binary, clip, (map_marker, "translation"), values)
                clip["samplers"][-1]["interpolation"] = "STEP"
