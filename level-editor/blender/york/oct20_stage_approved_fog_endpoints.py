"""Export approved Fog endpoint geometry in unchanged world coordinates for integration."""
from pathlib import Path
import hashlib,json,sys,shutil
import bpy
R=Path(__file__).resolve().parents[3];B=R/'level-editor/work/active/york/five-approved-staging-oct20-v1';S=R/'level-editor/work/active/york/tree42-worker-resume-v1';O=B/'fog-endpoint-export-v1';assert not O.exists()
sys.path[:0]=[str(R/'level-editor/refinement'),str(R/'level-editor/refinement/blender')]
from render_slots import acquire
from refinement_workspace import _geometry
acquire(directory='/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/level-editor/work/needs-review/lincoln-refinement/render-slots')
assert shutil.disk_usage(B).free>=10*1024**3
assert int(next(x.split()[1] for x in Path('/proc/meminfo').read_text().splitlines() if x.startswith('MemAvailable:')))*1024>=10*1024**3
sha=lambda p:hashlib.sha256(Path(p).read_bytes()).hexdigest()
ap=R/'level-editor/work/active/croisement02/restart3-review-batches/pending45-46-hub-v2/user-approval.json';assert sha(ap)=='6ee90a91c66ea8737fc350d5628455851afc5d29a1e2024fdc6a7a9833ba1994';approved={c['id']for c in json.loads(ap.read_text())['cards']if c['decision']=='approved'}
rows=[];O.mkdir()
for card in json.loads((S/'fog-texture-review-oct20-v1/review.json').read_text())['cards']:
 assert card['id']in approved
 asset=card['asset_id'];p=S/card['model']['path'].split('tree42-worker-resume-v1/',1)[1];assert sha(p)==card['model']['sha256'];bpy.ops.wm.open_mainfile(filepath=str(p));objects=[o for o in bpy.context.scene.objects if o.type=='MESH' and o.get('asset_group')==asset];assert len(objects)==(18 if '01' in asset else 17)
 before={o.name:_geometry(o,protect_appearance=True)for o in objects};bpy.ops.object.select_all(action='DESELECT')
 for o in objects:o.select_set(True)
 bpy.context.view_layer.objects.active=objects[0];out=O/(asset+'.glb')
 bpy.ops.export_scene.gltf(filepath=str(out),export_format='GLB',use_selection=True,export_yup=False,export_extras=True,export_animations=False,export_cameras=False,export_lights=False)
 assert before=={o.name:_geometry(o,protect_appearance=True)for o in objects};assert sha(p)==card['model']['sha256']
 rows.append({'asset':asset,'worker_sha256':sha(p),'model_sha256':sha(out),'model':out.name,'objects':list(before),'geometry_uv_materials_unchanged':True,'coordinates':'Z-up unchanged worker world coordinates; no runtime transform or placement inferred'})
(O/'export-report.json').write_text(json.dumps({'status':'PRIVATE_ENDPOINT_CONVERSION_ONLY_RUNTIME_BINDINGS_REQUIRED','approval_sha256':sha(ap),'rows':rows,'canonical_writes':False},indent=2)+'\n')
