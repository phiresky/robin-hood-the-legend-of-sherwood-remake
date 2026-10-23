#!/usr/bin/env python3
"""ONE grouped gallery for the C3 mission-family candidates (holes + hiding mounds). No approval implied.
Every image, model, contract and evidence file is pinned by sha256 in gallery/manifest.json; images are copied into
gallery/cards/<card>/ so the page is self-contained."""
import json, hashlib, shutil, html
from pathlib import Path
W = Path(__file__).resolve().parents[1]; G = W / 'gallery'
assert not G.exists(); (G / 'cards').mkdir(parents=True)
sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()
pin = lambda p: dict(path=str(Path(p).resolve()), sha256=sha(p))
st = json.loads((W / 'stage/contracts.json').read_text())
hc = json.loads((W / 'renders/holes-sites-v2/composites.json').read_text())['rows']
mc = json.loads((W / 'renders/mounds-sites-v1/composites.json').read_text())['rows']
msites = json.loads((W / 'mounds/sites.json').read_text())['sites']
cand = [s['id'] for s in msites if s['status'] == 'CANDIDATE']
mrows = st['families']['mounds']['index_rows_proposed']; hrows = st['families']['holes']['index_rows_proposed']
staged = lambda rel: pin(W / 'stage/library' / rel)
blender = (W / 'analysis/blender-metric.txt').read_text()
cards = [
 dict(id='c3-holes-endpoint-appearance', scope_kind='appearance', title='Crossings03 leaf-covered holes - initial and applied endpoint appearance (C03 native pixels)',
      scope='Appearance only of the two hole endpoint models used at all 8 C3 hole sites. Geometry, UVs, ownership masks and inferred texels are byte-identical to the approved Crossings02 reviewed-holes-v1 models; only texels that sample the native frame were replaced by the Crossings03 frame pixel.',
      asks='Approve this appearance.',
      notes=['Profile "Croisement01 - hole" is shared: Trapcr02 and Trapcr03 frames have identical masks, offsets, delays and sounds; only per-map palette RGB differs (mean |d| ~9/channel, no systematic shift).',
             'Retargeted texels: initial 1781 native + 17763 projected exterior texels (= the model\'s recorded 17763 known texels); applied 1837 + 19248 (= recorded 19248). Inferred texels unchanged (a learned palette transfer was tested and rejected: no gain over identity, analysis/palette-transfer.json).',
             'Game camera: independent numpy z-buffer and Blender saved-model render both match the C03 frame 1781/1781 and 1837/1837 within 2 levels.',
             'Inherited from the approved C02 geometry: detached leaf cards render dark/speckled in the neutral solid views (thin coplanar cards); textured views look normal.'],
      images=['sheets/hole-initial.png', 'sheets/hole-applied.png'],
      models=[pin(W / 'holes/candidate-v1/initial.glb'), pin(W / 'holes/candidate-v1/applied.glb')],
      evidence=[pin(W / 'holes/candidate-v1/initial-retarget.json'), pin(W / 'holes/candidate-v1/applied-retarget.json'), pin(W / 'analysis/palette-transfer.json')]),
 dict(id='c3-mounds-endpoint-appearance', scope_kind='appearance', title='Crossings03 hiding mounds - initial leaf mound and applied leaf scatter appearance (C03 native pixels)',
      scope='Appearance only of the mound initial model (67 leaf clumps, approved C02 site-02 template) and the applied leaf-scatter receiver quad. Geometry/UV/index bytes identical to the approved C02 reviewed-mounds-v1 models; observed texels (inside each clump\'s native ownership mask) take the C03 frame pixel; inferred texels unchanged.',
      asks='Approve this appearance.',
      notes=['Profile "Croisement01 - hiding Pc" is shared with identical masks/offsets/timing across maps.',
             'Initial: 1621 owned source texels + 22404 projected exterior texels retargeted; applied scatter: all 1008 visible texels are the C03 last-transition frame.',
             'Game camera: numpy and Blender saved-model renders match the C03 frames 1011/1011 and 1008/1008 within 2 levels.'],
      images=['sheets/mound-initial.png', 'sheets/mound-applied.png'],
      models=[pin(W / 'mounds/candidate-v1/initial.glb'), pin(W / 'mounds/candidate-v1/applied.glb')],
      evidence=[pin(W / 'mounds/candidate-v1/initial-retarget.json'), pin(W / 'mounds/candidate-v1/templates.json')]),
 dict(id='c3-mounds-site-placement-geometry', scope_kind='geometry', title=f'Crossings03 hiding mounds - placement of the approved mound at {len(cand)} sites',
      scope=f'Geometry/placement only: the approved C02 flat-ground mound template translated to the native display position of each of {len(cand)} C3 sites (C3 terrain is a flat plane at height 0, so no fitting). Held sites listed separately.',
      asks='Approve these placements.',
      notes=['Per site (rows): native initial | model initial | native applied | model applied | |diff|. All candidate sites: frame pixels exact and every pixel outside the frame unchanged vs the installed terrain art, for both endpoints.',
             '3D clearance vs every installed C3 placement: no endpoint vertex inside a closed placed mesh and no placed vertex under the mound surface; flagged parity hits were tree crowns 60-250 units overhead (analysis/clearance-mounds.json).'],
      images=['sheets/mound-sites-candidates.png'],
      evidence=[pin(W / 'renders/mounds-sites-v1/composites.json'), pin(W / 'analysis/clearance-mounds.json'), pin(W / 'mounds/sites.json'), pin(W / 'analysis/site-dependencies.json')]),
 dict(id='c3-mounds-runtime-contracts', scope_kind='integration', title=f'Crossings03 hiding mounds - {len(mrows)} mission-state contracts (staged, not installed)',
      scope=f'Runtime binding only: {len(mrows)} transition contracts (6 missions, Tac17 held) binding the mound initial/applied models at each site. Native block = the installed Tree18 native for that mission plus every active mission patch, built exactly like the approved C02 generator.',
      asks='Approve the runtime binding; a library plan follows only once the appearance and placement cards are also approved.',
      notes=['All contracts pass the ROOT shared validators: validateNativeStatePresentation, validateStateDelivery, verifyNativePresentationSource.',
             'Trigger (decompiled scripts): hidden_pcNN / BeamMe ActionChange - ApplyPatch when action == 137 (or old_action == 136) and not yet done; StartUp disables the patch animation when the hiding actor is absent.'],
      images=[], evidence=[pin(W / 'stage/contracts.json'), pin(W / 'analysis/triggers.json')] + [staged(r['contract']['path']) for r in mrows]),
]
held = [
 dict(id='c3-holes-aperture-geometry-v2', reason='Oblique editor views see through the aperture: 14-67 px per 512-px orbit view between the terrain cut and the pit rim (0 px in the game camera). The approved C02 ellipse aperture has the same gap plus 17 px in the game camera; v2 (ellipse intersected with the pit model coverage) fixes the game camera only. Next: cut the aperture along the pit model\'s actual y=0 cross-section.',
      images=['sheets/hole-sites.png', 'sheets/hole-00-aperture-context.png'], evidence=[pin(W / 'holes/aperture-v2/apertures-report.json'), pin(W / 'renders/holes-sites-v2/composites.json'), pin(W / 'analysis/clearance-holes.json')]),
 dict(id='c3-holes-runtime-contracts', reason=f'{len(hrows)} hole contracts are staged and validate, but they bind the held aperture v2; they wait for the aperture fix.', images=[], evidence=[pin(W / 'stage/contracts.json')]),
 dict(id='c3-mounds-held-sites', reason='; '.join(f"{s['id']} {tuple(s['display_position'])}: {s['hold_reason']}" for s in msites if s['status'] == 'HELD'), images=['sheets/mound-sites-held.png'], evidence=[pin(W / 'mounds/sites.json')]),
 dict(id='c3-tac17-native-block', reason='All 8 Tac17_FoC_EC hole/mound instances: the root validator rejects the Tac17 native block because mission patch 007 (hiding mound at (-76,397)) has transition frames 3 px off-map (integrating restore bounds must lie inside the background). Needs a root runtime/validator decision; no frames were cropped.', images=[], evidence=[pin(W / 'stage/contracts.json')]),
]
def copy_imgs(c):
    out = []
    for i in c.get('images', []):
        d = G / 'cards' / c['id'] / Path(i).name; d.parent.mkdir(parents=True, exist_ok=True); shutil.copyfile(W / i, d)
        out.append(dict(path=str(d.relative_to(G)), sha256=sha(d)))
    c['images'] = out
