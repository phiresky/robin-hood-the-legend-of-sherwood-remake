#!/usr/bin/env python3
"""USER-APPROVED (user-approval-oct23-v2.json, decision tac17-off-map-frame = CROP_TO_MAP): crop every C3 mission-patch
frame that extends outside the 1408 x 960 map to the map rectangle. Pixels inside the map are byte-identical; only
off-map columns/rows are removed. Writes crops/<same relative path> and crops.json (source -> cropped, new bbox)."""
import json, hashlib
from pathlib import Path
from PIL import Image
import numpy as np
ACT = Path('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/level-editor/work/active/croisement03')
OUT = Path(__file__).resolve().parents[1] / 'mounds-publication-v1/crops'
L = json.load(open(ACT / 'source-states/layers.json')); rows = {}
for r in L['mission_patches']:
    for ph, st in r['states'].items():
        for f in st['frames']:
            x, y, w, h = f['bbox']
            if x >= 0 and y >= 0 and x + w <= 1408 and y + h <= 960: continue
            a = np.array(Image.open(ACT / 'source-states' / f['image']).convert('RGBA'))
            x0, y0 = max(0, -x), max(0, -y); x1, y1 = min(w, 1408 - x), min(h, 960 - y)
            c = a[y0:y1, x0:x1]; dst = OUT / f['image']; dst.parent.mkdir(parents=True, exist_ok=True); Image.fromarray(c, 'RGBA').save(dst)
            removed = int((a[..., 3] > 0).sum() - (c[..., 3] > 0).sum())
            rows[f['image']] = dict(patch=r['id'], phase=ph, source_sha256=hashlib.sha256((ACT / 'source-states' / f['image']).read_bytes()).hexdigest(),
                                    cropped=str(dst), cropped_sha256=hashlib.sha256(dst.read_bytes()).hexdigest(), bbox=[x, y, w, h], new_bbox=[x + x0, y + y0, x1 - x0, y1 - y0],
                                    removed_nonzero_alpha_px=removed, inside_pixels_identical=bool((a[y0:y1, x0:x1] == c).all()))
(OUT / 'crops.json').write_text(json.dumps(dict(status='USER_APPROVED_CROP_TO_MAP', approval='mission-families-oct23-v1/gallery/user-approval-oct23-v2.json', frames=rows), indent=1) + '\n')
print({k: (v['patch'], v['bbox'], v['new_bbox'], v['removed_nonzero_alpha_px']) for k, v in rows.items()})
