"""Sprite texture selection on a shared campaign mesh."""

import unittest
from io import BytesIO
from types import SimpleNamespace as Record

import numpy as np
from PIL import Image
from skin import Actor


def uniform_actor():
    actor = Actor.__new__(Actor)
    blobs = []
    for color in ("blue", "yellow"):
        stream = BytesIO()
        Image.new("RGB", (4, 4), color).save(stream, "PNG")
        blobs.append(stream.getvalue())
    part = Record(material=0, attributes=Record(TEXCOORD_0=0))
    actor.a = Record(
        meshes=[Record(primitives=[part])],
        materials=[
            Record(pbrMetallicRoughness=Record(baseColorTexture=Record(index=i)))
            for i in (0, 1)
        ],
        images=[Record(bufferView=i) for i in (0, 1)],
        textures=[Record(source=i) for i in (0, 1)],
    )
    actor.view = blobs.__getitem__
    actor.get = lambda _: np.array([[0.5, 0.4]])
    actor._pic_source = 0
    actor.pic = actor._texture(0)
    return actor, part


class AtlasTests(unittest.TestCase):
    def test_select_then_restore_default_uses_active_image(self):
        actor, part = uniform_actor()
        for material, expected in [(0, "blue"), (1, "yellow"), (0, "blue")]:
            part.material = material
            atlas, uv = actor.render_atlas()
            np.testing.assert_array_equal(atlas, Image.new("RGB", (4, 4), expected))
            np.testing.assert_array_equal(uv(part), [[0.5, 0.4]])

    def test_shared_body_texture_does_not_duplicate_uv_tiles(self):
        actor, part = uniform_actor()
        part.material = 1
        sleeve = Record(material=1, attributes=Record(TEXCOORD_0=1))
        actor.a.meshes[0].primitives.append(sleeve)
        atlas, uv = actor.render_atlas()
        self.assertEqual(atlas.size, (4, 4))
        self.assertEqual(atlas.getpixel((1, 0)), (255, 255, 0))
        np.testing.assert_array_equal(uv(sleeve), uv(part))
