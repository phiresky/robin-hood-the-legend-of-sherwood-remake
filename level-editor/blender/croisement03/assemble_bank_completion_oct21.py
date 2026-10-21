"""Assemble bank review sheets and the (unapproved) fill-input packet from saved renders.

Usage: python3 assemble_bank_completion_oct21.py <completion dir> <covered source png>

Reads <dir>/views-v1 (render_bank_completion_views_oct21.py). Writes:
  <dir>/sheets-v1/<target>-{textured,solid}8.png       4x2 sheets, view0 (original camera) top-left, navy
  <dir>/fill-input-whole-bank-v1/                     driver-compatible experiment WITHOUT approval.json
No generation, no model writes.
"""
import sys, json, hashlib, shutil
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage

D, source = Path(sys.argv[1]), Path(sys.argv[2])
V = D / 'views-v1'
NAVY = (16, 32, 51)
sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()
renders = json.loads((V / 'renders.json').read_text())
model_sha = renders['model_sha256']


def over_navy(path):
    im = Image.open(path).convert('RGBA')
    bg = Image.new('RGBA', im.size, NAVY + (255,))
    bg.alpha_composite(im)
    return bg.convert('RGB')


sheets = D / 'sheets-v1'
assert not sheets.exists()
sheets.mkdir()
targets = sorted({r['target'] for r in renders['records']})
sheet_pins = {}
for t in targets:
    for mode in ('textured', 'solid'):
        tiles = [over_navy(V / t / f'{mode}-{i}.png') for i in range(8)]
        w, h = tiles[0].size
        sheet = Image.new('RGB', (w * 4, h * 2), NAVY)
        for i, tile in enumerate(tiles):
            sheet.paste(tile, ((i % 4) * w, (i // 4) * h))
        p = sheets / f'{t}-{mode}8.png'
        sheet.save(p)
        sheet_pins[p.name] = sha(p)

# ---------------- fill input packet (whole bank) ----------------
E = D / 'fill-input-whole-bank-v1'
assert not E.exists()
(E / 'views').mkdir(parents=True)
T = 512
views = []
stats = []
editable_sheet = np.zeros((T * 2, T * 4), bool)
cover_sheet = np.zeros((T * 2, T * 4), bool)
solid_sheet = Image.new('RGB', (T * 4, T * 2), NAVY)
whole = [r for r in renders['records'] if r['target'] == 'whole']
for i in range(8):
    tex = np.array(Image.open(V / 'whole' / f'textured-{i}.png').convert('RGBA'))
    sem = np.array(Image.open(V / 'whole' / f'editable-{i}.png').convert('RGBA'))
    full = (tex[..., 3] == 255) & (sem[..., 3] == 255)
    any_cov = (tex[..., 3] > 0) | (sem[..., 3] > 0)
    white = sem[..., :3].min(2) >= 250
    black = sem[..., :3].max(2) <= 5
    uncertain = full & ~white & ~black
    # Protect: partial coverage, semantic disagreement, and a one-pixel fringe around every protected pixel.
    raw_edit = full & white
    protected_obj = any_cov & ~raw_edit
    fringe = ndimage.binary_dilation(protected_obj | ~any_cov, structure=np.ones((3, 3), bool)) & raw_edit
    edit = raw_edit & ~fringe
    rgb = tex[..., :3].astype(int)
    nongray = edit & ((rgb.max(2) - rgb.min(2)) > 6)
    inp = over_navy(V / 'whole' / f'textured-{i}.png')
    inp_rgba = np.dstack([np.array(inp), np.full((T, T), 255, np.uint8)])
    Image.fromarray(inp_rgba).save(E / 'views' / f'input-{i}.png')
    mask = np.zeros((T, T, 4), np.uint8)
    mask[..., 3] = np.where(edit, 0, 255)
    Image.fromarray(mask).save(E / 'views' / f'mask-{i}.png')
    cov = np.zeros((T, T, 4), np.uint8)
    cov[..., :3] = 255
    cov[..., 3] = tex[..., 3]
    Image.fromarray(cov).save(E / 'views' / f'coverage-{i}.png')
    solid_sheet.paste(over_navy(V / 'whole' / f'solid-{i}.png'), ((i % 4) * T, (i // 4) * T))
    rec = next(r for r in whole if r['view'] == i and r['mode'] == 'textured')
    left, top = (i % 4) * T, (i // 4) * T
    editable_sheet[top:top + T, left:left + T] = edit
    cover_sheet[top:top + T, left:left + T] = any_cov
    views.append({'view': i, 'input': f'views/input-{i}.png', 'mask': f'views/mask-{i}.png',
                  'object_coverage': {'file': f'views/coverage-{i}.png', 'sha256': sha(E / 'views' / f'coverage-{i}.png'), 'channel': 'alpha'},
                  'camera': rec['camera'], 'camera_matrix_world': rec['camera_matrix_world'], 'ortho_scale': rec['ortho_scale'],
                  'crop': {'left': left, 'top': top, 'width': T, 'height': T}})
    stats.append({'view': i, 'coverage_any': int(any_cov.sum()), 'full_coverage': int(full.sum()), 'editable': int(edit.sum()),
                  'semantic_white_raw': int(raw_edit.sum()), 'fringe_protected': int(fringe.sum()),
                  'semantic_uncertain_protected': int(uncertain.sum()), 'editable_nongray_textured': int(nongray.sum())})
solid_sheet.save(E / 'solid.png')
(E / 'views.json').write_text(json.dumps({
    'status': 'FILL_INPUT_PREPARED_NOT_APPROVED_NO_GENERATION',
    'asset_ids': ['croisement03-group-052', 'croisement03-group-053', 'croisement03-group-054', 'croisement03-group-094',
                  'croisement03-group-095', 'croisement03-group-096', 'croisement03-group-097'],
    'source_image': str(source), 'source_sha256': sha(source),
    'model': str(D / 'approved-source-v1/worker.blend'), 'model_sha256': model_sha,
    'geometry_revision': None,
    'geometry_approval': 'MISSING: bank geometry has no recorded user approval; this packet cannot be approved for synthesis until it is.',
    'render_receipt': {'path': str(V / 'renders.json'), 'sha256': sha(V / 'renders.json')},
    'layout': {'width': T * 4, 'height': T * 2}, 'tile_size': [T, T], 'background_rgb': list(NAVY),
    'texture_receiver_object_names': ['Candidate bank 52', 'Candidate bank 53', 'Candidate bank 54'],
    'views': views}, indent=2) + '\n')
guide = np.zeros((T * 2, T * 4, 3), np.uint8)
guide[cover_sheet] = (40, 90, 255)
guide[editable_sheet] = (255, 255, 255)
Image.fromarray(guide).save(E / 'region-guide.png')
src = Image.open(source).convert('RGB')
refs = []
for name, box in [('bank-west-cap-source-reference.png', (150, 166, 282, 262)),
                  ('bank-west-boulders-source-reference.png', (122, 286, 206, 330)),
                  ('bank-east-cheek-source-reference.png', (580, 196, 618, 300))]:
    crop = src.crop(box)
    crop = crop.resize((crop.width * 3, crop.height * 3), Image.NEAREST)
    crop.save(E / name)
    refs.append({'file': name, 'sha256': sha(E / name), 'source': 'material', 'asset_id': 'croisement03-bank-own-observed-source',
                 'source_crop_xyxy': list(box), 'scale': 3,
                 'role': 'Same-object original-art crop of exposed bank stone (approved observed source region); weathered tan/gray stone with moss. Material character and scale reference only.'})
(E / 'packet-stats.json').write_text(json.dumps({'views': stats, 'editable_total': int(editable_sheet.sum())}, indent=2) + '\n')
(E / 'reference-crops.json').write_text(json.dumps(refs, indent=2) + '\n')
print(json.dumps({'sheets': sheet_pins, 'stats': stats, 'editable_total': int(editable_sheet.sum())}, indent=1))
