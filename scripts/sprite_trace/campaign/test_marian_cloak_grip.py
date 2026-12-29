"""Check anatomical controls and glTF contact sampling on small synthetic inputs."""

import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import marian_cloak_grip as grip
import marian_cloak_hands as hands
import marian_cloak_playback as play
import numpy as np
from scipy.spatial.transform import Rotation


class Hands(unittest.TestCase):
    def test_articulation_weights(self):
        height = np.arange(0, 201)
        v = np.column_stack(
            [np.zeros(len(height)), -height, np.linspace(0, 90, len(height))]
        )
        for chart in hands.CHARTS.values():
            for thumb in (0.0, 0.3, 1.0):
                weights = hands.fingers(v, np.full(len(v), thumb), chart)
                np.testing.assert_allclose(weights.sum(1), 1)
                self.assertGreaterEqual(weights.min(), -1e-14)
                np.testing.assert_array_equal(weights[0], [1, 0, 0, 0, 0, 0])
                np.testing.assert_allclose(
                    weights[-1], [0.0, 0.0, 0.0, 1 - thumb, 0.0, thumb], atol=1.0e-14
                )

    def test_split_only_requested_influence(self):
        J = np.array([[4, 5, 0, 0], [4, 5, 0, 0], [4, 5, 0, 0]])
        W = np.tile([0.75, 0.25, 0.0, 0.0], (3, 1))
        hands.split_weight(J, W, [0, 1], 4, [6, 7], np.tile([0.2, 0.8], (2, 1)))
        np.testing.assert_array_equal(J[:2], [[7, 5, 6, 0]] * 2)
        np.testing.assert_allclose(W[:2], [[0.60, 0.25, 0.15, 0]] * 2)
        np.testing.assert_array_equal(J[-1], [4, 5, 0, 0])
        np.testing.assert_array_equal(W[-1], [0.75, 0.25, 0, 0])

    def test_cuff_matches_end_pose(self):
        # A quarter turn and a bend must both reach the original hand end.
        forearm = np.eye(4)
        hand = np.eye(4)
        hand[:3, 3] = [0, -0.23, 0]
        world = np.stack([forearm, hand])
        sleeve = [(2, 2, 0.25), (3, 3, 0.50), (4, 4, 0.85), (5, 5, 1.0)]
        bridge = hands.Bridge(sleeve, 0, forearm, np.array([0, -0.26, 0]), hand)
        rotation = np.array([0.3, np.pi / 2, -0.18])
        shift = np.array([0.025, 0.008, 0])
        expected = np.eye(4)
        expected[:3, :3] = Rotation.from_rotvec(rotation).as_matrix()
        expected[:3, 3] = shift
        p = forearm
        for n, r, t in hands.cuff_pose(world, 1, bridge, rotation, shift):
            local = np.eye(4)
            local[:3, :3] = Rotation.from_rotvec(r).as_matrix()
            local[:3, 3] = t
            p = p @ local
            self.assertAlmostEqual(float(np.linalg.det(p[:3, :3])), 1)
        np.testing.assert_allclose(p @ hand, hand @ expected, atol=1.0e-12)

    def test_reverse_direction(self):
        v = np.array([0.3, 0.4, 0]) / 0.5
        np.testing.assert_allclose(hands.parallel(v, -v).apply(v), -v, atol=1.0e-12)

    def test_hidden_sword_follows_wrist_before_draw(self):
        w = np.tile(np.eye(4), (3, 1, 1, 1))
        w[0, 0, 0, 3] = 0.1
        tr = {
            ("Sword", "scale"): np.array([[0, 0, 0], [1, 1, 1], [1, 1, 1]]),
            ("Sword", "translation"): np.array(
                [[2.0, 0, 0], [0.04, 0, 0], [0.04, 0, 0]]
            ),
            ("Sword", "rotation"): np.tile([0.0, 0.0, 0.0, 1.0], (3, 1)),
        }
        out = {}

        def write(name, kind, val):
            out[name, kind] = val

        grip.stash_hidden(w, tr, write, "Sword", np.zeros((3, 3)), np.zeros((3, 3)), 0)
        np.testing.assert_allclose(
            out["Sword", "translation"][:, 0], [0.14, 0.04, 0.04]
        )
        self.assertNotIn(("Sword", "scale"), out)


