"""Private initial contact reconstruction with exact retained-face provenance."""
from pathlib import Path
import ast,copy,io,json,struct,sys
import numpy as np
from PIL import Image
from build_retained_receiver_leaf_proof import load,arr,sha
from audit_retained_receiver_leaf_proof import image_bytes
from qualify import matrix
ROOT=Path(__file__).resolve().parents[4];B=ROOT/'level-editor/work/active/croisement02/profile01-current-input-v1';OUT=B/'contact-candidate-v5';OUT.mkdir(exist_ok=False)
source=B/'source-role-components-v1/tree00-source-components.glb';source_before=sha(source);d,raw=load(source);binary=bytearray(raw);identity=json.loads((B/'contact-surface-identity-v1/report.json').read_text());layers=json.loads((B/'contact-surface-identity-v1/all-original-background-depth-layers.json').read_text());temporal_layers=json.loads((B/'contact-surface-identity-v1/temporal-underlayers.json').read_text());selected=sorted({r['triangle'] for r in identity['triangles']}|set(layers['front_triangles'])|set(temporal_layers['front_triangles']));assert len(selected)<40
original=copy.deepcopy(d);front=d['meshes'][0]['primitives'][0];indices=arr(d,raw,front['indices']).reshape(-1,3);kept=np.ones(len(indices),bool);kept[selected]=False

def blob(value):
    binary.extend(b'\0'*((-len(binary))%4));view=dict(buffer=0,byteOffset=len(binary),byteLength=len(value));binary.extend(value);d['bufferViews'].append(view);return len(d['bufferViews'])-1

def values(value,kind):
    integer=kind=='SCALAR';v=np.asarray(value,dtype='<u4'if integer else'<f4');a=dict(bufferView=blob(v.tobytes()),componentType=5125 if integer else 5126,count=v.size if integer else len(v),type=kind)
    if kind=='VEC3':a.update(min=v.min(0).tolist(),max=v.max(0).tolist())
    d['accessors'].append(a);return len(d['accessors'])-1
