"""Check the two-hand catch, steel path and shared transitions at game scale."""

import os
import unittest
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

from carryfit import subset
from guard_restore_playback import read_tracks
from halberd import prop_scale
from hand_intersections import HandClearance
from leg_posture import orientation
from mesh_contacts import first_pair
from repair_cast import tracks_for
from skin import skin_frames, skin_rows
from sling_clearance import prop
from sprite_clock import game_keys
from stock_playback import sample_tracks, world_matrices
from test_town_stance import check_gear
from town_pose import GEAR, ORIGIN
from town_sweeps import (
    ACTIONS,
    CLOCKS,
    GRIP,
    GUARD,
    ROUND,
    SIDE,
    TWINS,
    check_clock,
    load,
    samples,
)

# Grip and tip in sprite pixels, triangulated independently from all 16
# views of each drawing. The short cuts change the step under the blade.
LINES = (
    [
        [-3.68, 30.15, 21.42, -5.42, 46.78, 41.62],
        [-15.2, 34.79, 16.74, -21, 59.89, 21.66],
        [-23.4, 39.44, 4.02, -16.75, 64.23, -1.33],
        [-24.41, 42.78, -1.4, -10.46, 63.69, -8.87],
        [-19.25, 35.29, 17.57, -26.83, 60.27, 15.08],
        [-1.25, 22.17, 22.91, -4.64, 33.14, 46.48],
        [19.28, 30.52, 9.4, 33.47, 39.09, 29.72],
        [18.69, 38.12, -4.42, 41.36, 48.42, 3.79],
        [22.72, 37.9, 3.79, 37.8, 51.08, 20.72],
        [14.7, 32.78, 19.84, 16.35, 49.69, 39.81],
    ],
    [
        [-3.68, 30.14, 21.4, -5.41, 46.76, 41.6],
        [12.69, 29.21, 18.27, 28.85, 47.41, 28.04],
        [22.18, 31.69, 4.08, 34.35, 51.14, -8.62],
        [20.25, 33.97, -7.47, 14.19, 48.07, -28.73],
        [14.55, 24.55, 12.25, 31.98, 24.39, -7.34],
        [-3.46, 29.67, 23.6, 8, 30.79, 47.16],
        [-11.09, 35.87, 12.45, -11.73, 59.09, 24.61],
        [-12.75, 42.1, 0.37, -3.2, 62.7, -12.74],
        [-15.79, 38.47, 4.17, -16.28, 64.03, -1.64],
        [-13.14, 33.11, 14.85, -20.46, 56.8, 23.36],
    ],
)


class Paths(unittest.TestCase):
    def test_native_poses_and_returns(self):
        _, routes = load()
        native = {}
        for name, route in routes.items():
            ticks, rows = samples(name, route)
            ids = np.searchsorted(ticks, CLOCKS[name])
            np.testing.assert_array_equal(ticks[ids], CLOCKS[name])
            native[name] = rows[ids]
            self.assertTrue(np.all(np.diff(ticks) > 0))
            self.assertTrue(np.isfinite(rows).all())
        guard = native[GUARD]
        np.testing.assert_allclose(guard, guard[::-1], atol=1e-8)
        for sweep, cut in zip(ROUND, SIDE, strict=True):
            np.testing.assert_allclose(
                native[sweep][[0, -1]], guard[[0, -1]], atol=1e-8
            )
            np.testing.assert_allclose(
                native[cut][[0, 1, 2, 3, 5, 6]],
                native[sweep][[1, 2, 3, 4, 9, 10]],
                atol=1e-8,
            )
            self.assertFalse(np.allclose(native[cut][4], native[sweep][5]))


def hands(actor):
    dominant = actor.j[np.arange(len(actor.v)), actor.w.argmax(1)]
    tags = np.array([actor.nodes[n].name for n in actor.ids])[dominant]
    return [
        (tags == side + "Hand") | np.char.startswith(tags, side + "Curl")
        for side in ("Left", "Right")
    ]


