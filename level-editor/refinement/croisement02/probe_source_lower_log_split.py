"""Private topology probe for source-transparent lower notch; no identity claim."""
from pathlib import Path
import json,argparse
import numpy as np
from scipy.spatial import ConvexHull,HalfspaceIntersection
from scipy.optimize import linprog
from PIL import Image,ImageDraw
R=Path(__file__).resolve().parents[3];D=R/'level-editor/work/active/croisement02/log-trap-completion-oct13-v1';p=argparse.ArgumentParser();p.add_argument('--candidate',required=True);p.add_argument('--output',required=True);a=p.parse_args();f=json.loads((D/a.candidate/'fit.json').read_text());out=D/a.output;out.mkdir(exist_ok=True);assert not(out/'probe.json').exists();vertices=[np.array(v)for v in f['custom_vertices']];c=np.array(f['centers'][0]);axis=np.array(f['axes'][0]);h=ConvexHull(vertices[0]).equations;S=np.sin(np.deg2rad(35));C=np.cos(np.deg2rad(35));P=np.array([[1,0,0],[0,-C,S]]);src=Image.open(D/'static-ready-source-oct20-v1/static-ready-crop.png').convert('RGBA');alpha=np.array(src)[:,:,3]>0

def clip(t,far):
 plane=np.r_[axis,-axis@c-t]if far else np.r_[-axis,axis@c+t];hs=np.r_[h,plane[None]];q=linprog([0,0,0,-1],A_ub=np.c_[hs[:,:3],np.ones(len(hs))],b_ub=-hs[:,3],bounds=[(None,None)]*3+[(0,None)],method='highs');return HalfspaceIntersection(hs,q.x[:3]).intersections

def mask(vs):
 im=Image.new('1',src.size);draw=ImageDraw.Draw(im)
 for vv in vs:
  xy=vv@P.T-[390,441];hh=ConvexHull(xy);draw.polygon([tuple(q)for q in xy[hh.vertices]],fill=1)
 return np.array(im)
base=mask(vertices);base_missing=int((alpha&~base).sum());base_extra=int((base&~alpha).sum());rows=[]
for t_far in range(2,16):
 far=clip(t_far,True)
 for t_near in range(17,32):
  near=clip(t_near,False);m=mask([near]+vertices[1:]+[far]);missing=int((alpha&~m).sum());extra=int((m&~alpha).sum());rows.append(dict(far_cut=t_far,near_cut=t_near,missing=missing,extra=extra,removed_known=int((alpha&base&~m).sum()),removed_transparent=int((~alpha&base&~m).sum()),score=8*missing+extra))
best=min(rows,key=lambda q:q['score']);far,near=clip(best['far_cut'],True),clip(best['near_cut'],False);m=mask([near]+vertices[1:]+[far]);im=np.zeros((*m.shape,3),dtype=np.uint8);im[alpha&m]=[90,150,90];im[alpha&~m]=[255,70,70];im[m&~alpha]=[70,130,255];Image.fromarray(im).resize((768,711),Image.Resampling.NEAREST).save(out/'split-silhouette.png');(out/'probe.json').write_text(json.dumps({'status':'PRIVATE_TWO_LOWER_PIECES_TOPOLOGY_PROBE_NOT_APPROVED','baseline':{'missing':base_missing,'extra':base_extra},'best':best,'candidates':rows,'limits':['Two lower pieces are a source-supported alternative hypothesis, not proof of original runtime log identity.','Only silhouette explored; no adoption, saved model, physical or source-first-hit certification.','Original body0 ground and upper-support far region retained; must independently verify.']},indent=2)+'\n');print(json.dumps({'baseline':{'missing':base_missing,'extra':base_extra},'best':best},indent=2))
