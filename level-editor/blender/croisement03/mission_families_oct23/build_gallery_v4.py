#!/usr/bin/env python3
"""ONE grouped gallery for round 4: hidden-archer cover APPEARANCE (front native texels protected; back/flank options;
fill-input template). No approval implied; geometry is the approved v3 (receipt gallery-v3/user-approval-oct23-v1.json)."""
import json, hashlib, shutil, html, io
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw
W = Path(__file__).resolve().parents[1]; G = W / 'gallery-v4'
assert not G.exists(); (G / 'cards').mkdir(parents=True)
sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest(); pin = lambda p: dict(path=str(Path(p).resolve()), sha256=sha(p))
BG = (36, 52, 150, 255); T = 200
A_NAT = '/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/level-editor/work/active/croisement03/source-states/'
def tile(p):
    im = Image.open(p).convert('RGBA')
    if im.width < T: k = max(1, T // im.width); im = im.resize((im.width * k, im.height * k), Image.NEAREST)
    im.thumbnail((T, T)); bg = Image.new('RGBA', im.size, BG); bg.alpha_composite(im); return bg
sheets = []
for n in ('03', '04', '01'):
    b = json.loads((W / f'archers/archer{n}-v3/build.json').read_text())
    for st in ('initial', 'transition-2'):
        f = next(x for x in b['frames'] if x['state'] == st)
        rows = [('native frame', A_NAT + f['native_frame'], [])]
        cells = [('native', tile(A_NAT + f['native_frame']))]
        sh = Image.new('RGBA', (9 * (T + 6) + 6, 2 * (T + 24) + 30), BG); d = ImageDraw.Draw(sh)
        d.text((6, 6), f'C3 hidden archer{n} {st}: row A = back shows native texels (as built); row B = shaded undersides x0.72 (>= 3 px inside); v0 = game camera, top-left = native', fill=(255, 255, 255, 255))
        for r, v in enumerate(('A', 'B')):
            items = [('native', A_NAT + f['native_frame'])] + [(f'v{j}', W / f'renders/archer{n}-app{v}-{st}/textured-v{j}.png') for j in range(8)]
            for i, (lab, p) in enumerate(items):
                x, y = 6 + i * (T + 6), 30 + r * (T + 24); sh.paste(tile(p), (x, y + 14)); d.text((x, y), f'{v} {lab}', fill=(255, 255, 255, 255))
        out = W / f'sheets/archer{n}-appearance-{st}.png'; sh.save(out); sheets.append(out)
# fill-input template (option C): per cover, the protected native front texture and the editable back atlas
tmpl = []
for n in ('03', '04', '01'):
    b = json.loads((W / f'archers/archer{n}-v3/build.json').read_text()); f = b['frames'][0]
    nat = np.array(Image.open(A_NAT + f['native_frame']).convert('RGBA')); op = nat[..., 3] >= 128
    edit = np.zeros_like(nat); edit[op] = [255, 0, 255, 255]
    k = 3; H, Wd = nat.shape[:2]; sh = Image.new('RGBA', (3 * (Wd * k + 12) + 12, H * k + 40), BG); d = ImageDraw.Draw(sh)
    d.text((12, 6), f'archer{n} fill input (option C): native front texture PROTECTED | back atlas: magenta = editable texels | back view (A)', fill=(255, 255, 255, 255))
    for i, im in enumerate([Image.fromarray(nat), Image.fromarray(edit), Image.open(W / f'renders/archer{n}-appA-initial/textured-v4.png').convert('RGBA').resize((Wd * k, H * k))]):
        im = im.resize((Wd * k, H * k), Image.NEAREST) if im.size != (Wd * k, H * k) else im
        bg = Image.new('RGBA', im.size, BG); bg.alpha_composite(im); sh.paste(bg, (12 + i * (Wd * k + 12), 30))
    out = W / f'sheets/archer{n}-fill-input-template.png'; sh.save(out); tmpl.append(out)
build = [json.loads(l) for l in (W / 'analysis/archer-appearance-build.jsonl').read_text().splitlines()]
gc = (W / 'analysis/archer-appearance-game-camera.txt').read_text().strip().splitlines()
exact = all(l.split()[4] == l.split()[6] and l.split()[8] == '0' for l in gc)
models = lambda v: [dict(path=x['out'], sha256=x['sha256']) for x in build if x['variant'] == v]
cards = [
 dict(id='c3-archer-cover-front-appearance', scope_kind='appearance', title='Crossings03 hidden archers 03/04/01 - front surface = exact native texels (all 12 frames)',
      scope='Appearance of the front surface of the approved v3 covers: the keyed native frame, texture bytes unchanged from the approved geometry models, nearest sampling. Protected in every option below.',
      asks='Approve the front appearance.', notes=[f'Game camera exact for all 12 frames in both back options (numpy z-buffer): {exact}.', 'Geometry, UVs and the triangle set are identical to the approved v3 models (split into a front and a back primitive only).'],
      images=[str(s.relative_to(W)) for s in sheets if 'initial' in s.name], models=models('A'), evidence=[pin(W / 'analysis/archer-appearance-game-camera.txt'), pin(W / 'analysis/archer-appearance-build.jsonl')]),
 dict(id='c3-archer-cover-back-appearance-choice', scope_kind='appearance-choice', title='Crossings03 hidden archers - cushion back and hidden flanks: A / B / C',
      scope='Appearance of the inferred back of each leaf cushion (seen only from orbit/back views). A: the native front texels (approved v3 as built, no change). B: the same texels shaded x0.72 (leaf undersides) except within 3 px of the silhouette, where front and back meet with zero depth - darkening there would show through depth ties in the game camera (B without that margin changed 0.4-0.6% of native pixels; with it 0). C: a generated back texture from the fill-input template below (paid; the input itself needs approval first).',
      asks='Choose A, B or C (B recommended: reads as one cushion with shaded undersides; zero native pixels changed; no cost).',
      notes=['A and B are deterministic, no generation. Rows A/B side by side in each sheet; the top-left tile is the native frame.', 'Self-review: on the cushion slopes the back texels stretch along the depth direction, so oblique and edge-on views (v2/v3/v6/v7) show leaf streaks in both A and B. B only darkens; it does not remove the streaking. A generated back (C) is the only option here that would replace those texels.'],
      images=[str(s.relative_to(W)) for s in sheets], models=models('B'), evidence=[pin(W / 'analysis/archer-appearance-build.jsonl')]),
 dict(id='c3-archer-cover-fill-input-template', scope_kind='fill-input', title='Crossings03 hidden archers - fill-input template (only if C is chosen)',
      scope='Input for a generated back texture: per cover, the native front texture (protected, restored locally after generation and verified byte-identical) and the back atlas whose opaque texels are editable (magenta), with a back view of option A for context. Supplementary references would be added before submission.',
      asks='Approve as input only if you choose C.', notes=['No generation has been run.'], images=[str(t.relative_to(W)) for t in tmpl], evidence=[]),
]
for c in cards:
    out = []
    for i in c['images']:
        d = G / 'cards' / c['id'] / Path(i).name; d.parent.mkdir(parents=True, exist_ok=True); shutil.copyfile(W / i, d); out.append(dict(path=str(d.relative_to(G)), sha256=sha(d)))
    c['images'] = out
man = dict(status='AWAITING_USER_GROUPED_REVIEW', user_approval=False, no_approval_inferred=True, no_canonical_writes=True, no_paid_generation=True, lane=str(W), cards=cards, held=[],
           related=dict(loader_validation=pin(W / 'analysis/archer-loader-validation-A.json'), staged_contracts_variant_A=pin(W / 'archer-stage-A/contracts.json')))
(G / 'manifest.json').write_text(json.dumps(man, indent=1) + '\n')
e = html.escape
parts = ['<!doctype html><meta charset="utf-8"><title>C3 archer appearance</title><style>body{background:#1d2a6b;color:#eef;font:14px system-ui;margin:16px}.card{background:#101840;border:1px solid #4a5ab0;padding:12px;margin:12px 0}img{max-width:100%;image-rendering:pixelated;display:block;margin:6px 0}</style>',
         '<h1>Crossings03 hidden archer covers - appearance (round 4)</h1><p>Original game camera / native frame is the top-left tile of every sheet. Manifest: manifest.json. Nothing here is approved yet.</p>']
for c in cards:
    parts.append(f'<div class="card"><h2>{e(c["title"])}</h2><p><b>{e(c["scope_kind"])}</b>: {e(c["scope"])}</p><p><b>Ask:</b> {e(c["asks"])}</p><ul>' + ''.join(f'<li>{e(x)}</li>' for x in c['notes']) + '</ul>' + ''.join(f'<img src="{e(i["path"])}">' for i in c['images']) + '</div>')
(G / 'index.html').write_text('\n'.join(parts) + '\n'); print('manifest', sha(G / 'manifest.json'), len(cards), 'cards')
