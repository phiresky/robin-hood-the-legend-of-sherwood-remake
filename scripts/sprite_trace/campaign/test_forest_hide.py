"""Check both sides of Robin's hiding loop and his return to standing."""

import os
import unittest

import numpy as np

import forest_hide as hide
from forest_wait import IDLE
from guard_restore_playback import read_tracks
from skin import skin_batch, skin_rows
from sprite_clock import game_keys
from test_forest_combat import EquippedMotion
from test_forest_relax import SampledMotion

# Measured staff center and signed axis in the sixteen stand-up views.
LINES = np.array(
    [
        [-0.13099, 21.65035, 4.80425, 0.45099, -0.0036, 0.89252],
        [-0.96463, 28.58742, -1.44602, 0.41834, 0.73105, 0.53903],
        [-0.90787, 31.42129, -2.69326, 0.43036, 0.80683, 0.40475],
        [-0.93936, 34.04098, -3.82423, 0.44756, 0.85569, 0.25977],
        [-0.87072, 36.57596, -4.77793, 0.46706, 0.87739, 0.10969],
    ]
)


class HideControls(unittest.TestCase):
    def test_native_keys_and_smooth_rise(self):
        data = hide.controls()
        t, phase = hide.timing(data)
        for x in t, phase:
            self.assertTrue(np.all(np.diff(x) > 0))
            np.testing.assert_allclose(x[np.searchsorted(t, hide.TICKS)], hide.TICKS)
        # Within the first 40 ms the head travels furthest near the middle.
        self.assertLess(phase[24], 0.4)
        data["rise"][4] = data["rise"][3]
        with self.assertRaises(ValueError):
            hide.timing(data)

    def test_bad_socket_times(self):
        data = hide.controls()
        for name, count in (("left", 12), ("bow", 9), ("socket", 6)):
            values = hide.curve(data[name], count, hide.TICKS)
            self.assertEqual(values.shape, (len(hide.TICKS), count))
            with self.assertRaises(ValueError):
                hide.curve(data[name][1:], count, hide.TICKS)


@unittest.skipUnless(os.getenv("FOREST_HIDE"), "Set FOREST_HIDE to the hiding GLB")
class HidePlayback(EquippedMotion, SampledMotion, unittest.TestCase):
    variable = "FOREST_HIDE"
    previous = "FOREST_BEFORE_HIDE"
    actions = (hide.HIDDEN, hide.RISE)
    replaced = (hide.RISE,)

    def test_clocks_and_shared_poses(self):
        hidden, rise = (self.clips[k] for k in self.actions)
        h, r = hidden["extras"], rise["extras"]
        hide.check_clocks(h, r)
        with self.assertRaises(ValueError):
            hide.check_clocks({**h, "loop": False}, r)
        with self.assertRaises(ValueError):
            hide.check_clocks(h, {**r, "frames": r["frames"][:-1]})
        t0, hold, m0 = read_tracks(self.actor, hidden)
        t1, up, m1 = read_tracks(self.actor, rise)
        _, idle, _ = read_tracks(self.actor, self.clips[IDLE])
        self.assertEqual(set(m0.values()) | set(m1.values()), {"LINEAR"})
        np.testing.assert_array_equal(t0, np.array([0, 2 / 25], dtype="<f4"))
        np.testing.assert_array_equal(
            t1[game_keys(r, t1)], (np.r_[hide.TICKS, hide.END] / 25).astype("<f4")
        )
        self.assertEqual(hold.keys(), up.keys())
        self.assertEqual(up.keys(), idle.keys())
        for key, v in up.items():
            np.testing.assert_array_equal(hold[key], v[[0, 0]], err_msg=str(key))
            ref = idle[key][0]
            x = v[[-2, -1]].copy()
            if key[1] == "rotation":
                x[(x @ ref) < 0] *= -1
                self.assertTrue(((v[:-1] * v[1:]).sum(1) > 0).all(), key)
            np.testing.assert_array_equal(x, np.tile(ref, (2, 1)), err_msg=str(key))

    def test_staff_on_back(self):
        self.check_lines(hide.RISE, hide.TICKS, LINES, 1.1)

    def test_support_transfers_to_the_trailing_boot(self):
        a = self.actor
        poses = self.poses[hide.RISE]
        tick = self.clock[hide.RISE] * 25
        joints = np.asarray(a.ids)[a.j[np.arange(len(a.v)), np.argmax(a.w, axis=1)]]
        for side, planted, lift in (
            ("Left", tick <= 3.01, 1.33),
            ("Right", tick >= 2.91, 0.94),
        ):
            foot = a.names[side + "Foot"]
            boot = np.isin(joints, [foot, a.names[side + "ToeBase"]])
            rows = skin_rows(a, np.flatnonzero(boot))
            vertices = skin_batch(rows, poses[:, a.ids] @ a.inv) * self.px
            height = vertices[:, :, 1].min(axis=1)
            np.testing.assert_allclose(height[planted], 0, atol=0.002)
            self.assertAlmostEqual(height.max(), lift, delta=0.003)
            ankle = poses[planted, foot, :3, 3] * self.px
            self.assertLess(np.ptp(ankle[:, [0, 2]], axis=0).max(), 0.002)


if __name__ == "__main__":
    unittest.main()
