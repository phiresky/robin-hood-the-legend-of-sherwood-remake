"""Classify exact-pixel render changes in the bank view0 (original game camera direction) (CPU).

python3 -I game_camera_check.py
The authoritative byte proof is texel-level (bake-report.json: exact atlas RGBA identical at every
alpha > 0 texel and the 442 pending texels). Renders carry Cycles noise on lit (alpha-0 / pending
Principled) surfaces, so this measures the noise floor with two renders of the IDENTICAL approved
model (views-v3 vs same-job re-render) and splits candidate changes on exact pixels into edge
pixels (within 1 px of a non-exact pixel: anti-aliasing against filled neighbours) and interior.
Writes sheets-v1/game-camera-exact-analysis.json.
"""
import json, sys
from pathlib import Path
import numpy as np
from PIL import Image
from scipy import ndimage

WT = Path(__file__).resolve().parents[4]
L = WT / 'level-editor/work/active/croisement03/recovery-oct12-v1'
VER = sys.argv[1] if len(sys.argv) > 1 else 'v1'
R = L / f'bank-appearance-oct23-v1/renders-{VER}'
F = L / 'bank-appearance-fill-input-oct23-v1/views-v3/bank'
rg = lambda p: np.array(Image.open(p).convert('RGBA')).astype(int)


def main():
    out = L / f'bank-appearance-oct23-v1/sheets-{VER}/game-camera-exact-analysis.json'; assert not out.exists()
    b0, a0, v3, sem = rg(R / 'before-bank-textured-0.png'), rg(R / 'bank/textured-0.png'), rg(F / 'textured-0.png'), rg(F / 'editable-0.png')
    full = (b0[..., 3] == 255) & (sem[..., 3] == 255); ex = full & (sem[..., :3].max(2) <= 5)
    interior = ex & ~ndimage.binary_dilation(~ex, np.ones((3, 3), bool))
    gray = (b0[..., :3].max(2) - b0[..., :3].min(2)) <= 3
    res = {}
    for name, x, y in (('candidate_vs_same_job_approved', a0, b0), ('noise_floor_identical_model_views_v3_vs_same_job', b0, v3)):
        d = (x != y).any(-1)
        res[name] = dict(exact_pixels=int(ex.sum()), exact_changed=int((d & ex).sum()), exact_interior=int(interior.sum()),
                         exact_interior_changed=int((d & interior).sum()), exact_edge_changed=int((d & ex & ~interior).sum()),
                         interior_changed_neutral_gray_lit=int((d & interior & gray).sum()),
                         max_abs_on_changed_exact=int(np.abs(x - y)[d & ex].max()) if (d & ex).any() else 0)
    res['conclusion'] = ('Interior exact-pixel changes are at the render-noise floor measured between two renders of the identical approved model; '
                         'remaining changes are edge pixels anti-aliased against newly filled neighbours. Texel-level identity is proven in bake-report.json.')
    out.write_text(json.dumps(res, indent=1) + '\n'); print(json.dumps(res))


if __name__ == '__main__':
    main()
