import unittest

import numpy as np
from scipy.spatial.transform import Rotation

from cast_export import game_keys
from guard_restore_ik import apply, unit
from guard_restore_playback import insert
from john_restore import layout
from john_restore_playback import active_intervals, align, roll, sample


class StaffPlayback(unittest.TestCase):
    def test_roll_preserves_all_centers_and_wrist_orientation(self):
        rng = np.random.default_rng(42)
        source = (
            Rotation.from_rotvec(rng.normal(size=(36, 3)))
            .as_matrix()
            .reshape(12, 3, 3, 3)
        )
        axis = unit(rng.normal(size=(2, 3)))
        moved = roll(source, axis, rng.normal(size=(12, 2)))

        def world(poses):
            a, b, c = poses.transpose(1, 0, 2, 3)
            return a @ axis[0], a @ b @ axis[1], a @ b @ c

        for before, after in zip(world(source), world(moved), strict=True):
            np.testing.assert_allclose(before, after, atol=1e-10)

    def test_contact_keeps_the_arm_segments_rigid(self):
        centers = np.array([[[0.0, 0.0, 0.0], [1, 1, 0], [4, 2, 1], [6, 0, 1]]])
        bases = np.tile(np.eye(3), (1, 4, 1, 1))
        center = np.array([1.0, 0.0, 0.0])
        axis = np.array([0.0, 1.0, 0.0])
        targets = np.array([[6.0, 1.0, 1.0]])
        directions = unit(np.array([[0.25, 1.0, 0.3]]))
        pose = align(centers, bases, center, axis, targets, directions)
        segments = np.concatenate(
            [np.diff(centers, axis=1), center[None, None]], axis=1
        )
        np.testing.assert_allclose(apply(pose, segments).sum(1), targets, atol=0.002)
        np.testing.assert_allclose(pose[:, 3] @ axis, directions, atol=0.001)
        np.testing.assert_allclose(np.linalg.det(pose), 1, atol=1e-8)

    def test_partial_release_is_not_locked(self):
        angle = layout("Right").pivots[0][2]
        curl = Rotation.from_rotvec(
            np.array([[angle, 0, 0], [angle, 0, 0], [0.0, 0, 0], [angle, 0, 0]])
        ).as_quat()
        tr = {("RightCurl1", "rotation"): curl}
        np.testing.assert_array_equal(active_intervals(tr, "Right"), [0])
        self.assertFalse(len(active_intervals(tr, "Left")))

    def test_nonuniform_clock_preserves_step_keys(self):
        extras = {"frames": [[0], [4], [1]]}
        times = np.array([0, 0.04, 0.24, 0.32], dtype="f")
        selected = np.array([True, False, True])
        dense = insert(times, (times[1:] + times[:-1]) / 2, selected)
        key = ("Staff", "scale")
        tr = {key: np.eye(4, 3)}
        out = insert(tr[key], sample(tr, {key: "STEP"})[key], selected)
        np.testing.assert_array_equal(out[game_keys(extras, dense)], tr[key])
        np.testing.assert_array_equal(out[1], out[0])
