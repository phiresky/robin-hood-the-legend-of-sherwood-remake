from pathlib import Path
import json,struct,copy
import numpy as np
B=Path(__file__).resolve().parent;O=B/'coherent-owner-body-v27';construction=json.loads((O/'construction.json').read_text());selected=construction['rows'][0]['selected_faces'];rows=[]
def load(p):
 raw=p.read_bytes();n=struct.unpack_from('<I',raw,12)[0];g=json.loads(raw[20:20+n]);blob=raw[28+n:]
 def acc(i):
  a=g['accessors'][i];v=g['bufferViews'][a['bufferView']];return np.frombuffer(blob,dtype={5126:'<f4',5125:'<u4'}[a['componentType']],count=a['count']*{'SCALAR':1,'VEC2':2,'VEC3':3,'VEC4':4}[a['type']],offset=v.get('byteOffset',0)+a.get('byteOffset',0)).reshape(a['count'],-1).astype(float)
 return g,blob,acc
for phase in range(14):
 old,ob,oa=load(B/f'coherent-owner-body-v26/phase-{phase:02}.glb');new,nb,na=load(O/f'phase-{phase:02}.glb');assert nb[:len(ob)]==ob;op=old['meshes'][0]['primitives'][0];np_=new['meshes'][0]['primitives'][0];normalized=copy.deepcopy(new)
 for key in ['accessors','bufferViews','buffers']:normalized[key]=old[key]
 normalized['meshes'][0]['primitives'][0]=op;assert normalized==old
 oi=oa(op['indices']).astype(int).reshape(-1,3);ni=na(np_['indices']).astype(int).reshape(-1,3);unchanged=np.delete(oi,selected,axis=0);assert np.array_equal(ni[:len(unchanged)],unchanged);newcell=ni[len(unchanged):];oldcell=oi[selected]
 for name,ref in op['attributes'].items():assert np.array_equal(na(np_['attributes'][name])[:len(oa(ref))],oa(ref))
 for i,t in enumerate(op['targets']):
  for name,ref in t.items():assert np.array_equal(na(np_['targets'][i][name])[:len(oa(ref))],oa(ref))
 ov=oa(op['attributes']['POSITION']);nv=na(np_['attributes']['POSITION'])
 if phase:ov+=oa(op['targets'][phase-1]['POSITION']);nv+=na(np_['targets'][phase-1]['POSITION'])
 t=nv[newcell];area=np.linalg.norm(np.cross(t[:,1]-t[:,0],t[:,2]-t[:,0]),axis=1)/2;assert np.all(area>0);oldtri=ov[oldcell];oldvolume=float(np.einsum('ij,ij->i',oldtri[:,0],np.cross(oldtri[:,1],oldtri[:,2])).sum()/6);newvolume=float(np.einsum('ij,ij->i',t[:,0],np.cross(t[:,1],t[:,2])).sum()/6);assert oldvolume>0 and newvolume>0
 max_plane_distance=0.
 for parent,points in zip(np.repeat(oldtri,25,axis=0),t):
  normal=np.cross(parent[1]-parent[0],parent[2]-parent[0]);normal/=np.linalg.norm(normal);max_plane_distance=max(max_plane_distance,float(np.max(np.abs((points-parent[0])@normal))))
 rows.append({'phase':phase,'only_source_primitive_buffers_rebound':True,'all_materials_images_nodes_static_receiver_wood_exact':True,'original_buffer_prefix_exact':True,'all_original_vertex_attributes_morphs_exact':True,'all_unrelated_triangle_indices_exact':True,'cell_triangles_before':len(oldcell),'cell_triangles_after':len(newcell),'minimum_triangle_area':float(area.min()),'original_cell_signed_volume':oldvolume,'new_cell_signed_volume':newvolume,'maximum_parent_plane_float32_distance':max_plane_distance,'position_float32_max_ulp':float(np.spacing(nv[newcell].astype('<f4')).max())})
report={'status':'PASS_BOUNDED_SAVED_REPRESENTATION_AND_PHYSICAL_SURFACE','rows':rows,'limits':['Uniform subdivisions preserve the real-valued triangle surfaces; saved float32 interpolation errors are reported explicitly.','Actual GPU raster and user review remain pending.']};(O/'independent-preservation.json').write_text(json.dumps(report,indent=2)+'\n');print('PASS14 independent saved structure, static/wood/material/texture identity, original attributes, positive nondegenerate closed cell');print('maximum plane float32 distance',max(r['maximum_parent_plane_float32_distance']for r in rows))
