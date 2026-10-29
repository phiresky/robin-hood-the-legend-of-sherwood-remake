"""Exact inferred-texel provenance alongside conservative vertex protection.

COLOR_0.r remains the edit-protection channel. This additive record describes
mixed RGB provenance without granting a fill permission or altering cutouts.
"""
import base64
import hashlib
import io
import json
from pathlib import Path
import struct
import zlib

import numpy as np
from PIL import Image

DETAIL = 'source_ownership_inferred_texels'
PROVENANCE = 'mixed-observed-inferred'
POLICY = 'conservative-protection'


def rgba_bytes(encoded):
    with Image.open(io.BytesIO(encoded)) as image:
        return np.asarray(image.convert('RGBA'))


def texture_digest(rgba):
    rgba = np.asarray(rgba)
    if rgba.dtype != np.uint8 or rgba.ndim != 3 or rgba.shape[2] != 4:
        raise ValueError('Ownership texture binding requires RGBA8 pixels')
    height, width = rgba.shape[:2]
    return hashlib.sha256(struct.pack('<II', width, height) + rgba.tobytes()).hexdigest()


def metadata(mask, rgba, proof_sha256):
    mask = np.asarray(mask)
    rgba = np.asarray(rgba)
    if mask.dtype != bool or mask.ndim != 2 or mask.shape != rgba.shape[:2]:
        raise ValueError('Ownership mask must match the texture dimensions')
    if not mask.any() or np.any(mask & (rgba[::-1, :, 3] < 128)):
        raise ValueError('Inferred texels must identify nonempty physical coverage')
    raw = mask.astype(np.uint8).tobytes()
    record = dict(version=1, width=mask.shape[1], height=mask.shape[0], row_order='bottom-up',
                  encoding='zlib-u8-base64', inferred_texels=int(mask.sum()),
                  mask_sha256=hashlib.sha256(raw).hexdigest(),
                  rgba8_sha256=texture_digest(rgba), proof_sha256=proof_sha256,
                  data=base64.b64encode(zlib.compress(raw, 9)).decode('ascii'))
    extras = {DETAIL: json.dumps(record, separators=(',', ':')),
              'source_ownership_rgb_provenance': PROVENANCE,
              'source_ownership_vertex_policy': POLICY,
              'source_ownership_texture_domain': 'display-atlas',
              'source_ownership_hidden_texel_proof': proof_sha256,
              'foliage_fully_observed': False}
    validate(extras, rgba)
    return extras


def validate(extras, rgba=None):
    """Return the exact inferred mask; reject incomplete or stale declarations."""
    declared = (DETAIL in extras or 'source_ownership_hidden_texel_proof' in extras or
                extras.get('source_ownership_rgb_provenance') == PROVENANCE)
    if not declared:
        return None
    if (extras.get('source_ownership_rgb_provenance') != PROVENANCE or
            extras.get('source_ownership_vertex_policy') != POLICY or
            extras.get('foliage_fully_observed') is not False):
        raise ValueError('Mixed foliage RGB requires explicit conservative provenance')
    try:
        record = json.loads(extras[DETAIL])
        width, height = record['width'], record['height']
        if (type(width) != int or type(height) != int or width <= 0 or height <= 0 or
                width * height > 268435456 or record['version'] != 1 or
                record['encoding'] != 'zlib-u8-base64' or record['row_order'] != 'bottom-up'):
            raise ValueError('Unsupported inferred-texel encoding')
        for name in ('mask_sha256', 'rgba8_sha256', 'proof_sha256'):
            digest = record[name]
            if len(digest) != 64 or any(c not in '0123456789abcdef' for c in digest):
                raise ValueError('Invalid ownership digest')
        if extras.get('source_ownership_hidden_texel_proof') != record['proof_sha256']:
            raise ValueError('Ownership proof binding differs')
        decoder = zlib.decompressobj()
        raw = decoder.decompress(base64.b64decode(record['data'], validate=True), width * height + 1)
        if len(raw) != width * height or not decoder.eof or decoder.unused_data:
            raise ValueError('Incorrect ownership mask payload length')
        if hashlib.sha256(raw).hexdigest() != record['mask_sha256']:
            raise ValueError('Ownership mask digest differs')
        mask = np.frombuffer(raw, dtype=np.uint8).reshape(height, width)
        if np.any(mask > 1) or not mask.any() or int(mask.sum()) != record['inferred_texels']:
            raise ValueError('Invalid ownership mask values/count')
        mask = mask.astype(bool)
        domain = extras.get('source_ownership_texture_domain')
        if domain == 'source-atlas':
            derivative = json.loads(extras['source_ownership_derivative'])
            digest = derivative['source_model_sha256']
            crop = derivative['crop_box_top_origin']
            output_size = derivative['output_size']
            if (len(digest) != 64 or any(c not in '0123456789abcdef' for c in digest) or
                    derivative['source_size'] != [width, height] or len(crop) != 4 or
                    not all(type(v) == int for v in crop) or
                    not (0 <= crop[0] < crop[2] <= width and 0 <= crop[1] < crop[3] <= height) or
                    len(output_size) != 2 or not all(type(v) == int and v > 0 for v in output_size)):
                raise ValueError('Invalid derivative source-atlas provenance')
            if rgba is not None and list(np.asarray(rgba).shape[1::-1]) != output_size:
                raise ValueError('Derivative dimensions differ from provenance')
        elif domain != 'display-atlas':
            raise ValueError('Ownership must declare its texture coordinate domain')
        if rgba is not None and domain == 'display-atlas':
            if np.asarray(rgba).shape[:2] != mask.shape or texture_digest(rgba) != record['rgba8_sha256']:
                raise ValueError('Ownership is bound to another texture')
            if np.any(mask & (rgba[::-1, :, 3] < 128)):
                raise ValueError('Inferred mask changed physical coverage')
        return mask
    except (KeyError, TypeError, json.JSONDecodeError, zlib.error) as error:
        raise ValueError('Malformed foliage ownership record') from error


