"""Trunk tests. TRUNK_SOURCE enables the full playback GLB check."""

import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from scipy.spatial.transform import Rotation as R

from carryfit import subset
from cast_export import Model, game_keys
from stock_playback import world_matrices
from trunk_posture import CHAIN, build, compensate, cumulative, refine, solve


class TrunkTest(unittest.TestCase):
    def test_limit_with_opposing_and_repeated_local_turns(self):
        def yaw(angles):
            return R.from_euler("y", np.array(angles)[:, None], degrees=True)

        local = [yaw([20, 140, -77, 140]), yaw([10, 25, 77, 25]), yaw([5, 4, 0, 4])]
        turns, changed = solve(local)
        np.testing.assert_array_equal(changed, [False, True, True, True])
        q = R.identity(4)
        for i, r in enumerate(local):
            post = turns[i].inv() * r * turns[i + 1]
            self.assertLess(np.degrees(post.magnitude()).max(), 45)
            q = q * post
        projected = q.as_rotvec(degrees=True)[:, 1]
        np.testing.assert_allclose(projected, [35, 93, 0, 93], atol=0.001)
        np.testing.assert_array_equal(q.as_quat()[1], q.as_quat()[3])

    def test_preserve_off_axis_attached_branch_and_interpolation(self):
        children = [["Spine02"], ["Spine01"], ["Spine"], ["LeftShoulder"]]
        times = np.array([0, 0.12], dtype="f")
        source = {
            (n, "rotation"): R.identity(2).as_quat() for n in (*CHAIN, "LeftShoulder")
        }
        for n in (*CHAIN[1:], "LeftShoulder"):
            source[n, "translation"] = np.array([[6.0, 11.0, 0.0]] * 2)
        source["Spine", "rotation"] = R.from_rotvec(
            [[0, 0, 0], [0.4, 1.8, 0]]
        ).as_quat()
        corrected = {(n, "rotation"): R.identity(2).as_quat() for n in CHAIN}
        fit = compensate(source, corrected, children)
        clock, fit = refine(times, source, fit, children)
        self.assertGreater(len(clock), 2)
        np.testing.assert_array_equal(clock[[0, -1]], times)
        turn = R.from_rotvec((clock / times[-1])[:, None] * np.array([0.4, 1.8, 0.0]))
        expected = turn.apply(source["LeftShoulder", "translation"][0])
        actual = cumulative(fit)[-1].apply(fit["LeftShoulder", "translation"])
        np.testing.assert_allclose(actual, expected, atol=1e-5)
        np.testing.assert_allclose(
            R.from_quat(fit["LeftShoulder", "rotation"]).as_matrix(),
            turn.as_matrix(),
            atol=1e-6,
        )

    @unittest.skipUnless(os.getenv("TRUNK_SOURCE"), "Requires campaign GLB")
    def test_world_contacts_and_clock(self):
        src = Path(os.environ["TRUNK_SOURCE"])
        with TemporaryDirectory() as tmp:
            dst = Path(tmp) / src.name
            changes = build(src, dst)
            before, after = Model(src), Model(dst)
        self.assertEqual(before.nodes, after.nodes)
        a, _ = subset(src, ())
        ids = [i for i, n in enumerate(a.nodes) if n.name not in CHAIN]

        def sample(model, clip, times):
            keys = model.get(clip["samplers"][0]["input"]).ravel()
            idx = np.searchsorted(keys, times)
            np.testing.assert_array_equal(times, keys[idx])
            tr = {}
            for ch in clip["channels"]:
                name = model.nodes[ch["target"]["node"]]["name"]
                kind = ch["target"]["path"]
                s = clip["samplers"][ch["sampler"]]
                tr[name, kind] = model.get(s["output"])[idx]
            return world_matrices(a, tr)[:, ids]

        for c, d in zip(before.doc["animations"], after.doc["animations"], strict=True):
            self.assertEqual(c["name"], d["name"])
            self.assertEqual(c["extras"], d["extras"])
            if c["name"] not in changes:
                continue
            ts = before.get(c["samplers"][0]["input"]).ravel()
            full = after.get(d["samplers"][0]["input"]).ravel()
            np.testing.assert_array_equal(
                ts[game_keys(c["extras"], ts)], full[game_keys(d["extras"], full)]
            )
            np.testing.assert_allclose(
                sample(before, c, ts), sample(after, d, ts), atol=1e-5
            )
