"""Assemble the (unapproved) unknown-surface fill inputs for the user-approved bank 052/053/054.

Usage: python3 assemble_bank_fill_input_oct23.py <fill dir> <covered source png> <revision dir>

Reads <fill dir>/views-v1 (render_bank_fill_input_views_oct23.py). Per target (group-052, -053,
-054 and 'bank' = the three together) writes
  sheets-v1/<target>-{textured,solid,domain}8.png   4x2, view0 (original game camera) top-left, navy
  fill-input-<target>-v1/                           driver-compatible input WITHOUT approval.json:
      views/input-i.png, views/mask-i.png (alpha 0 = editable), views/coverage-i.png, solid.png,
      region-guide.png, views.json, packet-stats.json, reference-crops.json + same-object crops
Editable = full coverage AND semantic white (unknown material or alpha-0 atlas texel), minus a
one-pixel fringe around every protected or uncovered pixel. Every exact-source texel is protected.
No generation, no model writes.
"""
import sys, json, hashlib
from pathlib import Path
import numpy as np
from PIL import Image
from scipy import ndimage

sys.path.insert(0, str(Path(__file__).resolve().parent))
from bank_geometry_lib_oct21 import project

D, source, rev = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
V = D / sys.argv[4] if len(sys.argv) > 4 else D / 'views-v1'
NAVY = (16, 32, 51)
MAGENTA = np.array([255, 0, 255])
sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()
renders = json.loads((V / 'renders.json').read_text())
RECEIPT = rev / 'gallery-v6/user-approval-oct23-v2.json'
RECEIPT_SHA = '%s' % sha(RECEIPT)
APPROVED = {'group-052': ('Candidate bank 52', '0371c5ef00797724d001a4403dd8332ec505e7c58f26fa69200a8d9359aedac5', '8babceaca62e10f088ec3803c39810299f1eb926b6fe85bb16d497818afd0fbc'),
            'group-053': ('Candidate bank 53', '7312c71f1ab319b923e6eb48857e639bbb53a6e4c6d80a9d2edfabaa7f6079fc', '3dee7ae8ecf256eec88ce62cc53917e12e6854690ba59ff1d757989a807a46db'),
            'group-054': ('Candidate bank 54', '6692c9f2568069342476595c865f89dabc5b201a8cbcb7ea50247253156dd77d', 'e4c64bef123b5b8c709f1f613d957452e3f637a2c2f17f3df6b223645ca49583')}
cand = rev / 'candidates-v6'
for g, (_, glb, blend) in APPROVED.items():
    assert sha(cand / f'{g}.glb') == glb and sha(cand / f'{g}.blend') == blend, g
    assert renders['model_sha256'][str(cand / f'{g}.blend')] == blend
receipt = json.loads(RECEIPT.read_text())
assert all(c['decision'] == 'APPROVED' for c in receipt['cards'])


def over_navy(path):
    im = Image.open(path).convert('RGBA')
    bg = Image.new('RGBA', im.size, NAVY + (255,))
    bg.alpha_composite(im)
    return bg.convert('RGB')


def exact_source_boxes(groups):
    """Source-image boxes of each group's exact-source faces (original camera = source pixels)."""
    boxes = {}
    for g in groups:
        z = np.load(rev / 'stage-v6' / (APPROVED[g][0].replace(' ', '-') + '.npz'), allow_pickle=True)
        pts = np.concatenate([project(z['V'][np.asarray(f, np.int64)])[:, :2] for f, m in zip(z['F'], z['MAT']) if m == 1])
        x0, y0 = np.floor(pts.min(0)).astype(int)
        x1, y1 = np.ceil(pts.max(0)).astype(int)
        boxes[g] = [int(x0), int(y0), int(x1), int(y1)]
    return boxes


SUF = sys.argv[5] if len(sys.argv) > 5 else 'v1'
PROTECTED = ('every exact-source texel (alpha > 0) and every atlas texel whose source pixel is one of the 923 pending pixels, plus a one-pixel '
             'fringe; alpha-0 exact-atlas texels of other source pixels are part of the fill domain (semantic-atlas-v3.png)') if SUF == 'v3' else \
    'every face of the exact-source atlas material (all its texels) and a one-pixel fringe'
