#!/usr/bin/env python3
"""ONE grouped gallery for round 2 (hole aperture fix, archer covers 03/04/01, archer01 placeholder state). No approval implied."""
import json, hashlib, shutil, html
from pathlib import Path
W = Path(__file__).resolve().parents[1]; G = W / 'gallery'
assert not G.exists(); (G / 'cards').mkdir(parents=True)
sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest(); pin = lambda p: dict(path=str(Path(p).resolve()), sha256=sha(p))
j = lambda p: json.loads((W / p).read_text())
st3, st4 = j('analysis/seethrough-v3.json'), j('analysis/seethrough-v4.json'); wt = j('analysis/watertight-v4.json'); ap = j('holes/aperture-v4/apertures-report.json')
comp = j('renders/holes-sites-v4/composites.json')['rows']
exact = all(r['initial']['frame_px'] == r['initial']['frame_exact'] and r['applied']['frame_px'] == r['applied']['frame_exact'] and r['initial']['outside_changed'] == 0 and r['applied']['outside_changed'] == 0 for r in comp)
b = {n: j(f'archers/archer{n}-v2/build.json') for n in ('03', '04', '01')}
cards = [
 dict(id='c3-holes-aperture-geometry-v4', scope_kind='geometry', title='Crossings03 holes - terrain cut v4 (watertight, coverage-limited) at all 8 sites',
      scope='Geometry only of the C3 terrain receiver used while a hole is revealed: the cap removed at each site, the crack-free tessellation of the rest of the terrain, and the sealed well under each cap. Endpoint models are the already-approved hole models (unchanged).',
      asks='Approve this terrain cut.',
      notes=[f'Game camera: all 8 sites exact for both endpoints (frame pixels exact, 0 pixels changed outside the frame): {exact}.',
             f'Oblique views: 0 see-through pixels in {st4["renders"]} Blender saved-model renders (8 sites x 8 views x textured/solid). Round-1 v2 cut: 567 px over 16 views at hole-00; an intermediate v3 still had 2 single-pixel T-junction cracks, fixed by tessellating on the exact 1/8-px lattice with every boundary vertex shared ({wt["status"]}: {wt["non_manifold_edges"]} non-manifold edges in {wt["triangles"]} triangles).',
             'Cutting along the pit model\'s own ground-level outline is not possible as such: its y = 0 section is open (0 closed loops in the native layer, 123 open chains in the body; analysis/pit-section.json). The cut therefore keeps the game-camera-exact coverage boundary and the sealed well closes everything an oblique ray can reach.',
             f'Cap area per site {list(ap["cap_projected_area_px"].values())[0]:.1f} px (ellipse 640.4 px minus {ap["ellipse_cells_without_model_surface"] / 64:.1f} px without pit surface).'],
      images=['sheets/hole-00-aperture-v4-context.png', 'sheets/hole-03-aperture-v4-context.png', 'sheets/hole-00-aperture-v4-closeups.png'],
      models=[pin(W / 'holes/aperture-v4/croisement03-terrain-apertures.glb')],
      evidence=[pin(W / 'holes/aperture-v4/apertures-report.json'), pin(W / 'analysis/watertight-v4.json'), pin(W / 'analysis/seethrough-v4.json'), pin(W / 'analysis/watertight-v3-rejected.json'),
                pin(W / 'analysis/pit-section.json'), pin(W / 'renders/holes-sites-v4/composites.json')]),
 dict(id='c3-holes-sealed-well-appearance', scope_kind='appearance', title='Crossings03 holes - sealed well colour (inferred, flat)',
      scope='Appearance only of the sealed well under each cap: one unlit flat colour, sRGB (24, 20, 0) = median of the darkest 30% of the native applied-frame pit pixels inside the cap. Never visible in the game camera; seen only at oblique angles exactly where round 1 showed void (up to 67 px per 512-px view).',
      asks='Approve this colour.', notes=['No texture, no generation.'], images=['sheets/hole-00-aperture-v4-closeups.png'], evidence=[pin(W / 'holes/aperture-v4/apertures-report.json')]),
 dict(id='c3-archer03-screen-placement-hypothesis', scope_kind='geometry-input', title='Crossings03 hidden archer03 - leaf screen stands vertically on its fitted ground line',
      scope=f'Placement/orientation hypothesis only (not the final model): the cover is a vertical leaf screen on the ground line fitted to the lower envelope of the initial frame (screen slope {b["03"]["ground_line"]["slope"]:.3f}, {b["03"]["ground_line"]["support_columns"]}/{b["03"]["ground_line"]["columns"]} support columns); every frame stays in that plane and drops into the native garland; pixels below the line lie on the ground in front.',
      asks='Approve the hypothesis; round 3 then builds a volumetric leaf mass with end supports on it.',
      notes=['All 4 native frames reproduce exactly in the game camera (numpy and Blender): 6686 / 5566 / 4577 / 3851 px.', 'No contact with any installed object (clearance-archer03.json).',
             'The current v2 model is HELD (see Held): it is a pixel-extruded slab, not a reviewable leaf volume.'],
      images=['sheets/archer03-frames.png'], evidence=[pin(W / 'archers/archer03-v2/build.json'), pin(W / 'analysis/clearance-archer03.json'), pin(W / 'analysis/archer-game-camera.txt')]),
 dict(id='c3-archer01-screen-placement-hypothesis', scope_kind='geometry-input', title='Crossings03 hidden archer01 - leaf screen on its fitted ground line',
      scope=f'Same hypothesis for archer01 (slope {b["01"]["ground_line"]["slope"]:.3f}). Its screen lies inside the static south-path placeholder (croisement03-southwest-state-assembly), which never exists natively in archer01\'s missions - see the next card.',
      asks='Approve the hypothesis together with the placeholder state below.',
      notes=['Native frames exact in the game camera: 6333 / 5262 / 4408 / 4025 px.', 'Only clearance contacts: the placeholder (hidden in these missions) and the Tree18 crown far overhead.'],
      images=['sheets/archer01-frames.png'], evidence=[pin(W / 'archers/archer01-v2/build.json'), pin(W / 'analysis/clearance-archer01.json')]),
 dict(id='c3-archer01-placeholder-mission-state', scope_kind='integration', title='Crossings03 south-path obstruction placeholder - mission state',
      scope='Runtime state of croisement03-southwest-state-assembly (native sight obstacles 102-105, added by map patch 8): absent in every mission except Emb03/EmbTut, where cart05\'s crash sends message 5001 and the obstruction appears. In the archer01 contracts (Emb06, Tac17) the static placeholder is hidden for the whole preview (static_replacements initial = applied, 4 rows, shared validator PASS).',
      asks='Approve this state; archer01 contracts use it once the archer geometry is approved. The Emb03/EmbTut appearance belongs to the cart05 family.',
      notes=['From the decompiled scripts: 5001 is handled in 6 missions but sent only in Emb03 and EmbTut, after RecordPlayAnimFreeze(chariot05_b3).'],
      images=[], evidence=[pin(W / 'analysis/archer01-placeholder-state.json')]),
]
held = [
 dict(id='c3-archer-cover-geometry-v2', reason='All three archer covers: v2 is the native frame extruded 6 units into a vertical slab of per-pixel prisms. In oblique views it reads as a thin wall with stair-stepped voxel edges and streaked side faces (the panel/sail look rejected before), with no supports at the ends. The game camera is exact, but the volume is not credible. Next: a volumetric leaf mass with depth comparable to its height near the ends, plus inferred end supports, on the approved ground line.',
      images=['sheets/archer03-initial.png', 'sheets/archer04-transition-2.png'], evidence=[pin(W / 'archers/archer03-v2/build.json'), pin(W / 'archers/archer04-v2/build.json'), pin(W / 'archers/archer01-v2/build.json')]),
 dict(id='c3-archer04-screen-placement', reason='archer04: the fitted vertical plane runs through the installed fern-76 (499 fern vertices under the screen surface; 1693 screen vertices inside it) and the tree-12/tree-14 bases. The ground-line hypothesis needs a contact-aware placement (screen in front of the fern, or the fern ownership revisited) before a card.',
      images=['sheets/archer04-frames.png'], evidence=[pin(W / 'analysis/clearance-archer04.json')]),
 dict(id='c3-holes-runtime-contracts', reason='Contracts are rebuilt against aperture v4 after cards 1 and 2 are approved (the round-1 staged contracts pin the superseded v2 cut).', images=[], evidence=[]),
]
for c in cards + held:
    out = []
    for i in c.get('images', []):
        d = G / 'cards' / c['id'] / Path(i).name; d.parent.mkdir(parents=True, exist_ok=True); shutil.copyfile(W / i, d); out.append(dict(path=str(d.relative_to(G)), sha256=sha(d)))
    c['images'] = out
