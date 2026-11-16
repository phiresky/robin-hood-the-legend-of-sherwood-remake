"""Gallery of the oct24 fill INPUTS (053/054 closure second fill; first fill of context masses 094-097).

Usage: python3 build_bank_fill_input_gallery_oct24.py <fill dir> <lane dir>
Writes <fill dir>/gallery-v1/{index.html, manifest.json, assets/<card>/...}. Inputs only: nothing generated, nothing
approved, no approval recorded or inferred.
"""
import sys, json, hashlib, shutil, html
from pathlib import Path

D, LANE = map(Path, sys.argv[1:3])
OUT = D / 'gallery-v1'
assert not OUT.exists(), OUT
sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()
asm = json.loads((D / 'assembly-v1.json').read_text())
REV = LANE / 'bank-geometry-revision-oct21-v1'
receipts = {
    'appearance_052_054': LANE / 'bank-appearance-oct23-v1/gallery-v1/user-approval-oct24-v1.json',
    'geometry_052_054': REV / 'gallery-v6/user-approval-oct23-v2.json',
    'geometry_094_096': REV / 'gallery-v9/user-approval-oct24-v1.json',
    'geometry_097': REV / 'gallery-v8/user-approval-oct23-v1.json',
}
rec = {k: {'path': str(p.relative_to(LANE.parents[3])), 'sha256': sha(p)} for k, p in receipts.items()}
files = {}


def put(card, src, name=None):
    d = OUT / 'assets' / card
    d.mkdir(parents=True, exist_ok=True)
    dst = d / (name or Path(src).name)
    shutil.copyfile(src, dst)
    rel = str(dst.relative_to(OUT))
    files[rel] = sha(dst)
    return rel


def packet_card(cid, title, target, scope, asks, rec_text, self_review, notes, approvals):
    t = asm['targets'][target]
    E = Path(t['packet']).resolve()
    imgs, labels = [], []
    for kind, label in (('domain', 'DOMAIN: magenta = editable (to be filled); everything else protected'),
                        ('input', 'INPUT as sent: protected pixels textured, editable pixels gray solid'),
                        ('solid', 'SOLID lighting reference (gray, saved sun)')):
        imgs.append(put(cid, D / f'sheets-v1/{target}-{kind}8.png'))
        labels.append(label)
    for r in json.loads((E / 'reference-crops.json').read_text()):
        imgs.append(put(cid, E / r['file']))
        labels.append('REFERENCE: ' + r['role'])
    vj = json.loads((E / 'views.json').read_text())
    return {'id': cid, 'title': title, 'status': 'READY_FOR_USER_DECISION', 'scope_kind': 'input', 'scope': scope, 'asks': asks,
            'recommendation': rec_text, 'self_review': self_review, 'notes': notes,
            'packet': str(E.relative_to(LANE.parents[3])), 'views_json_sha256': sha(E / 'views.json'),
            'packet_files': t['packet_files'], 'models': vj['models'], 'approvals': approvals,
            'stats': {'editable_pixels_8_tiles': t['editable_total'], 'tiles': json.loads((E / 'packet-stats.json').read_text())['views'],
                      **({'view_choice': t['view_choice']} if 'view_choice' in t else {})},
            'images': imgs, 'image_labels': labels, 'user_approval': False}


cards = []
vc = asm['targets']['053-054-closure']['view_choice']
cards.append(packet_card(
    'croisement03-bank-053-054-closure-fill-input', 'Bank 053 + 054 - occluded back/side closure, second fill INPUT (one generation)', '053-054-closure',
    'Fill input only: re-fill the texels of the 053/054 appearance candidates that the first generation never saw (back and side closures, '
    'filled by mirror continuation), seen from 053-alone and 054-alone views. Exact-source stone, the 442 pending texels and the first '
    'generation\'s texels stay protected. Geometry and UVs unchanged.',
    'Approve this fill input (allows ONE generation; the baked result returns as new 053 and 054 appearance cards).',
    'Approve. It is the unblock option the user chose for 053/054 (appearance receipt held_card_decisions).',
    f"Viewed the domain/input/solid sheets: top row is 053 alone (views {vc['group-053']['chosen']}), bottom row 054 alone (views "
    f"{vc['group-054']['chosen']}), picked as the four views per group with the most editable pixels. Magenta covers the flat closure faces "
    'behind/around the boulders that showed painted patches and streaks; the boulders, the exact stone and the generated front faces are '
    'protected. A few isolated protected specks sit inside the 054 magenta (first-generation texels on those faces); editable specks under '
    '6 px were dropped to protected.',
    ['053 held reason named views 2, 3, 5, 6; the chosen 053 views 1-4 see more of the same closure (editable pixels per view are in stats).',
     'In the input the editable pixels are the gray solid render, not the current mirror-continuation texture, so the generation is not anchored on the streaks.',
     'Faces no tile sees as editable keep the mirror continuation of the new generated texels at bake time (as in the first fill).',
     'Approved 052 appearance is attached as a palette reference so 053/054 continue it.',
     'No generation was run.'],
    {'appearance_receipt': rec['appearance_052_054'], 'held_card_decisions': ['croisement03-bank-group-053-appearance', 'croisement03-bank-group-054-appearance'],
     'geometry_receipt': rec['geometry_052_054']}))
