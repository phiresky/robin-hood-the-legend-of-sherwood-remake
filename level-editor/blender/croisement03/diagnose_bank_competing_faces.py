"""Measure competing bank faces using double-precision source projection."""
import sys,json,math
from pathlib import Path
import bpy,numpy as np
from mathutils import Vector
args=sys.argv[sys.argv.index('--')+1:];model,trace,out,pool=map(Path,args);assert not out.exists();sys.path.insert(0,str(Path(__file__).resolve().parents[3]/'level-editor/refinement'));from render_slots import acquire,release
assert int(next(l.split()[1]for l in Path('/proc/meminfo').read_text().splitlines()if l.startswith('MemAvailable:')))*1024>=10*1024**3
acquire(directory=pool)
try:
 bpy.ops.wm.open_mainfile(filepath=str(model.resolve()));bpy.context.view_layer.update();S=math.sin(math.radians(35));C=math.cos(math.radians(35));ray=np.array([0,-C,S]);geometry=[]
 for o in bpy.context.scene.objects:
  if o.type!='MESH':continue
  o.data.calc_loop_triangles();vs=np.array([list(o.matrix_world@v.co)for v in o.data.vertices]);ts=list(o.data.loop_triangles);tri=vs[np.array([list(t.vertices)for t in ts])];screen=np.stack((tri[:,:,0],-tri[:,:,1]*S-tri[:,:,2]*C),axis=2);u=screen[:,1]-screen[:,0];v=screen[:,2]-screen[:,0];den=u[:,0]*v[:,1]-u[:,1]*v[:,0];geometry.append((o,ts,tri,screen,u,v,den))
 rows=[]
 for sample in json.loads(trace.read_text())['samples']:
  x,y=sample['xy'];hits=[]
  for o,ts,tri,screen,u,v,den in geometry:
   delta=np.array([x+.5,y+.5])-screen[:,0];safe=np.where(abs(den)>1e-12,den,np.nan);b=(delta[:,0]*v[:,1]-delta[:,1]*v[:,0])/safe;c=(u[:,0]*delta[:,1]-u[:,1]*delta[:,0])/safe;a=1-b-c
   ids=np.where((a>=-1e-8)&(b>=-1e-8)&(c>=-1e-8))[0]
   for i in ids:
    point=a[i]*tri[i,0]+b[i]*tri[i,1]+c[i]*tri[i,2];hits.append({'object':o.name,'face':ts[i].polygon_index,'triangle':int(i),'depth':float(point@ray),'barycentric':[float(a[i]),float(b[i]),float(c[i])],'vertices':tri[i].tolist()})
  hits.sort(key=lambda h:-h['depth']);rows.append({'xy':[x,y],'evaluated_face':sample.get('polygon'),'evaluated_rgba_exact':sample.get('rgba')==sample['source'],'front_hits':hits[:6],'front_gap':hits[0]['depth']-hits[1]['depth']if len(hits)>1 else None})
 out.write_text(json.dumps({'samples':rows},indent=2)+'\n');print({'samples':len(rows),'gap_under_1e-3':sum(r['front_gap']is not None and r['front_gap']<1e-3 for r in rows),'evaluated_agrees_double':sum(bool(r['front_hits'])and r['front_hits'][0]['face']==r['evaluated_face']for r in rows)})
finally:release()