@unittest.skipUnless(os.getenv("TOWN_SWEEPS"), "Set TOWN_SWEEPS to the fitted bank")
class Export(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        actor, doc = subset(Path(os.environ["TOWN_SWEEPS"]), tuple(ACTIONS))
        cls.actor = actor
        cls.px = prop_scale(actor, "RobinTown")
        cls.clips = {c["name"]: c for c in doc["animations"]}
        cls.motion = {}
        cls.steps = int(os.getenv("TOWN_SAMPLES", "2"))
        for c in actor.a.animations:
            if c.name in ACTIONS and c.name not in TWINS:
                tr = sample_tracks(actor, c, tracks_for(actor, c), cls.steps)
                cls.motion[c.name] = world_matrices(actor, tr)

    def keys(self, name):
        c = self.clips[name]
        times, _, _ = read_tracks(self.actor, c)
        return game_keys(c["extras"], times) * self.steps

    def test_clocks_and_shared_tracks(self):
        for name in ACTIONS:
            clip = self.clips[name]
            check_clock(name, clip["extras"])
            times, _, _ = read_tracks(self.actor, clip)
            np.testing.assert_array_equal(
                times[game_keys(clip["extras"], times)],
                (CLOCKS[name] / 25).astype("<f4"),
            )
            if name in TWINS:
                original = self.clips[TWINS[name]]
                self.assertEqual(clip["channels"], original["channels"])
                self.assertEqual(clip["samplers"], original["samplers"])
        guard = self.motion[GUARD][0]
        for name, world in self.motion.items():
            np.testing.assert_allclose(world[-1], guard, atol=1e-5, err_msg=name)
            if name in ROUND:
                np.testing.assert_allclose(world[0], guard, atol=1e-5)

    def test_blade_trace(self):
        for side, both in enumerate(zip(ROUND, SIDE, strict=True)):
            for name in both:
                w = self.motion[name][self.keys(name)[:-1]]
                blade = w[:, self.actor.names["Sword"]]
                origin = w[:, self.actor.names[ORIGIN], :3, 3]
                grip = (blade[:, :3, 3] - origin) * self.px
                tip = grip + 26.22 * orientation(blade)[:, :, 1]
                target = np.array(LINES[side])
                if name in SIDE:
                    target = target[[1, 2, 3, 4, 5, 9]]
                for actual, expected, limit in (
                    (grip, target[:, :3], 1.8),
                    (tip, target[:, 3:], 1.25),
                ):
                    error = np.linalg.norm(actual - expected, axis=1)
                    self.assertLess(error.max(), limit, (name, error))

    def test_socket_and_offhand(self):
        for name, w in self.motion.items():
            check_gear(self, self.actor, w, self.px, drawn=True, tolerance=0.1)
            sword = w[:, self.actor.names["Sword"]]
            axis = orientation(sword)[:, :, 1]
            for side, position in (("Right", GRIP), ("Left", -3.63)):
                point = w[:, self.actor.names[side + "Grasp"], :3, 3]
                offset = (point - sword[:, :3, 3]) * self.px
                error = np.linalg.norm(offset - axis * position, axis=1)
                if side == "Right":
                    self.assertLess(error.max(), 0.1, (name, error.max()))
                elif name in (ROUND[1], SIDE[1]):
                    start, end = (3, 7) if name in ROUND else (2, 4)
                    x, y = self.keys(name)[[start, end]]
                    self.assertLess(error[x : y + 1].max(), 0.55, name)

    def test_swing_smoothness(self):
        # A grip can stay on the pommel while an elbow snaps back and forth.
        # Check the local arm rotations between adjacent stored samples.
        for name in (*SIDE, *ROUND):
            _, tr, _ = read_tracks(self.actor, self.clips[name])
            for side in ("Left", "Right"):
                for part in ("Shoulder", "Arm", "ForeArm", "Hand"):
                    bone = side + part
                    q = Rotation.from_quat(tr[bone, "rotation"])
                    step = (q[:-1].inv() * q[1:]).as_rotvec(degrees=True)
                    peak = np.linalg.norm(step, axis=1).max()
                    change = np.linalg.norm(np.diff(step, axis=0), axis=1).max()
                    self.assertLess(peak, 13, (name, bone, peak))
                    self.assertLess(change, 7, (name, bone, change))

    def test_moving_clearance(self):
        a = self.actor
        px = self.px
        skin = skin_rows(a, np.arange(len(a.v)))
        left, right = hands(a)
        body = a.faces[~(left | right)[a.faces].any(1)]
        left_fingers = a.faces[left[a.faces].all(1)]
        right_fingers = a.faces[right[a.faces].all(1)]
        gloves = [HandClearance(a, s, forearm=True) for s in ("Left", "Right")]
        for name, world in self.motion.items():
            with self.subTest(name=name):
                begin, end = -1, -1
                if name in (ROUND[1], SIDE[1]):
                    bounds = [3, 7] if name == ROUND[1] else [2, 4]
                    begin, end = self.keys(name)[bounds]
                for i, (w, v) in enumerate(
                    zip(world, skin_frames(a, world, px, skin), strict=True)
                ):
                    for glove in gloves:
                        self.assertIsNone(glove.first(v, w), (name, i, "forearm"))
                    self.assertLess(abs(v[:, 1].min()), 0.095, (name, i, "ground"))
                    seen = {}
                    for part in GEAR:
                        u, f = prop(a, w, part, px)
                        basis = w[a.names[part], :3, :3]
                        self.assertGreater(u[:, 1].min(), 0, (name, i, part))
                        self.assertIsNone(
                            first_pair(
                                u, f, basis, v, body if part == "Sword" else a.faces
                            ),
                            (name, i, part, "body"),
                        )
                        if part == "Sword":
                            self.assertIsNotNone(
                                first_pair(u, f, basis, v, right_fingers),
                                (name, i, "right hand lost the hilt"),
                            )
                            if begin <= i <= end:
                                self.assertIsNotNone(
                                    first_pair(u, f, basis, v, left_fingers),
                                    (name, i, "left hand lost the pommel"),
                                )
                            origin = w[a.names[part], :3, 3] * px
                            height = (u - origin) @ basis[:, 1]
                            edge = f[(height[f] > 3.1).all(1)]
                            self.assertIsNone(
                                first_pair(u, edge, basis, v, a.faces),
                                (name, i, "guard or blade"),
                            )
                        for other, mesh in seen.items():
                            if part.endswith("string") and (
                                other.endswith("string") or other == "Bow"
                            ):
                                continue
                            self.assertIsNone(
                                first_pair(u, f, basis, *mesh), (name, i, part, other)
                            )
                        seen[part] = u, f
