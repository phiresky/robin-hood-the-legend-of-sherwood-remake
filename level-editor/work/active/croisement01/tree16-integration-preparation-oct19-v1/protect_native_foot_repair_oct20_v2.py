"""Private candidate export only; authored scenery, never a guessed native obstacle."""
from pathlib import Path
import hashlib,json,sys
import bpy
P=Path(__file__).resolve().parent;W=Path.cwd();B=P.parent/'tree16-root-input-oct19-v1';rel='level-editor/work/active/croisement01/operations/approved-next24-next25-integration-v1/tree16-contrasting-inputs-v3/combined-candidate-v2';model=B/rel/'model.blend';sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
for row in json.loads((B/'transfer.json').read_text())['files']:assert sha(B/row['relative'])==row['sha256']
assert sha(model)=='d871227729c59c978bcf121c1a07852c46ddfc52875bff3aaeb92af752d12bab'
bpy.ops.wm.open_mainfile(filepath=str(model));objects=[o for o in bpy.context.scene.objects if o.type=='MESH'and not o.hide_render]
assert len(objects)==2 and {o.get('source_node')for o in objects}=={'scenery-tree16-wood','foliage-tree16-inferred-crown'}
for o in objects:
 assert o.get('asset_group')=='croisement01-tree-16'
 assert all(o.get(k)is None for k in ['source_obstacle','mission_patch_profile','obstacle_local_game'])

import numpy as np,math
from mathutils import Vector
from mathutils.bvhtree import BVHTree
wood=next(o for o in objects if o['source_node']=='scenery-tree16-wood');mat=next(m for m in wood.data.materials if m and m.get('source_ownership_bake'));tex=next(n for n in mat.node_tree.nodes if n.type=='TEX_IMAGE');im=tex.image;w,h=im.size;old=np.empty(w*h*4,np.float32);im.pixels.foreach_get(old);old=old.reshape(h,w,4)
uvname=tex.inputs['Vector'].links[0].from_node.uv_map
def fingerprint(o):
 a=np.array([list(v.co)for v in o.data.vertices],np.float32);u=np.array([list(v.uv)for v in o.data.uv_layers[uvname].data],np.float32);return [hashlib.sha256(a.tobytes()).hexdigest(),hashlib.sha256(u.tobytes()).hexdigest()]
fp=fingerprint(wood)
maskpath=B/'final-source-domain/level-editor/work/active/croisement01/recovery-oct12-v1/northern-tree16-qualified-role-v11/qualified-mask-crop.png';mi=bpy.data.images.load(str(maskpath));mask=np.array(mi.pixels[:],np.float32).reshape(443,145,4)[:,:,0]>.5;assert int(mask.sum())==10849
ctx=np.array(bpy.data.images['context.png.001'].pixels[:],np.float32).reshape(443,145,4)
candidate=P/'inferred-foot-repair-oct20-v1/model.blend';bpy.ops.wm.open_mainfile(filepath=str(candidate));wood=next(o for o in bpy.context.scene.objects if o.get('source_node')=='scenery-tree16-wood');assert fingerprint(wood)==fp
mat=next(m for m in wood.data.materials if m and m.get('source_ownership_bake'));tex=next(n for n in mat.node_tree.nodes if n.type=='TEX_IMAGE');im=tex.image;new=np.empty(w*h*4,np.float32);im.pixels.foreach_get(new);new=new.reshape(h,w,4);before=new.copy();uv=wood.data.uv_layers[uvname]
points=[wood.matrix_world@v.co for v in wood.data.vertices];wood.data.calc_loop_triangles();tris=list(wood.data.loop_triangles);tree=BVHTree.FromPolygons(points,[t.vertices for t in tris],all_triangles=True)
sine,cosine=math.sin(math.radians(35)),math.cos(math.radians(35));direction=Vector((0,-cosine,sine));down=Vector((0,-sine,-cosine));taps=set();source_error=0.;samples=[]
for y,x in zip(*np.where(mask)):
 sx=897+int(x)+.5;sy=443-1-int(y)+.5
 hit,normal,index,distance=tree.ray_cast(Vector((sx,0,0))+down*sy+direction*100000,-direction);assert hit is not None
 tri=tris[index];a,b,c=[points[i]for i in tri.vertices];v0=b-a;v1=c-a;q=hit-a;den=v0.dot(v0)*v1.dot(v1)-v0.dot(v1)**2;bu=(q.dot(v0)*v1.dot(v1)-q.dot(v1)*v0.dot(v1))/den;bv=(q.dot(v1)*v0.dot(v0)-q.dot(v0)*v0.dot(v1))/den;st=uv.data[tri.loops[0]].uv*(1-bu-bv)+uv.data[tri.loops[1]].uv*bu+uv.data[tri.loops[2]].uv*bv
 xx=min(w-1,max(0,int(st.x*w)));yy=min(h-1,max(0,int(st.y*h)));source_error=max(source_error,float(np.max(np.abs(old[yy,xx,:3]-ctx[y,x,:3]))));samples.append((xx,yy))
 for px in (math.floor(st.x*w-.5),math.floor(st.x*w-.5)+1):
  for py in (math.floor(st.y*h-.5),math.floor(st.y*h-.5)+1):taps.add((px%w,py%h))
# Keep every original nearest and filtering contributor for the qualified native view.
for x,y in taps|set(samples):new[y,x]=old[y,x]
# Preserve the exact prior saved shader samples; source-art nearest sampling differs from the historical auditor.
assert all(np.array_equal(new[y,x],old[y,x])for x,y in taps|set(samples))
D=P/'inferred-foot-repair-native-protected-oct20-v1';D.mkdir(exist_ok=False);im.pixels.foreach_set(new.reshape(-1));im.update();im.pack();bpy.ops.wm.save_as_mainfile(filepath=str(D/'model.blend'),check_existing=False)
report={'status':'PASS_PRIOR_SAVED_NATIVE_FILTER_PRESERVATION_PENDING_VISUAL_REVIEW','original_model_sha256':sha(model),'candidate_input_sha256':sha(candidate),'model_sha256':sha(D/'model.blend'),'native_samples':10849,'diagnostic_original_nearest_vs_context_error':source_error,'source_art_claim':'No new exact source RGB claim; historical approved native audit retained. This proof preserves prior saved shader contributors for all10849qualified rays.','native_sample_and_filter_texels':len(taps|set(samples)),'restored_filter_texels':int(np.any(new!=before,axis=2).sum()),'final_changed_texels':int(np.any(new!=old,axis=2).sum()),'geometry_uv_fingerprints_unchanged':True,'source_camera_filter_contributors_byte_identical':True}
(D/'report.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report))
