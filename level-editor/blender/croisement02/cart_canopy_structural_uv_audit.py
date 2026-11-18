"""Check retained cut-canopy triangles interpolate the original atlas coordinates."""
import argparse,json,hashlib
import numpy as np
from scipy.spatial import cKDTree
from cart_motion_glb_survey import OUT,LIB
from cart_canopy_recess_uv_audit import read_glb

def main():
 p=argparse.ArgumentParser();p.add_argument('--folder',required=True);args=p.parse_args();dest=OUT/'south-cart'/args.folder;m=json.loads((dest/'manifest.json').read_text());scope=json.loads((OUT/'inputs/cart-scoped-inputs.json').read_text())['rows'][0];old,od,ob,op,oread=read_glb(LIB/scope['family']['physical']['applied'][0]['model']);new,nd,nb,np_,nread=read_glb(dest/'candidate.glb');assert hashlib.sha256(new).hexdigest()==m['model_sha256'];assert nb[:len(ob)]==ob
 ov=oread(op['attributes']['POSITION']).astype(float);of=oread(op['indices']).reshape(-1,3);nv=nread(np_['attributes']['POSITION']).astype(float);nf=nread(np_['indices']).reshape(-1,3);ot=ov[of];nt=nv[nf];tree=cKDTree(ot.mean(1));errors=[];failures=[]
 olduv=[oread(op['attributes'][n])[of]for n in ['TEXCOORD_0','TEXCOORD_1']];newuv=[nread(np_['attributes'][n])[nf]for n in ['TEXCOORD_0','TEXCOORD_1']]
 lower=ot.min(1);upper=ot.max(1)
 for i,t in enumerate(nt):
  _,near=tree.query(t.mean(0),k=32);inside=np.flatnonzero(((lower<=t.min(0)+.0003)&(upper>=t.max(0)-.0003)).all(1));ids=np.unique(np.r_[near,inside]);a=ot[ids,0];e1=ot[ids,1]-a;e2=ot[ids,2]-a;q=t[None,:,:]-a[:,None,:];d11=(e1*e1).sum(1);d12=(e1*e2).sum(1);d22=(e2*e2).sum(1);q1=np.einsum('nki,ni->nk',q,e1);q2=np.einsum('nki,ni->nk',q,e2);den=d11*d22-d12*d12;u=(q1*d22[:,None]-q2*d12[:,None])/den[:,None];v=(q2*d11[:,None]-q1*d12[:,None])/den[:,None];w=np.stack([1-u-v,u,v],axis=2);position=np.abs(np.einsum('nki,nij->nkj',w,ot[ids])-t).max((1,2));uv_error=np.maximum.reduce([np.abs(np.einsum('nki,nij->nkj',w,x[ids])-y[i]).max((1,2))for x,y in zip(olduv,newuv)]);valid=(position<.0003)&(w.min((1,2))>-.003)&(uv_error<.00001)
  if not valid.any():failures.append(dict(face=i,best_position=float(position.min()),best_uv=float(uv_error.min())))
  else:errors.append(float(uv_error[valid].min()))
 report=dict(model_sha256=m['model_sha256'],retained_triangles=len(nt),original_binary_preserved=True,maximum_uv_error=max(errors,default=None),unmatched_count=len(failures),examples=failures[:20],limits=['Only original-material surfaces checked; new cut faces require subsequent appearance approval.','Position tolerance accounts for saved world-coordinate float32 precision; atlas tolerance 0.00001.']);(dest/'uv-correspondence-audit.json').write_text(json.dumps(report,indent=2)+'\n');print(report)
if __name__=='__main__':main()
