"""Grouped review gallery (no approval implied). python3 -I build_gallery.py
Reads review.json (per-card self-review verdicts written by hand after looking at every sheet),
copies card images into gallery/cards/<id>/, writes gallery/manifest.json with sha256 pins of every
image, model and evidence file, and gallery/index.html. Scopes are separate sections. Held cards
are listed with reasons and are not part of the ask.
"""
import hashlib
import html
import json
import shutil
from pathlib import Path

TC = Path(__file__).resolve().parents[1]
ROOT = Path('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood')
G = TC / 'gallery'
assert not G.exists(), 'Gallery exists; build a new version'
review = json.loads((TC / 'review.json').read_text())


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


G.mkdir()
cards_out, held_out, info_out = [], [], []
for card in review['cards']:
    d = G / 'cards' / card['id']
    d.mkdir(parents=True)
    imgs = []
    for src in card.get('images', []):
        src = TC / src
        dst = d / src.name
        shutil.copyfile(src, dst)
        imgs.append({'path': dst.relative_to(G).as_posix(), 'sha256': sha(dst)})
    out = {k: v for k, v in card.items() if k not in ('images', 'models', 'evidence')}
    out['images'] = imgs
    out['models'] = [{'path': str(m), 'sha256': sha(m)} for m in card.get('models', [])]
    for m, want in zip(out['models'], card.get('model_sha256', [])):
        assert m['sha256'] == want, ('model drift', m)
    out['evidence'] = [{'path': str(TC / e if not str(e).startswith('/') else e),
                        'sha256': sha(TC / e if not str(e).startswith('/') else e)} for e in card.get('evidence', [])]
    (held_out if card.get('held') else info_out if card.get('info') else cards_out).append(out)
manifest = {'status': 'AWAITING_USER_GROUPED_REVIEW', 'user_approval': False, 'no_approval_inferred': True,
            'no_canonical_writes': True, 'no_publication': True, 'paid_generation_usd': review['paid_generation_usd'],
            'gallery': 'croisement03 trees-completion-oct23-v2', 'scopes': review['scopes'],
            'cards': cards_out, 'prepared_no_decision': info_out, 'held': held_out}
(G / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
e = html.escape
parts = ['<!doctype html><html><head><meta charset="utf-8"><title>Croisement03 trees — grouped review</title><style>',
         'body{font:14px/1.45 system-ui,sans-serif;margin:16px;background:#f4f4f2;color:#111}h2{margin-top:32px;border-bottom:2px solid #333}',
         '.card{background:#fff;border:1px solid #bbb;border-radius:6px;padding:12px;margin:14px 0}.card img{max-width:100%;border:1px solid #888;display:block;margin:6px 0}',
         '.held{background:#fff3f0;border-color:#c66}.scope{font-weight:600;color:#245}.ask{background:#eef6ff;padding:6px;border-left:4px solid #369}',
         'code{font-size:12px;word-break:break-all}ul{margin:4px 0 4px 18px}</style></head><body>',
         '<h1>Croisement03 trees — round 2 grouped review (trees-completion-oct23-v2)</h1>',
         '<p>Each card is a separate scope (appearance input, wind binding, integration). Approving a card approves only its written scope. '
         'Images: original game camera (native frame 0) is top-left on a blue background; saved-model views follow (view 0 = original camera direction). '
         'Nothing here was published. The eight bark generations approved on Oct 23 were run once each (total $'+str(review['paid_generation_usd'])+').</p>']
for scope in review['scopes']:
    parts.append(f'<h2>{e(scope["title"])}</h2><p>{e(scope["note"])}</p>')
    for c in [c for c in cards_out + info_out if c['scope_kind'] == scope['kind']]:
        parts.append(f'<div class="card" id="{e(c["id"])}"><h3>{e(c["title"])}</h3><div class="scope">Scope: {e(c["scope"])}</div>')
        parts.append(f'<div class="ask">{"Decision asked: " if not c.get("info") else ""}{e(c["asks"])}</div><ul>' + ''.join(f'<li>{e(n)}</li>' for n in c.get('notes', [])) + '</ul>')
        for im in c['images']:
            parts.append(f'<img src="{e(im["path"])}" alt="{e(im["path"])}">')
        parts.append('<div>' + ''.join(f'<code>{e(m["path"])} sha256 {m["sha256"]}</code><br>' for m in c['models']) + '</div></div>')
parts.append('<h2>Held (not asked)</h2>')
for c in held_out:
    parts.append(f'<div class="card held"><h3>{e(c["title"])}</h3><div class="scope">Scope: {e(c["scope"])}</div><b>Held because:</b><ul>'
                 + ''.join(f'<li>{e(r)}</li>' for r in c['held_reasons']) + '</ul>')
    for im in c['images']:
        parts.append(f'<img src="{e(im["path"])}" alt="{e(im["path"])}">')
    parts.append('</div>')
parts.append('</body></html>')
(G / 'index.html').write_text('\n'.join(parts) + '\n')
print(json.dumps({'manifest_sha256': sha(G / 'manifest.json'), 'index_sha256': sha(G / 'index.html'),
                  'cards': len(cards_out), 'held': len(held_out)}))
