"""Exercise the three armed jump clips, contact transfer and airborne arc."""

import os
import unittest

import numpy as np
from scipy.interpolate import CubicSpline
from scipy.spatial.transform import Rotation

import forest_leap as leap
from forest_flight import center_of_mass
from forest_guard import GUARD
from guard_restore_playback import read_tracks
from leg_posture import orientation
from skin import skin_batch, skin_rows
from sprite_clock import game_keys
from test_forest_combat import EquippedMotion
from test_forest_relax import SampledMotion, check_clearance

# Center and signed axis from the sixteen views of each distinct sprite pose.
LINES = np.array(
    [
        [-12.22958, 25.648946, 14.236966, 0.058618, -0.783186, -0.619018],
        [-9.797437, 13.036401, -1.094039, 0.170694, 0.090937, -0.981119],
        [-12.76691, 26.877169, -1.32821, -0.139103, 0.15127, -0.978656],
        [-13.448863, 31.642734, -8.424671, 0.012241, 0.452744, -0.891557],
        [-10.698936, 35.52642, -14.983973, 0.452731, 0.604158, -0.655765],
        [-12.677551, 24.314048, -2.114803, -0.064861, 0.252311, -0.96547],
        [-13.341943, 22.02278, -0.710034, 0.132724, -0.681287, -0.719884],
        [-8.591674, 29.015424, 11.705046, 0.514606, -0.848676, -0.122187],
        [-5.799672, 23.141318, 14.960498, 0.81249, -0.463053, -0.354177],
        [0.627275, 37.106431, 19.503616, 0.618015, -0.616768, -0.487498],
    ]
)


class JumpControls(unittest.TestCase):
    def test_clocks_and_travel(self):
        for name, (action, done, frames) in leap.ACTIONS.items():
            raw = {
                "actionId": action,
                "actionDone": done,
                "loop": False,
                "frames": frames,
            }
            leap.check_clock(name, raw)
            for attr, val in (
                ("actionId", action - 1),
                ("actionDone", done + 1),
                ("loop", True),
                ("frames", frames[1:]),
            ):
                with self.assertRaises(ValueError):
                    leap.check_clock(name, {**raw, attr: val})
        t = leap.samples()
        self.assertTrue(np.all(np.diff(t) > 0.0001 * 25))
        np.testing.assert_array_equal(t[np.searchsorted(t, leap.TICKS)], leap.TICKS)
        np.testing.assert_allclose(leap.advance(np.array([0, 2, 4])), [0, 0, 10])

    def test_free_flight(self):
        data = leap.controls()
        p = CubicSpline(
            data["mass_ticks"],
            data["mass"],
            bc_type=((1, data["entry_velocity"]), (1, np.zeros(3))),
        )
        t = np.linspace(4, 12, 81)
        gravity = p(t, 2) * 625 / 34.453046
        np.testing.assert_allclose(gravity[:, 1], -9.81, atol=0.0002)
        np.testing.assert_allclose(gravity[:, [0, 2]], 0, atol=0.0002)
        self.assertGreater(p(4, 1)[1], 0)
        self.assertLess(p(12, 1)[1], 0)
        np.testing.assert_allclose(p(leap.TICKS[-1], 1), 0, atol=1.0e-6)


