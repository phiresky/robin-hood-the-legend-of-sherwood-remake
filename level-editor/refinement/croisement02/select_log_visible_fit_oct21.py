"""Keep source improvements while preserving the fixed approved motion endpoints."""
from pathlib import Path
import sys,json,numpy as np
D=Path('level-editor/work/active/croisement02/log-trap-completion-oct13-v1');I=D/sys.argv[1];O=D/sys.argv[2];O.mkdir(exist_ok=False);report=json.loads((I/'probe.json').read_text());rows=report['phases'];motion=json.loads((D/'eighteen-native-shared-banklift-oct20-v2/motion.json').read_text());fallback=[]
for row in rows:
 if sum(row['fitted_missing_extra'])>sum(row['baseline_missing_extra']):fallback.append(row['tick']);row['piece_screen_offsets']=[[0,0]]*18;row['fitted_missing_extra']=row['baseline_missing_extra'];row['fallback']='Retained original pose because source-visible error increased.'
C=np.cos(np.deg2rad(35));S=np.sin(np.deg2rad(35))
for sample in motion['samples']:
 for i,p in enumerate(sample['poses']):
  off=np.array([np.interp(sample['tick'],[r['tick']for r in rows],[r['piece_screen_offsets'][i][axis]for r in rows])for axis in range(2)]);p['center']=(np.array(p['center'])+[off[0],-C*off[1],S*off[1]]).tolist();p['native_visible_screen_offset']=off.tolist()
motion['status']='PRIVATE_SOURCE_REFIT_REQUIRES_COLLISION_BANK_SOURCE_AUDITS';motion['limitations'].append('Source-plane relative offsets invalidate earlier collision/terrain certificates; improved key source metric is not motion acceptance.');report['fallback_phases']=fallback;(O/'motion.json').write_text(json.dumps(motion,indent=2)+'\n');(O/'probe.json').write_text(json.dumps(report,indent=2)+'\n');print('fallback phases',fallback)
