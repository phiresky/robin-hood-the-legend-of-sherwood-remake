"""Build the Crossings03 bank completion review gallery (no approval, no publication).

Usage: python3 build_bank_completion_gallery_oct21.py <lane B>
Writes <B>/bank-completion-oct21-v1/gallery/{index.html,manifest.json,assets/...}.
"""
import sys, json, hashlib, shutil, html
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw

B = Path(sys.argv[1])
D = B / 'bank-completion-oct21-v1'
G = D / 'gallery'
assert not G.exists()
(G / 'assets').mkdir(parents=True)
sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()
NAVY = (16, 32, 51)
files, source_pins = {}, {}


def put(src, card, name=None):
    src = Path(src)
    dst = G / 'assets' / card / (name or src.name)
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, dst)
    assert sha(src) == sha(dst)
    rel = str(dst.relative_to(G))
    files[rel] = sha(dst)
    source_pins[str(src)] = sha(src)
    return rel


# Native-camera comparison of the approved model against the original art.
src = np.array(Image.open(B / '../baseline/covered.png').convert('RGB'))[:520, :700]
nat = Image.open(B / 'bank-combined-stone-native-v9/native.png').convert('RGBA')
bg = Image.new('RGBA', nat.size, NAVY + (255,))
bg.alpha_composite(nat)
natrgb = np.array(bg.convert('RGB'))
box = (110, 140, 640, 470)
w, h = box[2] - box[0], box[3] - box[1]
cmp_img = Image.new('RGB', (w * 2 + 12, h + 24), NAVY)
cmp_img.paste(Image.fromarray(src).crop(box), (0, 24))
cmp_img.paste(Image.fromarray(natrgb).crop(box), (w + 12, 24))
d = ImageDraw.Draw(cmp_img)
d.text((4, 6), 'Original art (native camera)', fill='white')
d.text((w + 16, 6), 'Approved bank model, same camera, isolated (gray = unassigned)', fill='white')
tmp = D / 'native-comparison-v1.png'
assert not tmp.exists()
cmp_img.resize((cmp_img.width * 2, cmp_img.height * 2), Image.NEAREST).save(tmp)

cards = []
# 1. approved 5755 application record
ver = json.loads((D / 'approved-source-v1/verification.json').read_text())
c = 'croisement03-bank-approved5755-applied'
cards.append({'id': c, 'title': 'Crossings03 bank - approved 5755 source assignment applied (record)', 'status': 'APPLIED_RECORD_NO_DECISION_REQUESTED',
              'scopes': [{'kind': 'record', 'text': 'Already approved source assignment (hub-v2, 2026-10-21). Shows the application/verification only; requests no new decision.'}],
              'model_sha256': ver['approved_model_sha256'],
              'notes': f"Approved worker adopted byte-identically (sha {ver['approved_model_sha256']}). Reopened checks all PASS: 34755 unique source pixels = 29000 prior + exactly the 5755 approved domain; 923 candidate absent; packed atlas = PNG; 9920 tile UVs exact; every face sample RGBA equals original art. Native-camera render: 34716/34755 assigned pixels within 1 RGB, 18 edge pixels over 10 RGB (raster edge, disclosed previously).",
              'images': [put(tmp, c), put(D / 'sheets-v1/whole-textured8.png', c), put(D / 'sheets-v1/whole-solid8.png', c)],
              'image_labels': ['Native camera: original art vs approved model', 'Approved model textured, 8 views, view0 original camera top-left', 'Same, solid'],
              'evidence': [put(D / 'approved-source-v1/verification.json', c)], 'user_approval': False})
# 2. bank923 source assignment (existing root-reviewed card)
rc_path = B / 'bank-residual-exposed-stone-trial-oct20-v1/review-card.json'
rc = json.loads(rc_path.read_text())
c = 'croisement03-bank-additional-left-ledge-source'
imgs = [put(p, c) for g in rc['groups'] for p in g['images']]
labels = [g['label'] for g in rc['groups'] for _ in g['images']]
cards.append({'id': c, 'title': rc['title'], 'status': 'READY_FOR_USER_DECISION', 'scopes': [{'kind': 'source-assignment', 'text': rc['scope']}],
              'notes': rc['notes'] + ' Root visually reviewed 2026-10-20 (root-review.json); reused unchanged.', 'model_sha256': rc['model_sha256'],
              'source_domain_sha256': rc['source_domain_sha256'], 'images': imgs, 'image_labels': labels,
              'evidence': [put(rc_path, c, 'review-card.json'), put(rc_path.parent / 'root-review.json', c), put(rc_path.parent / 'receipt.json', c)],
              'user_approval': False})
