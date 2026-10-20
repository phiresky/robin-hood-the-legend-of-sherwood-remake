"""Private solid tapered wood hypotheses for independently separated source intervals."""
from pathlib import Path
import argparse,json
import numpy as np
from scipy.spatial import ConvexHull
R=Path(__file__).resolve().parents[3];D=R/'level-editor/work/active/croisement02/log-trap-completion-oct13-v1';p=argparse.ArgumentParser();p.add_argument('--candidate',required=True);p.add_argument('--output',required=True);a=p.parse_args();out=D/a.output;out.mkdir(exist_ok=True);assert not(out/'fit.json').exists();f=json.loads((D/a.candidate/'fit.json').read_text());v=[np.array(q)for q in f['custom_vertices']];S=np.sin(np.deg2rad(35));C=np.cos(np.deg2rad(35));ground=f['ground_height'];changes=[]
def cut_x(body,x):
 h=ConvexHull(body);edges=np.unique(np.sort(np.concatenate([h.simplices[:,[0,1]],h.simplices[:,[1,2]],h.simplices[:,[2,0]]]),axis=1),axis=0);d=body[:,0]-x;aa,bb=edges[:,0],edges[:,1];hit=d[aa]*d[bb]<0;aa,bb=aa[hit],bb[hit];t=d[aa]/(d[aa]-d[bb]);return np.r_[body[d<=1e-9],body[aa]+t[:,None]*(body[bb]-body[aa])]
def tip(x,y,axis,r=.8):
 center=np.array([x,ground+r,(y+C*(ground+r))/S]);cross=np.cross(axis,[0,1,0]);cross/=np.linalg.norm(cross);up=np.cross(cross,axis);theta=np.arange(24)*2*np.pi/24;return center+r*(np.cos(theta)[:,None]*cross+np.sin(theta)[:,None]*up)
def cap(body,i):
 axis=np.array(f['axes'][i]);t=body@axis;return body[t>=t.max()-1e-5]
# Source J near fragment is separated from the far support/central tongue hypothesis.
old_j=v[1].copy();jaxis=np.array(f['axes'][1]);v[1]=np.r_[cut_x(old_j,541),tip(562,531,jaxis,6)];near_j=np.r_[cap(old_j,1),tip(572,542,jaxis,6)];v.append(near_j)
for key in ['centers','axes','lengths','radii']:f[key].append(f[key][1])
f['body_count']=18;f['courses'][0].extend([16,17])
# The independent central source interval receives a substantial grounded wood
# piece, not a connecting bridge across either alpha opening.
ca=np.array([561,ground+3,(537+C*(ground+3))/S]);cb=np.array([559,ground+2,(545+C*(ground+2))/S]);central_axis=cb-ca;central_axis/=np.linalg.norm(central_axis);cross=np.cross(central_axis,[0,1,0]);cross/=np.linalg.norm(cross);up=np.cross(cross,central_axis);theta=np.arange(48)*2*np.pi/48;ring=np.cos(theta)[:,None]*cross+np.sin(theta)[:,None]*up;central=np.r_[ca+3*ring,cb+2*ring];central[:,1]-=central[:,1].min()-ground;v.append(central)
f['centers'].append(((ca+cb)/2).tolist());f['axes'].append(central_axis.tolist());f['lengths'].append(float(np.linalg.norm(cb-ca)));f['radii'].append(3)

# Separate lower-left and K terminations are tapered solids, not mask outlines.
v[15]=np.r_[cut_x(v[15],536),tip(559,553,np.array(f['axes'][15]),1.5)]
v[0]=np.r_[cap(v[0],0),tip(570,550,np.array(f['axes'][0]),8)]
# Supporting upper log retains its far contacts and broad near upper contact region;
# its unseen lower near-end section tapers within the original solid volume.
i=5;axis=np.array(f['axes'][i]);center=np.array(f['centers'][i]);up=np.array([0,1,0])-axis*axis[1];up/=np.linalg.norm(up);t=(v[i]-center)@axis;far=v[i][t<-30];near=v[i][t>=t.max()-1e-5];nearcenter=center+axis*t.max();top=nearcenter+up*f['radii'][i];retain=near[(near-nearcenter)@up>=5];v[i]=np.r_[far,top+.55*(near-top),retain]
for i in [0,1,5,15,16,17]:v[i]=v[i][ConvexHull(v[i]).vertices]
f['custom_vertices']=[q.tolist()for q in v];f.pop('pair_checks',None);f['joint_source_taper_hypothesis']={'changed_bodies':[0,1,5,15,16,17],'J_near_piece':16,'central_tongue_piece':17,'left_piece':15,'K_near_piece':0,'source_intervals':'Separate left strip, central opaque tongue, near J/K and open Y branches.','limits':['Count and hidden tapered terminal surfaces are inferred, not a broken-log narrative.','Solid convex tapered wood, no alpha-shaped clipping or visibility mask.','All source pixels, bank, pair contacts and eight saved views remain required; not approved.']};f['status']='PRIVATE_SEPARATE_GROUNDED_SOURCE_INTERVALS_HYPOTHESIS';(out/'fit.json').write_text(json.dumps(f,indent=2)+'\n')
