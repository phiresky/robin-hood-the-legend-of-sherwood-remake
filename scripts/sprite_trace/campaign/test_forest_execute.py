"""Playback checks for Robin's turning finishing strike."""

import os
import unittest
from itertools import pairwise

import numpy as np

import forest_execute as strike
from forest_guard import GUARD
from guard_restore_playback import read_tracks
from leg_posture import orientation
from sprite_clock import game_keys
from test_forest_combat import EquippedMotion
from test_forest_relax import SampledMotion

# Signed shaft directions follow one physical tip around the turn. Where
# a boot hides an end, use the exposed tip and the known length of the pole.
SHAFT = np.array(
    [
        [0.627275, 37.106431, 19.503616, 0.618015, -0.616768, -0.487498],
        [-10.488082, 40.881021, 18.501113, 0.196284, 0.788475, 0.582906],
        [-8.98209, 35.174475, 2.217435, 0.055204, 0.685896, 0.725603],
        [-24.012039, 15.684596, -14.551348, -0.994292, 0.063449, 0.085775],
        [-14.000787, 13.028327, -17.909527, -0.913019, -0.208165, -0.350805],
        [-3.865856, 11.904903, -21.214639, -0.634323, -0.360371, -0.683935],
        [0.048567, 22.588168, -20.293866, -0.392393, -0.625557, -0.674319],
        [3.723377, 43.815638, -19.405896, -0.101438, -0.306693, -0.946388],
        [4.658477, 51.720313, 1.101882, -0.121936, -0.819354, 0.56017],
        [-1.223041, 3.282069, 34.870669, 0.043595, 0.117318, -0.992137],
        [-1.223041, 3.282069, 34.870669, 0.043595, 0.117318, -0.992137],
        [-1.119404, 17.259263, 34.629997, 0.036888, -0.272485, -0.961453],
        [-3.91722, 24.012005, 17.508025, 0.81117, -0.215021, -0.543847],
    ]
)


def passage(ring, start, end):
    """Signed crossings of a bone through the opening of a strung bow.

    A bow can enclose a leg without touching any triangles in a still pose.
    Span the curved bow and its tie with triangles and count the crossings
    so an accidental change of side between poses also fails the test.
    """
    base = ring[:, :1] - start[:, None]
    a = ring[:, 1:-1] - start[:, None]
    b = ring[:, 2:] - start[:, None]
    normal = np.cross(a - base, b - base)

    def dot(x, y):
        return np.einsum("nik,nk->ni", x, y)

    direction = end - start
    denom = dot(normal, direction)
    valid = abs(denom) > 1e-8
    scale = np.where(valid, denom, 1.0)
    u = dot(np.cross(b, base), direction) / scale
    v = dot(np.cross(base, a), direction) / scale
    t = dot(normal, base[:, 0]) / scale
    hit = valid & (u >= 0) & (v >= 0) & (u + v <= 1) & (t > 0) & (t <= 1)
    return (np.sign(denom) * hit).sum(1)


class Controls(unittest.TestCase):
    def test_impact_hold_and_endpoints(self):
        path = strike.path(strike.controls())
        eps = 1e-5
        a, b = strike.IMPACT, strike.HOLD
        x = path([a - eps, a, (a + b) * 0.5, b, b + eps])
        np.testing.assert_array_equal(x[1:4], np.repeat(x[1:2], 3, axis=0))
        np.testing.assert_allclose(x[[0, 4]], x[[1, 3]], atol=1e-7)
        with self.assertRaises(ValueError):
            path([strike.END + 0.1])

    def test_invalid_controls(self):
        for key in ("ticks", "joints", "hands", "axis"):
            with self.subTest(key):
                data = strike.controls()
                if key == "ticks":
                    data["ticks"][-1] -= 0.5
                elif key == "joints":
                    del data["joints"]["LeftArm"]
                elif key == "hands":
                    data["staff"][1][6] = data["staff"][1][7]
                else:
                    data["staff"][1][3:6] = [-v for v in data["staff"][1][3:6]]
                with self.assertRaises(ValueError):
                    strike.path(data)

    def test_passage(self):
        ring = np.array([[[-1, -1, 0], [1, -1, 0], [1, 1, 0], [-1, 1, 0]]] * 3)
        p = np.array([[0, 0.3, -1], [0, 0.3, 1], [0, 2, -1]])
        q = p * [1, 1, -1]
        np.testing.assert_array_equal(passage(ring, p, q), [1, -1, 0])


