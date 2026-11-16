"""Card images (CPU only). python3 -I build_sheets.py
Per tree: sheet-domain.png / sheet-textured.png = original game camera crop (composite frame 0 of the
native map, i.e. what the player sees) TOP-LEFT on a contrasting blue background, the tree's native
bark-sample proposal below it, then the 8 saved-model views (view 0 = original camera direction).
Per native canopy animation: frames 0/4/9 composited onto the static map at their native position,
plus an owner-overlap image (animation union outline + overlapped wood masks).
"""
import json
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw, ImageFont

TC = Path(__file__).resolve().parents[1]
ROOT = Path('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood')
C3 = ROOT / 'level-editor/work/active/croisement03'
R2 = C3 / 'restart2'
BG = (32, 84, 168)
CELL = 384
COMPOSITE = Image.open(C3 / 'animation-references/composite-frame-0.png').convert('RGBA')
STATIC = Image.open(C3 / 'baseline/covered.png').convert('RGBA')
INV = {m['index']: m for m in json.loads((C3 / 'source-inventory.json').read_text())['masks']}
OUT = TC / 'sheets'
OUT.mkdir(exist_ok=True)
font = ImageFont.load_default()
TREES = {'tree02': (2, 'tree02-bark-proposal-v1'), 'tree03': (3, 'tree03-bark-proposal-v1'), 'tree04': (4, 'tree04-bark-proposal-v1'),
         'tree05': (5, 'tree05-bark-proposal-v2'), 'tree06': (6, 'tree06-bark-proposal-v3'), 'tree07': (7, 'tree07-bark-proposal-v1'),
         'tree08': (8, 'tree08-bark-proposal-v1'), 'tree09': (9, 'tree09-bark-proposal-v1')}


def mask_full(i):
    b = INV[i]['box']
    a = np.array(Image.open(C3 / f'baseline/masks/{i:06d}.png').convert('L')) > 0
    full = np.zeros((960, 1408), bool)
    full[b[1]:b[1] + b[3], b[0]:b[0] + b[2]] = a[:b[3], :b[2]]
    return full


def fit(im, w, h):
    s = min(w / im.width, h / im.height)
    return im.resize((max(1, int(im.width * s)), max(1, int(im.height * s))), Image.NEAREST)


def label(d, xy, text):
    d.rectangle([xy[0], xy[1], xy[0] + 6 * len(text) + 6, xy[1] + 14], fill=(0, 0, 0))
    d.text((xy[0] + 3, xy[1] + 2), text, fill=(255, 255, 255), font=font)


def native_crop(box, margin=40, src=COMPOSITE):
    x0, y0 = max(0, box[0] - margin), max(0, box[1] - margin)
    x1, y1 = min(1408, box[0] + box[2] + margin), min(960, box[1] + box[3] + margin)
    return src.crop((x0, y0, x1, y1)), (x0, y0)


