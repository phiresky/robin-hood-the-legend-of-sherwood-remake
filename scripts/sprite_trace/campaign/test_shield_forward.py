"""Check both forward falls, the hand opening and the loose blade in the exported GLB."""

import os
import unittest
from pathlib import Path

import numpy as np

import shield_forward as forward
from carryfit import subset
from guard_restore_playback import read_tracks
from halberd import prop_scale
from leg_posture import orientation
from sling_clearance import prop
from test_greatsword_falls import check_other_clips, samples
from test_shield_falls import check_handles, check_mesh, check_traced

# Triangulated shield face center, up, normal and scabbard tip in sprite pixels.
# Both actions use the same seven drawings after the first pose.
TARGETS = [
    [
        [10.54343, 28.58495, 10.73946],
        [-0.08274, 0.94724, -0.30966],
        [0.91713, 0.19395, 0.34823],
        [14.86708, 3.71951, 5.34872],
    ],
    [
        [8.99429, 27.1386, 7.96115],
        [0.11014, 0.81172, -0.57356],
        [0.92208, 0.13196, 0.36382],
        [18.44012, 1.14782, 2.91473],
    ],
    [
        [9.19493, 18.81964, 7.86801],
        [0.10333, 0.97128, -0.21434],
        [0.93858, -0.02388, 0.34424],
        [17.87413, -1.18023, -10.71513],
    ],
    [
        [11.95282, 20.1832, 6.29412],
        [-0.19396, 0.9634, -0.18502],
        [0.9495, 0.23178, 0.21148],
        [17.08676, -1.1456, -11.32662],
    ],
    [
        [14.04807, 21.29206, 4.387],
        [-0.47089, 0.87649, -0.10015],
        [0.87396, 0.47896, 0.08248],
        [15.56681, -1.496, -12.52265],
    ],
    [
        [17.04782, 17.40382, 11.64666],
        [-0.75899, 0.64405, 0.09558],
        [0.65061, 0.75593, 0.07264],
        [15.23877, -0.69202, -18.96218],
    ],
    [
        [18.15336, 6.42847, 18.73594],
        [-0.88639, 0.4548, 0.08646],
        [0.46289, 0.87363, 0.15003],
        [16.82889, 1.14626, -21.48862],
    ],
    [
        [10.58891, 4.65312, 27.25786],
        [-0.65601, 0.43227, -0.6187],
        [0.41666, 0.89093, 0.18068],
        [16.71036, -0.82486, -20.67193],
    ],
]
ARMED_OPENING = [
    [10.5356, 28.58238, 10.75055],
    [-0.08025, 0.94691, -0.31132],
    [0.9207, 0.19009, 0.34084],
    [14.22358, 5.88384, -2.11873],
]
POINT = [6.41785, 49.7809, 12.78665]


class Controls(unittest.TestCase):
    def test_common_landing(self):
        curves = forward.curves(forward.controls())
        ticks = np.arange(19, 39) / 2
        np.testing.assert_allclose(
            curves[forward.DRAWN](ticks), curves[forward.UPRIGHT](ticks), atol=1.0e-10
        )

    def test_no_discontinuities(self):
        data = forward.controls()
        for row in data[forward.DRAWN]["shield"]:
            row[3:] = [-x for x in row[3:]]
        with self.assertRaises(ValueError):
            forward.curves(data)
        for drop in (data["drop"][:2], np.zeros((3, 7)), np.full((3, 7), np.nan)):
            with self.assertRaises(ValueError):
                forward.sword(np.array([0.0]), drop, 32.0)

    def test_opening(self):
        finger, thumb, palm = forward.fingers(np.arange(0.0, 6.01, 0.1)).T
        for a in (finger, thumb, palm):
            self.assertEqual(a[0], 1.0)
            self.assertEqual(a[-1], 0.0)
            self.assertTrue(np.all(np.diff(a) <= 0.0))
        self.assertEqual(finger[30], 0.0)
        self.assertEqual(thumb[30], 1.0)
        self.assertEqual(palm[30], 1.0)


