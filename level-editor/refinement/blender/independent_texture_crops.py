"""Crop independent material images while preserving all original UV accessors.

A texture-specific KHR_texture_transform composes the crop with the existing
axis-aligned transform. The planner unions every use of each image, including
inactive meshes. Unsupported or unbounded uses keep their original image.
"""
import copy
import math

import numpy as np

TRANSFORM = 'KHR_texture_transform'


def texture_infos(value, path=()):
    """Core and material-extension textureInfo fields, excluding user extras."""
    if isinstance(value, list):
        for index, item in enumerate(value):
            yield from texture_infos(item, path + (str(index),))
        return
    if not isinstance(value, dict):
        return
    for key, item in value.items():
        if key == 'extras':
            continue
        if key.endswith('Texture') and isinstance(item, dict) and 'index' in item:
            yield path + (key,), item
        elif isinstance(item, (dict, list)):
            yield from texture_infos(item, path + (key,))


def image_sources(doc, info):
    texture = doc['textures'][info['index']]
    result = {texture['source']} if 'source' in texture else set()
    for extension in texture.get('extensions', {}).values():
        if isinstance(extension, dict) and 'source' in extension:
            result.add(extension['source'])
    if not result:
        raise ValueError('TextureInfo has no image source')
    return result


def array(doc, buffers, index):
    accessor = doc['accessors'][index]
    if 'sparse' in accessor or 'bufferView' not in accessor:
        raise ValueError('Sparse or implicit UV/index accessors are unsupported')
    dtype = {5120: '<i1', 5121: '<u1', 5122: '<i2', 5123: '<u2', 5125: '<u4', 5126: '<f4'}[accessor['componentType']]
    components = {'SCALAR': 1, 'VEC2': 2}[accessor['type']]
    view = doc['bufferViews'][accessor['bufferView']]
    if view.get('extensions', {}).get('EXT_meshopt_compression') or view.get('extensions', {}).get('KHR_meshopt_compression'):
        raise ValueError('Decode compressed UV/index accessors before planning crops')
    item = np.dtype(dtype).itemsize
    start = view.get('byteOffset', 0) + accessor.get('byteOffset', 0)
    stride = view.get('byteStride', item * components)
    result = np.ndarray((accessor['count'], components), dtype=dtype,
                        buffer=buffers[view.get('buffer', 0)], offset=start,
                        strides=(stride, item)).astype(np.float64)
    if accessor.get('normalized') and accessor['componentType'] != 5126:
        maximum = np.iinfo(np.dtype(dtype)).max
        result = np.maximum(result / maximum, -1)
    return result[:, 0] if components == 1 else result


def uv_transform(info):
    transform = info.get('extensions', {}).get(TRANSFORM, {})
    rotation = transform.get('rotation', 0)
    if not math.isfinite(rotation) or rotation != 0:
        raise ValueError('Rotated texture transforms require a different UV representation')
    scale, offset = np.asarray(transform.get('scale', [1, 1]), float), np.asarray(transform.get('offset', [0, 0]), float)
    if scale.shape != (2,) or offset.shape != (2,) or not np.isfinite(scale).all() or not np.isfinite(offset).all():
        raise ValueError('Invalid texture transform')
    coord = transform.get('texCoord', info.get('texCoord', 0))
    if type(coord) != int or not 0 <= coord < 4:
        raise ValueError('Delivery supports only TEXCOORD_0 through TEXCOORD_3')
    return coord, scale, offset


def active_images(doc):
    """Images referenced by primitive materials reachable from any scene."""
    meshes, seen = set(), set()
    def visit(index):
        if index in seen:
            return
        seen.add(index)
        node = doc['nodes'][index]
        if 'mesh' in node:
            meshes.add(node['mesh'])
        for child in node.get('children', []):
            visit(child)
    for scene in doc.get('scenes', []):
        for node in scene.get('nodes', []):
            visit(node)
    materials = {p['material'] for m in meshes for p in doc['meshes'][m]['primitives'] if 'material' in p}
    return {image for material in materials for _, info in texture_infos(doc['materials'][material])
            for image in image_sources(doc, info)}


