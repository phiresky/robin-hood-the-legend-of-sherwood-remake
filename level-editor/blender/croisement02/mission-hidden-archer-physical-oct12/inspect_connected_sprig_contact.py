"""Classify receiver penetration against explicitly declared attachment, all poses."""
from pathlib import Path
import json,numpy as np
from scipy.special import logsumexp
from build_retained_receiver_leaf_proof import load,arr
ROOT=Path(__file__).resolve().parents[4];BASE=ROOT/'level-editor/work/active/croisement02';OUT=BASE/'connected-sprig-candidate-v2';spec=json.loads((BASE/'connected-sprig-receiver-v1/spec.json').read_text());construction=json.loads((OUT/'construction.json').read_text());r=np.deg2rad(35)
def field(p):
 ds=[]
 for item in spec['controls']:
  a,b=np.array(item['start'],float),np.array(item['end'],float);mid=(a+b)/2;t=b-a;length=np.linalg.norm(t);t/=length;s=np.cross(t,[0,0,1]);s/=np.linalg.norm(s);n=np.cross(t,s);q=p-mid;v=np.c_[q@t/(length/2+.5),q@s/item['half_width'],q@n/item['half_depth']];ds.append((np.linalg.norm(v,axis=1)-1)*min(item['half_width'],item['half_depth']))
 return -logsumexp(-np.array(ds)*5,axis=0)/5
rows=[]
for row in construction['frames']:
 d,b=load(Path(row['path']));p=d['meshes'][0]['primitives'][0];pos=arr(d,b,p['attributes']['POSITION']).astype(float);sam=d['animations'][0]['samplers'][0];times=arr(d,b,sam['input']).ravel();weights=arr(d,b,sam['output']).reshape(len(times),-1)[row['frame']]
 for target,w in zip(p['targets'],weights):pos+=arr(d,b,target['POSITION'])*w
 pos+=np.array(d['nodes'][0]['translation']);q=np.c_[pos[:,0],pos[:,2]*np.sin(r)-pos[:,1]*np.cos(r),pos[:,1]*np.sin(r)+pos[:,2]*np.cos(r)];f=field(q);hit=f<-.02;attachment=(q[:,0]>=497)&(q[:,0]<=501)&(q[:,1]>=19)&(q[:,1]<=24);unexpected=hit&~attachment;rows.append(dict(frame=row['frame'],penetrating_owner_vertices=int(hit.sum()),inside_declared_attachment=int((hit&attachment).sum()),outside_attachment=int(unexpected.sum()),worst_signed_distance=float(f.min()),outside_witnesses=q[unexpected][:20].tolist()))
report=dict(status='ATTACHMENT_VERTEX_PENETRATION_DIAGNOSTIC',method='Saved owner vertices sampled against receiver implicit field. Detects penetration; absence is not triangle-pair intersection proof.',declared_attachment_art_box=[497,19,501,24],rows=rows,limits=['Two role bodies share an inferred woody junction; native attachment depth is not independently observed.','No claim of global contact/clearance proof.'])
(OUT/'attachment-contact-diagnosis.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps([(x['frame'],x['inside_declared_attachment'],x['outside_attachment'])for x in rows]))
