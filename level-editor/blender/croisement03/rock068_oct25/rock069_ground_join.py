"""Connect the observed narrow stone face through a coarse near rim to its supported ground foot."""
from pathlib import Path
import ast
P=Path(__file__).resolve().parent;tree=ast.parse((P/'rock069_foot_volume.py').read_text());tree.body=tree.body[:-1];ns={'__file__':str(P/'rock069_foot_volume.py')};exec(compile(tree,str(P/'rock069_foot_volume.py'),'exec'),ns);s=ns['s']
s=s.replace("q=np.array([[t['x']+239,t['y']+860.3646545265691] for t in part['obstacle_local_game']['points']]);area=", "q=np.array([[t['x']+239,t['y']+860.3646545265691] for t in part['obstacle_local_game']['points']]);q[2]=[170.5,864.0];area=")
a=s.index("  else:\n   def ordered(edges):");b=s.index('  offset=len(allpos)',a)
s=s[:a]+'''  else:
   def ordered(edges):
    nxt={int(a):int(b) for a,b in edges};start=min(nxt);out=[start];nxtid=nxt[start]
    while nxtid!=start:out.append(nxtid);nxtid=nxt[nxtid]
    return out
   shoulder_xy=np.array(coarse[name][group_number]['rear_loop']);area=np.sum(shoulder_xy[:,0]*np.roll(shoulder_xy,-1,axis=0)[:,1]-shoulder_xy[:,1]*np.roll(shoulder_xy,-1,axis=0)[:,0]);shoulder_xy=shoulder_xy if area<0 else shoulder_xy[::-1];sh=np.asarray(interp(shoulder_xy));bad=~np.isfinite(sh);sh[bad]=nearest(shoulder_xy[bad]);sh=np.maximum(sh-.25,0)
   for k,(aa,ab) in enumerate(zip(shoulder_xy,np.roll(shoulder_xy,-1,axis=0))):
    tt=np.linspace(0,1,257);points=aa+tt[:,None]*(ab-aa);limit=np.asarray(interp(points));bad=~np.isfinite(limit);limit[bad]=nearest(points[bad]);line=sh[k]*(1-tt)+sh[(k+1)%len(sh)]*tt;excess=max(0,float(np.max(line-limit+.25)));sh[k]=max(0,sh[k]-excess);sh[(k+1)%len(sh)]=max(0,sh[(k+1)%len(sh)]-excess)
   start=len(positions);shoulder=list(range(start,start+len(sh)));positions=np.vstack([positions,pos(shoulder_xy,sh)]);tex=np.vstack([tex,np.c_[shoulder_xy,np.ones(len(sh))]@affine])
   def zipper(fr,br):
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
    i,j=nf,nr;out=[]
    while i or j:
     if move[i,j]==1:i-=1;out.append([fr[(i+1)%nf],fr[i%nf],br[j%nr]])
     elif move[i,j]==2:j-=1;out.append([fr[i%nf],br[j%nr],br[(j+1)%nr]])
     else:raise AssertionError('No correspondence')
    return out
   sides=zipper(ordered(front_edges),shoulder)+zipper(shoulder,ordered([(b,a) for a,b in rear_edges]))
'''+s[b:]
exec(compile(s,str(P/'quality_mesh.py'),'exec'),{'__file__':str(P/'quality_mesh.py'),'__name__':'__main__'})
