"""Lossy derivative bookkeeping (receipts, index fields, library writes) without Blender."""
import hashlib
import json
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent / 'blender'))
import lossy_assets  # noqa: E402


def sha(data):
    return hashlib.sha256(data).hexdigest()


def glb(material, extra_materials=(), image_bytes=None):
    """One textured triangle; `material` is the glTF material JSON (extras are unreferenced)."""
    positions = struct.pack('<9f', 0, 0, 0, 1, 0, 0, 0, 1, 0)
    uvs = struct.pack('<6f', 0, 0, 1, 0, 0, 1)
    indices = struct.pack('<3H', 0, 1, 2) + b'\0\0'
    image = image_bytes if image_bytes is not None else b'\x89PNG fake'
    body = positions + uvs + indices + image
    body += b'\0' * (-len(body) % 4)
    doc = {'asset': {'version': '2.0'}, 'scene': 0, 'scenes': [{'name': 'default', 'nodes': [0]}],
           'nodes': [{'name': 'part', 'mesh': 0}],
           'meshes': [{'primitives': [{'attributes': {'POSITION': 0, 'TEXCOORD_0': 1}, 'indices': 2, 'material': 0}]}],
           'materials': [material, *extra_materials], 'textures': [{'source': 0}], 'images': [{'bufferView': 3, 'mimeType': 'image/png'}],
           'accessors': [{'bufferView': 0, 'componentType': 5126, 'count': 3, 'type': 'VEC3', 'min': [0, 0, 0], 'max': [1, 1, 0]},
                         {'bufferView': 1, 'componentType': 5126, 'count': 3, 'type': 'VEC2'},
                         {'bufferView': 2, 'componentType': 5123, 'count': 3, 'type': 'SCALAR'}],
           'bufferViews': [{'buffer': 0, 'byteOffset': 0, 'byteLength': 36}, {'buffer': 0, 'byteOffset': 36, 'byteLength': 24},
                           {'buffer': 0, 'byteOffset': 60, 'byteLength': 6}, {'buffer': 0, 'byteOffset': 68, 'byteLength': len(image)}],
           'buffers': [{'byteLength': len(body)}]}
    chunk = json.dumps(doc).encode()
    chunk += b' ' * (-len(chunk) % 4)
    return (struct.pack('<4sII', b'glTF', 2, 12 + 8 + len(chunk) + 8 + len(body)) + struct.pack('<II', len(chunk), 0x4E4F534A)
            + chunk + struct.pack('<II', len(body), 0x004E4942) + body)


UNLIT = {'pbrMetallicRoughness': {'baseColorTexture': {'index': 0}}, 'extensions': {'KHR_materials_unlit': {}}}