class Playback(unittest.TestCase):
    def test_stages_do_not_overwrite_source(self):
        p = Path("LadyMarian.glb")
        for build in (grip.build, play.build):
            with self.assertRaises(ValueError):
                build(p, p)
            with self.assertRaises(ValueError):
                build(Path("Robin.glb"), p)

    def test_antipodal_quaternions_and_irregular_times(self):
        q = Rotation.from_rotvec([0.1, -0.2, 1.0]).as_quat()
        np.testing.assert_allclose(play.middle(np.stack([q, -q]), True), [q])
        t = np.array([0, 0.04, 0.2, 0.6], dtype="<f4")
        dense = play.insert(t, play.middle(t), np.array([True, False, True]))
        np.testing.assert_array_equal(dense[[0, 2, 3, 5]], t)
        np.testing.assert_allclose(dense, [0, 0.02, 0.04, 0.2, 0.4, 0.6])

    def test_parallel_segment(self):
        q = np.array([[0.0, 0.0, 0.0, 1.0]])
        x = np.array([[1.0, 0.0, 0.0]])
        target = play.y_axis(q, x)
        np.testing.assert_allclose(
            Rotation.from_quat(target).as_matrix()[:, :, 1], x, atol=1e-12
        )
        with self.assertRaises(ValueError):
            play.y_axis(q, np.zeros_like(x))

    def test_bow_release_uses_original_event(self):
        bend = np.array([0.0, 0.0, 0.5, np.sqrt(0.75)])
        open_hand = np.array([0.0, 0.0, 0.0, 1.0])
        tr = {
            ("Bow", "scale"): np.ones((4, 3)),
            ("ExtractionArrow", "scale"): np.tile([1, 1, 0, 0], (3, 1)).T,
            ("RightKnuckle", "rotation"): np.stack([bend, bend, open_hand, open_hand]),
            ("LeftKnuckle", "rotation"): np.stack([bend, bend, open_hand, open_hand]),
        }
        gate = play.conditions(tr)
        np.testing.assert_array_equal(gate["Bow"], [True, True, False])
        np.testing.assert_array_equal(gate["loaded"], [True, False, False])
        np.testing.assert_array_equal(gate["flight"], [False, True, False])

    def test_closed_hand_arc_and_free_object(self):
        a = SimpleNamespace(names={"RightGrip": 0})
        old = np.tile(np.eye(4), (2, 1, 1, 1))
        old[1, 0, :3, :3] = Rotation.from_rotvec([0, 0, np.pi / 2]).as_matrix()
        mid = np.tile(np.eye(4), (1, 1, 1, 1))
        mid[0, 0, :3, :3] = Rotation.from_rotvec([0, 0, np.pi / 4]).as_matrix()
        tr = {
            ("Sword", "rotation"): Rotation.from_matrix(old[:, 0, :3, :3]).as_quat(),
            ("Sword", "translation"): np.array([[0.1, 0, 0], [0, 0.1, 0]]),
            ("Sword", "scale"): np.array([[1.0, 1.0, 1.0], [0.0, 0.0, 0.0]]),
        }
        mode = {k: ("STEP" if k[1] == "scale" else "LINEAR") for k in tr}
        for held in [False, True]:
            with patch.object(play, "world_matrices", side_effect=[old, mid]):
                out, err = play.solve(a, tr, mode, {"Sword": np.array([held])})
            t = 0.1 / np.sqrt(2) if held else 0.05
            np.testing.assert_allclose(out["Sword", "translation"], [[t, t, 0]])
            np.testing.assert_array_equal(out["Sword", "scale"], [[1, 1, 1]])
            self.assertAlmostEqual(float(err[0]), np.sqrt(2) * (t - 0.05))


if __name__ == "__main__":
    unittest.main()
