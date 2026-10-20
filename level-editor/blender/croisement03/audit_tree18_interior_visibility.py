"""Compare saved source fronts against inferred interiors in native projection."""
import argparse
import hashlib
import io
import json
import math
from pathlib import Path
import re
import struct

import numpy as np
from PIL import Image


def run(model, output, phase, include_wood=False):
    raw = model.read_bytes()
    size = struct.unpack_from('<I', raw, 12)[0]
    doc = json.loads(raw[20:20 + size])
    blob = raw[28 + size:]
    images = {}
    sine, cosine = math.sin(math.radians(35)), math.cos(math.radians(35))
    depths = {key: np.full((960, 1408), -np.inf) for key in ('source', 'interior', 'wood', 'contacts')}
    colors = np.zeros((960, 1408, 4), dtype=np.uint8)
    wood_colors = np.zeros_like(colors)

    def array(index):
        a = doc['accessors'][index]
        v = doc['bufferViews'][a['bufferView']]
        dt = np.dtype({5126: '<f4', 5125: '<u4', 5123: '<u2', 5121: 'u1'}[a['componentType']])
        width = {'SCALAR': 1, 'VEC2': 2, 'VEC3': 3, 'VEC4': 4}[a['type']]
        return np.ndarray((a['count'], width), dtype=dt, buffer=blob,
                            offset=v.get('byteOffset', 0) + a.get('byteOffset', 0),
                            strides=(v.get('byteStride', dt.itemsize * width), dt.itemsize)).copy()

    def raster(primitive, matrix, category):
        vertices = array(primitive['attributes']['POSITION']) @ matrix[:3, :3].T + matrix[:3, 3]
        xy = np.stack((vertices[:, 0] + 437, sine * (vertices[:, 2] + 869) - cosine * vertices[:, 1]), 1)
        z = vertices @ np.array([0, sine, cosine])
        uv = (array(primitive['attributes']['TEXCOORD_0']) if 'TEXCOORD_0' in primitive['attributes']
              else np.zeros((len(vertices), 2)))
        material = doc['materials'][primitive['material']]
        pbr = material['pbrMetallicRoughness']
        if 'baseColorTexture' in pbr:
            tex = pbr['baseColorTexture']['index']
            image_index = doc['textures'][tex]['source']
            if image_index not in images:
                view = doc['bufferViews'][doc['images'][image_index]['bufferView']]
                offset = view.get('byteOffset', 0)
                images[image_index] = np.array(Image.open(io.BytesIO(blob[offset:offset + view['byteLength']])).convert('RGBA'))
            im = images[image_index]
        else:
            im = np.round(np.array(pbr.get('baseColorFactor', [1, 1, 1, 1])) * 255).astype(np.uint8)[None, None, :]
        h, w = im.shape[:2]
        rgb_image = im
        if 'emissiveTexture' in material:
            rgb_index = doc['textures'][material['emissiveTexture']['index']]['source']
            if rgb_index not in images:
                view = doc['bufferViews'][doc['images'][rgb_index]['bufferView']]
                offset = view.get('byteOffset', 0)
                images[rgb_index] = np.array(Image.open(io.BytesIO(blob[offset:offset + view['byteLength']])).convert('RGBA'))
            rgb_image = images[rgb_index]
        for indices in array(primitive['indices']).reshape(-1, 3):
            t = xy[indices]
            lo = np.maximum(np.floor(t.min(0) - .5).astype(int), [0, 0])
            hi = np.minimum(np.ceil(t.max(0) - .5).astype(int), [1407, 959])
            if np.any(lo > hi):
                continue
            xx, yy = np.meshgrid(np.arange(lo[0], hi[0] + 1), np.arange(lo[1], hi[1] + 1))
            x, y = xx.ravel(), yy.ravel()
            q = np.stack((x + .5, y + .5), 1) - t[0]
            a, b = t[1] - t[0], t[2] - t[0]
            det = a[0] * b[1] - a[1] * b[0]
            if abs(det) < 1e-10:
                continue
            u = (q[:, 0] * b[1] - q[:, 1] * b[0]) / det
            v = (a[0] * q[:, 1] - a[1] * q[:, 0]) / det
            bary = np.stack((1 - u - v, u, v), 1)
            valid = (bary >= -1e-7).all(1)
            coords = bary @ uv[indices]
            tx = np.clip(np.floor(coords[:, 0] * w).astype(int), 0, w - 1)
            ty = np.clip(np.floor(coords[:, 1] * h).astype(int), 0, h - 1)
            rgba = im[ty, tx]
            if rgb_image is not im:
                rh, rw = rgb_image.shape[:2]
                rx = np.clip(np.floor(coords[:, 0] * rw).astype(int), 0, rw - 1)
                ry = np.clip(np.floor(coords[:, 1] * rh).astype(int), 0, rh - 1)
                rgba = rgba.copy()
                rgba[:, :3] = rgb_image[ry, rx, :3]
            valid &= rgba[:, 3] >= 128
            depth = bary @ z[indices]
            valid &= depth > depths[category][y, x]
            depths[category][y[valid], x[valid]] = depth[valid]
            if category == 'source':
                colors[y[valid], x[valid]] = rgba[valid]
            elif category == 'wood':
                wood_colors[y[valid], x[valid]] = rgba[valid]

    def walk(index, parent):
        node = doc['nodes'][index]
        name = node.get('name', '')
        match = re.fullmatch(r'tree18-source-phase-(\d\d)', name)
        if match and int(match[1]) != phase:
            return
        m = np.eye(4)
        if 'matrix' in node:
            m = np.array(node['matrix']).reshape(4, 4).T
        else:
            x, y, z, w = node.get('rotation', [0, 0, 0, 1])
            m[:3, :3] = np.array([[1-2*(y*y+z*z), 2*(x*y-z*w), 2*(x*z+y*w)], [2*(x*y+z*w), 1-2*(x*x+z*z), 2*(y*z-x*w)], [2*(x*z-y*w), 2*(y*z+x*w), 1-2*(x*x+y*y)]]) @ np.diag([1, 1, 1] if match else node.get('scale', [1, 1, 1]))
            m[:3, 3] = node.get('translation', [0, 0, 0])
        m = parent @ m
        if 'mesh' in node:
            for primitive in doc['meshes'][node['mesh']]['primitives']:
                material = doc['materials'][primitive['material']].get('name', '').removesuffix(' / generated RGB candidate')
                if 'observed front' in material:
                    raster(primitive, m, 'source')
                elif material in ('EXPLICIT_UNKNOWN_LEAF_INTERIOR', 'Tree18 local leaf clusters UNKNOWN', 'Tree18 observed patch UNKNOWN reverse'):
                    raster(primitive, m, 'interior')
                    if material == 'EXPLICIT_UNKNOWN_LEAF_INTERIOR' and doc['accessors'][primitive['attributes']['POSITION']]['count'] == 48:
                        raster(primitive, m, 'contacts')
                elif include_wood and (name.startswith('Physical inferred Tree18') or name == 'scenery-tree18-united-forks-approved-triangles' or name in ('building-033', 'building-034')):
                    raster(primitive, m, 'wood')
        for child in node.get('children', []):
            walk(child, m)

    for node in doc['scenes'][doc.get('scene', 0)]['nodes']:
        walk(node, np.eye(4))
    known = np.isfinite(depths['source'])
    inferred = np.isfinite(depths['interior'])
    overlap = known & inferred
    delta = np.zeros(known.shape)
    delta[overlap] = depths['interior'][overlap] - depths['source'][overlap]
    hidden = overlap & (delta > .01)
    output.mkdir(parents=True, exist_ok=False)
    visual = colors.copy()
    visual[hidden] = [255, 0, 100, 255]
    visual[inferred & ~known] = [100, 100, 100, 255]
    Image.fromarray(visual).save(output / 'source-interior-visibility.png')
    Image.fromarray(colors).save(output / 'source-fronts.png')
    result = {'model_sha256': hashlib.sha256(raw).hexdigest(), 'phase': phase,
              'source_front_pixels': int(known.sum()), 'interior_pixels': int(inferred.sum()),
              'source_hidden_by_interior_pixels': int(hidden.sum()),
              'max_interior_ahead_of_source': float(delta[hidden].max()) if hidden.any() else 0,
              'interior_outside_accepted_source_pixels': int((inferred & ~known).sum()),
              'limits': ['Nearest texture sampling at native pixel centers; not GPU filtering proof.',
                         'Accepted source-front domain only: independent native ownership audit still required.',
                         ('Crown comparison excludes foreign occluders; retained wood checked separately.' if include_wood else 'Crown source/front comparison excludes wood and foreign occluders.')]}
    if include_wood:
        wood_front = np.isfinite(depths['wood']) & (depths['wood'] > depths['source'])
        combined = colors.copy()
        combined[wood_front] = wood_colors[wood_front]
        Image.fromarray(combined).save(output / 'crown-with-wood.png')
        np.save(output / 'wood-depth-native.npy', (depths['wood'] + 869 * cosine).astype(np.float32))
        np.save(output / 'wood-contact-depth-native.npy', (np.maximum(depths['wood'], depths['contacts']) + 869 * cosine).astype(np.float32))
        result['terminal_contacts_in_front_of_source_pixels'] = int((known & (depths['contacts'] > depths['source'] + .01)).sum())
        result['wood_in_front_of_source_pixels'] = int((wood_front & known).sum())
        result['wood_scope'] = 'Retained united forks, eight inferred supports, building033/034; no terrain/foreign objects.'
    (output / 'report.json').write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps(result))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('model', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--phase', type=int, default=0)
    parser.add_argument('--include-wood', action='store_true')
    args = parser.parse_args()
    run(args.model, args.output, args.phase, args.include_wood)