class LossyAssetsTest(unittest.TestCase):
    def test_tiny_physical_resize_keeps_original_sampling_grid(self):
        from PIL import Image
        source = Image.new('RGBA', (128, 128), (60, 90, 50, 255))
        retained, report = lossy_assets.resize_retained_texture(source, (128, 127), physical_alpha=True)
        self.assertIs(retained, source)
        self.assertFalse(report['resized'])
        self.assertIn('less than 2%', report['retained_reason'])
        resized, report = lossy_assets.resize_retained_texture(source, (128, 127))
        self.assertEqual(resized.size, (128, 127))

    def test_retained_layout_skips_tiny_physical_crop(self):
        primitive = {'material': 0, 'attributes': {'TEXCOORD_0': 0}}
        doc = {'meshes': [{'primitives': [primitive]}], 'materials': [dict(UNLIT, alphaMode='MASK')],
               'textures': [{'source': 0}]}
        uv = np.array([[0, .008], [1, .008], [0, .992]])
        with patch.object(lossy_assets, 'accessor_array', return_value=uv):
            self.assertEqual(lossy_assets.source_texture_crops(doc, [], {0: [1000, 1000]}, padding=1), {})
            doc['materials'][0]['alphaMode'] = 'OPAQUE'
            self.assertIn(0, lossy_assets.source_texture_crops(doc, [], {0: [1000, 1000]}, padding=1))

    def test_pbr_crop_pipeline_preserves_uvs_and_applies_channel_transform(self):
        import argparse
        import io
        from PIL import Image
        png = io.BytesIO()
        Image.new('RGBA', (128, 128), (90, 120, 70, 255)).save(png, format='PNG')
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            source, output = folder / 'model.glb', folder / 'lossy.glb'
            source.write_bytes(glb(UNLIT, image_bytes=png.getvalue()))
            doc, buffers, source_bytes = lossy_assets.read_glb(source)
            body = bytearray(buffers[0])
            body[36:60] = struct.pack('<6f', .25, .25, .75, .25, .25, .75)
            buffers = [bytes(body)]
            parser = argparse.ArgumentParser()
            lossy_assets.add_settings(parser)
            args = parser.parse_args([])
            work = folder / 'work'
            work.mkdir()
            captured = {}
            def encode(command, **kwargs):
                Path(command[-1]).write_bytes(Path(command[-2]).read_bytes())
            def write(delivery, binary, *positional, **kwargs):
                captured['doc'], captured['binary'] = delivery, binary
                output.write_bytes(b'delivery')
                return b'delivery', {}
            with patch.object(lossy_assets.subprocess, 'run', side_effect=encode), \
                    patch.object(lossy_assets, 'write_lossy', side_effect=write), \
                    patch.object(lossy_assets, 'tool_versions', return_value={}):
                report = lossy_assets.derive_pbr('test', source, output, args, work, doc, buffers, source_bytes)
            crop = report['independent_texture_crops']['crops'][0]
            self.assertLess(crop['size'][0], 128)
            self.assertEqual(captured['binary'], buffers)
            self.assertEqual(captured['doc']['accessors'], doc['accessors'])
            transform = captured['doc']['materials'][0]['pbrMetallicRoughness']['baseColorTexture']['extensions']['KHR_texture_transform']
            self.assertGreater(transform['scale'][0], 1)
            with Image.open(work / 'pbr-0.png') as image:
                self.assertEqual(list(image.size), crop['size'])

    def test_retained_density_uses_all_image_users_and_does_not_upscale(self):
        fit = lossy_assets.retained_texture_size
        self.assertEqual(fit((1024, 512), [8, 8], [1, 1], [2, 2], .95), (256, 128))
        # A second material using the same image needs the full resolution.
        self.assertEqual(fit((1024, 512), [8, 1], [1, 1], [2, 2], .95), (1024, 512))
        self.assertEqual(fit((20, 12), [1], [1], [2], .95), (20, 12))
        self.assertEqual(fit((1024, 512), [0], [1], [2], .95), (1024, 512))
        with self.assertRaises(ValueError):
            fit((1024, 512), [float('nan')], [1], [2], .95)

    def test_retained_resize_preserves_aligned_cutout_and_rejects_lost_thin_leaf(self):
        from PIL import Image
        pixels = np.full((64, 64, 4), 255, dtype=np.uint8)
        pixels[:, :32, 3] = 0
        source = Image.fromarray(pixels)
        resized, report = lossy_assets.resize_retained_texture(source, (16, 16), physical_alpha=True)
        self.assertEqual(resized.size, (16, 16))
        self.assertTrue(report['alpha_guard']['accepted'])
        self.assertEqual(report['alpha_guard']['relative_absolute_error'], 0)
        # A tiny leaf must not disappear just because most of its atlas is empty.
        pixels[:, :, 3] = 0
        pixels[0, 0, 3] = 255
        source = Image.fromarray(pixels)
        retained, report = lossy_assets.resize_retained_texture(source, (16, 16), physical_alpha=True)
        self.assertIs(retained, source)
        self.assertFalse(report['alpha_guard']['accepted'])
        self.assertEqual(report['alpha_guard']['relative_cutout_changes']['0.5'], 1.)

    def test_retained_resize_keeps_opaque_rgb_independent_of_ownership_alpha(self):
        from PIL import Image
        source = Image.new('RGBA', (64, 64), (100, 80, 20, 0)).convert('RGB')
        resized, report = lossy_assets.resize_retained_texture(source, (16, 16))
        self.assertEqual(resized.getpixel((0, 0)), (100, 80, 20))
        self.assertTrue(report['resized'])
        self.assertIsNone(report['alpha_guard'])

    def test_retained_mixed_ownership_stays_bound_to_source_atlas(self):
        from PIL import Image
        from foliage_ownership import metadata, validate
        rgba = np.full((4, 4, 4), 255, np.uint8)
        mask = np.zeros((4, 4), bool)
        mask[1, 1] = True
        extras = metadata(mask, rgba, 'a' * 64)
        doc = {'materials': [{'pbrMetallicRoughness': {'baseColorTexture': {'index': 0}},
                             'extras': extras}], 'textures': [{'source': 0}]}
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'source.png'
            Image.fromarray(rgba).save(path)
            result = lossy_assets.retained_ownership_metadata(doc, 'b' * 64,
                {0: SimpleNamespace(filepath_raw=str(path))}, {0: {'box': [1, 0, 4, 4]}}, {0: [2, 2]})
            bound = result['materials'][0]['extras']
            self.assertEqual(doc['materials'][0]['extras']['source_ownership_texture_domain'], 'display-atlas')
            self.assertEqual(bound['source_ownership_texture_domain'], 'source-atlas')
            reference = json.loads(bound['source_ownership_derivative'])
            self.assertEqual(reference['source_model_sha256'], 'b' * 64)
            self.assertEqual(reference['crop_box_top_origin'], [1, 0, 4, 4])
            np.testing.assert_array_equal(validate(bound, rgba[:2, :2]), mask)
            # A stale full-source texture is rejected before any derivative claim.
            rgba[0, 0, 0] = 0
            Image.fromarray(rgba).save(path)
            with self.assertRaises(ValueError):
                lossy_assets.retained_ownership_metadata(doc, 'b' * 64,
                    {0: SimpleNamespace(filepath_raw=str(path))}, {}, {0: [2, 2]})

    def test_physical_cutouts_keep_position_and_uv_precision(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / 'cutout.glb'
            source.write_bytes(glb({**UNLIT, 'alphaMode': 'MASK'}))
            doc, buffers, _ = lossy_assets.read_glb(source)
            quantizer = lossy_assets.Quantizer(doc, buffers, 8)
            self.assertFalse(quantizer.quantize_positions)
            for name, array in [('POSITION', np.array([[.1234567, .2, .3]], np.float32)),
                                ('TEXCOORD_0', np.array([[.1234567, .7654321]], np.float32))]:
                actual, template = quantizer.convert(name, array, {'componentType': 5126})
                np.testing.assert_array_equal(actual, array)
                self.assertEqual(template['componentType'], 5126)

    def test_independent_base_and_emission_select_layout_preserving_path(self):
        material = {'pbrMetallicRoughness': {'baseColorTexture': {'index': 0, 'texCoord': 0}},
                    'emissiveTexture': {'index': 1, 'texCoord': 1}}
        self.assertTrue(lossy_assets.requires_material_layout({'materials': [material]}))
        material['emissiveTexture'] = {'index': 0, 'texCoord': 0}
        self.assertFalse(lossy_assets.requires_material_layout({'materials': [material]}))
        self.assertTrue(lossy_assets.default_settings(keep_layout=True).keep_layout)

    def test_density_retains_thin_faces_without_a_singular_basis(self):
        length = np.sqrt(20000)
        actual = lossy_assets.triangle_texel_axes(
            [100, 100, 0], [200, 200, 1e-10], [[length, 2 * length], [0, 1e-10]])
        # The 1e12 aspect ratio amplifies double-precision rounding, but must
        # neither become singular nor turn an isotropic mapping into a large stretch.
        np.testing.assert_allclose(actual, [1, 1], atol=5e-4)
        np.testing.assert_allclose(lossy_assets.triangle_texel_axes(
            [2, 0, 0], [0, 3, 0], [[4, 0], [0, 9]]), [2, 3])
        self.assertEqual(lossy_assets.triangle_texel_axes(
            [1, 0, 0], [2, 0, 0], [[1, 2], [0, 0]]), (0.0, 0.0))

    def test_unsafe_box_pack_restarts_with_convex_without_mutating_settings(self):
        images, layers = Mock(), Mock()
        obj = SimpleNamespace(material_slots=[], data=SimpleNamespace(uv_layers=layers))
        args = SimpleNamespace(pack_shape='AABB')
        with patch.dict(sys.modules, {'bpy': SimpleNamespace(data=SimpleNamespace(images=images))}), \
                patch.object(lossy_assets, 'unwrap_square', side_effect=[lossy_assets.UnsafeAtlasError('collapsed'),
                                                                         (4096, 5000, [])]) as unwrap:
            self.assertEqual(lossy_assets.unwrap([obj], args, None), (4096, 5000, []))
        self.assertEqual(args.pack_shape, 'AABB')
        self.assertEqual(unwrap.call_args_list[1].args[1].pack_shape, 'CONVEX')
        layers.remove.assert_called_once_with(layers.get.return_value)
        images.remove.assert_called_once_with(images.new.return_value)

    def test_source_crop_preserves_texel_coordinates_and_triangle_indices(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / 'source.glb'
            source.write_bytes(glb(UNLIT))
            doc, buffers, _ = lossy_assets.read_glb(source)
            uv = np.array([[.2, .3], [.3, .3], [.2, .4]], dtype=np.float32)
            data = bytearray(buffers[0])
            data[36:60] = uv.tobytes()
            buffers = [bytes(data)]
            crops = lossy_assets.source_texture_crops(doc, buffers, {0: [8192, 8192]})
            self.assertLess(np.prod(crops[0]['size']), 8192**2 / 50)
            output = Path(directory) / 'cropped.glb'
            lossy_assets.write_lossy(doc, buffers, None, b'', output,
                                     reencoded={0: b'encoded'}, source_crops=crops)
            result, binary, _ = lossy_assets.read_glb(output)
            prim = result['meshes'][0]['primitives'][0]
            actual = lossy_assets.accessor_array(result, binary, prim['attributes']['TEXCOORD_0'], dequantize=True)
            np.testing.assert_allclose(actual * crops[0]['size'] + crops[0]['box'][:2], uv * 8192, atol=.001)
            np.testing.assert_array_equal(lossy_assets.accessor_array(result, binary, prim['indices']), [0, 1, 2])

    def test_source_crop_preserves_repeat_edges_and_unions_shared_image_users(self):
        doc = {'materials': [{}], 'meshes': [{'primitives': [{'material': 0, 'attributes': {'TEXCOORD_0': 0}},
                                        {'material': 0, 'attributes': {'TEXCOORD_0': 1}}]}]}
        arrays = [np.array([[.2, .3], [.3, .4]]), np.array([[.6, .5], [.7, .6]])]
        with patch.object(lossy_assets, 'display_texture', return_value=({}, 0, {})), \
                patch.object(lossy_assets, 'accessor_array', side_effect=lambda d, b, i, **kw: arrays[i]):
            crop = lossy_assets.source_texture_crops(doc, [], {0: [8192, 8192]})[0]
            self.assertLess(crop['box'][0], .2 * 8192)
            self.assertGreater(crop['box'][2], .7 * 8192)
            arrays[0][0, 0] = 0
            crop = lossy_assets.source_texture_crops(doc, [], {0: [8192, 8192]})[0]
            self.assertEqual([crop['box'][0], crop['box'][2]], [0, 8192])
            arrays[0][0, 0] = -1
            self.assertEqual(lossy_assets.source_texture_crops(doc, [], {0: [8192, 8192]}), {})

    def test_unwrap_restores_source_images_on_success_and_failure(self):
        source = object()
        square = object()
        node = SimpleNamespace(type='TEX_IMAGE', image=source)
        material = Mock(node_tree=SimpleNamespace(nodes=[node]))
        obj = SimpleNamespace(material_slots=[SimpleNamespace(material=material)])
        images = Mock()
        images.new.return_value = square
        def check_aspect(*_args):
            self.assertIs(node.image, square)
            return (32, 30, [])
        for failure in [False, True]:
            def operation(*args):
                result = check_aspect(*args)
                if failure:
                    raise lossy_assets.UnsafeAtlasError('test packing failure')
                return result
            with patch.dict(sys.modules, {'bpy': SimpleNamespace(data=SimpleNamespace(images=images))}), \
                    patch.object(lossy_assets, 'unwrap_square', side_effect=operation):
                if failure:
                    with self.assertRaises(lossy_assets.UnsafeAtlasError):
                        lossy_assets.unwrap([obj], None, None)
                else:
                    self.assertEqual(lossy_assets.unwrap([obj], None, None), (32, 30, []))
            self.assertIs(node.image, source)
            images.remove.assert_called_with(square)

    def test_rebaking_small_source_textures_cannot_inflate_atlas_memory(self):
        self.assertTrue(lossy_assets.atlas_expansion_exceeded(4096, [(512, 484), (128, 56)], 4))
        # Projection sources may cover an entire map: they still benefit from rebaking.
        self.assertFalse(lossy_assets.atlas_expansion_exceeded(688, [(8192, 8192)], 4))
        # Compare the complete source set, not just its smallest image.
        self.assertFalse(lossy_assets.atlas_expansion_exceeded(4096, [(2048, 2048)] * 2, 4))
        self.assertFalse(lossy_assets.atlas_expansion_exceeded(4096, [(2048, 2048)], 4))
        for maximum in [0, float('nan'), float('inf')]:
            with self.assertRaises(ValueError):
                lossy_assets.atlas_expansion_exceeded(4096, [(512, 512)], maximum)

    def test_collapsed_charts_are_rescued_without_changing_valid_charts(self):
        source = np.array([[[0., 0.], [1., 0.], [0., 1.]]] * 4)
        source[3] = 0
        packed = source.copy()
        packed[1:3] = .5
        rescued, count = lossy_assets.rescue_collapsed_charts(source, packed)
        rescued = rescued.reshape(-1, 3, 2)
        self.assertEqual(count, 2)
        np.testing.assert_array_equal(rescued[0], packed[0])
        np.testing.assert_array_equal(rescued[3], packed[3])
        for face in rescued[1:3]:
            self.assertGreater(abs(np.linalg.det(face[1:] - face[0])), 0)
        self.assertLess(rescued[1, :, 0].max(), rescued[2, :, 0].min())

    def test_outside_tile_layout_is_fitted_with_one_uniform_transform(self):
        class UV:
            def __init__(self, values): self.values = np.array(values, dtype=np.float32).ravel()
            def foreach_get(self, _name, output): output[:] = self.values
            def foreach_set(self, _name, values): self.values[:] = values
        layers = [UV([[.4, 1.2], [1.4, 1.2], [.4, 1.4]]),
                  UV([[1.5, 1.5], [1.8, 1.5], [1.5, 1.8]])]
        objects = [SimpleNamespace(data=SimpleNamespace(loops=[0]*3,
                   uv_layers={lossy_assets.NEW_UV: SimpleNamespace(uv=uv)})) for uv in layers]
        before = np.concatenate([uv.values.copy() for uv in layers]).reshape(-1, 2)
        scale = lossy_assets.fit_atlas_tile(objects, .01)
        after = np.concatenate([uv.values for uv in layers]).reshape(-1, 2)
        self.assertGreaterEqual(after.min(), .009999)
        self.assertLessEqual(after.max(), .990001)
        np.testing.assert_allclose(after - after[0], (before - before[0]) * scale, atol=1e-7)
        lossy_assets.check_atlas_uvs(before, after)

    def test_atlas_writer_rejects_skipped_textured_mesh_even_with_shared_material(self):
        doc, binary, _ = lossy_assets.read_glb(self.root / 'derby/house/model.glb')
        with self.assertRaisesRegex(ValueError, 'Textured primitive 0/0 was not rebuilt'):
            lossy_assets.write_lossy(doc, binary, [], b'avif', self.root / 'bad.glb')

    def test_packed_uvs_cannot_destroy_source_textured_triangles(self):
        source = np.array([[[0., 0.], [1., 0.], [0., 1.]]])
        lossy_assets.check_atlas_uvs(source, source * .5 + .1)
        for damaged in [np.full_like(source, .5), source + 1, source * np.nan]:
            with self.assertRaises(lossy_assets.UnsafeAtlasError):
                lossy_assets.check_atlas_uvs(source, damaged)
        # Degenerate source UVs do not become a new optimizer failure.
        lossy_assets.check_atlas_uvs(np.zeros_like(source), np.zeros_like(source))

    def test_ownership_alpha_is_not_physical_transparency(self):
        for mode, expected in [('OPAQUE', 'NONE'), ('MASK', 'STRAIGHT'), ('BLEND', 'STRAIGHT')]:
            with self.subTest(mode=mode):
                material = {**UNLIT, 'alphaMode': mode}
                path = self.root / 'derby/house/model.glb'
                path.write_bytes(glb(material))
                doc, binary, _ = lossy_assets.read_glb(path)
                loaded = SimpleNamespace(alpha_mode=None)
                bpy = SimpleNamespace(data=SimpleNamespace(images=SimpleNamespace(load=lambda _: loaded)))
                with patch.dict(sys.modules, {'bpy': bpy}):
                    images = lossy_assets.load_images(doc, binary, self.root / 'decoded')
                self.assertIs(images[0], loaded)
                self.assertEqual(loaded.alpha_mode, expected)

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1] / 'work')
        self.root = Path(self.temporary.name) / '3d-assets'
        (self.root / 'derby/house').mkdir(parents=True)
        (self.root / 'derby/house/model.glb').write_bytes(glb(UNLIT))
        self.index = {'version': 1, 'assets': [{'id': 'house', 'model': 'derby/house/model.glb',
                                                 'descriptor': 'derby/house/asset.json', 'label': 'kept'}]}
        (self.root / 'derby/house/asset.json').write_text(json.dumps({
            'id': 'house', 'name': 'House', 'source_map': 'Derby', 'model': 'model.glb', 'tags': ['kept']}))
        (self.root / 'index.json').write_text(json.dumps(self.index))
        self.args = lossy_assets.default_settings()

    def tearDown(self):
        self.temporary.cleanup()

    def fake_derive(self, asset_id, model_path, lossy_path, args, work):
        """Stands in for the Blender derivation: writes a lossy model and its receipt."""
        lossy_path.parent.mkdir(parents=True, exist_ok=True)
        lossy_path.write_bytes(b'lossy:' + sha(model_path.read_bytes()).encode())
        receipt = {'source': sha(model_path.read_bytes()), 'output': sha(lossy_path.read_bytes()),
                   'settings': lossy_assets.settings(args)}
        Path(str(lossy_path) + '.receipt.json').write_text(json.dumps(receipt))
        self.derived.append(asset_id)
        return {'asset_id': asset_id}

    def fake_preview(self, source_path, source_relative, output, policy=None):
        """Stands in for pipeline/src/preview-model.ts, writing the same receipt chain."""
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(b'preview:' + Path(source_path).read_bytes()[:8])
        Path(str(output) + '.receipt.json').write_text(json.dumps(
            {'source': sha(Path(source_path).read_bytes()), 'source_model': source_relative,
             'fingerprint': lossy_assets.preview_policy_fingerprint(policy), 'preview_policy': policy or {}, 'output': sha(output.read_bytes())}))
        self.previews.append(source_relative)
        return {'bytes': 10, 'edge': 32}

    def refresh(self, previews=False, **options):
        self.derived, self.previews = [], []
        with patch.object(lossy_assets, 'derive', self.fake_derive), \
                patch.object(lossy_assets, 'write_preview', self.fake_preview), \
                patch.object(lossy_assets, 'preview_fingerprint', lambda: 'fp'), \
                patch.object(lossy_assets, 'summary_row', lambda report: report):
            return lossy_assets.refresh_derivatives(self.root, Path(self.temporary.name) / 'work', previews=previews,
                                                    log=lambda message: None, **options)

    def test_pbr_reencoding_preserves_materials_uvs_and_geometry(self):
        material = {'normalTexture': {'index': 0, 'scale': 0.8},
                    'occlusionTexture': {'index': 0, 'strength': 0.7},
                    'pbrMetallicRoughness': {'baseColorTexture': {'index': 0},
                                           'metallicRoughnessTexture': {'index': 0}}}
        source = self.root / 'pbr.glb'
        source.write_bytes(glb(material))
        self.assertEqual(lossy_assets.static_check(self.root, 'pbr.glb'), [])
        doc, binary, _ = lossy_assets.read_glb(source)
        output = self.root / 'pbr.lossy.glb'
        lossy_assets.write_lossy(doc, binary, [], b'', output, drop_normals=False,
                                reencoded={0: b'encoded-image'})
        result, body, _ = lossy_assets.read_glb(output)
        self.assertEqual(result['materials'], doc['materials'])
        original = doc['meshes'][0]['primitives'][0]
        written = result['meshes'][0]['primitives'][0]
        for name, index in original['attributes'].items():
            np.testing.assert_array_equal(lossy_assets.accessor_array(doc, binary, index),
                lossy_assets.accessor_array(result, body, written['attributes'][name]))
        self.assertEqual(result['textures'][0]['extensions']['EXT_texture_avif']['source'], 0)
        self.assertEqual(result['images'][0]['mimeType'], 'image/avif')

    def test_tinted_textures_retain_factors_uvs_and_geometry(self):
        for extensions in ({}, {'KHR_materials_unlit': {}}):
            material = {'pbrMetallicRoughness': {
                'baseColorTexture': {'index': 0},
                'baseColorFactor': [0.3, 0.7, 0.2, 0.6]},
                'extensions': extensions, 'alphaMode': 'MASK', 'alphaCutoff': 0.4}
            source = self.root / 'tinted.glb'
            source.write_bytes(glb(material))
            self.assertEqual(lossy_assets.static_check(self.root, source.name), [])
            doc, binary, _ = lossy_assets.read_glb(source)
            self.assertTrue(lossy_assets.requires_material_layout(doc))
            # The atlas path must still refuse tint rather than silently discard it.
            original = doc['meshes'][0]['primitives'][0]
            with self.assertRaisesRegex(ValueError, 'baseColorFactor'):
                lossy_assets.display_texture(doc, original)
            output = self.root / 'tinted.lossy.glb'
            lossy_assets.write_lossy(doc, binary, [], b'', output, drop_normals=False,
                                    reencoded={0: b'encoded-image'})
            result, body, _ = lossy_assets.read_glb(output)
            self.assertEqual(result['materials'], doc['materials'])
            written = result['meshes'][0]['primitives'][0]
            for name, index in original['attributes'].items():
                np.testing.assert_array_equal(lossy_assets.accessor_array(doc, binary, index),
                    lossy_assets.accessor_array(result, body, written['attributes'][name]))
            np.testing.assert_array_equal(
                lossy_assets.accessor_array(doc, binary, original['indices']),
                lossy_assets.accessor_array(result, body, written['indices']))

    def test_static_check_accepts_display_textures_and_refuses_others(self):
        model = 'derby/house/model.glb'
        self.assertEqual(lossy_assets.static_check(self.root, model), [])
        foliage = dict(UNLIT, emissiveTexture={'index': 0}, emissiveFactor=[1, 1, 1], alphaMode='MASK')
        background = {'pbrMetallicRoughness': {'baseColorFactor': [0, 0, 0, 1]}, 'emissiveTexture': {'index': 0},
                      'emissiveFactor': [1, 1, 1]}
        for material in (foliage, background):
            (self.root / model).write_bytes(glb(material))
            self.assertEqual(lossy_assets.static_check(self.root, model), [])
        for material in ({'pbrMetallicRoughness': {'baseColorFactor': [0.5, 0, 0, 1]}, 'emissiveTexture': {'index': 0},
                          'emissiveFactor': [1, 1, 1]},):
            (self.root / model).write_bytes(glb(material))
            self.assertTrue(lossy_assets.static_check(self.root, model))

    def test_refresh_derives_once_sets_field_and_rederives_changed_models(self):
        report = self.refresh()
        index = json.loads((self.root / 'index.json').read_text())
        self.assertEqual(index['assets'][0]['lossy_model'], 'derby/house/lossy.glb')
        self.assertEqual(index['assets'][0]['tags'], ['kept'])
        self.assertEqual((len(report['derived']), self.derived), (1, ['house']))
        self.assertEqual(lossy_assets.verify_derivatives(self.root), [])
        self.assertEqual(self.refresh()['current'], ['house'])
        self.assertEqual(self.derived, [])
        # Republished model bytes invalidate the receipt until the next refresh.
        (self.root / 'derby/house/model.glb').write_bytes(glb(dict(UNLIT, doubleSided=True)))
        self.assertIn('house: lossy receipt does not bind the current model', lossy_assets.verify_derivatives(self.root))
        self.refresh()
        self.assertEqual(self.derived, ['house'])
        self.assertEqual(lossy_assets.verify_derivatives(self.root), [])

    def test_singular_density_keeps_source_without_building_a_preview(self):
        source = self.root / 'derby/house/model.glb'
        original = source.read_bytes()
        successful = self.fake_derive
        def fail(*args):
            successful(*args)
            raise np.linalg.LinAlgError('Singular matrix')
        with patch.object(self, 'fake_derive', fail):
            report = self.refresh(previews=True)
        self.assertIn('Singular matrix', report['refused']['house'][0])
        self.assertEqual(source.read_bytes(), original)
        self.assertFalse((source.parent / 'lossy.glb').exists())
        self.assertFalse((source.parent / 'lossy.glb.receipt.json').exists())
        self.assertEqual(self.previews, [])
        self.assertEqual(lossy_assets.verify_derivatives(self.root), [])

    def test_scoped_refresh_does_not_publish_while_an_unselected_lossy_asset_is_stale(self):
        self.refresh()
        index_path = self.root/'index.json'
        index = json.loads(index_path.read_text())
        (self.root/'other').mkdir()
        (self.root/'other/model.glb').write_bytes(b'original')
        (self.root/'other/lossy.glb').write_bytes(b'stale')
        (self.root/'other/asset.json').write_text(json.dumps({
            'id': 'other', 'name': 'Other', 'source_map': 'Derby', 'model': 'model.glb'}))
        index_path.write_text(json.dumps(index))
        before = index_path.read_bytes()
        with self.assertRaisesRegex((ValueError, RuntimeError), 'other: lossy model or receipt missing'):
            self.refresh(ids={'house'})
        self.assertEqual(index_path.read_bytes(), before)

    def test_disabled_refresh_removes_the_field_and_refusals_keep_none(self):
        self.refresh()
        report = self.refresh(lossy=False)
        self.assertEqual(report['removed'], ['house'])
        self.assertFalse((self.root/'derby/house/lossy.glb').exists())
        self.assertFalse((self.root/'derby/house/lossy.glb.receipt.json').exists())
        self.assertNotIn('lossy_model', json.loads((self.root / 'index.json').read_text())['assets'][0])
        (self.root / 'derby/house/model.glb').write_bytes(glb(dict(UNLIT, emissiveTexture={'index': 0}, emissiveFactor=[0.5, 0.5, 0.5])))
        report = self.refresh()
        self.assertIn('house', report['refused'])
        self.assertNotIn('lossy_model', json.loads((self.root / 'index.json').read_text())['assets'][0])

    def test_changed_settings_or_tampered_output_are_not_current(self):
        self.refresh()
        lossy = 'derby/house/lossy.glb'
        self.assertTrue(lossy_assets.receipt_current(self.root, 'derby/house/model.glb', lossy, self.args))
        self.assertFalse(lossy_assets.receipt_current(self.root, 'derby/house/model.glb', lossy,
                                                      lossy_assets.default_settings(quality=60)))
        # Receipts written before --nearest-density existed lack that setting and re-derive.
        receipt_path = self.root / (lossy + '.receipt.json')
        receipt = json.loads(receipt_path.read_text())
        receipt['settings'].pop('nearest_density')
        receipt_path.write_text(json.dumps(receipt))
        self.assertFalse(lossy_assets.receipt_current(self.root, 'derby/house/model.glb', lossy, self.args))
        (self.root / lossy).write_bytes(b'tampered')
        self.assertFalse(lossy_assets.receipt_current(self.root, 'derby/house/model.glb', lossy, self.args))
        self.assertIn('house: lossy model bytes differ from its receipt', lossy_assets.verify_derivatives(self.root))

    def test_external_delivery_is_current_and_never_rederived(self):
        self.refresh()
        model, lossy = 'derby/house/model.glb', 'derby/house/lossy.glb'
        (self.root / lossy).write_bytes(b'right-sized delivery')
        receipt_path = self.root / (lossy + '.receipt.json')
        receipt = {'source': lossy_assets.sha(self.root / model), 'output': lossy_assets.sha(self.root / lossy),
                   'settings': {'algorithm': 'rightsize-foliage-atlas', 'algorithm_version': 1}}
        receipt_path.write_text(json.dumps(receipt))
        self.assertTrue(lossy_assets.external_delivery(self.root, model, lossy))
        self.assertTrue(lossy_assets.receipt_current(self.root, model, lossy, self.args))
        self.assertTrue(lossy_assets.receipt_current(self.root, model, lossy, lossy_assets.default_settings(quality=60)))
        self.assertIn('house', self.refresh()['current'])
        self.assertEqual(self.derived, [])
        self.assertEqual((self.root / lossy).read_bytes(), b'right-sized delivery')
        # A stale external delivery fails loudly and names its builder; it is not replaced.
        (self.root / lossy).write_bytes(b'tampered')
        with self.assertRaisesRegex(ValueError, 'stale delivery from the foliage atlas right-sizing builder'):
            lossy_assets.receipt_current(self.root, model, lossy, self.args)
        with self.assertRaisesRegex(ValueError, 'build_deliveries.py'):
            self.refresh()
        self.assertEqual(self.derived, [])
        self.assertEqual((self.root / lossy).read_bytes(), b'tampered')

    def test_algorithm_revision_invalidates_previous_receipts(self):
        self.refresh()
        path = self.root / 'derby/house/lossy.glb.receipt.json'
        receipt = json.loads(path.read_text())
        receipt['settings'].pop('algorithm_version')
        path.write_text(json.dumps(receipt))
        self.assertFalse(lossy_assets.receipt_current(
            self.root, 'derby/house/model.glb', 'derby/house/lossy.glb', self.args))

    def test_size_preserves_detail_across_surface_instead_of_only_median(self):
        # Half the asset was previously allowed to lose up to 4x its target density.
        size, required = lossy_assets.choose_size(
            self.args, np.ones(3), np.array([.01, .005, .0025]), np.array([51, 40, 9]))
        self.assertEqual((size, required), (400, 400))

    def test_quantization_keeps_thin_geometry_and_uv_triangles_as_floats(self):
        doc, buffers, _ = lossy_assets.read_glb(self.root / 'derby/house/model.glb')
        # A long triangle only 1e-6 wide collapses on the asset's uint16 grid.
        positions = np.array([[0, 0, 0], [1, 0, 0], [1, 1e-6, 0]], dtype=np.float32)
        body = bytearray(buffers[0])
        body[:36] = positions.tobytes()
        buffers = [bytes(body)]
        quantizer = lossy_assets.Quantizer(doc, buffers, 8)
        self.assertFalse(quantizer.quantize_positions)
        output = self.root / 'thin.glb'
        lossy_assets.write_lossy(doc, buffers, None, b'', output,
                                 normal_bits=8, reencoded={0: b'fake avif'})
        written, binary, _ = lossy_assets.read_glb(output)
        index = written['meshes'][0]['primitives'][0]['attributes']['POSITION']
        self.assertEqual(written['accessors'][index]['componentType'], 5126)
        self.assertNotIn('scale', written['nodes'][0])
        np.testing.assert_array_equal(lossy_assets.accessor_array(written, binary, index), positions)
        uv = positions[:, :2]
        _, template = quantizer.convert('TEXCOORD_0', uv, {'componentType': 5126}, [0, 1, 2])
        self.assertEqual(template['componentType'], 5126)
        uv = np.array([[0, 0], [1, 0], [0, 1]], dtype=np.float32)
        _, template = quantizer.convert('TEXCOORD_0', uv, {'componentType': 5126}, [0, 1, 2])
        self.assertEqual(template['componentType'], 5123)

    def test_untextured_derivative_preserves_transformed_geometry_without_quantization(self):
        doc, buffers, _ = lossy_assets.read_glb(self.root / 'derby/house/model.glb')
        doc['images'] = []
        doc['textures'] = []
        doc['materials'] = [{'pbrMetallicRoughness': {'baseColorFactor': [.5, .4, .3, 1]}}]
        doc['nodes'][0]['translation'] = [7, 8, 9]
        original = lossy_assets.accessor_array(doc, buffers, 0)
        output = self.root / 'untextured.glb'
        lossy_assets.write_lossy(doc, buffers, [], b'', output, reencoded={})
        written, binary, _ = lossy_assets.read_glb(output)
        self.assertEqual(written['nodes'], doc['nodes'])
        self.assertEqual(written['materials'], doc['materials'])
        self.assertEqual(written['images'], [])
        self.assertNotIn('EXT_texture_avif', written.get('extensionsRequired', []))
        index = written['meshes'][0]['primitives'][0]['attributes']['POSITION']
        np.testing.assert_array_equal(lossy_assets.accessor_array(written, binary, index), original)
        self.assertEqual(lossy_assets.static_check(self.root, 'untextured.glb', quantize=False), [])
        self.assertTrue(lossy_assets.static_check(self.root, 'untextured.glb'))

    def test_reencoded_duplicate_images_share_one_buffer(self):
        doc, buffers, _ = lossy_assets.read_glb(self.root / 'derby/house/model.glb')
        doc['images'].append(dict(doc['images'][0]))
        output = self.root / 'shared-images.glb'
        lossy_assets.write_lossy(doc, buffers, [], b'', output,
                                 reencoded={0: b'same avif', 1: b'same avif'})
        written, _, _ = lossy_assets.read_glb(output)
        self.assertEqual(written['images'][0]['bufferView'], written['images'][1]['bufferView'])

    def test_triangle_precision_rejects_flips_and_preserves_safe_rounding(self):
        triangle = np.array([[0., 0.], [1., 0.], [0., 1.]])
        self.assertFalse(lossy_assets.triangle_precision_safe(triangle, triangle[[0, 2, 1]], [0, 1, 2]))
        self.assertTrue(lossy_assets.triangle_precision_safe(triangle, triangle + 1e-6, [0, 1, 2]))

    def test_safe_geometry_still_quantizes_and_roundtrips(self):
        doc, buffers, _ = lossy_assets.read_glb(self.root / 'derby/house/model.glb')
        output = self.root / 'safe.glb'
        lossy_assets.write_lossy(doc, buffers, None, b'', output,
                                 normal_bits=8, reencoded={0: b'fake avif'})
        written, binary, _ = lossy_assets.read_glb(output)
        index = written['meshes'][0]['primitives'][0]['attributes']['POSITION']
        self.assertEqual(written['accessors'][index]['componentType'], 5123)
        positions = lossy_assets.accessor_array(written, binary, index, dequantize=True)
        node = written['nodes'][0]
        np.testing.assert_allclose(positions * node['scale'] + node['translation'],
                                   lossy_assets.accessor_array(doc, buffers, 0), atol=1 / 65535)

    def test_nested_mesh_nodes_inherit_one_dequantization_transform(self):
        doc, buffers, _ = lossy_assets.read_glb(self.root / 'derby/house/model.glb')
        # A child mesh node (e.g. a support pole under its canopy) must not be scaled twice.
        doc['nodes'].append({'name': 'child', 'mesh': 0})
        doc['nodes'][0]['children'] = [len(doc['nodes']) - 1]
        output = self.root / 'nested.glb'
        lossy_assets.write_lossy(doc, buffers, None, b'', output,
                                 normal_bits=8, reencoded={0: b'fake avif'})
        written, _, _ = lossy_assets.read_glb(output)
        self.assertIn('scale', written['nodes'][0])
        self.assertNotIn('scale', written['nodes'][-1])
        self.assertNotIn('translation', written['nodes'][-1])
        # A transformed node between two mesh nodes would not commute with the grid.
        doc['nodes'].append({'name': 'offset', 'translation': [1, 2, 3], 'children': [len(doc['nodes']) - 1]})
        doc['nodes'][0]['children'] = [len(doc['nodes']) - 1]
        self.assertFalse(lossy_assets.Quantizer(doc, buffers, 8).quantize_positions)

    def test_previews_follow_the_lossy_model_and_rebuild_when_it_changes(self):
        self.refresh(previews=True)
        entry = json.loads((self.root / 'index.json').read_text())['assets'][0]
        self.assertEqual((entry['preview_model'], self.previews), ('derby/house/preview.glb', ['derby/house/lossy.glb']))
        self.assertEqual(lossy_assets.verify_derivatives(self.root), [])
        self.refresh(previews=True)
        self.assertEqual(self.previews, [])
        (self.root / 'derby/house/model.glb').write_bytes(glb(dict(UNLIT, doubleSided=True)))
        self.refresh(previews=True)
        self.assertEqual((self.derived, self.previews), (['house'], ['derby/house/lossy.glb']))
        # Reject preview-only generation before removing any current derivatives.
        before = {p.name: p.read_bytes() for p in (self.root / 'derby/house').iterdir()}
        with self.assertRaisesRegex(ValueError, 'requires lossy derivation'):
            self.refresh(previews=True, lossy=False)
        self.assertEqual(before, {p.name: p.read_bytes() for p in (self.root / 'derby/house').iterdir()})
        self.refresh(previews=False, lossy=False)
        self.assertFalse((self.root / 'derby/house/preview.glb').exists())
        self.assertEqual(lossy_assets.verify_derivatives(self.root), [])

    def test_unreferenced_textured_materials_are_kept_untextured(self):
        from types import SimpleNamespace
        model = self.root / 'derby/house/model.glb'
        model.write_bytes(glb(UNLIT, extra_materials=[dict(UNLIT, name='spline leftover')]))
        self.assertEqual(lossy_assets.static_check(self.root, 'derby/house/model.glb'), [])
        doc, binary, _ = lossy_assets.read_glb(model)

        class FakeUV:  # The new atlas UVs Blender would hold for the one triangle.
            def __len__(self): return 3
            def foreach_get(self, _name, values): values[:] = [0, 0, 1, 0, 0, 1]
        obj = SimpleNamespace(data=SimpleNamespace(uv_layers={lossy_assets.NEW_UV: SimpleNamespace(uv=FakeUV())}))
        record = {'object': obj, 'mesh': 0, 'corners': [[(0, 0), (0, 1), (0, 2)]],
                  'materials': [(None, 'Linear', 'REPEAT', 0)]}
        output = self.root / 'derby/house/lossy.glb'
        lossy_assets.write_lossy(doc, binary, [record], b'avif', output)
        written, _, _ = lossy_assets.read_glb(output)
        self.assertEqual(written['materials'][0]['pbrMetallicRoughness']['baseColorTexture'], {'index': 0})
        self.assertNotIn('baseColorTexture', written['materials'][1]['pbrMetallicRoughness'])
        self.assertEqual(written['materials'][1]['name'], 'spline leftover')
        self.assertEqual(len(written['textures']), 1)

    def test_preview_receipts_must_bind_the_lossy_model(self):
        self.refresh()
        preview = self.root / 'derby/house/preview.glb'
        preview.write_bytes(b'preview')
        lossy_sha = sha((self.root / 'derby/house/lossy.glb').read_bytes())
        Path(str(preview) + '.receipt.json').write_text(json.dumps(
            {'source': lossy_sha, 'source_model': 'derby/house/lossy.glb', 'output': sha(b'preview')}))
        index = json.loads((self.root / 'index.json').read_text())
        index['assets'][0]['preview_model'] = 'derby/house/preview.glb'
        (self.root / 'index.json').write_text(json.dumps(index))
        self.assertEqual(lossy_assets.verify_derivatives(self.root), [])
        Path(str(preview) + '.receipt.json').write_text(json.dumps(
            {'source': 'f' * 64, 'source_model': 'derby/house/lossy.glb', 'output': sha(b'preview')}))
        self.assertTrue(lossy_assets.verify_derivatives(self.root))

    def test_original_model_preview_receipt_is_rejected(self):
        self.refresh(previews=True)
        model = self.root / 'derby/house/model.glb'
        preview = self.root / 'derby/house/preview.glb'
        receipt = Path(str(preview) + '.receipt.json')
        data = json.loads(receipt.read_text())
        data.update(source_model='derby/house/model.glb', source=sha(model.read_bytes()))
        receipt.write_text(json.dumps(data))
        self.assertIn('house: preview receipt does not bind the current lossy model',
                      lossy_assets.verify_derivatives(self.root))

    def test_asset_preview_policy_rebuilds_only_preview_and_survives_refresh(self):
        self.refresh(previews=True)
        descriptor = self.root / 'derby/house/asset.json'
        data = json.loads(descriptor.read_text())
        data['preview_policy'] = {'sampled_color_texels_min': 65536}
        descriptor.write_text(json.dumps(data))
        self.refresh(previews=True)
        self.assertEqual(self.derived, [])
        self.assertEqual(self.previews, ['derby/house/lossy.glb'])
        row = json.loads((self.root / 'index.json').read_text())['assets'][0]
        self.assertEqual(row['preview_policy'], data['preview_policy'])
        self.refresh(previews=True)
        self.assertEqual(self.previews, [])
        del data['preview_policy']
        descriptor.write_text(json.dumps(data))
        self.refresh(previews=True)
        self.assertEqual(self.derived, [])
        self.assertEqual(self.previews, ['derby/house/lossy.glb'])

    def test_lossy_receipt_can_declare_the_preview_policy_of_its_delivery(self):
        self.refresh(previews=True)
        with patch.object(lossy_assets, 'preview_fingerprint', lambda: 'fp'):
            lossy, preview = 'derby/house/lossy.glb', 'derby/house/preview.glb'
            self.assertEqual(lossy_assets.effective_preview_policy(self.root / lossy), {})
            self.assertTrue(lossy_assets.preview_current(self.root, lossy, preview))
            receipt_path = self.root / (lossy + '.receipt.json')
            receipt = json.loads(receipt_path.read_text())
            receipt['preview_policy'] = {'forced_texture_edge': 64}
            receipt_path.write_text(json.dumps(receipt))
            declared = {'forced_texture_edge': 64}
            self.assertEqual(lossy_assets.effective_preview_policy(self.root / lossy), declared)
            self.assertEqual(lossy_assets.effective_preview_policy(self.root / lossy, {'sampled_color_texels_min': 65536}),
                             {'sampled_color_texels_min': 65536, 'forced_texture_edge': 64})
            # The existing default-policy preview is now stale; one built with the declared policy is current.
            self.assertFalse(lossy_assets.preview_current(self.root, lossy, preview))
            self.assertIn('house: preview policy differs from its receipt', lossy_assets.verify_derivatives(self.root))
            self.fake_preview(self.root / lossy, lossy, self.root / preview, declared)
            self.assertTrue(lossy_assets.preview_current(self.root, lossy, preview))
            self.assertEqual(lossy_assets.verify_derivatives(self.root), [])
            receipt['preview_policy'] = {'forced_texture_edge': 8}
            receipt_path.write_text(json.dumps(receipt))
            with self.assertRaisesRegex(ValueError, 'forced_texture_edge'):
                lossy_assets.effective_preview_policy(self.root / lossy)

    def test_preview_writer_requires_a_receipted_lossy_source(self):
        model = self.root / 'derby/house/model.glb'
        output = model.with_name('preview.glb')
        with self.assertRaisesRegex(ValueError, 'Previews require a lossy model'):
            lossy_assets.write_preview(model, 'derby/house/model.glb', output)
        source = model.with_name('lossy.glb')
        source.write_bytes(b'lossy')
        with self.assertRaisesRegex(ValueError, 'lacks a lossy receipt'):
            lossy_assets.write_preview(source, 'derby/house/lossy.glb', output)
        Path(str(source) + '.receipt.json').write_text(json.dumps({'source': 'original', 'output': 'stale'}))
        with self.assertRaisesRegex(ValueError, 'does not match its lossy receipt'):
            lossy_assets.write_preview(source, 'derby/house/lossy.glb', output)
        self.assertFalse(output.exists())

    def test_preview_writer_invokes_internal_module(self):
        from io import BytesIO
        from PIL import Image
        png = BytesIO()
        Image.new('RGB', (8, 8), (90, 80, 70)).save(png, format='PNG')
        source = self.root / 'derby/house/lossy.glb'
        source.write_bytes(glb(UNLIT, image_bytes=png.getvalue()))
        Path(str(source) + '.receipt.json').write_text(json.dumps(
            {'source': sha(source.read_bytes()), 'output': sha(source.read_bytes())}))
        output = source.with_name('preview.glb')
        info = lossy_assets.write_preview(source, 'derby/house/lossy.glb', output)
        self.assertGreater(info['bytes'], 0)
        receipt = json.loads(Path(str(output) + '.receipt.json').read_text())
        self.assertEqual(receipt['source_model'], 'derby/house/lossy.glb')
        self.assertEqual(receipt['output'], sha(output.read_bytes()))

    def test_library_publish_and_rollback_restore_the_previous_state(self):
        run = Path(self.temporary.name) / 'run'
        stage = run / 'stage'
        self.derived, self.previews = [], []
        self.fake_derive('house', self.root / 'derby/house/model.glb', stage / 'derby/house/lossy.glb', self.args, None)
        self.fake_preview(stage / 'derby/house/lossy.glb', 'derby/house/lossy.glb', stage / 'derby/house/preview.glb')
        files = {name: stage / name for name in ('derby/house/lossy.glb', 'derby/house/lossy.glb.receipt.json',
                                                 'derby/house/preview.glb', 'derby/house/preview.glb.receipt.json')}
        fields = {'lossy_model': 'derby/house/lossy.glb', 'preview_model': 'derby/house/preview.glb'}
        (run / 'backup').mkdir(parents=True)
        (run / 'backup/index.json').write_bytes((self.root / 'index.json').read_bytes())
        record = {'root': str(self.root), 'files': [], 'index': [], 'reports': {}, 'failures': {}}
        model_sha = sha((self.root / 'derby/house/model.glb').read_bytes())
        lossy_assets.publish_one(self.root, run, 'house', 'derby/house/model.glb', files, fields, model_sha, record)
        entry = json.loads((self.root / 'index.json').read_text())['assets'][0]
        self.assertEqual((entry['lossy_model'], entry['preview_model']), (fields['lossy_model'], fields['preview_model']))
        self.assertEqual(lossy_assets.verify_derivatives(self.root), [])
        with self.assertRaisesRegex(ValueError, 'Model changed'):
            lossy_assets.publish_one(self.root, run, 'house', 'derby/house/model.glb', files, fields, 'a' * 64,
                                     dict(record, files=[], index=[]))
        lossy_assets.main_rollback(type('Args', (), {'run': run})())
        entry = json.loads((self.root / 'index.json').read_text())['assets'][0]
        self.assertNotIn('lossy_model', entry)
        self.assertNotIn('preview_model', entry)
        self.assertFalse((self.root / 'derby/house/lossy.glb').exists())
        self.assertFalse((self.root / 'derby/house/preview.glb').exists())


if __name__ == '__main__':
    unittest.main()
