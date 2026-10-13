"""Check one real private final-phase export; no rendering or pixel acceptance implied."""
import argparse
import hashlib
import json
import math
import struct
from pathlib import Path

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('phase_directory', type=Path)
parser.add_argument('source_frames', type=Path)
parser.add_argument('family', choices=['piege01e', 'piege01i', 'piege03e', 'piege03i'])
parser.add_argument('report', type=Path)
parser.add_argument('--clip', default='Private native terminal cloth envelope')
args = parser.parse_args()
sha = lambda data: hashlib.sha256(data).hexdigest()
read = lambda path: json.loads(path.read_text())
receipt = read(args.phase_directory / 'receipt.json')
frames_path = args.phase_directory / 'material-frames.json'
frames = read(frames_path)
source = next(row for row in read(args.source_frames) if row['family'] == args.family)
source_frames = [frame for frame in source['frames'] if frame['state'] == 'final']
model = args.phase_directory / (args.family + '-final.glb')
raw = model.read_bytes()
assert sha(raw) == receipt['model_sha256'], 'Model pin mismatch'
assert struct.unpack_from('<III', raw) == (0x46546c67, 2, len(raw)), 'Invalid GLB header'
chunks = {}
offset = 12
while offset < len(raw):
    length, kind = struct.unpack_from('<II', raw, offset)
    assert length % 4 == 0 and offset + 8 + length <= len(raw)
    assert kind not in chunks
    chunks[kind] = raw[offset + 8:offset + 8 + length]
    offset += 8 + length
assert offset == len(raw)
doc = json.loads(chunks[0x4e4f534a])
binary = chunks[0x004e4942]
assert len(frames) == len(source_frames) == 14
assert sum(frame['duration_ticks'] for frame in frames) == 42
nodes = []
def visit(index):
    node = doc['nodes'][index]
    assert index not in nodes, 'Repeated/cyclic node in selected scene'
    nodes.append(index)
    for child in node.get('children', []):
        visit(child)
for node in doc['scenes'][doc.get('scene', 0)]['nodes']:
    visit(node)
clips = [clip for clip in doc.get('animations', []) if any(c['target']['node'] in nodes for c in clip['channels'])]
assert len(clips) == 1, 'Current production requires exactly one retained phase clip'
clip = clips[0]
assert clip['name'] == args.clip
channels = [channel for channel in clip['channels'] if channel['target']['node'] in nodes]
assert channels
for channel in channels:
    sampler = clip['samplers'][channel['sampler']]
    accessor = doc['accessors'][sampler['input']]
    view = doc['bufferViews'][accessor['bufferView']]
    assert accessor['componentType'] == 5126 and accessor['type'] == 'SCALAR'
    assert not accessor.get('sparse') and view['buffer'] == 0
    start = view.get('byteOffset', 0) + accessor.get('byteOffset', 0)
    ticks = []
    for index in range(accessor['count']):
        scaled = struct.unpack_from('<f', binary, start + index * view.get('byteStride', 4))[0] * 25
        nearest = round(scaled)
        tick = nearest if abs(scaled-nearest) <= max(1, abs(scaled)) * 2**-24 else scaled
        ticks.append(struct.unpack('<f', struct.pack('<f', tick))[0])
    assert ticks and ticks[0] == 0 and ticks[-1] >= 42
    assert all(math.isfinite(tick) and 0 <= tick <= 2**24-1 for tick in ticks)
    assert all(a < b for a, b in zip(ticks, ticks[1:]))

