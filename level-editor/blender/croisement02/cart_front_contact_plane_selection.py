"""Choose continuous source-equivalent wheel normals subject to observed clearance feasibility."""
import json
import math
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parents[3]
BASE = ROOT / 'level-editor/work/active/croisement02/cart-motion-completion-oct13-v1/north-cart'
records = json.loads((BASE / 'rigid-front-breakup-candidate-v4/report.json').read_text())['records']
states, indices = [], []
for row in records:
    if row['tick'] == 60 or row['tick'] >= 84:
        options, labels = [np.array(row['chosen_normal_gltf'])], [0]
    else:
        labels = [2, 3] if row['tick'] in [80, 81] else list(range(4))
        options = [np.array(row['normal_options_gltf'][i // 2]) * (1 if i % 2 == 0 else -1) for i in labels]
    states.append(options)
    indices.append(labels)
cost, parents = np.zeros(1), []
for i in range(1, len(states)):
    candidate_costs = np.array([[math.acos(np.clip(a @ b, -1, 1)) ** 2 for a in states[i-1]] for b in states[i]]) + cost
    parents.append(candidate_costs.argmin(1))
    cost = candidate_costs.min(1)
index, path = int(cost.argmin()), [int(cost.argmin())]
for parent in reversed(parents):
    index = int(parent[index])
    path.append(index)
path.reverse()
rows = [{'tick': row['tick'], 'candidate_index': indices[i][index], 'normal_gltf': states[i][index].tolist()} for i, (row, index) in enumerate(zip(records, path))]
output = BASE / 'front-global-contact-plane-path-v1'
output.mkdir(exist_ok=True)
result = {'records': rows, 'cost': float(cost.min()), 'limits': ['Force source-equivalent branch1 at80/81 because branch0 needs6nativepx clearance; grounded geometry not yet baked/audited.']}
encoded = json.dumps(result, indent=2) + '\n'
path = output / 'normals.json'
if path.exists():
    assert path.read_text() == encoded, 'Refusing to change existing frozen selection'
else:
    path.write_text(encoded)
print(f'{len(rows)} plane selections verified')
