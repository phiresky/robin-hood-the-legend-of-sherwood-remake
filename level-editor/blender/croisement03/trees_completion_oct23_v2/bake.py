"""Bake one reviewed Tree02-09 bark response into the prepared workspace model (private).

Adapted from restart2_bake_hub_wood.py + the C1 sampling-manifest precedent
(restart2_bake_texture_candidate.py): the bake reads experiment/bake-v1-sampling-views.json =
views.json plus two support policies, because the responses erase lit wood to background black in
some views (generation-review.json near-black metrics):
  texture_generated_support_mask   binary mask (alpha 0 = supported) = editable pixels EXCEPT those
                                   lit in the solid reference (max RGB >= 90) but returned <= 15
  texture_generated_background_max_rgb .05  (library maximum) dark pixels connected to exterior
Unsupported samples fall through to the next-best visible view per texel (library behaviour).
Holds ONE shared FIFO render slot; run under prlimit --as=8589934592.
blender --background --factory-startup --python bake.py -- <tree 2..9>
"""
import sys, json, hashlib, shutil
from pathlib import Path
import bpy
import numpy as np
from PIL import Image
ROOT = Path('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood')
sys.path[:0] = [str(ROOT / 'level-editor/refinement'), str(ROOT / 'level-editor/refinement/blender')]
from render_slots import acquire, release
from bake_reviewed_asset import stage
V2 = Path(__file__).resolve().parents[1]


def sha(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def main():
    tree = int(sys.argv[sys.argv.index('--') + 1]); assert tree in range(2, 10)
    base = V2 / 'trees' / f'tree{tree:02}' / 'wood-input'; experiment = base / 'packet/experiment'
    g = experiment / 'generation-short-no-mask-with-lighting-openrouter'; output = experiment / 'baked-projection-v1'
    assert not output.exists(); assert shutil.disk_usage(ROOT).free >= 10 * 1024**3
    review = json.loads((base / 'packet/generation-review.json').read_text()); assert review['protected_changes'] == 0
    for p, d in review['files'].items(): assert sha(p) == d, p
    solid = np.array(Image.open(experiment / 'solid.png').convert('RGBA')).astype(int)
    gen = np.array(Image.open(g / 'generated-preserved.png').convert('RGBA')).astype(int)
    mask = np.array(Image.open(experiment / 'mask.png').convert('RGBA'))
    editable = mask[:, :, 3] == 0
    erased = editable & (solid[:, :, :3].max(2) >= 90) & (gen[:, :, :3].max(2) <= 15)
    support = np.zeros(mask.shape, np.uint8); support[..., 3] = 255; support[editable & ~erased, 3] = 0
    Image.fromarray(support).save(experiment / 'bake-v1-generated-support.png')
    manifest = json.loads((experiment / 'views.json').read_text())
    manifest['texture_generated_support_mask'] = {'path': str(experiment / 'bake-v1-generated-support.png'), 'sha256': sha(experiment / 'bake-v1-generated-support.png')}
    manifest['texture_generated_background_max_rgb'] = .05
    sampling = experiment / 'bake-v1-sampling-views.json'; assert not sampling.exists()
    sampling.write_text(json.dumps(manifest, indent=2) + '\n')
    (base / 'packet/bake-v1-support.json').write_text(json.dumps(dict(
        editable_pixels=int(editable.sum()), erased_unsupported_pixels=int(erased.sum()), support_mask_sha256=sha(experiment / 'bake-v1-generated-support.png'),
        sampling_manifest=str(sampling), sampling_manifest_sha256=sha(sampling), views_json_sha256=sha(experiment / 'views.json'),
        rule='unsupported = editable & solid max RGB >= 90 & generated max RGB <= 15; plus library background flood <= .05'), indent=2) + '\n')
    acquire()
    try:
        avail = int(next(x.split()[1] for x in Path('/proc/meminfo').read_text().splitlines() if x.startswith('MemAvailable:'))) * 1024
        assert avail >= 11 * 1024**3, 'RAM reserve'
        bpy.ops.wm.open_mainfile(filepath=str(base / 'asset/model.blend')); bpy.context.preferences.filepaths.save_version = 0
        result = stage(sampling, g / 'generated-preserved.png', output, texels_per_unit=2)
        print('BAKE_OK', json.dumps(result.get('counts', {}))[:400], flush=True)
    finally:
        release()


if __name__ == '__main__':
    main()
