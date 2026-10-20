from pathlib import Path
import os,sys,json,hashlib
assert os.environ.get('YORK_SAVED_READBACK_ADMITTED')=='1'
import bpy,numpy as np
R=Path.cwd();L=R/'work/active/york/tree42-worker-resume-v1';F=L/'fog-v88-authorized-generation-oct20-v1';O=L/'fog-v88-saved-bake-oct20-v2';S=L/'legacy-unseen-fill-input-oct20-v1';H=S/'level-editor/blender/lincoln'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
for r in json.loads((S/'transfer.json').read_text())['files']:assert sha(S/r['source'])==r['sha256']
sys.path.insert(0,str(H));import texture_unseen_fill as u;import global_reproject as gr
u.EDITOR=R/'level-editor';u.UNSEEN=F;u.GENERATION='generation-short-no-mask-with-lighting-openrouter-with-auxiliary';gr.COLLECTION='york Working';gr.SCENE='york Refinement'
rows=[]
for row in json.loads((F/'launch-manifest.json').read_text())['rows']:
 aid=row['asset'];p=F/aid;manifest=json.loads((p/'views.json').read_text());worker=next((L/'fog-dependent-inputs-oct20-v1').rglob(aid+'/worker.blend'));assert sha(worker)==manifest['worker_sha256']
 for pin in row['pins']:assert sha(R/pin['path'])==pin['sha256'],pin['path']
 bpy.ops.wm.open_mainfile(filepath=str(worker));expected_names=set(manifest['display_objects']);scenes=[s for s in bpy.data.scenes if expected_names <= set(s.objects.keys())];assert scenes;chosen=bpy.context.scene if bpy.context.scene in scenes else scenes[0];assert bpy.context.scene in scenes or len(scenes)==1;bpy.context.window.scene=chosen;gr.SCENE=chosen.name;collections=[c for c in bpy.data.collections if expected_names <= set(c.all_objects.keys())];assert collections;gr.COLLECTION=min(collections,key=lambda c:len(c.all_objects)).name;print('Bound saved scene/collection',gr.SCENE,gr.COLLECTION,flush=True);scene=u.full_scene(gr);geometry=u.geometry_record(scene)
 before={im.name:gr.read_image(im).copy() for im in bpy.data.images if im.type=='IMAGE' and im.size[0] and im.packed_file}
 result=u.fill_target(aid,scene,gr);assert u.geometry_record(u.full_scene(gr))==geometry
 after={im.name:gr.read_image(im).copy() for im in bpy.data.images if im.name in before}
 checks=[]
 for name,a in before.items():
  b=after[name];diff=np.any(a!=b,axis=2);gray=(a[:,:,0]==a[:,:,1])&(a[:,:,1]==a[:,:,2]);assert not np.any(diff&~gray),name
  checks.append({'image':name,'changed_pixels':int(diff.sum()),'protected_nongray_changed':0,'before_rgba_sha256':hashlib.sha256(a.tobytes()).hexdigest(),'after_rgba_sha256':hashlib.sha256(b.tobytes()).hexdigest()})
 dest=O/aid;dest.mkdir();out=dest/'worker.blend';bpy.ops.wm.save_as_mainfile(filepath=str(out));bpy.ops.wm.open_mainfile(filepath=str(out));bpy.context.window.scene=bpy.data.scenes[gr.SCENE];scene=u.full_scene(gr);assert u.geometry_record(scene)==geometry
 for name,a in after.items():assert np.array_equal(gr.read_image(bpy.data.images[name]),a),name
 result.update(u.render_actual(aid,scene,gr,dest));result.update(worker_in=str(worker),worker_in_sha256=sha(worker),worker_out=str(out),worker_out_sha256=sha(out),images=checks,saved_reload_geometry_and_rgba_equal=True)
 rows.append(result);(O/'report.json').write_text(json.dumps({'status':'BAKED_RELOADED_PENDING_VISUAL_REVIEW','rows':rows,'final_texture_approval':'pending','canonical_writes':False},indent=2)+'\n');print(aid,result['totals'],flush=True)
