"""Private candidate export only; authored scenery, never a guessed native obstacle."""
from pathlib import Path
import hashlib,json,sys
import bpy
P=Path(__file__).resolve().parent;W=Path.cwd();B=P.parent/'tree16-root-input-oct19-v1';rel='level-editor/work/active/croisement01/operations/approved-next24-next25-integration-v1/tree16-contrasting-inputs-v3/combined-candidate-v2';model=P/'inferred-foot-contour-filter-repair-oct20-v1/model.blend';sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
for row in json.loads((B/'transfer.json').read_text())['files']:assert sha(B/row['relative'])==row['sha256']
assert sha(model)=='11a6375ababe77187244e8359446aad160bfe1ebfd7a013c02cb07865fe7acc3'
bpy.ops.wm.open_mainfile(filepath=str(model));objects=[o for o in bpy.context.scene.objects if o.type=='MESH'and not o.hide_render]
assert len(objects)==2 and {o.get('source_node')for o in objects}=={'scenery-tree16-wood','foliage-tree16-inferred-crown'}
for o in objects:
 assert o.get('asset_group')=='croisement01-tree-16'
 assert all(o.get(k)is None for k in ['source_obstacle','mission_patch_profile','obstacle_local_game'])

import struct,numpy as np
out=P/'export-foot-repair-v1';path=out/'model.glb';raw=path.read_bytes();jlen=struct.unpack_from('<I',raw,12)[0];doc=json.loads(raw[20:20+jlen]);binary=raw[28+jlen:]
records=[]
for o in objects:
 mat=next(m for m in o.data.materials if m and (m.get('foliage_physical_opacity') or m.get('source_ownership_bake')))
 im=next(n.image for n in mat.node_tree.nodes if n.type=='TEX_IMAGE' and n.image)
 candidates=[m for m in doc['materials']if m.get('extras',{}).get('foliage_physical_opacity')==mat.get('foliage_physical_opacity') and m.get('extras',{}).get('source_ownership_bake')==mat.get('source_ownership_bake')]
 assert len(candidates)==1
 gm=candidates[0];info=gm['pbrMetallicRoughness']['baseColorTexture'];ii=doc['textures'][info['index']]['source'];image=doc['images'][ii];bv=doc['bufferViews'][image['bufferView']];data=binary[bv.get('byteOffset',0):bv.get('byteOffset',0)+bv['byteLength']]
 packed=bytes(im.packed_file.data);same=hashlib.sha256(data).hexdigest()==hashlib.sha256(packed).hexdigest()
 temp=out/('readback-image-'+str(ii)+'.png');temp.write_bytes(data);loaded=bpy.data.images.load(str(temp),check_existing=False)
 aa=np.empty(len(im.pixels),np.float32);bb=np.empty(len(loaded.pixels),np.float32);im.pixels.foreach_get(aa);loaded.pixels.foreach_get(bb)
 assert list(im.size)==list(loaded.size) and aa.shape==bb.shape
 maxerr=float(np.max(np.abs(aa-bb)));assert maxerr<=1e-7,'Exported image pixels differ'
 records.append({'source_node':o['source_node'],'source_image':im.name,'glb_image':ii,'packed_bytes_identical':same,'rgba_max_error':maxerr,'size':list(im.size),'source_packed_sha256':hashlib.sha256(packed).hexdigest(),'glb_png_sha256':hashlib.sha256(data).hexdigest()})
 bpy.data.images.remove(loaded);temp.unlink()
assert len(records)==2
nodes=[n for n in doc['nodes']if n.get('name') in ('scenery-tree16-wood','foliage-tree16-inferred-crown')]
assert len(nodes)==2 and next(n for n in nodes if n['name']=='scenery-tree16-wood')['extras']['scenery'] is True
assert all('source_obstacle'not in n.get('extras',{})for n in doc['nodes'])
report={'status':'PASS_PRIVATE_EXPORT_READBACK','source_model_sha256':sha(model),'glb_sha256':sha(path),'images':records,'authored_scenery_not_native_obstacle':True,'canonical_changes':False,'remaining':'Thin inferred foot rim, final native composite and root runtime review'}
(out/'readback-proof.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report))
