"""Playback regressions for both forest shots, including the release event."""

import os
import unittest
from pathlib import Path

import numpy as np

import forest_arrow as arrow
import forest_contacts
import forest_loose as loose
from carryfit import subset
from forest_archery import FLIGHT, HIGH, LEVEL, SHOT
from forest_bow_path import SIDES
from forest_load import LOAD
from guard_restore_playback import read_tracks
from halberd import prop_scale
from hand_intersections import HandClearance
from sprite_clock import game_keys
from stock_playback import sample_tracks, world_matrices

AIM = {SHOT: LEVEL, SHOT + "Up": HIGH}


class ReleaseControls(unittest.TestCase):
    def test_acceleration_and_separation(self):
        for reach in (1.0, 12.0, 16.0, 45.0):
            d, t = loose.travel(np.linspace(0, 1, 201), reach)
            self.assertEqual(d[0], 0.0)
            self.assertAlmostEqual(d[-1], FLIGHT)
            self.assertTrue((np.diff(d) > 0.0).all())
            self.assertTrue((np.diff(d, n=2) > -1.0e-10).all())
            crossing, _ = loose.travel(t + np.array([-1.0e-6, 0, 1.0e-6]), reach)
            self.assertAlmostEqual(crossing[1], reach)
            self.assertLess(abs(np.diff(crossing, n=2)[0]), 1.0e-9)
        for reach in (-1.0, 0.0, FLIGHT, np.nan):
            with self.assertRaises(ValueError):
                loose.travel(0.0, reach)


@unittest.skipUnless(os.getenv("FOREST_LOOSE"), "Set FOREST_LOOSE to the exported GLB")
class ReleaseExport(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.src = Path(os.environ["FOREST_LOOSE"])
        cls.actor, doc = subset(cls.src, (LOAD, LEVEL, SHOT))
        cls.data = {c["name"]: c for c in doc["animations"]}
        cls.px = prop_scale(cls.actor, "RobinHood")
        cls.poses = {}
        cls.times = {}
        for c in cls.actor.a.animations:
            if c.name not in (*AIM, *AIM.values(), LOAD):
                continue
            t, tr, _ = read_tracks(cls.actor, cls.data[c.name])
            cls.times[c.name] = t.ravel()
            values = sample_tracks(cls.actor, c, tr, 2)
            cls.poses[c.name] = world_matrices(cls.actor, values)

    def test_clock_and_seams(self):
        for name, aim in AIM.items():
            w = self.poses[name]
            e = self.data[name]["extras"]
            self.assertEqual(e["actionDone"], 1)
            self.assertEqual(
                e["frames"], [[0, 0, 178], [0, 0, 0], [1, 0, 0], [0, 0, 0]]
            )
            t = self.times[name]
            np.testing.assert_allclose(
                t[game_keys(e, t)], [0.0, 0.04, 0.08, 0.16, 0.20], atol=1.0e-7
            )
            np.testing.assert_allclose(w[0], self.poses[aim][0], atol=2.0e-6)
            np.testing.assert_allclose(w[-3], self.poses[LOAD][0], atol=2.0e-6)
            np.testing.assert_allclose(w[-1], w[-3], atol=2.0e-6)
            for side in SIDES:
                foot = w[:, self.actor.names[side + "Foot"], :3, 3]
                self.assertLess(np.ptp(foot[:, [0, 2]], axis=0).max() * self.px, 0.004)

    def test_one_way_flight_and_string_contact(self):
        n = self.actor.names
        event = 2 * loose.STEPS
        for name in AIM:
            w = self.poses[name]
            shaft = w[:, n[arrow.ARROW]]
            point = w[:, n[arrow.POINT]]
            shown = np.arange(len(w)) < event
            for prop in (shaft, point):
                np.testing.assert_array_equal(prop[:, :3, :3].any(axis=(1, 2)), shown)
            vector = shaft[shown, :3, 1] * (arrow.SHAFT + arrow.TIP)
            np.testing.assert_allclose(
                np.linalg.norm(vector, axis=1), arrow.LENGTH, atol=1.0e-6
            )
            axis = vector[0] / arrow.LENGTH
            tip = shaft[shown, :3, 3]
            tail = (tip - vector) * self.px
            np.testing.assert_allclose(
                tail, w[shown, n[arrow.NOCK], :3, 3] * self.px, atol=5.0e-6
            )
            forest_contacts.forward_motion(shaft[:, :3, 3], axis, shown)
            flight = w[: event + 1, n[arrow.NOCK], :3, 3] * self.px - tail[0]
            along = flight @ axis
            self.assertAlmostEqual(along[-1], FLIGHT, places=4)
            np.testing.assert_allclose(flight, along[:, None] * axis, atol=1.0e-5)
            for node in ("Top string", "Bottom string"):
                m = w[shown, n[node]]
                knot = m[:, :3, 3] * self.px + 63 * m[:, :3, 1]
                gap = np.linalg.norm(knot - tail, axis=1)
                # The two draw lengths differ slightly. The nock is still
                # seated at 3/8 and clear of the string by 5/12.
                self.assertLess(gap[: 3 * event // 8 + 1].max(), 0.02)
                self.assertGreater(gap[5 * event // 12 :].min(), 0.9)

    @unittest.skipUnless(
        os.getenv("FOREST_LOOSE_DENSE"), "Enable the full triangle audit"
    )
    def test_finger_clearance(self):
        for name in AIM:
            for side in SIDES:
                hand = HandClearance(self.actor, side)
                self.assertIsNone(
                    hand.first_self_crossing(self.actor, self.poses[name]), (name, side)
                )

    @unittest.skipUnless(
        os.getenv("FOREST_LOOSE_DENSE"), "Enable the full triangle audit"
    )
    def test_gear(self):
        count, _ = forest_contacts.check(self.src, samples=2, release_only=True)
        self.assertEqual(count, 4 * (3 * loose.STEPS + 1))