@unittest.skipUnless(
    os.getenv("FOREST_EXECUTE"), "Set FOREST_EXECUTE to the exported GLB"
)
class Playback(EquippedMotion, SampledMotion, unittest.TestCase):
    variable = "FOREST_EXECUTE"
    previous = "FOREST_BEFORE_EXECUTE"
    actions = tuple(strike.ACTIONS)
    gripping_sides = ("Left", "Right")

    def check_slide(self, name, side, station):
        self.assertLess(float(abs(station).max()), 31, (name, side))

    def test_guard_and_impact(self):
        clip = self.clips[strike.STRIKE]
        strike.check_clock(clip["extras"])
        times, tracks, mode = read_tracks(self.actor, clip)
        self.assertEqual(set(mode.values()), {"LINEAR"})
        keys = game_keys(clip["extras"], times)
        np.testing.assert_array_equal(times[keys], (strike.TICKS / 25).astype("<f4"))
        _, guard, _ = read_tracks(self.actor, self.clips[GUARD])
        self.assertEqual(tracks.keys(), guard.keys())
        for key, values in tracks.items():
            anchor = guard[key][0]
            ends = values[[0, -1]].copy()
            if key[1] == "rotation":
                ends[(ends @ anchor) < 0] *= -1
                self.assertGreater((values[:-1] * values[1:]).sum(1).min(), 0, str(key))
            np.testing.assert_array_equal(
                ends, np.stack([anchor, anchor]), err_msg=str(key)
            )
            hold = values[keys[9] : keys[10] + 1]
            np.testing.assert_array_equal(
                hold, np.repeat(hold[:1], len(hold), axis=0), err_msg=str(key)
            )
        self.check_lines(strike.STRIKE, strike.TICKS[:-1], SHAFT, 0.4)

    def test_turn_and_palm_separation(self):
        w = self.poses[strike.STRIKE]
        a = self.actor.names
        facing = orientation(w[:, a["Hips"]])[:, :, 2]
        yaw = np.unwrap(np.arctan2(facing[:, 0], facing[:, 2]))
        self.assertAlmostEqual(yaw[-1] - yaw[0], -2 * np.pi, places=5)
        hand = w[:, a["LeftGrasp"], :3, 3] - w[:, a["RightGrasp"], :3, 3]
        axis = orientation(w[:, a["Staff"]])[:, :, 1]
        self.assertGreater((hand * axis).sum(1).min() * self.px, 7.5)

    def test_bow_outside_legs(self):
        w = self.poses[strike.STRIKE]
        a = self.actor.names
        bow = w[:, a["Bow"]]
        knot = w[:, a["Top string"]]
        y = np.linspace(-21.42, 21.42, 49)
        limbs = np.c_[0 * y, y, -8.19 * (y / 21.42) ** 2]
        arc = limbs @ bow[:, :3, :3].transpose(0, 2, 1) + self.px * bow[:, None, :3, 3]
        tie = self.px * knot[:, :3, 3] + 63 * knot[:, :3, 1]
        ring = np.concatenate([tie[:, None], arc], axis=1)
        for side in self.gripping_sides:
            nodes = [
                "Spine01",
                "Spine",
                "Hips",
                *(side + k for k in ("UpLeg", "Leg", "Foot", "ToeBase")),
            ]
            points = [self.px * w[:, a[n], :3, 3] for n in nodes]
            crossings = sum(passage(ring, p, q) for p, q in pairwise(points))
            np.testing.assert_array_equal(crossings, 0, err_msg=side)


if __name__ == "__main__":
    unittest.main()
