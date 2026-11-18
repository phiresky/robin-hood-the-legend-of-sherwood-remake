"""Prepare a private metadata-only correction for native sign shadow cutouts."""
import copy
import hashlib
import json
import struct
import sys
from pathlib import Path

source, output = map(Path, sys.argv[1:3])
output.mkdir(parents=True, exist_ok=False)
raw = (source / 'model.glb').read_bytes()
sha = lambda value: hashlib.sha256(value).hexdigest()
old_hash = sha(raw)
assert old_hash == '970f8a4c12c34d1a6845686cad31ab6975a3bbcdf390f5f0c65f6ef8a0122e57'
length, kind = struct.unpack_from('<II', raw, 12)
assert kind == 0x4e4f534a
original = json.loads(raw[20:20 + length])
doc = copy.deepcopy(original)
shadows = [node for node in doc['nodes'] if node.get('extras', {}).get('source_node') == 'mission-panneau-shadow']
assert len(shadows) == 32
indices = set()
for node in shadows:
    assert node['name'] == f"Native shadow receiver {node['extras']['native_frame']:02}"
    for primitive in doc['meshes'][node['mesh']]['primitives']:
        assert 'COLOR_0' not in primitive['attributes']
        indices.add(primitive['material'])
assert len(indices) == 32
shadow_meshes = {node['mesh'] for node in shadows}
for index, mesh in enumerate(doc['meshes']):
    if index not in shadow_meshes:
        assert all(p.get('material') not in indices for p in mesh['primitives'])
for index in sorted(indices):
    material = doc['materials'][index]
    assert material['name'].startswith('Native black ground stroke ')
    assert material['alphaMode'] == 'MASK' and material['alphaCutoff'] == 0.5
    assert material['doubleSided'] and 'KHR_materials_unlit' in material['extensions']
    assert 'baseColorTexture' in material['pbrMetallicRoughness']
    extras = material['extras']
    assert extras == {'foliage_physical_opacity': True, 'foliage_alpha_cutoff': 0.5, 'opacity_semantics': 'physical-coverage'}
    del extras['foliage_physical_opacity']
    del extras['foliage_alpha_cutoff']
encoded = json.dumps(doc, separators=(',', ':')).encode()
encoded += b' ' * (-len(encoded) % 4)
tail = raw[20 + length:]
repaired = struct.pack('<IIIII', 0x46546c67, 2, 20 + len(encoded) + len(tail), len(encoded), kind) + encoded + tail
(output / 'model.glb').write_bytes(repaired)
# Prove exact field scope independently of serialized JSON formatting.
restored = copy.deepcopy(doc)
for index in indices:
    restored['materials'][index]['extras'] = original['materials'][index]['extras']
assert restored == original
assert repaired[20 + len(encoded):] == tail
contract = json.loads((source / 'contracts/contract.json').read_text())
replacements = []
def repin(value, path=''):
    if isinstance(value, dict):
        for key, item in value.items():
            if key == 'model_sha256' and item == old_hash:
                value[key] = sha(repaired)
                replacements.append(path + '/' + key)
            else:
                repin(item, path + '/' + key)
    elif isinstance(value, list):
        for index, item in enumerate(value):
            repin(item, path + '/' + str(index))
repin(contract)
assert replacements
(output / 'contract-proposal.json').write_text(json.dumps(contract, indent=2) + '\n')
report = {'status': 'PRIVATE_METADATA_REPAIR_REQUIRES_ROOT_REVIEW_AND_BROWSER',
          'source_model_sha256': old_hash, 'candidate_model_sha256': sha(repaired),
          'changed_material_indices': sorted(indices),
          'removed_fields': ['extras.foliage_physical_opacity', 'extras.foliage_alpha_cutoff'],
          'reason': 'Native painted shadow alpha is physical coverage, without foliage vertex ownership semantics.',
          'all_other_json_fields_identical': restored == original,
          'all_binary_chunks_identical': True, 'binary_chunks_sha256': sha(tail),
          'contract_pin_paths': replacements,
          'unchanged': ['positions', 'normals', 'UVs', 'indices', 'images', 'animation', 'transforms', 'alphaMode MASK', 'alphaCutoff 0.5', 'doubleSided', 'KHR_materials_unlit', 'opacity_semantics physical-coverage'],
          'limitations': ['No browser/render run; requires full-scene runtime review.', 'Retain prior artifact and approval hashes; this is a new candidate, not a replacement approval.', 'Producer build_sign_shadow_proof.py still creates the obsolete foliage flag; future exports need the same explicit cutout material correction.']}
(output / 'repair-report.json').write_text(json.dumps(report, indent=2) + '\n')
print(json.dumps(report, indent=2))
