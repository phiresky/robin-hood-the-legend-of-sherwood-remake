"""Sample actual retained terrain triangles below receiver and closed rock feet."""
from pathlib import Path
import sys,json,hashlib,numpy as np
WT=Path(__file__).resolve().parents[4];B=WT/'level-editor/work/active/croisement03/recovery-oct12-v1';D=B/'rock068-repair-oct25-v1';O=D/(sys.argv[1] if len(sys.argv)>1 else 'vector-domain-v9');T=D/'root-terrain-context-oct25-v1';sys.path.insert(0,str(B/'mission-families-oct23-v2/tools'));import glbio
sha=lambda p:hashlib.sha256(Path(p).read_bytes()).hexdigest();context=json.loads((T/'context.json').read_text())
for p,h in context['pins'].items():assert sha(T/p)==h
terrain=T/context['scene_asset']['model'];td,tb=glbio.load(terrain);tri=np.concatenate([t for _,_,_,t in glbio.triangles(td,tb)]);assert len(tri)==2
scene=json.loads((B/'canonical-snapshot-oct25-v2/croisement03.rhlos-map.json').read_text());placement=next(p for p in scene['placements'] if 'croisement03-group-068' in p.get('assets',[]));tr=placement['transform'];assert tr['rot_deg']==0;S=np.sin(np.deg2rad(35));C=np.cos(np.deg2rad(35));doc,buf=glbio.load(O/'model.glb');rows=[]
for ni,pi,ma,ts in glbio.triangles(doc,buf):
 name=doc['nodes'][ni]['name'];v=ts.reshape(-1,3);v=np.c_[v[:,0]+tr['dx'],-v[:,2]-tr['dy']/S,v[:,1]+tr['dz']/C].reshape(ts.shape)
 if 'receiver' in name:points=np.vstack([v.reshape(-1,3),v.mean(1)])
 else:points=v.reshape(-1,3);points=points[np.abs(points[:,2])<1e-5]
 points=np.unique(np.round(points,8),axis=0)
 if not len(points):continue
 heights=np.full(len(points),np.nan)
 for t in tri:
  a,b,c=t;M=np.stack([b[:2]-a[:2],c[:2]-a[:2]],axis=1);uv=(points[:,:2]-a[:2])@np.linalg.inv(M).T;inside=(uv[:,0]>=-1e-7)&(uv[:,1]>=-1e-7)&(uv.sum(1)<=1+1e-7);heights[inside]=a[2]+uv[inside,0]*(b[2]-a[2])+uv[inside,1]*(c[2]-a[2])
 delta=points[:,2]-heights;rows.append({'node':name,'primitive':pi,'samples':len(points),'outside_actual_terrain_triangles':int(np.isnan(heights).sum()),'min_height_above_terrain_scene':float(np.nanmin(delta)),'max_height_above_terrain_scene':float(np.nanmax(delta)),'max_height_above_terrain_game':float(np.nanmax(delta)*C)})
 assert np.isfinite(heights).all() and delta.min()>-1e-5 and delta.max()<.489,rows[-1]
report={'status':'ACTUAL_TERRAIN_TRIANGLE_CONTACT_SAMPLES_PASS','model_sha256':sha(O/'model.glb'),'terrain_sha256':sha(terrain),'terrain_triangles':len(tri),'placement':placement['id'],'coordinate_conversion':'Extract standalone map wrapper rotation: asset y-up to map z-up, then apply game placement x, -y/sin35, z/cos35. Terrain GLB is already map z-up.','rows':rows,'scope':'Every receiver triangle vertex and centroid plus every body ground vertex. Receiver offset at most0.4 game units; body feet at terrain height. Not a volumetric terrain collision proof.'};(O/'actual-terrain-contact.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report,indent=2))
