"""Compose review sheets for the bank geometry revision (PIL only).

Usage: python3 compose_bank_geometry_sheets_oct21.py <renders dir> <revision dir> <stage dir> <out dir> [checks dir]

Per target: candidate 8-view SOLID sheet (4x2, view0 = original game camera, top-left, navy
background) and a before/after sheet (approved row block above candidate block, identical
cameras). Also the original-camera comparison: original art | candidate textured (gray =
unclassified) | candidate solid | per-pixel preservation map of the 34755 assigned pixels.
"""
import sys, json
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw, ImageFont

NAVY = (14, 30, 56)


def font(size):
    for p in ['/usr/share/fonts/TTF/DejaVuSans.ttf', '/usr/share/fonts/dejavu/DejaVuSans.ttf',
              '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf']:
        if Path(p).exists():
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


def on_navy(path):
    im = Image.open(path).convert('RGBA')
    bg = Image.new('RGBA', im.size, NAVY + (255,))
    return Image.alpha_composite(bg, im).convert('RGB')


def grid(paths, labels, title):
    tiles = [on_navy(p) for p in paths]
    w, h = tiles[0].size
    pad, head = 6, 34
    sheet = Image.new('RGB', (4 * w + 5 * pad, 2 * (h + 22) + 3 * pad + head), NAVY)
    d = ImageDraw.Draw(sheet)
    d.text((pad, 8), title, fill=(235, 235, 235), font=font(18))
    for i, (t, lab) in enumerate(zip(tiles, labels)):
        x = pad + (i % 4) * (w + pad)
        y = head + pad + (i // 4) * (h + 22 + pad)
        d.text((x + 2, y), lab, fill=(200, 210, 230), font=font(14))
        sheet.paste(t, (x, y + 20))
    return sheet


def main(renders, rev, stage, out, checks=None):
    renders, rev, out = Path(renders), Path(rev), Path(out)
    checks = Path(checks) if checks else rev / 'checks'
    out.mkdir(parents=True, exist_ok=False)
    frames = json.loads((renders / 'candidate/renders.json').read_text())['records']
    targets = sorted({f['target'] for f in frames if not f['key'].startswith('native')})
    labels = ['view0 ORIGINAL GAME CAMERA'] + [f'view{i}' for i in range(1, 8)]
    made = {}
    for t in targets:
        cand = [renders / 'candidate' / f'{t}-view{i}.png' for i in range(8)]
        appr = [renders / 'approved' / f'{t}-view{i}.png' for i in range(8)]
        g = grid(cand, labels, f'{t} geometry candidate - SOLID, 8 views (view0 = original game camera, top-left)')
        g.save(out / f'{t}-candidate-solid8.png')
        a = grid(appr, labels, f'{t} BEFORE: approved-source worker (geometry held) - SOLID, same cameras')
        b = grid(cand, labels, f'{t} AFTER: geometry candidate - SOLID, same cameras')
        ba = Image.new('RGB', (a.width, a.height + b.height + 8), (235, 235, 235))
        ba.paste(a, (0, 0))
        ba.paste(b, (0, a.height + 8))
        ba.save(out / f'{t}-before-after-solid.png')
        made[t] = [f'{t}-candidate-solid8.png', f'{t}-before-after-solid.png']
    # original game camera comparison
    crop = json.loads((renders / 'candidate/renders.json').read_text())['records'][-1]['native_crop']
    x0, y0, x1, y1 = crop
    src = Image.open(rev.parent.parent / 'baseline/covered.png').convert('RGB').crop((x0, y0, x1, y1))
    tex = on_navy(renders / 'candidate/native-textured.png')
    sol = on_navy(renders / 'candidate/native-solid.png')
    atex = on_navy(renders / 'approved/native-textured.png')
    asol = on_navy(renders / 'approved/native-solid.png')
    owners = np.load(next(checks.glob('cpu-preservation-*.owners.npy')))
    pres = json.loads(next(p for p in checks.glob('cpu-preservation-*.json') if not p.name.endswith('.log')).read_text())
    w, h = src.size
    pm = np.zeros((h, w, 3), np.uint8)
    pm[:] = NAVY
    ob, oc = owners[0][y0:y1, x0:x1], owners[1][y0:y1, x0:x1]
    pm[(oc >= 0)] = (70, 70, 70)
    A = rev.parent / 'bank-completion-oct21-v1/approved-source-v1'
    lay = json.loads((A / 'atlas-layout.json').read_text())
    atl = np.array(Image.open(A / 'exact-native-stone-atlas.png').convert('RGBA'))
    asg = np.zeros((960, 1408), bool)
    for t in lay['tiles']:
        blk = atl[t['ay']:t['ay'] + t['h'], t['ax']:t['ax'] + t['w']]
        ys, xs = np.nonzero(blk[:, :, 3] > 0)
        asg[t['t'] + ys, t['l'] + xs] = True
    asg = asg[y0:y1, x0:x1]
    pm[asg] = (60, 210, 90)
    for x, y, *_ in pres['counts']['assigned_first_hit_restored_to_owning_face']:
        pm[y - y0, x - x0] = (80, 160, 255)
    for x, y, *_ in pres['counts']['assigned_first_hit_differences']:
        pm[y - y0, x - x0] = (255, 40, 40)
    pmi = Image.fromarray(pm)
    cells = [(src, 'Original art (original game camera)'), (atex, 'BEFORE approved worker, textured'),
             (tex, 'AFTER candidate, textured (gray = unclassified)'), (asol, 'BEFORE solid'), (sol, 'AFTER solid'),
             (pmi, 'Assigned 34755 px: green identical first hit, blue restored, red changed')]
    cw, ch = w, h
    sheet = Image.new('RGB', (3 * cw + 4 * 6, 2 * (ch + 24) + 3 * 6 + 30), NAVY)
    d = ImageDraw.Draw(sheet)
    d.text((6, 6), 'Original game camera, 1 source pixel = 1 render pixel (all seven bank groups)', fill=(235, 235, 235), font=font(18))
    for i, (im, lab) in enumerate(cells):
        x = 6 + (i % 3) * (cw + 6)
        y = 36 + (i // 3) * (ch + 30)
        d.text((x, y), lab, fill=(200, 210, 230), font=font(14))
        sheet.paste(im, (x, y + 20))
    sheet.save(out / 'original-camera-preservation.png')
    made['native'] = ['original-camera-preservation.png']
    (out / 'sheets.json').write_text(json.dumps(made, indent=1) + '\n')


if __name__ == '__main__':
    main(*sys.argv[1:6])