@unittest.skipUnless(
    os.getenv("SHIELD_FORWARD"), "Set SHIELD_FORWARD to the Soldier A forward falls"
)
class Export(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.actor, cls.doc = subset(
            Path(os.environ["SHIELD_FORWARD"]), tuple(forward.ACTIONS)
        )
        cls.clips = {c["name"]: c for c in cls.doc["animations"]}
        cls.px = prop_scale(cls.actor, "Soldier A00")
        cls.samples = {
            name: samples(
                cls.actor, cls.clips[name], int(os.getenv("SHIELD_STEPS", "1"))
            )
            for name in forward.ACTIONS
        }

    @unittest.skipUnless(os.getenv("SHIELD_RISE"), "Set SHIELD_RISE for comparison")
    def test_unrelated_clips(self):
        check_other_clips(
            self, Path(os.environ["SHIELD_RISE"]), self.actor, self.doc, forward.ACTIONS
        )

    def test_landings(self):
        for fall, rest in (
            (forward.UPRIGHT, forward.REST),
            (forward.DRAWN, forward.ARMED),
        ):
            _, before, _ = read_tracks(self.actor, self.clips[fall])
            _, after, _ = read_tracks(self.actor, self.clips[rest])
            self.assertEqual(before.keys(), after.keys())
            for key, values in after.items():
                np.testing.assert_array_equal(
                    values, before[key][-2:], err_msg=str(key)
                )
            w = self.samples[rest][1][0]
            board, _ = prop(self.actor, w, "Shield", self.px)
            self.assertLess(board[:, 1].min(), 0.19)
            if rest == forward.ARMED:
                blade, _ = prop(self.actor, w, "Sword", self.px)
                self.assertLess(blade[:, 1].min(), 0.04)

    def test_original_points(self):
        check_traced(self, self.actor, self.clips[forward.UPRIGHT], self.px, TARGETS)
        check_traced(
            self,
            self.actor,
            self.clips[forward.DRAWN],
            self.px,
            [ARMED_OPENING, *TARGETS[1:]],
            released=True,
        )
        a = self.actor.names
        w = self.samples[forward.DRAWN][1][0]
        p = (w[a["Sword"], :3, 3] - w[a["SpriteOrigin"], :3, 3]) * self.px
        tip = p + 26.68 * orientation(w[a["Sword"]])[:, 1]
        self.assertLess(np.linalg.norm(tip - POINT), 0.16)

    def test_foot_and_knee_support(self):
        for name, foot in (
            (forward.UPRIGHT, "LeftFoot"),
            (forward.DRAWN, "RightToeBase"),
        ):
            seconds, w = self.samples[name]
            t = seconds * 25
            for joint, on in (
                (foot, t < 3.001),
                ("RightLeg", (t > 4.999) & (t < 14.001)),
                ("LeftLeg", (t > 4.999) & (t < 14.001)),
            ):
                position = w[on, self.actor.names[joint], :3, 3] * self.px
                self.assertLess(
                    np.ptp(position[:, [0, 2]], axis=0).max(), 0.24, (name, joint)
                )

    def test_flight_and_rest(self):
        seconds, w = samples(self.actor, self.clips[forward.DRAWN], 1)
        sword = w[:, self.actor.names["Sword"]]
        t = seconds * 25
        hilt = sword[:, :3, 3] * self.px
        palm = w[:, self.actor.names["RightGrasp"], :3, 3] * self.px
        self.assertLess(np.linalg.norm(hilt[0] - palm[0]), 0.02)
        self.assertGreater(np.linalg.norm(hilt[-1] - palm[-1]), 15.0)
        flying = (t >= forward.RELEASE - 0.001) & (t <= forward.IMPACT + 0.001)
        center = hilt + forward.BALANCE * orientation(sword)[:, :, 1]
        seconds = seconds[flying].astype(float)
        u = seconds - seconds[0]
        # Removing gravity must leave straight travel of the balance point.
        p = center[flying].copy()
        p[:, 1] += 0.5 * 9.81 * self.px * u**2
        linear = p[0] + (p[-1] - p[0]) * u[:, None] / u[-1]
        np.testing.assert_allclose(p, linear, atol=0.0002)
        still = sword[t >= forward.SETTLED - 0.001]
        self.assertGreater(len(still), 20)
        self.assertLess(np.max(np.ptp(still, axis=0)), 1.0e-6)

    def test_equipment(self):
        for name, (_, w) in self.samples.items():
            with self.subTest(name=name):
                drawn = name in (forward.DRAWN, forward.ARMED)
                check_handles(self, self.actor, w, self.px, name, drawn, released=drawn)
                check_mesh(self, self.actor, w, self.px, name, drawn)


if __name__ == "__main__":
    unittest.main()
