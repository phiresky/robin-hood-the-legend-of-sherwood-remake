"""Compose sheets, checks and the oct24 bank appearance RESULT gallery (CPU; no approval, no publication).

python3 -I build_gallery.py sheets            -> <work>/sheets-v1/*.png + checks.json
python3 -I build_gallery.py gallery <review>  -> <work>/gallery-v1/{index.html, manifest.json, assets/...}
<review> = self-review JSON: {"cards": {"group-0XX": {"status", "recommendation", "self_review", "notes": [...], "options": {"A": "..."}}}}
Root decides the cards (user delegation of 2026-10-24); the receipt root writes binds this manifest.
"""
import sys, json, hashlib, shutil, html
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw

WT = Path(__file__).resolve().parents[4]
L = WT / 'level-editor/work/active/croisement03/recovery-oct12-v1'
FI = L / 'bank-appearance-fill-input-oct24-v1'
WORK = L / 'bank-appearance-oct24-v1'
R = WORK / 'renders-v1'
S = WORK / 'sheets-v1'
C = WORK / 'candidates-v1'
NAVY = (16, 32, 51)
TARGETS = {'group-053': 'group-053-closure', 'group-054': 'group-054-closure', 'group-094': 'group-094', 'group-095': 'group-095',
           'group-096': 'group-096', 'group-097': 'group-097'}


