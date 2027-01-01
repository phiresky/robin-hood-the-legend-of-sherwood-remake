"""Check both recovery clocks, continuous blade contact and the supporting limbs."""

import os
import unittest
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

import greatsword_rise as rise
from carryfit import subset
from greatsword_falls import FAINT
from guard_restore_playback import read_tracks
from halberd import prop_scale
from hand_intersections import hand_mask
from leg_posture import orientation
from skin import skin_frames
from sprite_clock import game_keys
from test_greatsword_falls import check_contacts, check_mesh, check_other_clips, samples

# Blade points measured in the original views at each displayed pose.
TIPS = {
    rise.UPRIGHT: [
        [-4.293, 1.017, -41.254],
        [18.076, 12.426, -27.196],
        [8.644, 38.566, -12.816],
        [-13.784, 48.018, -3.261],
        [-24.677, 57.672, -12.52],
        [0.884, 65.66, -15.856],
        [17.694, 57.923, -31.629],
        [10.704, 50.204, -40.438],
        [5.263, 73.488, -15.012],
        [-0.687, 70.359, 19.063],
    ],
    rise.SWORD: [
        [-4.306, 0.991, -41.266],
        [18.065, 12.491, -27.165],
        [8.652, 38.533, -12.822],
        [-13.776, 48.014, -3.264],
        [-24.694, 57.678, -12.509],
        [0.868, 65.677, -15.856],
        [17.69, 57.941, -31.626],
        [10.703, 50.203, -40.438],
        [5.26, 73.479, -15.02],
        [-10.569, 70.402, 13.374],
        [-16.253, 69.791, 4.525],
        [-17.215, 69.604, 0.013],
    ],
}


class Controls(unittest.TestCase):
    def test_shared_time(self):
        for name in rise.ACTIONS:
            move = rise.clock(name)
            end = move.x[-1]
            np.testing.assert_array_equal(
                move(move.x)[:9], [0, 1, 4, 7, 11, 14, 16, 18, 21]
            )
            self.assertGreater(move(np.linspace(0, end, 512), 1).min(), 0.0)
            body, hand = rise.curves(rise.controls(), name)
            self.assertAlmostEqual(body.x[-1], move(end))
            np.testing.assert_allclose(body(body.x[-1], 1), 0.0, atol=1.0e-10)
            np.testing.assert_allclose(hand([0.0, 18.0, 21.0]), 1.0)
            np.testing.assert_allclose(hand([1.0, 4.0, 11.0, 16.0]), 0.0)
            self.assertGreater(hand(0.2)[1], 1.3)

    def test_damaged_controls(self):
        d = rise.controls()["lift"]
        rise.rows(d, len(rise.SHARED))
        for bad in (-1.0, float("nan"), 1.1):
            d["fingers"][0][0] = bad
            with self.assertRaises(ValueError):
                rise.rows(d, len(rise.SHARED))


@unittest.skipUnless(
    os.getenv("GREAT_RISE"), "Set GREAT_RISE for the exported recovery clips"
)
class Export(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.actor, cls.doc = subset(Path(os.environ["GREAT_RISE"]), tuple(rise.ACTIONS))
        cls.px = prop_scale(cls.actor, "Soldier B00")
        cls.clips = {c["name"]: c for c in cls.doc["animations"]}
        cls.poses = {name: samples(cls.actor, cls.clips[name]) for name in rise.ACTIONS}

    @unittest.skipUnless(
        os.getenv("GREAT_FALLS"), "Set GREAT_FALLS to compare the input controls"
    )
    def test_unrelated_clips(self):
        check_other_clips(
            self, Path(os.environ["GREAT_FALLS"]), self.actor, self.doc, rise.ACTIONS
        )

    def test_exact_start_and_repeated_frames(self):
        _, hold, _ = read_tracks(self.actor, self.clips[FAINT])
        banks = []
        for name, (_, w) in self.poses.items():
            c = self.clips[name]
            t, tr, _ = read_tracks(self.actor, c)
            self.assertEqual(tr.keys(), hold.keys())
            for key, values in tr.items():
                np.testing.assert_array_equal(
                    values[0], hold[key][-1], err_msg=str(key)
                )
                np.testing.assert_array_equal(values[-1], values[-2], err_msg=str(key))
            banks.append(w[4 * game_keys(c["extras"], t)[:-1]])
        a, b = banks
        np.testing.assert_allclose(a[:9], b[:9], rtol=0.0, atol=1.0e-6)
        self.assertGreater(np.linalg.norm(a[-1] - b[-1]), 0.5)

    def test_sword_points_and_grip(self):
        for name, (clock, w) in self.poses.items():
            move = rise.clock(name)
            active = (clock == 0) | (clock * 25 >= move.x[7] - 0.0001)
            check_contacts(self, self.actor, w, self.px, name, active)
            ids = np.searchsorted(clock * 25, move.x - 0.0001)
            blade = w[ids, self.actor.names["Sword"]]
            base = w[ids, self.actor.names["SpriteOrigin"], :3, 3]
            tip = (blade[:, :3, 3] - base) * self.px + 35 * orientation(blade)[:, :, 1]
            error = np.linalg.norm(tip - TIPS[name], axis=1)
            self.assertLess(error.max(), 0.27, (name, error))

    def test_footwork_and_brace(self):
        a = self.actor
        for name, (time, w) in self.poses.items():
            t = rise.clock(name).x

            def during(i, j, w=w, time=time, t=t):
                return w[(time * 25 >= t[i] - 1.0e-4) & (time * 25 <= t[j] + 1.0e-4)]

            for begin, end, side in [(3, 4, "Left"), (4, 8, "Right")] + (
                [(9, 11, "Left")] if name == rise.SWORD else []
            ):
                foot = during(begin, end)[:, a.names[side + "Foot"], :3, 3] * self.px
                self.assertLess(
                    np.ptp(foot[:, [0, 2]], axis=0).max(), 0.72, (name, side)
                )
            hand = hand_mask(a, "Left")
            contact = []
            for vertices in skin_frames(a, during(1, 3), self.px):
                palm = vertices[hand]
                height = palm[:, 1].min()
                self.assertLess(height, 0.32, name)
                contact.append(palm[palm[:, 1] < height + 0.3].mean(0))
            self.assertLess(np.ptp(contact, axis=0).max(), 0.95, name)
            marker = w[:, a.names["SpriteOrigin"], :3, 3] * self.px
            self.assertAlmostEqual(marker[0, 2], -28.0, places=4)
            np.testing.assert_allclose(marker[-1, [0, 2]], 0.0, atol=0.00001)

    def test_joint_speed(self):
        for name in rise.ACTIONS:
            t, tr, _ = read_tracks(self.actor, self.clips[name])
            for bone in (*rise.falls.BONES, "Sword"):
                r = Rotation.from_quat(tr[bone, "rotation"])
                speed = np.rad2deg((r[:-1].inv() * r[1:]).magnitude()) / np.diff(t)
                # The hand goes from the hilt to the floor in one 40 ms frame.
                limit = 2400 if bone in ("LeftArm", "LeftForeArm") else 1860
                self.assertLess(speed.max(), limit, (name, bone))

    def test_clearance_during_release_and_catch(self):
        for name, (_, w) in self.poses.items():
            check_mesh(self, self.actor, w, self.px, name)


if __name__ == "__main__":
    unittest.main()
