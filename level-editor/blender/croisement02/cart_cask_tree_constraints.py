"""Compare inferred source pivot against frozen wood and terminal cask surfaces."""
import json
import numpy as np
from cart_cask_tree_rays import BASE,OUT,primitives,hits,SIN,COS
from cart_motion_glb_survey import load

def main():
    evidence=OUT/'south-cart/cask-tree-ray-audit-v1';context=json.loads((BASE/'context.json').read_text());parts=[p for a in context['assets']for p in primitives(a)];r=json.loads((evidence/'all-owner-line-intersection.json').read_text());point=np.array(r['anchor_screen']);rows=[]
    for asset in context['assets']:
        best=None
        for p in parts:
            if p['asset']!=asset['source']['id']or'wood'not in p['node'].lower():continue
            for edge in [(0,1),(1,2),(2,0)]:
                a=p['tri'][:,edge[0]];d=p['tri'][:,edge[1]]-a;t=np.clip(np.sum((point-a)*d,axis=1)/np.maximum(np.sum(d*d,axis=1),1e-20),0,1);q=a+t[:,None]*d;dist=np.linalg.norm(q-point,axis=1);i=dist.argmin()
                if best is None or dist[i]<best['screen_distance']:
                    world=p['world'][i,edge[0]]+t[i]*(p['world'][i,edge[1]]-p['world'][i,edge[0]]);best=dict(asset=p['asset'],node=p['node'],screen_distance=float(dist[i]),closest_screen=q[i].tolist(),world=world.tolist())
        if best:rows.append(best)
    fits=[]
    for owner in ['target31','target32','target33']:
        samples=[s for s in r['samples']if s['owner_id']==owner];A=np.array([[1,-s['line_x_equals_a_y_plus_b'][0]]for s in samples]);B=np.array([s['line_x_equals_a_y_plus_b'][1]for s in samples]);anchor=np.linalg.lstsq(A,B,rcond=None)[0];fits.append(dict(owner=owner,anchor_screen=anchor.tolist(),maximum_residual=float(abs(A@anchor-B).max())))
    result=dict(status='Source extrapolated pivot does not directly intersect staged wood; nearest projected points are not attachment proposals',anchor_screen=point.tolist(),nearest_wood=rows,per_owner_fit=fits,anchor_ray_hits=hits(parts,point));(evidence/'anchor-wood-gap.json').write_text(json.dumps(result,indent=2)+'\n')
    scope=json.loads((OUT/'inputs/cart-scoped-inputs.json').read_text())['rows'][0];binding=next(b for b in scope['family']['physical']['applied']if b['model_sha256'].startswith('c6e415'));parts=[]
    for name,v,f in load(binding):
        screen=np.c_[v[:,0],v[:,2]*SIN-v[:,1]*COS];parts.append(dict(asset='cask',node=name,tri=screen[f],world=v[f],material={'doubleSided':True},image=None))
    row=json.loads((evidence/'extended-line-intersection.json').read_text())['samples'][-1];x,y=row['screen_contact'];a,b=row['line_x_equals_a_y_plus_b'];supported=[]
    for dy in np.arange(0,4,.25):
        screen=[float(a*(y+dy)+b),float(y+dy)];found=hits(parts,screen)
        if found:supported.append(dict(screen=screen,line_extension=float(dy),hit=found[0]));break
    assert supported,'Source contact line does not reach the frozen cask geometry'
    (evidence/'terminal-cask-contact.json').write_text(json.dumps(dict(source_screen_contact=row['screen_contact'],supported_contact=supported,qualification='First triangle intersection along the extrapolated source line; finite model/source boundary difference explicitly recorded'),indent=2)+'\n')
    print(dict(nearest_wood=[(r['asset'],r['screen_distance'])for r in rows],cask_line_extension=supported[0]['line_extension']))
if __name__=='__main__':main()
