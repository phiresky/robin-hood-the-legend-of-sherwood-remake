"""Bind each Tree02-09 bark response to its approved input (CPU; no synthesis, no canonical writes).

Adapted from restart2_review_generated_hub_replies.py (same request/response/protection checks).
Adds: editable pixels returned near background black (max RGB < 24, the packet background is
black), per view, and a review sheet (input | generated) for visual inspection.
python3 -I review_generation.py <tree 2..9>
"""
import sys, json, hashlib, base64, io
from pathlib import Path
import numpy as np
from PIL import Image
V2 = Path(__file__).resolve().parents[1]


def sha(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def rgba(p): return np.array(Image.open(p).convert('RGBA'))


def main(t):
    e = V2 / 'trees' / f'tree{t:02}' / 'wood-input/packet/experiment'; g = e / 'generation-short-no-mask-with-lighting-openrouter'
    data = json.loads((g / 'generation.json').read_text()); c = Path(data['cache'])
    req = json.loads((c / 'request.json').read_text()); response = json.loads((c / 'response.json').read_text())
    inp = rgba(e / 'input.png'); raw = rgba(g / 'generated-raw.png'); out = rgba(g / 'generated-preserved.png'); mask = rgba(e / 'mask.png')[:, :, 3] == 0
    assert inp.shape == raw.shape == out.shape
    assert data['status'] == response['status'] == 200 and data['provider'] == 'openrouter' and data['model'] == 'openai/gpt-image-2.5-sunburst'
    assert req['parameters']['size'] == f'{inp.shape[1]}x{inp.shape[0]}' and req['parameters']['prompt'] == data['prompt']
    assert req['input_sha256'] == sha(e / 'input.png') == sha(c / 'input.png'); assert req['lighting_sha256'] == sha(e / 'solid.png') == sha(c / 'lighting.png')
    assert sha(e / 'mask.png') == sha(c / 'mask.png'); assert req['mask_sha256'] is None and data['maskSent'] is False
    assert 'auxiliary_references' not in data, 'Auxiliary references were not approved'
    assert np.array_equal(rgba(io.BytesIO(base64.b64decode(response['body']['data'][0]['b64_json']))), raw)
    assert np.array_equal(out[~mask], inp[~mask]) and np.array_equal(out[mask], raw[mask]); assert np.array_equal(out[:, :, 3], inp[:, :, 3])
    H, W = inp.shape[:2]; vw, vh = W // 4, H // 2
    dark = mask & (out[:, :, :3].max(axis=2) < 24)
    per_view = []
    for v in range(8):
        sl = (slice((v // 4) * vh, (v // 4 + 1) * vh), slice((v % 4) * vw, (v % 4 + 1) * vw))
        m = mask[sl]; d = dark[sl]
        per_view.append(dict(view=v, editable=int(m.sum()), near_black=int(d.sum()), fraction=round(float(d.sum() / max(1, m.sum())), 4)))
    sheet = Image.new('RGBA', (W, H * 2), (32, 84, 168, 255)); sheet.alpha_composite(Image.fromarray(inp), (0, 0)); sheet.alpha_composite(Image.fromarray(out), (0, H))
    sheet.save(e.parent / 'generation-review-sheet.png')
    paths = [g / 'generation.json', g / 'generated-raw.png', g / 'generated-preserved.png', c / 'request.json', c / 'response.json', e / 'input.png', e / 'mask.png', e / 'solid.png']
    review = dict(status='PASS dimensions/cache/source protection; visual review recorded separately', dimensions=[W, H], filled_pixels=int(mask.sum()), protected_changes=0,
                  request_inputs_exact=True, raw_response_exact=True, auxiliary_references=None, near_black_editable=int(dark.sum()),
                  near_black_fraction=round(float(dark.sum() / max(1, mask.sum())), 4), per_view=per_view, files={str(p): sha(p) for p in paths})
    dest = e.parent / 'generation-review.json'; assert not dest.exists(), 'Never overwrite reviewed evidence'
    dest.write_text(json.dumps(review, indent=2) + '\n')
    print(t, review['filled_pixels'], review['near_black_fraction'], [pv['fraction'] for pv in per_view])


if __name__ == '__main__':
    main(int(sys.argv[1]))
