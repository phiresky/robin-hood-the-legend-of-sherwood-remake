"""Native canopy animation x native mask overlap (CPU). python3 -I anim_overlap.py <out.json>
Union of opaque pixels over all frames of each Arbre animation vs every layer-0 binary mask
(baseline/masks/NNNNNN.png at source-inventory boxes). Overlap is screen-space, not ownership."""
import json, sys, hashlib
from pathlib import Path
import numpy as np
from PIL import Image
C3 = Path('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/level-editor/work/active/croisement03')
inv = {m['index']: m for m in json.loads((C3 / 'source-inventory.json').read_text())['masks']}
cat = json.loads((C3 / 'catalog.json').read_text())
wood = {g['wood_mask']: g['id'] for g in cat['groups'] if g.get('wood_mask') is not None}
cand = {m: g['id'] for g in cat['groups'] for m in g.get('native_mask_candidates', [])}
def mask(i):
    b = inv[i]['box']; a = np.array(Image.open(C3 / f'baseline/masks/{i:06d}.png').convert('L')) > 0
    f = np.zeros((960, 1408), bool); f[b[1]:b[1] + b[3], b[0]:b[0] + b[2]] = a[:b[3], :b[2]]; return f
masks = {i: mask(i) for i in inv}
man = json.loads((C3 / 'animation-references/manifest.json').read_text())
out = {'method': __doc__, 'animations': []}
for a in man['animations']:
    name = a['profile'].split(' - ')[1]
    if not name.startswith('Arbre'): continue
    U = np.zeros((960, 1408), bool)
    for f in a['frames']:
        al = np.array(Image.open(str(f['image']).replace('croisement03-refinement', 'active/croisement03')).convert('RGBA'))[..., 3] > 0
        x, y, w, h = f['bbox']; hh, ww = min(h, 960 - y), min(w, 1408 - x); U[y:y + hh, x:x + ww] |= al[:hh, :ww]
    ov = sorted(((int((U & m).sum()), i) for i, m in masks.items() if (U & m).any()), reverse=True)
    out['animations'].append({'index': a['index'], 'profile': a['profile'], 'frames': len(a['frames']),
        'delays': sorted({f['delay'] for f in a['frames']}), 'union_pixels': int(U.sum()),
        'overlaps': [{'mask': i, 'pixels': n, 'mask_pixels': inv[i]['pixels'], 'mask_type': inv[i]['mask_type'],
                      'classification': inv[i]['classification'], 'wood_owner': wood.get(i), 'candidate_owner': cand.get(i)} for n, i in ov[:12]]})
Path(sys.argv[1]).write_text(json.dumps(out, indent=1) + '\n')
for a in out['animations']:
    print(a['profile'], a['frames'], a['union_pixels'], [(o['mask'], o['pixels'], o['wood_owner'] or o['candidate_owner']) for o in a['overlaps'][:9]])
