"""Check the staff, bow and free hand through the one-handed kip-up."""

import os
import unittest

import numpy as np

import forest_bow_fall as hit
import forest_fall as fall
import forest_rise_bow as rise
from forest_load import LOAD
from forest_rise import armed_path
from guard_restore_playback import read_tracks
from leg_posture import orientation
from stock_playback import world_matrices
from test_forest_bow_fall import CarriedBow
from test_forest_rise import Recovery

# Measured staff center and signed axis in the ten sprite poses.
STOWED = np.array(
    [
        [-0.675569, -0.574944, -8.291662, 0.455128, 0.008447, -0.890386],
        [0.223325, 0.559632, -6.948937, 0.487536, -0.047119, -0.87183],
        [0.254957, 0.206157, -5.440794, 0.512245, -0.021902, -0.85856],
        [0.020033, 4.078272, 0.082796, 0.508807, -0.141869, -0.849111],
        [0.34974, 7.445516, -1.929721, 0.503124, -0.255447, -0.825599],
        [0.742664, 15.955272, -7.763008, 0.605016, -0.217818, -0.76584],
        [6.000023, 27.473803, -6.514072, -0.070015, 0.838798, 0.539923],
        [4.894511, 24.823388, -0.848785, -0.359562, 0.716153, 0.598197],
        [6.500511, 30.290726, 0.476357, -0.056746, 0.865851, 0.497073],
        [5.332989, 35.248598, 0.249078, 0.133464, 0.857195, 0.497397],
    ]
)

# Handle position, limb axis and curvature from the three images before
# the common loading pose. The five earlier vault poses show a stowed bow.
BOW = np.array(
    [
        [3.19, 46.29, 8.61, 0.47, 0.46, -0.76, 0.56, 0.51, 0.66],
        [-10.05, 24.33, 19.37, -0.5, 0.87, 0.01, 0.57, 0.32, 0.76],
        [-10.03, 30.86, 17.48, -0.56, 0.82, -0.08, 0.27, 0.28, 0.92],
    ]
)
RIGHT = np.array([[-9.8, 43.8, -8.3], [-18.1, 22.5, -7.4], [-10.8, 39.0, -10.9]])


class Controls(unittest.TestCase):
    def test_ready_offsets(self):
        rows = rise.controls()[rise.RISE]
        t = np.linspace(0, rise.END, 1001)
        poses = armed_path(rows, external_staff=False)(t)
        np.testing.assert_array_equal(poses[:, -2], 1)
        settle = rise.settle(rows)(t)
        self.assertAlmostEqual(settle[0], 0.0)
        self.assertAlmostEqual(settle[-1], 1.0)
        self.assertGreaterEqual(np.diff(settle).min(), -1e-10)
        values = list(rows["settle"])
        values[2] = 0.5
        with self.assertRaises(ValueError):
            rise.settle({**rows, "settle": values})


@unittest.skipUnless(
    os.getenv("FOREST_RISE_BOW"), "Set FOREST_RISE_BOW to the exported GLB"
)
class Playback(CarriedBow, Recovery, unittest.TestCase):
    variable = "FOREST_RISE_BOW"
    previous = "FOREST_BEFORE_RISE_BOW"
    motion = rise
    actions = tuple(rise.ACTIONS)
    rest = hit.REST
    bind_translations = ("LeftShoulder", "RightShoulder")

    def test_staff_path(self):
        ticks = np.r_[0, 2, 5, 9, 12, 14, 16, 18, 22, 25]
        self.check_lines(rise.RISE, ticks, STOWED, 2.4)

    def test_hands_after_landing(self):
        t = self.clock[rise.RISE] * 25
        w = self.poses[rise.RISE][np.searchsorted(t, np.array([16, 18, 22]) - 1e-5)]
        n = self.actor.names
        origin = w[:, n["SpriteOrigin"], :3, 3]
        glove = (w[:, n["RightGrasp"], :3, 3] - origin) * self.px
        self.assertLess(np.linalg.norm(glove - RIGHT, axis=1).max(), 2.45)
        bow = w[:, n["Bow"]]
        h = (bow[:, :3, 3] - origin) * self.px
        m = orientation(bow)
        self.assertLess(np.linalg.norm(h - BOW[:, :3], axis=1).max(), 3.6)
        self.assertLess(
            21.0 * np.linalg.norm(m[:, :, 1] - BOW[:, 3:6], axis=1).max(), 2.2
        )
        self.assertGreater((m[:, :, 2] * BOW[:, 6:]).sum(1).min(), 0.82)

    def test_loading_seam(self):
        _, ready, _ = read_tracks(self.actor, self.clips[LOAD])
        target = world_matrices(self.actor, {k: v[:1] for k, v in ready.items()})[0]
        end = self.poses[rise.RISE][-1]
        for name in (
            *fall.BONES,
            "Bow",
            "Top string",
            "Bottom string",
            "Quiver mount",
            "Staff",
            "LeftGrasp",
            "RightGrasp",
            "SpriteOrigin",
        ):
            k = self.actor.names[name]
            np.testing.assert_allclose(end[k], target[k], atol=2e-5, err_msg=name)


if __name__ == "__main__":
    unittest.main()
