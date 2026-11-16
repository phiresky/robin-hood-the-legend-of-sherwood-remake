"""Smooth whole physical trunk sections along source rays, without local folds."""
import sys,json,hashlib
from pathlib import Path
import numpy as np
from scipy.interpolate import CubicSpline
from scipy.ndimage import gaussian_filter1d
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from mpl_toolkits.mplot3d.art3d import Poly3DCollection
from continuous_wood_field import SIN,COS
ROOT=Path(__file__).resolve().parents[3];BASE=ROOT/'level-editor/work/croisement02-refinement/wood-sweep-cpu-review';SOURCE=BASE/'physical-sections32-v3/preview-mesh.npz';DEST=BASE/'physical32-section-relaxation-v4'
def step(x):return np.clip(x,0,1)**2*(3-2*np.clip(x,0,1))
def main():
 assert not DEST.exists();m=np.load(SOURCE);v=m['vertices'];f=m['faces'];tri=v[f];zs=np.arange(15.,116.);depth=[];centers=[]
 for z in zs:
  points=[]
  for a,b in [(0,1),(1,2),(2,0)]:
   lo,hi=tri[:,a],tri[:,b];hit=(lo[:,2]-z)*(hi[:,2]-z)<0;lo,hi=lo[hit],hi[hit];points.extend(lo+(hi-lo)*((z-lo[:,2])/(hi[:,2]-lo[:,2]))[:,None])
  points=np.array(points);low,high=points[:,1].min(),points[:,1].max();depth.append((high-low)/2);centers.append((high+low)/2)
 # Uniform central depth suppresses the two sphere-union lobes while the
 # tapered blend retains the actual root and fork attachment geometry.
 target=np.maximum(gaussian_filter1d(np.array(depth),10),20.5)
 raw_scale=np.clip(target/np.array(depth),.85,1.25);scale=CubicSpline(zs,gaussian_filter1d(raw_scale,2),bc_type='natural')
 z=v[:,2];weight=step((z-15)/20)*step((115-z)/20);k=1+weight*(scale(np.clip(z,zs[0],zs[-1]))-1);cy=float(np.median(centers));dy=(v[:,1]-cy)*(k-1)
 new=v.copy();new[:,1]+=dy;new[:,2]-=dy*SIN/COS
 normals=np.cross(tri[:,1]-tri[:,0],tri[:,2]-tri[:,0]);q=new.astype(np.float32)[f];nn=np.cross(q[:,1]-q[:,0],q[:,2]-q[:,0]);fraction=np.sum(nn*normals,axis=1)/np.sum(normals*normals,axis=1)
 projection=lambda p:np.column_stack((p[:,0],-p[:,1]*SIN-p[:,2]*COS))
 assert np.max(np.abs(projection(new)-projection(v)))<1e-8
 assert np.array_equal(new[z<=15],v[z<=15]) and np.array_equal(new[z>=115],v[z>=115])
 assert fraction.min()>0 and np.linalg.norm(nn,axis=1).min()/2>1e-9
 DEST.mkdir();np.savez_compressed(DEST/'preview-mesh.npz',vertices=new,faces=f)
 report=json.loads((SOURCE.parent/'report.json').read_text())
 report.update({'status':'CPU ANATOMY STUDY ONLY; saved source/contact/composition checks pending','input':str(SOURCE),'input_sha256':hashlib.sha256(SOURCE.read_bytes()).hexdigest(),'tree':32,'vertices':len(v),'faces':len(f),'max_displacement':float(np.linalg.norm(new-v,axis=1).max()),'maximum_source_projection_drift':float(np.abs(projection(new)-projection(v)).max()),'minimum_triangle_normal_fraction':float(fraction.min()),'contact_vertices_fixed':True,'upper_interface_vertices_fixed':True,'minimum_float32_triangle_area':float(np.linalg.norm(nn,axis=1).min()/2),'original_z':zs.tolist(),'original_half_depth':depth,'target_half_depth':target.tolist(),'inference':'Only private physical trunk depth is relaxed; native projection coordinates remain unchanged.'})
 (DEST/'report.json').write_text(json.dumps(report,indent=2)+'\n')
 fig=plt.figure(figsize=(14,8));middle=v.mean(0);r=np.ptp(v,axis=0).max()/2
 for row,verts in enumerate([v,new]):
  triangles=verts[f];norm=np.cross(triangles[:,1]-triangles[:,0],triangles[:,2]-triangles[:,0]);norm/=np.linalg.norm(norm,axis=1)[:,None];light=np.array([-.4,-.6,.7]);light/=np.linalg.norm(light);shade=.35+.6*np.maximum(0,norm@light)
  for i,az in enumerate([-90,0,90,180]):
   ax=fig.add_subplot(2,4,row*4+i+1,projection='3d');ax.add_collection3d(Poly3DCollection(triangles,facecolors=np.column_stack([shade,shade,shade,np.ones(len(shade))]),edgecolors='none'));ax.set(xlim=(middle[0]-r,middle[0]+r),ylim=(middle[1]-r,middle[1]+r),zlim=(middle[2]-r,middle[2]+r));ax.set_box_aspect((1,1,1));ax.view_init(20,az);ax.set_proj_type('ortho');ax.set_axis_off();ax.set_title(('Before' if row==0 else 'Section relaxation')+f' / {az}')
 fig.tight_layout();fig.savefig(DEST/'before-after.png',dpi=120);plt.close(fig);print(json.dumps({k:v for k,v in report.items() if not isinstance(v,list)}))
if __name__=='__main__':main()
