"""Compare source motion with the independently looping native foreground layers."""
from pathlib import Path
import json, hashlib, math, sys
import numpy as np
from PIL import Image, ImageDraw
D=Path('level-editor/work/active/croisement02/log-trap-completion-oct13-v1'); T=D/'root-native-composition-transfer-oct20-v1'; O=D/(sys.argv[2] if len(sys.argv)>2 else 'native-foreground-context-oct20-v2'); O.mkdir(exist_ok=True)
level=json.loads((T/'Croisement02.rhp.json').read_text()); assembly=json.loads((T/'assembly-manifest.json').read_text()); patchmanifest=json.loads((T/'background-patch/manifest.json').read_text()); base=Image.open(D.parent/'baseline/covered.png').convert('RGBA'); wood=np.load(D/'tree30-actual-wood-depth-oct20-v1/depth.npz')['depth']; full=np.load(D/'tree30-full-alpha-depth-oct20-v2/depth.npz')['depth']; bankroot=Path('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/datadirs/fullgame_gog_hackable/Data/Animations/Day')
def layer(image, pos):
 result=Image.new('RGBA',base.size);result.alpha_composite(image,pos);return result
def alpha(image):return np.asarray(image)[441:678,390:646,3]>0
canopies={}
for idx in (2,5):
 sprite=level['animations'][idx]['sprite'];bank=bankroot/(sprite['frame_profile_name']+'.rhs.d');p=next(p for p in json.loads((bank/'manifest.json').read_text())['profiles'] if p['name']==sprite['profile_name']);row=p['rows'][0];canopies[idx]=[]
 for frame in row['frames']:
  path=bank/p['name']/row['path']/frame['file'];a=np.array(Image.open(path).convert('RGBA'));a[np.all(a[:,:,:3]==[0,251,0],axis=2),3]=0;im=layer(Image.fromarray(a),(round(sprite['position_x']+frame['offset_x']),round(sprite['position_y']+frame['offset_y'])));canopies[idx].append((im,alpha(im),frame['delay']+1))
rows=[]
for tick in (range(0,88,3) if '--all-phases' in sys.argv[3:] else (0,24,39,66,87)):
 parts=[]
 for part in assembly['parts']:
  clock=part['start_tick'];f=part['initial']
  if tick>=clock:
   for f in part['frames']:
    clock+=f['ticks']
    if tick<clock:break
  path=D.parent/'state-target-evidence/profiles'/part['profile_id']/Path(f['image']).name
  if path.exists():
   assert hashlib.sha256(path.read_bytes()).hexdigest()==f['image_sha256'];image=Image.open(path).convert('RGBA')
  else:
   bank=bankroot/'Trapcr02.rhs.d';profile=next(p for p in json.loads((bank/'manifest.json').read_text())['profiles'] if p['name']==part['profile']);action=160 if tick>=part['start_tick'] else 0;row=next(r for r in profile['rows'] if r['action_id']==action);raw=bank/profile['name']/row['path']/row['frames'][f['index']]['file'];assert hashlib.sha256(raw.read_bytes()).hexdigest()==f['raw_sha256'];a=np.array(Image.open(raw).convert('RGBA'));a[np.all(a[:,:,:3]==[0,251,0],axis=2),3]=0;image=Image.fromarray(a)
  parts.append(layer(image,tuple(int(math.floor(x+y+.5)) for x,y in zip(part['position'],f['offset']))))
 src=alpha(parts[0])|alpha(parts[1])|alpha(parts[2]); data=np.load(D/(sys.argv[1] if len(sys.argv)>1 else 'eighteen-native-full-tree-source-oct20-v1')/f'depth-{tick:03d}.npz');depth=data['depth'];wv=np.isfinite(depth)&(depth>wood+1e-5);fv=np.isfinite(depth)&(depth>full+1e-5)
 phase_metrics=[]
 # Every independent frame pairing: no assumed synchronization to trap activation.
 for i,(im2,a2,_) in enumerate(canopies[2]):
  for j,(im5,a5,_) in enumerate(canopies[5]):
   visible=((alpha(parts[0])|alpha(parts[1]))&~a5|alpha(parts[2]))&~a2
   # Animation 5 never intersects any raw trap source pixels in these phases;
   # report its overlap explicitly before applying a shared visible comparison domain.
   domain=~a2&~a5; phase_metrics.append(dict(canopy2=i,canopy5=j,visible_source=int(visible.sum()),hidden_source=int((src&~visible).sum()),animation5_source_overlap=int((src&a5).sum()),visible_missing=int((src&~wv&domain).sum()),visible_extra=int((wv&~src&domain).sum()),crown_depth_only_missing_visible=int((src&wv&~fv&domain).sum())))
 keys=[k for k in phase_metrics[0] if k not in ('canopy2','canopy5')]; rows.append(dict(tick=tick,raw_source=int(src.sum()),raw_missing=int((src&~wv).sum()),raw_extra=int((wv&~src).sum()),independent_frame_pairings=len(phase_metrics),bounds={k:[min(p[k]for p in phase_metrics),max(p[k]for p in phase_metrics)]for k in keys},phase_metrics=phase_metrics))
 if tick in (24,39,66):
  context=base.copy();entry=patchmanifest['binding']['states']['transition']['frames'][tick//3];context.alpha_composite(Image.open(T/f'background-patch/transition-{tick//3:03d}.png').convert('RGBA'),tuple(entry['bbox'][:2]));context.alpha_composite(parts[0]);context.alpha_composite(parts[1]);context.alpha_composite(canopies[5][0][0]);context.alpha_composite(parts[2]);context.alpha_composite(canopies[2][0][0]);domain=~canopies[2][0][1]&~canopies[5][0][1];panels=[]
  for mode in ('native','residual','crown'):
   a=np.array(context);crop=a[441:678,390:646]
   if mode=='residual':crop[src&~wv&domain]=[20,230,255,255];crop[wv&~src&domain]=[255,70,170,255]
   if mode=='crown':crop[src&wv&~fv&domain]=[255,150,30,255]
   panels.append(Image.fromarray(a).crop((300,350,750,800)))
  sheet=Image.new('RGB',(1350,480),(15,32,55));draw=ImageDraw.Draw(sheet)
  for i,(im,label)in enumerate(zip(panels,('Original layers; ambient frame 0 illustrative','Visible residual: cyan missing / pink extra','Orange: inferred crown hides native-visible wood'))):sheet.paste(im,(450*i,30));draw.text((450*i+5,8),label,fill='white')
  sheet.save(O/f'phase-{tick:03d}.png')
report=dict(status='DIAGNOSTIC_NOT_MOTION_ACCEPTANCE',draw_order=['target27','target28','animation5','target29','animation2'],ambient_phase='All independent frame pairs bounded; illustration uses frame zero, not synchronized activation.',canonical_canopy_ownership={'animation2':[24,25,26,27,28,29,30],'animation5':[0,1,2,3,4,5,6,7,8,23]},limitations=['Native foreground pixels establish source visibility only; they are not a substitute for real scene depth.','Remaining visible residuals still require motion refinement.','Tree30 full-crown diagnostic does not include other canonical foreground trees.'],phases=rows)
(O/'classification.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps([{k:v for k,v in r.items()if k!='phase_metrics'}for r in rows],indent=2))
