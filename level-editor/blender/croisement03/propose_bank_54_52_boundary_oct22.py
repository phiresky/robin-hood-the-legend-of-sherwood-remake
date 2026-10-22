"""Evidence sheet for the proposed 054/052 bank boundary (ownership rule only; no geometry change).

Usage: python3 propose_bank_54_52_boundary_oct22.py <revision dir> <out dir (must not exist)>

Left: original art at the original game camera (x 230-500, rows 230-500, 3x) with descriptor
obstacles 52 and 54 (ground outline dashed, top outline solid), 054's source-camera footprint in
the approved worker (cyan), 052's assigned exact stone (green) and the proposed boundary (magenta).
Right: plan view (game units) of both footprints, their overlap, the 054 walk surface and the
proposed split.
"""
import sys, json, hashlib
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy import ndimage

sys.path.insert(0, str(Path(__file__).resolve().parent))
import revise_bank_geometry_oct21 as v1
from compose_bank_geometry_sheets_oct21 import font, NAVY


def main(rev, out):
    rev, out = Path(rev), Path(out)
    assert not out.exists()
    out.mkdir(parents=True)
    rhp = json.loads(Path('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/level-editor/work/active/croisement03/baseline/Croisement03.rhp.json').read_text())
    lib = Path('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/level-editor/library')
    d54 = json.loads((lib / '3d-assets/croisement03/croisement03-group-054/asset.json').read_text())
    scene = json.loads((lib / 'scenes/croisement03.rhlos-map.json').read_text())
    t54 = next(p['transform'] for p in scene['placements'] if p['assets'][0] == 'croisement03-group-054')
    walk = d54['gameplay']['surfaces'][0]
    wpoly = [(t54['dx'] + x, t54['dy'] + y, h) for (x, y), h in zip(walk['polygon'], walk['height'])]
    src = Image.open(rev.parent.parent / 'baseline/covered.png').convert('RGB')
    owners = np.load(rev / 'checks/cpu-preservation-v1.owners.npy')[0]
    A = rev.parent / 'bank-completion-oct21-v1/approved-source-v1'
    assigned = v1.assigned_pixel_mask(A / 'atlas-layout.json', A / 'exact-native-stone-atlas.png')
    o54 = owners == v1.ALL.index('Candidate bank 54')
    o52 = owners == v1.ALL.index('Candidate bank 52')
    X0, Y0, X1, Y1, sc = 230, 230, 500, 500, 3
    im = np.array(src).astype(float) * 0.55
    im[o52 & assigned] = im[o52 & assigned] * 0.4 + np.array([60, 200, 90]) * 0.6
    edge = o54 & ~ndimage.binary_erosion(o54)
    im[edge] = (0, 230, 255)
    I = Image.fromarray(im.astype(np.uint8)).crop((X0, Y0, X1, Y1)).resize(((X1 - X0) * sc, (Y1 - Y0) * sc), Image.NEAREST)
    dr = ImageDraw.Draw(I)

    def sp(x, y, z=0):
        return ((x - X0) * sc, (y - z - Y0) * sc)

    for k, col in ((52, (255, 220, 0)), (54, (255, 120, 0))):
        pts = rhp['sight_obstacles'][k]['points']
        dr.line([sp(p['x'], p['y'], p['z_top']) for p in pts + pts[:1]], fill=col, width=2)
        g = [sp(p['x'], p['y']) for p in pts + pts[:1]]
        for a, b in zip(g[:-1], g[1:]):
            for s in np.linspace(0, 1, 12)[::2]:
                dr.line([(a[0] + (b[0] - a[0]) * s, a[1] + (b[1] - a[1]) * s),
                         (a[0] + (b[0] - a[0]) * (s + 1 / 12), a[1] + (b[1] - a[1]) * (s + 1 / 12))], fill=col, width=1)
    # proposed boundary: the shared top edge of 52/54 at z 84.4 and 054's walk surface outline
    dr.line([sp(x, y, h) for x, y, h in wpoly + wpoly[:1]], fill=(255, 0, 255), width=2)
    f = font(15)
    dr.text((6, 6), 'yellow = obstacle 52 (solid top, dashed ground); orange = obstacle 54', fill=(255, 255, 255), font=f)
    dr.text((6, 24), 'cyan = 054 source-camera footprint; green = 052 assigned exact stone', fill=(255, 255, 255), font=f)
    dr.text((6, 42), 'magenta = 054 walk surface (proposed 054 top)', fill=(255, 255, 255), font=f)
    # plan view
    pw, ph, ps = 520, 810, 3.0
    P = Image.new('RGB', (pw, ph), NAVY)
    pd = ImageDraw.Draw(P)
    ox, oy = 250, 230

    def pp(x, y):
        return ((x - ox) * ps + 20, (y - oy) * ps + 60)

    p52 = [(p['x'], p['y']) for p in rhp['sight_obstacles'][52]['points']]
    p54 = [(p['x'], p['y']) for p in rhp['sight_obstacles'][54]['points']]
    pd.polygon([pp(*q) for q in p52], outline=(255, 220, 0), width=2)
    pd.polygon([pp(*q) for q in p54], outline=(255, 120, 0), width=2)
    pd.polygon([pp(x, y) for x, y, h in wpoly], outline=(255, 0, 255), width=2)
    from matplotlib.path import Path as MP
    m52, m54 = MP(p52), MP(p54)
    gx, gy = np.meshgrid(np.arange(250, 430, 2.0), np.arange(230, 480, 2.0))
    g = np.c_[gx.ravel(), gy.ravel()]
    ov = m52.contains_points(g) & m54.contains_points(g)
    for x, y in g[ov]:
        pd.point(pp(x, y), fill=(255, 80, 80))
    pd.text((10, 8), 'Plan (game x, y). Red dots: footprint overlap of obstacles 52 and 54', fill=(255, 255, 255), font=f)
    pd.text((10, 28), 'yellow 52, orange 54, magenta 054 walk surface', fill=(255, 255, 255), font=f)
    sheet = Image.new('RGB', (I.width + P.width + 30, max(I.height, P.height) + 20), NAVY)
    sheet.paste(I, (10, 10))
    sheet.paste(P, (I.width + 20, 10))
    sheet.save(out / 'boundary-evidence.png')
    rec = {'overlap_area_game_units2': float(ov.sum() * 4.0),
           'walk_surface_054': {'id': walk['id'], 'height_range': [min(walk['height']), max(walk['height'])]},
           'pixels': {'054_footprint_approved': int(o54.sum()), '052_assigned_in_crop': int((o52 & assigned)[Y0:Y1, X0:X1].sum())},
           'sha256': hashlib.sha256((out / 'boundary-evidence.png').read_bytes()).hexdigest()}
    (out / 'boundary-evidence.json').write_text(json.dumps(rec, indent=1) + '\n')
    print(json.dumps(rec))


if __name__ == '__main__':
    main(*sys.argv[1:3])
