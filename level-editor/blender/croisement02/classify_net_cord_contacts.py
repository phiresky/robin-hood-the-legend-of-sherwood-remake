"""Separate seam-local cord contacts from separated longitudinal segments."""
import argparse,json,sys
from pathlib import Path
import numpy as np
from scipy.ndimage import gaussian_filter1d
p=argparse.ArgumentParser();p.add_argument('base',type=Path);a=p.parse_args();B=a.base;sys.path.insert(0,str(B));from native_pose_v62 import NativePose
source=B/'motion-candidate-v67/nonadjacent-cord-contact-screen.json';raw=json.loads(source.read_text());out=[]
for record in raw['results']:
 key=record['family'];m=NativePose(B/'motion-candidate-v67'/(key+'.glb'));row=next(r for r in m.sample(record['tick'])[0]if r['name']in ['Empty bag hanging cord','Bag hanging cord']);v=row['vertices'];f=row['faces'];base=m.read(row['primitive']['attributes']['POSITION']);param=(base[:,1]-base[:,1].min())/np.ptp(base[:,1]);samples=np.linspace(0,1,128)
 centers=np.array([np.median(v[np.argsort(abs(param-t))[:24]],axis=0)for t in samples]);centers=gaussian_filter1d(centers,1.5,axis=0);arc=np.r_[0,np.cumsum(np.linalg.norm(np.diff(centers,axis=0),axis=1))];vertex_arc=np.interp(param,samples,arc);face_arc=vertex_arc[f];details=[]
 for i,j in record['introduced_pairs']:
  shared=float(np.linalg.norm(v[f[i],None,:]-v[f[j]][None,:,:],axis=2).min())
  interval_gap=max(0,float(max(face_arc[i].min(),face_arc[j].min())-min(face_arc[i].max(),face_arc[j].max())))
  details.append(dict(faces=[i,j],shared_position_distance=shared,longitudinal_arc_interval_gap=interval_gap,centroid_arc_separation=float(abs(face_arc[i].mean()-face_arc[j].mean())),classification='geometric_seam_contact'if shared<1e-4 else'overlapping_longitudinal_sections'if interval_gap<1e-4 else'separated_longitudinal_sections'))
 counts={k:sum(d['classification']==k for d in details)for k in ['geometric_seam_contact','overlapping_longitudinal_sections','separated_longitudinal_sections']};out.append(dict(family=key,tick=record['tick'],centerline_arc_proxy_length=float(arc[-1]),counts=counts,maximum_arc_interval_gap=max([d['longitudinal_arc_interval_gap']for d in details],default=0),contacts=details))
path=B/'motion-candidate-v67/contact-structure-classification.json';path.write_text(json.dumps(dict(status='STRUCTURE_CLASSIFICATION_REQUIRES_CLOSEUP_REVIEW',results=out,limitations=['Arc coordinate is a smoothed median centerline proxy indexed by the original cord height, not an exact physical strand parameter.','Overlapping longitudinal sections may be twisted/joined rope facets; they are not automatically defects.','Only introduced pairs from the selected-pose screen are classified.']),indent=2)+'\n');print([(r['family'],r['tick'],r['counts'],r['maximum_arc_interval_gap'])for r in out])
