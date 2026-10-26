"""Complete the occluded rock69 volume to its authored footprint rather than its visible strip."""
from pathlib import Path
import ast
P=Path(__file__).resolve().parent;tree=ast.parse((P/'independent_rear.py').read_text());tree.body=tree.body[:-1];ns={'__file__':str(P/'independent_rear.py')};exec(compile(tree,str(P/'independent_rear.py'),'exec'),ns);s=ns['s']
s=s.replace("q=np.array(coarse[name][group_number]['rear_loop']);rp,rt,rquality=triangulate([q]);", """q=np.array(coarse[name][group_number]['rear_loop'])
  if name=='building-069':
   desc=json.loads((D/'canonical-context/3d-assets/croisement03/croisement03-group-068/asset.json').read_text());part=next(t for t in desc['parts'] if t['node']==name);q=np.array([[t['x']+239,t['y']+860.3646545265691] for t in part['obstacle_local_game']['points']]);area=np.sum(q[:,0]*np.roll(q,-1,axis=0)[:,1]-q[:,1]*np.roll(q,-1,axis=0)[:,0]);q=q if area>0 else q[::-1]
  rp,rt,rquality=triangulate([q]);""")
a=s.index('  fr=parameters(');b=s.index('  offset=len(allpos)',a)
old=s[a:b];new='''  if name!='building-069':
'''+''.join(' '+line+'\n' for line in old.splitlines())+'''  else:
   def ordered(edges):
    nxt={int(a):int(b) for a,b in edges};start=min(nxt);out=[start];nxtid=nxt[start]
    while nxtid!=start:out.append(nxtid);nxtid=nxt[nxtid]
    return out
   fr=ordered(front_edges);br=ordered([(b,a) for a,b in rear_edges])
   best=min((float(np.linalg.norm(positions[a]-positions[b])),i,j) for i,a in enumerate(fr) for j,b in enumerate(br));_,fi,bi=best;fr=fr[fi:]+fr[:fi];br=br[bi:]+br[:bi];nf,nr=len(fr),len(br);cost=np.full((nf+1,nr+1),np.inf);move=np.zeros((nf+1,nr+1),np.uint8);cost[0,0]=0
   def tri_cost(a,b,c):
    v=positions[[a,b,c]];lengths=np.linalg.norm(v-np.roll(v,1,axis=0),axis=1);area=np.linalg.norm(np.cross(v[1]-v[0],v[2]-v[0]));return lengths.max()**2+(.01*lengths.sum()**2/max(area,1e-6))
   for i in range(nf+1):
    for j in range(nr+1):
     if not np.isfinite(cost[i,j]):continue
     a=fr[i%nf];r=br[j%nr]
     if i<nf:
      val=cost[i,j]+tri_cost(fr[(i+1)%nf],a,r)
      if val<cost[i+1,j]:cost[i+1,j]=val;move[i+1,j]=1
     if j<nr:
      val=cost[i,j]+tri_cost(a,r,br[(j+1)%nr])
      if val<cost[i,j+1]:cost[i,j+1]=val;move[i,j+1]=2
   i,j=nf,nr;sides=[]
   while i or j:
    if move[i,j]==1:
     i-=1;sides.append([fr[(i+1)%nf],fr[i%nf],br[j%nr]])
    elif move[i,j]==2:
     j-=1;sides.append([fr[i%nf],br[j%nr],br[(j+1)%nr]])
    else:raise AssertionError('No boundary correspondence')
'''
s=s[:a]+new+s[b:];exec(compile(s,str(P/'quality_mesh.py'),'exec'),{'__file__':str(P/'quality_mesh.py'),'__name__':'__main__'})
