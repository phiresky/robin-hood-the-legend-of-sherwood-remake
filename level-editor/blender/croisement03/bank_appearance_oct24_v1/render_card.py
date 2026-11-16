"""Render the oct24 bank appearance candidates for review (private; one shared render slot, prlimit 8 GiB).

run via ../bank_appearance_oct23_v1/run_blender.sh render_card.py
Same contract as render_bank_fill_input_views_oct24.py (Cycles seed 17, 16 samples, filter 0.01, Standard, transparent
film): every candidate alone in the exact 8 fill-input cameras of views-v1/renders.json ('textured' records), so each
after image is pixel-aligned with its before image (053/054: the first appearance candidate; 094-097: the approved
provisional neutral). Context: the whole bank (052 approved appearance + 053/054 + 094-097) together along the saved
'Bank view0..7' directions framed to all seven, once BEFORE (current candidates) and once AFTER.
Writes <work>/renders-v1/<target>/after-i.png, context/{before,after}-i.png, renders.json.
"""
import sys, json, hashlib, shutil
from pathlib import Path
import bpy
from mathutils import Matrix, Vector

WT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(WT / 'level-editor/refinement'))
from render_slots import acquire, release
POOL = Path('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/level-editor/work/needs-review/lincoln-refinement/render-slots')
L = WT / 'level-editor/work/active/croisement03/recovery-oct12-v1'
REV = L / 'bank-geometry-revision-oct21-v1'
APP = L / 'bank-appearance-oct23-v1/candidates-v2'
FI = L / 'bank-appearance-fill-input-oct24-v1'
WORK = L / 'bank-appearance-oct24-v1'
NEW = WORK / 'candidates-v1'
OUT = WORK / 'renders-v1'
OBJ = {'group-052': 'Candidate bank 52', 'group-053': 'Candidate bank 53', 'group-054': 'Candidate bank 54', 'group-094': 'building-094.001',
       'group-095': 'building-095.001', 'group-096': 'building-096.001', 'group-097': 'building-097.001'}
TARGET = {'group-053-closure': 'group-053', 'group-054-closure': 'group-054', 'group-094': 'group-094', 'group-095': 'group-095',
          'group-096': 'group-096', 'group-097': 'group-097'}
BEFORE = {'group-052': APP / 'group-052.blend', 'group-053': APP / 'group-053.blend', 'group-054': APP / 'group-054.blend',
          'group-094': REV / 'candidates-v9/group-094.blend', 'group-095': REV / 'candidates-v9/group-095.blend',
          'group-096': REV / 'candidates-v9/group-096.blend', 'group-097': REV / 'candidates-v8/group-097.blend'}
AFTER = dict(BEFORE, **{g: NEW / f'{g}.blend' for g in ('group-053', 'group-054', 'group-094', 'group-095', 'group-096', 'group-097')})


def sha(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def guard():
    avail = int(next(l.split()[1] for l in Path('/proc/meminfo').read_text().splitlines() if l.startswith('MemAvailable:'))) * 1024
    assert avail >= 10 * 1024 ** 3, 'RAM reserve'
    assert shutil.disk_usage(WT).free >= 10 * 1024 ** 3, 'disk reserve'


def setup(s):
    s.render.engine = 'CYCLES'; s.cycles.seed = 17; s.cycles.use_denoising = False; s.cycles.filter_width = 0.01
    s.render.threads_mode = 'FIXED'; s.render.threads = 2; s.render.film_transparent = True
    s.render.image_settings.file_format = 'PNG'; s.render.image_settings.color_mode = 'RGBA'; s.render.image_settings.color_depth = '8'
    s.view_settings.view_transform = 'Standard'; s.view_settings.look = 'None'; s.cycles.samples = 16
    cd = bpy.data.cameras.new('Review camera'); cd.type = 'ORTHO'; cd.clip_start = 1; cd.clip_end = 20000
    cam = bpy.data.objects.new('Review camera', cd); s.collection.objects.link(cam); s.camera = cam
    return cam


def load(blends):
    """Open the first blend, append the other groups' objects; returns scene, {group: object}."""
    first = next(iter(blends))
    bpy.ops.wm.open_mainfile(filepath=str(blends[first]))
    s = bpy.context.scene
    for g, path in blends.items():
        if g == first:
            continue
        with bpy.data.libraries.load(str(path), link=False) as (src, dst):
            dst.objects = [OBJ[g]]
        for o in dst.objects:
            s.collection.objects.link(o)
    objs = {g: s.objects[OBJ[g]] for g in blends}
    for o in s.objects:
        if o.type == 'MESH' and o not in objs.values():
            o.hide_render = True
    return s, objs


def shoot(s, cam, path, res, matrix, scale):
    s.render.resolution_x = s.render.resolution_y = res; s.render.resolution_percentage = 100
    cam.matrix_world = Matrix(matrix); cam.data.ortho_scale = scale
    bpy.context.view_layer.update(); s.render.filepath = str(path); bpy.ops.render.render(write_still=True)


def main():
    assert not OUT.exists(); guard()
    renders = json.loads((FI / 'views-v1/renders.json').read_text())
    pins = {str(p): sha(p) for p in set(BEFORE.values()) | set(AFTER.values())}
    acquire(directory=POOL)
    try:
        guard(); OUT.mkdir()
        records = []
        for target, g in TARGET.items():
            s, objs = load({g: AFTER[g]})
            cam = setup(s)
            (OUT / target).mkdir()
            for r in [r for r in renders['records'] if r['target'] == target and r['mode'] == 'textured']:
                p = OUT / target / f"after-{r['view']}.png"
                shoot(s, cam, p, r['resolution'][0], r['camera_matrix_world'], r['ortho_scale'])
                records.append(dict(target=target, view=r['view'], file=str(p), sha256=sha(p), before=r['file'], camera_matrix_world=r['camera_matrix_world'],
                                    ortho_scale=r['ortho_scale']))
            guard()
        (OUT / 'context').mkdir()
        for label, blends in (('before', BEFORE), ('after', AFTER)):
            s, objs = load(blends)
            cam = setup(s)
            books = [s.objects[f'Bank view{i}'] for i in range(8)]
            for i, book in enumerate(books):
                rot = book.matrix_world.to_3x3(); inv = rot.transposed()
                local = [inv @ (o.matrix_world @ Vector(c)) for o in objs.values() for c in o.bound_box]
                xs, ys = [p.x for p in local], [p.y for p in local]
                cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
                centre = rot @ Vector((cx, cy, 0)) + rot @ Vector((0, 0, max(p.z for p in local) + 3000))
                M = Matrix.Translation(centre) @ rot.to_4x4()
                scale = max(max(xs) - min(xs), max(ys) - min(ys)) * 1.06
                p = OUT / 'context' / f'{label}-{i}.png'
                shoot(s, cam, p, 768, [list(r) for r in M], scale)
                records.append(dict(target='context', label=label, view=i, file=str(p), sha256=sha(p)))
            guard()
        assert pins == {str(p): sha(p) for p in set(BEFORE.values()) | set(AFTER.values())}
        (OUT / 'renders.json').write_text(json.dumps(dict(status='APPEARANCE_CANDIDATE_RENDERS_REQUIRE_REVIEW', models=pins, records=records,
                                                          contract='views-v1 textured cameras; Cycles seed 17, 16 samples, filter 0.01, Standard'), indent=1) + '\n')
    finally:
        release()


if __name__ == '__main__':
    main()
