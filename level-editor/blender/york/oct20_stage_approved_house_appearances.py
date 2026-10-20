"""Stage three approved York appearance workers; no canonical publication."""
from pathlib import Path
import json,hashlib,sys,copy,shutil
import bpy
R=Path(__file__).resolve().parents[3];B=R/'level-editor/work/active/york/five-approved-staging-oct20-v1';S=R/'level-editor/work/active/york/tree42-worker-resume-v1';O=B/'three-static-export-v1';assert not O.exists()
sys.path[:0]=[str(R/'level-editor/refinement'),str(R/'level-editor/refinement/blender')]
from render_slots import acquire
acquire(directory='/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/level-editor/work/needs-review/lincoln-refinement/render-slots')
assert shutil.disk_usage(B).free >= 10*1024**3
assert int(next(x.split()[1] for x in Path('/proc/meminfo').read_text().splitlines() if x.startswith('MemAvailable:')))*1024 >= 10*1024**3
from export_editor import export_asset_library
from refinement_workspace import _geometry
sha=lambda p:hashlib.sha256(Path(p).read_bytes()).hexdigest()
approval=R/'level-editor/work/active/croisement02/restart3-review-batches/pending45-46-hub-v2/user-approval.json'
assert sha(approval)=='6ee90a91c66ea8737fc350d5628455851afc5d29a1e2024fdc6a7a9833ba1994'
approved={c['id'] for c in json.loads(approval.read_text())['cards'] if c['decision']=='approved'}
cat=json.loads((B/'root-current-overrides/level-editor/refinement/catalogs/york.json').read_text());rows=[]
for card in json.loads((S/'three-source-preserved-texture-review-oct20-v1/review.json').read_text())['cards']:
 assert card['id'] in approved
 asset=card['asset_id'];p=S/card['model']['path'].split('tree42-worker-resume-v1/',1)[1];assert sha(p)==card['model']['sha256'];live=R/'level-editor/library/3d-assets/york'/asset/'asset.json';desc=json.loads(live.read_text());bpy.ops.wm.open_mainfile(filepath=str(p));objects=[o for o in bpy.data.collections['york Working'].objects if o.type=='MESH' and o.get('asset_group')==asset and not o.hide_render];assert objects
 before={o.name:_geometry(o,protect_appearance=True)for o in objects}
 report=export_asset_library('york',O/'3d-assets',R/'level-editor/work/active/york/baseline/york.rhp.json',standalone_pivots={asset:desc['source_origin_scene']},asset_ids=[asset],catalog=cat)
 assert before=={o.name:_geometry(o,protect_appearance=True)for o in objects};assert sha(p)==card['model']['sha256']
 dp=O/'3d-assets'/asset/'asset.json';d=json.loads(dp.read_text());d['gameplay']=copy.deepcopy(desc['gameplay']);dp.write_text(json.dumps(d,indent=2)+'\n')
 rows.append({'asset':asset,'worker_sha256':sha(p),'current_descriptor_sha256':sha(live),'current_model_sha256':sha(live.with_name('model.glb')),'model_sha256':sha(dp.with_name('model.glb')),'descriptor_sha256':sha(dp),'working_objects':list(before),'geometry_uv_materials_unchanged_during_export':True,'gameplay_preserved':True,'report':report})
from asset_index import write_asset_index
write_asset_index(O/'3d-assets')
(O/'export-report.json').write_text(json.dumps({'status':'PRIVATE_EXPORT_REQUIRES_GEOMETRY_AND_BROWSER_VERIFICATION','rows':rows},indent=2)+'\n')
