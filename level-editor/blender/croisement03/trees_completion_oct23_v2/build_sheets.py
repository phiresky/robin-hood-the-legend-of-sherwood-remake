"""Round-2 card images (CPU). python3 -I build_sheets.py
Per tree: sheets/treeNN-appearance.png = original game camera crop (native composite frame 0) TOP-LEFT on
a contrasting blue background, then the 8 saved views of the restored wood model (view 0 = original
camera direction), textured as saved; sheets/treeNN-evidence.png = native first-hit comparison
(approved | candidate | changed) and the generation response (input | response) with the erasure
excluded from the bake shown in red.
"""
import json
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw, ImageFont
V2 = Path(__file__).resolve().parents[1]
C3 = Path('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/level-editor/work/active/croisement03')
BG = (32, 84, 168); CELL = 384
COMPOSITE = Image.open(C3 / 'animation-references/composite-frame-0.png').convert('RGBA')
INV = {m['index']: m for m in json.loads((C3 / 'source-inventory.json').read_text())['masks']}
OUT = V2 / 'sheets'; OUT.mkdir(exist_ok=True); font = ImageFont.load_default()


def label(d, xy, text):
    d.rectangle([xy[0], xy[1], xy[0] + 6 * len(text) + 6, xy[1] + 14], fill=(0, 0, 0)); d.text((xy[0] + 3, xy[1] + 2), text, fill=(255, 255, 255), font=font)


def fit(im, w, h):
    s = min(w / im.width, h / im.height); return im.resize((max(1, int(im.width * s)), max(1, int(im.height * s))), Image.NEAREST)


for t in range(2, 10):
    tt = f'{t:02}'; r = V2 / 'renders' / f'tree{tt}'
    if not (r / 'renders.json').exists(): print('skip', tt); continue
    fh = json.loads((V2 / 'trees' / f'tree{tt}' / 'firsthit-filled/firsthit.json').read_text()); b = fh['box']
    crop = COMPOSITE.crop((max(0, b[0] - 30), max(0, b[1] - 10), min(1408, b[2] + 30), min(960, b[3] + 30)))
    sheet = Image.new('RGB', (CELL * 5, CELL * 2), BG); d = ImageDraw.Draw(sheet)
    sheet.paste(fit(crop, CELL - 8, CELL * 2 - 8), (4, 4)); label(d, (4, 4), 'ORIGINAL GAME CAMERA (native frame 0)')
    for v in range(8):
        im = Image.open(r / f'view-{v}-textured.png').convert('RGBA'); x, y = CELL * (1 + v % 4), CELL * (v // 4)
        sheet.paste(im, (x, y), im); label(d, (x + 4, y + 4), f'saved wood view {v}' + (' (original camera dir)' if v == 0 else ''))
    sheet.save(OUT / f'tree{tt}-appearance.png')
    e = V2 / 'trees' / f'tree{tt}' / 'wood-input/packet/experiment'
    inp = Image.open(e / 'input.png').convert('RGBA'); gen = Image.open(e / 'generation-short-no-mask-with-lighting-openrouter/generated-preserved.png').convert('RGBA')
    sup = np.array(Image.open(e / 'bake-v1-generated-support.png'))[..., 3]; mask = np.array(Image.open(e / 'mask.png').convert('RGBA'))[..., 3] == 0
    g = np.array(gen); g[mask & (sup > 0)] = [230, 30, 30, 255]; gen_marked = Image.fromarray(g)
    cmp_ = Image.open(V2 / 'trees' / f'tree{tt}' / 'firsthit-filled/firsthit-comparison.png').convert('RGBA')
    W = 1536; ev = Image.new('RGB', (W, 384 + 768 * 2 // 3 * 2), BG); d = ImageDraw.Draw(ev)
    ev.paste(fit(cmp_, W, 380), (0, 0)); label(d, (4, 4), 'native first hit: approved | candidate (grey = fill domain, not compared) | changed known pixels (magenta) = ' + str(fh['known_changes']))
    ev.paste(fit(inp, W, 512), (0, 384)); label(d, (4, 388), 'approved generation input (8 views)')
    ev.paste(fit(gen_marked, W, 512), (0, 384 + 512)); label(d, (4, 384 + 516), 'response; red = erased-to-background pixels excluded from the bake')
    ev.save(OUT / f'tree{tt}-evidence.png'); print('sheets', tt)