for g in ('094', '095', '096', '097'):
    extra = {'094': 'The hidden cap behind 053\'s stone and the cut at boulder 062 are part of the domain; both are hidden in the scene.',
             '095': 'The hidden cap behind 053\'s stone, the 055 notch and the Tree01 collar wells are part of the domain; they are hidden in the scene.',
             '096': 'The two planar cut faces at boulders 062/086 are part of the domain; they stand inside the boulders in the scene.',
             '097': 'Its install is HELD until this appearance is approved (gallery-v9 receipt install_decisions). The Tree01 collar wells are part of the domain.'}[g]
    receipt = rec['geometry_097'] if g == '097' else rec['geometry_094_096']
    cards.append(packet_card(
        f'croisement03-bank-group-{g}-fill-input', f'Context mass {g} - appearance fill INPUT (one generation)', f'group-{g}',
        f'Fill input only: the whole surface of the user-approved context mass {g} (provisional neutral stone today; no exact-source faces) '
        'on UV layer "Inferred surface unwrap", seen alone in 8 views. Geometry and UVs unchanged.',
        f'Approve this fill input (allows ONE generation; the baked result returns as a {g} appearance card).',
        'Approve, together with the other three context inputs (four separate generations, each mass seen all round; one combined input would '
        'leave the overlapped parts unseen, the problem that held 053).',
        f'Viewed the domain/input/solid sheets of {g}: every covered pixel except the one-pixel object fringe is magenta; no background or '
        'neighbour pixel is editable. References: an original-art crop around the mass footprint (mostly other objects, since the mass is '
        'hidden in the game camera) and the approved 052 appearance as palette.',
        [extra, 'No generation was run.'],
        {'geometry_receipt': receipt, 'geometry_card': f'croisement03-bank-group-{g}-geometry'}))
manifest = {'status': 'AWAITING_USER_DECISION', 'user_approval': False, 'no_approval_inferred': True, 'nothing_approved_yet': True,
            'no_canonical_writes': True, 'no_publication': True, 'no_texture_generation': True,
            'scope': 'appearance fill INPUTS only (053/054 second fill; 094-097 first fill)',
            'choice': 'Each card is approved on its own; recommendation: approve all five (five generations).',
            'receipts': rec, 'assembly': {'path': str((D / 'assembly-v1.json').relative_to(LANE.parents[3])), 'sha256': sha(D / 'assembly-v1.json')},
            'cards': cards, 'files': files}
e = html.escape
h = ['<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Bank fill inputs</title>',
     '<style>body{background:#142b3e;color:#eef4fa;font:17px system-ui;max-width:1600px;margin:32px auto;padding:16px}img{max-width:100%;height:auto;display:block}'
     'article{margin:32px 0;padding:20px;border:1px solid #668196}figure{margin:12px 0}figcaption,small{color:#c0ced9}code{color:#ffe7a8;word-break:break-all}'
     '.scope{border-left:4px solid #9ed7fa;padding-left:10px;margin:8px 0}</style>',
     '<h1>Crossings03 bank appearance: fill inputs (053/054 closure, context masses 094-097)</h1>',
     '<p>Inputs only. Nothing is generated, published or approved here; nothing is approved yet. Sheets: 4x2 tiles, navy background, '
     'objects rendered without neighbours. Each approved input allows one paid generation; results return as appearance cards.</p>',
     f'<p class="scope"><b>Choice:</b> {e(manifest["choice"])}</p><ol>']
for c in cards:
    h.append(f'<li><a href="#{c["id"]}">{e(c["title"])}</a> - {c["status"]}</li>')
h.append('</ol>')
for c in cards:
    h.append(f'<article id="{c["id"]}"><h2>{e(c["title"])} - {e(c["status"])}</h2>')
    h.append(f'<p class="scope"><b>Scope ({e(c["scope_kind"])}):</b> {e(c["scope"])}</p><p><b>Asks:</b> {e(c["asks"])}</p>')
    h.append(f'<p><b>Recommendation:</b> {e(c["recommendation"])}</p><p><b>Self-review:</b> {e(c["self_review"])}</p><ul>')
    h += [f'<li>{e(n)}</li>' for n in c['notes']]
    h.append(f'</ul><p><small>Packet <code>{e(c["packet"])}</code>, views.json sha256 <code>{c["views_json_sha256"]}</code>, '
             f'editable pixels {c["stats"]["editable_pixels_8_tiles"]}</small></p>')
    for img, lab in zip(c['images'], c['image_labels']):
        h.append(f'<figure><img src="{e(img)}" loading="lazy"><figcaption>{e(lab)}</figcaption></figure>')
    h.append('</article>')
(OUT / 'index.html').write_text('\n'.join(h) + '\n')
manifest['index_sha256'] = sha(OUT / 'index.html')
(OUT / 'manifest.json').write_text(json.dumps(manifest, indent=1) + '\n')
print(json.dumps({'manifest_sha256': sha(OUT / 'manifest.json'), 'index_sha256': manifest['index_sha256'], 'cards': [c['id'] for c in cards]}))
