#!/usr/bin/env python3
"""Per-site original-game-camera comparison: native (installed terrain art + this patch's native frame) vs the saved
candidate models (terrain receiver + endpoint at the site), for the initial and applied endpoints.
Tiles per site (x3 nearest, contrasting frame): [native initial | model initial | native applied | model applied | |diff| applied].
Metrics: frame-opaque pixels exact (tol 2) for each endpoint; pixels outside the frame unchanged vs the terrain art.
Usage: site_composites.py holes|mounds out-dir
"""
import io, json, sys, math, hashlib
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw
sys.path.insert(0, str(Path(__file__).resolve().parent))
import glbio, soft_render
W = Path(__file__).resolve().parents[1]
ACT = Path('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/level-editor/work/active/croisement03')
fam, out = sys.argv[1], Path(sys.argv[2]); out.mkdir(parents=True, exist_ok=False)
sites = json.loads((W / fam / 'sites.json').read_text())['sites']
scope = json.load(open(ACT / 'state-scope.json'))
inst = {x['id']: x for lst in scope['profile_families'].values() for x in lst}
import os
AP = Path(os.environ.get('C3_AP', W / 'holes/aperture-v2/croisement03-terrain-apertures.glb'))
ONLY = os.environ.get('C3_ONLY')
doc, b = glbio.load(AP)
terrain = np.array(Image.open(io.BytesIO(glbio.view_bytes(doc, b, doc['images'][0]['bufferView']))).convert('RGBA'))
BG = (36, 52, 150, 255)
def opaque(a):
    r, g, bb = a[..., 0].astype(int) >> 3, a[..., 1].astype(int) >> 2, a[..., 2].astype(int) >> 3
    return (a[..., 3] >= 128) & (((r << 11) | (g << 5) | bb) != 0x07C0)
rows = []
for s in sites:
    if ONLY and s['id'] not in ONLY.split(','): continue
    p0 = inst[s['patches'][0]]
    fi = p0['states']['initial']['frames'][0]; fa = p0['states']['transition']['frames'][-1]
    bx = [min(fi['bbox'][0], fa['bbox'][0]) - 6, min(fi['bbox'][1], fa['bbox'][1]) - 6]
    ex = [max(fi['bbox'][0] + fi['bbox'][2], fa['bbox'][0] + fa['bbox'][2]) + 6, max(fi['bbox'][1] + fi['bbox'][3], fa['bbox'][1] + fa['bbox'][3]) + 6]
    rect = [bx[0], bx[1], ex[0] - bx[0], ex[1] - bx[1]]
    def native(fr):
        img = np.zeros((rect[3], rect[2], 4), np.uint8)
        xs, ys = max(rect[0], 0), max(rect[1], 0); xe, ye = min(rect[0] + rect[2], 1408), min(rect[1] + rect[3], 960)
        img[ys - rect[1]:ye - rect[1], xs - rect[0]:xe - rect[0]] = terrain[ys:ye, xs:xe]
        a = np.array(Image.open(ACT / 'source-states' / fr['image']).convert('RGBA')); m = opaque(a)
        X, Y = fr['bbox'][0] - rect[0], fr['bbox'][1] - rect[1]; fm = np.zeros(img.shape[:2], bool)
        for yy, xx in zip(*np.nonzero(m)):
            ty, tx = Y + yy, X + xx
            if 0 <= ty < rect[3] and 0 <= tx < rect[2] and 0 <= rect[1] + ty < 960 and 0 <= rect[0] + tx < 1408:
                img[ty, tx] = a[yy, xx]; fm[ty, tx] = True
        return img, fm
    ep = s['endpoint_position']
    if fam == 'holes':
        mi = soft_render.render_many([dict(path=str(AP), scene=0), dict(path=str(W / 'holes/candidate-v1/initial.glb'), translate=ep)], rect)
        ma = soft_render.render_many([dict(path=str(AP), scene=1, hide=['ground / ' + s['id']]), dict(path=str(W / 'holes/candidate-v1/applied.glb'), translate=ep)], rect)
    else:
        mi = soft_render.render_many([dict(path=str(AP), scene=0), dict(path=str(W / 'mounds/candidate-v1/initial.glb'), translate=ep)], rect)
        ma = soft_render.render_many([dict(path=str(AP), scene=0), dict(path=str(W / 'mounds/candidate-v1/applied.glb'), translate=ep)], rect)
    ni, fmi = native(fi); na, fma = native(fa)
    def score(model, nat, fm):
        onmap = nat[..., 3] > 0
        d = np.abs(model[..., :3].astype(int) - nat[..., :3].astype(int)).max(-1)
        return dict(frame_px=int((fm & onmap).sum()), frame_exact=int((fm & onmap & (d <= 2) & (model[..., 3] > 0)).sum()),
                    outside_px=int((~fm & onmap).sum()), outside_exact=int((~fm & onmap & (d <= 2)).sum()),
                    outside_changed=int((~fm & onmap & (d > 2)).sum()))
    si, sa = score(mi, ni, fmi), score(ma, na, fma)
    k = 3; tiles = [ni, mi, na, ma]
    diff = np.zeros_like(na); dd = np.abs(ma[..., :3].astype(int) - na[..., :3].astype(int)).max(-1); diff[..., 0] = np.clip(dd * 4, 0, 255); diff[..., 3] = 255
    tiles.append(diff)
    Wt, Ht = rect[2] * k, rect[3] * k
    sheet = Image.new('RGBA', (len(tiles) * (Wt + 8) + 8, Ht + 30), BG)
    dr = ImageDraw.Draw(sheet)
    for i, (t, lab) in enumerate(zip(tiles, ['native initial', 'model initial', 'native applied', 'model applied', '|diff| applied x4'])):
        im = Image.fromarray(t, 'RGBA').resize((Wt, Ht), Image.NEAREST); sheet.paste(im, (8 + i * (Wt + 8), 22), im); dr.text((8 + i * (Wt + 8), 5), lab, fill=(255, 255, 255, 255))
    f = out / f"{s['id']}.png"; sheet.save(f)
    rows.append(dict(site=s['id'], status=s['status'], display_position=s['display_position'], rect=rect, initial=si, applied=sa, sheet=f.name, sha256=hashlib.sha256(f.read_bytes()).hexdigest()))
    print(s['id'], s['status'], si, sa, flush=True)
(out / 'composites.json').write_text(json.dumps(dict(status='PRIVATE_SITE_COMPOSITES', method=__doc__, family=fam, rows=rows), indent=1) + '\n')
