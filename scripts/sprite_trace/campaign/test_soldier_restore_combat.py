"""Regression checks independent of the shared soldier banks."""

import unittest
from types import SimpleNamespace

import numpy as np
from scipy.spatial.transform import Rotation

from guard_restore_playback import midpoint
from soldier_restore_combat import JOINTS, SIDES, close_segments, enabled, refine
from stock_playback import world_matrices


def synthetic():
    def node(name, v, children):
        return SimpleNamespace(
            name=name, translation=v, children=children, rotation=None, scale=None
        )

    nodes = [node("Root", [0, 0, 0], [1, 6])]
    tr = {}
    for i, side in enumerate(SIDES):
        sign = 2 * i - 1
        for j, v in enumerate(
            ([sign * 2, 0, 0], [sign * 4, 0, 0], [0, -8, 0], [0, 0, 8], [0, 1, 1])
        ):
            name = side + JOINTS[j]
            nodes.append(node(name, v, [len(nodes) + 1] if j != 4 else []))
            if j < 4:
                tr[name, "rotation"] = Rotation.from_euler(
                    "y", [[0], [sign * 10], [0]], degrees=True
                ).as_quat()
    scene = SimpleNamespace(nodes=[0])
    model = SimpleNamespace(
        nodes=nodes,
        names={n.name: i for i, n in enumerate(nodes)},
        a=SimpleNamespace(scenes=[scene]),
    )
    return model, tr


class CombatTests(unittest.TestCase):
    def test_closure(self):
        v = np.array([[[1.0, 0.0, 0.0], [0.0, 2.0, 0.0], [0.0, 0.0, 3.0]]])
        shift = np.array([[0.4, -0.27, 0.1]])
        corrections = close_segments(v, shift)
        after = (corrections @ v[..., None])[..., 0]
        np.testing.assert_allclose((after - v).sum(1), shift, atol=0.00005)
        np.testing.assert_allclose(
            np.linalg.norm(after, axis=2), np.linalg.norm(v, axis=2)
        )

    def test_shared_move(self):
        model, tr = synthetic()
        control = ("Root", "scale")
        tr[control] = np.ones((3, 3))
        inter = {k: "LINEAR" for k in tr}
        inter[control] = "STEP"
        times = np.array([0.0, 0.08, 0.2])
        shift = np.array([[0, 0, 0], [2.0, 1.0, 0.1], [0, 0, 0]])
        fitted = {k: v.copy() for k, v in tr.items()}
        new, post = refine(
            model, 1.0, times, tr, inter, fitted, np.repeat(shift[:, None], 2, axis=1)
        )
        self.assertGreater(len(new), len(times))
        ix = np.searchsorted(new, times)
        np.testing.assert_array_equal(new[ix], times)
        old = world_matrices(model, tr)
        moved = world_matrices(model, post)[ix]
        for side in SIDES:
            hand = model.names[side + "Hand"]
            np.testing.assert_allclose(
                moved[:, hand, :3, 3] - old[:, hand, :3, 3], shift, atol=0.0001
            )
            np.testing.assert_allclose(
                moved[:, hand, :3, :3], old[:, hand, :3, :3], atol=1.0e-6
            )
        np.testing.assert_array_equal(
            midpoint(post[control], False, "STEP"), np.ones((len(new) - 1, 3))
        )

    def test_selection(self):
        for name in [
            "StrikingRoundRightSword",
            "TransitionRaisingSword",
            "ParryingSword",
            "WaitingUpright",
        ]:
            self.assertTrue(enabled(name))
        for name in ["ExtractingArrowSword", "BeingDead", "DrinkingAle"]:
            self.assertFalse(enabled(name))
