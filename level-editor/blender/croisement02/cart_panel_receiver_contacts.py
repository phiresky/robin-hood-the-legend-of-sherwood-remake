"""Locate potential panel/receiver contact defects without conflating convex hulls with surfaces."""
import hashlib
import json
import numpy as np
from scipy.optimize import linprog
from scipy.spatial import ConvexHull
from scipy.spatial.transform import Rotation
from cart_motion_glb_survey import OUT, load


def main():
    root = OUT / 'south-cart'
    panel = json.loads((root / 'window-panel-motion-early-v2/manifest.json').read_text())
    receiver = json.loads((root / 'receiver-subframe-support-v3/manifest.json').read_text())
    scope = json.loads((OUT / 'inputs/cart-scoped-inputs.json').read_text())['rows'][0]
    objects = dict((n, v) for n, v, _ in load(scope['family']['physical']['applied'][0]))
    source_hulls = {name: ConvexHull(vertices) for name, vertices in objects.items()
                    if name in panel['parts'] + receiver['parts']}
    rows = []
    for pk in panel['keys']:
        rk = next(k for k in receiver['keys'] if k['native_frame'] == pk['native_frame'])
        transformed = {}
        for manifest, key in [(panel, pk), (receiver, rk)]:
            rot = Rotation.from_quat(key['rotation'])
            for name in manifest['parts']:
                vertices = objects[name][source_hulls[name].vertices]
                transformed[name] = rot.apply(vertices - manifest['pivot']) + key['translation']
        for pname in panel['parts']:
            pv = transformed[pname]
            ph = ConvexHull(pv)
            for rname in receiver['parts']:
                rv = transformed[rname]
                if np.any(pv.max(0) < rv.min(0)) or np.any(rv.max(0) < pv.min(0)):
                    continue
                rh = ConvexHull(rv)
                eq = np.concatenate([ph.equations, rh.equations])
                result = linprog([0, 0, 0, -1], A_ub=np.c_[eq[:, :3], np.ones(len(eq))],
                                 b_ub=-eq[:, 3], bounds=[(None,None)]*3+[(0,None)], method='highs',
                                 options={'threads': 1})
                if result.success and result.x[3] > .005:
                    rows.append(dict(native_frame=pk['native_frame'], panel=pname, receiver=rname,
                                     intersection_insphere_radius=float(result.x[3]), location=result.x[:3].tolist()))
    report = dict(status='Convex contact diagnostic; exact mesh overlap not established',
                  panel_sha256=panel['model_sha256'], receiver_sha256=receiver['model_sha256'],
                  frame_count=len(panel['keys']), contacts=rows,
                  limitations=['Convex hulls fill wheel gaps and window openings; inspect flagged pairs before altering geometry.',
                               'This probes native key poses only and does not certify nonintersecting surfaces.'])
    dest=root/'panel-receiver-contact-v1'; dest.mkdir(exist_ok=False)
    (dest/'report.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps({'pair_samples':len(rows),'largest':sorted(rows,key=lambda x:x['intersection_insphere_radius'],reverse=True)[:12]},indent=2))

if __name__ == '__main__':
    main()
