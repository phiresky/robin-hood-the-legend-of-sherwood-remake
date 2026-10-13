"""Verify the receiver preservation canvas encloses every replaced surface pose."""
import json
from pathlib import Path
import numpy as np
from build_retained_receiver_leaf_proof import load, arr, sha
from qualify import matrix

root = Path(__file__).resolve().parents[4]
base = root / 'level-editor/work/active/croisement02/profile01-current-input-v1'
model = base / 'source-role-components-v1/tree00-source-components.glb'
doc, binary = load(model)
report_path = base / 'contact-candidate-v5/report.json'
selected = json.loads(report_path.read_text())['replaced_original_front_triangles']
primitive = doc['meshes'][0]['primitives'][0]
vertices = np.unique(arr(doc, binary, primitive['indices']).reshape(-1, 3)[selected])
position = arr(doc, binary, primitive['attributes']['POSITION']).copy()
angle = np.deg2rad(35)
canvas = np.array([[164, 108], [216, 146]])
rows = []
for frame in range(14):
    posed = position.copy()
    if frame:
        posed += arr(doc, binary, primitive['targets'][frame - 1]['POSITION'])
    world = (np.c_[posed, np.ones(len(posed))] @ matrix(doc['nodes'][0]).T)[:, :3]
    projected = np.c_[world[:, 0], world[:, 2] * np.sin(angle) - world[:, 1] * np.cos(angle)][vertices]
    bounds = np.array([projected.min(0), projected.max(0)])
    assert np.all(bounds[0] >= canvas[0]) and np.all(bounds[1] <= canvas[1]), (frame, bounds)
    rows.append({'frame': frame, 'projected_bounds': bounds.tolist()})
out = base / 'contact-candidate-v5/temporal-v1/receiver-canvas-bounds.json'
out.write_text(json.dumps({'status': 'PASS_ALL14_REPLACED_SURFACES_INSIDE_PRESERVATION_CANVAS',
    'source_sha256': sha(model), 'selection_report_sha256': sha(report_path),
    'canvas': canvas.tolist(), 'rows': rows,
    'limits': ['Only preservation-image extent; the acceptance domain remains all 3367 original source centers.']}, indent=2) + '\n')
print('PASS', len(rows), 'poses')