def tree_sheets():
    for t, (mask, prop) in TREES.items():
        r = TC / 'renders' / t
        if not (r / 'stats.json').exists():
            print('skip (no renders)', t)
            continue
        box = INV[mask]['box']
        crop, (ox, oy) = native_crop(box)
        bark = np.array(Image.open(R2 / prop / 'proposed-bark.png').convert('L'))
        # proposed-bark.png is map-sized or crop-sized; place it over the static crop in magenta for the sample view.
        static, _ = native_crop(box, src=STATIC)
        marked = static.copy()
        if bark.shape[:2] == (960, 1408):
            sel = bark[oy:oy + static.height, ox:ox + static.width] > 0
        else:
            sel = None
        if sel is not None:
            arr = np.array(marked)
            arr[sel] = (255, 0, 255, 255)
            marked = Image.fromarray(arr)
        for mode in ('domain', 'textured'):
            sheet = Image.new('RGB', (CELL * 5, CELL * 2), BG)
            d = ImageDraw.Draw(sheet)
            sheet.paste(fit(crop, CELL - 8, CELL - 8), (4, 4))
            label(d, (4, 4), 'ORIGINAL GAME CAMERA (native frame 0)')
            sheet.paste(fit(marked, CELL - 8, CELL - 8), (4, CELL + 4))
            label(d, (4, CELL + 4), 'native bark samples (magenta)' if sel is not None else 'static native (no map-sized proposal)')
            for v in range(8):
                im = Image.open(r / f'view-{v}-{mode}.png').convert('RGBA')
                x, y = CELL * (1 + v % 4), CELL * (v // 4)
                sheet.paste(im, (x, y), im)
                label(d, (x + 4, y + 4), f'saved model view {v}' + (' (original camera dir)' if v == 0 else ''))
            sheet.save(OUT / f'{t}-{mode}.png')
        print('sheets', t)


def anim_sheets():
    man = json.loads((C3 / 'animation-references/manifest.json').read_text())
    owners = {'Arbre01': [25], 'Arbre02': [19, 21], 'Arbre03': [22, 26, 23, 24], 'Arbre04': [20], 'Arbre07': [4, 5, 3, 7, 6],
              'Arbre08': [3, 1, 4, 0, 2], 'Arbre09': [46, 47, 48]}
    for a in man['animations']:
        name = a['profile'].split(' - ')[1]
        if name not in owners:
            continue
        frames = a['frames']
        xs = [f['bbox'][0] for f in frames]; ys = [f['bbox'][1] for f in frames]
        x2 = [f['bbox'][0] + f['bbox'][2] for f in frames]; y2 = [f['bbox'][1] + f['bbox'][3] for f in frames]
        box = [min(xs), min(ys), max(x2) - min(xs), max(y2) - min(ys)]
        picks = sorted({0, min(4, len(frames) - 1), min(9, len(frames) - 1)})
        sheet = Image.new('RGB', (CELL * 4, CELL), BG)
        d = ImageDraw.Draw(sheet)
        union = np.zeros((960, 1408), bool)
        for f in frames:
            im = Image.open(str(f['image']).replace('croisement03-refinement', 'active/croisement03')).convert('RGBA')
            x, y, w, h = f['bbox']
            al = np.array(im)[..., 3] > 0
            hh, ww = min(h, 960 - y), min(w, 1408 - x)
            union[y:y + hh, x:x + ww] |= al[:hh, :ww]
        for k, fi in enumerate(picks):
            f = frames[fi]
            base, (ox, oy) = native_crop(box, 30, src=STATIC)
            im = Image.open(str(f['image']).replace('croisement03-refinement', 'active/croisement03')).convert('RGBA')
            base.alpha_composite(im, (f['bbox'][0] - ox, f['bbox'][1] - oy))
            sheet.paste(fit(base, CELL - 8, CELL - 8), (CELL * k + 4, 4))
            label(d, (CELL * k + 4, 4), ('ORIGINAL GAME CAMERA ' if k == 0 else '') + f'frame {fi}/{len(frames) - 1}')
        base, (ox, oy) = native_crop(box, 30, src=STATIC)
        arr = np.array(base).astype(float)
        colors = [(255, 0, 255), (0, 255, 255), (255, 255, 0), (255, 128, 0), (0, 255, 0)]
        for ci, m in enumerate(owners[name]):
            mm = mask_full(m)[oy:oy + base.height, ox:ox + base.width]
            arr[mm, :3] = arr[mm, :3] * .3 + np.array(colors[ci % 5]) * .7
        uu = union[oy:oy + base.height, ox:ox + base.width]
        edge = uu & ~(np.roll(uu, 1, 0) & np.roll(uu, -1, 0) & np.roll(uu, 1, 1) & np.roll(uu, -1, 1))
        arr[edge, :3] = (255, 255, 255)
        ov = Image.fromarray(arr.astype(np.uint8))
        sheet.paste(fit(ov, CELL - 8, CELL - 8), (CELL * 3 + 4, 4))
        label(d, (CELL * 3 + 4, 4), 'white=animation union; colour=owner masks ' + ','.join(map(str, owners[name])))
        sheet.save(OUT / f'anim-{name}.png')
        print('anim', name, len(frames))


tree_sheets()
anim_sheets()
