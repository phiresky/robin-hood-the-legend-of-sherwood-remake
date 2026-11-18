"""Test necessary source-camera constraints for a fixed panel/receiver hinge."""
import hashlib
import json
import numpy as np
from PIL import Image, ImageDraw
from scipy.optimize import lsq_linear
from scipy.spatial.transform import Rotation
from cart_motion_glb_survey import OUT, LIB, load
from cart_panel_source_occlusion import BASIS


def main():
    root = OUT / 'south-cart'
    panel_path = root / 'window-panel-motion-early-v2/manifest.json'
    receiver_path = root / 'receiver-early-trajectory-candidate-v1/manifest.json'
    panel = json.loads(panel_path.read_text())
    receiver = json.loads(receiver_path.read_text())
    scope = json.loads((OUT / 'inputs/cart-scoped-inputs.json').read_text())['rows'][0]
    meshes = {n: (v, f) for n, v, f in load(scope['family']['physical']['applied'][0])}
    vertices = meshes['Broken cabin panel'][0]
    origin = vertices.mean(0)
    lo, hi = vertices.min(0) - origin, vertices.max(0) - origin
    matrices = {}
    for pk in panel['keys']:
        frame = pk['native_frame']
        matches = [k for k in receiver['keys'] if k['native_frame'] == frame]
        if not matches:
            continue
        rk = matches[0]
        pr, rr = Rotation.from_quat(pk['rotation']), Rotation.from_quat(rk['rotation'])
        a = BASIS[:2] @ (pr.as_matrix() - rr.as_matrix())
        b = BASIS[:2] @ (pr.apply(origin - panel['pivot']) + pk['translation']
                        - rr.apply(origin - receiver['pivot']) - rk['translation'])
        matrices[frame] = a, b
    rows = []
    for name, first, last in [('early', 73, 87), ('rest', 88, 99), ('all', 73, 99)]:
        frames = [f for f in sorted(matrices) if first <= f <= last]
        a = np.vstack([matrices[f][0] for f in frames])
        b = np.concatenate([matrices[f][1] for f in frames])
        bounded = lsq_linear(a, -b, bounds=(lo, hi), tol=1e-12)
        unbounded = np.linalg.lstsq(a, -b, rcond=None)[0]
        fits = {}
        for label, x in [('panel_bounds', bounded.x), ('unbounded', unbounded)]:
            errors = np.linalg.norm((a @ x + b).reshape(-1, 2), axis=1)
            fits[label] = dict(world_point=(origin + x).tolist(), rms_pixels=float(np.sqrt(np.mean(errors ** 2))),
                               maximum_pixels=float(errors.max()), per_frame=[dict(native_frame=f, gap_pixels=float(e)) for f, e in zip(frames, errors)])
        rows.append(dict(interval=name, first=first, last=last, matrix_singular_values=np.linalg.svd(a, compute_uv=False).tolist(), fits=fits))
    dest = root / 'projected-hinge-feasibility-v3'
    dest.mkdir(exist_ok=False)
    result = dict(status='PRIVATE necessary projected fixed-hinge test; no model edits',
                  inputs=[dict(path=str(p.relative_to(OUT)), sha256=hashlib.sha256(p.read_bytes()).hexdigest()) for p in (panel_path, receiver_path)],
                  model_sha256=scope['family']['physical']['applied'][0]['model_sha256'],
                  panel_bounds=[vertices.min(0).tolist(), vertices.max(0).tolist()], rows=rows,
                  limits=['A common point must remain coincident in screen projection for a physical fixed hinge to exist.',
                          'Independent source-ray translations cannot change these projected residuals.',
                          'Passing is necessary, not sufficient: no hinge axis, surface contact, collision, or source identity is established.',
                          'These trajectories are photometric hypotheses, not independently measured physical truth.',
                          'A failed fit rejects the pair as an exact fixed hinge; it does not establish detached motion or authorize geometry.'])
    contract = json.loads((LIB / scope['contract']['path']).read_text())
    owner = next(o for o in contract['native']['elements'] if o['id'] == 'target31')
    point = np.array(rows[0]['fits']['panel_bounds']['world_point'])
    selected = [73, 75, 78, 81, 84, 87]
    box = np.array([1000, 780, 1160, 970])
    scale = 3
    width, height = (box[2:] - box[:2]) * scale
    sheet = Image.new('RGB', (width * 3, (height + 24) * 2), (18, 27, 43))
    for index, frame in enumerate(selected):
        source = owner['frames'][frame]
        path = LIB / source['path']
        assert hashlib.sha256(path.read_bytes()).hexdigest() == source['sha256']
        image = Image.open(path).convert('RGBA')
        canvas = Image.new('RGBA', (1792, 1152))
        canvas.alpha_composite(image, tuple(np.array(owner['display_position']) + source['offset']))
        crop = canvas.crop(tuple(box)).resize((width, height), Image.Resampling.NEAREST)
        bg = Image.new('RGB', (width, height), (18, 27, 43))
        bg.paste(crop, mask=crop.getchannel('A'))
        draw = ImageDraw.Draw(bg)
        uv = []
        for trajectory, color in [(panel, (60, 255, 150)), (receiver, (255, 80, 100))]:
            key = next(k for k in trajectory['keys'] if k['native_frame'] == frame)
            moved = Rotation.from_quat(key['rotation']).apply(point - trajectory['pivot']) + key['translation']
            xy = ((BASIS[:2] @ moved) - box[:2]) * scale
            uv.append(xy)
            draw.ellipse((xy[0] - 4, xy[1] - 4, xy[0] + 4, xy[1] + 4), outline=color, width=2)
        draw.line([tuple(x) for x in uv], fill=(255, 230, 50), width=2)
        x, y = index % 3 * width, index // 3 * (height + 24)
        sheet.paste(bg, (x, y + 24))
        ImageDraw.Draw(sheet).text((x + 4, y + 4), f'Native {frame}; green panel / red receiver hinge point', fill='white')
    sheet.save(dest / 'source-hinge-gaps.png')
    result['self_review_image'] = 'source-hinge-gaps.png'
    (dest / 'report.json').write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps([dict(interval=r['interval'], fits={k: {p:v for p,v in f.items() if p!='per_frame'} for k,f in r['fits'].items()}) for r in rows], indent=2))


if __name__ == '__main__':
    main()
