from pathlib import Path
import json,struct,math,io,hashlib
import numpy as np
from PIL import Image
B=Path(__file__).resolve().parent;O=B/'coherent-owner-residual-v26';O.mkdir(exist_ok=True);ns={'__file__':str(B/'classify-rays.py')};exec((B/'classify-rays.py').read_text().split('rows=[]\nfor phase')[0],ns);angle=math.radians(35);reports=[]
for phase in [6,8]:
 path=B/f'coherent-owner-body-v26/phase-{phase:02}.glb';raw=path.read_bytes();n=struct.unpack_from('<I',raw,12)[0];g=json.loads(raw[20:20+n]);blob=raw[28+n:]
 def acc(i):
  a=g['accessors'][i];v=g['bufferViews'][a['bufferView']];return np.frombuffer(blob,dtype={5126:'<f4',5123:'<u2',5125:'<u4'}[a['componentType']],count=a['count']*{'SCALAR':1,'VEC2':2,'VEC3':3,'VEC4':4}[a['type']],offset=v.get('byteOffset',0)+a.get('byteOffset',0)).reshape(a['count'],-1).astype(float)
 world={}
 def visit(i,parent):
  world[i]=parent@ns['mat'](g['nodes'][i])
  for child in g['nodes'][i].get('children',[]):visit(child,world[i])
 for node in g['scenes'][g.get('scene',0)]['nodes']:visit(node,ns['frame']@ns['place'])
 hits=[];point=np.array([174.5,192.5]);textures={}
 for ni,node in enumerate(g['nodes']):
  if 'mesh'not in node:continue
  for pi,p in enumerate(g['meshes'][node['mesh']]['primitives']):
   pos=acc(p['attributes']['POSITION']);
   if ni==0:pos+=acc(p['targets'][phase-1]['POSITION'])
   w=(np.c_[pos,np.ones(len(pos))]@world[ni].T)[:,:3];screen=np.c_[w[:,0]-594,w[:,2]*math.sin(angle)-w[:,1]*math.cos(angle)-659];depth=w[:,1]*math.sin(angle)+w[:,2]*math.cos(angle);indices=acc(p['indices']).astype(int).reshape(-1,3);mi=p['material'];m=g['materials'][mi];tex=m['pbrMetallicRoughness']['baseColorTexture'];uv=acc(p['attributes']['TEXCOORD_'+str(tex.get('texCoord',0))]);v=g['bufferViews'][g['images'][g['textures'][tex['index']]['source']]['bufferView']];image=np.array(Image.open(io.BytesIO(blob[v.get('byteOffset',0):v.get('byteOffset',0)+v['byteLength']])).convert('RGBA'));H,W=image.shape[:2]
   for ti,tri in enumerate(indices):
    if np.any(point<screen[tri].min(0)-.1)or np.any(point>screen[tri].max(0)+.1):continue
    for grid in [None,16,256]:
     t=screen[tri]if grid is None else np.round(screen[tri]*grid)/grid;a,b,c=t;ab=b-a;ac=c-a;det=ab[0]*ac[1]-ab[1]*ac[0]
     if abs(det)<1e-14:continue
     q=point-a;u=(q[0]*ac[1]-q[1]*ac[0])/det;v2=(ab[0]*q[1]-ab[1]*q[0])/det;inside=u>=-1e-8 and v2>=-1e-8 and u+v2<=1+1e-8;front=det<0 or m.get('doubleSided',False)
     if not inside:continue
     bary=np.array([1-u-v2,u,v2]);st=bary@uv[tri];texel=np.floor(st*[W,H]).astype(int);tx,ty=np.clip(texel,[0,0],[W-1,H-1]);rgba=image[ty,tx].tolist();d=float(bary@depth[tri]);encoded=round(((192.5+659)*math.sin(angle)**2+d*math.sin(angle)*math.cos(angle))/1152*65535)
     hits.append({'node':ni,'primitive':pi,'material':mi,'triangle':ti,'grid':grid,'front':bool(front),'screen':screen[tri].tolist(),'det':float(det),'barycentric':bary.tolist(),'uv_texel_continuous':(st*[W,H]).tolist(),'texel':[int(tx),int(ty)],'rgba':rgba,'ray_depth':d,'encoded_depth':encoded,'vertex_uv_texels':(uv[tri]*[W,H]).tolist()})
 native=np.array(Image.open(B/f'review-v1/native-{phase:02}.png'));reports.append({'phase':phase,'model_sha256':hashlib.sha256(raw).hexdigest(),'xy':[174,192],'expected':native[192,174].tolist(),'actual':[99,105,8,255],'actual_depth':60550,'native_neighbors':[{'xy':[x,y],'rgba':native[y,x].tolist()}for y in range(191,194)for x in range(173,176)],'hits':sorted(hits,key=lambda h:-h['ray_depth'])})
(O/'source-ray-trace.json').write_text(json.dumps({'status':'ACTUAL_SINGLE_PIXEL_DIAGNOSIS_NOT_FIX','rows':reports,'limits':['Actual GPU authoritative. Quantized CPU interpolation is diagnostic, not a GPU oracle.','No model/texture/domain changes.']},indent=2)+'\n');print(json.dumps([{'phase':r['phase'],'hits':[{k:h[k]for k in ['node','material','triangle','grid','front','texel','rgba','encoded_depth','uv_texel_continuous']}for h in r['hits']]}for r in reports],indent=2))