rows, baseline_targets, exceptions = [], None, set()
for index, (frame, native) in enumerate(zip(frames, source_frames)):
    assert native['frame'] == index and frame['duration_ticks'] == native['delay'] + 1
    targets = {(binding['node'], binding['slot']) for binding in frame['materials']}
    assert targets and len(targets) == len(frame['materials'])
    if baseline_targets is None:
        baseline_targets = targets
    assert targets == baseline_targets
    for binding in frame['materials']:
        for field in ['slot', 'material_index', 'texture_index', 'tex_coord']:
            assert type(binding[field]) is int and binding[field] >= 0
        matching = [doc['nodes'][i] for i in nodes if doc['nodes'][i].get('name') == binding['node'] and 'mesh' in doc['nodes'][i]]
        assert len(matching) == 1
        primitives = doc['meshes'][matching[0]['mesh']]['primitives']
        # Owner-confirmed net export shape, not a general glTF limitation.
        assert len(primitives) == 1 and binding['slot'] == 0
        primitive = primitives[0]
        assert 'TEXCOORD_' + str(binding['tex_coord']) in primitive['attributes']
        material = doc['materials'][binding['material_index']]
        original = doc['materials'][primitive['material']]
        assert material['name'] == binding['material_name']
        assert material.get('alphaMode', 'OPAQUE') == binding['alpha_mode'] == original.get('alphaMode', 'OPAQUE')
        info = material['pbrMetallicRoughness']['baseColorTexture']
        assert info['index'] == binding['texture_index']
        assert info.get('extensions', {}).get('KHR_texture_transform', {}).get('texCoord', info.get('texCoord', 0)) == binding['tex_coord']
        for key in ['source_ownership_fill', 'source_ownership_alpha', 'opacity_semantics', 'source_ownership_semantics', 'source_ownership_channel', 'foliage_physical_opacity', 'export_complementary_binary_ownership']:
            assert material.get('extras', {}).get(key) == original.get('extras', {}).get(key), key
        assert material.get('extensions', {}).get('KHR_materials_unlit') == original.get('extensions', {}).get('KHR_materials_unlit')
        extras = material.get('extras', {})
        if extras.get('foliage_physical_opacity'):
            assert 'COLOR_0' in primitive['attributes']
            assert extras.get('source_ownership_semantics') == 'separate-mask' and extras.get('source_ownership_channel') == 'vertex-color-r'
            assert material.get('alphaMode') == 'MASK' and material.get('alphaCutoff') == 0.5
        if extras.get('native_frame0_projection_required') or original.get('extras', {}).get('native_frame0_projection_required'):
            exceptions.add(binding['node'])
        texture = doc['textures'][binding['texture_index']]
        image = doc['images'][texture['source']]
        assert 'uri' not in image, 'Private fixture expects embedded PNG resources'
        view = doc['bufferViews'][image['bufferView']]
        assert view['buffer'] == 0
        start = view.get('byteOffset', 0)
        payload = binary[start:start + view['byteLength']]
        assert len(payload) == view['byteLength'] and payload[:8] == b'\x89PNG\r\n\x1a\n'
        rows.append({'frame': index, 'node': binding['node'], 'material_index': binding['material_index'], 'texture_index': binding['texture_index'], 'uv_channel': binding['tex_coord'], 'png_sha256': sha(payload), 'dimensions': list(struct.unpack_from('>II', payload, 16))})
report = {'status': 'PASS_METADATA_ONLY', 'family': args.family, 'model_sha256': sha(raw),
          'material_frames_sha256': sha(frames_path.read_bytes()), 'source_frames_sha256': sha(args.source_frames.read_bytes()),
          'frame_count': len(frames), 'duration_ticks': 42, 'clip': clip['name'], 'clip_channels': len(channels),
          'binding_count': len(rows), 'targets': sorted(node for node, _ in baseline_targets),
          'native_frame0_projection_required': sorted(exceptions), 'rows': rows,
          'limitations': ['No complete StateDeliveryContract validation or scene integration.', 'No native RGB alignment, inferred-pixel preservation, geometry, browser sampling or GPU disposal approval.', 'Frame-zero projection exceptions are reported, not accepted by this metadata check.']}
args.report.parent.mkdir(parents=True, exist_ok=True)
args.report.write_text(json.dumps(report, indent=2) + '\n')
print(json.dumps({key: value for key, value in report.items() if key != 'rows'}))
