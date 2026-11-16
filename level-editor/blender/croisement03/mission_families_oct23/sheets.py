#!/usr/bin/env python3
"""Review sheets from a render_review output dir: row 1 = native frame (x4) then textured game camera v0 (TOP-LEFT block),
row 2 = textured orbit v1-v7, row 3 = solid v0-v7. Contrasting blue background. Usage: sheets.py render-dir native.png out.png title"""
import sys
from pathlib import Path
from PIL import Image, ImageDraw
d, nat, out, title = Path(sys.argv[1]), sys.argv[2], sys.argv[3], sys.argv[4]
BG = (36, 52, 150, 255); T = 256
def tile(p):
    im = Image.open(p).convert('RGBA'); im.thumbnail((T, T), Image.NEAREST if im.width < T else Image.LANCZOS)
    if im.width < T and im.height < T:
        k = max(1, min(T // im.width, T // im.height)); im = im.resize((im.width * k, im.height * k), Image.NEAREST)
    return im
import numpy as np
n = np.array(Image.open(nat).convert('RGBA')); r, g, b = n[..., 0].astype(int) >> 3, n[..., 1].astype(int) >> 2, n[..., 2].astype(int) >> 3
n[(((r << 11) | (g << 5) | b) == 0x07C0) | (n[..., 3] < 128), 3] = 0
rows = [[('native C03 frame', Image.fromarray(n)), ('saved model, game camera', d / 'metric-v0.png')] + [(f'textured v{j}', d / f'textured-v{j}.png') for j in (0,)],
        [(f'textured v{j}', d / f'textured-v{j}.png') for j in range(1, 8)],
        [(f'solid v{j}', d / f'solid-v{j}.png') for j in range(8)]]
sheet = Image.new('RGBA', (8 * (T + 8) + 8, 3 * (T + 26) + 30), BG); dr = ImageDraw.Draw(sheet); dr.text((8, 6), title, fill=(255, 255, 255, 255))
for ri, row in enumerate(rows):
    for ci, (lab, p) in enumerate(row):
        im = p if isinstance(p, Image.Image) else Image.open(p)
        im = tile(p) if not isinstance(p, Image.Image) else (lambda i: i.resize((i.width * max(1, T // max(i.size)), i.height * max(1, T // max(i.size))), Image.NEAREST))(im)
        x, y = 8 + ci * (T + 8), 30 + ri * (T + 26)
        sheet.paste(im, (x, y + 14), im); dr.text((x, y), lab, fill=(255, 255, 255, 255))
sheet.save(out)
