"""Package the saved Tree18 appearance review only after every native phase passes."""
import argparse, hashlib, json
from pathlib import Path
p = argparse.ArgumentParser()
p.add_argument('workspace', type=Path)
a = p.parse_args()
b = a.workspace
model = b / 'tree18-generated-projection-private-v5/model.glb'
o = b / 'tree18-generated-eight-review-v5'
phase = b / 'tree18-generated-native14-v5/all-phase-summary.json'
sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
r = json.loads(phase.read_text())
assert r['status'] == 'PASS' and len(r['phases']) == 14
review = json.loads((o / 'self-review.json').read_text())
assert review['model_sha256'] == sha(model)
for name, digest in review['images'].items():
    assert sha(o / name) == digest
for row in r['phases']:
    assert row['model_sha256'] == sha(model) and not row['guard_failures']
card = {'asset_id': 'croisement03-tree18-generated-foliage',
        'title': 'Crossings03 Tree18 — inferred foliage appearance',
        'scope': 'Generated RGB on approved unknown foliage and support surfaces only',
        'model': str(model.resolve()), 'model_sha256': sha(model),
        'approval_state': 'PENDING_ROOT_AND_USER_APPEARANCE_REVIEW',
        'native_phase_check': str(phase.resolve()), 'native_phase_check_sha256': sha(phase),
        'self_review': str((o / 'self-review.json').resolve()),
        'limits': ['Fine peripheral leaf backs without supported generated samples remain neutral gray.',
                   'Native-center CPU sampling is not GPU filtering or whole-map foreign occluder proof.',
                   'Bank source ownership, canonical integration and map completion excluded.'],
        'files': {name: digest for name, digest in review['images'].items()}}
(o / 'card.json').write_text(json.dumps(card, indent=2) + '\n')
html = ['<!doctype html><meta charset="utf-8"><title>Tree18 foliage appearance</title>',
        '<style>body{background:#112033;color:#fff;font:16px sans-serif;margin:24px}section{display:grid;grid-template-columns:repeat(4,1fr)}img{width:100%}figure{margin:3px}p{max-width:1050px}</style>',
        '<h1>Crossings03 Tree18: inferred foliage appearance</h1>',
        '<p>Original art camera is top-left. Known front pixels and physical alpha are preserved across all 14 native phases. Only unknown surfaces receive generated RGB from the approved fill with the two permitted Leicester references.</p>',
        '<p><strong>Scope limits:</strong> a few peripheral leaf backs lack supported generated samples and remain gray. This is an appearance review, not a claim that every hidden texel or the map is complete. Bank ownership, publication and whole-map verification are separate.</p>']
for kind in ['textured', 'solid']:
    html += ['<h2>' + kind.title() + '</h2><section>']
    for i in range(8):
        name = f'{kind}-{i}.png'
        html += [f'<figure><a href="{name}?{sha(o/name)}"><img src="{name}?{sha(o/name)}"></a><figcaption>View {i}</figcaption></figure>']
    html += ['</section>']
(o / 'index.html').write_text('\n'.join(html))
print(json.dumps({'status': 'SCOPED_REVIEW_READY', 'card': str(o/'card.json'), 'model_sha256':sha(model)}))
