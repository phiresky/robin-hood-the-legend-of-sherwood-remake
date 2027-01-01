"""Renderer profile tests with a raised triangle and a separate ground shadow."""

import unittest
from types import SimpleNamespace

import numpy as np
from PIL import Image

from fastbake import STYLES, Fast, _gain, _gains


def triangle():
    vertices = np.array([[-1, 2, -1], [1, 2, -1], [0, 2, 1]], dtype="f")
    attrs = SimpleNamespace(
        POSITION=vertices,
        NORMAL=np.tile([0, 1, 0], (3, 1)),
        TEXCOORD_0=None,
        COLOR_0=np.full((3, 3), 0.1),
        JOINTS_0=None,
    )
    mesh = SimpleNamespace(
        primitives=[SimpleNamespace(attributes=attrs, indices=np.arange(3))]
    )
    return SimpleNamespace(
        transforms=lambda: None,
        skin=lambda _: np.array([[0, 0, 0], [0, 2, 0]]),
        render_atlas=lambda: (Image.new("RGB", (1, 1)), None),
        a=SimpleNamespace(
            asset=SimpleNamespace(extras={}), meshes=[mesh], animations=[]
        ),
        nodes=[SimpleNamespace(mesh=0)],
        ids=[],
        get=lambda data: data,
    )


