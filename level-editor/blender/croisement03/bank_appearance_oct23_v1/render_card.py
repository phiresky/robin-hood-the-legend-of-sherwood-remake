"""Render the bank 052/053/054 appearance candidates in the approved fill-input cameras (private).

run_blender.sh render_card.py [v1|v2]   (holds ONE shared FIFO render slot; prlimit 8 GiB)

Same render contract as render_bank_fill_input_views_oct23.py (Cycles, seed 17, 16 samples, pixel
centre filter 0.01, Standard view, transparent film, only the three bank groups) and the exact camera
matrices / ortho scales / resolutions of views-v3/renders.json 'textured' records, so every after
image is pixel-aligned with the approved neutral 'before' render. Targets: bank (three together)
and each group alone. Also re-renders the approved masters for the bank view0 (original game camera
direction) in this same job, so the exact-pixel check compares two renders of one Blender build.
Writes <work>/renders-v1/<target>/textured-i.png, before-bank-textured-0.png, renders.json.
"""
import sys, json, hashlib, shutil
from pathlib import Path
import bpy
from mathutils import Matrix

WT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(WT / 'level-editor/refinement'))
from render_slots import acquire, release
POOL = Path('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/level-editor/work/needs-review/lincoln-refinement/render-slots')
L = WT / 'level-editor/work/active/croisement03/recovery-oct12-v1'
CAND = L / 'bank-geometry-revision-oct21-v1/candidates-v6'
FI = L / 'bank-appearance-fill-input-oct23-v1'
WORK = L / 'bank-appearance-oct23-v1'
VER = sys.argv[sys.argv.index('--') + 1] if '--' in sys.argv and len(sys.argv) > sys.argv.index('--') + 1 else 'v1'
NEW = WORK / f'candidates-{VER}'
OUT = WORK / f'renders-{VER}'
NAMES = {'group-052': 'Candidate bank 52', 'group-053': 'Candidate bank 53', 'group-054': 'Candidate bank 54'}


def sha(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def guard():
    avail = int(next(l.split()[1] for l in Path('/proc/meminfo').read_text().splitlines() if l.startswith('MemAvailable:'))) * 1024
    assert avail >= 10 * 1024 ** 3, 'RAM reserve'
    assert shutil.disk_usage(WT).free >= 10 * 1024 ** 3, 'disk reserve'


def load_scene(folder):
    bpy.ops.wm.open_mainfile(filepath=str(folder / 'group-052.blend'))
    s = bpy.context.scene
    for g in ('group-053', 'group-054'):
        with bpy.data.libraries.load(str(folder / f'{g}.blend'), link=False) as (src, dst):
            dst.objects = [NAMES[g]]
        for o in dst.objects: s.collection.objects.link(o)
    s.render.engine = 'CYCLES'; s.cycles.seed = 17; s.cycles.use_denoising = False; s.cycles.filter_width = 0.01
    s.render.threads_mode = 'FIXED'; s.render.threads = 2; s.render.film_transparent = True
    s.render.image_settings.file_format = 'PNG'; s.render.image_settings.color_mode = 'RGBA'; s.render.image_settings.color_depth = '8'
    s.view_settings.view_transform = 'Standard'; s.view_settings.look = 'None'; s.cycles.samples = 16
    meshes = [s.objects[n] for n in NAMES.values()]
    for o in s.objects:
        if o.type == 'MESH' and o not in meshes: o.hide_render = True
    cd = bpy.data.cameras.new('Bank appearance camera'); cd.type = 'ORTHO'; cd.clip_start = 1; cd.clip_end = 20000
    cam = bpy.data.objects.new('Bank appearance camera', cd); s.collection.objects.link(cam); s.camera = cam
    return s, meshes, cam


def shoot(s, meshes, cam, rec, path):
    for o in meshes: o.hide_render = o.name not in rec['objects']
    s.render.resolution_x, s.render.resolution_y = rec['resolution']; s.render.resolution_percentage = 100
    cam.matrix_world = Matrix(rec['camera_matrix_world']); cam.data.ortho_scale = rec['ortho_scale']
    bpy.context.view_layer.update(); s.render.filepath = str(path); bpy.ops.render.render(write_still=True)


def main():
    assert not OUT.exists(); guard()
    report = json.loads((NEW / 'bake-report.json').read_text())
    renders = json.loads((FI / 'views-v3/renders.json').read_text())
    recs = [r for r in renders['records'] if r['mode'] == 'textured']
    pins = {str(p): sha(p) for p in [NEW / f'{g}.blend' for g in NAMES] + [CAND / f'{g}.blend' for g in NAMES]}
    acquire(directory=POOL)
    try:
        guard(); OUT.mkdir()
        s, meshes, cam = load_scene(CAND)
        r0 = next(r for r in recs if r['target'] == 'bank' and r['view'] == 0)
        shoot(s, meshes, cam, r0, OUT / 'before-bank-textured-0.png')
        s, meshes, cam = load_scene(NEW)
        out = []
        for r in recs:
            (OUT / r['target']).mkdir(exist_ok=True)
            p = OUT / r['target'] / f"textured-{r['view']}.png"
            shoot(s, meshes, cam, r, p)
            out.append(dict(target=r['target'], view=r['view'], file=str(p), sha256=sha(p), camera_matrix_world=r['camera_matrix_world'],
                            ortho_scale=r['ortho_scale'], resolution=r['resolution'], before=r['file']))
        guard()
        assert pins == {str(p): sha(p) for p in [NEW / f'{g}.blend' for g in NAMES] + [CAND / f'{g}.blend' for g in NAMES]}
        (OUT / 'renders.json').write_text(json.dumps(dict(status='APPEARANCE_CANDIDATE_RENDERS_REQUIRE_REVIEW', models=pins,
                                                          before_bank_view0=str(OUT / 'before-bank-textured-0.png'),
                                                          contract='views-v3 textured cameras; Cycles seed 17, 16 samples, filter 0.01, Standard',
                                                          records=out), indent=1) + '\n')
    finally:
        release()


if __name__ == '__main__':
    main()
