"""Gravity-only stability probe for the source-constrained 18-log endpoint."""
from pathlib import Path
import sys,json,hashlib,shutil
import numpy as np
from scipy.spatial import ConvexHull
R=Path.cwd();sys.path.insert(0,str(R/'level-editor/refinement'));import bpy
from mathutils import Vector
from render_slots import acquire,release
D=R/'level-editor/work/active/croisement02/log-trap-completion-oct13-v1';B=D.parent/'physical-trap-motion-oct13-v1';O=D/'eighteen-terminal-stability-oct20-v1';O.mkdir(exist_ok=False);source=D/'eighteen-terminal-ray-supported-oct20-v2/fit.json';fit=json.loads(source.read_text());bank=B/'baseline/bank-contact-all-triangles.json';tri=np.array(json.loads(bank.read_text())['triangles']);M=np.array([[1,0,0],[0,0,-1],[0,1,0]]);objects=[]
acquire(directory=Path('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/level-editor/work/needs-review/lincoln-refinement/render-slots'))
try:
 assert shutil.disk_usage(R).free>10*1024**3;bpy.ops.wm.read_factory_settings(use_empty=True);scene=bpy.context.scene;scene.render.fps=25;scene.gravity=(0,0,-60)
 def make(name,v,faces,kind):
  mesh=bpy.data.meshes.new(name);mesh.from_pydata(v,[],faces);mesh.update();obj=bpy.data.objects.new(name,mesh);scene.collection.objects.link(obj);bpy.ops.object.select_all(action='DESELECT');obj.select_set(True);bpy.context.view_layer.objects.active=obj;bpy.ops.rigidbody.object_add();rb=obj.rigid_body;rb.type=kind;rb.use_margin=True;rb.collision_margin=.001;rb.friction=.55;rb.restitution=.05;return obj
 ground=make('Audited bank',(tri.reshape(-1,3)@M.T).tolist(),np.arange(len(tri)*3).reshape(-1,3).tolist(),'PASSIVE');ground.rigid_body.collision_shape='MESH'
 floor=make('Implicit floor',[[200,-1400,0],[800,-1400,0],[800,-800,0],[200,-800,0]],[[0,1,2,3]],'PASSIVE');floor.rigid_body.collision_shape='MESH'
 for i,p in enumerate(fit['poses']):
  v=np.array(p['vertices']);c=np.array(p['center']);h=ConvexHull(v);obj=make(f'Persistent log {i:02d}',((v-c)@M.T).tolist(),h.simplices.tolist(),'ACTIVE');obj.location=Vector(M@c);rb=obj.rigid_body;rb.collision_shape='CONVEX_HULL';rb.mass=max(.1,h.volume*.001);rb.linear_damping=.04;rb.angular_damping=.1;rb.use_deactivation=False;objects.append(obj)
 world=scene.rigidbody_world;world.substeps_per_frame=10;world.solver_iterations=40;world.point_cache.frame_start=1;world.point_cache.frame_end=126;scene.frame_start=1;scene.frame_end=126;scene.frame_set(1);bpy.ops.wm.save_as_mainfile(filepath=str(O/'simulation.blend'));samples=[]
 for frame in range(1,127):
  scene.frame_set(frame);bpy.context.view_layer.update();deps=bpy.context.evaluated_depsgraph_get();poses=[]
  for i,obj in enumerate(objects):
   mat=obj.evaluated_get(deps).matrix_world;delta=M.T@np.array(mat.to_3x3())@M;c=M.T@np.array(mat.translation);p=fit['poses'][i];rot=delta@np.array(p['rotation']);v=(np.array(p['vertices'])-p['center'])@delta.T+c;poses.append(dict(p,center=c.tolist(),rotation=rot.tolist(),vertices=v.tolist()))
  samples.append({'tick':frame-1,'poses':poses})
 travel=[float(np.linalg.norm(np.array(p['center'])-fit['poses'][i]['center']))for i,p in enumerate(samples[-1]['poses'])];late=[float(np.linalg.norm(np.array(p['center'])-samples[-26]['poses'][i]['center']))for i,p in enumerate(samples[-1]['poses'])];report={'status':'GRAVITY_PROBE_REQUIRES_REVIEW','source_sha256':hashlib.sha256(source.read_bytes()).hexdigest(),'seconds':5,'parameters':{'gravity':60,'friction':.55,'restitution':.05,'substeps':10,'iterations':40},'total_center_displacements':travel,'last_second_center_displacements':late,'max_total':max(travel),'max_last_second':max(late),'limitations':['Physical coefficients are inferred. No native trajectory or stable equilibrium approval.','Any relaxed poses need new source and exact collision audits.']};(O/'stability.json').write_text(json.dumps(report,indent=2)+'\n');(O/'fit.json').write_text(json.dumps({'status':'PRIVATE_RELAXED_ENDPOINT_NOT_APPROVED','poses':samples[-1]['poses']},indent=2)+'\n');(O/'motion.json').write_text(json.dumps({'scope':'gravity-only stability diagnostic, not native animation','samples':samples},indent=2)+'\n');print(report,flush=True)
finally:release()
