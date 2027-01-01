"""Small fixtures for equipment visible only to the sprite rasterizer."""

import unittest
from types import SimpleNamespace

import numpy as np

from sprite_props import bow_projector, sprite_positions, sprite_view


def rig():
    # An unrelated joint precedes the grip. The rigid matrix of a cord
    # follows all the joints in the uploaded palette.
    nodes = [SimpleNamespace(children=[], mesh=None) for _ in range(6)]
    nodes[0].children = [1, 2]
    nodes[3].mesh = 0
    nodes[4].mesh = 1
    data = {
        "grip": 0,
        "bend": 0.25,
        "strings": [
            {"node": 3, "pin": [0, 2, -1], "length": 2},
            {"node": 4, "pin": [0, -2, -1], "length": 2},
        ],
    }
    return SimpleNamespace(
        a=SimpleNamespace(asset=SimpleNamespace(extras={"spriteBow": data})),
        nodes=nodes,
        ids=[5, 0, 1, 2],
    )


class EquipmentTests(unittest.TestCase):
    def test_share_camera_and_light_only(self):
        view = {"camera": [33.625, 0, 0, 1, 1, 2], "light": [-45, 46, 0.28, 0.9]}
        neutral = (0, 0.065, 3, 0, 0, 0, 0.28, 0.9, 2, 33.625, 0, 0, -45, 46, 2, 1, 1)
        expected = list(neutral)
        self.assertEqual(sprite_view(view, None, True), neutral)
        expected[2] = 0
        self.assertEqual(sprite_view(view, None, False), tuple(expected))
        old = (-0.01, 0.08, 1, 0.05, 0.07, 0.25, 0.2, 0, 3, 32, 1, 1, -70, 50, 3, 0, -1)
        for size in (3, 9, 17):
            expected[: min(6, size)] = old[: min(6, size)]
            if size == 17:
                expected[14] = old[14]
            self.assertEqual(sprite_view(view, old[:size], True), tuple(expected))
        for bad in (
            None,
            {},
            dict(view, shadow=[]),
            dict(view, light=[0, 0, True, 0]),
            dict(view, camera=[0] * 5),
        ):
            with self.assertRaises(ValueError):
                sprite_view(bad, old, True)
        with self.assertRaises(ValueError):
            sprite_view(view, old[:4], True)

    def test_outset(self):
        points = np.eye(3, dtype="f")
        normal = np.roll(points, 1, axis=0)
        self.assertIs(points, sprite_positions(points, normal, None))
        self.assertIs(points, sprite_positions(points, normal, {}))
        result = sprite_positions(points, normal, {"spriteOutset": 0.005})
        np.testing.assert_array_equal(points, np.eye(3))
        np.testing.assert_allclose(result, points + 0.005 * normal)
        for value in (False, None, "0.01", -0.01, 0.011, np.nan, np.inf):
            with self.assertRaises(ValueError):
                sprite_positions(points, normal, {"spriteOutset": value})

    def test_pin_and_nock(self):
        actor = rig()
        matrix = np.repeat(np.eye(4, dtype="f")[None], 10, axis=0)
        matrix[1:4, 0, 3] = 3
        matrix[2:4, 2, 3] = -2
        for j, sign in ((7, 1), (8, -1)):
            matrix[j, :3, 3] = [3, sign, -2]
            matrix[j, :3, 1] = [0, -sign / 2, -1]
        before = matrix.copy()
        after = bow_projector(actor)(matrix)
        np.testing.assert_array_equal(matrix, before)
        others = [0, 1, 4, 5, 6, 9]
        np.testing.assert_array_equal(after[others], before[others])
        np.testing.assert_array_equal(after[2:4, 2, 3], [-0.5, -0.5])
        for j, sign in ((7, 1), (8, -1)):
            np.testing.assert_array_equal(after[j, :3, 3], [3, 1.75 * sign, -1.25])
            np.testing.assert_array_equal(after[j] @ [0, 2, 0, 1], [3, 0, -4, 1])
        # Rotation and translation of the whole archer commute with the
        # correction, including when a prop is referenced to a moving root.
        world = np.array(
            [[0, 1, 0, 0.5], [0, 0, 1, 3], [1, 0, 0, -1], [0, 0, 0, 1]], dtype="f"
        )
        np.testing.assert_allclose(bow_projector(actor)(world @ matrix), world @ after)

    def test_invalid_rigs(self):
        actor = rig()
        extra = actor.a.asset.extras
        data = extra.pop("spriteBow")
        self.assertIsNone(bow_projector(actor))
        upper, lower = data["strings"]
        for bad in (
            {"grip": -1},
            {"grip": True},
            {"grip": 3},
            {"grip": 5},
            {"bend": 1.01},
            {"bend": np.nan},
            {"strings": [upper, upper]},
            {"strings": [upper, dict(lower, node=2)]},
            {"strings": [dict(upper, length=0), lower]},
            {"strings": [upper, dict(lower, pin=[1, 2, np.inf])]},
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                extra["spriteBow"] = dict(data, **bad)
                bow_projector(actor)
        extra["spriteBow"] = data
        actor.nodes[0].children.append(1)
        with self.assertRaises(ValueError):
            bow_projector(actor)
