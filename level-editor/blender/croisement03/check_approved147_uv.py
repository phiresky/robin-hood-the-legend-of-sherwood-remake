"""Reopen projected material and prove exact source RGBA at every saved receiver UV."""
import sys,json,hashlib,shutil
from pathlib import Path
import bpy,numpy as np
from PIL import Image
from mathutils import Vector
from mathutils.geometry import barycentric_transform
packet,proofpath,out,pool=map(Path,sys.argv[sys.argv.index('--')+1:]);root=Path(__file__).resolve().parents[3];sys.path.insert(0,str(root/'level-editor/refinement'));from render_slots import acquire,release
assert not out.exists();sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest();receipt=json.loads((packet/'receipt.json').read_text());proof=json.loads(proofpath.read_text());model=packet/'worker.blend';assert sha(model)==receipt['model_sha256']
def guard():
 mem={l.split(':')[0]:int(l.split()[1])*1024 for l in Path('/proc/meminfo').read_text().splitlines()};assert mem['MemAvailable']>=10*1024**3;assert shutil.disk_usage(out.parent).free>=10*1024**3
guard();acquire(directory=pool)
try:
 guard();bpy.ops.wm.open_mainfile(filepath=str(model.resolve()));assign={(r['object'],r['face']):r for r in receipt['assignments']};checked=[]
 for row in proof['samples']:
  o=bpy.data.objects[row['receiver']];o.data.calc_loop_triangles();tri=o.data.loop_triangles[row['triangle']];a=assign[(o.name,tri.polygon_index)];uv=o.data.uv_layers[a['uv_layer']];sample=barycentric_transform(Vector(row['world']),*[o.matrix_world@o.data.vertices[i].co for i in tri.vertices],*[Vector((*uv.data[i].uv,0))for i in tri.loops]);im=np.array(Image.open(packet/a['image']).convert('RGBA'));x,y=int(sample.x*im.shape[1]),int((1-sample.y)*im.shape[0]);assert 0<=x<im.shape[1]and 0<=y<im.shape[0];assert im[y,x].tolist()==row['source_rgba'],row;checked.append(row['source'])
 assert len(checked)==147;out.mkdir();(out/'receipt.json').write_text(json.dumps({'status':'PASS147_SAVED_PROJECTED_SOURCE_RGBA','samples':147,'model_sha256':sha(model),'source_receiver_proof_sha256':sha(proofpath),'limitations':['Numeric saved UV/image proof; browser/raster visual review separate.']},indent=2)+'\n');print('PASS147 saved RGBA')
finally:release()
