"""Verify that a common camera-ray shift preserves every relative rigid pose."""
from pathlib import Path
import sys,json,hashlib
import numpy as np
D=Path('level-editor/work/active/croisement02/log-trap-completion-oct13-v1');I=D/sys.argv[1];O=D/sys.argv[2];a=json.loads((I/'motion.json').read_text());b=json.loads((O/'motion.json').read_text());assert len(a['samples'])==len(b['samples']);P=np.array([[1,0,0],[0,-np.cos(np.deg2rad(35)),np.sin(np.deg2rad(35))]]);rows=[]
for x,y in zip(a['samples'],b['samples']):
 assert x['tick']==y['tick'];shifts=[]
 for p,q in zip(x['poses'],y['poses']):
  for key in ['piece','source_center','rotation']:assert p[key]==q[key],(x['tick'],key)
  shifts.append(np.array(q['center'])-p['center'])
 shifts=np.array(shifts);relative=float(abs(shifts-shifts[0]).max());projection=float(abs(shifts@P.T).max());assert relative<1e-8 and projection<1e-8;rows.append({'tick':x['tick'],'relative_translation_error':relative,'source_projection_error':projection,'common_world_shift':shifts[0].tolist()})
assert max(abs(v)for r in [rows[0],rows[-1]]for v in r['common_world_shift'])<1e-8
certificate=I/'continuous-pair-audit.json';certificate=certificate if certificate.exists() else I/'motion-convex-audit-subdiv4.json'
report={'status':'RELATIVE_RIGID_POSES_AND_PROJECTED_OUTLINES_PRESERVED','input_sha256':hashlib.sha256((I/'motion.json').read_bytes()).hexdigest(),'output_sha256':hashlib.sha256((O/'motion.json').read_bytes()).hexdigest(),'inherited_pair_audit_sha256':hashlib.sha256(certificate.read_bytes()).hexdigest(),'inherited_pair_audit':certificate.name,'rows':rows,'scope':'A common translation cancels from every pairwise difference at all keys and under linear center interpolation. Rotations are unchanged, so the pinned pair certificate remains valid over the same interpolation domain.','limitations':['Foreground tree visibility may change with camera depth and requires its own source audit.','Bank clearance is checked separately.']};(O/'shared-translation-audit.json').write_text(json.dumps(report,indent=2)+'\n')
