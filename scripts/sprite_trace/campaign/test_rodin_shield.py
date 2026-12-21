"""Regression tests for the shield normal map and its independent texture."""

import unittest
from io import BytesIO
from types import SimpleNamespace as Record

import numpy as np
from PIL import Image
from rodin_shield import tangents
from skin import Actor


class ShieldTests(unittest.TestCase):
    def test_tangent_handedness_and_collapsed_uvs(self):
        points = np.array([[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0]])
        normals = np.tile([0.0, 0.0, 1.0], (3, 1))
        for sign in (-1, 0, 1):
            uv = points[:, :2] * [1, sign]
            frame = tangents(points, normals, uv, np.array([[0, 1, 2]]))
            np.testing.assert_allclose(np.linalg.norm(frame[:, :3], axis=1), 1)
            np.testing.assert_array_equal(frame[:, 2], 0)
            if sign:
                np.testing.assert_array_equal(frame[:, 3], sign)
                np.testing.assert_array_equal(frame[:, 0], 1)

    def test_separate_materials(self):
        m = Actor.__new__(Actor)
        materials, images, textures, parts, blobs = [], [], [], [], []
        for i, color in enumerate(("red", "green")):
            im = Image.new("RGB", (4, 4), color)
            if not i:
                m.pic = im
            stream = BytesIO()
            im.save(stream, "PNG")
            blobs.append(stream.getvalue())
            images.append(Record(bufferView=i))
            textures.append(Record(source=i))
            materials.append(
                Record(pbrMetallicRoughness=Record(baseColorTexture=Record(index=i)))
            )
            parts.append(Record(material=i, attributes=Record(TEXCOORD_0=i)))
        m.a = Record(
            meshes=[Record(primitives=parts)],
            materials=materials,
            images=images,
            textures=textures,
        )
        m.view = blobs.__getitem__
        shared = np.array([[0.5, 0.4]])
        m.get = lambda _: shared
        atlas, mapped = m.render_atlas()
        for i, part in enumerate(parts):
            np.testing.assert_allclose(mapped(part), [[0.25 + i * 0.5, 0.4]])
            self.assertEqual(atlas.getpixel((4 * i + 1, 2))[i], (255, 128)[i])
        np.testing.assert_allclose(shared, [[0.5, 0.4]])
