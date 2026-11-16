"""Private source trial restricted to exact existing bank atlas tiles and new pixels."""
import sys,json,hashlib,math,shutil
from pathlib import Path
import bpy,numpy as np
from PIL import Image
from mathutils import Vector
folder,source,proposal,out,pool=map(Path,sys.argv[sys.argv.index('--')+1:])
assert pool.name=='render-slots' and pool.parent.name=='lincoln-refinement', 'Only shared render pool is allowed'
assert not out.exists()
sys.path.insert(0,str(Path(__file__).resolve().parents[3]/'level-editor/refinement'))
from render_slots import acquire,release
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
assert int(next(l.split()[1]for l in Path('/proc/meminfo').read_text().splitlines()if l.startswith('MemAvailable:')))*1024>=10*1024**3
assert shutil.disk_usage(out.parent).free>=10*1024**3
pins={str(p):sha(p)for p in [folder/'worker.blend',folder/'atlas-layout.json',folder/'exact-native-stone-atlas.png',source,proposal]}
acquire(directory=pool)
try:
 for p,d in pins.items():assert sha(Path(p))==d
 bpy.ops.wm.open_mainfile(filepath=str((folder/'worker.blend').resolve()));bpy.context.view_layer.update();scene=bpy.context.scene;deps=bpy.context.evaluated_depsgraph_get()
 layout=json.loads((folder/'atlas-layout.json').read_text());tiles={(t['name'],t['face']):t for t in layout['tiles']};atlas=np.asarray(Image.open(folder/'exact-native-stone-atlas.png').convert('RGBA')).copy();old=atlas.copy();src=np.asarray(Image.open(source).convert('RGBA'));mask=np.asarray(Image.open(proposal))>0
 s=math.sin(math.radians(35));c=math.cos(math.radians(35));ray=Vector((0,-c,s));accepted=[];held=[]
 for y,x in zip(*np.where(mask)):
  hit,location,normal,face,obj,matrix=scene.ray_cast(deps,Vector((x+.5,-(y+.5)/s,0))+ray*5000,-ray)
  if not hit:held.append({'xy':[int(x),int(y)],'reason':'no evaluated hit'});continue
  tile=tiles.get((obj.name,face))
  if tile is None:held.append({'xy':[int(x),int(y)],'reason':'receiver has no existing approved tile','object':obj.name,'face':face});continue
  tx,ty=tile['ax']+int(x)-tile['l'],tile['ay']+int(y)-tile['t']
  assert tile['ax']<=tx<tile['ax']+tile['w']and tile['ay']<=ty<tile['ay']+tile['h']
  if atlas[ty,tx,3]:held.append({'xy':[int(x),int(y)],'reason':'existing protected atlas sample'});continue
  atlas[ty,tx]=src[y,x];accepted.append({'xy':[int(x),int(y)],'object':obj.name,'face':face,'texel':[tx,ty]})
 assert np.array_equal(atlas[old[:,:,3]>0],old[old[:,:,3]>0])
 delta=np.any(atlas!=old,axis=-1);assert int(delta.sum())==len(accepted)
 out.mkdir();path=out/'exact-native-stone-atlas.png';Image.fromarray(atlas).save(path);im=bpy.data.images.load(str(path.resolve()));im.pack();material=bpy.data.materials['Private exact-source stone atlas'];next(n for n in material.node_tree.nodes if n.type=='TEX_IMAGE').image=im
 bpy.ops.wm.save_as_mainfile(filepath=str((out/'worker.blend').resolve()));shutil.copyfile(folder/'atlas-layout.json',out/'atlas-layout.json')
 for p,d in pins.items():assert sha(Path(p))==d
 report={'status':'PRIVATE_NEW_SOURCE_TRIAL_REQUIRES_REVIEW','pins':pins,'accepted':accepted,'held':held,'accepted_count':len(accepted),'held_count':len(held),'source_sha256':sha(source),'output_sha256':sha(out/'worker.blend'),'existing_atlas_rgba_exact':True,'geometry_uv_transforms_changed':False,'limits':['Receiver first-hit and narrow source polygon are a hypothesis requiring independent visual review.','Only existing tile pixels were extended; no geometry or UV change.','No canonical changes or approval inferred.']}
 (out/'receipt.json').write_text(json.dumps(report,indent=2)+'\n');print({'accepted':len(accepted),'held':len(held)})
finally:release()
