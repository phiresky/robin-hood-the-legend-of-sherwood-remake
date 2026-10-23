"""Bind the bank 052+053+054 stone response to its approved input and restore protected pixels (CPU).

python3 -I review_generation.py
Adapted from trees_completion_oct23_v2/review_generation.py (same request/response checks). Writes
<work>/restored-v1/generated-restored.png = approved input everywhere outside the editable mask
(alpha 0), raw response inside it, and verifies every protected pixel byte-identical to input.png.
Also counts editable pixels returned as background (navy within 12 levels, the packet background)
or near-black (max RGB <= 15 where the solid reference is lit, max >= 90), per view.
"""
import json, hashlib, base64, io
from pathlib import Path
import numpy as np
from PIL import Image

WT = Path(__file__).resolve().parents[4]
WORK = WT / 'level-editor/work/active/croisement03/recovery-oct12-v1/bank-appearance-oct23-v1'
E = WORK / 'experiment'
NAVY = np.array([16, 32, 51])


def sha(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def rgba(p): return np.array(Image.open(p).convert('RGBA'))


def main():
    g = E / 'generation-short-no-mask-with-lighting-openrouter'
    data = json.loads((g / 'generation.json').read_text()); c = Path(data['cache'])
    req = json.loads((c / 'request.json').read_text()); response = json.loads((c / 'response.json').read_text())
    inp = rgba(E / 'input.png'); raw = rgba(g / 'generated-raw.png'); pres = rgba(g / 'generated-preserved.png')
    solid = rgba(E / 'solid.png'); mask = rgba(E / 'mask.png')[:, :, 3] == 0
    assert inp.shape == raw.shape == pres.shape == solid.shape
    assert data['status'] == response['status'] == 200 and data['provider'] == 'openrouter' and data['model'] == 'openai/gpt-image-2.5-sunburst'
    assert req['parameters']['size'] == f'{inp.shape[1]}x{inp.shape[0]}' and req['parameters']['prompt'] == data['prompt']
    assert req['input_sha256'] == sha(E / 'input.png') == sha(c / 'input.png'); assert req['lighting_sha256'] == sha(E / 'solid.png') == sha(c / 'lighting.png')
    assert sha(E / 'mask.png') == sha(c / 'mask.png'); assert req['mask_sha256'] is None and data['maskSent'] is False
    assert 'auxiliary_references' not in data
    assert np.array_equal(rgba(io.BytesIO(base64.b64decode(response['body']['data'][0]['b64_json']))), raw)
    run = json.loads((WORK / 'generation-run.json').read_text()); assert run['raw_sha256'] == sha(g / 'generated-raw.png')
    # restore: protected <- input, editable <- raw response (alpha 255)
    out = inp.copy(); out[mask, :3] = raw[mask, :3]; out[mask, 3] = 255
    assert np.array_equal(out[~mask], inp[~mask]), 'protected pixel differs'
    assert np.array_equal(out, pres), 'restored sheet differs from the driver preserved sheet'
    dest = WORK / 'restored-v1'; dest.mkdir(exist_ok=False)
    Image.fromarray(out).save(dest / 'generated-restored.png')
    back = rgba(dest / 'generated-restored.png')
    protected_identical = bool(np.array_equal(back[~mask], inp[~mask]))
    assert protected_identical
    H, W = inp.shape[:2]; vw, vh = W // 4, H // 2
    navy = mask & (np.abs(back[:, :, :3].astype(int) - NAVY).max(2) <= 12)
    dark = mask & (back[:, :, :3].max(2) <= 15) & (solid[:, :, :3].max(2) >= 90)
    gray = mask & ((back[:, :, :3].astype(int).max(2) - back[:, :, :3].astype(int).min(2)) <= 4)
    per_view = []
    for v in range(8):
        sl = (slice((v // 4) * vh, (v // 4 + 1) * vh), slice((v % 4) * vw, (v % 4 + 1) * vw))
        per_view.append(dict(view=v, editable=int(mask[sl].sum()), navy_like=int(navy[sl].sum()), near_black_lit=int(dark[sl].sum()),
                             neutral_gray=int(gray[sl].sum())))
    sheet = Image.new('RGBA', (W, H * 2), (16, 32, 51, 255)); sheet.alpha_composite(Image.fromarray(inp), (0, 0)); sheet.alpha_composite(Image.fromarray(back), (0, H))
    sheet.save(dest / 'generation-review-sheet.png')
    paths = [g / 'generation.json', g / 'generated-raw.png', g / 'generated-preserved.png', c / 'request.json', c / 'response.json',
             E / 'input.png', E / 'mask.png', E / 'solid.png', E / 'approval.json', WORK / 'generation-run.json', dest / 'generated-restored.png']
    review = dict(status='PASS dimensions/cache/source protection; visual review recorded separately', dimensions=[W, H],
                  editable_pixels=int(mask.sum()), protected_pixels=int((~mask).sum()), protected_changes=0,
                  protected_identical_to_input=protected_identical, restored_equals_driver_preserved=True,
                  raw_changed_protected_pixels=int((raw[~mask, :3] != inp[~mask, :3]).any(1).sum()),
                  request_inputs_exact=True, raw_response_exact=True, auxiliary_references=None,
                  navy_like_editable=int(navy.sum()), near_black_lit_editable=int(dark.sum()), neutral_gray_editable=int(gray.sum()),
                  per_view=per_view, files={str(p): sha(p) for p in paths})
    (dest / 'generation-review.json').write_text(json.dumps(review, indent=2) + '\n')
    print(json.dumps({k: v for k, v in review.items() if k not in ('files', 'per_view')}), [(p['navy_like'], p['near_black_lit']) for p in per_view])


if __name__ == '__main__':
    main()
