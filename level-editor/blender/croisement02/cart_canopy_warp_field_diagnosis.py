"""Infer a shallow hidden roof recess beneath the approved broken cart panel.

The earlier endpoint is retained unchanged. This is a new private geometry
candidate requiring review: only canopy positions/normals may differ. Panel,
gear, UVs, materials, ownership and all original binary data are preserved.
"""
import hashlib,json,struct
import numpy as np
from scipy.ndimage import binary_fill_holes,distance_transform_edt,maximum_filter,gaussian_filter,map_coordinates
import cart_panel_source_occlusion as audit
from cart_motion_glb_survey import OUT,LIB,load,SIN,COS
from cart_adaptive_source_warp import refine


def main():
    root=OUT/'south-cart';scope=json.loads((OUT/'inputs/cart-scoped-inputs.json').read_text())['rows'][0];binding=scope['family']['physical']['applied'][0];objects={n:(v,f)for n,v,f in load(binding)}
    canopy,faces=objects['Tipped barrel canopy shell'];panel_names=['Broken cabin panel','Physical window frame','Window crossbar 0','Window crossbar 1'];audit.SCALE=4
    front=audit.raster(canopy,faces);print('canopy field ready',flush=True)
    panels=[audit.raster(*objects[n],depth_sign=-1)for n in panel_names];rear=-np.maximum.reduce(panels);observed=np.isfinite(rear);domain=binary_fill_holes(observed);nearest=distance_transform_edt(~observed,return_distances=False,return_indices=True);rear_filled=rear[tuple(nearest)]
    required=np.zeros_like(front);inside=domain&np.isfinite(front);required[inside]=np.maximum(0,front[inside]-rear_filled[inside]+.25)
    # A narrow margin prevents interpolation from allowing the roof to pierce
    # the panel edge. Smoothing never reduces the required local clearance.
    projected_edges=canopy@audit.BASIS[:2].T
    edge_lengths=np.concatenate([np.linalg.norm(projected_edges[faces[:,a]]-projected_edges[faces[:,b]],axis=1)for a,b in [(0,1),(1,2),(2,0)]])
    radius_pixels=float(edge_lengths.max()+.5)
    kernel=2*int(np.ceil(radius_pixels*audit.SCALE))+1
    expanded=maximum_filter(required,size=kernel);smoothed=gaussian_filter(expanded,2);field=np.maximum(expanded,smoothed)
    raw=(LIB/binding['model']).read_bytes();assert hashlib.sha256(raw).hexdigest()==binding['model_sha256'];n=struct.unpack_from('<I',raw,12)[0];doc=json.loads(raw[20:20+n]);binary=bytearray(raw[28+n:]);prefix=bytes(binary);node=next(o for o in doc['nodes']if o.get('name')=='Tipped barrel canopy shell');assert not any(k in node for k in ['translation','rotation','scale','matrix']);scene_root=doc['nodes'][doc['scenes'][0]['nodes'][0]];assert np.allclose(scene_root['translation'],-np.array(binding['position']),rtol=0,atol=1e-10);assert doc['nodes'].index(node)in scene_root['children'];mesh=doc['meshes'][node['mesh']];assert len(mesh['primitives'])==1;primitive=mesh['primitives'][0]
    def read(index,width):
        acc=doc['accessors'][index];view=doc['bufferViews'][acc['bufferView']];assert acc['componentType']==5126
        return np.ndarray((acc['count'],width),dtype='<f4',buffer=prefix,offset=view.get('byteOffset',0)+acc.get('byteOffset',0),strides=(view.get('byteStride',width*4),4)).astype(float)
    assert np.array_equal(read(primitive['attributes']['POSITION'],3),canopy)
    uv0=read(primitive['attributes']['TEXCOORD_0'],2);uv1=read(primitive['attributes']['TEXCOORD_1'],2)
    front_nearest=distance_transform_edt(~np.isfinite(front),return_distances=False,return_indices=True)
    front_safe=front[tuple(front_nearest)];blend_width=max(20.,2.*float(field.max()))
    def warp(points):
        projected=points@audit.BASIS.T;coordinates=np.array([(projected[:,1]-audit.BOX[1])*audit.SCALE-.5,(projected[:,0]-audit.BOX[0])*audit.SCALE-.5]);delta=map_coordinates(field,coordinates,order=1,mode='constant',cval=0);outer_depth=map_coordinates(front_safe,coordinates,order=1,mode='nearest');distance=outer_depth-projected[:,2];weight=np.clip((10+blend_width-distance)/blend_width,0,1);weight=weight*weight*(3-2*weight)
        return points-np.array([0,SIN,COS])*(delta*weight)[:,None]
    attrs=np.concatenate([canopy,uv0,uv1],axis=1);debug=attrs[faces][:,:,:3];moved_debug=warp(debug.reshape(-1,3)).reshape(debug.shape);mid_debug=(debug+np.roll(debug,-1,axis=1))*.5;mid_warp=warp(mid_debug.reshape(-1,3)).reshape(debug.shape);errors_debug=np.linalg.norm(mid_warp-(moved_debug+np.roll(moved_debug,-1,axis=1))*.5,axis=2);worst=np.unravel_index(errors_debug.argmax(),errors_debug.shape);print('WORST',worst,'triangle',debug[worst[0]].tolist(),'displacements',np.linalg.norm(moved_debug[worst[0]]-debug[worst[0]],axis=1).tolist(),'mid_displacements',np.linalg.norm(mid_warp[worst[0]]-mid_debug[worst[0]],axis=1).tolist(),flush=True);raise RuntimeError('Focused field diagnosis only; no model written')
    subdivided,parents,history=refine(attrs[faces],warp)
    original=subdivided[:,:,:3].reshape(-1,3);changed=warp(original).astype('<f4').astype(float);delta=np.linalg.norm(changed-original,axis=1);screen_error=np.abs((changed-original)@audit.BASIS[:2].T).max();assert screen_error<.0002;assert changed[:,1].min()>=canopy[:,1].min()-.001
    faces=np.arange(len(changed),dtype=np.uint32).reshape(-1,3);new_cross=np.cross(changed[faces[:,1]]-changed[faces[:,0]],changed[faces[:,2]]-changed[faces[:,0]]);old_cross=np.cross(original[faces[:,1]]-original[faces[:,0]],original[faces[:,2]]-original[faces[:,0]]);new_area=np.linalg.norm(new_cross,axis=1);assert (new_area>1e-10).all();normals=np.repeat(new_cross/new_area[:,None],3,axis=0)
    def append(values,kind='VEC3',integer=False):
        while len(binary)%4:binary.append(0)
        values=np.asarray(values,dtype='<u4'if integer else '<f4');view=len(doc['bufferViews']);doc['bufferViews'].append(dict(buffer=0,byteOffset=len(binary),byteLength=values.nbytes));binary.extend(values.tobytes());i=len(doc['accessors']);doc['accessors'].append(dict(bufferView=view,componentType=5125 if integer else 5126,count=len(values),type=kind,min=values.min(0).tolist(),max=values.max(0).tolist()));return i
    primitive['attributes']['POSITION']=append(changed);primitive['attributes']['NORMAL']=append(normals);primitive['attributes']['TEXCOORD_0']=append(subdivided[:,:,3:5].reshape(-1,2),'VEC2');primitive['attributes']['TEXCOORD_1']=append(subdivided[:,:,5:7].reshape(-1,2),'VEC2');primitive['indices']=append(faces.reshape(-1,1),'SCALAR',True);doc['buffers'][0]['byteLength']=len(binary);encoded=json.dumps(doc,separators=(',',':')).encode();encoded+=b' '*(-len(encoded)%4);binary+=b'\0'*(-len(binary)%4);assert binary[:len(prefix)]==prefix;result=struct.pack('<III',0x46546c67,2,28+len(encoded)+len(binary))+struct.pack('<II',len(encoded),0x4e4f534a)+encoded+struct.pack('<II',len(binary),0x004e4942)+binary
    dest=root/'canopy-recess-candidate-v5';dest.mkdir(exist_ok=False);(dest/'candidate.glb').write_bytes(result);np.save(dest/'original-parent-face.npy',parents);np.save(dest/'prewarp-vertices.npy',original)
    report=dict(status='PRIVATE NEW endpoint geometry; user approval required',source_model_sha256=binding['model_sha256'],model_sha256=hashlib.sha256(result).hexdigest(),position=binding['position'],changed_part='Tipped barrel canopy shell',changed_vertices=int((delta>1e-6).sum()),maximum_ray_recess=float(delta.max()),maximum_screen_drift=screen_error,minimum_y=float(changed[:,1].min()),minimum_double_triangle_area=float(new_area.min()),normal_direction_changes=int((np.einsum('ij,ij->i',old_cross,new_cross)<0).sum()),depth_blend_width=blend_width,minimum_analytic_ray_derivative=1-1.5*float(field.max())/blend_width,refinement=history,original_triangles=40000,final_triangles=len(faces),source_camera_step=.25,margin_pixels=radius_pixels,clearance=.25,original_binary_unchanged=True,panel_gear_materials_unchanged=True,canopy_uvs_interpolated_on_original_faces=True,limits=['Inferred dent hidden below broken panel; source does not establish exact recess construction.','Raster-derived fit requires independent continuous surface intersection and saved-model first-hit verification.','Endpoint only; earlier motion needs separate contact treatment.','New normals are geometric triangle normals; original texture and all UVs retained.'])
    (dest/'manifest.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report),flush=True)
if __name__=='__main__':main()
