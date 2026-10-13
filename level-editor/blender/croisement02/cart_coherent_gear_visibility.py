"""Measure source-camera visibility changes in the private running-gear proposal."""
import hashlib,json
import numpy as np
from PIL import Image,ImageDraw
from cart_motion_glb_survey import load,OUT,LIB,SIN,COS

def main():
    folder=OUT/'south-cart/coherent-running-gear-v1';proposal=json.loads((folder/'proposal.json').read_text());scope=json.loads((OUT/'inputs/cart-scoped-inputs.json').read_text())['rows'][0];initial=load(scope['family']['physical']['initial'][0]);wreck=load(scope['family']['physical']['applied'][0]);rotation=np.array(proposal['rotation']);translation=np.array(proposal['translation']);moves={p['node']:p['translation']for p in proposal['bearing_moves']};new=[]
    for n,v,f in initial:
        if n.startswith(('Wheel rim ','Hub and spokes ','Axle ')):continue
        new.append((n,v+np.array(moves.get(n,[0,0,0])),f))
    new.extend((n,v@rotation.T+translation,f)for n,v,f in wreck if n in proposal['import_nodes'])
    lo=np.array([1020,750]);shape=(220,350)
    def raster(objects):
        depth=np.full(shape,-np.inf);owners=np.full(shape,-1,dtype=int)
        for index,(name,v,faces)in enumerate(objects):
            p=np.c_[v[:,0],v[:,2]*SIN-v[:,1]*COS]-lo;d=v[:,2]*COS+v[:,1]*SIN
            for face in faces:
                t=p[face];lower=np.maximum(np.ceil(t.min(0)).astype(int),[0,0]);upper=np.minimum(np.floor(t.max(0)).astype(int),[shape[1]-1,shape[0]-1])
                if (lower>upper).any():continue
                a=t[0];b=t[1]-a;c=t[2]-a;det=b[0]*c[1]-b[1]*c[0]
                if abs(det)<1e-10:continue
                yy,xx=np.mgrid[lower[1]:upper[1]+1,lower[0]:upper[0]+1];q=np.stack([xx-a[0],yy-a[1]],axis=-1);u=(q[:,:,0]*c[1]-q[:,:,1]*c[0])/det;w=(b[0]*q[:,:,1]-b[1]*q[:,:,0])/det;z=(1-u-w)*d[face[0]]+u*d[face[1]]+w*d[face[2]];keep=(u>=-1e-6)&(w>=-1e-6)&(u+w<=1+1e-6)&(z>depth[yy,xx]);depth[yy[keep],xx[keep]]=z[keep];owners[yy[keep],xx[keep]]=index
        return owners
    before=raster(initial);after=raster(new);gear=np.isin(after,[i for i,(n,_,_)in enumerate(new)if n in proposal['import_nodes']]);oldbody=np.isin(before,[i for i,(n,_,_)in enumerate(initial)if not n.startswith(('Wheel rim ','Hub and spokes ','Axle '))]);occluded=gear&oldbody;newcoverage=gear&(before<0)
    contract=json.loads((LIB/scope['contract']['path']).read_text());owner=next(e for e in contract['native']['elements']if e['id']=='target31');frame=owner['frames'][0];srcpath=LIB/frame['path'];assert hashlib.sha256(srcpath.read_bytes()).hexdigest()==frame['sha256'];source=Image.open(srcpath).convert('RGBA');canvas=Image.new('RGBA',(shape[1],shape[0]));offset=np.array(owner['display_position'])+frame['offset']-lo;canvas.alpha_composite(source,tuple(offset));alpha=np.asarray(canvas)[:,:,3]>0
    changed=Image.new('RGBA',canvas.size);pixels=np.zeros((shape[0],shape[1],4),dtype=np.uint8);pixels[gear]=[70,170,255,160];pixels[occluded]=[255,70,50,255];pixels[newcoverage]=[245,190,50,200];changed=Image.fromarray(pixels);base=Image.new('RGBA',canvas.size,(15,25,43,255));base.alpha_composite(canvas);base.alpha_composite(changed);base.resize((shape[1]*3,shape[0]*3),Image.Resampling.NEAREST).save(folder/'source-visibility-diagnostic.png')
    report=dict(status='PRIVATE source-camera visibility diagnostic; initial geometry change requires review',source_sha256=frame['sha256'],visible_new_gear_pixels=int(gear.sum()),previously_uncovered_pixels=int(newcoverage.sum()),previous_cabin_geometry_occluded_pixels=int(occluded.sum()),previous_cabin_and_source_alpha_occluded_pixels=int((occluded&alpha).sum()),occluded_cabin_nodes={n:int((occluded&alpha&(before==i)).sum())for i,(n,_,_)in enumerate(initial)if (occluded&alpha&(before==i)).any()},source_opaque_pixels_under_gear=int((gear&alpha).sum()),legend={'blue':'Visible proposed running gear','yellow':'New geometry outside frozen initial silhouette','red':'Proposed gear now in front of frozen initial cabin geometry'},limits=['Source alpha includes ground and actors; overlap does not prove wheel or cabin artwork ownership.','Triangle depth raster ignores filtered opacity; all reviewed cart surfaces are treated opaque.','No source artwork or material was modified.'])
    (folder/'source-visibility.json').write_text(json.dumps(report,indent=2)+'\n');print(report)
if __name__=='__main__':main()
