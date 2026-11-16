"""Assemble (unapproved) fill inputs from render_bank_fill_input_views_oct24.py views. No generation, no model writes.

Usage: python3 assemble_bank_fill_input_oct24.py <fill dir> <views dir> <covered source png> <lane dir>

Packets (driver-compatible layout of the oct23 inputs; no approval.json):
  fill-input-053-054-closure-v1   ONE small input: 4 views of 053 alone + 4 views of 054 alone (the views that see
                                  most of the back/side closure the first generation never saw). Editable = texels of
                                  the 053/054 appearance candidate that were mirror continuation (not generated):
                                  semantic/inferred-closure-group-05X.png + semantic/atlas-closure.png. Protected =
                                  exact-source stone (alpha > 0), the 442 pending texels, and the generated texels of
                                  the first fill (they are what the game camera and the bank views show).
  fill-input-group-09X-v1         one input per context mass 094/095/096/097, that mass alone in 8 views; its whole
                                  surface is unknown (provisional neutral stone), so all of it is editable.
Editable pixels = full coverage AND semantic white, minus a one-pixel fringe around every protected or uncovered pixel
and minus editable specks under 6 px. In the input image editable pixels show the gray solid render (the current
mirror-continuation texture is not shown to the generation), protected pixels the textured render.
"""
import sys, json, hashlib
from pathlib import Path
import numpy as np
from PIL import Image
from scipy import ndimage

sys.path.insert(0, str(Path(__file__).resolve().parent))
from bank_geometry_lib_oct21 import project

D, V, source, LANE = map(Path, sys.argv[1:5])
NAVY = (16, 32, 51)
MAGENTA = np.array([255, 0, 255])
T = 384
sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()
renders = json.loads((V / 'renders.json').read_text())
REV = LANE / 'bank-geometry-revision-oct21-v1'
APP = LANE / 'bank-appearance-oct23-v1'
A052 = APP / 'gallery-v1/assets/croisement03-bank-group-052-appearance/group-052-after8.png'
OBJ = {'group-053-closure': ('group-053', 'Candidate bank 53'), 'group-054-closure': ('group-054', 'Candidate bank 54'),
       'group-094': ('group-094', 'building-094.001'), 'group-095': ('group-095', 'building-095.001'),
       'group-096': ('group-096', 'building-096.001'), 'group-097': ('group-097', 'building-097.001')}


def over_navy(path):
    im = Image.open(path).convert('RGBA')
    bg = Image.new('RGBA', im.size, NAVY + (255,))
    bg.alpha_composite(im)
    return np.array(bg.convert('RGB'))


def view_masks(target, i):
    tex = np.array(Image.open(V / target / f'textured-{i}.png').convert('RGBA'))
    sem = np.array(Image.open(V / target / f'editable-{i}.png').convert('RGBA'))
    full = (tex[..., 3] == 255) & (sem[..., 3] == 255)
    any_cov = (tex[..., 3] > 0) | (sem[..., 3] > 0)
    white = sem[..., :3].min(2) >= 250
    raw = full & white
    fringe = ndimage.binary_dilation((any_cov & ~raw) | ~any_cov, structure=np.ones((3, 3), bool)) & raw
    edit = raw & ~fringe
    lab, n = ndimage.label(edit)
    if n:
        size = ndimage.sum(edit, lab, index=np.arange(1, n + 1))
        edit &= np.isin(lab, np.nonzero(size >= 6)[0] + 1)
    return tex, any_cov, raw, edit


def source_box(mesh_npz, pad=12):
    z = np.load(mesh_npz, allow_pickle=True)
    p = project(z['V'])[:, :2]
    x0, y0 = np.floor(p.min(0)).astype(int) - pad
    x1, y1 = np.ceil(p.max(0)).astype(int) + pad
    W, H = Image.open(source).size
    return [int(max(0, x0)), int(max(0, y0)), int(min(W, x1)), int(min(H, y1))]


def pick_views(target, k=4):
    counts = [int(view_masks(target, i)[3].sum()) for i in range(8)]
    return sorted(sorted(range(8), key=lambda i: -counts[i])[:k]), counts


