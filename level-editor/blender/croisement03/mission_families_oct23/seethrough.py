#!/usr/bin/env python3
"""See-through audit: transparent (alpha<128) connected components NOT touching the image border in each render
(= void visible through the scene). Usage: seethrough.py out.json render-dir..."""
import sys, json
from pathlib import Path
import numpy as np
from PIL import Image
from scipy import ndimage
rows = []
for d in sys.argv[2:]:
    for p in sorted(Path(d).glob('*.png')):
        a = np.array(Image.open(p).convert('RGBA'))[..., 3] < 128
        lab, n = ndimage.label(a); border = set(np.unique(np.r_[lab[0], lab[-1], lab[:, 0], lab[:, -1]]))
        rows.append(dict(render=str(p), see_through_px=int(sum((lab == k).sum() for k in range(1, n + 1) if k not in border))))
Path(sys.argv[1]).write_text(json.dumps(dict(status='SEE_THROUGH_AUDIT', method=__doc__, total=sum(r['see_through_px'] for r in rows), renders=len(rows), rows=rows), indent=1) + '\n')
print('renders', len(rows), 'total see-through px', sum(r['see_through_px'] for r in rows), 'max', max(r['see_through_px'] for r in rows))
