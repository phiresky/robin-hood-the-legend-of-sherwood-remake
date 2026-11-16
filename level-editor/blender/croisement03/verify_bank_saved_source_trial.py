"""Reopen both bank files and verify exact declared source additions with retained geometry."""
import sys,json,hashlib
from pathlib import Path
import bpy,numpy as np
from PIL import Image
old,new,source,out,pool=map(Path,sys.argv[sys.argv.index('--')+1:]);assert not out.exists();sys.path.insert(0,str(Path(__file__).resolve().parents[3]/'level-editor/refinement'));from render_slots import acquire,release
assert int(next(l.split()[1]for l in Path('/proc/meminfo').read_text().splitlines()if l.startswith('MemAvailable:')))*1024>=10*1024**3
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
def geometry(folder):
 bpy.ops.wm.open_mainfile(filepath=str((folder/'worker.blend').resolve()));bpy.context.view_layer.update();rows={}
 for o in bpy.context.scene.objects:
  if o.type!='MESH':continue
  data={'vertices':[list(v.co)for v in o.data.vertices],'polygons':[list(p.vertices)for p in o.data.polygons],'matrix':[list(r)for r in o.matrix_world],'hide_render':o.hide_render,'parent':o.parent.name if o.parent else None};rows[o.name]=hashlib.sha256(json.dumps(data,sort_keys=True).encode()).hexdigest()
 return rows
def atlas(folder):
 layout=json.loads((folder/'atlas-layout.json').read_text());im=np.array(Image.open(folder/'exact-native-stone-atlas.png').convert('RGBA'));rows={}
 for t in layout['tiles']:
  block=im[t['ay']:t['ay']+t['h'],t['ax']:t['ax']+t['w']];ys,xs=np.where(block[:,:,3]>0)
  for y,x in zip(ys,xs):rows[(t['name'],t['face'],int(t['l']+x),int(t['t']+y))]=tuple(block[y,x])
 return rows
acquire(directory=pool)
try:
 a=geometry(old);b=geometry(new);assert a==b;oa=atlas(old);na=atlas(new);assert all(na.get(k)==v for k,v in oa.items());domain=lambda p:{(k[0],k[2],k[3])for k in p};added=set(na)-set(oa);expected={(r['object'],r['face'],*r['xy'])for r in json.loads((new/'receipt.json').read_text())['accepted']};assert added==expected;assert domain(oa)<=domain(na);src=np.array(Image.open(source).convert('RGBA'));assert all(v==tuple(src[k[3],k[2]])for k,v in na.items());out.write_text(json.dumps({'status':'PASS_REOPENED_GEOMETRY_EXACT_DECLARED_SOURCE_ADDITIONS_AND_RGBA','old_sha256':sha(old/'worker.blend'),'new_sha256':sha(new/'worker.blend'),'geometry_objects':a,'old_face_samples':len(oa),'new_face_samples':len(na),'same_component_source_pixels':len(domain(na)),'unique_xy':len({(k[2],k[3])for k in na}),'new_source_pixels':len({(k[2],k[3])for k in added}),'cross_component_assignments':0},indent=2)+'\n');print({'objects':len(a),'old_face_samples':len(oa),'new_face_samples':len(na)})
finally:release()
