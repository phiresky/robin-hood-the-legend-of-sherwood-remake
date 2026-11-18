"""Cut the canopy beneath the preserved broken panel instead of warping its shell."""
import argparse,hashlib,json,math,shutil,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT/'level-editor/refinement'))
from render_slots import acquire,release
BASE=ROOT/'level-editor/work/active/croisement02/cart-motion-completion-oct13-v1';LIB=ROOT/'level-editor/library'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def main():
 p=argparse.ArgumentParser();p.add_argument('--pool',required=True);p.add_argument('--folder',default='canopy-structural-cut-v1');p.add_argument('--clearance',type=float,default=0);args=p.parse_args(sys.argv[sys.argv.index('--')+1:]);scope=json.loads((BASE/'inputs/cart-scoped-inputs.json').read_text())['rows'][0];binding=scope['family']['physical']['applied'][0];model=LIB/binding['model'];assert sha(model)==binding['model_sha256'];assert shutil.disk_usage(ROOT).free>10*1024**3;acquire(directory=args.pool)
 try:
  import bpy,bmesh,numpy as np
  from mathutils import Matrix,Vector
  assert sha(model)==binding['model_sha256'];bpy.ops.wm.read_factory_settings(use_empty=True);bpy.ops.import_scene.gltf(filepath=str(model));scene=bpy.context.scene;convert=Matrix(((1,0,0),(0,0,-1),(0,1,0)));inverse=convert.inverted()
  for obj in scene.objects:
   if obj.parent is None:obj.location+=convert@Vector(binding['position'])
  bpy.context.view_layer.update();roof=next(o for o in scene.objects if o.type=='MESH'and o.name.startswith('Tipped barrel canopy shell'));panel=next(o for o in scene.objects if o.type=='MESH'and o.name.startswith('Broken cabin panel'));sin,cos=math.sin(math.radians(35)),math.cos(math.radians(35));basis=np.array([[1,0,0],[0,-cos,sin],[0,sin,cos]])
  points=np.array([inverse@(panel.matrix_world@v.co)for v in panel.data.vertices]);projected=points@basis.T;contour=np.array([(72,28),(95,13),(128,19),(143,40),(134,45),(137,49),(128,55),(124,72),(108,69),(102,64),(95,61),(77,45)],float)+[953,844];centers=[];thickness=[]
  for pixel in contour:
   selected=np.linalg.norm(projected[:,:2]-pixel,axis=1)<.002;assert selected.any(),pixel;depths=projected[selected,2];centers.append((depths.min()+depths.max())*.5);thickness.append(float(depths.max()-depths.min()))
  design=np.c_[contour,np.ones(len(contour))];full_thickness=np.abs(np.array(thickness)-3)<.002;assert full_thickness.sum()>=10,thickness;plane=np.linalg.lstsq(design[full_thickness],np.array(centers)[full_thickness],rcond=None)[0];residual=float(np.abs(design[full_thickness]@plane-np.array(centers)[full_thickness]).max());assert residual<.002,(plane,residual);slab=projected[:,2]-np.c_[projected[:,:2],np.ones(len(projected))]@plane;assert slab.min()>-1.502 and slab.max()<1.502,(slab.min(),slab.max())
  bm=bmesh.new();bm.from_mesh(roof.data);before_vertices=len(bm.verts);bmesh.ops.remove_doubles(bm,verts=list(bm.verts),dist=1e-5);bm.normal_update();boundary=sum(not e.is_manifold for e in bm.edges);volume=bm.calc_volume(signed=True);assert boundary==0,(boundary,'Baseline shell requires topology repair before boolean');assert volume>0;bm.to_mesh(roof.data);bm.free();roof.data.update()
  roof_points=np.array([inverse@(roof.matrix_world@v.co)for v in roof.data.vertices]);roof_projected=roof_points@basis.T;front=float(np.max(roof_projected[:,2]-np.c_[roof_projected[:,:2],np.ones(len(roof_projected))]@plane)+5);back=-2.25;verts=[]
  cut_contour=contour.copy()
  if args.clearance:
   edges=np.roll(contour,-1,axis=0)-contour;normals=np.c_[edges[:,1],-edges[:,0]]/np.linalg.norm(edges,axis=1)[:,None]
   signed_area=(contour[:,0]*np.roll(contour[:,1],-1)-contour[:,1]*np.roll(contour[:,0],-1)).sum();normals*=1 if signed_area>0 else -1
   for i in range(len(contour)):
    cut_contour[i]+=np.linalg.solve(np.array([normals[i-1],normals[i]]),np.full(2,args.clearance))
  for offset in [front,back]:
   for x,y in cut_contour:
    depth=float(np.dot([x,y,1],plane)+offset);verts.append(convert@Vector(basis.T@np.array([x,y,depth])))
  n=len(contour);faces=[tuple(range(n)),tuple(reversed(range(n,2*n)))]+[(i,(i+1)%n,(i+1)%n+n,i+n)for i in range(n)];mesh=bpy.data.meshes.new('Panel-backed roof cutting volume');mesh.from_pydata(verts,[],faces);mesh.update();bm=bmesh.new();bm.from_mesh(mesh);bmesh.ops.recalc_face_normals(bm,faces=list(bm.faces));bmesh.ops.triangulate(bm,faces=list(bm.faces));assert all(e.is_manifold for e in bm.edges)and bm.calc_volume(signed=True)>0;bm.to_mesh(mesh);bm.free();cutter=bpy.data.objects.new(mesh.name,mesh);scene.collection.objects.link(cutter)
  unknown=bpy.data.materials.new('Inferred roof cut surfaces');unknown.diffuse_color=(.45,.47,.5,1);roof.data.materials.append(unknown);mesh.materials.append(roof.data.materials[0]);mesh.materials.append(unknown)
  for face in mesh.polygons:face.material_index=1
  bpy.context.view_layer.objects.active=roof;roof.select_set(True);modifier=roof.modifiers.new('Broken panel roof opening','BOOLEAN');modifier.operation='DIFFERENCE';modifier.solver='EXACT';modifier.object=cutter;bpy.ops.object.modifier_apply(modifier=modifier.name);bpy.data.objects.remove(cutter,do_unlink=True);roof.data.update();bm=bmesh.new();bm.from_mesh(roof.data);cut_edges=[e for e in bm.edges if len(e.link_faces)==2 and all(f.material_index==1 for f in e.link_faces)];bmesh.ops.dissolve_limit(bm,angle_limit=1e-5,verts=[],edges=cut_edges,use_dissolve_boundaries=False);bmesh.ops.triangulate(bm,faces=[f for f in bm.faces if f.material_index==1],quad_method='BEAUTY',ngon_method='BEAUTY');bmesh.ops.dissolve_degenerate(bm,dist=1e-5,edges=[e for e in bm.edges if all(f.material_index==1 for f in e.link_faces)]);bm.normal_update();bm.to_mesh(roof.data);after_boundary=sum(not e.is_manifold for e in bm.edges);after_volume=bm.calc_volume(signed=True);assert after_boundary==0 and after_volume>0,(after_boundary,after_volume);bm.free();roof.data.calc_loop_triangles();assert len(roof.data.uv_layers)==2,len(roof.data.uv_layers)
  positions=[];uv0=[];uv1=[];material=[]
  for tri in roof.data.loop_triangles:
   for loop in tri.loops:
    positions.append(inverse@(roof.matrix_world@roof.data.vertices[roof.data.loops[loop].vertex_index].co));uv0.append(roof.data.uv_layers[0].data[loop].uv[:]);uv1.append(roof.data.uv_layers[1].data[loop].uv[:])
   material.append(roof.data.polygons[tri.polygon_index].material_index)
  positions=np.array(positions);assert positions[:,1].min()>=-.001
  dest=BASE/'south-cart'/args.folder;dest.mkdir(exist_ok=False);np.savez_compressed(dest/'canopy-mesh.npz',positions=positions,uv0=uv0,uv1=uv1,material=material);bpy.ops.file.pack_all();bpy.context.preferences.filepaths.save_version=0;bpy.ops.wm.save_as_mainfile(filepath=str(dest/'model.blend'),compress=True);report=dict(status='PRIVATE structural roof opening; needs independent saved-model audit',source_model_sha256=binding['model_sha256'],position=binding['position'],panel_contour=contour.tolist(),cut_contour=cut_contour.tolist(),contour_clearance=args.clearance,panel_center_plane=plane.tolist(),plane_residual=residual,panel_ray_thickness=thickness,partial_thickness_corners=contour[~full_thickness].tolist(),cutter_back_offset=back,cutter_front_offset=front,baseline_vertices=before_vertices,baseline_closed_volume=float(volume),candidate_closed_volume=float(after_volume),candidate_nonmanifold_edges=after_boundary,triangles=len(material),new_cut_triangles=int((np.array(material)>0).sum()),mesh_sha256=sha(dest/'canopy-mesh.npz'),editable_sha256=sha(dest/'model.blend'),limits=['Cut follows the established panel contour; hidden roof construction remains inferred.','Only roof mesh has changed. Panel and gear stay at the approved endpoint.','New cut faces are gray and require appearance work after geometry approval.']);(dest/'construction.json').write_text(json.dumps(report,indent=2)+'\n');print(report,flush=True)
 finally:release()
if __name__=='__main__':main()
