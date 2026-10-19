"""Reject window-only clearance claims using reciprocal full-panel surface tests.

This diagnostic changes no model or motion. Camera-ray offsets are hypotheses,
not approved corrections, and zero crossings alone do not prove separation.
"""
import json
import numpy as np
from scipy.spatial.transform import Rotation
from cart_motion_glb_survey import OUT, load, SIN, COS
from cart_panel_receiver_surface_contact import crossings


def main():
    root = OUT / 'south-cart'
    p = json.loads((root / 'window-panel-motion-early-v2/manifest.json').read_text())
    r = json.loads((root / 'receiver-subframe-support-v3/manifest.json').read_text())
    scope = json.loads((OUT / 'inputs/cart-scoped-inputs.json').read_text())['rows'][0]
    objects = {n: (v, f) for n, v, f in load(scope['family']['physical']['applied'][0])}
    rows = []
    direction = np.array([0, SIN, COS])
    for frame, shift in [(75, 8), (78, 16), (99, 0)]:
        transformed = {}
        for manifest in [p, r]:
            key = next(k for k in manifest['keys'] if k['native_frame'] == frame)
            for name in manifest['parts']:
                v, f = objects[name]
                transformed[name] = (Rotation.from_quat(key['rotation']).apply(v - manifest['pivot']) + key['translation'], f)
        b, bf = transformed['Tipped barrel canopy shell']
        for name in ['Broken cabin panel', 'Physical window frame', 'Window crossbar 0', 'Window crossbar 1']:
            original, af = transformed[name]
            a = original + direction * shift
            source_drift = max(float(np.abs(a[:, 0] - original[:, 0]).max()), float(np.abs((a[:, 2] - original[:, 2]) * SIN - (a[:, 1] - original[:, 1]) * COS).max()))
            assert source_drift < 1e-10
            row = dict(native_frame=frame, camera_ray_shift=shift, panel=name, source_projection_max_drift=source_drift,
                       panel_edges=crossings(a, af, b, bf), shell_edges=crossings(b, bf, a, af))
            rows.append(row)
            print(frame, shift, name, row['panel_edges']['strict_edge_triangle_crossings'], row['shell_edges']['strict_edge_triangle_crossings'], flush=True)
    dest = root / 'panel-camera-depth-surface-probe-v2'
    dest.mkdir(exist_ok=False)
    (dest / 'report.json').write_text(json.dumps(dict(status='PRIVATE DIAGNOSTIC; no geometry or motion changed', panel_sha256=p['model_sha256'], receiver_sha256=r['model_sha256'], rows=rows,
        limits=['Tests selected panel/canopy pairs at three frames only.', 'Strict crossings exclude coplanar contact and cannot detect complete containment.', 'Offsets preserve projected positions, not visibility; source occlusion and saved-model shape review remain necessary.', 'Frame99 is unchanged approved endpoint diagnostic, not an authorized edit.']), indent=2) + '\n')


if __name__ == '__main__':
    main()
