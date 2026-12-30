"""Regression tests for the free-hand mace and moving belt attachment."""

import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
from scipy.spatial.transform import Rotation

import tuck_restore_belt as belt
import tuck_restore_stow as stow
import tuck_restore_stow_fit as fit


class StowTests(unittest.TestCase):
    def test_weapon_hidden_when_held_or_covered(self):
        omitted = list(stow.OMIT) + [
            "DyingUpright",
            "DyingCrouched",
            "DyingSword",
            "TransitionWaitingCapeWaitingUpright",
            "TransitionWaitingHiddenWaitingUpright",
        ]
        names = omitted + ["WaitingSword", "WalkingUpright"]
        spans = {name: slice(i * 5, i * 5 + 5) for i, name in enumerate(names)}
        held = np.zeros(5 * len(names), bool)
        held[spans["WaitingSword"]] = True
        active = stow.select(held, spans)
        self.assertFalse((active & held).any())
        self.assertTrue(active[spans["WalkingUpright"]].all())
        for name in stow.OMIT:
            self.assertFalse(active[spans[name]].any())
        np.testing.assert_array_equal(active[spans["DyingUpright"]], [1, 1, 1, 0, 0])
        np.testing.assert_array_equal(
            active[spans["TransitionWaitingCapeWaitingUpright"]], [0, 1, 1, 1, 1]
        )

    @patch("tuck_restore_stow_fit.px", return_value=1)
    def test_fall_rotates_the_weapon_ordinary_lean_does_not(self, _):
        a = SimpleNamespace(names={"Hips": 0}, transforms=lambda: np.eye(4)[None])
        w = np.tile(np.eye(4), (4, 1, 1, 1))
        w[:, 0, :3, :3] = Rotation.from_euler(
            "x", [[30], [-10], [-30], [-90]], degrees=True
        ).as_matrix()
        _, basis = fit.frame(a, w)
        np.testing.assert_allclose(
            basis[:2], np.tile(np.eye(3), (2, 1, 1)), atol=1.0e-8
        )
        np.testing.assert_allclose(
            basis[2], Rotation.from_euler("x", -10, degrees=True).as_matrix()
        )
        np.testing.assert_allclose(basis[-1], w[-1, 0, :3, :3])

    def test_outlying_arrow_highlights_do_not_drag_the_belt_between_clips(self):
        hip = np.tile([0.0, 22.0, 0.0], (4, 1))
        Q = np.tile(np.eye(3), (4, 1, 1))
        obs = np.array(
            [[-1.0, 20.0, 12.0], [-1.0, 20.0, 12.0], [9.0, 42.0, 4.0], [np.nan] * 3]
        )
        center = stow.centers(hip, Q, {"first": slice(0, 2), "next": slice(2, 4)}, obs)
        np.testing.assert_allclose(center[:2], np.tile([-1.1, -2.15, 11.85], (2, 1)))
        np.testing.assert_allclose(center[2:], np.tile([-1.4, -2.6, 11.4], (2, 1)))

    def test_shell_places_the_head_in_front_of_the_garment(self):
        x, y = np.meshgrid(np.linspace(-5, 5, 51), np.linspace(-18, 6, 121))
        v = np.stack([x, y, np.full_like(x, 10)], axis=-1).reshape(-1, 3)
        tip, down = stow.shell(
            v, np.array([0.0, -2.0, 12.0]), np.array([0.0, 24.0, 0.0]), np.eye(3)
        )
        self.assertGreater(tip[2], 12.0)
        self.assertGreater((tip + down * fit.LENGTH)[2], 10.56)
        np.testing.assert_allclose(down, [0.0, -1.0, 0.0], atol=1.0e-8)
        with self.assertRaisesRegex(ValueError, "robe"):
            stow.shell(v[:2], np.zeros(3), np.zeros(3), np.eye(3))

    def test_project_moves_both_keys_at_a_midpoint_contact(self):
        rows = np.array([[0, 1, 0.5, 0.0, 0.0, 1.0, 0.4]])
        spans = {"a": slice(0, 2), "b": slice(2, 3)}
        step = fit.project(rows, spans, np.ones(3, bool), 0.81)
        self.assertGreater(step[0, 2], 0.396)
        np.testing.assert_allclose(step[0], step[1])
        np.testing.assert_allclose(step[2], 0)
        np.testing.assert_allclose(step[:, :2], 0)
        np.testing.assert_array_equal(
            fit.project([], spans, np.ones(3, bool), 0.81), np.zeros((3, 3))
        )

    @patch.object(fit, "px", return_value=1.0)
    def test_swept_head_clears_a_skinned_panel_before_the_weapon_is_hidden(self, _):
        # A six-vertex head breaks the front plane by 0.3 pixels. The next
        # key hides it, so the first interpolated span must still be checked.
        head = np.vstack([np.eye(3), -np.eye(3)]) * 1.2 + [0, fit.HEAD, 0]
        prim = SimpleNamespace(attributes=SimpleNamespace(POSITION=head))
        panel = np.mgrid[-3:4, -15:1].reshape(2, -1).T
        v = np.column_stack([panel, np.full(len(panel), 10)])
        channel = SimpleNamespace(
            sampler=0, target=SimpleNamespace(node=0, path="translation")
        )
        sampler = SimpleNamespace(
            output=np.tile([0.0, 20.0, 0.0], (3, 1)), interpolation="LINEAR"
        )
        clip = SimpleNamespace(
            name="test", extras={"loop": False}, channels=[channel], samplers=[sampler]
        )
        actor = SimpleNamespace(
            a=SimpleNamespace(
                scenes=[SimpleNamespace(nodes=[0, 1])],
                meshes=[SimpleNamespace(primitives=[prim])],
                animations=[clip],
            ),
            nodes=[
                SimpleNamespace(
                    name=name,
                    scale=None,
                    translation=None,
                    rotation=None,
                    children=[],
                    mesh=0,
                )
                for name in ("Hips", "Mace")
            ],
            names={"Hips": 0, "Mace": 1},
            get=lambda data: data,
            transforms=lambda: np.tile(np.eye(4), (2, 1, 1)),
            v=v,
            coords=np.column_stack([v, np.ones(len(v))]),
            inv=np.eye(4)[None],
            ids=[0],
            j=np.zeros((len(v), 1), int),
            w=np.ones((len(v), 1)),
        )
        spans = {"test": slice(0, 2)}
        active = np.array([True, False])
        origin = np.tile([0.0, 17.0 - fit.HEAD, 10.9], (2, 1))
        basis = np.tile(np.eye(3), (2, 1, 1))
        skin = fit.weights(actor)

        def contacts():
            return fit.constraints(
                actor,
                spans,
                active,
                origin,
                basis,
                np.ones(len(v), bool),
                skin,
                2,
                False,
            )

        rows = contacts()
        self.assertEqual(set(rows[:, 2]), {0.0, 0.5})
        self.assertTrue((rows[:, 0] == 0).all())
        self.assertAlmostEqual(rows[:, 6].max(), 0.346)
        origin += fit.project(rows, spans, active, 0.81)
        self.assertLess(contacts()[:, 6].max(), 0.01)

    def test_belt_anchor_follows_the_actual_skin_weights(self):
        a = SimpleNamespace(
            ids=[1, 0],
            inv=np.tile(np.eye(4), (2, 1, 1)),
            v=np.zeros((1, 3)),
            w=np.array([[0.25, 0.25, 0.5, 0.0]]),
            j=np.array([[1, 1, 0, 0]]),
            coords=np.array([[0.0, 2.0, 3.0, 1.0]]),
        )
        w = np.tile(np.eye(4), (2, 2, 1, 1))
        w[0, 0, :3, 3] = [0.0, 2.0, 0.0]
        w[1, 1, :3, 3] = [3.0, 0.0, 1.0]
        with patch.object(belt, "ROPE_VERTEX", 0), patch.object(
            belt, "px", return_value=1.0
        ):
            anchor = belt.belt_point(a, w)
        np.testing.assert_allclose(anchor, [[0.0, 3.0, 3.0], [1.5, 2.0, 3.5]])
        actual = fit.weights(a) @ w.transpose(1, 3, 0, 2).reshape(8, -1)
        np.testing.assert_allclose(actual.reshape(2, 4)[:, :3], anchor)

    def test_sling_reaches_the_rope_after_rotation(self):
        anchor = np.array([[-1.0, 24.0, 10.0], [2.0, 17.0, 13.0]])
        grip = np.array([[-1.0, 15.0, 12.0], [1.0, 11.0, 11.0]])
        basis = Rotation.from_euler("yx", [[9, 7], [32, 60]], degrees=True).as_matrix()
        down = np.array([[0.0, -1.0, 0.0], [2.0, -7.0, 3.0]])
        Q = fit.shaft(down, basis)
        np.testing.assert_allclose(np.linalg.det(Q), 1.0)
        np.testing.assert_allclose(
            Q[:, :, 1],
            -np.einsum("nij,nj->ni", basis, down)
            / np.linalg.norm(down, axis=1)[:, None],
        )
        start, quat, scale = belt.strap_pose(anchor, grip, Q)
        end = start + Rotation.from_quat(quat).apply(scale * [0, 1, 0])
        np.testing.assert_allclose(grip + np.einsum("nij,nj->ni", Q, end), anchor)

    @patch.object(stow, "save")
    @patch.object(stow, "sling")
    @patch.object(stow, "px", return_value=1.0)
    def test_stow_reuses_geometry_and_switches_visibility_atomically(
        self, _, sling, save
    ):
        a = SimpleNamespace(names={"Mace": 0}, data=b"")
        c = {
            "name": "test",
            "samplers": [{"input": 0}],
            "channels": [],
            "extras": {"loop": False},
        }
        d = {
            "nodes": [{"mesh": 1}],
            "scenes": [{"nodes": [0]}],
            "animations": [c],
            "accessors": [{"count": 4}],
            "bufferViews": [],
        }
        active = np.array([False, True, False])
        stow.emit(
            a,
            d,
            None,
            {"test": slice(0, 3)},
            Path("demo"),
            active,
            np.zeros((3, 3)),
            np.tile(np.eye(3), (3, 1, 1)),
        )
        self.assertEqual(d["nodes"][1]["mesh"], d["nodes"][0]["mesh"])
        self.assertEqual(d["nodes"][1]["scale"], [0, 0, 0])
        self.assertEqual(c["samplers"][0], {"input": 0})
        self.assertEqual(
            [s["interpolation"] for s in c["samplers"][1:]],
            ["LINEAR", "LINEAR", "STEP"],
        )
        scale = np.frombuffer(save.call_args.args[2], dtype="<f4")[-12:].reshape(4, 3)
        np.testing.assert_array_equal(scale, np.repeat([[0], [1], [0], [0]], 3, axis=1))
        sling.assert_called_once()

    def test_wrong_actor_and_in_place_rejected(self):
        p = Path("Friar Tuck.glb")
        with self.assertRaisesRegex(ValueError, "separate"):
            stow.build(p, p)
        with self.assertRaisesRegex(ValueError, "Friar"):
            stow.build(Path("Robin.glb"), p)


if __name__ == "__main__":
    unittest.main()
