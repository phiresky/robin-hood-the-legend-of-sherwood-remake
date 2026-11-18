"""Prepare source-constrained fixed camera evidence on the approved static pile."""
from pathlib import Path
import argparse,sys,json,hashlib,math
R=Path(__file__).resolve().parents[3];D=R/'level-editor/work/active/croisement02/log-trap-completion-oct13-v1';P=D/'approved-v46-source-projection-oct20-v1';O=D/'approved-v46-texture-input-oct20-v1';O.mkdir(exist_ok=True)
p=argparse.ArgumentParser();p.add_argument('--shared-pool',type=Path,required=True);a=p.parse_args(sys.argv[sys.argv.index('--')+1:]);sys.path[:0]=[str(R/'level-editor/refinement'),str(R/'level-editor/refinement/blender')];import render_slots
render_slots.acquire(directory=a.shared_pool)
try:
 import bpy,numpy as np
 from PIL import Image
 from scipy.spatial import cKDTree
 from refinement_review import render_review
 bpy.ops.wm.open_mainfile(filepath=str(P/'static-ready-projected.blend'));objects=[o for o in bpy.data.objects if o.type=='MESH'];fit=json.loads((D/'source-short-blunt-left-end-v46/fit.json').read_text());errors=[]
 for obj in objects:
  i=int(obj['source_node'].rsplit('-',1)[1]);v=np.array(fit['custom_vertices'][i],dtype=np.float32);expected=np.c_[v[:,0],-v[:,2],v[:,1]];actual=np.array([obj.matrix_world@x.co for x in obj.data.vertices]);errors.append(float(max(cKDTree(expected).query(actual)[0].max(),cKDTree(actual).query(expected)[0].max())))
 assert max(errors)<1e-5,errors
 image=Image.open(D/'static-ready-source-oct20-v1/static-ready-crop.png').convert('RGBA');padded=Image.new('RGBA',(646,678));padded.paste(image,(390,441));padded.save(O/'source-map-crop-placement.png');rgba=np.array(padded);mask=np.ones_like(rgba)*255;mask[:,:,:3]=(rgba[:,:,3]>0)[:,:,None]*255;Image.fromarray(mask).save(O/'source-alpha-domain.png');sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
 (O/'mask-inventory.json').write_text(json.dumps({'kind':'exact source sprite alpha','masks':[{'index':0,'box_top_left':[0,0],'box_size':[646,678],'png':'source-alpha-domain.png'}]},indent=2)+'\n');(O/'source-masks.json').write_text(json.dumps({'version':1,'mask_inventory':'mask-inventory.json','projections':{'static-ready':{'source_sha256':sha(O/'source-map-crop-placement.png'),'state':'static-ready','assignments':[{'reviewed':True,'source_node':o['source_node'],'mask_indices':[0]}for o in objects]}}},indent=2)+'\n')
 scene=bpy.context.scene;scene.name='Croisement02 static log review';collection=bpy.data.collections['Log frame0 Working'];nodes=[o['source_node']for o in objects];layers=[{'source_path':str(O/'source-map-crop-placement.png'),'receiver_nodes':nodes,'occluder_nodes':nodes,'projection_label':'static-ready'}]
 bpy.ops.wm.save_as_mainfile(filepath=str(O/'model.blend'))
 report=render_review(O/'packet',scene_name=scene.name,collection_name=collection.name,asset_id='croisement02-log-trap-static-ready',source_path=O/'source-map-crop-placement.png',width=384,height=384,projection_layers=layers,source_mask_manifest=O/'source-masks.json')
 (O/'geometry-readback.json').write_text(json.dumps({'geometry_unchanged':True,'maximum_vertex_error':max(errors),'per_body_errors':errors,'approved_glb_sha256':sha(D/'source-short-blunt-left-end-v46/model.glb'),'derived_blend_sha256':sha(O/'model.blend'),'source_projection_sha256':sha(P/'projection.json'),'status':'SAVED_GEOMETRY_READBACK_PASS_SOURCE_REVIEW_PENDING'},indent=2)+'\n')
finally:render_slots.release()
