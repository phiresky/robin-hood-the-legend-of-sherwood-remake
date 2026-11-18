"""Report sampled contact and source-fit evidence without claiming continuous safety."""
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
from scipy.spatial import ConvexHull

ROOT = Path(__file__).resolve().parents[3]
D = ROOT / 'level-editor/work/active/croisement02/log-trap-completion-oct13-v1'
parser = argparse.ArgumentParser()
parser.add_argument('--version', choices=('v7', 'v8', 'v9'), default='v7')
args = parser.parse_args()
OUT = D / f'source-motion-full-contact-{args.version}'
candidate = json.loads((OUT / 'motion.json').read_text())
seed = json.loads((D / 'source-motion-full-roll-v7/motion.json').read_text())
base = json.loads((D.parent / 'physical-trap-motion-oct13-v1/baseline/log-applied-geometry.json').read_text())
expected = list(range(0, 88, 3))
assert [row['tick'] for row in candidate['samples']] == expected
assert [row['tick'] for row in seed['samples']] == expected


def mask(poses):
    canvas = Image.new('1', (256, 237))
    draw = ImageDraw.Draw(canvas)
    for body, pose in zip(base['bodies'], poses, strict=True):
        rotation = np.asarray(pose['rotation'])
        assert np.allclose(rotation @ rotation.T, np.eye(3), atol=1e-5)
        assert abs(np.linalg.det(rotation) - 1) < 1e-5
        vertices = (np.asarray(body['vertices']) - body['center']) @ rotation.T + pose['center']
        xy = np.column_stack((vertices[:, 0], vertices[:, 2] * np.sin(np.deg2rad(35)) - vertices[:, 1] * np.cos(np.deg2rad(35)))) - [390, 441]
        draw.polygon([tuple(v) for v in xy[ConvexHull(xy).vertices]], fill=1)
    return np.asarray(canvas)


rows = []
for current, original in zip(candidate['samples'], seed['samples'], strict=True):
    tick = current['tick']
    for actual, prior in zip(current['poses'], original['poses'], strict=True):
        assert actual['rotation'] == prior['rotation'], 'Contact solve must not alter roll'
        if tick in (0, 87):
            assert actual['center'] == prior['center'], 'Endpoint drift'
    alpha = np.asarray(Image.open(D.parent / f'state-target-evidence/log-trap/full-motion/{tick:03}.png').convert('RGBA'))[:, :, 3] > 0
    before, after = mask(original['poses']), mask(current['poses'])
    history = current['history']
    rows.append({
        'tick': tick,
        'source_pixels': int(alpha.sum()),
        'missing_before': int((alpha & ~before).sum()),
        'missing_after': int((alpha & ~after).sum()),
        'missing_change': int((alpha & ~after).sum()) - int((alpha & ~before).sum()),
        'source_silhouette_changed_pixels': int((before != after).sum()),
        'contact_solver_final': history[-1] if history else None,
        'endpoint_preserved': tick in (0, 87),
    })
held = [row['tick'] for row in rows if row['contact_solver_final'] and (
    row['contact_solver_final']['min_pair'] < -1e-5 or
    row['contact_solver_final']['minimum_bank'] < -.001 or
    row['contact_solver_final']['height_limit_violation'] > 1e-5)]
report = {
    'status': 'HOLD_SAMPLED_CONTACT_FAILURE' if held else 'SAMPLED_CONTACTS_REPORTED_CONTINUOUS_AND_VISUAL_REVIEW_PENDING',
    'motion_sha256': hashlib.sha256((OUT / 'motion.json').read_bytes()).hexdigest(),
    'sample_count': len(rows),
    'held_ticks': held,
    'rows': rows,
    'limits': ['Solver histories are not an independent saved-model collision audit.',
               'Native camera source coverage is separate from unknown depth plausibility.',
               'Between-sample motion, neighboring assets, bark roll and runtime clocks remain unqualified.',
               'Preserved endpoint geometry approvals do not approve this motion.'],
}
(OUT / 'qualification.json').write_text(json.dumps(report, indent=2) + '\n')
print(json.dumps({'status': report['status'], 'held_ticks': held, 'worst_source_missing_fraction': max(r['missing_after'] / r['source_pixels'] for r in rows)}))
