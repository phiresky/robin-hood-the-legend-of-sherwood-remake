"""Resolve actual panel-back contacts rather than using support-tube midpoints."""
import numpy as np
from cart_panel_surface_points import BASIS

def surface_distance(point,vertices,faces):
    triangles=vertices[faces];a=triangles[:,0];b=triangles[:,1]-a;c=triangles[:,2]-a;q=point-a
    bb=np.sum(b*b,axis=1);cc=np.sum(c*c,axis=1);bc=np.sum(b*c,axis=1);qb=np.sum(q*b,axis=1);qc=np.sum(q*c,axis=1);den=bb*cc-bc*bc
    u=np.divide(qb*cc-qc*bc,den,out=np.zeros(len(den)),where=abs(den)>1e-15);w=np.divide(qc*bb-qb*bc,den,out=np.zeros(len(den)),where=abs(den)>1e-15)
    inside=(u>=0)&(w>=0)&(u+w<=1)&(abs(den)>1e-15)
    best=np.linalg.norm(q[inside]-u[inside,None]*b[inside]-w[inside,None]*c[inside],axis=1).min(initial=np.inf)
    for i,j in [(0,1),(1,2),(2,0)]:
        a=triangles[:,i];d=triangles[:,j]-a;length=np.sum(d*d,axis=1)
        factor=np.clip(np.divide(np.sum((point-a)*d,axis=1),length,out=np.zeros(len(length)),where=length>1e-15),0,1)
        best=min(best,np.linalg.norm(point-a-factor[:,None]*d,axis=1).min())
    return float(best)

def contacts(objects):
    vertices,faces=next((v,f)for n,v,f in objects if n=='Broken cabin panel');projected=vertices@BASIS.T
    xy=np.array([[1025,872],[1048,857],[1081,863]]);depths=[]
    for p in xy:
        ids=np.where(np.linalg.norm(projected[:,:2]-p,axis=1)<.002)[0]
        assert len(ids),p
        depths.append(projected[ids,2].min())
    plane=np.linalg.solve(np.c_[xy,np.ones(3)],depths);rows=[]
    for index,p in enumerate(np.array([[72,28],[96,14],[129,19],[138,72]])+[953,844]):
        point=np.r_[p,np.r_[p,1]@plane]@BASIS
        jv,jf=next((v,f)for n,v,f in objects if n==f'Broken panel support joint {index}')
        rows.append(dict(index=index,world=point.tolist(),panel_surface_distance=surface_distance(point,vertices,faces),joint_surface_distance=surface_distance(point,jv,jf)))
    return rows

def main():
    import json
    from cart_motion_glb_survey import OUT,load
    root=OUT/'south-cart';manifest=json.loads((root/'canopy-structural-cut-v4/manifest.json').read_text())
    objects=load(dict(model=str((root/'canopy-structural-cut-v4/candidate.glb').resolve()),model_sha256=manifest['model_sha256'],position=manifest['position']))
    rows=contacts(objects);vertices,faces=next((v,f)for n,v,f in objects if n=='Broken cabin panel');projected=vertices@BASIS.T;back=[]
    for xy in [[1025,872],[1048,857],[1081,863]]:
        ids=np.where(np.linalg.norm(projected[:,:2]-xy,axis=1)<.002)[0];back.append(vertices[ids[np.argmin(projected[ids,2])]])
    normal=np.cross(back[1]-back[0],back[2]-back[0]);normal/=np.linalg.norm(normal)
    direction=np.cross(normal,BASIS[2]);direction/=np.linalg.norm(direction);patches=[]
    for i,values in [(0,[-1.2,-.6,0]),(1,[-1.2,-.6,0,.6,1.2])]:
        jv,jf=next((v,f)for n,v,f in objects if n==f'Broken panel support joint {i}')
        for scalar in values:
            point=np.array(rows[i]['world'])+scalar*direction
            patches.append(dict(index=i,scalar=scalar,world=point.tolist(),panel_surface_distance=surface_distance(point,vertices,faces),joint_surface_distance=surface_distance(point,jv,jf)))
    assert all(max(p['panel_surface_distance'],p['joint_surface_distance'])<.001 for p in patches)
    report=dict(model_sha256=manifest['model_sha256'],contact_endpoints=rows,patch_direction_world=direction.tolist(),qualified_patch_scalar_bounds=[[-1.2,0],[-1.2,1.2]],sampled_patch_contacts=patches,limits=['Support0/1 contact endpoints and sampled finite patches are geometrically verified on unchanged meshes.','A physical hinge or release mechanism is not established by this contact test.','Other joints may contact different boards; an endpoint outside this panel is not a whole-scene disconnection proof.'])
    (root/'panel-contact-patch-diagnostic-v1.json').write_text(json.dumps(report,indent=2)+'\n')

if __name__=='__main__':main()
