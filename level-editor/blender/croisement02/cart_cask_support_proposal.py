"""Add an explicitly inferred hidden support and cord to the frozen terminal cask."""
import argparse,hashlib,json,math,struct
import numpy as np
from scipy.spatial.transform import Rotation
from cart_motion_glb_survey import OUT,LIB,SIN,COS
from cart_cask_tree_rays import BASE,primitives,hits

def sha(b):return hashlib.sha256(b).hexdigest()

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--routed',action='store_true');args=parser.parse_args()
    scope=json.loads((OUT/'inputs/cart-scoped-inputs.json').read_text())['rows'][0];binding=next(b for b in scope['family']['physical']['applied']if b['model_sha256'].startswith('c6e415'));raw=(LIB/binding['model']).read_bytes();assert sha(raw)==binding['model_sha256'];n=struct.unpack_from('<I',raw,12)[0];doc=json.loads(raw[20:20+n]);binary=bytearray(raw[28+n:]);prefix=bytes(binary)
    evidence=OUT/'south-cart/cask-tree-ray-audit-v1';gap=json.loads((evidence/'anchor-wood-gap.json').read_text());contact_record=json.loads((evidence/'terminal-cask-contact.json').read_text());cask=np.array(contact_record['supported_contact'][0]['hit']['world']);wood=next(r for r in gap['nearest_wood']if r['asset']=='croisement02-tree-34');joint=np.array(wood['world']);px,py=gap['anchor_screen'];anchor=np.array([px,(joint[2]*SIN-py)/COS,joint[2]]);direction=(anchor-joint)/np.linalg.norm(anchor-joint);support_start=joint-direction*3;origin=np.array(binding['position'])
    original_schema=sha(json.dumps({k:doc.get(k)for k in ['meshes','materials','images','textures','samplers']},sort_keys=True).encode())
    def append(rows,kind,dtype='<f4',component=5126):
        while len(binary)%4:binary.append(0)
        arr=np.array(rows,dtype=dtype);start=len(binary);binary.extend(arr.tobytes());view=len(doc['bufferViews']);doc['bufferViews'].append(dict(buffer=0,byteOffset=start,byteLength=arr.nbytes));index=len(doc['accessors']);a=dict(bufferView=view,componentType=component,count=len(arr),type=kind)
        if kind=='VEC3':a.update(min=arr.min(0).tolist(),max=arr.max(0).tolist())
        doc['accessors'].append(a);return index
    def cylinder(name,start,end,radius,sides=12):
        axis=end-start;axis/=np.linalg.norm(axis);ref=np.array([0.,1.,0.])if abs(axis[1])<.9 else np.array([1.,0.,0.]);u=np.cross(axis,ref);u/=np.linalg.norm(u);v=np.cross(axis,u);vertices=[];normals=[];faces=[]
        for center in [start,end]:
            for i in range(sides):
                radial=u*math.cos(i*math.tau/sides)+v*math.sin(i*math.tau/sides);vertices.append((center+radius*radial-origin).tolist());normals.append(radial.tolist())
        for i in range(sides):
            j=(i+1)%sides;faces.extend([[i,j,sides+j],[i,sides+j,sides+i]])
        for ring,center,normal in [(0,start,-axis),(sides,end,axis)]:
            base=len(vertices)
            for i in range(sides):vertices.append(vertices[ring+i]);normals.append(normal.tolist())
            vertices.append((center-origin).tolist());normals.append(normal.tolist());ci=len(vertices)-1
            for i in range(sides):
                j=(i+1)%sides;faces.append([ci,base+j,base+i]if ring==0 else[ci,base+i,base+j])
        position=append(vertices,'VEC3');normal=append(normals,'VEC3');indices=append(np.array(faces).reshape(-1,1),'SCALAR','<u4',5125);material=len(doc['materials']);doc['materials'].append(dict(name=name+' / inferred neutral',pbrMetallicRoughness=dict(baseColorFactor=[.38,.40,.43,1],metallicFactor=0,roughnessFactor=1)))
        mesh=len(doc['meshes']);doc['meshes'].append(dict(name=name,primitives=[dict(attributes=dict(POSITION=position,NORMAL=normal),indices=indices,material=material)]));node=len(doc['nodes']);doc['nodes'].append(dict(name=name,mesh=mesh,extras=dict(inferred_hidden_structure=True,approval_status='private grouped geometry proposal')));doc['scenes'][doc.get('scene',0)]['nodes'].append(node)
    if args.routed:
        route=json.loads((evidence/'hidden-support-route.json').read_text());points=[np.array([x,(route['constant_world_z']*SIN-y)/COS,route['constant_world_z']])for x,y in route['screen_points']]
        for i,(a,b)in enumerate(zip(points,points[1:])):cylinder(f'Inferred hidden suspension brace segment {i}',a,b,1.0,12)
    else:
        points=[support_start,anchor];cylinder('Inferred tree34 suspension support',support_start,anchor,2.0)
    cylinder('Inferred cart-trap suspension cord',anchor,cask,.42,8)
    assert bytes(binary[:len(prefix)])==prefix
    doc['buffers'][0]['byteLength']=len(binary);encoded=json.dumps(doc,separators=(',',':')).encode();encoded+=b' '*((-len(encoded))%4);binary+=b'\0'*((-len(binary))%4);result=struct.pack('<4sII',b'glTF',2,28+len(encoded)+len(binary))+struct.pack('<I4s',len(encoded),b'JSON')+encoded+struct.pack('<I4s',len(binary),b'BIN\0')+binary
    context=json.loads((BASE/'context.json').read_text());parts=[p for a in context['assets']for p in primitives(a)];occlusion=[]
    sample_points=[a*(1-t)+b*t for a,b in zip(points,points[1:]) for t in np.linspace(0,1,3)]
    for index,point in enumerate(sample_points):
        screen=[point[0],point[2]*SIN-point[1]*COS];found=hits(parts,screen);front=[h for h in found if h['camera_depth']>point@[0,SIN,COS]+.05];occlusion.append(dict(index=index,screen=screen,world=point.tolist(),occluder=front[0]if front else None))
    out=OUT/('south-cart/hidden-support-proposal-v2'if args.routed else'south-cart/hidden-support-proposal-v1');out.mkdir(exist_ok=True);(out/'candidate.glb').write_bytes(result);manifest=dict(status='PRIVATE INFERRED TERMINAL SUPPORT; grouped review required',model_sha256=sha(result),source_cask_sha256=binding['model_sha256'],source_tree_context_sha256=sha((BASE/'context.json').read_bytes()),position=binding['position'],frozen_cask_payload_unchanged=True,original_mesh_material_schema_sha256=original_schema,tree_geometry_modified=False,attachment_tree=wood['asset'],wood_surface_joint=joint.tolist(),support_start=support_start.tolist(),inferred_anchor=anchor.tolist(),inferred_anchor_screen=[px,py],support_chord=float(np.linalg.norm(anchor-support_start)),support_span=float(sum(np.linalg.norm(b-a)for a,b in zip(points,points[1:]))),support_radius=1. if args.routed else 2.,support_world_points=[p.tolist()for p in points],support_route_inferred=args.routed,cask_surface_contact=cask.tolist(),contact_source_line_extension=contact_record['supported_contact'][0]['line_extension'],rope_radius=.42,rope_span=float(np.linalg.norm(cask-anchor)),support_centerline_hidden_samples=sum(r['occluder']is not None for r in occlusion),support_centerline_samples=len(occlusion),occlusion=occlusion,alternatives=[r for r in gap['nearest_wood']if r['asset']!='croisement02-tree-34'],limits=['Support is inferred cart-trap assembly geometry, not an observed branch or alteration of the approved tree.','Centerline concealment does not prove finite-radius concealment; surface/contact review required.','Static terminal proposal only; complete rope and cask motion remain open.','Neutral material is intentionally unapproved; no texture synthesis or publication.']);(out/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n');print({k:manifest[k]for k in ['model_sha256','support_span','rope_span','support_centerline_hidden_samples','support_centerline_samples']})
if __name__=='__main__':main()
