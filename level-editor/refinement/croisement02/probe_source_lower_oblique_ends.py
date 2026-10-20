"""Test separate finite lower pieces using simple planar hidden ends, not alpha carving."""
from pathlib import Path
import json,argparse,sys
import numpy as np
from scipy.spatial import ConvexHull
from scipy.optimize import differential_evolution,NonlinearConstraint
from PIL import Image,ImageDraw
R=Path(__file__).resolve().parents[3];D=R/'level-editor/work/active/croisement02/log-trap-completion-oct13-v1';p=argparse.ArgumentParser();p.add_argument('--candidate',required=True);p.add_argument('--output',required=True);p.add_argument('--shared-pool',required=True);p.add_argument('--slope-bound',type=float,default=1);p.add_argument('--known-weight',type=float,default=8);p.add_argument('--far-yaw',type=float,default=0);p.add_argument('--topology-rays',action='store_true');p.add_argument('--topology-scope',choices=['all','lower-pieces-only'],default='all');a=p.parse_args();f=json.loads((D/a.candidate/'fit.json').read_text());out=D/a.output;out.mkdir(exist_ok=True);assert not(out/'probe.json').exists();sys.path.insert(0,str(R/'level-editor/refinement'));import render_slots
vertices=[np.array(v)for v in f['custom_vertices']];vv=vertices[0];c=np.array(f['centers'][0]);axis=np.array(f['axes'][0]);up=np.array([0,1,0]);cross=np.cross(axis,up);cross/=np.linalg.norm(cross);h=ConvexHull(vv);edges=np.unique(np.sort(np.concatenate([h.simplices[:,[0,1]],h.simplices[:,[1,2]],h.simplices[:,[2,0]]]),axis=1),axis=0);S=np.sin(np.deg2rad(35));C=np.cos(np.deg2rad(35));P=np.array([[1,0,0],[0,-C,S]]);src=Image.open(D/'static-ready-source-oct20-v1/static-ready-crop.png').convert('RGBA');alpha=np.array(src)[:,:,3]>0

def clip(n,offset):
 dist=(vv-c)@n-offset;keep=vv[dist<=1e-9];aa,bb=edges[:,0],edges[:,1];hit=(dist[aa]*dist[bb]<0);aa,bb=aa[hit],bb[hit];t=dist[aa]/(dist[aa]-dist[bb]);return np.r_[keep,vv[aa]+t[:,None]*(vv[bb]-vv[aa])]

def draw_body(draw,body):
 xy=body@P.T-[390,441];h=ConvexHull(xy);draw.polygon([tuple(q)for q in xy[h.vertices]],fill=1)
background=Image.new('1',src.size);dd=ImageDraw.Draw(background)
for body in vertices[1:]:draw_body(dd,body)
base=background.copy();draw_body(ImageDraw.Draw(base),vv);base=np.array(base);baseline={'missing':int((alpha&~base).sum()),'extra':int((base&~alpha).sum())};radius=f['radii'][0]
theta=np.deg2rad(a.far_yaw);far_rotation=np.array([[np.cos(theta),0,-np.sin(theta)],[0,1,0],[np.sin(theta),0,np.cos(theta)]]);far_pivot=c-axis*f['lengths'][0]/2
far_full=(vv-far_pivot)@far_rotation.T+far_pivot
far_center=(c-far_pivot)@far_rotation.T+far_pivot

# Exact pixel-center ray coverage avoids integer polygon rasterization artifacts.
xx,yy=np.meshgrid(np.arange(src.width)+390.5,np.arange(src.height)+441.5)
pixel_origins=np.stack([xx.ravel(),yy.ravel()],axis=1)@P
pixel_view=np.array([0,S,C])
def intervals(body):
 eq=ConvexHull(body).equations;den=eq[:,:3]@pixel_view;rhs=-pixel_origins@eq[:,:3].T-eq[:,3];quot=rhs/np.where(abs(den)>1e-10,den,1)
 return np.max(np.where(den<-1e-10,quot,-np.inf),axis=1),np.min(np.where(den>1e-10,quot,np.inf),axis=1)
background_exact=np.zeros(src.width*src.height,dtype=bool)
for body in vertices[1:]:
 lo,hi=intervals(body);background_exact|=hi>=lo
bodylo,bodyhi=intervals(vv);farlo,farhi=intervals(far_full);bodyvalid=(bodyhi>=bodylo)|(farhi>=farlo)
base=(background_exact|bodyvalid).reshape(alpha.shape)
baseline={'missing':int((alpha&~base).sum()),'extra':int((base&~alpha).sum())}
active=np.flatnonzero(bodyvalid&~background_exact);active_origins=pixel_origins[active]
def plane_coverage(n,offset,far=False):
 if far:n=n@far_rotation.T
 center=far_center if far else c;lo=farlo if far else bodylo;hi=farhi if far else bodyhi
 den=n@pixel_view;rhs=offset+n@center-active_origins@n
 if abs(den)<1e-10:return rhs>=0
 t=rhs/den
 return (np.minimum(hi[active],t)>=lo[active]) if den>0 else (hi[active]>=np.maximum(lo[active],t))

