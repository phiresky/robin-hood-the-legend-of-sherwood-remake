"""Regression checks for the soldier wrist and finger restoration."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

import numpy as np
import torch
from scipy.sparse import coo_matrix
from scipy.spatial.transform import Rotation

from soldier_restore import build, influences, slot
from soldier_restore_arms import rotations, targets
from soldier_restore_skin import adjust, components, weights


def hand():
    # The rays touch at the web only. One ends farther along the palm, the
    # other projects farther up the hilt. Their bones must move independently.
    v = np.array(
        [
            [0.0, 0.0, 0.0],
            [0.0, 2.0, 0.5],
            [-1.0, 3.0, 1.0],
            [-1.0, 4.0, 0.7],
            [-1.0, 5.0, 1.0],
            [-1.0, 6.0, 1.0],
            [0.1, 4.0, 2.2],
            [0.2, 4.7, 2.4],
        ]
    )
    edges = np.array([(0, 1), (1, 2), (2, 3), (3, 4), (4, 5), (2, 6), (6, 7)])
    length = np.linalg.norm(v[edges[:, 0]] - v[edges[:, 1]], axis=1)
    return v, coo_matrix((length, tuple(edges.T)), shape=(len(v), len(v))).tocsr()


class SoldierRestoreTests(unittest.TestCase):
    def test_finger_and_thumb_are_independent(self):
        v, graph = hand()
        finger, thumb = components(v, graph)
        np.testing.assert_array_equal(finger, [3, 4, 5])
        np.testing.assert_array_equal(thumb, [6, 7])
        w, _, _ = weights(v, graph, finger, thumb)
        np.testing.assert_allclose(w.sum(1), 1)
        np.testing.assert_allclose(w[0], [1, 0, 0, 0, 0, 0])
        np.testing.assert_allclose(w[7], [0, 0, 0, 0, 0, 1])
        np.testing.assert_allclose(w[finger, 5], 0)
        self.assertTrue(np.all((w > 0).sum(1) <= 3))

    def test_connected_mitten_is_rejected(self):
        v, graph = hand()
        link = coo_matrix(([1.0], ([5], [7])), shape=graph.shape)
        with self.assertRaisesRegex(ValueError, "separate thumb"):
            components(v, graph + link)

    def test_weight_budget_includes_forearm(self):
        joint_ids = np.arange(11, 18)
        joint, w = influences(
            joint_ids, np.array([[0.4, 0.35, 0.25, 0, 0, 0]]), np.array([0.15])
        )
        np.testing.assert_allclose(w.sum(), 1)
        self.assertAlmostEqual(w[joint == 17].item(), 0.15)
        with self.assertRaisesRegex(ValueError, "four active"):
            influences(
                joint_ids, np.array([[0.4, 0.3, 0.2, 0.1, 0, 0]]), np.array([0.15])
            )

    def test_cuff_share_preserves_finger_blend_and_other_vertices(self):
        a = SimpleNamespace(
            j=np.array([[7, 2, 4, 1], [4, 2, 7, 1]]),
            w=np.array([[0.2, 0.4, 0.2, 0.2], [0.2, 0.35, 0.15, 0.3]]),
        )
        adjust(a, 7, np.array([0.2, 0.15]), np.array([0]), np.array([0.1]))
        np.testing.assert_allclose(a.w[0], [0.3, 0.35, 0.175, 0.175])
        np.testing.assert_allclose(a.w[1], [0.2, 0.35, 0.15, 0.3])

    def test_skin_updates_reject_interleaved_views_and_nan_weights(self):
        weights = np.array([[0.4, 0.3, 0.2, 0.1]], dtype="<f4")
        a = SimpleNamespace(get=lambda _: weights)
        view = {"byteLength": weights.nbytes, "byteOffset": 32}
        doc = {"accessors": [{"bufferView": 0}], "bufferViews": [view]}
        self.assertEqual(slot(a, doc, 0, weights), 32)
        view["byteStride"] = 20
        with self.assertRaisesRegex(ValueError, "layout"):
            slot(a, doc, 0, weights)
        del view["byteStride"]
        weights[0, 1] = np.nan
        with self.assertRaisesRegex(ValueError, "layout"):
            slot(a, doc, 0, weights)

    def test_held_hand_arc_moves_only_the_wrist(self):
        free, arc, power = targets(
            "Soldier B",
            "Right",
            "TransitionWaitingSwordParryingSword",
            np.array([0.0, 0.56, 1.5]),
        )
        np.testing.assert_allclose(free, 0)
        np.testing.assert_allclose(arc[[0, -1]], 0)
        self.assertGreater(np.linalg.norm(arc[1]), 0.5)
        np.testing.assert_allclose(power, [0, 90, 0])

    def test_pointing_moves_the_free_hand_then_settles(self):
        free, arc, power = targets(
            "Soldier A", "Right", "Pointing", np.array([0, 0.6, 3.0, 8.32, 9])
        )
        np.testing.assert_allclose(arc, 0)
        np.testing.assert_allclose(power, 0)
        np.testing.assert_allclose(free[[0, 2, 4]], 0)
        self.assertTrue(np.all(free[[1, 3], 0] < 0))

    def test_rotations_match_glb_and_have_a_finite_derivative_at_rest(self):
        v = torch.tensor(
            [[[0.0, 0.0, 0.0], [0.5, 0.1, -0.4], [0.2, -0.3, 0.1], [0.0, 0.4, 0.0]]],
            dtype=torch.float64,
            requires_grad=True,
        )
        q = np.column_stack([v.detach().numpy().reshape(4, 3) / 2, np.ones(4)])
        matrix = rotations(v)
        np.testing.assert_allclose(
            matrix.detach().numpy()[0], Rotation.from_quat(q).as_matrix(), atol=1.0e-12
        )
        matrix[0, :, 1, 0].sum().backward()
        self.assertTrue(torch.isfinite(v.grad).all())
        self.assertAlmostEqual(v.grad[0, 0, 2].item(), 1.0)

    def test_input_and_hard_link_are_protected(self):
        with TemporaryDirectory() as work:
            path = Path(work) / "Soldier A.glb"
            path.write_bytes(b"untouched")
            link = path.parent / "other" / path.name
            link.parent.mkdir()
            link.hardlink_to(path)
            for dst in (path, link):
                with self.assertRaisesRegex(ValueError, "separate output"):
                    build(path, dst)
            self.assertEqual(path.read_bytes(), b"untouched")
