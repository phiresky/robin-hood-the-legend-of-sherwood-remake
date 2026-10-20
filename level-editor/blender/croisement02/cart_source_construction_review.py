"""Source-only cart construction review; no geometry or motion modification."""
import hashlib
import json
from pathlib import Path
from PIL import Image, ImageDraw
import numpy as np
from cart_motion_glb_survey import OUT, load
from cart_panel_surface_points import BASIS


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    root = OUT / 'south-cart'
    dest = root / 'source-construction-review-oct20-v1'
    dest.mkdir(exist_ok=True)
    observation = root / 'independent-observations-oct20-v1/observations.json'
    assert sha(observation) == 'dee23e192d2322cc0c3ba6094362b484113492b701ba3c1ce3d7e6bac69d0cd7'
    rows = json.loads(observation.read_text())['frames']
    sheet = Image.new('RGB', (1500, 900), (30, 40, 55))
    draw = ImageDraw.Draw(sheet)
    sources = []
    for i, row in enumerate(rows):
        source = root / 'independent-observation-input-oct20-v1/native' / f"frame-{row['native_frame']:03}.png"
        assert sha(source) == row['source_sha256']
        xy = [f['sprite_xy'] for f in row['features']]
        cx, cy = [sum(q[j] for q in xy) / 4 for j in range(2)]
        box = [int(cx)-23, int(cy)-20, int(cx)+27, int(cy)+24]
        image = Image.open(source).crop(box).resize((300, 264), Image.Resampling.NEAREST)
        x, y = i % 5 * 300, i // 5 * 300
        sheet.paste(image, (x, y+25))
        draw.text((x+5, y+5), f"{row['native_frame']} source crop {box}", fill='white')
        sources.append(dict(native_frame=row['native_frame'], source=str(source), sha256=sha(source), crop=box))
    sheet.save(dest / 'aperture-native-sequence.png')
    model = json.loads((root / 'canopy-structural-cut-v4/manifest.json').read_text())
    objects = load(dict(model=str((root / 'canopy-structural-cut-v4/candidate.glb').resolve()),
                        model_sha256=model['model_sha256'], position=model['position']))
    axes = []
    for name, vertices, faces in objects:
        if not name.startswith('Window crossbar'):
            continue
        vertices = np.unique(vertices, axis=0)
        center = vertices.mean(axis=0)
        _, _, vectors = np.linalg.svd(vertices-center, full_matrices=False)
        axes.append((name, center, vectors[0]))
    assert len(axes) == 2
    a, b = axes
    parameters = np.linalg.lstsq(np.array([a[2], -b[2]]).T, b[1]-a[1], rcond=None)[0]
    points = np.array([a[1]+parameters[0]*a[2], b[1]+parameters[1]*b[2]])
    junction = points.mean(axis=0)
    landmark = dict(status='PRIVATE mesh landmark; independent source identity pending',
                    source_model_sha256=model['model_sha256'],
                    method='Unique mesh vertex PCA axes and closest centerline approach',
                    axes=[dict(name=n, origin=c.tolist(), direction=d.tolist()) for n,c,d in axes],
                    centerline_separation=float(np.linalg.norm(points[0]-points[1])),
                    junction_world=junction.tolist(),
                    junction_terminal_map_xy=(BASIS[:2]@junction).tolist(),
                    limits=['Authored rods assumed straight and symmetric.',
                            'Mesh names do not prove source material-point identity.'])
    (dest / 'crossbar-mesh-landmark.json').write_text(json.dumps(landmark, indent=2)+'\n')
    recipe = Path(__file__).resolve()
    author = recipe.parent / 'restart3_cart_broken_panel.py'
    report = dict(
        status='PRIVATE SOURCE CONSTRUCTION DIAGNOSIS; no revised mechanism or approval',
        observations_sha256=sha(observation), sources=sources,
        recipe=dict(path=str(recipe), sha256=sha(recipe)),
        inspected_geometry_authoring_recipe=dict(path=str(author), sha256=sha(author)),
        source_observations=[
            'Across73–87 the pale rim encloses a dark opening with two persistent crossing bars; surrounding surface has broad parallel light/dark bands and irregular broken-looking ends.',
            'The upper rim turn is beveled or rounded in several source frames. Screen extrema and rim centerline turns need not be fixed material vertices.',
            'A rigid boarded panel with a frame is a plausible reading. There is no affirmative source evidence here for a flexible cloth opening or a cloth deformation law.',
            'The low resolution does not establish every rim corner or support joint as a persistent material feature.'
        ],
        geometry_provenance=[
            'The construction recipe authors inner and outer aperture rings as four points each from terminal99 pixels. That quadrilateral is a geometric approximation, not an observed material-point identity across phases.',
            'Four short panel support joints are inferred from a least-squares depth plane through terminal surface hits. The recipe does not establish them as source hinges.',
            'Previous failed fixed support-edge hypotheses reject those particular approximations and axes; they do not establish flexible canvas or exclude every rigid construction.'
        ],
        next_evidence=[
            'Independently assess persistent crossbar intersection and distinctive surrounding texture marks; preserve uncertainty and label unresolvable points explicitly.',
            'Test projected visible rim curves and bar intersection against source image evidence before reusing four fixed material-corner constraints.',
            'Any revised rim, attachment or panel mechanism requires a scoped geometry review. Preserve the approved endpoint and textures.'
        ],
        limits=['No geometry, trajectory, uncertainty interval or approval changed.',
                'No complete panel ownership mask or wheel attachment inferred.',
                'Terminal target31 omission is not proof of component detachment.'])
    (dest / 'report.json').write_text(json.dumps(report, indent=2)+'\n')
    print(dest / 'report.json')


if __name__ == '__main__':
    main()
