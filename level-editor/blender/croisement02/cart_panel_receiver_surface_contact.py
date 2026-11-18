"""Confirm suspected panel/canopy crossings against actual surface triangle edges."""
import json
import numpy as np
from scipy.spatial import cKDTree
from scipy.spatial.transform import Rotation
from cart_motion_glb_survey import OUT, load


def crossings(a, af, b, bf, with_edge_evidence=False):
    edges=np.unique(np.sort(np.concatenate([af[:,[0,1]],af[:,[1,2]],af[:,[2,0]]]),axis=1),axis=0)
    tri=b[bf];centers=tri.mean(1);radii=np.linalg.norm(tri-centers[:,None,:],axis=2).max(1)
    # Radius buckets prevent one long, unchanged triangle from inflating
    # every query around densely subdivided geometry.
    buckets=np.maximum(-3,np.ceil(np.log2(np.maximum(radii,1e-12))).astype(int))
    groups=[]
    for bucket in np.unique(buckets):
        indices=np.flatnonzero(buckets==bucket)
        groups.append((indices,cKDTree(centers[indices]),float(radii[indices].max())))
    hits=[];total=0;edge_evidence=[]
    for i,j in edges:
        start=a[i];direction=a[j]-start;length=np.linalg.norm(direction)
        if length<1e-8:continue
        midpoint=(a[i]+a[j])/2
        chunks=[]
        for indices,tree,maximum_radius in groups:
            local=tree.query_ball_point(midpoint,length/2+maximum_radius)
            if local:chunks.append(indices[local])
        if not chunks:continue
        candidates=np.concatenate(chunks)
        # Keep the conservative sphere bound local to each triangle. This
        # matters after subdivision: one unchanged long face must not make
        # every tiny nearby face an expensive intersection candidate.
        near=np.linalg.norm(centers[candidates]-midpoint,axis=1)<=length/2+radii[candidates]+1e-9
        candidates=candidates[near]
        if not len(candidates):continue
        t=tri[candidates];e1=t[:,1]-t[:,0];e2=t[:,2]-t[:,0]
        h=np.cross(np.broadcast_to(direction,e2.shape),e2);det=np.einsum('ij,ij->i',e1,h)
        valid=np.abs(det)>1e-9
        inv=np.divide(1,det,out=np.zeros_like(det),where=valid);s=start-t[:,0]
        u=inv*np.einsum('ij,ij->i',s,h);q=np.cross(s,e1);v=inv*(q@direction)
        fraction=inv*np.einsum('ij,ij->i',e2,q)
        hit=valid&(u>1e-6)&(v>1e-6)&(u+v<1-1e-6)&(fraction>1e-5)&(fraction<1-1e-5)
        total+=int(hit.sum())
        if with_edge_evidence and hit.any():
            edge_evidence.append(dict(edge=[int(i),int(j)],fractions=sorted(float(value)for value in fraction[hit])))
        if len(hits)<30:
            hits.extend((start+fraction[hit,None]*direction).tolist())
    result=dict(strict_edge_triangle_crossings=total,example_points=hits[:30])
    if with_edge_evidence:result['intersecting_edges']=edge_evidence
    return result


def main():
    root=OUT/'south-cart';panel=json.loads((root/'window-panel-motion-early-v2/manifest.json').read_text());receiver=json.loads((root/'receiver-subframe-support-v3/manifest.json').read_text());scope=json.loads((OUT/'inputs/cart-scoped-inputs.json').read_text())['rows'][0];objects={n:(v,f)for n,v,f in load(scope['family']['physical']['applied'][0])};rows=[]
    for frame in [75,78,99]:
        transformed={}
        for manifest in [panel,receiver]:
            key=next(k for k in manifest['keys']if k['native_frame']==frame)
            for name in manifest['parts']:
                v,f=objects[name];transformed[name]=(Rotation.from_quat(key['rotation']).apply(v-manifest['pivot'])+key['translation'],f)
        for name in ['Broken cabin panel','Physical window frame']:
            a,af=transformed[name];b,bf=transformed['Tipped barrel canopy shell']
            row=dict(native_frame=frame,panel=name,receiver='Tipped barrel canopy shell',panel_edges=crossings(a,af,b,bf),shell_edges=crossings(b,bf,a,af));rows.append(row);print(frame,name,row['panel_edges']['strict_edge_triangle_crossings'],row['shell_edges']['strict_edge_triangle_crossings'],flush=True)
    dest=root/'panel-receiver-surface-contact-v1';dest.mkdir(exist_ok=False);(dest/'report.json').write_text(json.dumps(dict(status='Actual strict triangle crossings; not a comprehensive continuous collision audit',panel_sha256=panel['model_sha256'],receiver_sha256=receiver['model_sha256'],rows=rows,limits=['Coplanar and exactly edge-aligned contacts excluded.','Only selected native frames and two panel/canopy pairs tested.']),indent=2)+'\n')

if __name__=='__main__':main()