man = dict(status='AWAITING_USER_GROUPED_REVIEW', user_approval=False, no_approval_inferred=True, no_canonical_writes=True, no_paid_generation=True, lane=str(W), cards=cards, held=held,
           related=dict(mound_library_plan=pin(W / 'mounds-publication-v1/plan.json'), mound_dry_run=pin(W / 'mounds-publication-v1/root-transaction/dry-run.json')))
(G / 'manifest.json').write_text(json.dumps(man, indent=1) + '\n')
e = html.escape
parts = ['<!doctype html><meta charset="utf-8"><title>C3 mission families round 2</title><style>body{background:#1d2a6b;color:#eef;font:14px system-ui;margin:16px}.card{background:#101840;border:1px solid #4a5ab0;padding:12px;margin:12px 0}.held{border-color:#c07030}img{max-width:100%;image-rendering:pixelated;display:block;margin:6px 0}</style>',
         '<h1>Crossings03 mission families - round 2</h1><p>Original game camera is the top-left tile of every sheet. Manifest: manifest.json. Nothing here is approved yet.</p>']
for c in cards:
    parts.append(f'<div class="card"><h2>{e(c["title"])}</h2><p><b>{e(c["scope_kind"])}</b>: {e(c["scope"])}</p><p><b>Ask:</b> {e(c["asks"])}</p><ul>' + ''.join(f'<li>{e(n)}</li>' for n in c['notes']) + '</ul>' + ''.join(f'<img src="{e(i["path"])}">' for i in c['images']) + '</div>')
parts.append('<h2>Held (not for approval)</h2>')
for h in held: parts.append(f'<div class="card held"><h3>{e(h["id"])}</h3><p>{e(h["reason"])}</p>' + ''.join(f'<img src="{e(i["path"])}">' for i in h['images']) + '</div>')
(G / 'index.html').write_text('\n'.join(parts) + '\n'); print('manifest', sha(G / 'manifest.json'), len(cards), 'cards', len(held), 'held')