def reference_metadata(extras, source_model_sha256, crop_box, output_size):
    """Retain exact original provenance on a reencoded/resized display derivative.

    This does not reclassify delivery pixels. Its mask still addresses the
    original source atlas, and the display remains conservatively protected.
    """
    if validate(extras) is None:
        return dict(extras)
    if extras.get('source_ownership_texture_domain') != 'display-atlas':
        raise ValueError('Derive from an original bound display atlas, not a derivative')
    record = json.loads(extras[DETAIL])
    result = dict(extras)
    result['source_ownership_texture_domain'] = 'source-atlas'
    result['source_ownership_derivative'] = json.dumps(dict(
        source_model_sha256=source_model_sha256,
        source_size=[record['width'], record['height']],
        crop_box_top_origin=list(crop_box), output_size=list(output_size)), separators=(',', ':'))
    validate(result)
    return result


def validate_export(path):
    """Bind declarations to actual exported pixels, independent of PNG encoding."""
    path = Path(path)
    data = path.read_bytes()
    if data[:4] == b'glTF':
        length, kind = struct.unpack_from('<II', data, 12)
        if kind != 0x4E4F534A:
            raise ValueError('Missing GLB JSON chunk')
        doc = json.loads(data[20:20 + length])
        binary = data[28 + length:]
    else:
        doc, binary = json.loads(data), None
    for material in doc.get('materials', []):
        extras = material.get('extras', {})
        if validate(extras) is None:
            continue
        texture = doc['textures'][material['pbrMetallicRoughness']['baseColorTexture']['index']]
        source = texture.get('source')
        if source is None:
            source = texture.get('extensions', {}).get('EXT_texture_avif', {}).get('source')
        if source is None:
            raise ValueError('Ownership texture has no image source')
        image = doc['images'][source]
        if 'uri' in image:
            encoded = (path.parent / image['uri']).read_bytes()
        else:
            view = doc['bufferViews'][image['bufferView']]
            buffer = doc['buffers'][view.get('buffer', 0)]
            payload = (path.parent / buffer['uri']).read_bytes() if 'uri' in buffer else binary
            offset = view.get('byteOffset', 0)
            encoded = payload[offset:offset + view['byteLength']]
        validate(extras, rgba_bytes(encoded))


def attach(blend, output, object_name, slot, mask_path, proof_path):
    """Save a fresh editable with metadata only; caller owns review/publication."""
    import bpy
    if output.exists():
        raise ValueError('Use a fresh output blend')
    proof = json.loads(proof_path.read_text())
    digest = hashlib.sha256(mask_path.read_bytes()).hexdigest()
    if digest != proof['mask_sha256']:
        raise ValueError('Proof mask changed')
    with np.load(mask_path, allow_pickle=False) as archive:
        mask = archive['safe'].copy()
    bpy.ops.wm.open_mainfile(filepath=str(blend))
    material = bpy.data.objects[object_name].data.materials[slot]
    textures = [n for n in material.node_tree.nodes if n.type == 'TEX_IMAGE' and n.image]
    if len(textures) != 1 or textures[0].interpolation != 'Closest' or not textures[0].image.packed_file:
        raise ValueError('Expected one immutable nearest-filter physical texture')
    if material.get('source_ownership_channel') != 'vertex-color-r':
        raise ValueError('Expected conservative vertex ownership')
    values = metadata(mask, rgba_bytes(bytes(textures[0].image.packed_file.data)),
                      hashlib.sha256(proof_path.read_bytes()).hexdigest())
    for key, value in values.items():
        material[key] = value
    output.parent.mkdir(parents=True, exist_ok=True)
    bpy.context.preferences.filepaths.save_version = 0
    bpy.ops.wm.save_as_mainfile(filepath=str(output), compress=True)
    print('MIXED FOLIAGE PROVENANCE ATTACHED', output, flush=True)


if __name__ == '__main__':
    import argparse
    import sys
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('blend', 'output', 'mask', 'proof'):
        parser.add_argument('--' + name, type=Path, required=True)
    parser.add_argument('--object', required=True)
    parser.add_argument('--slot', type=int, required=True)
    args = parser.parse_args(sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else None)
    attach(args.blend.resolve(), args.output.resolve(), args.object, args.slot, args.mask.resolve(), args.proof.resolve())
