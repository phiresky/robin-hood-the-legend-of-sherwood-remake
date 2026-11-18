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
    projected=canopy@audit.BASIS.T;coordinates=np.array([(projected[:,1]-audit.BOX[1])*audit.SCALE-.5,(projected[:,0]-audit.BOX[0])*audit.SCALE-.5]);delta=map_coordinates(field,coordinates,order=1,mode='constant',cval=0)
    front_safe=np.where(np.isfinite(front),front,0);outer_depth=map_coordinates(front_safe,coordinates,order=1,mode='nearest');distance=outer_depth-projected[:,2]
    # Deform the front shell and its thickness together; preserve distant
    # backside/ground contacts along the same projected ray.
    blend_width=max(20.,2.*float(delta.max()))
    weight=np.clip((10+blend_width-distance)/blend_width,0,1);weight=weight*weight*(3-2*weight);delta*=weight
    changed=canopy-np.array([0,SIN,COS])*delta[:,None];changed=changed.astype('<f4').astype(float);screen_error=np.abs((changed-canopy)@audit.BASIS[:2].T).max();assert screen_error<.0002,screen_error
    assert changed[:,1].min()>=canopy[:,1].min()-.001,(changed[:,1].min(),canopy[:,1].min())
    old_cross=np.cross(canopy[faces[:,1]]-canopy[faces[:,0]],canopy[faces[:,2]]-canopy[faces[:,0]]);new_cross=np.cross(changed[faces[:,1]]-changed[faces[:,0]],changed[faces[:,2]]-changed[faces[:,0]]);new_area=np.linalg.norm(new_cross,axis=1);assert (new_area>1e-9).all();normals=np.zeros_like(changed)
    # Every primitive triangle has separate atlas vertices in this export.
    assert len(np.unique(faces))==len(changed) and faces.size==len(changed)
    normals[faces.ravel()]=np.repeat(new_cross/new_area[:,None],3,axis=0)
    raw=(LIB/binding['model']).read_bytes();assert hashlib.sha256(raw).hexdigest()==binding['model_sha256'];n=struct.unpack_from('<I',raw,12)[0];doc=json.loads(raw[20:20+n]);binary=bytearray(raw[28+n:]);prefix=bytes(binary);node=next(o for o in doc['nodes']if o.get('name')=='Tipped barrel canopy shell');assert not any(k in node for k in ['translation','rotation','scale','matrix']);scene_root=doc['nodes'][doc['scenes'][0]['nodes'][0]];assert np.allclose(scene_root['translation'],-np.array(binding['position']),rtol=0,atol=1e-10);assert doc['nodes'].index(node)in scene_root['children'];mesh=doc['meshes'][node['mesh']];assert len(mesh['primitives'])==1;primitive=mesh['primitives'][0]
    def append(values):
        while len(binary)%4:binary.append(0)
        values=np.asarray(values,dtype='<f4');view=len(doc['bufferViews']);doc['bufferViews'].append(dict(buffer=0,byteOffset=len(binary),byteLength=values.nbytes));binary.extend(values.tobytes());i=len(doc['accessors']);doc['accessors'].append(dict(bufferView=view,componentType=5126,count=len(values),type='VEC3',min=values.min(0).tolist(),max=values.max(0).tolist()));return i
    primitive['attributes']['POSITION']=append(changed);primitive['attributes']['NORMAL']=append(normals);doc['buffers'][0]['byteLength']=len(binary);encoded=json.dumps(doc,separators=(',',':')).encode();encoded+=b' '*(-len(encoded)%4);binary+=b'\0'*(-len(binary)%4);assert binary[:len(prefix)]==prefix;result=struct.pack('<III',0x46546c67,2,28+len(encoded)+len(binary))+struct.pack('<II',len(encoded),0x4e4f534a)+encoded+struct.pack('<II',len(binary),0x004e4942)+binary
    dest=root/'canopy-recess-candidate-v3';dest.mkdir(exist_ok=False);(dest/'candidate.glb').write_bytes(result)
    report=dict(status='PRIVATE NEW endpoint geometry; user approval required',source_model_sha256=binding['model_sha256'],model_sha256=hashlib.sha256(result).hexdigest(),position=binding['position'],changed_part='Tipped barrel canopy shell',changed_vertices=int((delta>1e-6).sum()),maximum_ray_recess=float(delta.max()),maximum_screen_drift=screen_error,minimum_y=float(changed[:,1].min()),minimum_double_triangle_area=float(new_area.min()),normal_direction_changes=int((np.einsum('ij,ij->i',old_cross,new_cross)<0).sum()),depth_blend_width=blend_width,minimum_analytic_ray_derivative=1-1.5*float(field.max())/blend_width,source_camera_step=.25,margin_pixels=radius_pixels,clearance=.25,original_binary_unchanged=True,panel_gear_uv_materials_unchanged=True,limits=['Inferred dent hidden below broken panel; source does not establish exact recess construction.','Raster-derived fit requires independent continuous surface intersection and saved-model first-hit verification.','Endpoint only; earlier motion needs separate contact treatment.','New normals are geometric triangle normals; original texture and all UVs retained.'])
    (dest/'manifest.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report),flush=True)
if __name__=='__main__':main()