# 3. residual classification
cl = json.loads((D / 'residual-classification-v1/classification.json').read_text())
c = 'croisement03-bank-residual-ownership-classification'
k = cl['counts']
cards.append({'id': c, 'title': 'Crossings03 bank - classification of the 21969 residual ownership pixels', 'status': 'READY_FOR_USER_DECISION',
              'scopes': [{'kind': 'classification', 'text': f"Accept this evidence classification of the 21969 unassigned bank first-hit pixels: {k['bank_owned_observed']} bank-owned observed, {k['other_owner']} other-owner, {k['genuinely_unknown']} genuinely unknown. Classification only: assigns no source pixels, approves no geometry or fill."}],
              'notes': ('Bank-owned observed: rock masks only, outside all manual exclusion corridors, >=3 px from native frames, three components reviewed as uninterrupted stone (would need a later source-assignment card). '
                        'Other-owner: native occluder masks of Tree18 trunk (18/28) and undergrowth/shrubs (36/37/38/39/82/83) whose overlap was visually confirmed. '
                        f"Unknown: {cl['reasons']['unknown']['manual_exclusion_corridor_no_foreign_mask']} in earlier manual twig/ivy/seam corridors, {cl['reasons']['unknown']['foreign_mask_conflicts_with_visual_appearance']} where wood/vegetation masks 1/2/4/5/6/29/85 overlap visibly stone or intermixed art, "
                        f"{cl['reasons']['unknown']['rock_only_component_reviewed_mixed']} in reviewed mixed components, {cl['reasons']['unknown']['rock_only_component_below_review_size_43px']} in components below 43 px. Residual is disjoint from Tree18 static source scopes."),
              'images': [put(D / 'residual-classification-v1/classification-review-2x.png', c), put(D / 'residual-classification-v1/reviewed-components-enlarged.png', c)],
              'image_labels': ['Original art and classes (cyan bank / red other-owner / yellow unknown)', 'Enlarged review of every rock-only component >= 43 px'],
              'evidence': [put(D / 'residual-classification-v1' / n, c) for n in ['classification.json', 'classification-labels.png', 'bank-owned-observed.png', 'other-owner.png', 'genuinely-unknown.png']],
              'user_approval': False})
# 4. geometry (HELD)
c = 'croisement03-bank-seven-geometry'
gi, gl = [], []
for t in ['group-052', 'group-053', 'group-054', 'group-094', 'group-095', 'group-096', 'group-097']:
    for m in ('textured', 'solid'):
        gi.append(put(D / f'sheets-v1/{t}-{m}8.png', c))
        gl.append(f'{t} {m}, view0 original camera top-left')
cards.append({'id': c, 'title': 'Crossings03 bank - seven bank geometries (HELD by self-review)', 'status': 'HELD',
              'scopes': [{'kind': 'geometry', 'text': 'Would be geometry of Candidate bank 52/53/54 and retained context 094-097 at the approved-source model. NOT submitted for decision.'}],
              'model_sha256': ver['approved_model_sha256'],
              'hold_reasons': ['No recorded user geometry approval exists for any bank group; root review of the same geometry (2026-10-20) was HOLD.',
                               'Large flat triangulated planes across the central bank front and top read as facets, not rock.',
                               'Rear/side skirts are vertical extrusions with streaked faces (views 3-5).',
                               'Groups 094-097 are the unchanged box-like baseline blocks with smeared baseline projection on their sides.',
                               'Thin root-like protrusion of bank 54 below the front face needs support/source review.'],
              'images': gi, 'image_labels': gl, 'user_approval': False})
