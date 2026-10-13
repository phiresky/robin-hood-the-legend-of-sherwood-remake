"""Render exact saved candidate with frozen cameras; wrapper must admit before scene load."""
from pathlib import Path
import sys,hashlib,json,os
assert os.environ.get('YORK_SAVED_READBACK_ADMITTED')=='1','Use admitted wrapper'
R=Path.cwd();L=R/'work/active/york/tree42-worker-resume-v1';O=L/'saved-readback-v1';assert O.is_dir();B=R/'level-editor/work/active/york/restart2/restart212-west-market-frontage-v1';Y=B.parent.parent;model=B/'two-houses-closed-v101/scene.blend';expected='e0bf82428c7954b2a191ef5ceece70b7a9f3efc6ff6697f32e327b45e62b1e83';h=lambda p:hashlib.sha256(p.read_bytes()).hexdigest();assert h(model)==expected
sys.path[:0]=[str(R/'level-editor/refinement'),str(R/'level-editor/refinement/blender')]
import bpy,bmesh
from refinement_review import render_review
bpy.ops.wm.open_mainfile(filepath=str(model));bpy.context.window.scene=bpy.data.scenes['york Refinement'];bpy.context.scene.render.threads_mode='FIXED';bpy.context.scene.render.threads=2;bpy.context.view_layer.update()
# An absolute historical image path must resolve to staged bytes before any rendering.
staged={r['path']:r['sha256'] for name in ['staging-v1.json','staging-v2.json'] for r in json.loads((L/'root-input'/name).read_text())['files']};remaps=[]
for im in bpy.data.images:
 if im.source!='FILE' or im.packed_file:continue
 p=Path(bpy.path.abspath(im.filepath));marker='/level-editor/';assert marker in str(p),'Unstaged external image '+str(p);relative='level-editor/'+str(p).split(marker,1)[1];local=R/relative;assert relative in staged and h(local)==staged[relative],'Unpinned external image '+str(p);im.filepath=str(local);remaps.append({'image':im.name,'local':relative,'sha256':staged[relative]})
rows=[]
for short,nodes in [('red-roof-house',[633,634,638]),('rear-gable-house',[648,649])]:
 asset='york-west-market-frontage-'+short;frozen=B/'six-receiver-diagnostics-v95'/asset/'views.json';reference=json.loads(frozen.read_text())
 # Only rebase historical absolute metadata paths onto byte-identical staged files.
 def local_path(value):
  marker='/level-editor/'
  return str(R/'level-editor'/value.split(marker,1)[1]) if isinstance(value,str) and value.startswith('/') and marker in value else value
 def rebase(value):
  if isinstance(value,dict):return {local_path(k):rebase(v)for k,v in value.items()}
  if isinstance(value,list):return [rebase(v)for v in value]
  return local_path(value)
 local_reference=rebase(reference)
 for path,digest in local_reference['source_mask_evidence'].items():assert h(Path(path))==digest
 assert local_reference['views']==reference['views']
 (O/(short+'-frozen-frame-local.json')).write_text(json.dumps(local_reference,indent=2)+'\n')
 for n in nodes:
  matches=[o for o in bpy.data.collections['york Working'].all_objects if o.get('source_node')==f'building-{n}'];assert len(matches)==1;bm=bmesh.new();bm.from_mesh(matches[0].data);assert all(e.is_manifold for e in bm.edges);bm.free()
 render_review(O/short,scene_name='york Refinement',collection_name='york Working',asset_id=asset,source_path=Y/'baseline/covered.png',source_mask_manifest=B/'six-receiver-diagnostics-v95/receiver-mask.json',frame_manifest=local_reference)
 actual=json.loads((O/short/'views.json').read_text())
 for a,b in zip(actual['views'],reference['views']):
  for key in ['index','azimuth_degrees','camera_matrix_world','camera_location','camera_rotation_euler','ortho_scale']:assert a[key]==b[key],(asset,key,a['index'])
 rows.append({'asset':asset,'closed_sources':nodes,'frozen_cameras_sha256':h(frozen),'views_sha256':h(O/short/'views.json')})
assert h(model)==expected;(O/'result.json').write_text(json.dumps({'status':'SAVED_TWO_HOUSES_FROZEN_CAMERAS_PASS_PENDING_IMAGE_REVIEW','candidate_sha256':expected,'rows':rows,'external_image_remaps':remaps,'source650_modified':False,'canonical_writes':False},indent=2)+'\n')
