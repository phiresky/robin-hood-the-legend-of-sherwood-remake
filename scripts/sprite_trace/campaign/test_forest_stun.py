"""Check Robin's free-hand gesture and one-handed staff catch."""

import os
import unittest

import numpy as np
from scipy.spatial.transform import Rotation

import forest_stun as stun
from forest_guard import GUARD
from guard_restore_playback import read_tracks
from sling_clearance import prop
from sprite_clock import game_keys
from test_forest_combat import StaffMotion

# Multi-view measurements keep the same sign as the opening guard even
# when the free hand is closer to the face than the staff.
LINES = np.array(
    [
        [0.646, 37.08774, 19.48884, 0.61801, -0.61677, -0.48750],
        [-0.44912, 35.50751, 18.30359, 0.54425, -0.77782, -0.31431],
        [-2.10291, 33.11537, 16.75096, 0.34202, -0.91923, -0.19506],
        [-2.74151, 31.84456, 15.90018, 0.20995, -0.96186, -0.17537],
    ]
)
HAND = np.array([[10.94, 32.56, 15.81], [7.1, 38.73, 17.48], [2.15, 43.16, 14.91]])


class StunTiming(unittest.TestCase):
    def test_hold(self):
        src = {
            "actionId": 103,
            "actionDone": 5,
            "loop": False,
            "frames": [[d - 1, 0, 0] for d in [1, 1, 1, 11, 3, 2]],
        }
        stun.check_clock(src)
        for key, val in (
            ("actionId", 101),
            ("actionDone", 4),
            ("loop", True),
            ("frames", src["frames"][:-1]),
        ):
            with self.assertRaises(ValueError):
                stun.check_clock({**src, key: val})
        # The two extra control knots during the long hold belong to the
        # same pose. Neither adds a game frame.
        ids = np.asarray(stun.ORDER)[np.searchsorted(stun.MOVEMENT, stun.TICKS)]
        np.testing.assert_array_equal(ids, [0, 1, 2, 3, 2, 1, 0])

    def test_open_before_the_return(self):
        u = stun.curl(np.linspace(0, 19, 1901))
        np.testing.assert_allclose(u[[0, -1]], 1, atol=1e-6)
        self.assertLess(u[51], 0.3)
        self.assertLess(u[1826], 0.2)
        self.assertLess(u[100:1701].max(), 0.5)
        self.assertGreaterEqual(u.min(), 0)


@unittest.skipUnless(os.getenv("FOREST_STUN"), "Set FOREST_STUN to the reaction GLB")
class StunPlayback(StaffMotion, unittest.TestCase):
    variable = "FOREST_STUN"
    previous = "FOREST_BEFORE_STUN"
    actions = (stun.NAME,)
    gripping_sides = ("Right",)
    boot_height_tolerance = 0.01

    def check_slide(self, name, side, station):
        self.assertEqual(side, "Right")
        self.assertLess(np.ptp(station), 0.01)
        self.assertLess(abs(station[0]), 0.2)

    def test_clock_and_guard(self):
        clip = self.clips[stun.NAME]
        stun.check_clock(clip["extras"])
        times, tracks, modes = read_tracks(self.actor, clip)
        idx = game_keys(clip["extras"], times)
        self.assertEqual(set(modes.values()), {"LINEAR"})
        np.testing.assert_array_equal(times[idx], (stun.TICKS / 25).astype("<f4"))
        _, guard, _ = read_tracks(self.actor, self.clips[GUARD])
        self.assertEqual(guard.keys(), tracks.keys())
        for key, v in tracks.items():
            ref = guard[key][0]
            x = v[[0, -1]].copy()
            if key[1] == "rotation":
                x[(x @ ref) < 0] *= -1
                self.assertTrue(((v[:-1] * v[1:]).sum(1) > 0).all(), key)
            np.testing.assert_array_equal(x, np.tile(ref, (2, 1)), err_msg=str(key))
            np.testing.assert_array_equal(v[idx[:3]], v[idx[:-4:-1]], err_msg=str(key))
        w = self.poses[stun.NAME][idx * self.samples]
        np.testing.assert_allclose(w[:3], w[:-4:-1], rtol=0, atol=1e-12)
        self.check_lines(stun.NAME, stun.TICKS[:-1], LINES[[0, 1, 2, 3, 2, 1]], 0.20)
        tip = prop(self.actor, w[3], "Staff", self.px)[0][:, 1].min()
        self.assertTrue(0 <= tip < 0.15, tip)

    def test_release_and_catch(self):
        a = self.actor
        w = self.poses[stun.NAME]
        time = self.clock[stun.NAME]
        left = w[:, a.names["LeftGrasp"], :3, 3]
        anchor = w[:, a.names["SpriteOrigin"], :3, 3]
        staff = w[:, a.names["Staff"]]
        gap = (
            np.linalg.norm(np.cross(left - staff[:, :3, 3], staff[:, :3, 1]), axis=1)
            * self.px
        )
        idx = np.searchsorted(time, stun.TICKS / 25 - 1e-5)
        self.assertLess(gap[[0, -1]].max(), 0.01)
        self.assertGreater(gap[idx[1] : idx[-2] + 1].min(), 5.8)
        # Compare the center of the released glove with the warm skin
        # cluster. The grasp node sits in the curved fingers.
        p = (left - anchor) * self.px
        self.assertLess(np.linalg.norm(p[idx[1:4]] - HAND, axis=1).max(), 1.7)
        speed = np.linalg.norm(np.diff(left, axis=0), axis=-1) / np.diff(time)
        self.assertLess(speed.max(), 9.0)
        times, tr, _ = read_tracks(self.actor, self.clips[stun.NAME])
        # Curl1 cancels the grip rotation at the physical wrist.
        for side in ("Left", "Right"):
            for part in ("UpLeg", "Leg", "Foot", "Arm", "ForeArm", "Hand"):
                r = Rotation.from_quat(tr[side + part, "rotation"])
                if part == "Hand":
                    r = r * Rotation.from_quat(tr[side + "Curl1", "rotation"])
                step = np.degrees((r[:-1].inv() * r[1:]).magnitude())
                self.assertLess((step / np.diff(times)).max(), 1300, (side, part))
                self.assertLess(max(step[0], step[-1]), 0.5, (side, part))


if __name__ == "__main__":
    unittest.main()
