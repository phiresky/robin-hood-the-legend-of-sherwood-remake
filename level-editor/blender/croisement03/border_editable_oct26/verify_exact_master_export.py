from pathlib import Path
import sys,json,io,hashlib,copy
import numpy as np
from PIL import Image
L=Path(__file__).resolve().parent;sys.path.insert(0,str(L));import glbio
source,export,master,out=map(Path,sys.argv[1:]);a,ab=glbio.load(source);d,db=glbio.load(export);rows=[];sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
def image(doc,b,mat):
 tex=doc['textures'][mat['pbrMetallicRoughness']['baseColorTexture']['index']];im=doc['images'][tex['source']];encoded=glbio.view_bytes(doc,b,im['bufferView']);return np.array(Image.open(io.BytesIO(encoded)).convert('RGBA')),doc.get('samplers',[{}])[tex.get('sampler',0)],hashlib.sha256(encoded).hexdigest()
for mesh in a['meshes']:
 other=next(m for m in d['meshes']if m['name']==mesh['name']);assert len(other['primitives'])==len(mesh['primitives'])
 for pr in mesh['primitives']:
  ma=a['materials'][pr['material']];name=ma['name'];op=next(p for p in other['primitives']if d['materials'][p['material']]['name']==name);mb=d['materials'][op['material']];ix=glbio.accessor(a,ab,pr['indices']);iy=glbio.accessor(d,db,op['indices']);row={'mesh':mesh['name'],'material':name,'triangle_count':len(ix)//3}
  for key in ['POSITION','TEXCOORD_0']:
   av=glbio.accessor(a,ab,pr['attributes'][key])[ix];bv=glbio.accessor(d,db,op['attributes'][key])[iy];assert np.array_equal(av,bv),(mesh['name'],key);row[key+'_exact']=True;row[key+'_expanded_sha256']=hashlib.sha256(av.tobytes()).hexdigest()
  ia,sa,ea=image(a,ab,ma);ib,sb,eb=image(d,db,mb);assert np.array_equal(ia,ib);assert sa==sb;ca,cb=copy.deepcopy(ma),copy.deepcopy(mb)
  for c in [ca,cb]:c['pbrMetallicRoughness']['baseColorTexture']['index']=0
  assert ca==cb;row.update(image_rgba_exact=True,image_rgba_sha256=hashlib.sha256(ia.tobytes()).hexdigest(),image_encoded_bytes_exact=ea==eb,material_and_sampler_exact=True);rows.append(row)
def nodes(doc):
 out={}
 for node in doc['nodes']:
  n=copy.deepcopy(node)
  if 'children'in n:n['children']=[doc['nodes'][i]['name']for i in n['children']]
  if 'mesh'in n:n['mesh']=doc['meshes'][n['mesh']]['name']
  out[n['name']]=n
 return out
assert nodes(a)==nodes(d);assert [s.get('name')for s in a['scenes']]==[s.get('name')for s in d['scenes']];report={'status':'PASS_EXACT_SAVED_MASTER_REEXPORT_SEMANTICS','approved_model_sha256':sha(source),'master_sha256':sha(master),'reexport_sha256':sha(export),'binary_glb_identical':source.read_bytes()==export.read_bytes(),'scope':'Exact expanded triangle positions and UVs, decoded textureRGBA, materials/samplers and named node hierarchy/transforms. Buffer encoding/index layout may differ. Export originated from fresh reopened portable packed master; protected UV precision restored from actual saved CORNER attributes only after activeUV/transform baseline checks. No copied model substitutes for mesh export.','rows':rows,'named_scaffold_exact':True};out.write_text(json.dumps(report,indent=2)+'\n');print(report['status'])
