"""Publish hash-bound delivery mappings for models without palette entries.

Paths are relative to the library, including mission-states and 3d-assets.
Callers retain their publication lock; staged file overrides support preflight.
"""
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
import struct

REGISTRY = 'model-deliveries.json'


def parse_registry(value):
    if not isinstance(value, dict) or value.get('version') != 1 or not isinstance(value.get('models'), list):
        raise ValueError('Invalid model delivery registry')
    entries, seen = [], set()
    for entry in value['models']:
        if not isinstance(entry, dict):
            raise ValueError('Invalid model delivery')
        for key in ('model', 'lossy_model'):
            path = entry.get(key)
            if (not isinstance(path, str) or not path.endswith('.glb') or path.startswith('/')
                    or '\\' in path or ':' in path or '\0' in path
                    or any(part in ('', '.', '..') for part in path.split('/'))):
                raise ValueError(f'Unsafe model delivery {key}')
        for key in ('model_sha256', 'lossy_sha256'):
            if not isinstance(entry.get(key), str) or not re.fullmatch('[a-f0-9]{64}', entry[key]):
                raise ValueError(f'Invalid model delivery {key}')
        if entry['model'] == entry['lossy_model'] or entry['model'] in seen:
            raise ValueError('Duplicate or self-replacing model delivery')
        if 'preserves_material_indices' in entry and entry['preserves_material_indices'] is not True:
            raise ValueError('Invalid material-index capability')
        seen.add(entry['model'])
        entries.append({key: entry[key] for key in ('model', 'lossy_model', 'model_sha256', 'lossy_sha256', 'preserves_material_indices') if key in entry})
    return entries


def validate_registry(root, registry, *, files=None):
    root, files = Path(root), files or {}
    def resolve(name):
        path = files.get(name, root / name)
        if path is None:
            raise ValueError(f'Model delivery file removed: {name}')
        return Path(path)
    def sha(name):
        with resolve(name).open('rb') as stream:
            return hashlib.file_digest(stream, 'sha256').hexdigest()
    entries = parse_registry(registry)
    for entry in entries:
        if sha(entry['model']) != entry['model_sha256']:
            raise ValueError(f"Model delivery source changed: {entry['model']}")
        if sha(entry['lossy_model']) != entry['lossy_sha256']:
            raise ValueError(f"Model delivery output changed: {entry['lossy_model']}")
        if entry.get('preserves_material_indices'):
            validate_material_indices(resolve(entry['model']), resolve(entry['lossy_model']))
        receipt = json.loads(resolve(entry['lossy_model'] + '.receipt.json').read_text())
        if receipt.get('source') != entry['model_sha256'] or receipt.get('output') != entry['lossy_sha256']:
            raise ValueError(f"Model delivery receipt mismatch: {entry['lossy_model']}")
    return {'version': 1, 'models': sorted(entries, key=lambda entry: entry['model'])}


def merge_registry(root, entries, *, files=None):
    """Validate a merged proposal without writing. No stale entry is silently removed."""
    path = Path(root) / REGISTRY
    existing = parse_registry(json.loads(path.read_text())) if path.exists() else []
    additions = parse_registry({'version': 1, 'models': entries})
    merged = {entry['model']: entry for entry in existing}
    merged.update({entry['model']: entry for entry in additions})
    return validate_registry(root, {'version': 1, 'models': list(merged.values())}, files=files)


def write_registry(root, entries):
    """Merge after payload installation, validating receipts and bytes before replacing."""
    registry = merge_registry(root, entries)
    path = Path(root) / REGISTRY
    fd, temporary = tempfile.mkstemp(prefix='.model-deliveries-', suffix='.tmp', dir=root)
    try:
        with os.fdopen(fd, 'w') as stream:
            os.fchmod(stream.fileno(), path.stat().st_mode & 0o777 if path.exists() else 0o644)
            json.dump(registry, stream, separators=(',', ':'))
            stream.write('\n'); stream.flush(); os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)
    return registry


def validate_material_indices(source, output):
    """Fail closed on phase-index claims, allowing only per-image crop transforms.

    All material positions/semantics and primitive assignments must survive.
    Provenance extras and texture crop transforms do not change material identity.
    """
    def document(path):
        with Path(path).open('rb') as stream:
            header = stream.read(20)
            magic, version, length, size, kind = struct.unpack('<4sIIII', header)
            if magic != b'glTF' or version != 2 or kind != 0x4e4f534a:
                raise ValueError('Material-index capability requires binary glTF')
            return json.loads(stream.read(size))
    def semantic(value):
        if isinstance(value, list): return [semantic(item) for item in value]
        if not isinstance(value, dict): return value
        result = {key: semantic(item) for key,item in value.items()
                  if key not in ('extras', 'KHR_texture_transform')}
        if result.get('extensions') == {}: result.pop('extensions')
        return result
    before, after = document(source), document(output)
    if semantic(before.get('materials', [])) != semantic(after.get('materials', [])):
        raise ValueError('Material-index capability changed material semantics/order')
    for key in ('meshes', 'nodes', 'scenes', 'animations', 'skins', 'accessors'):
        if before.get(key) != after.get(key):
            raise ValueError(f'Material-index capability changed {key}')