front['indices']=values(indices[kept].ravel(),'SCALAR')
# Rasterize only original selected source surfaces to preserve their observed
# coverage in a complementary material; this is not the acceptance domain.
trace_recipe=Path(__file__).with_name('audit_sprig_full_scene_first_hit.py');tree=ast.parse(trace_recipe.read_text());fn=next(n for n in tree.body if isinstance(n,ast.FunctionDef)and n.name=='trace');exec(compile(ast.Module(body=[fn],type_ignores=[]),str(trace_recipe),'exec'));r=np.deg2rad(35);cache={};sys.argv.append('--respect-sidedness')
isolated=copy.deepcopy(original);extra=np.asarray(indices[selected].ravel(),dtype='<u4').tobytes();temporary=raw+b'\0'*((-len(raw))%4);isolated['bufferViews'].append(dict(buffer=0,byteOffset=len(temporary),byteLength=len(extra)));isolated['accessors'].append(dict(bufferView=len(isolated['bufferViews'])-1,componentType=5125,count=len(extra)//4,type='SCALAR'));isolated['meshes'][0]['primitives']=[copy.deepcopy(isolated['meshes'][0]['primitives'][0])];isolated['meshes'][0]['primitives'][0]['indices']=len(isolated['accessors'])-1;temporary+=extra
original_positions=arr(original,raw,original['meshes'][0]['primitives'][0]['attributes']['POSITION']);world=(np.c_[original_positions,np.ones(len(original_positions))]@matrix(original['nodes'][0]).T)[:,:3];q=np.c_[world[:,0],world[:,2]*np.sin(r)-world[:,1]*np.cos(r),world[:,1]*np.sin(r)+world[:,2]*np.cos(r)];qtri=q[indices[selected]];lo=np.floor(qtri[:,:,:2].min((0,1))).astype(int)-1;hi=np.ceil(qtri[:,:,:2].max((0,1))).astype(int)+1;yy,xx=np.mgrid[lo[1]:hi[1],lo[0]:hi[0]];points=np.c_[xx.ravel()+.5,yy.ravel()+.5];_,rgba,_=trace(isolated,temporary,[0],0,points)
background_path=ROOT/'level-editor/library/mission-states/croisement02/resources/df7939d17d06ef4a9a930aeefafb8c9571b9bfc5dd982c2b39f4c04b0e2b58d2.png';background=np.array(Image.open(background_path).convert('RGBA'));receiver=background.copy();receiver[:,:,3]=0;receiver[yy.ravel(),xx.ravel(),3]=rgba[:,3]
context=ROOT/'level-editor/work/active/croisement02/full-parent-attachment-context-v1';native_frame=json.loads((context/'native-frames.json').read_text())[0];native=np.array(Image.open(context/native_frame['image']['path']).convert('RGBA'));rgb=native[:,:,:3].astype(np.uint16);key=((rgb[:,:,0]>>3)<<11)|((rgb[:,:,1]>>2)<<5)|(rgb[:,:,2]>>3);native[:,:,3]=((key!=0x7c0)&(key!=31))*255;canvas=Image.new('RGBA',(1792,1152));canvas.paste(Image.fromarray(native),tuple(native_frame['top_left']));owner=np.array(canvas);gray=owner.copy();gray[:,:,:3]=128

def material(name,pixels):
    output=io.BytesIO();Image.fromarray(pixels).save(output,format='PNG');d['images'].append(dict(bufferView=blob(output.getvalue()),mimeType='image/png'));d.setdefault('samplers',[]).append(dict(magFilter=9728,minFilter=9728,wrapS=33071,wrapT=33071));d['textures'].append(dict(source=len(d['images'])-1,sampler=len(d['samplers'])-1));d['materials'].append(dict(name=name,pbrMetallicRoughness=dict(baseColorTexture=dict(index=len(d['textures'])-1),metallicFactor=0,roughnessFactor=1),alphaMode='MASK',alphaCutoff=.5,doubleSided=False,extensions={'KHR_materials_unlit':{}}));return len(d['materials'])-1
known_mat=material('Exact initial native contact foliage',owner);gray_mat=material('Unapproved complementary rear with observed alpha',gray);receiver_mat=material('Independent background on reconstructed receiver',receiver)
roles=[dict(node=0,role='source-owner'),dict(node=1,role='static-receiver'),dict(node=2,role='static-receiver')];parts=[]
for group in ['left','right']:
    for role in ['owner','receiver']:
        path=B/f'contact-prototype-v2/{group}-{role}/solid-mesh.npz';mesh=np.load(path);q=mesh['art_depth_vertices'];tri=mesh['triangles'];world=np.c_[q[:,0],-np.cos(r)*q[:,1]+np.sin(r)*q[:,2],np.sin(r)*q[:,1]+np.cos(r)*q[:,2]];ids=tri[:,::-1];t=world[ids];face_norm=np.cross(t[:,1]-t[:,0],t[:,2]-t[:,0]);norm=np.zeros_like(world)
        for corner in range(3):np.add.at(norm,ids[:,corner],face_norm)
        norm/=np.linalg.norm(norm,axis=1)[:,None];attrs=dict(POSITION=values(world,'VEC3'),NORMAL=values(norm,'VEC3'),TEXCOORD_0=values(q[:,:2]/[1792,1152],'VEC2'));frontward=np.cross(q[tri[:,1]]-q[tri[:,0]],q[tri[:,2]]-q[tri[:,0]])[:,2]>0;primitives=[]
        for use,mat in [(frontward,known_mat if role=='owner'else receiver_mat),(~frontward,gray_mat if role=='owner'else receiver_mat)]:
            primitives.append(dict(mode=4,attributes=copy.deepcopy(attrs),indices=values(ids[use].ravel(),'SCALAR'),material=mat))
        ni=len(d['nodes']);d['nodes'].append(dict(name=f'Reconstructed {group} contact {role}',mesh=len(d['meshes'])));d['meshes'].append(dict(primitives=primitives));d['scenes'][d.get('scene',0)]['nodes'].append(ni);roles.append(dict(node=ni,role='source-owner'if role=='owner'else'static-receiver'));parts.append(dict(node=ni,group=group,role=role,prototype_sha256=sha(path),triangles=len(tri)))
binary.extend(b'\0'*((-len(binary))%4));d['buffers']=[dict(byteLength=len(binary))];d.setdefault('extensionsUsed',[])
if 'KHR_materials_unlit'not in d['extensionsUsed']:d['extensionsUsed'].append('KHR_materials_unlit')
payload=json.dumps(d,separators=(',',':')).encode();payload+=b' '*((-len(payload))%4);target=OUT/'initial.glb';target.write_bytes(struct.pack('<III',0x46546c67,2,28+len(payload)+len(binary))+struct.pack('<II',len(payload),0x4e4f534a)+payload+struct.pack('<II',len(binary),0x004e4942)+binary);(OUT/'components.json').write_text(json.dumps(dict(version=1,model_sha256=sha(target),owner=dict(kind='map-animation',index=5),components=roles),indent=2)+'\n')
assert sha(source)==source_before;report=dict(status='PRIVATE_INITIAL_CONTACT_CANDIDATE_REQUIRES_PROOF',source_sha256=sha(source),model_sha256=sha(target),replaced_original_front_triangles=selected,retained_front_triangle_count=int(kept.sum()),retained_original_binary_prefix_exact=bytes(binary[:len(raw)])==raw,parts=parts,receiver_original_surface_alpha_pixels=int((rgba[:,3]>0).sum()),background_sha256=sha(background_path),limits=['Initial source only; new contact body motion/temporal materials not yet applied.','All other original primitives, attributes, images and animation channels preserved byte-for-byte; only the enumerated front indices replaced by disclosed closed bodies.','Receiver alpha preserves observed coverage of original selected surfaces; fixed3367pixel acceptance domain unchanged.','New depth/geometry inferred and requires root/user review; no old exact-depth pass implied.','Native source-first-hit, outside-surface coverage and saved context views remain required.']);(OUT/'report.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report))
