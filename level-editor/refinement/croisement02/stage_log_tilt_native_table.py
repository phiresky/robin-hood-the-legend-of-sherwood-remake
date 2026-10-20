"""Build a private native-stage pose candidate; this does not grant approval."""
from pathlib import Path
import hashlib
import json
import re
import struct
import sys
import numpy as np

D = Path(__file__).resolve().parents[3]/'level-editor/work/active/croisement02/log-trap-completion-oct13-v1'
T = D/'root-endpoint-input-oct20-v1'
source = Path(sys.argv[1]).resolve()
output = Path(sys.argv[2]).resolve()
assert output.is_relative_to(D), "Candidate output must remain in this lane"
motion = json.loads(source.read_text())
samples = {row['tick']: row for row in motion['samples']}
assert sorted(samples) == list(range(0, 88, 3))
terminal = json.loads((T/'terminal-rigid-contact-v8/export.json').read_text())['poses']
raw = (T/'terminal-rigid-contact-v8/terminal-candidate.glb').read_bytes()
doc = json.loads(raw[20:20 + struct.unpack_from('<I', raw, 12)[0]])
names = [node['name'].replace(' ', '_') for node in doc['nodes'][:10]]
assert all(re.fullmatch(r'\w+', name) for name in names)
stages = json.loads((T/'source-stage-map.json').read_text())['stages']
table = []
max_error = 0.0
for stage in stages:
    frames = []
    for frame in stage['frames']:
        if frame['pose_scope'] is None:
            frames.append(None)
            continue
        tick, = frame['pose_scope']
        rows = []
        for i, (pose, saved) in enumerate(zip(samples[tick]['poses'], terminal)):
            rotation = np.array(pose['rotation']) @ np.array(saved['rotation']).T
            translation = np.array(pose['center']) - rotation @ saved['center']
            matrix = np.eye(4)
            matrix[:3,:3] = rotation
            matrix[:3,3] = translation
            if tick == 87:
                assert np.max(np.abs(matrix - np.eye(4))) < 1e-8
                matrix = np.eye(4)
            error = np.max(np.abs(matrix[:3,:3] @ saved['center'] + matrix[:3,3] - pose['center']))
            max_error = max(max_error, float(error))
            assert np.max(np.abs(matrix[:3,:3].T @ matrix[:3,:3] - np.eye(3))) < 1e-8
            rows.append({'node': names[i], 'matrix': matrix.T.ravel().tolist()})
        frames.append(rows)
    table.append({'element_id':stage['element_id'], 'node_frames':frames})
output.mkdir(parents=True, exist_ok=True)
candidate = {'kind':'native-element-stage-poses', 'source_motion_sha256':hashlib.sha256(source.read_bytes()).hexdigest(), 'stages':table}
(output/'motion-candidate.json').write_text(json.dumps(candidate, indent=2)+'\n')
(output/'status.json').write_text(json.dumps({'status':'PRIVATE_UNAPPROVED_REQUIRES_SAVED_MODEL_AND_RUNTIME_REVIEW','terminal_model_sha256':hashlib.sha256(raw).hexdigest(),'maximum_center_reconstruction_error':max_error,'native_frame_counts':[len(s['node_frames']) for s in table],'limits':['This table is not a published contract or approval.','Contact results, source fit, saved-model rendering and observed independent native clocks require qualification.']},indent=2)+'\n')