@unittest.skipUnless(
    os.getenv("FOREST_LEAP"), "Set FOREST_LEAP to the exported jump GLB"
)
class JumpPlayback(EquippedMotion, SampledMotion, unittest.TestCase):
    variable = "FOREST_LEAP"
    previous = "FOREST_BEFORE_LEAP"
    actions = tuple(leap.ACTIONS)
    gripping_sides = ("Right",)

    def test_clock_and_handoffs(self):
        offset = 0
        prev = None
        for name in self.actions:
            c = self.clips[name]
            leap.check_clock(name, c["extras"])
            times, tr, mode = read_tracks(self.actor, c)
            self.assertEqual(set(mode.values()), {"LINEAR"})
            start, end = leap.PARTS[name]
            ix = game_keys(c["extras"], times)
            physical = leap.TICKS[(leap.TICKS >= start) & (leap.TICKS < end)]
            tick = physical - start
            np.testing.assert_array_equal(
                times[ix], (np.r_[tick, end - start] / 25).astype("<f4")
            )
            self.check_lines(name, tick, LINES[offset : offset + len(tick)], 0.29)
            offset += len(tick)
            if prev is not None:
                self.assertEqual(prev.keys(), tr.keys())
                for key in tr:
                    self.assert_pose(prev[key][-1], tr[key][0], key)
            prev = tr
        self.assertEqual(offset, len(LINES))
        _, guard, _ = read_tracks(self.actor, self.clips[GUARD])
        self.assertEqual(prev.keys(), guard.keys())
        for key, v in prev.items():
            self.assert_pose(v[-2], guard[key][0], key)
            self.assert_pose(v[-1], guard[key][0], key)

    def assert_pose(self, x, y, key):
        if key[1] == "rotation" and x @ y < 0:
            y = -y
        np.testing.assert_array_equal(x, y, err_msg=str(key))

    def test_balance(self):
        data = leap.controls()
        path = CubicSpline(
            data["mass_ticks"],
            data["mass"],
            bc_type=((1, data["entry_velocity"]), (1, np.zeros(3))),
        )
        for name, world in self.poses.items():
            t = leap.PARTS[name][0] + 25 * self.clock[name][:: self.samples]
            actual = center_of_mass(self.actor, world[:: self.samples]) * self.px
            np.testing.assert_allclose(actual, path(np.minimum(t, 19)), atol=0.00015)

    def check_slide(self, name, side, station):
        self.assertEqual(side, "Right")
        self.assertLess(abs(station + 0.127).max(), 0.01, name)
        w = self.poses[name]
        hand = orientation(w[:, self.actor.names["RightHand"]])
        shaft = orientation(w[:, self.actor.names["Staff"]])
        socket = hand.transpose(0, 2, 1) @ shaft
        self.assertLess(abs(socket - socket[0]).max(), 0.0005)

    def test_catch_after_landing(self):
        w = self.poses[leap.LAND]
        t = self.clock[leap.LAND] * 25
        rod = w[:, self.actor.names["Staff"]]
        grip = w[:, self.actor.names["LeftGrasp"], :3, 3]
        gap = (grip - rod[:, :3, 3]) * self.px
        side = np.linalg.norm(np.cross(gap, orientation(rod)[:, :, 1]), axis=1)
        self.assertGreater(side[t <= 6.01].min(), 5)
        self.assertLess(side[t >= 8.999].max(), 0.003)

    def test_clearance(self):
        def airborne(name, i):
            tick = leap.PARTS[name][0] + 25 * self.clock[name][i]
            return 4.0001 < tick < 11.9999

        check_clearance(self, self.actor, self.px, self.poses, airborne=airborne)

    def test_foot_contacts(self):
        a = self.actor
        ids = np.asarray(a.ids)[a.j[np.arange(len(a.v)), np.argmax(a.w, axis=1)]]
        for side, release, land in (("Left", 4, 14), ("Right", 2, 12)):
            slots = [a.names[side + n] for n in ("Foot", "ToeBase")]
            rows = skin_rows(a, np.flatnonzero(np.isin(ids, slots)))
            for name, w in self.poses.items():
                t = leap.PARTS[name][0] + 25 * self.clock[name]
                supported = (t <= release + 0.0001) | (t >= land - 0.0001)
                v = skin_batch(rows, w[:, a.ids] @ a.inv) * self.px
                h = v[:, :, 1].min(axis=1)
                np.testing.assert_allclose(h[supported], 0, atol=0.002, err_msg=side)
                if name == leap.FLIGHT:
                    self.assertGreater(h.min(), 6, side)
                if side == "Left" and name == leap.LAUNCH:
                    v[:, :, 2] += leap.advance(t)[:, None]
                # Track the current contact patch even as the heel rolls.
                weight = np.maximum(0, 1 - (v[:, :, 1] - h[:, None]) / 0.12) ** 2
                g = weight[:-1] + weight[1:]
                drift = (
                    np.sum(np.diff(v, axis=0) * g[:, :, None], axis=1)
                    / g.sum(1)[:, None]
                )
                step = np.linalg.norm(drift[:, [0, 2]], axis=1)
                self.assertLess(
                    step[supported[1:] & supported[:-1]].sum(), 0.22, (name, side)
                )

    def test_rotations(self):
        for name in self.actions:
            t, tr, _ = read_tracks(self.actor, self.clips[name])
            for side in ("Left", "Right"):
                for part in (
                    "UpLeg",
                    "Leg",
                    "Foot",
                    "Shoulder",
                    "Arm",
                    "ForeArm",
                    "Hand",
                ):
                    r = Rotation.from_quat(tr[side + part, "rotation"])
                    angle = np.degrees((r[:-1].inv() * r[1:]).magnitude())
                    self.assertLess(
                        (angle / np.diff(t)).max(), 1700, (name, side, part)
                    )


if __name__ == "__main__":
    unittest.main()