# Source-supported near-K medial stations, with the independent +/-2px interval.
ends=np.array([[570,550],[584,556]]);d=ends[1]-ends[0];nn=np.array([-d[1],d[0]])/np.linalg.norm(d);points=np.array([ends[0]+t*d+off*nn for t in np.linspace(0,1,9)for off in[-2,0,2]]);origins=points@P;view=np.array([0,S,C]);base_eq=h.equations

def near_ray_count(plane):
 eq=np.r_[base_eq,plane[None]];den=eq[:,:3]@view;rhs=-origins@eq[:,:3].T-eq[:,3];quot=rhs/np.where(abs(den)>1e-10,den,1);high=np.min(np.where(den>1e-10,quot,np.inf),axis=1);low=np.max(np.where(den<-1e-10,quot,-np.inf),axis=1);return int(np.any((high>=low).reshape(9,3),axis=1).sum())

notch_samples=[(549,538),(554,540),(556,544),(560,548),(563,545),(566,541),(570,535)]
if a.topology_scope=='lower-pieces-only':notch_samples=notch_samples[:5]
tongue_samples=[(558,541),(558,544),(559,546)]
assert all(not alpha[y-441,x-390]for x,y in notch_samples)
assert all(alpha[y-441,x-390]for x,y in tongue_samples)
def evaluate(x,full=False):
 tf,tn,fu,fc,nu,nc=x;nf=axis-fu*up-fc*cross;nn=-axis+nu*up+nc*cross;far=(clip(nf,tf)-far_pivot)@far_rotation.T+far_pivot;near=clip(nn,-tn)
 if len(far)<4 or len(near)<4:return 1e9
 mask=background_exact.copy();mask[active]=plane_coverage(nf,tf,True)|plane_coverage(nn,-tn);mask=mask.reshape(alpha.shape);missing=int((alpha&~mask).sum());extra=int((mask&~alpha).sum());separation=tn-tf-radius*np.hypot(fu-nu,fc-nc);near_count=near_ray_count(np.r_[nn,-nn@c+tn]);score=a.known_weight*missing+extra+2000*max(0,.1-separation)**2+1000*(9-near_count)+.02*np.square(x[2:]).sum()
 if full:return dict(parameters=x.tolist(),missing=missing,extra=extra,removed_known=int((alpha&base&~mask).sum()),removed_transparent=int((~alpha&base&~mask).sum()),minimum_axial_gap=float(separation),near_k_stations=near_count,topology_violations=sum(bool(mask[y-441,x-390])for x,y in notch_samples)+sum(not bool(mask[y-441,x-390])for x,y in tongue_samples),far_vertices=far.tolist(),near_vertices=near.tolist(),mask=mask,score=float(score))
 return score
render_slots.acquire(directory=a.shared_pool)
try:
 result=differential_evolution(evaluate,[(4,18),(16,31)]+[(-a.slope_bound,a.slope_bound)]*4,maxiter=150,popsize=6,seed=1020,polish=False,tol=.0001,constraints=(NonlinearConstraint(lambda x:evaluate(x,True)['topology_violations'],0,0),)if a.topology_rays else ());report=evaluate(result.x,True);mask=report.pop('mask');report.update(status='PRIVATE_SEPARATE_PIECE_PLANAR_END_HYPOTHESIS',far_yaw_degrees=a.far_yaw,topology_scope=a.topology_scope,topology_samples={'open':notch_samples,'wood':tongue_samples}if a.topology_rays else None,baseline=baseline,limits=['Simple independent oblique end planes are inferred, not observed fracture faces.','No alpha-shaped clipping; original round shafts and K end retained.','Ground, contact, exact saved source coverage and all views require independent validation.']);(out/'probe.json').write_text(json.dumps(report,indent=2)+'\n');im=np.zeros((*mask.shape,3),dtype=np.uint8);im[alpha&mask]=[90,150,90];im[alpha&~mask]=[255,70,70];im[mask&~alpha]=[70,130,255];Image.fromarray(im).resize((768,711),Image.Resampling.NEAREST).save(out/'silhouette.png');print(json.dumps({k:report[k]for k in ['parameters','baseline','missing','extra','removed_known','removed_transparent','minimum_axial_gap','near_k_stations','topology_violations']},indent=2))
finally:render_slots.release()
