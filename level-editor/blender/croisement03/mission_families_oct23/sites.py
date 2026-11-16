#!/usr/bin/env python3
"""Group C3 hole / hiding-mound patch instances by native display position; attach dependency audit rows."""
import json, math
from pathlib import Path
W = Path(__file__).resolve().parents[1]
S = math.sin(math.radians(35))
scope = json.load(open('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/level-editor/work/active/croisement03/state-scope.json'))
dep = {r['id']: r for r in json.load(open(W / 'analysis/site-dependencies.json'))['instances']}
HOLD_MOUND = {  # reasons from analysis/site-dependencies.json ground-polygon overlaps (native gameplay footprints)
    (507, 235): 'footprint overlaps the held bank (northwest-high-rock-outcrop 53 px) and northwest-path-boulders 854 px',
    (718, 70): 'footprint overlaps tree-10/tree-11 trunk footprints (233 px); trees not yet approved/integrated',
    (364, 675): 'footprint overlaps southwest-firewood-stack ground polygon (84 px); needs contact fit',
    (-76, 397): 'footprint overlaps west-cliff-outcrop (35 px) and runs 7 px off-map; needs contact fit + inferred off-map continuation review',
}
for fam, key, prefix in [('Croisement01 - hole', 'holes', 'hole'), ('Croisement01 - hiding Pc', 'mounds', 'mound')]:
    groups = {}
    for inst in scope['profile_families'][fam]:
        p = (inst['sprite']['position_x'], inst['sprite']['position_y'])
        groups.setdefault(p, []).append(inst)
    sites = []
    for i, (p, lst) in enumerate(sorted(groups.items())):
        rows = [dep[x['id']] for x in lst]
        hold = HOLD_MOUND.get(p) if key == 'mounds' else None
        small = {k: v for r in rows for k, v in r['ground_overlap_by_owner'].items()}
        sites.append(dict(id=f'{prefix}-{i:02d}', display_position=list(p), elevations=sorted({x['sprite']['elevation'] for x in lst}),
                          patches=sorted(x['id'] for x in lst), missions=sorted({x['mission'] for x in lst}),
                          endpoint_position=[p[0], 0, p[1] / S], ground_overlap_by_owner=small,
                          bank_ground_pixels=max(r['bank_ground_pixels'] for r in rows), native_mask_overlap=rows[0]['native_mask_overlap'],
                          status='HELD' if hold else 'CANDIDATE', hold_reason=hold))
    (W / key).mkdir(exist_ok=True)
    (W / key / 'sites.json').write_text(json.dumps(dict(family=fam, instances=sum(len(s['patches']) for s in sites), sites=sites), indent=1) + '\n')
    print(key, len(sites), sum(len(s['patches']) for s in sites), 'held', [s['id'] for s in sites if s['status'] == 'HELD'])
