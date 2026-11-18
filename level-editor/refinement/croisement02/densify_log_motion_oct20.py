"""Densify rigid transform samples with linear translation and quaternion interpolation."""
from pathlib import Path
import sys,json,hashlib
import numpy as np
from scipy.spatial.transform import Rotation
D=Path('level-editor/work/active/croisement02/log-trap-completion-oct13-v1');source=D/sys.argv[1]/'motion.json';O=D/sys.argv[2];O.mkdir(exist_ok=False);factor=int(sys.argv[3]);m=json.loads(source.read_text());dense=[]
for left,right in zip(m['samples'],m['samples'][1:]):
 for step in range(factor):
  u=step/factor;poses=[]
  for a,b in zip(left['poses'],right['poses']):
   ra=np.array(a['rotation']);rb=np.array(b['rotation']);rot=ra@Rotation.from_rotvec(Rotation.from_matrix(ra.T@rb).as_rotvec()*u).as_matrix();center=np.array(a['center'])*(1-u)+np.array(b['center'])*u;poses.append({'piece':a['piece'],'source_center':a['source_center'],'center':center.tolist(),'rotation':rot.tolist()})
  dense.append({'tick':left['tick']+u*(right['tick']-left['tick']),'poses':poses})
dense.append(m['samples'][-1]);m['samples']=dense;m['densification']={'source_sha256':hashlib.sha256(source.read_bytes()).hexdigest(),'factor':factor,'method':'Linear centers and SO(3) shortest-path rotations; native clock remains25Hz'};(O/'motion.json').write_text(json.dumps(m,indent=2)+'\n')