def build(name, tiles, refs, models, scope, protected):
    E = D / f'fill-input-{name}-v1'
    (E / 'views').mkdir(parents=True)
    sheet = {m: np.zeros((T * 2, T * 4, 3), np.uint8) for m in ('input', 'solid', 'domain', 'textured')}
    for m in sheet.values():
        m[:] = NAVY
    editable_sheet = np.zeros((T * 2, T * 4), bool)
    cover_sheet = np.zeros((T * 2, T * 4), bool)
    views, stats = [], []
    for slot, (target, i) in enumerate(tiles):
        tex, any_cov, raw, edit = view_masks(target, i)
        textured = over_navy(V / target / f'textured-{i}.png')
        solid = over_navy(V / target / f'solid-{i}.png')
        inp = np.where(edit[..., None], solid, textured)
        Image.fromarray(np.dstack([inp, np.full((T, T), 255, np.uint8)])).save(E / 'views' / f'input-{slot}.png')
        mask = np.zeros((T, T, 4), np.uint8)
        mask[..., 3] = np.where(edit, 0, 255)
        Image.fromarray(mask).save(E / 'views' / f'mask-{slot}.png')
        cov = np.zeros((T, T, 4), np.uint8)
        cov[..., :3] = 255
        cov[..., 3] = tex[..., 3]
        Image.fromarray(cov).save(E / 'views' / f'coverage-{slot}.png')
        left, top = (slot % 4) * T, (slot // 4) * T
        dom = inp.astype(float)
        dom[edit] = dom[edit] * 0.35 + MAGENTA * 0.65
        for key, im in (('input', inp), ('solid', solid), ('domain', dom.astype(np.uint8)), ('textured', textured)):
            sheet[key][top:top + T, left:left + T] = im
        editable_sheet[top:top + T, left:left + T] = edit
        cover_sheet[top:top + T, left:left + T] = any_cov
        rec = next(r for r in renders['records'] if r['target'] == target and r['view'] == i and r['mode'] == 'textured')
        views.append({'view': slot, 'object': OBJ[target][1], 'source_view': i, 'input': f'views/input-{slot}.png', 'mask': f'views/mask-{slot}.png',
                      'object_coverage': {'file': f'views/coverage-{slot}.png', 'sha256': sha(E / 'views' / f'coverage-{slot}.png'), 'channel': 'alpha'},
                      'camera': 'Fill-input camera', 'bookmark': rec['bookmark'], 'camera_matrix_world': rec['camera_matrix_world'],
                      'ortho_scale': rec['ortho_scale'], 'crop': {'left': left, 'top': top, 'width': T, 'height': T}})
        stats.append({'view': slot, 'object': OBJ[target][1], 'source_view': i, 'coverage_any': int(any_cov.sum()), 'semantic_white_raw': int(raw.sum()),
                      'editable': int(edit.sum()), 'editable_share_of_coverage': float(edit.sum() / max(1, any_cov.sum()))})
    for key, im in sheet.items():
        Image.fromarray(im).save(D / f'sheets-v1/{name}-{key}8.png')
    Image.fromarray(sheet['solid']).save(E / 'solid.png')
    Image.fromarray(np.dstack([sheet['input'], np.full((T * 2, T * 4), 255, np.uint8)])).save(E / 'input.png')
    mask = np.zeros((T * 2, T * 4, 4), np.uint8)
    mask[..., 3] = np.where(editable_sheet, 0, 255)
    Image.fromarray(mask).save(E / 'mask.png')
    guide = np.zeros((T * 2, T * 4, 3), np.uint8)
    guide[cover_sheet] = (40, 90, 255)
    guide[editable_sheet] = (255, 255, 255)
    Image.fromarray(guide).save(E / 'region-guide.png')
    out_refs = []
    for r in refs:
        r = dict(r)
        dst = E / r['file']
        if 'crop' in r:
            x0, y0, x1, y1 = r['crop']
            crop = Image.open(source).convert('RGB').crop((x0, y0, x1, y1))
            sc = max(1, min(4, 360 // max(crop.width, crop.height)))
            crop.resize((crop.width * sc, crop.height * sc), Image.NEAREST).save(dst)
            r = dict(r, scale=sc, source_crop_xyxy=r.pop('crop'))
        else:
            Image.open(r.pop('copy')).save(dst)
        out_refs.append(dict(r, sha256=sha(dst)))
    (E / 'views.json').write_text(json.dumps({
        'status': 'FILL_INPUT_PREPARED_NOT_APPROVED_NO_GENERATION', 'scope': scope, 'protected': protected,
        'asset_ids': sorted({f'croisement03-{OBJ[t][0]}' for t, _ in tiles}),
        'source_image': str(source), 'source_sha256': sha(source), 'models': models,
        'render_receipt': {'path': str(V / 'renders.json'), 'sha256': sha(V / 'renders.json')},
        'layout': {'width': T * 4, 'height': T * 2}, 'tile_size': [T, T], 'background_rgb': list(NAVY),
        'texture_receiver_object_names': sorted({OBJ[t][1] for t, _ in tiles}), 'texture_receiver_uv_layer': 'Inferred surface unwrap',
        'views': views}, indent=2) + '\n')
    (E / 'packet-stats.json').write_text(json.dumps({'views': stats, 'editable_total': int(editable_sheet.sum())}, indent=2) + '\n')
    (E / 'reference-crops.json').write_text(json.dumps(out_refs, indent=2) + '\n')
    return {'packet': str(E), 'editable_total': int(editable_sheet.sum()), 'views': stats,
            'packet_files': {str(p.relative_to(E)): sha(p) for p in sorted(E.rglob('*')) if p.is_file()}}


(D / 'sheets-v1').mkdir(exist_ok=False)
summary = {}
pins = renders['pins']
appearance_ref = {'file': 'approved-052-appearance-reference.png', 'copy': A052, 'source': 'approved appearance',
                  'role': 'User-approved appearance of the neighbouring bank group 052 (8 views): palette, weathering and moss density to match.'}
# 053/054 closure input
p53, c53 = pick_views('group-053-closure')
p54, c54 = pick_views('group-054-closure')
tiles = [('group-053-closure', i) for i in p53] + [('group-054-closure', i) for i in p54]
old = LANE / 'bank-appearance-fill-input-oct23-v1'
refs = [dict(file=f'{g}-own-exact-stone-source-reference.png', copy=old / f'fill-input-{g}-v3/{g}-own-exact-stone-source-reference.png', source='material',
             role=f'Same-object original-art crop around the exact-source stone of approved {g} (byte-exact texels). Material character only.')
        for g in ('group-053', 'group-054')] + [appearance_ref]
models = {g: {'appearance_candidate_master': str(APP / f'candidates-v2/{g}.blend'), 'appearance_candidate_master_sha256': sha(APP / f'candidates-v2/{g}.blend'),
              'appearance_candidate_glb': str(APP / f'candidates-v2/{g}.glb'), 'appearance_candidate_glb_sha256': sha(APP / f'candidates-v2/{g}.glb'),
              'approved_geometry_glb': str(REV / f'candidates-v6/{g}.glb'), 'approved_geometry_glb_sha256': sha(REV / f'candidates-v6/{g}.glb')}
          for g in ('group-053', 'group-054')}
summary['053-054-closure'] = build('053-054-closure', tiles, refs, models,
                                   'Second fill of 053/054: only the back/side closure texels the first generation never saw (mirror continuation).',
                                   'exact-source stone (alpha > 0), the 442 pending texels, the generated texels of the first fill, a one-pixel fringe')
summary['053-054-closure']['view_choice'] = {'group-053': {'chosen': p53, 'editable_by_view': c53}, 'group-054': {'chosen': p54, 'editable_by_view': c54}}
# context masses
for g, stage in (('094', 'stage-v9'), ('095', 'stage-v9'), ('096', 'stage-v9'), ('097', 'stage-v8')):
    box = source_box(REV / stage / f'building-{g}.npz')
    cand = 'candidates-v8' if g == '097' else 'candidates-v9'
    refs = [dict(file=f'group-{g}-source-art-reference.png', crop=box, source='original art',
                 role=f'Original-art crop around the screen footprint of mass {g} in the original game camera (the mass is mostly hidden there '
                      'behind Tree01, rocks and the banks; this shows the local ground/stone palette, not the mass itself).'), dict(appearance_ref)]
    models = {f'group-{g}': {'approved_geometry_master': str(REV / f'{cand}/group-{g}.blend'), 'approved_geometry_master_sha256': sha(REV / f'{cand}/group-{g}.blend'),
                             'approved_geometry_glb': str(REV / f'{cand}/group-{g}.glb'), 'approved_geometry_glb_sha256': sha(REV / f'{cand}/group-{g}.glb')}}
    summary[f'group-{g}'] = build(f'group-{g}', [(f'group-{g}', i) for i in range(8)], refs, models,
                                  f'First fill of context mass {g}: its whole surface (provisional neutral stone, appearance pending).',
                                  'nothing on the mass (no exact-source faces); background and the one-pixel object fringe')
(D / 'assembly-v1.json').write_text(json.dumps({'status': 'FILL_INPUTS_PREPARED_NOT_APPROVED_NO_GENERATION', 'render_pins': pins, 'targets': summary,
                                                'sheets': {p.name: sha(p) for p in sorted((D / 'sheets-v1').iterdir())}}, indent=1) + '\n')
print(json.dumps({k: {'editable_total': v['editable_total'], **({'view_choice': v['view_choice']} if 'view_choice' in v else {})} for k, v in summary.items()}, indent=1))
