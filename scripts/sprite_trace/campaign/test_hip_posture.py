"""Regression tests for extreme thigh flexion and mid-turn leg roll."""

import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from scipy.spatial.transform import Rotation as R

from carryfit import subset
from cast_export import Model, game_keys
from hip_posture import CLIMB, EXECUTE, build, flexion_correction, local_bridge, shifted
from stock_playback import world_matrices


class Hips(unittest.TestCase):
    def test_continuity_at_vertical_fold(self):
        q = R.from_euler(
            "x", np.array([-90, -130, -179, -180, -181, 5, 45])[:, None], degrees=True
        )
        amount = flexion_correction([q, R.identity(len(q))])
        np.testing.assert_array_equal(amount[[0, 1, -2, -1]], 0)
        self.assertTrue(np.all(amount[2:5] > 35))
        self.assertLess(np.abs(np.diff(amount[2:5])).max(), 1)
        np.testing.assert_allclose(
            amount, flexion_correction([R.from_quat(-q.as_quat()), R.identity(len(q))])
        )

    def test_preserve_child_transform_with_nontrivial_bind(self):
        rng = np.random.default_rng(42)
        src = {
            ("Hips", "rotation"): R.random(10, random_state=rng).as_quat(),
            ("Gown", "rotation"): R.random(10, random_state=rng).as_quat(),
            ("Gown", "translation"): rng.normal(size=(10, 3)),
        }
        fit = shifted(src, np.linspace(0, 40, 10), R.random(random_state=rng), ["Gown"])

        def transform(t):
            parent = R.from_quat(t["Hips", "rotation"])
            child = parent * R.from_quat(t["Gown", "rotation"])
            return parent.apply(t["Gown", "translation"]), child.as_matrix()

        for x, y in zip(transform(src), transform(fit), strict=True):
            np.testing.assert_allclose(x, y, atol=1e-8)

    def test_bridge_preserves_anchors_and_uses_real_timing(self):
        tracks = {
            (part, "rotation"): R.from_euler(
                "y", np.array([15, 20, 170, 60, 55])[:, None], degrees=True
            ).as_quat()
            for part in (
                "LeftUpLeg",
                "LeftLeg",
                "LeftFoot",
                "RightUpLeg",
                "RightLeg",
                "RightFoot",
            )
        }
        local_bridge(tracks, np.array([0, 1, 2, 5, 8]), 1, 3)
        for q in tracks.values():
            np.testing.assert_allclose(
                R.from_quat(q).as_rotvec(degrees=True)[:, 1], [15, 20, 30, 60, 55]
            )

    @unittest.skipUnless(
        os.getenv("HIP_SOURCE"), "Set HIP_SOURCE to a restored biped GLB"
    )
    def test_motion_preserves_native_ankles_and_hands(self):
        path = Path(os.environ["HIP_SOURCE"])
        with TemporaryDirectory() as tmp:
            dst = Path(tmp) / path.name
            changes = build(path, dst)
            before, after = Model(path), Model(dst)
        self.assertEqual(before.nodes, after.nodes)
        a, _ = subset(path, ())
        ids = [
            a.names[side + part]
            for side in ("Left", "Right")
            for part in ("Hand", "Foot", "UpLeg")
        ]

        def sample(model, c):
            times = model.get(c["samplers"][0]["input"]).ravel()
            keys = game_keys(c["extras"], times)
            tr = {
                (
                    model.nodes[ch["target"]["node"]]["name"],
                    ch["target"]["path"],
                ): model.get(c["samplers"][ch["sampler"]]["output"])[keys]
                for ch in c["channels"]
            }
            return times[keys], world_matrices(a, tr)[:, ids, :3, 3]

        for c, d in zip(before.doc["animations"], after.doc["animations"], strict=True):
            self.assertEqual(c["name"], d["name"])
            self.assertEqual(c["extras"], d["extras"])
            if c["name"] not in changes:
                continue
            ts, b = sample(before, c)
            dense, u = sample(after, d)
            np.testing.assert_array_equal(ts, dense)
            np.testing.assert_allclose(b, u, atol=1e-5)
        if path.stem == "RobinTown":
            self.assertIn(CLIMB, changes)
        if path.stem == "LittleJohn":
            self.assertIn(EXECUTE, changes)