def sha(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def rgba(p): return np.array(Image.open(p).convert('RGBA'))


def navy(p, size=None):
    im = Image.open(p).convert('RGBA')
    bg = Image.new('RGBA', im.size, NAVY + (255,)); bg.alpha_composite(im)
    bg = bg.convert('RGB')
    return bg.resize((size, size), Image.LANCZOS) if size else bg


def sheet(paths, out, size=384, label=None):
    im = Image.new('RGB', (size * 4, size * 2 + (24 if label else 0)), NAVY)
    top = 24 if label else 0
    for i, p in enumerate(paths):
        im.paste(navy(p, size), ((i % 4) * size, top + (i // 4) * size))
    if label:
        ImageDraw.Draw(im).text((8, 6), label, fill=(230, 236, 242))
    im.save(out)


def sheets():
    assert not S.exists()
    S.mkdir()
    checks = {}
    for g, t in TARGETS.items():
        after = [R / t / f'after-{i}.png' for i in range(8)]
        before = [FI / 'views-v1' / t / f'textured-{i}.png' for i in range(8)]
        sheet(after, S / f'{g}-after8.png', label=f'{g} AFTER (appearance candidate), alone, 8 views (view0 top-left)')
        sheet(before, S / f'{g}-before8.png', label=f'{g} BEFORE ({"first appearance candidate" if g in ("group-053", "group-054") else "approved provisional neutral"})')
        a, b = Image.open(S / f'{g}-before8.png'), Image.open(S / f'{g}-after8.png')
        ba = Image.new('RGB', (a.width, a.height + b.height), NAVY); ba.paste(a, (0, 0)); ba.paste(b, (0, a.height)); ba.save(S / f'{g}-before-after.png')
        # protected-pixel render check (053/054): pixels whose semantic pass is black (protected) with full coverage,
        # away (> 1 px) from editable pixels, must not change between the before render and the after render
        rows = []
        for i in range(8):
            A, B = rgba(after[i]).astype(int), rgba(before[i]).astype(int)
            sem = rgba(FI / 'views-v1' / t / f'editable-{i}.png')
            full = (A[..., 3] == 255) & (B[..., 3] == 255) & (sem[..., 3] == 255)
            white = sem[..., :3].min(2) >= 250
            from scipy import ndimage
            prot = full & ~ndimage.binary_dilation(white, np.ones((5, 5), bool))
            d = (A != B).any(-1)
            rows.append(dict(view=i, protected_interior=int(prot.sum()), protected_interior_changed=int((d & prot).sum()),
                             max_abs=int(np.abs(A - B)[d & prot].max()) if (d & prot).any() else 0,
                             editable=int((full & white).sum()), editable_changed=int((d & full & white).sum())))
        checks[g] = rows
    sheet([R / 'context' / f'before-{i}.png' for i in range(8)], S / 'context-before8.png', label='Bank 052-097 together BEFORE (view0 = original game camera direction)')
    sheet([R / 'context' / f'after-{i}.png' for i in range(8)], S / 'context-after8.png', label='Bank 052-097 together AFTER')
    for lab in ('before', 'after'):
        navy(R / 'context' / f'{lab}-0.png').save(S / f'context-{lab}-game-camera.png')
    bake = json.loads((C / 'bake-report.json').read_text())
    (S / 'checks.json').write_text(json.dumps({'render_protected_pixel_check': checks, 'texel_contract': {
        'closure_atlas': bake['atlas'], 'note': 'texel-level proof is bake-report.json (asserted in the bake): only closure-target texels written; '
        'exact alpha>0 texels identical to the approved atlas; everything else identical to the first candidate'}}, indent=1) + '\n')
    print(json.dumps({g: [(r['protected_interior'], r['protected_interior_changed']) for r in rows] for g, rows in checks.items()}))


def gallery(review_path):
    out = WORK / 'gallery-v1'
    assert not out.exists()
    review = json.loads(Path(review_path).read_text())
    bake = json.loads((C / 'bake-report.json').read_text())
    files = {}

    def put(card, src):
        d = out / 'assets' / card; d.mkdir(parents=True, exist_ok=True)
        dst = d / Path(src).name; shutil.copyfile(src, dst)
        rel = str(dst.relative_to(out)); files[rel] = sha(dst); return rel
    shared = [put('shared', S / n) for n in ('context-before8.png', 'context-after8.png', 'context-before-game-camera.png', 'context-after-game-camera.png', 'checks.json')]
    shared.append(put('shared', C / 'bake-report.json'))
    fi_receipt = FI / 'gallery-v1/root-decision-oct24-v1.json'
    cards = []
    for g in TARGETS:
        rv = review['cards'][g]
        cid = f'croisement03-bank-{g}-appearance'
        imgs = [put(cid, S / f'{g}-after8.png'), put(cid, S / f'{g}-before-after.png')]
        prov = [put(cid, C / f'inferred-provenance-{g}.png')]
        options = [{'option': k, 'text': v, 'model': {'path': str(C / f'{g}.glb'), 'sha256': sha(C / f'{g}.glb')},
                    'editable_master': {'path': str(C / f'{g}.blend'), 'sha256': sha(C / f'{g}.blend')}} for k, v in rv['options'].items()]
        cards.append({'id': cid, 'title': f'Bank {g} - appearance candidate (oct24 fill)', 'scope': f'appearance only (texture of approved {g} geometry)',
                      'scope_kind': 'appearance', 'status': rv['status'], 'asks': f'Approve the {g} appearance (choose an option).',
                      'recommendation': rv['recommendation'], 'self_review': rv['self_review'], 'notes': rv['notes'], 'options': options,
                      'bake': {k: v for k, v in bake['groups'][g].items() if k not in ('geometry', 'geometry_before')},
                      'images': imgs + prov + shared[:2], 'image_labels': ['AFTER, alone, 8 views', 'BEFORE / AFTER', 'texel provenance (80 generated, 160 mirror continuation, 240 padding, 255 kept)',
                                                                           'bank together BEFORE', 'bank together AFTER'],
                      'user_approval': False})
    manifest = {'status': 'AWAITING_ROOT_DECISION', 'user_approval': False, 'no_approval_inferred': True, 'nothing_approved_yet': True,
                'no_canonical_writes': True, 'no_publication': True, 'decider': 'root (user delegation 2026-10-24)',
                'scope': 'appearance results of the five root-approved oct24 fill inputs (053/054 closure second fill; 094-097 first fill)',
                'fill_input_receipt': {'path': str(fi_receipt), 'sha256': sha(fi_receipt)},
                'generations': {k: json.loads((WORK / k / 'generation-run.json').read_text()).get('usage') for k in
                                ('053-054-closure', 'group-094', 'group-095', 'group-096', 'group-097')},
                'shared_evidence': shared, 'cards': cards, 'files': files,
                'expected_receipt': str(WORK / 'gallery-v1/root-decision-oct24-v1.json'),
                'receipt_format': {'gallery_manifest_sha256': '<sha256 of this manifest>', 'cards': [{'id': '<card id>', 'decision': 'APPROVED|HELD', 'option': 'A'}]}}
    e = html.escape
    h = ['<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Bank appearance results</title>',
         '<style>body{background:#142b3e;color:#eef4fa;font:17px system-ui;max-width:1600px;margin:32px auto;padding:16px}img{max-width:100%;height:auto;display:block}'
         'article{margin:32px 0;padding:20px;border:1px solid #668196}figcaption,small{color:#c0ced9}code{color:#ffe7a8;word-break:break-all}.scope{border-left:4px solid #9ed7fa;padding-left:10px}</style>',
         '<h1>Crossings03 bank appearance results (053/054 closure, context masses 094-097)</h1>',
         '<p>Results of the five root-approved fill inputs. Nothing is approved, installed or published here. Root decides each card.</p>']
    for k, src in zip(['Bank BEFORE', 'Bank AFTER'], shared[:2]):
        h.append(f'<figure><img src="{e(src)}"><figcaption>{k}</figcaption></figure>')
    for c in cards:
        h.append(f'<article id="{c["id"]}"><h2>{e(c["title"])} - {e(c["status"])}</h2><p class="scope">{e(c["scope"])}</p>')
        h.append(f'<p><b>Recommendation:</b> {e(c["recommendation"])}</p><p><b>Self-review:</b> {e(c["self_review"])}</p><ul>')
        h += [f'<li>{e(n)}</li>' for n in c['notes']]
        h.append('</ul><ul>' + ''.join(f'<li>Option {e(o["option"])}: {e(o["text"])} <small><code>{o["model"]["sha256"]}</code></small></li>' for o in c['options']) + '</ul>')
        for img, lab in zip(c['images'], c['image_labels']):
            h.append(f'<figure><img src="{e(img)}" loading="lazy"><figcaption>{e(lab)}</figcaption></figure>')
        h.append('</article>')
    (out / 'index.html').write_text('\n'.join(h) + '\n')
    manifest['index_sha256'] = sha(out / 'index.html')
    (out / 'manifest.json').write_text(json.dumps(manifest, indent=1) + '\n')
    print(json.dumps({'manifest_sha256': sha(out / 'manifest.json'), 'cards': [c['id'] for c in cards]}))


if __name__ == '__main__':
    {'sheets': lambda: sheets(), 'gallery': lambda: gallery(sys.argv[2])}[sys.argv[1]]()
