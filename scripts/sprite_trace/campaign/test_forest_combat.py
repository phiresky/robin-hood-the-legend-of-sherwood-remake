"""Shared integration checks for Robin's planted two-handed staff actions."""

import os
from pathlib import Path

import numpy as np

from carryfit import subset
from forest_flight import center_of_mass
from guard_restore_playback import read_tracks
from leg_posture import orientation
from test_forest_relax import CombatMotion, check_clearance, winding


class EquippedMotion:
    """Common checks for carried and wielded equipment on a sampled motion."""

    replaced = ()
    gripping_sides = ()

    def test_previous_actions_and_mesh(self):
        if not os.getenv(self.previous):
            self.skipTest(f"Set {self.previous} to compare the input rig")
        old, doc = subset(Path(os.environ[self.previous]), ())
        for name in ("v", "j", "w", "faces", "inv"):
            np.testing.assert_array_equal(getattr(old, name), getattr(self.actor, name))
        self.assertTrue(set(self.replaced).issubset(self.actions))
        self.assertTrue(
            set(self.replaced).issubset(c["name"] for c in doc["animations"])
        )
        self.assertEqual(
            list(self.clips),
            [c["name"] for c in doc["animations"]]
            + [k for k in self.actions if k not in self.replaced],
        )
        for before in doc["animations"]:
            name = before["name"]
            after = self.clips[name]
            self.assertEqual(before["extras"], after["extras"], name)
            if name in self.replaced:
                continue
            times, src, mode = read_tracks(old, before)
            t, tr, m = read_tracks(self.actor, after)
            np.testing.assert_array_equal(t, times)
            self.assertEqual(m, mode)
            self.assertEqual(tr.keys(), src.keys())
            for key, values in src.items():
                np.testing.assert_array_equal(values, tr[key], err_msg=f"{name} {key}")

    def check_lines(self, name, ticks, expected, tolerance):
        indices = np.searchsorted(self.clock[name], ticks / 25 - 1e-5)
        w = self.poses[name][indices]
        pole = w[:, self.actor.names["Staff"]]
        center = (
            pole[:, :3, 3] - w[:, self.actor.names["SpriteOrigin"], :3, 3]
        ) * self.px
        axis = orientation(pole)[:, :, 1]
        for distance in (-35, 35):
            gap = center - expected[:, :3] + distance * (axis - expected[:, 3:])
            self.assertLess(np.linalg.norm(gap, axis=1).max(), tolerance)

    def test_staff_contact_and_bow(self):
        for name in self.actions:
            with self.subTest(name):
                self.check_contact(name)

    def check_slide(self, name, side, station):
        lo, hi = (15, 20) if side == "Left" else (-5, 1)
        self.assertGreater(station.min(), lo, (name, side))
        self.assertLess(station.max(), hi, (name, side))

    def check_contact(self, name):
        a = self.actor
        w = self.poses[name]
        staff = w[:, a.names["Staff"]]
        axis = orientation(staff)[:, :, 1]
        for side in self.gripping_sides:
            grip = w[:, a.names[side + "Grasp"], :3, 3]
            d = (grip - staff[:, :3, 3]) * self.px
            self.assertLess(np.linalg.norm(np.cross(d, axis), axis=1).max(), 0.03, side)
            self.check_slide(name, side, (d * axis).sum(1))
        bow = w[:, a.names["Bow"]]
        knots = []
        for cord, sign in (("Top string", 1), ("Bottom string", -1)):
            string = w[:, a.names[cord]]
            end = (string[:, :3, 3] - bow[:, :3, 3]) * self.px
            offset = end + 8.19 * bow[:, :3, 2] - sign * 21.42 * bow[:, :3, 1]
            self.assertLess(np.linalg.norm(offset, axis=1).max(), 0.025)
            knots.append(end + 63 * string[:, :3, 1])
        self.assertLess(np.linalg.norm(knots[0] - knots[1], axis=1).max(), 0.035)
        np.testing.assert_array_equal(winding(a, w, self.px), 0)

    def test_clearance(self):
        check_clearance(self, self.actor, self.px, self.poses)


class StaffMotion(EquippedMotion, CombatMotion):
    boot_height_tolerance = 0.002
    gripping_sides = ("Left", "Right")

    def test_balance(self):
        for name in self.actions:
            with self.subTest(name):
                self.check_balance(name)

    def check_balance(self, name):
        w = self.poses[name]
        times = self.clock[name][:: self.samples]
        center = center_of_mass(self.actor, w[:: self.samples])
        dt = np.diff(times)
        v = np.diff(center, axis=0) / dt[:, None]
        accel = 2 * np.diff(v, axis=0) / (dt[1:] + dt[:-1])[:, None]
        self.assertGreater(accel[:, 1].min(), -9.81)
        self.assertLess(accel[:, 1].max(), 20)
        normal = 9.81 + accel[:, 1]
        self.assertLess((np.linalg.norm(accel[:, [0, 2]], axis=1) / normal).max(), 1.08)
        self.check_support(name, w)

    def check_support(self, name, w):
        boot = w[:, self.actor.names["RightFoot"], :3, 3]
        drift = np.ptp(boot, axis=0) * self.px
        self.assertLess(max(drift[0], drift[2]), 0.002)
        self.assertLess(drift[1], self.boot_height_tolerance)
