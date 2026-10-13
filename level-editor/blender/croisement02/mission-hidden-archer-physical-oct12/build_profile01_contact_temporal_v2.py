"""Fourteen pinned native appearances on bounded physical contact bodies."""
from pathlib import Path
import ast,copy,io,json,struct,sys
import numpy as np
from PIL import Image
from build_retained_receiver_leaf_proof import load,arr,sha
from audit_retained_receiver_leaf_proof import image_bytes
from qualify import matrix
ROOT=Path(__file__).resolve().parents[4];B=ROOT/'level-editor/work/active/croisement02/profile01-current-input-v1';OUT=B/'contact-candidate-v5/temporal-v1';OUT.mkdir(exist_ok=False)
source=B/'contact-candidate-v5/initial.glb';base,raw=load(source);before=sha(source);original,original_bin=load(B/'source-role-components-v1/tree00-source-components.glb');report=json.loads((source.parent/'report.json').read_text());selected=report['replaced_original_front_triangles'];context=ROOT/'level-editor/work/active/croisement02/full-parent-attachment-context-v1';native_frames=json.loads((context/'native-frames.json').read_text());plan=json.loads((B/'contact-physical-plan-v1/source-and-depth-plan.json').read_text());sampler=base['animations'][0]['samplers'][0];times=arr(base,raw,sampler['input']).ravel();weights=arr(base,raw,sampler['output']).reshape(len(times),13);assert len(times)==15
recipe=Path(__file__).with_name('audit_sprig_full_scene_first_hit.py');fn=next(n for n in ast.parse(recipe.read_text()).body if isinstance(n,ast.FunctionDef)and n.name=='trace');exec(compile(ast.Module(body=[fn],type_ignores=[]),str(recipe),'exec'));r=np.deg2rad(35);cache={};sys.argv.append('--respect-sidedness')
# Preserve all observed coverage of the replaced original surfaces across poses.
isolated=copy.deepcopy(original);p=isolated['meshes'][0]['primitives'][0];ix=arr(original,original_bin,p['indices']).reshape(-1,3);extra=np.asarray(ix[selected].ravel(),dtype='<u4').tobytes();temp=original_bin+b'\0'*((-len(original_bin))%4);isolated['bufferViews'].append(dict(buffer=0,byteOffset=len(temp),byteLength=len(extra)));isolated['accessors'].append(dict(bufferView=len(isolated['bufferViews'])-1,componentType=5125,count=len(extra)//4,type='SCALAR'));p['indices']=len(isolated['accessors'])-1;isolated['meshes'][0]['primitives']=[p];temp+=extra
# This diagnostic region encloses selected source surfaces and their animation;
# it is only an alpha preservation canvas, never a narrowed acceptance domain.
yy,xx=np.mgrid[108:146,164:216];points=np.c_[xx.ravel()+.5,yy.ravel()+.5];union=np.zeros(len(points),bool);coverage=[]
for frame in range(14):
 _,colors,_=trace(isolated,temp,[0],frame,points);mask=colors[:,3]>0;union|=mask;coverage.append(int(mask.sum()))
bg_path=ROOT/'level-editor/library/mission-states/croisement02/resources/df7939d17d06ef4a9a930aeefafb8c9571b9bfc5dd982c2b39f4c04b0e2b58d2.png';background=np.array(Image.open(bg_path).convert('RGBA'));receiver=background.copy();receiver[:,:,3]=0;receiver[yy.ravel(),xx.ravel(),3]=union*255;receiver_gray=receiver.copy();receiver_gray[:,:,:3]=128
rows=[]
for frame,source_frame in enumerate(native_frames):
 d=copy.deepcopy(base);binary=bytearray(raw)
 def blob(value):
  binary.extend(b'\0'*((-len(binary))%4));d['bufferViews'].append(dict(buffer=0,byteOffset=len(binary),byteLength=len(value)));binary.extend(value);return len(d['bufferViews'])-1
 def values(value,kind):
  v=np.asarray(value,dtype='<f4');a=dict(bufferView=blob(v.tobytes()),componentType=5126,count=len(v),type=kind)
  if kind=='VEC3':a.update(min=v.min(0).tolist(),max=v.max(0).tolist())
  d['accessors'].append(a);return len(d['accessors'])-1
 def material(name,pixels):
  output=io.BytesIO();Image.fromarray(pixels).save(output,format='PNG');d['images'].append(dict(bufferView=blob(output.getvalue()),mimeType='image/png'));d.setdefault('samplers',[]).append(dict(magFilter=9728,minFilter=9728,wrapS=33071,wrapT=33071));d['textures'].append(dict(source=len(d['images'])-1,sampler=len(d['samplers'])-1));d['materials'].append(dict(name=name,pbrMetallicRoughness=dict(baseColorTexture=dict(index=len(d['textures'])-1),metallicFactor=0,roughnessFactor=1),alphaMode='MASK',alphaCutoff=.5,doubleSided=False,extensions={'KHR_materials_unlit':{}}));return len(d['materials'])-1
 native_path=context/source_frame['image']['path'];assert sha(native_path)==source_frame['image']['sha256'];pixels=np.array(Image.open(native_path).convert('RGBA'));rgb=pixels[:,:,:3].astype(np.uint16);key=((rgb[:,:,0]>>3)<<11)|((rgb[:,:,1]>>2)<<5)|(rgb[:,:,2]>>3);pixels[:,:,3]=((key!=0x7c0)&(key!=31))*255;canvas=Image.new('RGBA',(1792,1152));canvas.paste(Image.fromarray(pixels),tuple(source_frame['top_left']));known=np.array(canvas);gray=known.copy();gray[:,:,:3]=128;known_mat=material('Exact temporal native contact source',known);gray_mat=material('Unapproved temporal rear appearance',gray);receiver_mat=material('Independent static background receiver',receiver);receiver_gray_mat=material('Unapproved receiver rear appearance',receiver_gray)
 for ni,group in [(3,plan['groups'][0]),(5,plan['groups'][1])]:
  mesh=d['meshes'][d['nodes'][ni]['mesh']];position=arr(base,raw,mesh['primitives'][0]['attributes']['POSITION']);centers=np.array([obs['centroid']for obs in group['observations']]);delta=centers-centers[0];world_delta=np.c_[delta[:,0],-np.cos(r)*delta[:,1],np.sin(r)*delta[:,1]];targets=[dict(POSITION=values(np.repeat(change[None,:],len(position),axis=0),'VEC3'))for change in world_delta[1:]];posed=position+world_delta[frame];uv=np.c_[posed[:,0],posed[:,2]*np.sin(r)-posed[:,1]*np.cos(r)]/[1792,1152];uv_id=values(uv,'VEC2')
  for pi,primitive in enumerate(mesh['primitives']):primitive['targets']=copy.deepcopy(targets);primitive['attributes']['TEXCOORD_0']=uv_id;primitive['material']=known_mat if pi==0 else gray_mat
  mesh['weights']=[0]*13;d['animations'][0]['channels'].append(dict(sampler=0,target=dict(node=ni,path='weights')))
 for ni in [4,6]:
  for pi,primitive in enumerate(d['meshes'][d['nodes'][ni]['mesh']]['primitives']):primitive['material']=receiver_mat if pi==0 else receiver_gray_mat
 binary.extend(b'\0'*((-len(binary))%4));d['buffers']=[dict(byteLength=len(binary))];payload=json.dumps(d,separators=(',',':')).encode();payload+=b' '*((-len(payload))%4);target=OUT/f'frame-{frame:02}.glb';target.write_bytes(struct.pack('<III',0x46546c67,2,28+len(payload)+len(binary))+struct.pack('<II',len(payload),0x4e4f534a)+payload+struct.pack('<II',len(binary),0x004e4942)+binary);roles=json.loads((source.parent/'components.json').read_text());roles['model_sha256']=sha(target);role_path=OUT/f'components-{frame:02}.json';role_path.write_text(json.dumps(roles,indent=2)+'\n');rows.append(dict(frame=frame,clip_time=float(times[frame]),model=dict(path=str(target),sha256=sha(target)),components=dict(path=str(role_path),sha256=sha(role_path)),native_source_sha256=source_frame['image']['sha256']));print(frame,flush=True)
assert sha(source)==before
(OUT/'report.json').write_text(json.dumps(dict(status='PRIVATE_ALL14_CONTACT_MODELS_REQUIRE_CPU_GPU_AND_GEOMETRY_REVIEW',source_model_sha256=before,frames=rows,receiver_original_coverage_per_pose=coverage,receiver_observed_union_pixels=int(union.sum()),owner_motion='Rigid local translation from each independent source fragment centroid; inferred physical motion, exact float32 inherited STEP keys retained.',limits=['Receiver alpha preserves union of original replaced-surface observations; this is explicitly disclosed inferred static coverage, not a changed acceptance domain.','All original retained surface positions/materials/morphs remain unchanged.','New rear appearance gray and unapproved.','All14 CPU, actual loader weights, saved context and actual GPU remain required.']),indent=2)+'\n')
