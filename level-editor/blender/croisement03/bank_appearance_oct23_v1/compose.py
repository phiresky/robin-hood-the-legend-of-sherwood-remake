"""Compose appearance sheets and exact-pixel checks for the bank 052/053/054 candidates (CPU).

python3 -I compose.py
Per target (bank, group-052/053/054), 4x2 sheets with view0 (original game camera direction)
top-left on navy: <target>-after8.png (filled candidate), <target>-before8.png (approved neutral,
views-v3), <target>-before-after.png (before row block above after block, labelled).
Exact-pixel check per view: pixels whose semantic pass is black (exact-source atlas texel or pending
texel) with full coverage must be RGBA-identical between the approved render (views-v3) and the
candidate render; changes are allowed only at editable/fringe/edge pixels. The bank view0 is also
compared against a same-job re-render of the approved masters (before-bank-textured-0.png), and a
game-camera figure (before | after | change map) is written.
"""
import json, sys, hashlib
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw

WT = Path(__file__).resolve().parents[4]
L = WT / 'level-editor/work/active/croisement03/recovery-oct12-v1'
FI = L / 'bank-appearance-fill-input-oct23-v1'
WORK = L / 'bank-appearance-oct23-v1'
VER = sys.argv[1] if len(sys.argv) > 1 else 'v1'
R = WORK / f'renders-{VER}'
OUT = WORK / f'sheets-{VER}'
NAVY = (16, 32, 51)


def sha(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def rgba(p): return np.array(Image.open(p).convert('RGBA'))


def navy(a):
    bg = Image.new('RGBA', (a.shape[1], a.shape[0]), NAVY + (255,)); bg.alpha_composite(Image.fromarray(a)); return bg.convert('RGB')


def label(im, text):
    d = ImageDraw.Draw(im); d.rectangle((0, 0, 8 + 7 * len(text), 18), fill=(0, 0, 0)); d.text((4, 3), text, fill=(255, 255, 255)); return im


def main():
    OUT.mkdir(exist_ok=False)
    rec = json.loads((R / 'renders.json').read_text())
    checks = {}
    for target in ('bank', 'group-052', 'group-053', 'group-054'):
        T = 512 if target == 'bank' else 384
        after = Image.new('RGB', (4 * T, 2 * T), NAVY); before = Image.new('RGB', (4 * T, 2 * T), NAVY)
        per = []
        for i in range(8):
            a = rgba(R / target / f'textured-{i}.png'); b = rgba(FI / 'views-v3' / target / f'textured-{i}.png')
            sem = rgba(FI / 'views-v3' / target / f'editable-{i}.png')
            full = (b[..., 3] == 255) & (sem[..., 3] == 255)
            exact = full & (sem[..., :3].max(2) <= 5)
            white = full & (sem[..., :3].min(2) >= 250)
            diff = (a != b).any(-1)
            per.append(dict(view=i, exact_pixels=int(exact.sum()), exact_changed=int((diff & exact).sum()),
                            domain_pixels=int(white.sum()), domain_changed=int((diff & white).sum()),
                            alpha_changed=int((a[..., 3] != b[..., 3]).sum()), other_changed=int((diff & ~exact & ~white).sum())))
            pos = ((i % 4) * T, (i // 4) * T)
            after.paste(navy(a), pos); before.paste(navy(b), pos)
        after.save(OUT / f'{target}-after8.png'); before.save(OUT / f'{target}-before8.png')
        ba = Image.new('RGB', (4 * T, 4 * T + 8), (255, 255, 255))
        ba.paste(label(before.copy(), 'BEFORE approved geometry, unknown surfaces neutral'), (0, 0))
        ba.paste(label(after.copy(), 'AFTER appearance candidate (filled)'), (0, 2 * T + 8))
        ba.save(OUT / f'{target}-before-after.png')
        checks[target] = dict(views=per, exact_changed_total=sum(p['exact_changed'] for p in per), exact_total=sum(p['exact_pixels'] for p in per))
    # game camera: same-job approved re-render vs candidate
    b0 = rgba(R / 'before-bank-textured-0.png'); a0 = rgba(R / 'bank/textured-0.png'); v3 = rgba(FI / 'views-v3/bank/textured-0.png')
    sem = rgba(FI / 'views-v3/bank/editable-0.png'); full = (b0[..., 3] == 255) & (sem[..., 3] == 255)
    exact = full & (sem[..., :3].max(2) <= 5); white = full & (sem[..., :3].min(2) >= 250)
    diff = (a0 != b0).any(-1)
    cmap = np.zeros(a0.shape[:2] + (3,), np.uint8); cmap[:] = NAVY
    cmap[b0[..., 3] > 0] = (70, 70, 70); cmap[exact] = (150, 150, 150)
    cmap[diff & ~exact] = (255, 0, 255); cmap[diff & exact] = (255, 0, 0)
    fig = Image.new('RGB', (3 * 512 + 16, 512), (255, 255, 255))
    fig.paste(label(navy(b0), 'approved (same-job render)'), (0, 0)); fig.paste(label(navy(a0), 'appearance candidate'), (520, 0))
    fig.paste(label(Image.fromarray(cmap), 'grey=exact unchanged, magenta=filled, red=exact changed'), (1040, 0))
    fig.save(OUT / 'game-camera-exact-check.png')
    # 2x zoom of the view0 candidate for detail
    navy(a0).resize((1024, 1024), Image.NEAREST).save(OUT / 'bank-view0-after-zoom2.png')
    checks['game_camera_view0'] = dict(before_reproduces_views_v3=bool(np.array_equal(b0, v3)), exact_pixels=int(exact.sum()),
                                       exact_changed=int((diff & exact).sum()), domain_pixels=int(white.sum()), domain_changed=int((diff & white).sum()),
                                       other_changed=int((diff & ~exact & ~white).sum()))
    checks['files'] = {p.name: sha(p) for p in sorted(OUT.iterdir()) if p.suffix == '.png'}
    (OUT / 'checks.json').write_text(json.dumps(checks, indent=1) + '\n')
    print(json.dumps({k: (v if k == 'game_camera_view0' else {kk: vv for kk, vv in v.items() if kk != 'views'}) for k, v in checks.items() if k != 'files'}))


if __name__ == '__main__':
    main()
