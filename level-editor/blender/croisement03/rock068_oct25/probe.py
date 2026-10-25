from pathlib import Path
import sys,json,collections,numpy as np
from scipy import ndimage as nd
WT=Path(__file__).resolve().parents[4];B=WT/'level-editor/work/active/croisement03/recovery-oct12-v1';H=B/'rocks-completion-oct24-v1';sys.path.insert(0,str(H/'tools'));import rockgeo as rg
z=np.load(H/'candidates/group-068-v3/domains.npz');report=json.loads((H/'candidates/group-068-v3/build-report.json').read_text());parts=list(report['parts']);R={p:z[p+'__R'] for p in parts};U=np.logical_or.reduce(list(R.values()));lab,n=nd.label(U,structure=np.ones((3,3)));allrows=[]
for ci in range(1,n+1):
 cm=lab==ci;zt=max(report['parts'][p]['z_top_game'] for p in parts if (R[p]&cm).any());params=rg.column_params(cm,zt)
 for p in parts:
  mask=R[p]&cm
  if not mask.any():continue
  b=rg.build_body(mask,params);F=np.concatenate([b[k] for k in ['front','back','walls']]);edges=collections.defaultdict(list)
  for i,t in enumerate(F):
   for u,v in zip(t,np.roll(t,-1)):edges[tuple(sorted((int(u),int(v))))].append(i)
  for edge,faces in edges.items():
   if len(faces)<=2:continue
   row={'part':p,'component':ci,'edge':edge,'edge_positions':b['V'][list(edge)].tolist(),'faces':[{'index':i,'vertices':F[i].tolist(),'positions':b['V'][F[i]].tolist(),'kind':'front' if i<len(b['front']) else 'back' if i<len(b['front'])+len(b['back']) else 'walls'} for i in faces]};allrows.append(row)
D=B/'rock068-repair-oct25-v1';D.mkdir(exist_ok=True);(D/'edge-probe.json').write_text(json.dumps(allrows,indent=2)+'\n');print(json.dumps(allrows))
