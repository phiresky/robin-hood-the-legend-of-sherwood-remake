"""Private eighteen-solid rigid release hypothesis with recorded physical parameters."""
from pathlib import Path
import sys,json,hashlib,shutil
import numpy as np
from scipy.spatial import ConvexHull
R=Path.cwd();sys.path.insert(0,str(R/'level-editor/refinement'));import bpy
from mathutils import Matrix,Vector
from render_slots import acquire,release
D=R/'level-editor/work/active/croisement02/log-trap-completion-oct13-v1';B=D.parent/'physical-trap-motion-oct13-v1';O=D/'eighteen-rigid-release-oct20-v1';O.mkdir(exist_ok=False);source=D/'source-short-blunt-left-end-v46/fit.json';fit=json.loads(source.read_text());bank=B/'baseline/bank-contact-all-triangles.json';tri=np.array(json.loads(bank.read_text())['triangles']);M=np.array([[1,0,0],[0,0,-1],[0,1,0]]);objects=[];centers=[]
acquire(directory=Path('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/level-editor/work/needs-review/lincoln-refinement/render-slots'))
try:
 assert shutil.disk_usage(R).free>10*1024**3;bpy.ops.wm.read_factory_settings(use_empty=True);scene=bpy.context.scene;scene.render.fps=25;scene.gravity=(0,0,-60)
 def mesh_object(name,vs,fs):
  mesh=bpy.data.meshes.new(name);mesh.from_pydata(vs,[],fs);mesh.update();obj=bpy.data.objects.new(name,mesh);scene.collection.objects.link(obj);return obj
 def body(obj,kind):
  bpy.ops.object.select_all(action='DESELECT');obj.select_set(True);bpy.context.view_layer.objects.active=obj;bpy.ops.rigidbody.object_add();obj.rigid_body.type=kind;obj.rigid_body.use_margin=True;obj.rigid_body.collision_margin=.001
 ground=mesh_object('Audited bank collision surface',(tri.reshape(-1,3)@M.T).tolist(),np.arange(len(tri)*3).reshape(-1,3).tolist());body(ground,'PASSIVE');ground.rigid_body.collision_shape='MESH';ground.rigid_body.friction=.55
 floor=mesh_object('Implicit zero-height ground',[[200,-1400,0],[800,-1400,0],[800,-800,0],[200,-800,0]],[[0,1,2,3]]);body(floor,'PASSIVE');floor.rigid_body.collision_shape='MESH';floor.rigid_body.friction=.55
 for i,raw in enumerate(fit['custom_vertices']):
  v=np.array(raw);c=v.mean(0);h=ConvexHull(v);obj=mesh_object(f'Approved persistent log {i:02d}',((v-c)@M.T).tolist(),h.simplices.tolist());obj.location=Vector(M@c);body(obj,'ACTIVE');rb=obj.rigid_body;rb.collision_shape='CONVEX_HULL';rb.mass=max(.1,h.volume*.001);rb.friction=.55;rb.restitution=.05;rb.linear_damping=.04;rb.angular_damping=.1;rb.use_deactivation=False;rb.kinematic=True;rb.keyframe_insert('kinematic',frame=1);obj.keyframe_insert('location',frame=1);obj.location+=Vector([-.336,-.492,0]);obj.keyframe_insert('location',frame=2);rb.keyframe_insert('kinematic',frame=2);rb.kinematic=False;rb.keyframe_insert('kinematic',frame=3);objects.append(obj);centers.append(c)
 world=scene.rigidbody_world;world.substeps_per_frame=10;world.solver_iterations=40;world.point_cache.frame_start=1;world.point_cache.frame_end=89;scene.frame_start=1;scene.frame_end=89;scene.frame_set(1);bpy.ops.wm.save_as_mainfile(filepath=str(O/'simulation.blend'));samples=[]
 for frame in range(1,89):
  scene.frame_set(frame);bpy.context.view_layer.update();deps=bpy.context.evaluated_depsgraph_get();poses=[]
  for i,obj in enumerate(objects):
   mat=obj.evaluated_get(deps).matrix_world;rot=M.T@np.array(mat.to_3x3())@M;c=M.T@np.array(mat.translation);poses.append({'piece':i,'center':c.tolist(),'rotation':rot.tolist(),'source_center':centers[i].tolist()})
  samples.append({'tick':frame-1,'poses':poses})
 report={'status':'PRIVATE_RIGID_RELEASE_HYPOTHESIS_REQUIRES_SOURCE_AND_CONTACT_AUDITS','tick_rate':25,'source_geometry_sha256':hashlib.sha256(source.read_bytes()).hexdigest(),'terrain_sha256':hashlib.sha256(bank.read_bytes()).hexdigest(),'parameters':{'gravity_world_units_per_second2':60,'initial_common_translation':[-.336,0,.492],'release_tick':2,'friction':.55,'restitution':.05,'substeps_per_frame':10,'solver_iterations':40,'collision_margin':.001},'samples':samples,'limitations':['Release impulse and physical coefficients are inferred; not recovered game physics.','Native source agreement, exact mesh contacts and inter-frame checks remain required.','All eighteen approved solids persist, with no morphing, deletion or mesh scaling.']};(O/'motion.json').write_text(json.dumps(report,indent=2)+'\n');print('recorded samples',len(samples),'max center travel',max(np.linalg.norm(np.array(p['center'])-centers[i])for i,p in enumerate(samples[-1]['poses'])),flush=True)
finally:release()
