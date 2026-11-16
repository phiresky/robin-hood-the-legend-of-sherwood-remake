"""Evaluate coarse observed stone planes continuously, without inherited raster-column floor spikes."""
from pathlib import Path
P=Path(__file__).resolve().parent
s=(P/'independent_rear.py').read_text()
needle="s=s.replace('for group in groups:','for group_number,group in enumerate(groups):')"
addition='''s=s.replace("  # Rear plane follows coarse footprint envelope; independent of raster columns.", "  # Rear plane follows coarse footprint envelope; independent of raster columns.")
s=s.replace("  q=np.array(coarse[name][group_number]['rear_loop']);", "  q=np.array(coarse[name][group_number]['rear_loop']);")
'''
# Insert the continuous front evaluation into the generated mesh script after its front interpolation.
s=s.replace("s=s.replace(\"'UNREVIEWED_VECTOR_BOUNDARY_DIAGNOSTIC'\"",'''s=s.replace("  # Rear plane follows coarse footprint envelope; independent of raster columns.", "  # Rear plane follows coarse footprint envelope; independent of raster columns.")
s=s.replace("  q=np.array(coarse[name][group_number]['rear_loop']);", """  if name=='building-068':
   desc=json.loads((D/'canonical-context/3d-assets/croisement03/croisement03-group-068/asset.json').read_text());part=next(t for t in desc['parts'] if t['node']==name);poly=np.array([[t['x']+239,t['y']+860.3646545265691] for t in part['obstacle_local_game']['points']]);frontbase=[]
   for xx,yy in p:
    xx=np.clip(xx,poly[:,0].min()+1e-4,poly[:,0].max()-1e-4);cross=[]
    for aa,ab in zip(poly,np.roll(poly,-1,axis=0)):
     if abs(aa[0]-ab[0])<1e-8:continue
     t=(xx-aa[0])/(ab[0]-aa[0])
     if 0<=t<=1:cross.append(aa[1]+t*(ab[1]-aa[1]))
    frontbase.append(max(cross))
   x,y=p[:,0],p[:,1];seam=np.array([[147,768],[170,778],[195,803],[218,802],[241,789],[270,783],[300,775],[322,768],[348,776]],float);distance=y-np.interp(x,seam[:,0],seam[:,1]);weight=np.clip((distance+3)/6,0,1);weight=weight*weight*(3-2*weight);cap=(1-weight)*(76-.14*(y-720)+.025*(x-230))+weight*(45-.07*(y-810)+.025*(x-280))-6*np.exp(-(distance/2.8)**2);newh=np.maximum(0,np.minimum(cap,(np.array(frontbase)-y)/1.35));guard=(x>=218)&(x<=226)&(y>=887)&(y<=894);newh[guard]=h[guard];h=newh
   distance_to_rim=np.full(len(p),np.inf)
   for aa,ab in zip(group[0],np.roll(group[0],-1,axis=0)):
    vv=ab-aa;u=np.clip((p-aa)@vv/(vv@vv),0,1);distance_to_rim=np.minimum(distance_to_rim,np.linalg.norm(p-aa-u[:,None]*vv,axis=1))
   rear_at_front=[]
   for xx,yy in p:
    xx=np.clip(xx,poly[:,0].min()+1e-4,poly[:,0].max()-1e-4);cross=[]
    for aa,ab in zip(poly,np.roll(poly,-1,axis=0)):
     if abs(aa[0]-ab[0])<1e-8:continue
     u=(xx-aa[0])/(ab[0]-aa[0])
     if 0<=u<=1:cross.append(aa[1]+u*(ab[1]-aa[1]))
    rear_at_front.append(max(0,(min(cross)+20-yy)/1.3))
   floor=np.minimum(h,np.maximum(0,np.minimum(rear_at_front,h*.995)-2)+0.75);blend=np.clip(distance_to_rim/4,0,1);blend=blend*blend*(3-2*blend);beveled=floor+(h-floor)*blend;beveled[guard]=h[guard];h=beveled
  q=np.array(coarse[name][group_number]['rear_loop']);""")
s=s.replace("'UNREVIEWED_VECTOR_BOUNDARY_DIAGNOSTIC'"''')
exec(compile(s,str(P/'independent_rear.py'),'exec'),{'__file__':str(P/'independent_rear.py'),'__name__':'__main__'})