sheets = D / f'sheets-{SUF}'
sheets.mkdir(exist_ok=False)
src = Image.open(source).convert('RGB')
boxes = exact_source_boxes(list(APPROVED))
summary = {}
for target in ['bank', 'group-052', 'group-053', 'group-054']:
    recs = [r for r in renders['records'] if r['target'] == target]
    T = recs[0]['resolution'][0]
    groups = list(APPROVED) if target == 'bank' else [target]
    E = D / f'fill-input-{target}-{SUF}'
    (E / 'views').mkdir(parents=True)
    sheet = {m: Image.new('RGB', (T * 4, T * 2), NAVY) for m in ('textured', 'solid', 'domain')}
    editable_sheet = np.zeros((T * 2, T * 4), bool)
    cover_sheet = np.zeros((T * 2, T * 4), bool)
    views, stats = [], []
    for i in range(8):
        tex = np.array(Image.open(V / target / f'textured-{i}.png').convert('RGBA'))
        sem = np.array(Image.open(V / target / f'editable-{i}.png').convert('RGBA'))
        full = (tex[..., 3] == 255) & (sem[..., 3] == 255)
        any_cov = (tex[..., 3] > 0) | (sem[..., 3] > 0)
        white = sem[..., :3].min(2) >= 250
        black = sem[..., :3].max(2) <= 5
        uncertain = full & ~white & ~black
        raw_edit = full & white
        protected_obj = any_cov & ~raw_edit
        fringe = ndimage.binary_dilation(protected_obj | ~any_cov, structure=np.ones((3, 3), bool)) & raw_edit
        edit = raw_edit & ~fringe
        exact_px = full & black
        assert not (edit & exact_px).any() and not (edit & uncertain).any()
        rgb = tex[..., :3].astype(int)
        nongray = edit & ((rgb.max(2) - rgb.min(2)) > 6)
        inp = over_navy(V / target / f'textured-{i}.png')
        Image.fromarray(np.dstack([np.array(inp), np.full((T, T), 255, np.uint8)])).save(E / 'views' / f'input-{i}.png')
        mask = np.zeros((T, T, 4), np.uint8)
        mask[..., 3] = np.where(edit, 0, 255)
        Image.fromarray(mask).save(E / 'views' / f'mask-{i}.png')
        cov = np.zeros((T, T, 4), np.uint8)
        cov[..., :3] = 255
        cov[..., 3] = tex[..., 3]
        Image.fromarray(cov).save(E / 'views' / f'coverage-{i}.png')
        left, top = (i % 4) * T, (i // 4) * T
        dom = np.array(inp).astype(float)
        dom[edit] = dom[edit] * 0.35 + MAGENTA * 0.65
        sheet['textured'].paste(inp, (left, top))
        sheet['solid'].paste(over_navy(V / target / f'solid-{i}.png'), (left, top))
        sheet['domain'].paste(Image.fromarray(dom.astype(np.uint8)), (left, top))
        rec = next(r for r in recs if r['view'] == i and r['mode'] == 'textured')
        editable_sheet[top:top + T, left:left + T] = edit
        cover_sheet[top:top + T, left:left + T] = any_cov
        views.append({'view': i, 'input': f'views/input-{i}.png', 'mask': f'views/mask-{i}.png',
                      'object_coverage': {'file': f'views/coverage-{i}.png', 'sha256': sha(E / 'views' / f'coverage-{i}.png'), 'channel': 'alpha'},
                      'camera': rec['camera'], 'bookmark': rec['bookmark'], 'camera_matrix_world': rec['camera_matrix_world'],
                      'ortho_scale': rec['ortho_scale'], 'crop': {'left': left, 'top': top, 'width': T, 'height': T}})
        stats.append({'view': i, 'coverage_any': int(any_cov.sum()), 'full_coverage': int(full.sum()), 'editable': int(edit.sum()),
                      'protected_exact_source': int(exact_px.sum()), 'semantic_white_raw': int(raw_edit.sum()),
                      'fringe_protected': int(fringe.sum()), 'semantic_uncertain_protected': int(uncertain.sum()),
                      'editable_nongray_textured': int(nongray.sum()),
                      'editable_share_of_coverage': float(edit.sum() / max(1, any_cov.sum()))})
    for m, im in sheet.items():
        im.save(sheets / f'{target}-{m}8.png')
    sheet['solid'].save(E / 'solid.png')
    full_in = sheet['textured']
    Image.fromarray(np.dstack([np.array(full_in), np.full((T * 2, T * 4), 255, np.uint8)])).save(E / 'input.png')
    mask = np.zeros((T * 2, T * 4, 4), np.uint8)
    mask[..., 3] = np.where(editable_sheet, 0, 255)
    Image.fromarray(mask).save(E / 'mask.png')
    guide = np.zeros((T * 2, T * 4, 3), np.uint8)
    guide[cover_sheet] = (40, 90, 255)
    guide[editable_sheet] = (255, 255, 255)
    Image.fromarray(guide).save(E / 'region-guide.png')
    refs = []
    for g in groups:
        x0, y0, x1, y1 = boxes[g]
        crop = src.crop((x0, y0, x1, y1))
        sc = max(1, min(4, 360 // max(crop.width, crop.height)))
        crop = crop.resize((crop.width * sc, crop.height * sc), Image.NEAREST)
        name = f'{g}-own-exact-stone-source-reference.png'
        crop.save(E / name)
        refs.append({'file': name, 'sha256': sha(E / name), 'source': 'material', 'asset_id': f'croisement03-{g}',
                     'source_crop_xyxy': [x0, y0, x1, y1], 'scale': sc,
                     'role': f'Same-object original-art crop around the exact-source stone of approved {g} (the texels that stay byte-exact). '
                             'Material character, colour and scale reference only; includes neighbouring art inside the box.'})
    area = {g: renders['area_stats'][g] for g in groups}
    (E / 'views.json').write_text(json.dumps({
        'status': 'FILL_INPUT_PREPARED_NOT_APPROVED_NO_GENERATION',
        'asset_ids': [f'croisement03-{g}' for g in groups],
        'source_image': str(source), 'source_sha256': sha(source),
        'models': {g: {'editable_master': str(cand / f'{g}.blend'), 'editable_master_sha256': APPROVED[g][2],
                       'approved_glb': str(cand / f'{g}.glb'), 'approved_glb_sha256': APPROVED[g][1]} for g in groups},
        'geometry_approval': {'receipt': str(RECEIPT), 'sha256': RECEIPT_SHA, 'cards': [c['id'] for c in receipt['cards']]},
        'render_receipt': {'path': str(V / 'renders.json'), 'sha256': sha(V / 'renders.json')},
        'layout': {'width': T * 4, 'height': T * 2}, 'tile_size': [T, T], 'background_rgb': list(NAVY),
        'texture_receiver_object_names': [APPROVED[g][0] for g in groups],
        'texture_receiver_uv_layer': 'Inferred surface unwrap',
        'protected': PROTECTED,
        'views': views}, indent=2) + '\n')
    (E / 'packet-stats.json').write_text(json.dumps({'views': stats, 'editable_total': int(editable_sheet.sum()), 'area_stats': area}, indent=2) + '\n')
    (E / 'reference-crops.json').write_text(json.dumps(refs, indent=2) + '\n')
    summary[target] = {'editable_total': int(editable_sheet.sum()), 'nongray_editable': sum(s['editable_nongray_textured'] for s in stats),
                       'view0_editable': stats[0]['editable'], 'unknown_share': {g: area[g]['unknown_share'] for g in groups},
                       'packet_files': {str(p.relative_to(E)): sha(p) for p in sorted(E.rglob('*')) if p.is_file()}}
(D / f'assembly-{SUF}.json').write_text(json.dumps({'status': 'FILL_INPUTS_PREPARED_NOT_APPROVED_NO_GENERATION', 'targets': summary,
                                             'sheets': {p.name: sha(p) for p in sorted(sheets.iterdir())}}, indent=1) + '\n')
print(json.dumps({t: {k: v for k, v in s.items() if k != 'packet_files'} for t, s in summary.items()}, indent=1))
