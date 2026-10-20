"""Bound remaining bank domains against every frozen native animation frame.

This is an occluder coverage audit, never a material ownership assignment.
"""
import argparse, hashlib, json
from pathlib import Path
import numpy as np
from PIL import Image
p = argparse.ArgumentParser()
p.add_argument('workspace', type=Path)
p.add_argument('output', type=Path)
a = p.parse_args()
assert not a.output.exists()
b = a.workspace
inputs = b / 'tree01-native-preview-inputs-v1'
lib = inputs / 'library'
entry = json.loads((inputs / 'entry.json').read_text())
contract_path = lib / entry['contract']['path']
sha = lambda path: hashlib.sha256(path.read_bytes()).hexdigest()
assert sha(contract_path) == entry['contract']['sha256']
contract = json.loads(contract_path.read_text())['native']
w, h = contract['background']['width'], contract['background']['height']
coverage = np.zeros((h, w), bool)
rows = []
for element in contract['elements']:
    if element['source']['kind'] != 'map-animation':
        continue
    assert element['active'] and element['loop'], element['id']
    union = np.zeros((h, w), bool)
    for frame in element['frames']:
        path = lib / frame['path']
        assert sha(path) == frame['sha256'], path
        pixels = np.asarray(Image.open(path).convert('RGBA'))
        assert pixels.shape[:2] == (frame['height'], frame['width'])
        x = element['display_position'][0] + frame['offset'][0] - contract['origin'][0]
        y = element['display_position'][1] + frame['offset'][1] - contract['origin'][1]
        x0, y0, x1, y1 = max(0, x), max(0, y), min(w, x + frame['width']), min(h, y + frame['height'])
        if x1 > x0 and y1 > y0:
            union[y0:y1, x0:x1] |= pixels[y0-y:y1-y, x0-x:x1-x, 3] != 0
    rows.append({'id': element['id'], 'frames': len(element['frames']), 'union_pixels': int(union.sum())})
    coverage |= union
previous = b / 'bank-remaining-domain-reconciliation-v1'
owner = np.asarray(Image.open(previous / 'saved-receiver-owner.png'))
summary = {}
a.output.mkdir()
for name in ['unresolved', 'manual-ambiguous']:
    old = np.asarray(Image.open(previous / (name + '-unassigned-visible-all-phases.png'))) != 0
    never = old & ~coverage
    summary[name] = {'previous_fourteen_tick_candidates': int(old.sum()),
                     'now_excluded_by_additional_native_frames': int((old & coverage).sum()),
                     'all_frame_never_covered': int(never.sum()),
                     'all_frame_never_covered_bank_receiver': int((never & (owner == 1)).sum())}
    Image.fromarray((never * 255).astype(np.uint8)).save(a.output / (name + '-never-covered-any-frame.png'))
Image.fromarray((coverage * 255).astype(np.uint8)).save(a.output / 'all-native-frame-coverage.png')
report = {'status': 'EXHAUSTIVE_NATIVE_FRAME_COVERAGE_NOT_MATERIAL_OWNERSHIP',
          'contract_sha256': sha(contract_path), 'frames': sum(r['frames'] for r in rows),
          'elements': rows, 'domains': summary,
          'limits': ['Union of every active map-animation frame; no simultaneous phase assumption.',
                     'No overlap is evidence of static visibility, not evidence of stone ownership.',
                     'Painted static branches and vegetation still need separate receiver classification.',
                     'No source pixels, geometry, texture, or canonical asset changed.']}
(a.output / 'receipt.json').write_text(json.dumps(report, indent=2) + '\n')
print(json.dumps(report, indent=2))
