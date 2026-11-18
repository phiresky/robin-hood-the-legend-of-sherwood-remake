"""Separate visible motion residuals from inferred crown-depth and sprite-domain effects."""
from pathlib import Path
import json,hashlib
import numpy as np
from PIL import Image,ImageDraw
D=Path('level-editor/work/active/croisement02/log-trap-completion-oct13-v1');O=D/'full-context-residual-oct20-v1';O.mkdir(exist_ok=True);T=D/'root-native-composition-transfer-oct20-v1/background-patch';manifest=json.loads((T/'manifest.json').read_text());basepath=D.parent/'baseline/covered.png';base=Image.open(basepath).convert('RGBA');wood=np.load(D/'tree30-actual-wood-depth-oct20-v1/depth.npz')['depth'];full=np.load(D/'tree30-full-alpha-depth-oct20-v1/depth.npz')['depth'];ever=np.logical_or.reduce([np.array(Image.open(D.parent/f'state-target-evidence/log-trap/full-motion/{t:03d}.png'))[:,:,3]>0 for t in range(0,88,3)]);rows=[]
for tick in [24,39,66]:
 index=tick//3;entry=manifest['binding']['states']['transition']['frames'][index];patchpath=T/f'transition-{index:03d}.png';patch=Image.open(patchpath).convert('RGBA');context=base.copy();context.alpha_composite(patch,tuple(entry['bbox'][:2]));source=Image.open(D.parent/f'state-target-evidence/log-trap/full-motion/{tick:03d}.png').convert('RGBA');context.alpha_composite(source,(390,441));im=np.array(context);data=np.load(D/'eighteen-native-full-tree-source-oct20-v1'/f'depth-{tick:03d}.npz');depth=data['depth'];src=data['source_alpha'];raw=np.isfinite(depth);wv=raw&(depth>wood+1e-5);fv=raw&(depth>full+1e-5);crown=src&wv&~fv;uncovered=src&~raw;woodblocked=src&raw&~wv;extra=wv&~src
 rows.append({'tick':tick,'source_pixels':int(src.sum()),'missing_no_model_geometry':int(uncovered.sum()),'missing_by_wood_depth':int(woodblocked.sum()),'additional_missing_by_full_crown_depth':int(crown.sum()),'wood_only_extra':int(extra.sum()),'extra_inside_other_native_phase_wood':int((extra&ever).sum()),'extra_never_native_wood':int((extra&~ever).sum()),'full_crown_extra':int((fv&~src).sum()),'patch_sha256':hashlib.sha256(patchpath.read_bytes()).hexdigest()})
 panels=[]
 for mode in ['native','wood-domain','full-crown']:
  a=im.copy();crop=a[441:678,390:646]
  if mode=='wood-domain':crop[src&~wv]=[20,230,255,255];crop[extra]=[255,70,170,255]
  if mode=='full-crown':crop[uncovered]=[20,230,255,255];crop[woodblocked]=[120,120,255,255];crop[crown]=[255,150,30,255];crop[fv&~src]=[255,70,170,255]
  image=Image.fromarray(a).crop((300,350,750,800));image.save(O/f'{tick:03d}-{mode}.png');panels.append(image)
 sheet=Image.new('RGB',(1350,478),(15,32,55));draw=ImageDraw.Draw(sheet)
 for i,(name,image)in enumerate(zip(['Native base + exact patch + FX','Wood-depth residual: cyan missing / pink extra','Full crown diagnostic: orange crown-only hidden'],panels)):sheet.paste(image,(i*450,28));draw.text((i*450+5,7),name,fill='white')
 sheet.save(O/f'phase-{tick:03d}-context.png')
report={'status':'PRIVATE_SOURCE_CONTEXT_DIAGNOSTIC_NOT_MOTION_APPROVAL','base_art_sha256':hashlib.sha256(basepath.read_bytes()).hexdigest(),'phases':rows,'interpretation':['The native FX frames contain full opaque wood pixels with prepainted transparent holes, rather than a general per-frame delta erase region.','The transferred patch adds shadow/ground details; it does not supply complete missing wood bodies.','Crown first-hit differences diagnose inferred 3D visibility, not automatic native masking permission.','Additional animated-foreground ownership still needs level metadata confirmation.','Cyan uncovered geometry and wood-domain pink excess remain genuine source-fit residuals; none are discarded by this report.']};(O/'classification.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(rows,indent=2))
