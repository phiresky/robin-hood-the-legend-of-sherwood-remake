"""Retain the canopy cloth topology while fitting the torn terminal boundary."""
import argparse,json,math,hashlib,sys,shutil
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT/'level-editor/refinement'))
from render_slots import acquire,release
p=argparse.ArgumentParser();p.add_argument('--lane',type=Path,required=True);p.add_argument('--pool',required=True);a=p.parse_args(sys.argv[sys.argv.index('--')+1:]);B=a.lane;O=B/'retained-cloth-v1';O.mkdir(exist_ok=False)
if shutil.disk_usage(O).free<10*1024**3:raise RuntimeError('10GiB free required')
acquire(directory=a.pool)
try:
 import bpy,numpy as np
 from mathutils import Vector
 src=B/'input/level-editor/work/active/croisement02/cart-motion-completion-oct13-v1/north-cart';bpy.ops.wm.open_mainfile(filepath=str(src/'shared-wheel-approach-v1/candidate.blend'));scene=bpy.context.scene;scene.frame_set(61);bpy.context.view_layer.update();ob=scene.objects['Surveyed closed barrel canopy'];world=ob.matrix_world.copy();ob.parent=None;ob.matrix_world=world;ob.animation_data_clear()
 for other in scene.objects:
  if other.type=='MESH':other.hide_render=other!=ob
 vertices=np.array([list(world@v.co)for v in ob.data.vertices]);survey=json.loads((src/'body-correspondence-world-survey-v2/survey.json').read_text());row=next(r for r in survey['states']['initial60']['parts']if r['name']==ob.name);long=np.array(row['pca_axes_world'][0]);long*=1 if long[1]>0 else -1;across=np.cross(long,np.array([0,0,1]));uu=vertices@long;vv=vertices@across;u=(uu-uu.min())/np.ptp(uu);v=(vv.max()-vv)/np.ptp(vv)
 def curve(points,t):
  points=np.array(points,float);distance=np.r_[0,np.cumsum(np.linalg.norm(np.diff(points,axis=0),axis=1))];distance/=distance[-1];return np.c_[np.interp(t,distance,points[:,0]),np.interp(t,distance,points[:,1])]
 near=[[1284,263],[1296,265],[1309,262],[1323,260],[1339,261],[1355,260],[1365,257]];far=[[1296,244],[1301,247],[1308,247],[1316,243],[1329,237],[1342,228],[1348,222]];front=[[1284,263],[1288,256],[1293,251],[1296,244]];back=[[1365,257],[1367,251],[1364,240],[1360,231],[1354,225],[1348,222]]
 corners=(1-u[:,None])*((1-v[:,None])*np.array(near[0])+v[:,None]*np.array(far[0]))+u[:,None]*((1-v[:,None])*np.array(near[-1])+v[:,None]*np.array(far[-1]));xy=(1-v[:,None])*curve(near,u)+v[:,None]*curve(far,u)+(1-u[:,None])*curve(front,v)+u[:,None]*curve(back,v)-corners
 # Evaluate the original piecewise barrel profile to retain its finite shell thickness.
 knots=np.unique(np.round(v,5));top=np.array([vertices[np.abs(v-k)<1e-5,2].max()for k in knots]);offset=vertices[:,2]-np.interp(v,knots,top);z=80+.17*(xy[:,0]-1284)+.12*(263-xy[:,1])+np.sin(np.pi*v)*(12*(1-u)+2*u);s=math.sin(math.radians(35));c=math.cos(math.radians(35));target=np.c_[xy[:,0],-(xy[:,1]+c*z)/s,z];target[:,2]+=offset
 inverse=np.array(world.inverted());local=(np.c_[target,np.ones(len(target))]@inverse.T)[:,:3];basis=ob.shape_key_add(name='Basis');key=ob.shape_key_add(name='Retained cloth terminal fold')
 for point,co in zip(key.data,local):point.co=co
 key.value=1;ob['terminal_cloth_inference']='Same cloth surface and UVs; terminal traced boundary, hidden fold depth inferred. Not a validated temporal path.';ob.data.calc_loop_triangles();tri=np.array([t.vertices[:]for t in ob.data.loop_triangles]);area=lambda x:np.linalg.norm(np.cross(x[tri[:,1]]-x[tri[:,0]],x[tri[:,2]]-x[tri[:,0]]),axis=1).sum()/2;initial_area=area(vertices);terminal_area=area(target);edges=np.array([e.vertices[:]for e in ob.data.edges]);initial_lengths=np.linalg.norm(vertices[edges[:,1]]-vertices[edges[:,0]],axis=1);terminal_lengths=np.linalg.norm(target[edges[:,1]]-target[edges[:,0]],axis=1);ratio=terminal_lengths[initial_lengths>1e-4]/initial_lengths[initial_lengths>1e-4]
 bpy.context.preferences.filepaths.save_version=0;bpy.ops.wm.save_as_mainfile(filepath=str(O/'candidate.blend'),compress=True);scene.render.resolution_x=scene.render.resolution_y=500;scene.render.resolution_percentage=100;scene.render.film_transparent=True;scene.camera.data.ortho_scale=130;center=Vector(target.mean(0));ray=Vector((0,-c,s));scene.camera.location=center+ray*1000;scene.camera.rotation_euler=(center-scene.camera.location).to_track_quat('-Z','Y').to_euler();scene.render.filepath=str(O/'native.png');bpy.ops.render.render(write_still=True)
 (O/'report.json').write_text(json.dumps({'status':'PRIVATE_CLOTH_DEFORMATION_STUDY_NOT_APPROVAL_READY','initial_area':float(initial_area),'terminal_area':float(terminal_area),'area_ratio':float(terminal_area/initial_area),'edge_length_ratio_percentiles':np.percentile(ratio,[0,5,50,95,100]).tolist(),'preservation':'Basis vertex data, topology, UVs and materials unchanged; only added shape key','boundaries':{'near':near,'far':far,'front':front,'back':back},'limits':['Cloth strain metrics require review; source fit alone does not establish feasible textile deformation.','No body walls/support contacts or temporal66..99 cloth path yet.','Existing initial appearance retained as correspondence evidence, not terminal appearance approval.']},indent=2)+'\n')
finally:release()
