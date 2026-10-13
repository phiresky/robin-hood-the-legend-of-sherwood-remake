from pathlib import Path
import hashlib,json
import numpy as np
from PIL import Image
R=Path.cwd();L=R/'work/active/york/tree42-worker-resume-v1';O=L/'source-frame-audit-v2';O.mkdir(exist_ok=False);B=R/'level-editor/work/active/york/restart2/restart212-west-market-frontage-v1';Y=B.parent.parent;source=Y/'baseline/covered.png';h=lambda p:hashlib.sha256(p.read_bytes()).hexdigest();stage=json.loads((L/'root-input/staging-v2.json').read_text())
for r in stage['files']:assert h(R/r['path'])==r['sha256'],r['path']
image=np.array(Image.open(source).convert('RGBA'));baseline=B/'six-receiver-diagnostics-v95';assignment=json.loads((baseline/'receiver-mask.json').read_text());manifest=(baseline/assignment['mask_inventory']).resolve();masks=json.loads(manifest.read_text())['masks'];rows=[]
for short,nodes in [('red-roof-house',[633,634,638]),('rear-gable-house',[648,649])]:
 P=B/'two-houses-closed-v101'/short;current=json.loads((P/'views.json').read_text());frozen=json.loads((baseline/current['asset_id']/'views.json').read_text());assert current['source_sha256']==h(source)==frozen['source_sha256'];crop=current['context_crop'];expected=image[crop['top']:crop['bottom'],crop['left']:crop['right']];actual=np.array(Image.open(P/'context.png').convert('RGBA'));assert expected.shape==actual.shape;different=int(np.any(expected!=actual,axis=2).sum());assert different==0
 fields=['index','azimuth_degrees','camera_matrix_world','camera_location','camera_rotation_euler','ortho_scale'];camera_differences=[]
 for c,f in zip(current['views'],frozen['views']):
  for key in fields:
   if c[key]!=f[key]:camera_differences.append({'view':c['index'],'field':key,'current':c[key],'frozen':f[key]})
 # Construction framing is independently measured; saved readback must use frozen cameras.
 eligible=[]
 for n in nodes:
  a=next(r for r in assignment['projections']['exterior']['assignments'] if r['source_node']==f'building-{n}');mr=[]
  for index in a['mask_indices']:
   row=next(r for r in masks if r['index']==index);p=manifest.parent/row['png'];arr=np.array(Image.open(p));assert Image.open(p).size==tuple(row['box_size']);mr.append({'index':index,'png_sha256':h(p),'box_top_left':row['box_top_left'],'box_size':row['box_size'],'covered_pixels':int(np.count_nonzero(arr)),'layer':row['layer']})
  eligible.append({'source_node':a['source_node'],'masks':mr,'scope':'Eligibility only; shared masks require full-scene frontmost receiver ownership, not union projection'})
 rows.append({'asset':current['asset_id'],'native_crop_pixel_differences':different,'all_eight_frozen_cameras_exact':not camera_differences,'camera_differences':camera_differences,'mask_assignments':eligible,'known_material_qualification':'Pending independent saved-source receiver proof; no inferred fill authorized by this audit'})
report={'status':'PASS_NATIVE_CONTEXT_AND_MASK_PINS_CONSTRUCTION_CAMERA_DRIFT_REQUIRES_FROZEN_READBACK','source_sha256':h(source),'mask_assignment_sha256':h(baseline/'receiver-mask.json'),'mask_inventory_sha256':h(manifest),'staging_v2_files_checked':len(stage['files']),'rows':rows,'source650_modified':False,'renders_launched':False,'canonical_writes':False};(O/'report.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps({'status':report['status'],'assets':len(rows),'verified_files':len(stage['files'])}))
