from pathlib import Path
import json,hashlib,os,math
assert os.environ.get('YORK_SAVED_READBACK_ADMITTED')=='1'
import bpy,numpy as np
from mathutils import Vector
R=Path.cwd();L=R/'work/active/york/tree42-worker-resume-v1';I=L/'three-projection-inputs-oct20-v1';O=L/'three-projection-face-audit-oct20-v1';rows=[];toward=Vector((0,-math.cos(math.radians(35)),math.sin(math.radians(35))))
for path in I.rglob('validation.json'):
 d=json.loads(path.read_text());worker=path.parent/'worker.blend';bpy.ops.wm.open_mainfile(filepath=str(worker));faces=[]
 for spec in d['layers'][0]['objects']:
  obj=bpy.data.objects[spec['object']];mesh=obj.data;mesh.calc_loop_triangles();meta=spec['texel_provenance'];provenance=path.parent/'provenance-0'/Path(meta['path']).name;assert hashlib.sha256(provenance.read_bytes()).hexdigest()==meta['sha256'];ownership=np.load(provenance)['ownership'];H,W=ownership.shape
  material=next(m for m in mesh.materials if m and m.get('source_ownership_label')=='exterior');im=next(n.image for n in material.node_tree.nodes if n.type=='TEX_IMAGE'and n.image);assert hashlib.sha256(bytes(im.packed_file.data)).hexdigest()==meta['packed_image_sha256'];pix=np.empty(len(im.pixels),dtype=np.float32);im.pixels.foreach_get(pix);pix=pix.reshape(H,W,4);uvnode=next(n for n in material.node_tree.nodes if n.type=='UVMAP');uv=mesh.uv_layers[uvnode.uv_map]if uvnode.uv_map else mesh.uv_layers.active
  for face in mesh.polygons:
   if mesh.materials[face.material_index]!=material:continue
   used=[]
   for tri in mesh.loop_triangles:
    if tri.polygon_index!=face.index:continue
    p=np.array([uv.data[i].uv for i in tri.loops])*[W,H];lo=np.maximum(np.floor(p.min(axis=0)).astype(int),0);hi=np.minimum(np.ceil(p.max(axis=0)).astype(int),[W,H]);a=p[0];u=p[1]-a;v=p[2]-a;det=u[0]*v[1]-u[1]*v[0]
    if abs(det)<1e-9:continue
    yy,xx=np.mgrid[lo[1]:hi[1],lo[0]:hi[0]];qx=xx+.5-a[0];qy=yy+.5-a[1];b=(qx*v[1]-qy*v[0])/det;c=(u[0]*qy-u[1]*qx)/det;inside=(b>=0)&(c>=0)&(b+c<=1);used.extend((yy[inside]*W+xx[inside]).tolist())
   ids=np.unique(used).astype(int)
   if not len(ids):continue
   values=ownership.reshape(-1)[ids];rgb=pix.reshape(-1,4)[ids,:3];worldnormal=(obj.matrix_world.to_3x3().inverted().transposed()@face.normal).normalized();faces.append({'node':obj.get('source_node'),'object':obj.name,'face':face.index,'normal':list(worldnormal),'camera_facing_dot':worldnormal.dot(toward),'ownership_counts':{str(i):int((values==i).sum())for i in range(4)},'rgb_mean':rgb.mean(axis=0).tolist(),'dark_below_0_04':int((rgb.max(axis=1)<.04).sum()),'blue_gt_red_0_1':int((rgb[:,2]>rgb[:,0]+.1).sum())})
 rows.append({'asset':d['asset_id'],'worker_sha256':hashlib.sha256(worker.read_bytes()).hexdigest(),'faces':faces})
(O/'report.json').write_text(json.dumps({'status':'DIAGNOSTIC_SOURCE_VS_GENERATED_FACE_DOMAINS','rows':rows,'models_modified':False},indent=2)+'\n')
