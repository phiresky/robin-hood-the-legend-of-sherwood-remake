"""Check native animation frame footprints against the complete trap sprite crop."""
from pathlib import Path
import json,hashlib
from PIL import Image
import numpy as np
D=Path('level-editor/work/active/croisement02/log-trap-completion-oct13-v1');T=D/'root-native-composition-transfer-oct20-v1';O=D/'full-context-residual-oct20-v1';level=json.loads((T/'Croisement02.rhp.json').read_text());data=Path('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/datadirs/fullgame_gog_hackable/Data/Animations/Day');records=[]
for index,anim in enumerate(level['animations']):
 if not anim['active']:continue
 sprite=anim['sprite'];bank=data/(sprite['frame_profile_name']+'.rhs.d');manifest=bank/'manifest.json';profiles=json.loads(manifest.read_text())['profiles'];profile=next(p for p in profiles if p['name']==sprite['profile_name']);boxes=[];max_pixels=0;hits=[]
 for row in profile['rows']:
  for number,frame in enumerate(row['frames']):
   path=bank/profile['name']/row['path']/frame['file'];im=Image.open(path).convert('RGBA');x=int(round(sprite['position_x']+frame['offset_x']));y=int(round(sprite['position_y']+frame['offset_y']));w,h=im.size;boxes.append([x,y,x+w,y+h]);left=max(x,390);right=min(x+w,646);top=max(y,441);bottom=min(y+h,678)
   if left<right and top<bottom:
    a=np.array(im.crop((left-x,top-y,right-x,bottom-y)));opaque=(a[:,:,3]>0)&~np.all(a[:,:,:3]==[0,251,0],axis=2);count=int(opaque.sum());max_pixels=max(max_pixels,count)
    if count:hits.append({'row':row['path'],'frame':number,'opaque_overlap':count})
 records.append({'animation':index,'profile':profile['name'],'frame_profile':sprite['frame_profile_name'],'frame_bounds_union':[min(b[0]for b in boxes),min(b[1]for b in boxes),max(b[2]for b in boxes),max(b[3]for b in boxes)],'max_opaque_overlap':max_pixels,'overlapping_frames':hits,'manifest_sha256':hashlib.sha256(manifest.read_bytes()).hexdigest()})
report={'status':'NATIVE_ANIMATION_DOMAIN_AUDITED','crop':[390,441,646,678],'level_sha256':hashlib.sha256((T/'Croisement02.rhp.json').read_bytes()).hexdigest(),'animations':records};(O/'native-animation-domain.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(records,indent=2))
