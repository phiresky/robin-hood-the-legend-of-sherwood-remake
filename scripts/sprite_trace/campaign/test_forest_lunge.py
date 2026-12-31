"""Check Robin's strong straight strike through the foot exchange."""

import os
import unittest

import numpy as np
from scipy.interpolate import CubicSpline
from scipy.spatial.transform import Rotation

import forest_combat as combat
import forest_lunge as lunge
from forest_flight import center_of_mass
from forest_guard import GUARD
from guard_restore_playback import read_tracks
from john_gait import SIDES
from sprite_clock import game_keys
from test_forest_combat import StaffMotion
from test_forest_relax import check_clearance

# Center and signed axis traced across all sixteen sprite directions.
LINES = np.array(
    [
        [0.646, 37.08774, 19.48884, 0.61801, -0.61677, -0.4875],
        [-4.42797, 34.17401, 8.24869, 0.93604, -0.35115, -0.02304],
        [-7.73571, 41.48503, 1.95668, 0.84581, -0.51459, 0.14075],
        [-8.49868, 37.02315, 15.53182, 0.99988, 0.01402, -0.00677],
        [-9.30468, 34.27276, 37.16388, 0.9995, 0.0002, -0.03158],
        [-4.34362, 30.12804, 23.52334, 0.97943, -0.19591, -0.04836],
    ]
)
TAKEOFF, LANDING = 10.14, 11.77


class LungeControls(unittest.TestCase):
    def test_strike_and_sound(self):
        frames = [
            [1, 0, 0],
            [2, 0, 0],
            [4, 0, 0],
            [1, 0, 0],
            [1, 0, 95],
            [5, 0, 0],
            [1, 0, 0],
        ]
        cue = {"actionId": 68, "actionDone": 5, "loop": False, "frames": frames}
        lunge.check_clock(cue)
        for key, value in (
            ("loop", True),
            ("actionId", 67),
            ("actionDone", 4),
            ("frames", frames[:4] + [[1, 0, 0]] + frames[5:]),
        ):
            with self.assertRaises(ValueError):
                lunge.check_clock({**cue, key: value})

    def test_feet_and_mass(self):
        d = lunge.controls()
        ticks = lunge.samples(d)
        self.assertTrue(np.all(np.diff(ticks) > 0))
        self.assertTrue(np.isin(lunge.TICKS, ticks).all())
        lifts = np.stack([lunge.foot_path(d, side, ticks)[:, -1] for side in SIDES])
        airborne = (ticks > TAKEOFF) & (ticks < LANDING)
        np.testing.assert_array_equal(lifts.min(axis=0) > 1e-8, airborne)
        curve = CubicSpline(d["mass_ticks"], d["mass"], bc_type="clamped")
        accel = curve(ticks, nu=2) * 25**2 / 34.453046
        np.testing.assert_allclose(
            accel[airborne], np.tile([0, -9.81, 0], (airborne.sum(), 1)), atol=0.006
        )
        self.assertLess(accel[:, 1].max(), 20)
        normal = np.maximum(0, accel[:, 1] + 9.81)
        self.assertTrue(
            np.all(np.linalg.norm(accel[:, [0, 2]], axis=1) < 0.75 * normal + 0.006)
        )
        d["feet"]["Right"][2][-1] = -1
        with self.assertRaises(ValueError):
            lunge.foot_path(d, "Right", ticks)


@unittest.skipUnless(os.getenv("FOREST_LUNGE"), "Set FOREST_LUNGE to the staff GLB")
class LungePlayback(StaffMotion, unittest.TestCase):
    variable = "FOREST_LUNGE"
    previous = "FOREST_BEFORE_LUNGE"
    actions = (lunge.ACTION,)

    def test_clock_and_guard(self):
        clip = self.clips[lunge.ACTION]
        lunge.check_clock(clip["extras"])
        times, tr, mode = read_tracks(self.actor, clip)
        self.assertEqual(set(mode.values()), {"LINEAR"})
        ix = game_keys(clip["extras"], times)
        np.testing.assert_array_equal(times[ix], (lunge.TICKS / 25).astype("<f4"))
        _, guard, _ = read_tracks(self.actor, self.clips[GUARD])
        self.assertEqual(tr.keys(), guard.keys())
        for key, values in tr.items():
            anchors = {0: guard[key][0]}
            if key[1] == "rotation":
                self.assertTrue(((values[:-1] * values[1:]).sum(1) > 0).all(), key)
            for pose, x in zip(lunge.ORDER, values[ix], strict=True):
                want = anchors.setdefault(pose, x)
                if key[1] == "rotation" and x @ want < 0:
                    x = -x
                np.testing.assert_array_equal(x, want, err_msg=str(key))
        self.check_lines(lunge.ACTION, lunge.TICKS[:-1], LINES[lunge.ORDER[:-1]], 0.31)

    def check_slide(self, name, side, station):
        ticks = np.clip(self.clock[name] * 25, 0, lunge.TICKS[-1])
        grip = combat.channel(
            lunge.controls()["grip"], lunge.ORDER, ticks, 2, movement=lunge.TICKS
        )
        np.testing.assert_allclose(station, grip[:, SIDES.index(side)], atol=0.03)

    def check_balance(self, name):
        world = self.poses[name]
        time = self.clock[name] * 25
        d = lunge.controls()
        path = CubicSpline(d["mass_ticks"], d["mass"], bc_type="clamped")
        actual = center_of_mass(self.actor, world[:: self.samples]) * self.px
        np.testing.assert_allclose(actual, path(time[:: self.samples]), atol=0.0002)
        left = world[:, self.actor.names["LeftFoot"], :3, 3] * self.px
        right = world[:, self.actor.names["RightFoot"], :3, 3] * self.px
        # The right boot pushes off first. Both soles then hold the lunge.
        for points, lo, hi in [
            (right, 0, TAKEOFF),
            (left, LANDING, 14.55),
            (right, 12, 18.86),
        ]:
            fixed = points[(time >= lo) & (time <= hi)][:, [0, 2]]
            self.assertLess(np.ptp(fixed, axis=0).max(), 0.007)
        lead = left[:, 2] - right[:, 2]
        self.assertLess(lead[0], -12)
        self.assertGreater(lead[np.argmin(abs(time - 12))], 20)
        self.assertLess(lead[-1], -12)

    def test_clearance(self):
        check_clearance(
            self,
            self.actor,
            self.px,
            self.poses,
            airborne=lambda name, i: TAKEOFF < 25 * self.clock[name][i] < LANDING,
        )

    def test_joint_speeds(self):
        t, tr, _ = read_tracks(self.actor, self.clips[lunge.ACTION])
        for side in SIDES:
            for part in ("UpLeg", "Leg", "Foot", "Arm", "ForeArm", "Hand"):
                r = Rotation.from_quat(tr[side + part, "rotation"])
                angle = np.degrees((r[:-1].inv() * r[1:]).magnitude())
                self.assertLess(np.max(angle / np.diff(t)), 1600, (side, part))
                self.assertLess(max(angle[0], angle[-1]), 0.6, (side, part))


if __name__ == "__main__":
    unittest.main()
