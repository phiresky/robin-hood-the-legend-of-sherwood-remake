"""Derive a limited, flat-depth cart approach hypothesis from pinned landmarks."""
import hashlib
import json
import math
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parents[3]
BASE = ROOT / 'level-editor/work/active/croisement02/cart-motion-completion-oct13-v1'


def main():
    for family in ('south-cart', 'north-cart'):
        source = BASE / family / 'source-landmarks-v2.json'
        evidence = json.loads(source.read_text())
        samples = []
        for tick, frame in enumerate(evidence['samples'][:61]):
            assert frame['frame'] == tick
            accepted = [p for p in frame['points'] if p['accepted'] and
                        (family != 'south-cart' or p['name'] in
                         ('roof_front', 'roof_mid', 'roof_back'))]
            deltas = np.array([np.array(p['source_pixel']) - p['initial_pixel'] for p in accepted])
            if len(deltas) < 2:
                raise ValueError(f'{family} frame {tick}: insufficient source landmarks')
            keep = np.linalg.norm(deltas - np.median(deltas, axis=0), axis=1) <= 2
            if keep.sum() < 2:
                raise ValueError(f'{family} frame {tick}: inconsistent source landmarks')
            fit = deltas[keep].mean(axis=0)
            samples.append(dict(
                tick=tick, source_image_sha256=frame['image_sha256'],
                source_pixel_translation=fit.tolist(),
                source_landmarks=[p['name'] for p, include in zip(accepted, keep) if include],
                max_residual=float(np.linalg.norm(deltas[keep] - fit, axis=1).max()),
                translation_blender=[float(fit[0]), -float(fit[1])/math.sin(math.radians(35)), 0],
            ))
        assert len(samples) == 61
        result = dict(
            status='Private inferred flat-depth approach only; breakup and wheel motion not represented',
            samples=samples,
            not_inferred=['Source depth and terrain contact', 'Wheel spin', 'Body/roof deformation'],
            input_landmarks_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
        )
        destination = BASE / family / 'approach-pose-proposal.json'
        payload = json.dumps(result, indent=2) + '\n'
        # Existing review hashes remain valid only when regeneration is byte identical.
        if destination.exists() and destination.read_text() != payload:
            raise ValueError(f'{destination}: proposal differs; create a new reviewed variant')
        destination.write_text(payload)
        print(f'{family}: {len(samples)} source frames; maximum residual '
              f'{max(s["max_residual"] for s in samples):.3f}px')


if __name__ == '__main__':
    main()
