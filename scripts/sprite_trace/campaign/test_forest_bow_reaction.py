"""Contact and timing regressions for forest Robin's bow extraction and forward death."""

import os
import unittest
from pathlib import Path

import numpy as np

import forest_arrow
from carryfit import subset
from cast_export import game_keys
from forest_bow_reaction import (
    ACTIONS,
    CONTACT,
    DEAD,
    DIE,
    LOAD,
    PULL,
    STEPS,
    clock,
    fits,
    pin,
)
from forest_contacts import withdrawal
from forest_sling import quiver
from forest_wait import check
from guard_restore_playback import read_tracks
from halberd import prop_scale
from mesh_contacts import intersects
from sling_clearance import prop
from stock_playback import world_matrices


class BowReactions(unittest.TestCase):
    def test_exact_native_and_dense_keys(self):
        extras = {"frames": [[1, 0, 0], [2, 0, 0], [4, 2, 1]]}
        old = np.r_[0, np.linspace(0.08, 0.2, 17), 0.4].astype("f")
        dense, keys = clock(extras, old)
        self.assertEqual(len(dense), 2 * STEPS + 2)
        np.testing.assert_array_equal(keys, [0, 1, 17])
        np.testing.assert_array_equal(
            dense[game_keys(extras, dense)], old[[0, 1, 17, 18]]
        )
        self.assertTrue(np.isin(old, dense).all())
        with self.assertRaises(ValueError):
            clock(extras, np.insert(old, 1, 0.021))

    def test_fit_lengths_and_quaternions(self):
        data = fits()
        for name, count in [(DIE, 7)]:
            v = np.asarray(data[name]["carry"])
            self.assertEqual(v.shape, (4 * count + 1, 14))
            self.assertTrue(np.isfinite(v).all())
            for node in ("LeftArm", "LeftForeArm", "LeftHand"):
                q = np.asarray(data[name][node])
                self.assertEqual(q.shape, (STEPS * count + 1, 4))
                np.testing.assert_allclose(np.linalg.norm(q, axis=1), 1.0, atol=2e-6)

    @unittest.skipUnless(
        os.getenv("FOREST_REACTION"),
        "Set FOREST_REACTION to the uncompressed review file",
    )
    def test_shared_poses_and_grips(self):
        a, d = subset(Path(os.environ["FOREST_REACTION"]), ())
        px = prop_scale(a, "RobinHood")
        poses = {}
        for c in d["animations"]:
            name = c["name"]
            if name not in (*ACTIONS, LOAD):
                continue
            times, t, kind = read_tracks(a, c)
            native = game_keys(c["extras"], times)
            w = world_matrices(a, t)
            poses[name] = w[native[:-1]]
            if name == LOAD:
                continue
            np.testing.assert_allclose(
                w[:, a.names["Bow"], :3, 3],
                w[:, a.names["LeftGrasp"], :3, 3],
                atol=1.0e-6,
            )
            if name == PULL:
                self.assertEqual(kind["ExtractionArrow", "scale"], "STEP")
                arrow = w[:, a.names["ExtractionArrow"]]
                self.assertEqual(c["extras"]["actionDone"], 9)
                self.assertTrue(np.all(arrow[:432, :3, :3].any(axis=(1, 2))))
                self.assertFalse(arrow[432:, :3, :3].any())
                tips = pin(a, w[:241], px, CONTACT)
                np.testing.assert_allclose(
                    tips + 1.3 * arrow[:241, :3, 1],
                    px * arrow[:241, :3, 3],
                    atol=1.0e-4,
                )
                for k, m in enumerate(w[:-1]):
                    self.assertLess(withdrawal(m, a.names, px, k / STEPS), 0.02)
        for n, i, b, j in [
            (DIE, 7, DEAD, 0),
            (PULL, 9, LOAD, 0),
            (PULL, 0, PULL, 4),
            (PULL, 1, PULL, 3),
        ]:
            visible = poses[n][i, :, :3, :3].any(axis=(1, 2))
            np.testing.assert_allclose(
                poses[n][i, visible], poses[b][j, visible], atol=2.0e-6
            )

    @unittest.skipUnless(
        os.getenv("FOREST_REACTION_DENSE"),
        "Set FOREST_REACTION_DENSE to check every mesh contact",
    )
    def test_clearance(self):
        a, d = subset(Path(os.environ["FOREST_REACTION_DENSE"]), ())
        px = prop_scale(a, "RobinHood")
        for c in d["animations"]:
            name = c["name"]
            if name not in ACTIONS:
                continue
            _, tr, _ = read_tracks(a, c)
            embedded = True
            for k, m in enumerate(world_matrices(a, tr)[:-1]):
                error, hits = check(a, m, px)
                self.assertLess(error, 0.0001)
                self.assertFalse(hits, (name, k, hits))
                q = quiver(a, m, px)
                shaft = prop(a, m, "Staff", px)
                self.assertGreaterEqual(q[0][:, 1].min(), 0.0, (name, k))
                self.assertGreaterEqual(shaft[0][:, 1].min(), 0.0, (name, k))
                skin = a.skin(m) * px
                for node in ("Bow", "Top string", "Bottom string", "ExtractionArrow"):
                    axis = m[a.names[node], :3, :3]
                    if not axis.any():
                        continue
                    p = (
                        forest_arrow.geometry(a, m, px)
                        if node == forest_arrow.ARROW
                        else prop(a, m, node, px)
                    )
                    tag = (name, k, node)
                    self.assertGreaterEqual(p[0][:, 1].min(), 0.0, tag)
                    self.assertFalse(intersects(*p, axis, *q), tag)
                    self.assertFalse(intersects(*p, axis, *shaft), tag)
                    crosses = intersects(*p, axis, skin, a.faces)
                    if node == "ExtractionArrow":
                        self.assertEqual(name, PULL)
                        if k <= 5 * STEPS:
                            self.assertTrue(crosses, tag)
                        if k >= 6 * STEPS or not embedded:
                            self.assertFalse(crosses, tag)
                        embedded = crosses
                        for other in ("Bow", "Top string", "Bottom string"):
                            self.assertFalse(
                                intersects(*p, axis, *prop(a, m, other, px)), tag
                            )
                    else:
                        self.assertFalse(crosses, tag)
