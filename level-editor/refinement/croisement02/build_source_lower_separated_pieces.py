"""Build an explicitly inferred two-piece lower log from a planar-end probe."""
from pathlib import Path
import argparse,json
import numpy as np
R=Path(__file__).resolve().parents[3]
D=R/'level-editor/work/active/croisement02/log-trap-completion-oct13-v1'
p=argparse.ArgumentParser();p.add_argument('--baseline',required=True);p.add_argument('--probe',required=True);p.add_argument('--output',required=True);a=p.parse_args()
f=json.loads((D/a.baseline/'fit.json').read_text());q=json.loads((D/a.probe/'probe.json').read_text());out=D/a.output;out.mkdir(exist_ok=True);assert not(out/'fit.json').exists()
assert f['body_count']==15
f['custom_vertices'][0]=q['near_vertices'];f['custom_vertices'].append(q['far_vertices']);f['body_count']=16
for key in ['centers','axes','lengths','radii']:f[key].append(f[key][0])
theta=np.deg2rad(q.get('far_yaw_degrees',0));rot=np.array([[np.cos(theta),0,-np.sin(theta)],[0,1,0],[np.sin(theta),0,np.cos(theta)]]);axis=np.array(f['axes'][15]);pivot=np.array(f['centers'][15])-axis*f['lengths'][15]/2
f['centers'][15]=((np.array(f['centers'][15])-pivot)@rot.T+pivot).tolist();f['axes'][15]=(axis@rot.T).tolist()
for i in [0,15]:
 v=np.array(f['custom_vertices'][i]);axis=np.array(f['axes'][i]);old=np.array(f['centers'][i]);t=(v-old)@axis;f['centers'][i]=(old+axis*(t.min()+t.max())/2).tolist();f['lengths'][i]=float(t.max()-t.min())
f['courses'][0].append(15)
for pair in f['support_pairs']:
 if pair['pair']==[0,5]:pair['pair']=[15,5]
f['separate_lower_pieces']={'source':'independent lower-notch topology review','near_piece':0,'far_piece':15,'planes':q['parameters'],'far_yaw_degrees':q.get('far_yaw_degrees',0),'limits':['Two staggered finite pieces inferred from separate source outlines; precise oblique hidden end shape and total piece count not observed.','Original cap K and all source-facing wood retained; neither alpha carving nor motion identity.']}
(out/'fit.json').write_text(json.dumps(f,indent=2)+'\n')