for c in cards + held: copy_imgs(c)
man = dict(status='AWAITING_USER_GROUPED_REVIEW', user_approval=False, no_approval_inferred=True, no_canonical_writes=True, no_publication=True, no_paid_generation=True,
           lane=str(W), cards=cards, held=held, blender_saved_model_metric=blender.strip().splitlines())
(G / 'manifest.json').write_text(json.dumps(man, indent=1) + '\n')
e = html.escape
parts = ['<!doctype html><meta charset="utf-8"><title>C3 mission families</title><style>body{background:#1d2a6b;color:#eef;font:14px system-ui;margin:16px}'
         '.card{background:#101840;border:1px solid #4a5ab0;padding:12px;margin:12px 0}.held{border-color:#c07030}img{max-width:100%;image-rendering:pixelated;display:block;margin:6px 0}code{color:#ffd}</style>',
         '<h1>Crossings03 mission families - holes and hiding mounds (round 1)</h1><p>Original game camera is the top-left tile of every sheet. Manifest: <code>manifest.json</code>. Nothing here is approved yet.</p>']
for c in cards:
    parts.append(f'<div class="card"><h2>{e(c["title"])}</h2><p><b>{e(c["scope_kind"])}</b>: {e(c["scope"])}</p><p><b>Ask:</b> {e(c["asks"])}</p><ul>' + ''.join(f'<li>{e(n)}</li>' for n in c['notes']) + '</ul>'
                 + ''.join(f'<img src="{e(i["path"])}">' for i in c['images']) + f'<p><small>{len(c.get("models", []))} models, {len(c.get("evidence", []))} evidence pins</small></p></div>')
parts.append('<h2>Held (not for approval)</h2>')
for h in held:
    parts.append(f'<div class="card held"><h3>{e(h["id"])}</h3><p>{e(h["reason"])}</p>' + ''.join(f'<img src="{e(i["path"])}">' for i in h['images']) + '</div>')
(G / 'index.html').write_text('\n'.join(parts) + '\n')
print('manifest', sha(G / 'manifest.json'), len(cards), 'cards', len(held), 'held')
