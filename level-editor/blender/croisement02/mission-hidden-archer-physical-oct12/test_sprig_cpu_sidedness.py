"""Check CPU ray sidedness against known front/back and mirrored triangles."""
from pathlib import Path
import ast,io,sys
import numpy as np
from PIL import Image
from build_retained_receiver_leaf_proof import arr
from audit_retained_receiver_leaf_proof import image_bytes
from qualify import matrix
path=Path(__file__).with_name('audit_sprig_explicit_source_roles.py');tree=ast.parse(path.read_text());definition=next(n for n in tree.body if isinstance(n,ast.FunctionDef)and n.name=='trace');namespace=dict(np=np,arr=arr,image_bytes=image_bytes,matrix=matrix,Image=Image,io=io,sys=sys,r=np.deg2rad(35),cache={});exec(compile(ast.Module(body=[definition],type_ignores=[]),str(path),'exec'),namespace);trace=namespace['trace'];sys.argv.append('--respect-sidedness')
def fixture(front=True,double=False,mirror=False):
 d=dict(accessors=[],bufferViews=[],nodes=[],meshes=[],materials=[dict(doubleSided=double,pbrMetallicRoughness=dict(baseColorTexture=dict(index=0)))],textures=[dict(source=0)],images=[],animations=[]);binary=bytearray()
 def blob(raw):
  binary.extend(b'\0'*((-len(binary))%4));d['bufferViews'].append(dict(buffer=0,byteOffset=len(binary),byteLength=len(raw)));binary.extend(raw);return len(d['bufferViews'])-1
 def add(a,kind,index=False):
  a=np.asarray(a,dtype='<u4'if index else'<f4');d['accessors'].append(dict(bufferView=blob(a.tobytes()),componentType=5125 if index else 5126,count=len(a),type=kind));return len(d['accessors'])-1
 r=np.deg2rad(35);q=np.array([[0,0],[1,0],[0,1]],float);pos=np.c_[q[:,0],-np.cos(r)*q[:,1]+np.sin(r),np.sin(r)*q[:,1]+np.cos(r)];p=dict(attributes=dict(POSITION=add(pos,'VEC3'),TEXCOORD_0=add(np.zeros((3,2)),'VEC2')),indices=add([0,2,1]if front else[0,1,2],'SCALAR',True),material=0);d['meshes']=[dict(primitives=[p])];d['nodes']=[dict(mesh=0,scale=[-1 if mirror else 1,1,1])];d['animations']=[dict(samplers=[dict(input=add([0],'SCALAR'),output=add([0],'SCALAR'))])];im=Image.new('RGBA',(1,1),(120,80,30,255));stream=io.BytesIO();im.save(stream,format='PNG');d['images']=[dict(bufferView=blob(stream.getvalue()),mimeType='image/png')];return d,bytes(binary),np.array([[-.2 if mirror else .2,.2]])
for front,double,mirror,expected in [(True,False,False,True),(False,False,False,False),(False,True,False,True),(True,False,True,True),(False,False,True,False),(False,True,True,True)]:
 d,b,points=fixture(front,double,mirror);depth,rgb,geometry=trace(d,b,[0],0,points);assert bool(np.isfinite(depth[0]))==expected,(front,double,mirror,depth)
 if expected:assert tuple(rgb[0])==(120,80,30,255)
print('SIX_FRONT_BACK_MIRROR_CASES_PASS')
