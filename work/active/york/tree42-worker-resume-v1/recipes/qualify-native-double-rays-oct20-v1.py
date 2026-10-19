"""Independently resolve two boundary rays using float64 projected triangle tests."""
from pathlib import Path
import os,json,math,hashlib
assert os.environ.get('YORK_SAVED_READBACK_ADMITTED')=='1'
import bpy,numpy as np
R=Path.cwd();L=R/'work/active/york/tree42-worker-resume-v1';O=L/'native-double-rays-oct20-v1';paths={'baseline':R/'level-editor/work/active/york/restart2/restart212-west-market-frontage-v1/two-houses-closed-v101/scene.blend','foundation':L/'foundation-continuation-oct19-v1/candidate.blend','eave':L/'eave-continuation-oct19-retry-v1/candidate.blend'};angle=math.radians(35);down=np.array([0,-math.sin(angle),-math.cos(angle)]);toward=np.array([0,-math.cos(angle),math.sin(angle)]);rows=[]
for label,path in paths.items():
 bpy.ops.wm.open_mainfile(filepath=str(path));bpy.context.window.scene=bpy.data.scenes['york Refinement'];bpy.context.view_layer.update();tri=[];owners=[]
 for ob in bpy.data.collections['york Working'].all_objects:
  if ob.type!='MESH' or ob.hide_render:continue
  vs=np.array([list(ob.matrix_world@v.co)for v in ob.data.vertices],dtype=np.float64);ob.data.calc_loop_triangles()
  for t in ob.data.loop_triangles:tri.append(vs[list(t.vertices)]);owners.append({'source':ob.get('source_node'),'polygon':t.polygon_index})
 tri=np.array(tri);project=np.stack([tri[:,:,0],tri@down],axis=2);a=project[:,0];u=project[:,1]-a;v=project[:,2]-a;den=u[:,0]*v[:,1]-u[:,1]*v[:,0];valid=np.abs(den)>1e-12;safe=np.where(valid,den,1);depth=tri@toward
 for x,y in [(580,699),(577,703)]:
  q=np.array([x+.5,y+.5])-a;b=(q[:,0]*v[:,1]-q[:,1]*v[:,0])/safe;c=(u[:,0]*q[:,1]-u[:,1]*q[:,0])/safe;inside=valid&(b>=0)&(c>=0)&(b+c<=1);z=depth[:,0]+b*(depth[:,1]-depth[:,0])+c*(depth[:,2]-depth[:,0]);indices=np.flatnonzero(inside);indices=indices[np.argsort(-z[indices])];hits=[{**owners[i],'toward_depth':float(z[i]),'barycentric':[float(1-b[i]-c[i]),float(b[i]),float(c[i])]}for i in indices[:8]];rows.append({'model':label,'pixel':[x,y],'hits':hits})
(O/'report.json').write_text(json.dumps({'status':'INDEPENDENT_FLOAT64_TRIANGLE_RAY_DIAGNOSTIC','rows':rows,'models':{k:hashlib.sha256(p.read_bytes()).hexdigest()for k,p in paths.items()},'canonical_writes':False},indent=2)+'\n')
