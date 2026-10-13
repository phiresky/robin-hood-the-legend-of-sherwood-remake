"""Separate retained crown and wood coverage over the unchanged initial source."""
from pathlib import Path
import ast,json,io,sys,hashlib
import numpy as np
from PIL import Image
from build_retained_receiver_leaf_proof import load,arr,sha
from audit_retained_receiver_leaf_proof import image_bytes
from qualify import matrix
ROOT=Path(__file__).resolve().parents[4];B=ROOT/'level-editor/work/active/croisement02/profile01-current-input-v1';OUT=B/'contact-candidate-v4/initial-cpu-v2';OUT.mkdir(exist_ok=False);r=np.deg2rad(35);cache={}
# Reuse the established nearest ray diagnostic without executing its old job.
recipe=Path(__file__).with_name('audit_sprig_full_scene_first_hit.py');tree=ast.parse(recipe.read_text());function=next(n for n in tree.body if isinstance(n,ast.FunctionDef)and n.name=='trace');exec(compile(ast.Module(body=[function],type_ignores=[]),str(recipe),'exec'));sys.argv.append('--respect-sidedness')
model=B/'contact-candidate-v4/initial.glb';d,b=load(model);source=B/'source-body-review-input-v1/known-source.png';info=json.loads((source.parent/'source.json').read_text());a=np.array(Image.open(source));yy,xx=np.where(a[:,:,3]>0);points=np.c_[xx+info['top_left'][0]+.5,yy+info['top_left'][1]+.5];assert len(points)==3367
nativebase=ROOT/'level-editor/work/active/croisement02/full-parent-attachment-context-v1';frames=json.loads((nativebase/'native-frames.json').read_text());f=frames[0];native=np.array(Image.open(nativebase/f['image']['path']).convert('RGBA'));assert sha(nativebase/f['image']['path'])==f['image']['sha256'];rgb=native[:,:,:3].astype(np.uint16);key=((rgb[:,:,0]>>3)<<11)|((rgb[:,:,1]>>2)<<5)|(rgb[:,:,2]>>3);native[:,:,3]=((key!=0x7c0)&(key!=31))*255;expected=np.zeros((len(points),4),np.uint8);ij=np.floor(points-np.array(f['top_left'])).astype(int);inside=(ij[:,0]>=0)&(ij[:,1]>=0)&(ij[:,0]<native.shape[1])&(ij[:,1]<native.shape[0]);expected[inside]=native[ij[inside,1],ij[inside,0]];assert int((expected[:,3]>0).sum())==11,'Independent original source placement disagrees'
cd,cc,cg=trace(d,b,[0,3,5],0,points);wd,wc,wg=trace(d,b,[1,2,4,6],0,points);native_owner=expected[:,3]>0;crown=np.isfinite(cd);wood=np.isfinite(wd);visible_crown=crown&(cd>=wd);positions=lambda mask:points[mask].tolist()
report=dict(status='CPU_INITIAL_SOURCE_ROLE_DIAGNOSIS_NOT_GPU',model_sha256=sha(model),source_sha256=sha(source),native_sha256=f['image']['sha256'],frame=0,patch_body_pixels=len(points),native_crown_overlap=int(native_owner.sum()),isolated_crown_overlap=int(crown.sum()),isolated_wood_overlap=int(wood.sum()),visible_crown_overlap=int(visible_crown.sum()),crown_extra_native_visible_positions=positions(crown&~native_owner),crown_missing_native_positions=positions(~crown&native_owner),native_crown_rgba_difference_positions=positions(crown&native_owner&np.any(cc!=expected,axis=1)),wood_outside_native_crown_positions=positions(wood&~native_owner),limits=['Ideal nearest CPU coverage respects sidedness; no actual GPU proof or4bit raster claim.','Static wood does not belong to the animated native crown draw role; this does not decide whether its physical occlusion is correct.','Unchanged initial patch3367 source centers are the domain; no candidate-derived narrowing.','Full3D depth versus source-order compositing and other13loop poses remain separate gates.'])

original_doc,original_bin=load(B/'source-role-components-v1/tree00-source-components.glb')
original_depth,original_rgba,_=trace(original_doc,original_bin,[0,1,2],0,points)
background_path=ROOT/'level-editor/library/mission-states/croisement02/resources/df7939d17d06ef4a9a930aeefafb8c9571b9bfc5dd982c2b39f4c04b0e2b58d2.png'
background=np.array(Image.open(background_path).convert('RGBA'))[points[:,1].astype(int),points[:,0].astype(int)]
full_depth=np.maximum(cd,wd);full_rgba=np.where((cd>=wd)[:,None],cc,wc);scope=np.isfinite(original_depth);desired=np.where(native_owner[:,None],expected,background)
report['original_full_scope_pixels']=int(scope.sum())
report['full_missing_original_coverage_positions']=positions(scope&~np.isfinite(full_depth))
report['full_native_background_rgba_difference_positions']=positions(scope&np.any(full_rgba!=desired,axis=1))
report['background_sha256']=sha(background_path)
report['full_original_rgba_change_positions']=positions(scope&np.any(full_rgba!=original_rgba,axis=1))
original_wood_depth,original_wood_rgba,_=trace(original_doc,original_bin,[1,2],0,points)
report['retained_wood_rgba_change_positions']=positions(np.isfinite(original_wood_depth)&np.any(wc!=original_wood_rgba,axis=1))
(OUT/'report.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps({k:v for k,v in report.items()if not isinstance(v,list)}))
