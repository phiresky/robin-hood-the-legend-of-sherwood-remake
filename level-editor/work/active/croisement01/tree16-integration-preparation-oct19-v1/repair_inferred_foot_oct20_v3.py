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

import numpy as np
from mathutils import Vector
from mathutils.kdtree import KDTree
from collections import Counter
D=P/'inferred-foot-repair-oct20-v1';assert not D.exists()
wood=next(o for o in objects if o['source_node']=='scenery-tree16-wood');mat=next(m for m in wood.data.materials if m and m.get('source_ownership_bake'));tex=next(n for n in mat.node_tree.nodes if n.type=='TEX_IMAGE');im=tex.image;w,h=im.size
uv=wood.data.uv_layers[tex.inputs['Vector'].links[0].from_node.uv_map]
prov=P.parent/'tree16-foot-provenance-input-oct20-v1/1f761fdd8845cbbb49ba.npz';assert sha(prov)=='5375fe110b365db3d2e614de7280005d2f6fe909643062c0f0f4165647097a32';ownership=np.load(prov)['ownership'];assert ownership.shape==(h,w)
old=np.empty(w*h*4,np.float32);im.pixels.foreach_get(old);old=old.reshape(h,w,4);new=old.copy()
wood.data.calc_loop_triangles();points=np.array([list(wood.matrix_world@v.co)for v in wood.data.vertices]);records={};donors=[];targets=[]
for tri in wood.data.loop_triangles:
 if wood.data.materials[tri.material_index]!=mat:continue
 xyz=points[list(tri.vertices)]
 if xyz[:,2].min()>80 or xyz[:,2].max()<-3:continue
 uvs=np.array([list(uv.data[i].uv)for i in tri.loops])*[w,h]
 lo=np.maximum(0,np.floor(uvs.min(axis=0)-.5).astype(int));hi=np.minimum([w-1,h-1],np.ceil(uvs.max(axis=0)-.5).astype(int));a,b,c=uvs;M=np.stack([b-a,c-a],axis=1)
 if abs(np.linalg.det(M))<1e-9:continue
 inv=np.linalg.inv(M)
 for y in range(lo[1],hi[1]+1):
  for x in range(lo[0],hi[0]+1):
   q=inv@(np.array([x+.5,y+.5])-a);weights=np.array([1-q.sum(),q[0],q[1]])
   if min(weights)<-1e-5:continue
   pos=weights@xyz;z=pos[2]
   if z<-3 or z>80:continue
   key=(x,y);records[key]=pos
   if 40<=z<=80 and ownership[y,x]in(1,2):donors.append((key,pos))
   elif -3<=z<35 and ownership[y,x]!=1:targets.append((key,pos))
assert donors and targets
kd=KDTree(len(donors))
for i,(key,pos)in enumerate(donors):kd.insert(Vector(pos),i)
kd.balance();distances=[];changed_physical=[]
for (x,y),pos in targets:
 query=pos.copy();query[2]+=40;_,i,dist=kd.find(Vector(query));assert dist<55,'Nearby bark donor outside bounded local region'
 (dx,dy),dp=donors[i];weight=min(1.,max(0.,(35-pos[2])/15))
 new[y,x,:3]=old[y,x,:3]*(1-weight)+old[dy,dx,:3]*weight
 distances.append(dist);changed_physical.append((x,y))
# Extend repaired edge colors only into unfilled atlas padding, never protected or other generated pixels.
padcount=0
for x,y in changed_physical:
 for yy in range(max(0,y-2),min(h,y+3)):
  for xx in range(max(0,x-2),min(w,x+3)):
   if ownership[yy,xx]==0 and (xx,yy)not in records:
    new[yy,xx,:3]=new[y,x,:3];padcount+=1
changed=np.any(new!=old,axis=2);assert np.array_equal(new[ownership==1],old[ownership==1]);assert np.array_equal(new[:,:,3],old[:,:,3]);print('FOOT_REPAIR_COUNTS',len(targets),int(changed.sum()),padcount,flush=True);assert len(targets)<50000 and np.count_nonzero(changed)<120000

for x,y in [(1626,1844),(2002,2221),(1838,2299),(668,2614),(1892,3068),(66,3250)]:assert np.array_equal(new[y,x],old[y,x])
D.mkdir();im.pixels.foreach_set(new.reshape(-1));im.update();im.pack()
report={'status':'PRIVATE_INFERRED_FOOT_CANDIDATE_PENDING_RENDER_REVIEW','source_sha256':sha(model),'geometry_changed':False,'uv_changed':False,'physical_alpha_changed':False,'protected_atlas_texels_changed':0,'changed_texels':int(changed.sum()),'physical_target_texels':len(targets),'donor_texels':len(donors),'padding_assignments':padcount,'target_world_z':[-3,35],'donor_world_z':[40,80],'method':'Nearest same-tree bark donor at target+40Z, full correction below20Z tapering to zero35Z; unfilled exterior atlas padding only extended2texels','maximum_donor_query_distance':max(distances),'source_rgba_sha256':hashlib.sha256(old.tobytes()).hexdigest(),'candidate_rgba_sha256':hashlib.sha256(new.tobytes()).hexdigest(),'native_source_domain':'10849 prior source pixels; all protected atlas pixels unchanged. Additional native ray audit required.'}
bpy.ops.wm.save_as_mainfile(filepath=str(D/'model.blend'),check_existing=False);report['candidate_model_sha256']=sha(D/'model.blend');(D/'report.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report))
