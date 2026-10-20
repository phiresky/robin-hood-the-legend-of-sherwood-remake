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
wood=next(o for o in objects if o['source_node']=='scenery-tree16-wood');mat=next(m for m in wood.data.materials if m and m.get('source_ownership_bake'));im=next(n.image for n in mat.node_tree.nodes if n.type=='TEX_IMAGE');w,h=im.size;old=np.array(im.pixels[:],np.float32).reshape(h,w,4)
source=P/'inferred-foot-repair-native-protected-oct20-v1/model.blend';bpy.ops.wm.open_mainfile(filepath=str(source));wood=next(o for o in bpy.context.scene.objects if o.get('source_node')=='scenery-tree16-wood');mat=next(m for m in wood.data.materials if m and m.get('source_ownership_bake'));im=next(n.image for n in mat.node_tree.nodes if n.type=='TEX_IMAGE');data=np.array(im.pixels[:],np.float32).reshape(h,w,4);new=data.copy();changed=np.any(data[:,:,:3]!=old[:,:,:3],axis=2)
prov=np.load(P.parent/'tree16-foot-provenance-input-oct20-v1/1f761fdd8845cbbb49ba.npz')['ownership'];diag=json.loads((P/'foot-exact-uv-oct20-v1.json').read_text());taps={tuple(t['xy'])for s in diag['samples']for t in s['linear_taps']};updates=[]
for x,y in taps:
 if prov[y,x]==1 or changed[y,x]:continue
 donors=[((xx-x)**2+(yy-y)**2,xx,yy)for yy in range(max(0,y-3),min(h,y+4))for xx in range(max(0,x-3),min(w,x+4))if changed[yy,xx]]
 if not donors:continue
 dist,xx,yy=min(donors);new[y,x,:3]=data[yy,xx,:3];updates.append({'target':[x,y],'donor':[xx,yy],'distance_squared':dist,'previous_provenance':int(prov[y,x])})
assert np.array_equal(old[prov==1],new[prov==1]) and np.array_equal(data[:,:,3],new[:,:,3]);assert len(updates)<608
D=P/'inferred-foot-contour-filter-repair-oct20-v1';D.mkdir(exist_ok=False);im.pixels.foreach_set(new.reshape(-1));im.update();im.pack();bpy.ops.wm.save_as_mainfile(filepath=str(D/'model.blend'),check_existing=False);report={'status':'PRIVATE_CONTOUR_FILTER_REPAIR_PENDING_NATIVE_AUDIT','source_candidate_sha256':sha(source),'model_sha256':sha(D/'model.blend'),'changed_contour_filter_texels':len(updates),'selection':'Exact terrain-plane triangle intersection bilinear contributors only; donor nearest already-repaired texel within3pixel square','protected_changed':0,'alpha_changed':False,'updates':updates};(D/'report.json').write_text(json.dumps(report,indent=2)+'\n');print('CONTOUR_FILTER_REPAIRED',len(updates),sha(D/'model.blend'))
