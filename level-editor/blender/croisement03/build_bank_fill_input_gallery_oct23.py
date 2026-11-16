"""One gallery of fill-input cards for the approved bank 052/053/054 (no approval recorded or inferred).

Usage: python3 build_bank_fill_input_gallery_oct23.py <fill dir> <self-review.json> <suffix (v2)>
Writes <fill dir>/gallery-<suffix>/{index.html, manifest.json, assets/...}.
"""
import sys, json, hashlib, html, shutil
from pathlib import Path

D, review_path, suf = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()
review = json.loads(review_path.read_text())
asm = json.loads((D / f'assembly-{suf}.json').read_text())
out = D / f'gallery-{suf}'
assert not out.exists()
(out / 'assets').mkdir(parents=True)
e = html.escape
cards, files = [], {}
TITLES = {'bank': 'whole approved bank 052+053+054 (one input)', 'group-052': 'group-052', 'group-053': 'group-053', 'group-054': 'group-054'}
for target in ['bank', 'group-052', 'group-053', 'group-054']:
    E = D / f'fill-input-{target}-{suf}'
    vj = json.loads((E / 'views.json').read_text())
    st = json.loads((E / 'packet-stats.json').read_text())
    refs = json.loads((E / 'reference-crops.json').read_text())
    imgs = []
    for kind, lab in (('domain', 'DOMAIN: magenta = unknown surface to be filled; everything else (exact-source stone) protected'),
                      ('textured', 'INPUT: approved geometry as it renders now (exact stone + neutral unknown)'),
                      ('solid', 'SOLID lighting reference (gray, saved sun)')):
        src = D / f'sheets-{suf}' / f'{target}-{kind}8.png'
        dst = out / 'assets' / f'{target}-{kind}8.png'
        shutil.copyfile(src, dst)
        imgs.append((f'assets/{dst.name}', lab))
        files[f'assets/{dst.name}'] = sha(dst)
    for r in refs:
        dst = out / 'assets' / r['file']
        shutil.copyfile(E / r['file'], dst)
        imgs.append((f'assets/{dst.name}', 'REFERENCE: ' + r['role']))
        files[f'assets/{dst.name}'] = sha(dst)
    rv = review['cards'][target]
    cards.append({'id': f'croisement03-bank-{target}-fill-input' if target != 'bank' else 'croisement03-bank-052-054-fill-input',
                  'title': f'Crossings03 bank {TITLES[target]} - unknown-surface fill INPUT', 'status': rv['status'],
                  'scope_kind': 'fill-input',
                  'scope': ('Texture-fill input only: complete the unknown surfaces (material Unclassified inferred bank surface, UV layer '
                            '"Inferred surface unwrap") of the user-approved geometry with stone continuing the exact-source bank stone. '
                            'Exact-source texels (including the 923 pending alpha-0 texels), UVs, geometry and gameplay unchanged.'),
                  'asks': rv['asks'], 'self_review': rv['self_review'], 'notes': rv.get('notes', []),
                  'packet': str(E), 'views_json_sha256': sha(E / 'views.json'), 'models': vj['models'],
                  'geometry_approval': vj['geometry_approval'],
                  'stats': {'editable_pixels_8_views': st['editable_total'], 'view0_editable': st['views'][0]['editable'],
                            'area_stats': st['area_stats']},
                  'images': [i for i, _ in imgs], 'image_labels': [l for _, l in imgs]})
manifest = {'status': 'AWAITING_USER_DECISION', 'user_approval': False, 'no_approval_inferred': True, 'no_canonical_writes': True,
            'no_publication': True, 'no_texture_generation': True, 'decision_receipt': str(D.parent / 'bank-geometry-revision-oct21-v1/user-decisions-oct23-v4.json'),
            'choice': review['choice'], 'cards': cards, 'self_review': {'path': str(review_path), 'sha256': sha(review_path)},
            'assembly': {'path': str(D / f'assembly-{suf}.json'), 'sha256': sha(D / f'assembly-{suf}.json')}, 'files': files}
(out / 'manifest.json').write_text(json.dumps(manifest, indent=1) + '\n')
h = ['<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Crossings03 bank fill inputs</title>',
     '<style>body{background:#142b3e;color:#eef4fa;font:17px system-ui;max-width:1600px;margin:32px auto;padding:16px}img{max-width:100%;height:auto;display:block}'
     'article{margin:32px 0;padding:20px;border:1px solid #668196}figure{margin:12px 0}figcaption,small{color:#c0ced9}code{color:#ffe7a8;word-break:break-all}'
     '.scope{border-left:4px solid #9ed7fa;padding-left:10px;margin:8px 0}.hold{border-color:#ffb36b}table{border-collapse:collapse;font-size:14px}td,th{border:1px solid #668196;padding:3px 6px}</style>',
     f'<h1>Crossings03 bank appearance: fill inputs for the approved 052/053/054 ({len(cards)} cards)</h1>',
     '<p>Inputs only. Nothing is generated, published or approved here; no approval is recorded or inferred. Geometry is the user-approved gallery-v6 geometry '
     '(receipt <code>gallery-v6/user-approval-oct23-v2.json</code>); per user decision <code>user-decisions-oct23-v4.json</code> the three groups install only together with approved appearance. '
     'Sheets: 8 views, view 0 top-left = original game camera direction, navy background, groups rendered without neighbours.</p>',
     '<p class="scope"><b>Choice:</b> ' + e(review['choice']) + '</p><ol>']
for c in cards:
    h.append(f'<li><a href="#{c["id"]}">{e(c["id"])}</a> — {e(c["status"])}</li>')
h.append('</ol>')
for c in cards:
    h.append(f'<article id="{c["id"]}"><h2>{e(c["title"])} — {e(c["status"])}</h2><div class="scope{" hold" if c["status"] == "HELD" else ""}"><b>Scope:</b> {e(c["scope"])}</div>')
    h.append(f'<p><b>Asks:</b> {e(c["asks"])}</p><p><b>Self-review:</b> {e(c["self_review"])}</p>')
    if c['notes']:
        h.append('<ul>' + ''.join(f'<li>{e(n)}</li>' for n in c['notes']) + '</ul>')
    rows = ''.join(f'<tr><td>{e(g)}</td><td>{a["unknown_share"]:.1%}</td><td>{a["game_area"].get("unknown", 0):.0f}</td><td>{a["game_area"].get("exact", 0):.0f}</td></tr>'
                   for g, a in c['stats']['area_stats'].items())
    h.append(f'<table><tr><th>group</th><th>unknown share of surface</th><th>unknown area (game units²)</th><th>exact area</th></tr>{rows}</table>')
    h.append(f'<p><small>Editable pixels over 8 views: {c["stats"]["editable_pixels_8_views"]} (view 0: {c["stats"]["view0_editable"]}). Packet <code>{e(c["packet"])}</code>, views.json <code>{c["views_json_sha256"]}</code></small></p>')
    for img, lab in zip(c['images'], c['image_labels']):
        h.append(f'<figure><img src="{img}" alt="{e(lab[:60])}" loading="lazy"><figcaption>{e(lab)}</figcaption></figure>')
    h.append('</article>')
(out / 'index.html').write_text('\n'.join(h) + '\n')
print(json.dumps({'manifest_sha256': sha(out / 'manifest.json'), 'cards': [(c['id'], c['status']) for c in cards]}))
