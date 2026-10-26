"""Freeze the observed border foliage and a disclosed, reviewable overlap hypothesis."""
from pathlib import Path
import hashlib
import json

import numpy as np
from PIL import Image

WT = Path(__file__).resolve().parents[4]
B = WT / 'level-editor/work/active/croisement03/recovery-oct12-v1'
D = B / 'rock068-repair-oct25-v1'
O = B / 'border-crowns50-53-63-oct26-v1/source-proposal-v1'


def main():
    O.mkdir(exist_ok=False)
    source_path = D / 'root-mask50-full-context-v1/original-context.png'
    source = np.array(Image.open(source_path).convert('RGB'))
    assert source.shape == (200, 450, 3)
    context_path = D / 'root-native-mask-context-v1/context.json'
    context = json.loads(context_path.read_text())
    masks = {}
    pins = {}
    for path in (source_path, context_path):
        pins[str(path)] = hashlib.sha256(path.read_bytes()).hexdigest()
    for mid in (50, 53, 63):
        row = next(r for r in context['masks'] if r['index'] == mid)
        path = D / 'root-native-mask-context-v1/masks' / row['png']
        pins[str(path)] = hashlib.sha256(path.read_bytes()).hexdigest()
        assert pins[str(path)] == row['sha256']
        bitmap = np.array(Image.open(path).convert('L')) > 0
        x, y = np.array(row['box_top_left']) - [120, 760]
        mask = np.zeros(source.shape[:2], bool)
        # These three complete native masks lie inside the transferred crop.
        assert x >= 0 and y >= 0
        assert x + bitmap.shape[1] <= 450 and y + bitmap.shape[0] <= 200
        mask[y:y+bitmap.shape[0], x:x+bitmap.shape[1]] = bitmap
        masks[mid] = mask
    owner = np.full(source.shape[:2], -1, np.int16)
    # The small lower-left crown and right-hand crown are proposed foreground
    # layers, based on their visible edge shapes. This is not measured depth.
    for mid in (50, 53, 63):
        owner[masks[mid]] = mid
    rows = []
    reconstruction = np.zeros((*owner.shape, 4), np.uint8)
    for mid in (50, 53, 63):
        domain = owner == mid
        rgba = np.zeros((*owner.shape, 4), np.uint8)
        rgba[domain, :3] = source[domain]
        rgba[domain, 3] = 255
        Image.fromarray(rgba).save(O / f'mask{mid}-owned-source.png')
        Image.fromarray(masks[mid].astype(np.uint8) * 255).save(O / f'mask{mid}-full-domain.png')
        reconstruction[domain] = rgba[domain]
        rows.append({'mask': mid, 'full_domain_pixels': int(masks[mid].sum()),
                     'proposed_owned_pixels': int(domain.sum()),
                     'overlap_delegated_pixels': int((masks[mid] & ~domain).sum())})
    union = np.logical_or.reduce(list(masks.values()))
    assert np.array_equal(reconstruction[union, :3], source[union])
    assert np.array_equal(reconstruction[..., 3] > 0, union)
    np.savez_compressed(O / 'ownership.npz', owner=owner, crop_box=[120,760,570,960])
    Image.fromarray(reconstruction).save(O / 'union-source.png')
    report = {
        'status': 'PRIVATE_INFERRED_OVERLAP_PROPOSAL_NOT_APPROVED',
        'input_hashes': pins, 'rows': rows, 'unique_union_pixels': int(union.sum()),
        'known_rgb_changes': 0, 'duplicate_owned_pixels': 0,
        'priority_back_to_front': [50, 53, 63],
        'inference': 'Overlap order follows visible crown-edge interpretation. Native sprite masks do not establish physical crown depth. All 7012 overlap pixels remain explicitly inferred ownership; their native RGB is unchanged.',
        'geometry': 'Pending full volumetric crowns with inferred off-map continuation and no unsupported visible trunks.',
        'integration': 'Current rock/terrain source pixels remain untouched until combined coverage and revised receiver domains are reviewed.'}
    (O / 'report.json').write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