def plan_crops(doc, buffers, sizes, padding=8, multiple=4):
    """Return safe exact-pixel crop boxes and explicit per-image refusal reasons."""
    if padding < 1 or multiple < 1:
        raise ValueError('Crops require positive padding/alignment')
    sizes = {int(key): tuple(size) for key, size in sizes.items()}
    if any(len(size) != 2 or any(type(n) != int or n <= 0 for n in size) for size in sizes.values()):
        raise ValueError('Image sizes must be positive integers')
    uses = {}
    for mesh_index, mesh in enumerate(doc.get('meshes', [])):
        for primitive_index, primitive in enumerate(mesh['primitives']):
            if 'material' in primitive:
                uses.setdefault(primitive['material'], []).append((mesh_index, primitive_index, primitive))
    animated_materials = set()
    for animation in doc.get('animations', []):
        for channel in animation.get('channels', []):
            pointer = channel.get('target', {}).get('extensions', {}).get('KHR_animation_pointer', {}).get('pointer', '')
            parts = pointer.split('/')
            if len(parts) > 2 and parts[1] == 'materials':
                animated_materials.add(int(parts[2]))
    bounds, refused, physical_images = {}, {}, set()
    def refuse(images, reason):
        for image in images:
            refused.setdefault(image, []).append(reason)
    for material_index, material in enumerate(doc.get('materials', [])):
        infos = list(texture_infos(material))
        coord_indices = set()
        for path, info in infos:
            images = image_sources(doc, info)
            if material.get('alphaMode', 'OPAQUE') != 'OPAQUE' and path[-1] in ('baseColorTexture', 'diffuseTexture'):
                physical_images.update(images)
            label = f'material {material_index}/' + '/'.join(path)
            if len(images) != 1:
                refuse(images, label + ': alternative image sources need coordinated transforms'); continue
            image = next(iter(images))
            if image not in sizes:
                refuse(images, label + ': image dimensions missing'); continue
            if material_index not in uses:
                refuse(images, label + ': unused material has no bounded geometry'); continue
            if material_index in animated_materials:
                refuse(images, label + ': animated material pointer'); continue
            try:
                coord, scale, offset = uv_transform(info)
                coord_indices.add(coord)
                for _, _, primitive in uses[material_index]:
                    if primitive.get('extensions', {}).get('KHR_draco_mesh_compression'):
                        raise ValueError('Decode Draco attributes before planning crops')
                    uv = array(doc, buffers, primitive['attributes'][f'TEXCOORD_{coord}'])
                    if 'indices' in primitive:
                        indices = array(doc, buffers, primitive['indices'])
                        if not np.equal(indices, np.floor(indices)).all():
                            raise ValueError('Nonintegral triangle indices')
                        uv = uv[indices.astype(np.int64)]
                    if not len(uv) or not np.isfinite(uv).all():
                        raise ValueError('Empty or nonfinite UV coordinates')
                    uv = uv * scale + offset
                    low, high = uv.min(0), uv.max(0)
                    if image in bounds:
                        low, high = np.minimum(low, bounds[image][0]), np.maximum(high, bounds[image][1])
                    bounds[image] = low, high
            except (KeyError, ValueError, IndexError, TypeError) as error:
                refuse(images, label + ': ' + str(error))
        if len(coord_indices) > 4:
            refuse({image for _, info in infos for image in image_sources(doc, info)},
                   f'material {material_index}: more than four independent UV sets')
    crops = {}
    for image, (low, high) in bounds.items():
        if image in refused:
            continue
        width, height = sizes[image]
        box = [0, 0, width, height]
        retained_axes = []
        for axis, size in enumerate((width, height)):
            # Sampling at/outside an original edge may depend on repeat, mirror,
            # or clamp. Keep that whole axis; changing the other axis is safe.
            if low[axis] <= padding / size or high[axis] >= 1 - padding / size:
                retained_axes.append(axis); continue
            box[axis] = max(0, multiple * math.floor((low[axis] * size - padding) / multiple))
            box[axis + 2] = min(size, multiple * math.ceil((high[axis] * size + padding) / multiple))
        if box != [0, 0, width, height]:
            saved_fraction = 1 - (box[2] - box[0]) * (box[3] - box[1]) / (width * height)
            # A tiny crop is not worth perturbing filtered cutout sampling through
            # a new floating-point UV transform. Opaque channels remain independent.
            if image in physical_images and saved_fraction < .02:
                refuse({image}, 'Physical-opacity crop saves less than 2% of image pixels')
                continue
            crops[image] = dict(source_size=[width, height], box=box,
                                size=[box[2] - box[0], box[3] - box[1]],
                                retained_wrap_axes=retained_axes)
    connected = active_images(doc)
    saving = lambda indices: sum(sizes[i][0] * sizes[i][1] - crops[i]['size'][0] * crops[i]['size'][1]
                                for i in crops if i in indices)
    return dict(crops=crops, refused=refused, active_images=sorted(connected),
                saved_pixels_all_declared=saving(set(sizes)), saved_pixels_active=saving(connected))


def apply_crops(doc, crops):
    """Compose independent image crops; never modify any accessor or primitive."""
    result = copy.deepcopy(doc)
    crops = {int(key): value for key, value in crops.items()}
    changed = False
    for material in result.get('materials', []):
        for _, info in texture_infos(material):
            sources = image_sources(result, info)
            selected = sources.intersection(crops)
            if not selected:
                continue
            if len(sources) != 1:
                raise ValueError('Cannot crop alternative texture sources independently')
            coord, scale, offset = uv_transform(info)
            crop = crops[next(iter(selected))]
            width, height = crop['source_size']; left, top, right, bottom = crop['box']
            if not (0 <= left < right <= width and 0 <= top < bottom <= height):
                raise ValueError('Invalid image crop')
            ratio = np.array([width / (right-left), height / (bottom-top)])
            displacement = np.array([left / (right-left), top / (bottom-top)])
            transform = info.setdefault('extensions', {}).setdefault(TRANSFORM, {})
            transform['scale'] = (scale * ratio).tolist()
            transform['offset'] = (offset * ratio - displacement).tolist()
            # Preserve any original texCoord override, rotation=0, extras and
            # material factors. The crop adds no UV channels or geometry.
            changed = True
    if changed:
        for key in ('extensionsUsed', 'extensionsRequired'):
            result[key] = sorted(set(result.get(key, [])) | {TRANSFORM})
    return result