# 5. fill input (HELD)
E = D / 'fill-input-whole-bank-v1'
st = json.loads((E / 'packet-stats.json').read_text())
c = 'croisement03-bank-unknown-surface-fill-input'
cards.append({'id': c, 'title': 'Crossings03 bank - unknown-surface fill input (HELD)', 'status': 'HELD',
              'scopes': [{'kind': 'fill-input', 'text': 'Would be the synthesis input (input sheet, pure-gray solid sheet, region guide, mask, same-object source crops) for gray bank surfaces only. NOT submitted for decision; no generation was run.'}],
              'model_sha256': ver['approved_model_sha256'],
              'hold_reasons': ['Depends on bank geometry that is unapproved and held above; texture fill cannot repair facets, and any geometry revision invalidates the packet.',
                               'West-cap source reference crop includes a few Tree18 leaves at its lower-right; must be re-cropped.',
                               'Up to 398 editable pixels per view show slight colour tint from neighbouring emissive source texels; prefer a bounce-free input render.'],
              'notes': f"{st['editable_total']} editable pixels over 8 views (semantic material/atlas-alpha mask, 1 px protected fringe, partial coverage protected). Driver --prepare only; no approval.json.",
              'images': [put(E / 'input.png', c), put(E / 'solid.png', c), put(E / 'region-guide.png', c),
                         put(E / 'bank-west-cap-source-reference.png', c), put(E / 'bank-west-boulders-source-reference.png', c), put(E / 'bank-east-cheek-source-reference.png', c)],
              'image_labels': ['Input sheet (navy background)', 'Pure-gray lighting sheet', 'Region guide: white editable / blue protected / black background',
                               'Same-object reference: west cap', 'Same-object reference: west boulders', 'Same-object reference: east cheek'],
              'evidence': [put(E / n, c) for n in ['mask.png', 'views.json', 'packet-stats.json', 'reference-crops.json']], 'user_approval': False})

held = [x['id'] for x in cards if x['status'] == 'HELD']
manifest = {'status': 'AWAITING_USER_GROUPED_REVIEW', 'user_approval': False, 'no_approval_inferred': True, 'no_canonical_writes': True,
            'no_publication': True, 'no_generation_run': True,
            'generation_decision': 'Not run: the generation driver refuses without a user approval.json bound to the exact input and a geometry revision, and the procedure requires explicit approval before any AI fill. Bank geometry is also unapproved.',
            'cards': cards, 'held_cards': held,
            'counts': {'cards': len(cards), 'decision_cards': [x['id'] for x in cards if x['status'] == 'READY_FOR_USER_DECISION'], 'held': len(held)},
            'source_pins': source_pins, 'files': files}
(G / 'manifest.json').write_text(json.dumps(manifest, indent=1) + '\n')
e = html.escape
parts = ['<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Crossings03 bank review</title>',
         '<style>body{background:#142b3e;color:#eef4fa;font:17px system-ui;max-width:1600px;margin:32px auto;padding:16px}img{max-width:100%;height:auto;display:block}article{margin:32px 0;padding:20px;border:1px solid #668196}.hold{border-color:#ffb36b}figure{margin:12px 0}figcaption,small{color:#c0ced9}code{color:#ffe7a8;word-break:break-all}.scope{border-left:4px solid #9ed7fa;padding-left:10px}a{color:#9ed7fa}</style>',
         '<h1>Crossings03 bank completion review (5 cards)</h1>',
         '<p>Nothing here is published or approved; no approval is recorded or inferred. Decisions requested: <b>bank923 source assignment</b> and <b>residual classification</b>. The geometry and fill-input cards are HELD by self-review and shown for context only. No texture generation was run. View 0, top-left, is the original game camera in every sheet.</p><ol>']
parts += [f'<li><a href="#{e(x["id"])}">{e(x["title"])}</a> - {e(x["status"])}</li>' for x in cards]
parts.append('</ol>')
for x in cards:
    parts.append(f'<article id="{e(x["id"])}" class="{"hold" if x["status"] == "HELD" else ""}"><h2>{e(x["title"])}</h2><p><b>{e(x["status"])}</b></p>')
    for s in x['scopes']:
        parts.append(f'<p class="scope"><b>{e(s["kind"])}</b>: {e(s["text"])}</p>')
    if x.get('model_sha256'):
        parts.append(f'<p><small>model sha256 <code>{e(x["model_sha256"])}</code></small></p>')
    if x.get('notes'):
        parts.append(f'<p>{e(x["notes"])}</p>')
    if x.get('hold_reasons'):
        parts.append('<ul>' + ''.join(f'<li>{e(r)}</li>' for r in x['hold_reasons']) + '</ul>')
    for img, lab in zip(x['images'], x['image_labels']):
        parts.append(f'<figure><img src="{e(img)}" loading="lazy"><figcaption>{e(lab)} <small><code>{files[img][:16]}</code></small></figcaption></figure>')
    for ev in x.get('evidence', []):
        parts.append(f'<p><small><a href="{e(ev)}">{e(ev)}</a> <code>{files[ev]}</code></small></p>')
    parts.append('</article>')
(G / 'index.html').write_text('\n'.join(parts) + '\n')
print(json.dumps({'manifest_sha256': sha(G / 'manifest.json'), 'index_sha256': sha(G / 'index.html'), 'files': len(files), 'held': held}))
