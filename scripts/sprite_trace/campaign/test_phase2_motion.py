"""Small synthetic checks for the suspended passenger solver."""

import unittest
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
import phase2_motion as motion
from scipy.spatial.transform import Rotation


class MovementTests(unittest.TestCase):
    def test_select_respects_rig_and_profile(self):
        names = {
            "TransitionCharging",
            "ExecutingSword",
            motion.DROP,
            "ClimbingLadderUp",
        }
        self.assertEqual(motion.select("Knight01", names), set())
        soldier = motion.select("Soldier A03", names)
        self.assertEqual(soldier, names - {"ExecutingSword"})
        self.assertEqual(
            motion.select("RobinTown", names), names - {"TransitionCharging"}
        )

    def test_suspended_seed_requires_multiview_support(self):
        actor = SimpleNamespace(
            names={
                "Hips": 0,
                "RightUpLeg": 1,
                "RightFoot": 2,
                "LeftUpLeg": 3,
                "LeftFoot": 4,
            }
        )
        pose = np.broadcast_to(np.eye(4), (5, 5, 4, 4)).copy()
        pose[2, 1, :3, 3] = (-16, 34, 10)
        pose[2, 2, :3, 3] = (-22, 12, 8)
        pose[2, 3, :3, 3] = (-8, 34, 12)
        pose[2, 4, :3, 3] = (5, 16, 18)
        values = np.tile([0.0, 0.0, 0.0, 1.0], (6, 1))
        tracks = {(s + "UpLeg", "rotation"): values.copy() for s in motion.SIDES}
        images = np.zeros((5, 16, 128, 128), "f")
        goal = np.mgrid[-24:-12, 10:21, 8:14].reshape(3, -1)
        x, y = (
            np.floor(motion.cameras().reshape(16, 2, 3) @ goal)
            .astype(int)
            .transpose(1, 0, 2)
        )
        with (
            patch.object(motion, "_world", return_value=pose),
            patch.object(motion, "masks", return_value=images),
        ):
            images[2, 0, y[0] + 64, x[0] + 64] = 1
            motion._suspended_seed(actor, tracks, 5, 1.0, "test", None)
            for track in tracks.values():
                np.testing.assert_array_equal(track, values)
            images[2, np.arange(16)[:, None], y + 64, x + 64] = 1
            motion._suspended_seed(actor, tracks, 5, 1.0, "test", None)
        for track in tracks.values():
            np.testing.assert_array_equal(
                track[[0, 1, 3, 4, 5]], values[[0, 1, 3, 4, 5]]
            )
        rot = Rotation.from_quat(tracks["LeftUpLeg", "rotation"][2])
        self.assertLessEqual(rot.magnitude(), 0.851)
        self.assertLess(rot.apply(pose[2, 4, :3, 3] - pose[2, 3, :3, 3])[0], 0)

    def test_drop_reuses_matching_lift_across_quaternion_signs(self):
        original = {("LeftLeg", "rotation"): np.tile([0.0, 0.0, 0.0, 1.0], (6, 1))}
        old = {key: -value[:5] for key, value in original.items()}
        updated = {
            key: Rotation.from_euler("x", [[0.0], [0.2], [0.3], [0.1], [0.0]]).as_quat()
            for key in old
        }
        actor = SimpleNamespace(v=np.eye(3), nodes=[], _lift_solution=(old, updated))
        clip = SimpleNamespace(name=motion.DROP, extras={"frames": range(5)})
        tr = {key: value.copy() for key, value in original.items()}
        motion.hook("RobinHood", clip, actor, tr, original)
        np.testing.assert_array_equal(
            tr["LeftLeg", "rotation"][:5], updated["LeftLeg", "rotation"][::-1]
        )
