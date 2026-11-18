"""Ray-test pinned tree wood and alpha-cut foliage for source-context diagnostics."""
from pathlib import Path
import sys,json,hashlib,struct,shutil
import numpy as np
import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree
R=Path.cwd();sys.path.insert(0,str(R/'level-editor/refinement'))
from render_slots import acquire,release
D=R/'level-editor/work/active/croisement02/log-trap-completion-oct13-v1';T=D/'root-native-composition-transfer-oct20-v1/tree30';O=D/(sys.argv[sys.argv.index('--')+1] if '--' in sys.argv else 'tree30-full-alpha-depth-oct20-v2');O.mkdir(exist_ok=False);manifest=json.loads((T/'manifest.json').read_text());path=T/'3d-assets/croisement02/croisement02-tree-30/model.glb';raw=path.read_bytes();n=struct.unpack_from('<I',raw,12)[0];gltf=json.loads(raw[20:20+n]);materials={m['name']:m for m in gltf['materials']}
acquire(directory=Path('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/level-editor/work/needs-review/lincoln-refinement/render-slots'))
try:
 available=int(next(l.split()[1]for l in Path('/proc/meminfo').read_text().splitlines()if l.startswith('MemAvailable:')))*1024;assert min(shutil.disk_usage(R).free,available)>10*1024**3
 bpy.ops.wm.read_factory_settings(use_empty=True);bpy.ops.import_scene.gltf(filepath=str(path));bpy.context.view_layer.update();origin=Vector(manifest['descriptor_source_origin_scene']);vertices=[];faces=[];details=[];textures={}
 for obj in bpy.data.objects:
  if obj.type!='MESH':continue
  obj.data.calc_loop_triangles();start=len(vertices);world=[obj.matrix_world@v.co+origin for v in obj.data.vertices];vertices.extend(world)
  for tri in obj.data.loop_triangles:
   ids=list(tri.vertices);faces.append([start+i for i in ids]);mat=obj.data.materials[tri.material_index];meta=materials[mat.name];image=next((n.image for n in mat.node_tree.nodes if n.type=='TEX_IMAGE' and n.image),None);alpha=meta.get('alphaMode')=='MASK'
   if alpha and image.name not in textures:
    w,h=image.size;pixels=np.empty(w*h*4,dtype=np.float32);image.pixels.foreach_get(pixels);textures[image.name]=pixels.reshape(h,w,4)[:,:,3]
   uv=np.array([obj.data.uv_layers.active.data[k].uv[:]for k in tri.loops]);p=np.array([world[i][:]for i in ids]);edge=np.stack([p[1]-p[0],p[2]-p[0]]);gram=edge@edge.T;inverse=np.linalg.pinv(gram);details.append((alpha,meta.get('doubleSided',False),float(meta.get('alphaCutoff',.5)),textures.get(image.name)if alpha else None,uv,p[0],edge,inverse,'wood 116' in obj.name,meta.get('extras',{}).get('foliage_observed'),gltf.get('samplers',[{}])[gltf['textures'][meta.get('pbrMetallicRoughness',{}).get('baseColorTexture',{}).get('index',0)].get('sampler',0)].get('magFilter',9729)))
 bvh=BVHTree.FromPolygons(vertices,faces,all_triangles=True);S=np.sin(np.deg2rad(35));C=np.cos(np.deg2rad(35));ray=Vector([0,-C,S]);depth=np.full((237,256),-np.inf);kind=np.zeros((237,256),np.uint8);stepsmax=0
 for y in range(237):
  for x in range(256):
   base=Vector([390+x+.5,-S*(441+y+.5),-C*(441+y+.5)]);start=base+ray*10000
   for step in range(256):
    point,normal,index,distance=bvh.ray_cast(start,-ray,20000)
    if point is None:break
    alpha,double,cutoff,pixels,uv,p0,edge,inverse,wood,observed,filter_mode=details[index];accept=double or normal.dot(ray)>0
    if accept and alpha:
     coeff=inverse@(edge@(np.array(point)-p0));coord=uv[0]+coeff[0]*(uv[1]-uv[0])+coeff[1]*(uv[2]-uv[0]);h,w=pixels.shape;fx=(coord[0]%1)*w-.5;fy=(coord[1]%1)*h-.5;ix=int(np.floor(fx));iy=int(np.floor(fy));dx=fx-ix;dy=fy-iy;a=(pixels[iy%h,ix%w]*(1-dx)+pixels[iy%h,(ix+1)%w]*dx)*(1-dy)+(pixels[(iy+1)%h,ix%w]*(1-dx)+pixels[(iy+1)%h,(ix+1)%w]*dx)*dy;a=pixels[int(np.floor((coord[1]%1)*h))%h,int(np.floor((coord[0]%1)*w))%w] if filter_mode==9728 else a;accept=a>=cutoff
    if accept:depth[y,x]=point.dot(ray);kind[y,x]=1 if wood else 2 if observed else 3;break
    start=point-ray*.0001
   else:raise RuntimeError(f'Ray retry bound at {x}/{y}')
   stepsmax=max(stepsmax,step)
  if y%40==0:print('row',y,flush=True)
 np.savez_compressed(O/'depth.npz',depth=depth,kind=kind);(O/'manifest.json').write_text(json.dumps({'tree_sha256':hashlib.sha256(raw).hexdigest(),'source_origin_scene':list(origin),'coverage_pixels':int((kind>0).sum()),'wood_front_pixels':int((kind==1).sum()),'foliage_front_pixels':int((kind>=2).sum()),'observed_foliage_front_pixels':int((kind==2).sum()),'inferred_foliage_front_pixels':int((kind==3).sum()),'max_ray_retries':stepsmax,'method':'Actual triangles, one-sided foliage, image alpha with declared glTF magnification filter and mask cutoff. Pixel centers; no native mask clipping.','limitations':['No multisampling or mipmap minification at foliage edges; uses declared magnification filter.','This diagnoses geometry visibility; the native FX has prepainted holes rather than runtime tree masking.']},indent=2)+'\n')
finally:release()