class BakeTests(unittest.TestCase):
    def test_camera_and_light_in_the_model(self):
        model = triangle()
        view = {"camera": [33.625, 0, 0, 1, 1, 2], "light": [-45, 46, 0.28, 0.9]}
        model.a.asset.extras = {"spriteView": view}
        actor = Fast("RobinHood", 24, 1, model=model)
        matrix = np.eye(4, dtype="f")
        rendered = list(actor.render(matrix, shadow=(0, 0.065, 3)))
        actor.view = None
        expected = (0, 0.065, 3, 0, 0, 0, 0.28, 0.9, 2, 33.625, 0, 0, -45, 46, 2, 1, 1)
        self.assertEqual(rendered, list(actor.render(matrix, shadow=expected)))
        self.assertNotEqual(rendered, list(actor.render(matrix)))
        for bad in (
            dict(view, camera=[43, 0, 0, 1, 1, 2]),
            dict(view, light=[0, 46, 0.51, 0]),
        ):
            actor.view = bad
            with self.assertRaises(ValueError):
                list(actor.render(matrix))

    def test_selected_material_can_switch_sprite_colors_on_one_mesh(self):
        model = triangle()
        pr = model.a.meshes[0].primitives[0]
        pr.attributes._SPRITE_TINT = 0
        pr.attributes._SPRITE_TINT_3 = 1
        model.a.materials = [
            SimpleNamespace(extras={}),
            SimpleNamespace(extras={"spriteTintSlot": 3}),
        ]
        meta = SimpleNamespace(
            type="VEC4", componentType=5121, normalized=False, count=3
        )
        model.a.accessors = [meta, meta]
        model.get = lambda k: (
            np.tile([128 + 64 * k, 128, 128, 255], (3, 1)).astype("u1")
            if type(k) is int
            else k
        )

        def red(material):
            pr.material = material
            return Fast("RobinHood", 24, 1, model=model).v[:, 8].copy()

        np.testing.assert_allclose(red(1), red(0) * 1.5)
        for bad in (-1, True, "3", 1.5, 6):
            model.a.materials[1].extras["spriteTintSlot"] = bad
            with self.assertRaises(ValueError):
                red(1)

    def test_sprite_tint_matches_on_texels_and_vertex_colors(self):
        def draw(textured, tint=None):
            model = triangle()
            attrs = model.a.meshes[0].primitives[0].attributes
            attrs.COLOR_0 = np.full((3, 3), (96 / 255) ** 2.2)
            if textured:
                attrs.TEXCOORD_0 = np.zeros((3, 2))
                model.render_atlas = lambda: (
                    Image.new("RGB", (1, 1), (96, 96, 96)),
                    lambda _: attrs.TEXCOORD_0,
                )
            if tint is not None:
                attrs._SPRITE_TINT = 0
                model.get = lambda k: np.tile(tint, (3, 1)) if isinstance(k, int) else k
                model.a.accessors = [
                    SimpleNamespace(
                        type="VEC4", componentType=5121, count=3, normalized=False
                    )
                ]
            actor = Fast("RobinHood", 24, 1, model=model)
            return list(actor.render(np.eye(4, dtype="f")))

        before = draw(True)
        self.assertEqual(before, draw(True, [128, 128, 128, 255]))
        after = draw(True, [64, 128, 160, 255])
        self.assertEqual(after, draw(False, [64, 128, 160, 255]))
        for old, new in zip(before, after, strict=True):
            self.assertEqual(old[1:], new[1:])
            a, b = [
                np.frombuffer(frame[0], "u1").reshape(-1, 3) for frame in (old, new)
            ]
            foreground = a[:, 0] > 0
            np.testing.assert_array_equal(a[~foreground], b[~foreground])
            self.assertTrue(np.all(b[foreground, 0] < a[foreground, 0]))
            self.assertTrue(np.all(b[foreground, 1] == a[foreground, 1]))
            self.assertTrue(np.all(b[foreground, 2] > a[foreground, 2]))
        with self.assertRaisesRegex(ValueError, "coverage"):
            draw(True, [128, 128, 128, 0])

    def test_tall_pose_does_not_move_the_next_sampling_grid(self):
        actor = Fast("RobinHood", 24, 1, model=triangle())
        grid = actor.side
        normal = np.eye(4, dtype="f")
        before = list(actor.render(normal))
        raised = normal.copy()
        raised[1, 3] = 12
        poses = list(actor.render(raised))
        self.assertTrue(all(y < -grid // 2 for _, _, _, _, y in poses))
        self.assertEqual(actor.side, grid)
        self.assertEqual(list(actor.render(normal)), before)

    def test_detached_pose_keeps_body_and_partial_contour(self):
        model = triangle()
        model.nodes.append(SimpleNamespace(mesh=None, extras={"spriteFloor": True}))
        matrices = np.stack([np.eye(4, dtype="f")] * 2)
        actor = Fast("RobinHood", 24, 1, model=model)
        np.testing.assert_array_equal(actor.used, [0, 1])

        def image(frame):
            raw, w, h, x, y = frame
            rgb = np.frombuffer(raw, "u1").reshape(h, w, 3)
            stage = np.zeros((96, 96, 3), "u1")
            stage[48 + y : 48 + y + h, 48 + x : 48 + x + w] = rgb
            return stage[:, :, 0] > 0, (stage == [0, 0, 255]).all(2)

        for profile in (
            None,
            (0, 0.065, 3, 0, 0, 0, 0.18, 0.8, 2, 33.75, 0, 0, -45, 40, 2, 1, 1),
        ):
            matrices[1] = np.eye(4)
            normal = list(actor.render(matrices, shadow=profile))
            suspended = list(actor.render(matrices, shadow=profile, grounded=False))
            matrices[1, :3, :3] = 0
            self.assertEqual(list(actor.render(matrices, shadow=profile)), suspended)
            body, ground = image(normal[8])
            lifted, rim = image(suspended[8])
            np.testing.assert_array_equal(body, lifted)
            self.assertTrue(rim.any())
            self.assertTrue(ground.any())
            self.assertFalse((rim & ground).any())
            self.assertLess(rim.sum(), ground.sum())
        with self.assertRaises(ValueError):
            list(actor.render(matrices, edge=(0, 0)))

    def test_floor_hides_only_the_lower_triangle_from_the_front(self):
        model = triangle()
        p = model.a.meshes[0].primitives[0]
        a = p.attributes
        a.POSITION = np.vstack([a.POSITION, a.POSITION - np.array([0, 5, 0])])
        a.NORMAL = np.tile(a.NORMAL, (2, 1))
        a.COLOR_0 = np.tile(a.COLOR_0, (2, 1))
        p.indices = np.arange(6)
        model.nodes.append(SimpleNamespace(mesh=None, extras={"spriteLedge": True}))
        actor = Fast("RobinHood", 24, 1, model=model)
        matrices = np.stack([np.eye(4, dtype="f")] * 2)
        ledge = list(actor.render(matrices))
        matrices[1, :3, :3] = 0
        self.assertEqual(ledge, list(actor.render(matrices, edge=(0, 0))))
        flat = list(actor.render(matrices))

        def count(frame):
            return np.count_nonzero(np.frombuffer(frame[0], "u1")[::3])

        self.assertLess(count(ledge[8]), 0.6 * count(flat[8]))
        for direction in (0, 4, 12):
            self.assertEqual(count(ledge[direction]), count(flat[direction]))

    def test_helmet_scale_override(self):
        model = triangle()
        self.assertEqual(Fast("RobinHood", 24, 1, model=model).zoom, 24)
        model.a.asset.extras["spriteReferenceHeight"] = 3
        self.assertEqual(Fast("RobinHood", 24, 1, model=model).zoom, 16)

    def test_gain_table(self):
        self.assertEqual(len(_gains()), 83)
        for bank in _gains():
            self.assertEqual(len(_gain(bank)), 3)
        with self.assertRaises(ValueError):
            _gain("Missing")

    def test_default_and_calibrated(self):
        model = triangle()
        matrix = np.eye(4, dtype="f")
        sharp = Fast("RobinHood", 24, 1, model=model)
        calibrated = Fast("RobinHood", 24, 1, STYLES["calibrated"], model=model)
        self.assertEqual(sharp.bake.__name__, "bake")
        self.assertEqual(calibrated.bake.__name__, "bake_calibrated")
        self.assertEqual(sharp.style, 3)

        def positions(mask, x, y):
            yy, xx = np.nonzero(mask)
            return set(zip(xx + x, yy + y, strict=True))

        def masks(actor):
            for raw, w, h, x, y in actor.render(matrix):
                rgb = np.frombuffer(raw, "u1").reshape(h, w, 3)

                yield (
                    positions(rgb[:, :, 0] > 0, x, y),
                    positions((rgb == [0, 0, 255]).all(2), x, y),
                )

        for (body, shadow), (lit, expanded) in zip(
            masks(sharp), masks(calibrated), strict=True
        ):
            self.assertEqual(body, lit)
            self.assertTrue(shadow)
            expected = shadow | {
                (x + dx, y + dy)
                for x, y in shadow
                for dx, dy in ((0, 1), (0, -1), (1, 0), (-1, 0))
            }
            self.assertEqual(expanded, expected - body)
