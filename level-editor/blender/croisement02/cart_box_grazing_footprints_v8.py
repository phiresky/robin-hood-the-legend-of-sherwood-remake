"""Restore native grazing samples within their nearest/bilinear atlas lookup footprints."""
import argparse,hashlib,json,math,struct,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT/'level-editor/refinement'))
from render_slots import acquire,release
p=argparse.ArgumentParser();p.add_argument('--pool',required=True);args=p.parse_args(sys.argv[sys.argv.index('--')+1:]);BASE=ROOT/'level-editor/work/active/croisement02/cart-motion-completion-oct13-v1/north-cart';OUT=BASE/'box-texture-bake-v8';OUT.mkdir(exist_ok=False)
import numpy as np
from PIL import Image
raw=(BASE/'box-texture-bake-v7/candidate.glb').read_bytes();n=struct.unpack_from('<I',raw,12)[0];doc=json.loads(raw[20:20+n]);binary=raw[28+n:]
def accessor(i):
 a=doc['accessors'][i];v=doc['bufferViews'][a['bufferView']];dt={5126:'<f4',5125:'<u4',5123:'<u2'}[a['componentType']];k={'SCALAR':1,'VEC2':2,'VEC3':3}[a['type']];return np.frombuffer(binary,dtype=dt,count=a['count']*k,offset=v.get('byteOffset',0)+a.get('byteOffset',0)).reshape(-1,k)
node=next(x for x in doc['nodes']if x.get('name')=='Detached finite box');pr=doc['meshes'][node['mesh']]['primitives'][0];v=accessor(pr['attributes']['POSITION']).astype(float);uv=accessor(pr['attributes']['TEXCOORD_1']).astype(float);triangles=accessor(pr['indices']).reshape(-1,3);contract=json.loads((ROOT/'level-editor/library/mission-states/croisement02/contracts/Emb09_FoB_JMS-north-cart.json').read_text());e=next(x for x in contract['native']['elements']if x['id']=='target17');f=e['frames'][99];origin=np.array(e['display_position'])+f['offset'];s=math.sin(math.radians(35));c=math.cos(math.radians(35));xy=np.column_stack((v[:,0],v[:,2]*s-v[:,1]*c))-origin;depth=v[:,1]*s+v[:,2]*c;source=np.array(Image.open(BASE/'box-texture-input-v1/source-domain.png').convert('RGBA'));atlas=np.array(Image.open(BASE/'box-texture-bake-v6/box-atlas.png').convert('RGBA'));before=atlas.copy();edits={};samples=[];old_errors=json.loads((BASE/'box-texture-bake-v6/actual-loader-v3/report.json').read_text())['sourceRgbErrors'];assert len(old_errors)==24
for error in old_errors:
 x,y=error['x'],error['y'];hits=[]
 for ti,ids in enumerate(triangles):
  q=xy[ids];m=np.column_stack((q[1]-q[0],q[2]-q[0]));
  if abs(np.linalg.det(m))<1e-12:continue
  b=np.linalg.solve(m,np.array([x+.5,y+.5])-q[0]);weights=np.array([1-b.sum(),*b])
  if weights.min()>=-1e-9:hits.append((weights@depth[ids],ti,weights@uv[ids]))
 _,ti,tuv=max(hits,key=lambda a:a[0]);normal=np.cross(v[triangles[ti][1]]-v[triangles[ti][0]],v[triangles[ti][2]]-v[triangles[ti][0]]);cosine=abs(normal@np.array([0,s,c])/np.linalg.norm(normal));assert cosine<.15;px=tuv[0]*512-.5;py=tuv[1]*384-.5;footprint=[]
 for ty in [math.floor(py),math.floor(py)+1]:
  for tx in [math.floor(px),math.floor(px)+1]:
   color=source[y,x].tolist();assert (tx,ty)not in edits or edits[(tx,ty)]==color,'Conflicting native footprint';assert atlas[ty,tx,3]==0 or atlas[ty,tx].tolist()==color;edits[(tx,ty)]=color;atlas[ty,tx]=color;footprint.append([tx,ty])
 samples.append({'source':[x,y],'triangle':ti,'cosine':cosine,'uv':tuv.tolist(),'footprint':footprint})
Image.fromarray(atlas).save(OUT/'box-atlas.png');assert len(edits)<=96;report={'status':'BOUNDED_NATIVE_LOOKUP_FOOTPRINT_REPAIR','source_samples':24,'changed_atlas_texels':int(np.any(atlas!=before,axis=2).sum()),'footprints':samples,'method':'Each first-hit native pixel center retains its exact source RGBA over its 2x2 bilinear atlas lookup footprint (which includes nearest lookup). Other near-grazing texels retain generated wood; no broad source-pixel projection over grazing face.','limitations':['These are native-resolution sample footprints, not a claim of source detail over the entire grazing face.','Mipmapped/minified views can combine source and inferred texels; appearance and ownership remain explicit.'],'geometry_changed':False};(OUT/'footprint-repair.json').write_text(json.dumps(report,indent=2)+'\n');acquire(directory=args.pool)
try:
 import bpy
 bpy.ops.wm.open_mainfile(filepath=str(BASE/'box-texture-bake-v6/candidate-ready.blend'));box=bpy.context.scene.objects['Detached finite box'];textures=[n for n in box.data.materials[0].node_tree.nodes if n.type=='TEX_IMAGE'];assert len(textures)==1;tex=textures[0];tex.image=bpy.data.images.load(str(OUT/'box-atlas.png'));tex.image.alpha_mode='CHANNEL_PACKED';tex.image.pack();bpy.context.preferences.filepaths.save_version=0;bpy.ops.wm.save_as_mainfile(filepath=str(OUT/'candidate.blend'),compress=True)
 bake=json.loads((BASE/'box-texture-bake-v6/bake.json').read_text());bake.update(status='BOUNDED_GRAZING_SOURCE_REPAIR; review pending',model_sha256=hashlib.sha256((OUT/'candidate.blend').read_bytes()).hexdigest(),atlas_sha256=hashlib.sha256((OUT/'box-atlas.png').read_bytes()).hexdigest(),grazing_repair='footprint-repair.json');(OUT/'bake.json').write_text(json.dumps(bake,indent=2)+'\n')
finally:release()
