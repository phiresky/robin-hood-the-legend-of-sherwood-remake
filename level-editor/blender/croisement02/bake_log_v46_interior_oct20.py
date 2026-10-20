"""Bake the approved static pile texture and reopen for eight-view review."""
from pathlib import Path
import sys,json,hashlib,shutil
R=Path.cwd();sys.path[:0]=[str(R/'level-editor/refinement'),str(R/'level-editor/refinement/blender')]
import bpy
from render_slots import acquire,release
from project_reviewed_texture import apply
from render_multiview_asset import render
D=R/'level-editor/work/active/croisement02/log-trap-completion-oct13-v1'
I=D/'approved-v46-texture-input-oct20-v1';E=I/'experiment';O=D/'approved-v46-texture-baked-oct20-v3'
POOL=Path('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/level-editor/work/needs-review/lincoln-refinement/render-slots')
assert POOL.is_dir()
acquire(directory=POOL)
try:
 assert shutil.disk_usage(R).free>10*1024**3
 assert int(next(x.split()[1] for x in Path('/proc/meminfo').read_text().splitlines() if x.startswith('MemAvailable:')))*1024>10*1024**3
 bpy.ops.wm.open_mainfile(filepath=str(E/'approved-model.blend'))
 before={o.name:[[float(v) for v in x.co] for x in o.data.vertices] for o in bpy.data.objects if o.type=='MESH'}
 g=E/'generation-short-no-mask-with-lighting-openrouter-with-auxiliary'
 apply(E/'views-generated-support-interior.json',g/'generated-preserved.png',O,map_name='Croisement02',reconciliation_reference=g/'generated-raw.png')
 after={o.name:[[float(v) for v in x.co] for x in o.data.vertices] for o in bpy.data.objects if o.type=='MESH'}
 assert before==after
 bpy.ops.file.pack_all();bpy.ops.wm.save_as_mainfile(filepath=str(O/'model.blend'))
 bpy.ops.wm.open_mainfile(filepath=str(O/'model.blend'))
 render(I/'actual-frames.json',O/'actual',width=384)
 (O/'verification.json').write_text(json.dumps({'geometry_exact':True,'source_protection':'See report.json per-layer protected atlas checks','saved_model_sha256':hashlib.sha256((O/'model.blend').read_bytes()).hexdigest(),'appearance_review':'pending'},indent=2)+'\n')
finally:release()
