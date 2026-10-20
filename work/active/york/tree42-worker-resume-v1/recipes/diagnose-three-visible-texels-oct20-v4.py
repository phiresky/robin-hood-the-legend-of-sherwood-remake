from pathlib import Path
import os,json,hashlib
assert os.environ.get('YORK_SAVED_READBACK_ADMITTED')=='1'
import bpy,numpy as np
from mathutils import Matrix,Vector
from mathutils.bvhtree import BVHTree
from mathutils.geometry import barycentric_transform
L=Path.cwd()/'work/active/york/tree42-worker-resume-v1';O=L/'three-visible-texel-diagnostic-oct20-v4';rows=[]
for source in json.loads((L/'three-generated-surface-repair-oct20-v3/report.json').read_text())['rows']:
 aid=source['asset'];worker=L/'three-generated-surface-repair-oct20-v3'/aid/'worker.blend';assert hashlib.sha256(worker.read_bytes()).hexdigest()==source['worker_out_sha256'];bpy.ops.wm.open_mainfile(filepath=str(worker));packet=next((L/'three-house-selected-generation-oct20-v1/verified').rglob(aid));m=json.loads((packet/'views.json').read_text());validation=next((L/'three-projection-inputs-oct20-v1').rglob(aid+'/validation.json'));vd=json.loads(validation.read_text());flags={}
 for spec in vd['layers'][0]['objects']:
  pp=validation.parent/'provenance-0'/Path(spec['texel_provenance']['path']).name;assert hashlib.sha256(pp.read_bytes()).hexdigest()==spec['texel_provenance']['sha256'];flags[spec['object']]=np.load(pp)['ownership']
 verts=[];tris=[];meta=[]
 for name in m.get('render_object_names')or m['object_names']:
  ob=bpy.data.objects[name];ob.data.calc_loop_triangles()
  for tri in ob.data.loop_triangles:
   pts=[ob.matrix_world@ob.data.vertices[i].co for i in tri.vertices];start=len(verts);verts.extend(pts);tris.append((start,start+1,start+2));meta.append((ob,tri.polygon_index,list(tri.loops),pts))
 tree=BVHTree.FromPolygons(verts,tris,all_triangles=True);samples=[]
 for v in m['views']:
  if v['index'] not in [1,2,3]:continue
  W=v['crop']['width'];H=v['crop']['height'];mat=Matrix(v['camera_matrix_world']);scale=v['ortho_scale'];aspect=W/H;direction=mat.to_3x3()@Vector((0,0,-1))
  for fx,fy in [(0.5,.35),(.5,.45),(.5,.55),(.5,.65),(.4,.55),(.6,.55),(.5,.25)]:
   # Blender orthographic scale is horizontal when landscape, vertical when portrait.
   sx=scale if aspect>=1 else scale*aspect;sy=scale/aspect if aspect>=1 else scale
   origin=mat@Vector(((fx-.5)*sx,(.5-fy)*sy,0));hit,normal,index,distance=tree.ray_cast(origin,direction)
   if hit is None:continue
   ob,face,loops,pts=meta[index];material=ob.data.materials[ob.data.polygons[face].material_index];images=[n for n in material.node_tree.nodes if n.type=='TEX_IMAGE' and n.image];entry={'view':v['index'],'pixel':[int(fx*W),int(fy*H)],'object':ob.name,'face':face,'material':material.name}
   if len(images)==1:
    im=images[0].image;uvnodes=[n for n in material.node_tree.nodes if n.type=='UVMAP'];uv=ob.data.uv_layers[uvnodes[0].uv_map] if uvnodes and uvnodes[0].uv_map else ob.data.uv_layers.active;uvhit=barycentric_transform(hit,*pts,*[Vector((*uv.data[i].uv,0))for i in loops]);ww,hh=im.size;cc=max(0,min(ww-1,int(uvhit.x*ww)));rr=max(0,min(hh-1,int(uvhit.y*hh)));entry.update(image=im.name,texel=[rr,cc],ownership=int(flags[ob.name][rr,cc]) if ob.name in flags and flags[ob.name].shape==(hh,ww) else None,ownership_label=material.get('source_ownership_label'))
   samples.append(entry)
 rows.append({'asset':aid,'model_sha256':source['worker_out_sha256'],'samples':samples})
(O/'report.json').write_text(json.dumps({'status':'READ_ONLY_VISIBLE_RAY_PROVENANCE_DIAGNOSTIC','rows':rows,'models_modified':False},indent=2)+'\n')
