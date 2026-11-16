"""Audit frozen nearby assets against each native border-crown mask."""
from pathlib import Path
import hashlib
import json
import sys

import numpy as np
from PIL import Image

WT = Path(__file__).resolve().parents[4]
B = WT / 'level-editor/work/active/croisement03/recovery-oct12-v1'
O = B / 'border-crowns50-53-63-oct26-v1'
sys.path.insert(0, str(WT / 'level-editor/refinement'))
from render_slots import acquire, release


def main():
    out = O / 'nearby-coverage-v1'
    out.mkdir(exist_ok=False)
    context = O / 'canonical-context'
    receipt = json.loads((context / 'root-transfer.json').read_text())
    for path, sha in receipt['files'].items():
        local = context / path.split('/level-editor/library/', 1)[1]
        assert hashlib.sha256(local.read_bytes()).hexdigest() == sha
    acquire(directory=Path('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/level-editor/work/needs-review/lincoln-refinement/render-slots'))
    try:
        sys.path.insert(0, str(B / 'rocks-completion-oct24-v1/tools'))
        import scene_render as sr
        scene = json.loads((B / 'canonical-snapshot-oct25-v2/croisement03.rhlos-map.json').read_text())
        rows = []
        for number in (37, 82):
            aid = f'croisement03-group-{number:03}'
            path = context / f'3d-assets/croisement03/{aid}/model.glb'
            transform = next(p['transform'] for p in scene['placements'] if aid in p['assets'])
            offset = np.array([transform['dx'], transform['dz']/sr.C, transform['dy']/sr.S])
            sr.scene_items = lambda: [(aid, path, offset)]
            image, _, _, _ = sr.render_scene([120,760,450,200])
            Image.fromarray(image).save(out / f'{aid}-native.png')
            pixels = image[...,3] > 0
            overlap = {}
            for mid in (50,53,63):
                mask = np.array(Image.open(O / f'source-proposal-v1/mask{mid}-full-domain.png')) > 0
                overlap[str(mid)] = int((pixels & mask).sum())
            rows.append({'asset': aid, 'model_sha256': hashlib.sha256(path.read_bytes()).hexdigest(),
                         'native_pixels_in_crop': int(pixels.sum()), 'mask_overlap': overlap})
        report = {'status': 'ACTUAL_FROZEN_NEIGHBOR_COVERAGE_AUDIT', 'rows': rows,
                  'scope': 'Only the two transferred nearby baseline candidates; descriptor identities and current scene placement pinned. Any overlap requires visual ownership inspection, not automatic canopy assignment.'}
        (out / 'report.json').write_text(json.dumps(report,indent=2)+'\n')
        print(json.dumps(report,indent=2))
    finally:
        release()


if __name__ == '__main__':
    main()
