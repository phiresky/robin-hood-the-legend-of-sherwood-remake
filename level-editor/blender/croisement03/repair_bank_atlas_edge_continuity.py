"""Private same-component source continuity trial at shared mesh boundaries."""
import sys,json,math,hashlib,shutil
from pathlib import Path
import bpy,numpy as np
from PIL import Image
args=sys.argv[sys.argv.index('--')+1:];folder,source,out,pool=map(Path,args);assert not out.exists();sys.path.insert(0,str(Path(__file__).resolve().parents[3]/'level-editor/refinement'));from render_slots import acquire,release
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
def guard():
 assert int(next(l.split()[1]for l in Path('/proc/meminfo').read_text().splitlines()if l.startswith('MemAvailable:')))*1024>=10*1024**3
 assert shutil.disk_usage(out.parent).free>=10*1024**3
S=math.sin(math.radians(35));C=math.cos(math.radians(35));ray=np.array([0,-C,S]);guard();acquire(directory=pool)
try:
 guard();model=folder/'worker.blend';pin=sha(model);bpy.ops.wm.open_mainfile(filepath=str(model.resolve()));scene=bpy.context.scene;layout=json.loads((folder/'atlas-layout.json').read_text());old=np.array(Image.open(folder/'exact-native-stone-atlas.png').convert('RGBA'));src=np.array(Image.open(source).convert('RGBA'));assign={};details=[];geometry={};cache={}
 for tile in layout['tiles']:
  block=old[tile['ay']:tile['ay']+tile['h'],tile['ax']:tile['ax']+tile['w']];ys,xs=np.where(block[:,:,3]>0);assign[(tile['name'],tile['face'])]=set(zip((xs+tile['l']).tolist(),(ys+tile['t']).tolist()))
 original={k:set(v)for k,v in assign.items()};unique=set(p for ps in assign.values()for p in ps);assert unique, "Frozen atlas must contain protected source samples"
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
 def sample(tris,point,tolerance):
  hits=[]
  for world,screen,inv in tris:
   bc=inv@(point-screen[0]);weights=np.array([1-bc.sum(),*bc]);edges=np.roll(screen,-1,axis=0)-screen;area=abs(np.linalg.det(np.stack((screen[1]-screen[0],screen[2]-screen[0]))));alt=area/np.linalg.norm(np.array([screen[2]-screen[1],screen[0]-screen[2],screen[1]-screen[0]]),axis=1)
   if np.min(weights*alt)>=-tolerance:hits.append((float((weights@world)@ray),float(np.min(weights*alt))))
  return max(hits,default=None)
 for (name,face),pixels in original.items():
  vs,faces,incident,triangles=cache[name];neighbors=set.union(*(incident[v]for v in faces[face]))-{face}
  for x,y in pixels:
   point=np.array([x+.5,y+.5]);base=sample(triangles[face],point,.02)
   if base is None or base[1]>.02:continue
   for other in neighbors:
    hit=sample(triangles[other],point,.02)
    if hit is None or abs(hit[0]-base[0])>.02:continue
    if (x,y)in assign.get((name,other),set()):continue
    assign.setdefault((name,other),set()).add((x,y));details.append({'xy':[x,y],'object':name,'from_face':face,'to_face':other,'depth_difference':hit[0]-base[0],'edge_distance':hit[1]})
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
 assert set(p for ps in assign.values()for p in ps)==unique;assert all(original[k]<=assign[k]for k in original);bpy.ops.wm.save_as_mainfile(filepath=str((out/'worker.blend').resolve()));assert sha(model)==pin
 (out/'atlas-layout.json').write_text(json.dumps({'size':[width,height],'tiles':[{k:v for k,v in t.items()if k!='pixels'}for t in tiles]},indent=2)+'\n');(out/'receipt.json').write_text(json.dumps({'status':'PRIVATE_EDGE_CONTINUITY_TRIAL_REQUIRES_SAVED_RENDER_REVIEW','input_sha256':pin,'model_sha256':sha(out/'worker.blend'),'source_sha256':sha(source),'unique_source_pixels':len(unique),'added_incident_face_samples':len(details),'shared_position_precision':0.00001,'max_projection_edge_tolerance':.02,'max_depth_difference':.02,'changes':details,'limits':['No new source pixels or cross-component assignment','Only shared-position faces at1e-5 precision within0.02 source pixels and0.02 depth units','Geometry, prior samples, and component ownership preserved','Does not resolve unknown source coverage or historical component disagreements']},indent=2)+'\n');print({'added':len(details),'unique_source':len(unique),'atlas':[width,height]})
finally:release()
