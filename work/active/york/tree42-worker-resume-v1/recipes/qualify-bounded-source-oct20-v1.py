from pathlib import Path
import os,json,hashlib,collections
assert os.environ.get('YORK_SAVED_READBACK_ADMITTED')=='1'
import bpy
from mathutils import Vector
R=Path.cwd();L=R/'work/active/york/tree42-worker-resume-v1';O=L/'bounded-source-qualification-oct20-v1';h=lambda p:hashlib.sha256(p.read_bytes()).hexdigest();targets={'building-633','building-634','building-638','building-648','building-649'}
import math
angle=math.radians(35)
points=[(x,y)for y in range(429,793)for x in range(374,584)]
def rays():
 import numpy as np
 H,W=364,210;depth=np.full((H,W),-np.inf);owner=np.empty((H,W),dtype=object);owner[:]=None;down64=np.array([0,-math.sin(angle),-math.cos(angle)]);toward64=np.array([0,-math.cos(angle),math.sin(angle)])
 for ob in bpy.data.collections['york Working'].all_objects:
  if ob.type!='MESH' or ob.hide_render:continue
  mesh=ob.data;assert not any(m and m.get('foliage_physical_opacity')for m in mesh.materials),'Alpha coverage requires explicit raster support'
  vs=np.array([list(ob.matrix_world@v.co)for v in mesh.vertices]);mesh.calc_loop_triangles()
  for t in mesh.loop_triangles:
   v3=vs[list(t.vertices)];p=np.stack([v3[:,0],v3@down64],axis=1);aa=p[0];u=p[1]-aa;v=p[2]-aa;den=u[0]*v[1]-u[1]*v[0]
   if abs(den)<1e-12:continue
   x0=max(374,int(math.ceil(float(p[:,0].min())-.5)));x1=min(584,int(math.floor(float(p[:,0].max())-.5))+1);y0=max(429,int(math.ceil(float(p[:,1].min())-.5)));y1=min(793,int(math.floor(float(p[:,1].max())-.5))+1)
   if x0>=x1 or y0>=y1:continue
   yy,xx=np.mgrid[y0:y1,x0:x1];qx=xx+.5-aa[0];qy=yy+.5-aa[1];bb=(qx*v[1]-qy*v[0])/den;cc=(u[0]*qy-u[1]*qx)/den;dd=v3@toward64;zz=dd[0]+bb*(dd[1]-dd[0])+cc*(dd[2]-dd[0]);view=depth[y0-429:y1-429,x0-374:x1-374];inside=(bb>=0)&(cc>=0)&(bb+cc<=1)&(zz>view);view[inside]=zz[inside];owner[y0-429:y1-429,x0-374:x1-374][inside]=ob.get('source_node')
 rows={}
 for x,y in points:
  z=depth[y-429,x-374];who=owner[y-429,x-374];pos=np.array([x+.5,0,0])+down64*(y+.5)+toward64*z if np.isfinite(z)else None;rows[x,y]=(who,Vector(pos)if pos is not None else None)
 return rows

paths={'baseline':R/'level-editor/work/active/york/restart2/restart212-west-market-frontage-v1/two-houses-closed-v101/scene.blend','eave':L/'eave-continuation-oct19-retry-v1/candidate.blend','bounded':L/'bounded-lower-wall-oct20-v3/candidate.blend'}
reads={}
for name,path in paths.items():
 bpy.ops.wm.open_mainfile(filepath=str(path));bpy.context.window.scene=bpy.data.scenes['york Refinement'];bpy.context.view_layer.update();reads[name]=rays()
reports={}
for first,second in [('baseline','eave'),('baseline','bounded'),('eave','bounded')]:
 changed=[];owner_changed=[];added=[];counts=collections.Counter();max_distance={}
 for xy,(owner,pos)in reads[first].items():
  new,loc=reads[second][xy]
  if owner in targets:
   if new!=owner:owner_changed.append({'xy':xy,'before':owner,'after':new})
   elif (loc-pos).length>.001:
    distance=(loc-pos).length;changed.append({'xy':xy,'owner':owner,'distance':distance,'before':list(pos),'after':list(loc)});counts[owner]+=1;max_distance[owner]=max(max_distance.get(owner,0),distance)
  if new in targets and owner not in targets:added.append({'xy':xy,'before':owner,'after':new})
 reports[first+'-to-'+second]={'position_changes':changed,'position_counts':dict(counts),'max_distances':max_distance,'ownership_changes':owner_changed,'new_target_pixels':added}
(O/'report.json').write_text(json.dumps({'status':'DIAGNOSTIC_NOT_APPROVAL','pins':{n:h(p)for n,p in paths.items()},'comparisons':reports},indent=2)+'\n')
