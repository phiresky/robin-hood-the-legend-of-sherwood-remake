from pathlib import Path
import json,struct,math
import numpy as np
B=Path(__file__).resolve().parent;O=B/'coherent-owner-residual-v26';ns={'__file__':str(B/'classify-rays.py')};exec((B/'classify-rays.py').read_text().split('rows=[]\nfor phase')[0],ns);raw=(B/'coherent-owner-body-v26/phase-06.glb').read_bytes();n=struct.unpack_from('<I',raw,12)[0];g=json.loads(raw[20:20+n]);blob=raw[28+n:]
def acc(i):
 a=g['accessors'][i];v=g['bufferViews'][a['bufferView']];return np.frombuffer(blob,dtype={5126:'<f4',5125:'<u4'}[a['componentType']],count=a['count']*{'SCALAR':1,'VEC2':2,'VEC3':3,'VEC4':4}[a['type']],offset=v.get('byteOffset',0)+a.get('byteOffset',0)).reshape(a['count'],-1).astype(float)
p=g['meshes'][g['nodes'][0]['mesh']]['primitives'][0];positions=acc(p['attributes']['POSITION']);faces=acc(p['indices']).astype(int).reshape(-1,3);edges={}
for fi,tri in enumerate(faces):
 for a,b in zip(tri,np.roll(tri,-1)):edges.setdefault(tuple(sorted((int(a),int(b)))),[]).append(fi)
# Independent normal flood, starting from confirmed intended source face.
component={3858};todo=[3858]
while todo:
 fi=todo.pop();tri=faces[fi]
 for a,b in zip(tri,np.roll(tri,-1)):
  for other in edges[tuple(sorted((int(a),int(b))))]:
   if other not in component:component.add(other);todo.append(other)
W=ns['world'][0];angle=math.radians(35);rows=[]
for factor in [1,2,3,4,5,8]:
 hits=[]
 for fi in sorted(component):
  tri=faces[fi];bary=[];lookup={}
  for i in range(factor+1):
   for j in range(factor+1-i):lookup[i,j]=len(bary);bary.append([1-(i+j)/factor,i/factor,j/factor])
  children=[]
  for i in range(factor):
   for j in range(factor-i):
    children.append([lookup[i,j],lookup[i+1,j],lookup[i,j+1]])
    if i+j<factor-1:children.append([lookup[i+1,j],lookup[i+1,j+1],lookup[i,j+1]])
  bary=np.array(bary);base=(bary@positions[tri]).astype('<f4').astype(float);delta=(bary@acc(p['targets'][5]['POSITION'])[tri]).astype('<f4').astype(float);world=(np.c_[base+delta,np.ones(len(base))]@W.T)[:,:3];xy=np.c_[world[:,0]-594,world[:,2]*math.sin(angle)-world[:,1]*math.cos(angle)-659]
  for ci,ch in enumerate(children):
   t=np.round(xy[ch]*16)/16;cross=float(np.linalg.det(np.array([t[1]-t[0],t[2]-t[0]])));
   if cross>=0:continue
   inside=True;margin=100.
   for a,b in zip(t,np.roll(t,-1,axis=0)):
    e=b-a;v=float(e[0]*(192.5-a[1])-e[1]*(174.5-a[0]));include=e[1]>0 or(e[1]==0 and e[0]<0);inside &= v<0 or(v==0 and include);margin=min(margin,float(-v/np.linalg.norm(e)))
   if inside:hits.append({'parent_face':fi,'child':ci,'minimum_screen_edge_distance':margin})
 rows.append({'factor':factor,'covering_front_triangles':hits})
report={'status':'CPU_SAME_SURFACE_SUBDIVISION_PROBE_NO_MODEL_WRITTEN','confirmed_owner_face':3858,'connected_cell_faces':sorted(component),'fixed_topology_proposal':'One uniform subdivision factor across this whole closed cell, all morph phases; interpolate original attributes only, no texture edits or added geometry support','rows':rows,'limits':['This is a single residual-ray probe, not all-phase preservation or actual GPU qualification.','Top-left edge inclusion replaces the earlier overly inclusive CPU boundary test.']};(O/'subdivision-probe.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report,indent=2))
