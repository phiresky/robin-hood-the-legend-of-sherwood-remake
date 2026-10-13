"""Prepare two bounded foliage-layer hypotheses from independent source envelopes."""
from pathlib import Path
import json
import numpy as np

ROOT = Path(__file__).resolve().parents[4]
BASE = ROOT / 'level-editor/work/active/croisement02/profile01-current-input-v1'
PLAN = BASE / 'contact-physical-plan-v1'
plan = json.loads((PLAN / 'source-and-depth-plan.json').read_text())
for group in plan['groups']:
    points = np.array(group['observations'][0]['source_centers'])
    center = points.mean(0)
    _, axes = np.linalg.eigh(np.cov(points.T))
    axis = axes[:, -1]
    axis *= 1 if axis[1] >= 0 else -1
    side = np.array([-axis[1], axis[0]])
    local = np.concatenate([
        np.array(obs['source_centers']) - (np.array(obs['centroid']) - center)
        for obs in group['observations']
    ]) - center
    projected = np.c_[local @ axis, local @ side]
    half = np.max(np.abs(projected), axis=0) + 1
    half *= max(1., np.sqrt(np.sum((projected / half) ** 2, axis=1)).max() * 1.05)
    for role in ['owner', 'receiver']:
        depth = group['original_surface_median_camera_depth']
        thickness = max(float(half[1]), 2.)
        shift = -thickness * (.35 if role == 'owner' else 1.6)
        factor = 1.08 if role == 'receiver' else 1.
        width, length = float(half[1]) * factor, float(half[0]) * factor
        start = [*(center - axis * length), depth + shift]
        end = [*(center + axis * length), depth + shift]
        name = f"{group['group']}-{role}"
        extent = np.array([width + length, width + length, thickness * 1.25])
        midpoint = np.array([*center, depth + shift])
        spec = dict(
            output=f'level-editor/work/active/croisement02/profile01-current-input-v1/contact-prototype-v1/{name}',
            grid_step=.35,
            grid_bounds=np.c_[midpoint - extent - 2, midpoint + extent + 2].tolist(),
            union_sharpness=3,
            controls=[dict(name=f'{name} curved foliage body', kind='ellipsoid',
                start=list(map(float, start)), end=list(map(float, end)),
                half_width=width, half_depth=thickness)],
            source_interpretation='Broad tiny foliage envelope from original temporal native fragment, with finite depth comparable to local width. Card depth is prior inference.',
            limits=[
                'Private initial hypothesis; source material and retained parent binding not yet built.',
                'Owner and receiver must preserve independent source/background attribution.',
                'Separate finite-depth foliage bodies require explicit geometry review.',
            ],
            source_evidence=dict(original_triangles=group['original_triangles'],
                source_centroid=center.tolist(), axis=axis.tolist(), half_extents=half.tolist(),
                camera_depth_center=depth + shift, camera_depth_radius=thickness),
        )
        (PLAN / f'{name}.json').write_text(json.dumps(spec, indent=2) + '\n')
