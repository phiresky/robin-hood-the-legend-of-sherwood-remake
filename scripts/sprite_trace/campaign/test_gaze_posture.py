"""Neck and gaze constraints. Set GAZE_SOURCE for a real playback GLB."""

import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from scipy.spatial.transform import Rotation as R

from gaze_posture import Model, build, solve


class Gaze(unittest.TestCase):
    def test_saturated_and_opposing_joints(self):
        lower = R.from_rotvec(
            [[0, 172, 0], [0, -172, 0], [-132, 19, 10], [0, 30, 0]], degrees=True
        )
        upper = R.from_rotvec(
            [[0, -40, 0], [0, 40, 0], [120, 0, 0], [0, 10, 0]], degrees=True
        )
        a, b, mask = solve(lower, upper)
        np.testing.assert_array_equal(mask, [True, True, True, False])
        gaze = (a * b).as_rotvec(degrees=True)
        self.assertGreater(gaze[0, 1], 80)
        np.testing.assert_allclose(gaze[1], -gaze[0])
        np.testing.assert_allclose(
            gaze[2:], (lower * upper).as_rotvec(degrees=True)[2:], atol=1e-8
        )
        self.assertLess(np.degrees(a.magnitude()).max(), 55)
        self.assertLess(np.degrees(b.magnitude()).max(), 45)

    def test_constraint_is_pose_local_and_quaternion_sign_invariant(self):
        rng = np.random.default_rng(42)
        q = rng.normal(size=(500, 2, 4))
        a, b, mask = solve(R.from_quat(q[:, 0]), R.from_quat(q[:, 1]))
        x, y, test = solve(R.from_quat(-q[::-1, 0]), R.from_quat(q[::-1, 1]))
        np.testing.assert_array_equal(mask[::-1], test)
        for expected, result in ((a, x), (b, y)):
            np.testing.assert_allclose(
                expected.as_matrix()[::-1], result.as_matrix(), atol=1e-9
            )
        self.assertLessEqual(np.degrees((a * b).magnitude()).max(), 83)
        self.assertLess(np.degrees(a.magnitude()).max(), 60)
        self.assertLess(np.degrees(b.magnitude()).max(), 50)

    @unittest.skipUnless(os.getenv("GAZE_SOURCE"), "Requires campaign GLB")
    def test_only_head_and_neck_rotations_change(self):
        src = Path(os.environ["GAZE_SOURCE"])
        with TemporaryDirectory() as tmp:
            dst = Path(tmp) / src.name
            build(src, dst)
            before, after = Model(src), Model(dst)
        self.assertEqual(before.nodes, after.nodes)
        self.assertEqual(before.doc["asset"], after.doc["asset"])
        for a, b in zip(before.doc["images"], after.doc["images"], strict=True):
            self.assertEqual(before.view(a["bufferView"]), after.view(b["bufferView"]))

        def tracks(model, clip):
            for channel in clip["channels"]:
                target = channel["target"]
                sampler = clip["samplers"][channel["sampler"]]
                yield (
                    (model.nodes[target["node"]]["name"], target["path"]),
                    model.get(sampler["output"]),
                )

        for a, b in zip(before.doc["animations"], after.doc["animations"], strict=True):
            self.assertEqual(a["name"], b["name"])
            self.assertEqual(a["extras"], b["extras"])
            np.testing.assert_array_equal(
                before.get(a["samplers"][0]["input"]),
                after.get(b["samplers"][0]["input"]),
            )
            old = dict(tracks(before, a))
            for key, values in tracks(after, b):
                if (
                    key not in [("neck", "rotation"), ("Head", "rotation")]
                    or "Anonymous" in a["name"]
                ):
                    np.testing.assert_array_equal(old[key], values)
