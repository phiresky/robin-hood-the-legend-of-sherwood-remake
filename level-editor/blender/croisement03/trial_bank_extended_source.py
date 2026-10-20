"""Private bank source projection on evaluated first hits retaining prior samples."""
import sys,json,math,hashlib,shutil
from pathlib import Path
import bpy,numpy as np
from mathutils import Vector
from PIL import Image
args=sys.argv[sys.argv.index('--')+1:];assert len(args) in (5,6);folder,source,proposal,out,pool=map(Path,args[:5]);expected_source_pixels=int(args[5]) if len(args)==6 else 29000;assert pool.name=='render-slots'and pool.parent.name=='lincoln-refinement';assert not out.exists();sys.path.insert(0,str(Path(__file__).resolve().parents[3]/'level-editor/refinement'));from render_slots import acquire,release
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
def guard():
 assert int(next(l.split()[1]for l in Path('/proc/meminfo').read_text().splitlines()if l.startswith('MemAvailable:')))*1024>=10*1024**3
 assert shutil.disk_usage(out.parent).free>=10*1024**3
S=math.sin(math.radians(35));C=math.cos(math.radians(35));ray=np.array([0,-C,S]);guard();acquire(directory=pool)
try:
 guard();model=folder/'worker.blend';pin=sha(model);bpy.ops.wm.open_mainfile(filepath=str(model.resolve()));scene=bpy.context.scene;layout=json.loads((folder/'atlas-layout.json').read_text());old=np.array(Image.open(folder/'exact-native-stone-atlas.png').convert('RGBA'));src=np.array(Image.open(source).convert('RGBA'));assign={};details=[];geometry={};cache={}
 for tile in layout['tiles']:
  block=old[tile['ay']:tile['ay']+tile['h'],tile['ax']:tile['ax']+tile['w']];ys,xs=np.where(block[:,:,3]>0);assign[(tile['name'],tile['face'])]=set(zip((xs+tile['l']).tolist(),(ys+tile['t']).tolist()))
 original={k:set(v)for k,v in assign.items()};unique=set(p for ps in assign.values()for p in ps);assert len(unique)==expected_source_pixels
 for name,_ in assign:
  if name in cache:continue
  o=scene.objects[name];o.data.calc_loop_triangles();vs=np.array([list(o.matrix_world@v.co)for v in o.data.vertices]);faces=[tuple(p.vertices)for p in o.data.polygons];geometry[name]=(vs.tolist(),faces);coordinate_keys=[tuple(round(float(c),5)for c in v)for v in vs];coordinate_faces={key:set()for key in coordinate_keys};incident={i:set()for i in range(len(vs))};triangles={i:[]for i in range(len(faces))}
  for i,f in enumerate(faces):
   for v in f:coordinate_faces[coordinate_keys[v]].add(i)
  for v,key in enumerate(coordinate_keys):incident[v]=coordinate_faces[key]
  for t in o.data.loop_triangles:
   world=vs[list(t.vertices)];screen=np.stack((world[:,0],-world[:,1]*S-world[:,2]*C),axis=1);mat=np.stack((screen[1]-screen[0],screen[2]-screen[0]),axis=1)
   if abs(np.linalg.det(mat))<1e-10:continue
   triangles[t.polygon_index].append((world,screen,np.linalg.inv(mat)))
  cache[name]=(vs,faces,incident,triangles)
 bpy.context.view_layer.update();deps=bpy.context.evaluated_depsgraph_get();mask=np.asarray(Image.open(proposal))>0;held=[]
 for y,x in zip(*np.where(mask)):
  hit,loc,normal,face,obj,matrix=scene.ray_cast(deps,Vector((x+.5,-(y+.5)/S,0))+Vector(ray)*5000,-Vector(ray))
  if not hit or obj.name not in cache:
   held.append({'xy':[int(x),int(y)],'reason':'No frozen bank receiver'});continue
  assert (int(x),int(y))not in unique,'Proposal overlaps protected source domain'
  assign.setdefault((obj.name,face),set()).add((int(x),int(y)));details.append({'xy':[int(x),int(y)],'object':obj.name,'face':face})
 tiles=[]
 for(name,face),pixels in assign.items():
  vs,faces,_,_=cache[name];vs=vs[list(faces[face])];xs=vs[:,0];ys=-vs[:,1]*S-vs[:,2]*C;px,py=zip(*pixels);l=math.floor(min(min(xs),min(px)));t=math.floor(min(min(ys),min(py)));r=math.ceil(max(max(xs),max(px)+1));b=math.ceil(max(max(ys),max(py)+1));tiles.append(dict(name=name,face=face,l=l,t=t,w=r-l,h=b-t,pixels=sorted(pixels)))
 width=max(1024,max(t['w']+4 for t in tiles));cx=cy=rh=0
 for t in sorted(tiles,key=lambda t:(-t['h'],t['name'],t['face'])):
  tw,th=t['w']+4,t['h']+4
  if cx+tw>width:cx=0;cy+=rh;rh=0
  t.update(ax=cx+2,ay=cy+2);cx+=tw;rh=max(rh,th)
 height=cy+rh;assert width*height<=16*1024**2;rgba=np.zeros((height,width,4),dtype=np.uint8)
 for t in tiles:
  for x,y in t['pixels']:rgba[t['ay']+y-t['t'],t['ax']+x-t['l']]=src[y,x]
 out.mkdir();atlas=out/'exact-native-stone-atlas.png';Image.fromarray(rgba).save(atlas);im=bpy.data.images.load(str(atlas.resolve()));im.pack();material=bpy.data.materials['Private exact-source stone atlas'];next(n for n in material.node_tree.nodes if n.type=='TEX_IMAGE').image=im
 for t in tiles:
  o=scene.objects[t['name']];slot=next((i for i,m in enumerate(o.data.materials)if m==material),None)
  if slot is None:o.data.materials.append(material);slot=len(o.data.materials)-1
  p=o.data.polygons[t['face']];p.material_index=slot
  for li in p.loop_indices:
   v=o.matrix_world@o.data.vertices[o.data.loops[li].vertex_index].co;o.data.uv_layers.active.data[li].uv=((t['ax']+v.x-t['l'])/width,1-(t['ay']-v.y*S-v.z*C-t['t'])/height)
 for name,(vs,faces)in geometry.items():
  o=scene.objects[name];assert [list(o.matrix_world@v.co)for v in o.data.vertices]==vs;assert [tuple(p.vertices)for p in o.data.polygons]==faces
 assert set(p for ps in assign.values()for p in ps)==unique|{tuple(r['xy'])for r in details};assert all(original[k]<=assign[k]for k in original);bpy.ops.wm.save_as_mainfile(filepath=str((out/'worker.blend').resolve()));assert sha(model)==pin
 (out/'atlas-layout.json').write_text(json.dumps({'size':[width,height],'tiles':[{k:v for k,v in t.items()if k!='pixels'}for t in tiles]},indent=2)+'\n');(out/'receipt.json').write_text(json.dumps({'status':'PRIVATE_EXTENDED_SOURCE_PROPOSAL_REQUIRES_REVIEW','input_sha256':pin,'model_sha256':sha(out/'worker.blend'),'source_sha256':sha(source),'proposal_sha256':sha(proposal),'prior_unique_source_pixels':len(unique),'new_source_pixels':len(details),'accepted':details,'held':held,'geometry_changed':False,'limits':['Source classification requires independent root review','Original source samples retain exact RGBA and component/face ownership','UVs repacked for added faces; physical geometry unchanged','No canonical writes or approval inferred']},indent=2)+'\n');print({'new':len(details),'held':len(held),'atlas':[width,height]})
finally:release()
