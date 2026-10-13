"""Infer an axle-aligned approach while preserving measured source projection."""
import argparse
import hashlib
import json
import math
import struct
from pathlib import Path
import numpy as np
from scipy.spatial.transform import Rotation
from cart_motion_glb_survey import load, SIN, COS, LIB, OUT


def sha(data):
    return hashlib.sha256(data).hexdigest()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--ground-contact', action='store_true')
    args = parser.parse_args()
    clip_name = 'Private ground-plane rolling approach' if args.ground_contact else 'Private axle-aligned rolling approach'
    scope = json.loads((OUT / 'inputs/cart-scoped-inputs.json').read_text())['rows'][0]
    binding = scope['family']['physical']['initial'][0]
    raw = (LIB / binding['model']).read_bytes()
    assert sha(raw) == binding['model_sha256']
    size = struct.unpack_from('<I', raw, 12)[0]
    doc = json.loads(raw[20:20 + size])
    binary = bytearray(raw[28 + size:])
    frozen_binary = bytes(binary)
    preserved = {key: doc.get(key) for key in ('meshes', 'materials', 'images', 'textures', 'samplers')}
    schema_hash = sha(json.dumps(preserved, sort_keys=True).encode())
    assert len(doc['scenes']) == 1 and not doc.get('animations')
    origin_node = doc['scenes'][0]['nodes'][0]
    assert np.allclose(doc['nodes'][origin_node]['translation'], -np.array(binding['position']))
    geometry = {name: vertices for name, vertices, _ in load(binding)}
    centers = {}
    for axle in range(2):
        for side in (-1, 1):
            name = f'Wheel rim {axle} {side}'
            v = geometry[name]
            centers[(axle, side)] = (v.min(0) + v.max(0)) / 2
    axis = sum(centers[(axle, -1)] - centers[(axle, 1)] for axle in range(2))
    axis[1] = 0
    axis /= np.linalg.norm(axis)
    travel = np.cross(axis, [0, 1, 0])
    assert abs(travel[0]) > .1
    source_path = OUT / 'south-cart/approach-pose-proposal.json'
    source = json.loads(source_path.read_text())
    native_clocks = []
    for mission, owner_index in [('Emb05_FoB_MP', 31), ('Tac19_FoB_EC', 21)]:
        trace_path = OUT / 'inputs/native' / mission / 'trace.jsonl'
        trace = trace_path.read_bytes()
        first = {}
        reset_tick = None
        for line in trace.splitlines():
            event = json.loads(line)
            owner = next(o for o in event['owners'] if o['source_index'] == owner_index)['sprite']
            if owner['active'] and owner['row'] == 1 and owner['frame'] == 0 and owner['count'] == 65535:
                assert reset_tick is None, 'Multiple resets require separate clip instances'
                reset_tick = event['tick']
            if reset_tick is not None and owner['active'] and owner['row'] == 1:
                first.setdefault(owner['frame'], event['tick'])
        assert reset_tick is not None and first[0] == reset_tick
        assert all(i in first for i in range(61))
        native_clocks.append(dict(mission=mission, trace_sha256=sha(trace), start_tick=first[0],
                                  ticks=[first[i] - first[0] for i in range(61)]))
    assert native_clocks[0]['ticks'] == native_clocks[1]['ticks']
    keys = []
    for sample, tick in zip(source['samples'], native_clocks[0]['ticks']):
        sx, sy = sample['source_pixel_translation']
        if args.ground_contact:
            translation = np.array([sx, 0, sy / SIN])
            distance = float(translation @ travel)
        else:
            distance = sx / travel[0]
            translation = travel * distance
            translation[1] = (translation[2] * SIN - sy) / COS
        assert np.allclose([translation[0], translation[2] * SIN - translation[1] * COS], [sx, sy])
        keys.append(dict(native_frame=sample['tick'], local_tick=tick,
                         translation=translation.tolist(), signed_roll_distance=float(distance)))
        index = sample['tick']
        if index < 60 and native_clocks[0]['ticks'][index + 1] > tick + 1:
            keys.append(dict(keys[-1], local_tick=native_clocks[0]['ticks'][index + 1] - 1))

    def append(rows, kind):
        while len(binary) % 4:
            binary.append(0)
        values = np.asarray(rows, dtype='<f4')
        offset = len(binary)
        binary.extend(values.tobytes())
        view = len(doc['bufferViews'])
        doc['bufferViews'].append(dict(buffer=0, byteOffset=offset, byteLength=values.nbytes))
        accessor = dict(bufferView=view, componentType=5126, count=len(rows), type=kind)
        if kind == 'SCALAR':
            accessor.update(min=[float(values.min())], max=[float(values.max())])
        index = len(doc['accessors'])
        doc['accessors'].append(accessor)
        return index

    times = append([[key['local_tick'] / 25] for key in keys], 'SCALAR')
    samplers, channels = [], []

    def channel(node, prop, values, kind):
        output = append(values, kind)
        channels.append(dict(sampler=len(samplers), target=dict(node=node, path=prop)))
        samplers.append(dict(input=times, output=output, interpolation='LINEAR'))

    root = len(doc['nodes'])
    doc['nodes'].append(dict(name=clip_name, children=[origin_node]))
    doc['scenes'][0]['nodes'] = [root]
    channel(root, 'translation', [key['translation'] for key in keys], 'VEC3')
    wheel_records = []
    for (axle, side), center in centers.items():
        suffix = f'{axle} {side}'
        names = [f'Wheel rim {suffix}', f'Hub and spokes {suffix}']
        children = [next(i for i, n in enumerate(doc['nodes']) if n['name'] == name) for name in names]
        for child in children:
            assert not any(k in doc['nodes'][child] for k in ('matrix', 'translation', 'rotation', 'scale'))
            doc['nodes'][origin_node]['children'].remove(child)
        vertices = geometry[names[0]] - center
        radius = float(np.linalg.norm(vertices - np.outer(vertices @ axis, axis), axis=1).max())
        assert 17.9 < radius < 18.1
        rotations = [Rotation.from_rotvec(axis * key['signed_roll_distance'] / radius) for key in keys]
        assert np.allclose(rotations[0].as_quat(), [0, 0, 0, 1])
        inverse_pivot = len(doc['nodes'])
        doc['nodes'].append(dict(name=f'Wheel mesh offset {suffix}', children=children,
                                translation=(-center).tolist()))
        parent = len(doc['nodes'])
        doc['nodes'].append(dict(name=f'Inferred rolling wheel {suffix}', children=[inverse_pivot],
                                translation=center.tolist()))
        doc['nodes'][origin_node]['children'].append(parent)
        channel(parent, 'rotation', [r.as_quat().tolist() for r in rotations], 'VEC4')
        wheel_records.append(dict(nodes=names, center=center.tolist(), axis=axis.tolist(), radius=radius,
                                  final_rotation_degrees=keys[-1]['signed_roll_distance'] / radius * 180 / math.pi))
    assert bytes(binary[:len(frozen_binary)]) == frozen_binary
    assert sha(json.dumps({key: doc.get(key) for key in preserved}, sort_keys=True).encode()) == schema_hash
    doc['animations'] = [dict(name=clip_name, samplers=samplers, channels=channels)]
    doc['buffers'][0]['byteLength'] = len(binary)
    encoded = json.dumps(doc, separators=(',', ':')).encode()
    encoded += b' ' * (-len(encoded) % 4)
    binary += b'\0' * (-len(binary) % 4)
    result = (struct.pack('<4sII', b'glTF', 2, 28 + len(encoded) + len(binary)) +
              struct.pack('<I4s', len(encoded), b'JSON') + encoded +
              struct.pack('<I4s', len(binary), b'BIN\0') + binary)
    folder = OUT / 'south-cart' / ('rolling-approach-ground-v3' if args.ground_contact else 'rolling-approach-prototype-v2')
    folder.mkdir(exist_ok=True)
    (folder / 'candidate.glb').write_bytes(result)
    report = dict(status='PRIVATE inferred rolling approach; source wheel phase unqualified',
                  path_kind='ground-plane with disclosed axial slide' if args.ground_contact else 'axle-aligned inferred rise',
                  final_axial_displacement=float(np.array(keys[-1]['translation']) @ axis),
                  model_sha256=sha(result), source_model_sha256=binding['model_sha256'], position=binding['position'], clip=clip_name,
                  source_pose_sha256=sha(source_path.read_bytes()), native_clocks=native_clocks, keys=keys,
                  wheels=wheel_records, geometry_texture_payload_preserved=True,
                  maximum_inferred_vertical_rise=max(key['translation'][1] for key in keys),
                  limits=['Wheel phase is inferred, not observed. Ground-plane variant retains axial slide from frozen cart shape and measured source path.',
                          'Vertical displacement preserves measured source projection but requires terrain contact validation.',
                          'Roll angle uses horizontal travel; slope-correct contact and source wheel phase remain unresolved.',
                          'Initial pose exactly preserved; frames after60 and breakup are not represented.',
                          'Source phase RGB and production state binding not provided.'])
    (folder / 'manifest.json').write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps({k: report[k] for k in ('model_sha256', 'maximum_inferred_vertical_rise')}))


if __name__ == '__main__':
    main()
