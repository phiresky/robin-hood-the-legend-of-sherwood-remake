"""Measure the isolated suspended weight, keeping presentation waits explicit."""
import hashlib
import json
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw
from scipy.ndimage import binary_opening, label

ROOT = Path(__file__).resolve().parents[3]
BASE = ROOT / 'level-editor/work/active/croisement02/cart-motion-completion-oct13-v1'
LIB = ROOT / 'level-editor/library'


def main():
    scope = json.loads((BASE/'inputs/cart-scoped-inputs.json').read_text())['rows'][0]
    contract_path = LIB / scope['contract']['path']
    assert hashlib.sha256(contract_path.read_bytes()).hexdigest() == scope['contract']['sha256']
    contract = json.loads(contract_path.read_text())
    owner = next(e for e in contract['native']['elements'] if e['id'] == scope['family']['element_ids'][2])
    rows = []
    sheet = Image.new('RGB', (1000, 600), (15, 25, 43))
    draw = ImageDraw.Draw(sheet)
    for index, frame in enumerate(owner['frames']):
        image_path = LIB / frame['path']
        assert hashlib.sha256(image_path.read_bytes()).hexdigest() == frame['sha256']
        image = Image.open(image_path).convert('RGBA')
        alpha = np.asarray(image)[:, :, 3] > 0
        if index == 0:
            assert not alpha.any(), 'Expected the explicit leading transparent presentation wait'
            continue
        # Thick silhouette support excludes the thin suspension line. No RGB threshold.
        opened = binary_opening(alpha, structure=np.ones((3, 3), bool))
        components, count = label(opened)
        assert count > 0
        sizes = np.bincount(components.ravel()); sizes[0] = 0
        support = components == sizes.argmax()
        yy, xx = np.nonzero(support)
        assert len(xx) > 300, 'Suspended weight support unexpectedly small'
        offset = np.array(owner['display_position']) + frame['offset']
        points = np.column_stack((xx, yy)).astype(float) + offset
        centroid = points.mean(0)
        values, vectors = np.linalg.eigh(np.cov(points.T))
        axis = vectors[:, -1]
        if axis[0] < 0:
            axis = -axis
        projection = (points - centroid) @ axis
        ends = [centroid + axis * v for v in (projection.min(), projection.max())]
        rows.append(dict(presentation_frame=index, native_frame=index-1,
                         source_image_sha256=frame['sha256'], delay=frame['delay'],
                         support_pixels=len(xx), screen_centroid=centroid.tolist(),
                         screen_major_axis=axis.tolist(), screen_axis_ends=[e.tolist() for e in ends],
                         screen_bounds=[*points.min(0).tolist(), *points.max(0).tolist()],
                         covariance_eigenvalues=values.tolist()))
        if index in (1, 4, 8, 12, 16, 20, 24, 27, 30):
            k=(1, 4, 8, 12, 16, 20, 24, 27, 30).index(index)
            crop=image.copy(); marks=ImageDraw.Draw(crop)
            marks.line([tuple(e-offset) for e in ends], fill=(60,255,90), width=1)
            crop.thumbnail((195,240)); x=(k%5)*200; y=(k//5)*300
            sheet.paste(crop,(x,y+25),crop)
            draw.text((x+3,y+4),f'native frame {index-1}',fill='white')
    assert len(rows) == 30
    out=BASE/'south-cart/cask-source-constraints-v1'; out.mkdir(exist_ok=True)
    (out/'constraints.json').write_text(json.dumps(dict(
        source_contract_sha256=scope['contract']['sha256'], source_owner=owner['id'],
        status='2D thick-silhouette diagnostic; not physical pose or approval',
        excluded_presentation_frames=[0], samples=rows,
        limits=['Thin rope excluded from measurement, not from required geometry.',
                'Principal axis measures the visible silhouette, not the physical cylinder endpoints.',
                'No depth, axial rotation, rope length or hinge inferred.',
                'Earlier weight motion in the primary owner remains to be measured.'],
    ),indent=2)+'\n')
    sheet.save(out/'source-axis-survey.png')
    print(f'Measured {len(rows)} native frames; excluded one transparent presentation wait')


if __name__ == '__main__':
    main()
