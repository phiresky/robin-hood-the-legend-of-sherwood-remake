#!/usr/bin/env python3
"""ONE grouped gallery for round 3 (archer cover geometry v3: leaf cushion volume; end-support decision). No approval implied."""
import json, hashlib, shutil, html
from pathlib import Path
W = Path(__file__).resolve().parents[1]; G = W / 'gallery-v3'
assert not G.exists(); (G / 'cards').mkdir(parents=True)
sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest(); pin = lambda p: dict(path=str(Path(p).resolve()), sha256=sha(p))
j = lambda p: json.loads((W / p).read_text())
gc = (W / 'analysis/archer-v3-game-camera.txt').read_text().strip().splitlines()
bm = (W / 'analysis/archer-v3-blender-metric.txt').read_text().strip().splitlines()
def contacts(n):
    r = j(f'analysis/clearance-archer{n}-v3.json'); out = []
    for x in r['rows']:
        for c in x['contacts']:
            if c.get('asset_vertices_under_endpoint_surface') or (c.get('vertical_gap') is not None and c['vertical_gap'] < 0 and c['vertices_inside']):
                out.append(f"{c['phase']} {c['asset'].replace('croisement03-', '')}: {c.get('asset_vertices_under_endpoint_surface')} asset vertices under the screen surface")
    return out
b = {n: j(f'archers/archer{n}-v3/build.json') for n in ('03', '04', '01')}
cards, held = [], []
for n, extra in (('03', []), ('01', ['Lies inside the south-path placeholder, which is hidden in archer01\'s missions (approved state, plan prepared).'])):
    cards.append(dict(id=f'c3-archer{n}-cover-geometry-v3', scope_kind='geometry', title=f'Crossings03 hidden archer{n} - leaf cushion volume on the approved ground line (4 native frames)',
        scope=f'Geometry only of the initial, two transition and applied (dropped garland) models of archer{n}: every native pixel on the approved vertical plane, backed by a closed rounded leaf cushion up to {b[n]["params"]["T_MAX"]:.0f} units deep that tapers to the silhouette and around inner gaps (no extruded side walls, no stair steps). Back texels are inferred (front texels).',
        asks='Approve this geometry. End supports are a separate decision card.',
        notes=[f'Game camera exact for all 4 frames (numpy and Blender saved model): ' + '; '.join(l.split(' native ')[0].split(' ', 1)[1] + ' ' + l.split('exact ')[1].split(' ')[0] for l in gc if l.startswith(f'archer{n} ')),
               'Cushion displaced straight along the game-camera ray: invisible in the game camera, thickness in every other view.',
               'Installed-neighbour contacts: ' + ('; '.join(contacts(n)) or 'none')] + extra,
        images=[f'sheets/archer{n}-v3-frames.png', f'sheets/archer{n}-v3-initial.png', f'sheets/archer{n}-v3-transition-2.png', f'sheets/archer{n}-v3-context.png'],
        models=[pin(f['model']) for f in b[n]['frames']], evidence=[pin(W / f'archers/archer{n}-v3/build.json'), pin(W / f'analysis/clearance-archer{n}-v3.json'), pin(W / 'analysis/archer-v3-game-camera.txt')]))
cards.append(dict(id='c3-archer04-cover-geometry-v3', scope_kind='geometry', title='Crossings03 hidden archer04 - leaf cushion, ground line moved in front of fern-76',
    scope=f'Geometry of archer04 (4 frames): as archer03/01 but the screen plane over columns x <= 1054 is moved 22 px toward the camera (ramping back to the fitted line over 24 px) so it stands in front of the installed fern-76, and the cushion is {b["04"]["params"]["T_MAX"]:.0f} units deep to keep clear of the tree-12/tree-14 bases. The left part of the screen hangs above the fern (bottom edge 25-60 units up, as in the native art).',
    asks='Approve this geometry and the fern fix.',
    notes=['Game camera exact for all 4 frames: ' + '; '.join(l.split(' native ')[0].split(' ', 1)[1] + ' ' + l.split('exact ')[1].split(' ')[0] for l in gc if l.startswith('archer04 ')),
           'Round-2 fit: 1693 screen vertices inside fern-76, 499 fern vertices under the screen. Now: ' + ('; '.join(contacts('04')) or 'no contacts') + '.'],
    images=['sheets/archer04-v3-frames.png', 'sheets/archer04-v3-initial.png', 'sheets/archer04-v3-transition-2.png', 'sheets/archer04-v3-context.png'],
    models=[pin(f['model']) for f in b['04']['frames']], evidence=[pin(W / 'archers/archer04-v3/build.json'), pin(W / 'analysis/clearance-archer04-v3.json')]))
cards.append(dict(id='c3-archer-end-supports-decision', scope_kind='decision', title='Crossings03 hidden archers - end supports cannot stay hidden in the game camera',
    scope='Decision only. A vertical stake at either end, recessed behind the screen, is visible in the original game camera wherever the end column has gaps in some frame (the end columns are continuous from the ground for at most 1-25 units in at least one frame of every cover, and the LEFT ends of all three screens hang 35-60 px above the ground line). Options: A - no stakes (the cushion ends are the supports; the left ends hang as in the native art); B - stakes at the right ends, accepting the changed game-camera pixels where they show through gaps; C - anchor the left ends to neighbouring wood (archer04: tree-12) in a later round.',
    asks='Choose A, B or C (A recommended: keeps every native pixel exact).', notes=[], images=[], evidence=[pin(W / 'archers/archer03-v3/build.json')]))
for c in cards:
    out = []
    for i in c.get('images', []):
        d = G / 'cards' / c['id'] / Path(i).name; d.parent.mkdir(parents=True, exist_ok=True); shutil.copyfile(W / i, d); out.append(dict(path=str(d.relative_to(G)), sha256=sha(d)))
    c['images'] = out
man = dict(status='AWAITING_USER_GROUPED_REVIEW', user_approval=False, no_approval_inferred=True, no_canonical_writes=True, no_paid_generation=True, lane=str(W), cards=cards, held=held, blender_saved_model_metric=bm)
(G / 'manifest.json').write_text(json.dumps(man, indent=1) + '\n')
e = html.escape
parts = ['<!doctype html><meta charset="utf-8"><title>C3 archer covers v3</title><style>body{background:#1d2a6b;color:#eef;font:14px system-ui;margin:16px}.card{background:#101840;border:1px solid #4a5ab0;padding:12px;margin:12px 0}img{max-width:100%;image-rendering:pixelated;display:block;margin:6px 0}</style>',
         '<h1>Crossings03 hidden archer covers - round 3</h1><p>Original game camera is the top-left tile of every sheet. Manifest: manifest.json. Nothing here is approved yet.</p>']
for c in cards:
    parts.append(f'<div class="card"><h2>{e(c["title"])}</h2><p><b>{e(c["scope_kind"])}</b>: {e(c["scope"])}</p><p><b>Ask:</b> {e(c["asks"])}</p><ul>' + ''.join(f'<li>{e(x)}</li>' for x in c['notes']) + '</ul>' + ''.join(f'<img src="{e(i["path"])}">' for i in c['images']) + '</div>')
(G / 'index.html').write_text('\n'.join(parts) + '\n'); print('manifest', sha(G / 'manifest.json'), len(cards), 'cards')
