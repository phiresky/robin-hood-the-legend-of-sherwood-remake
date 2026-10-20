from pathlib import Path
import json,hashlib,os
R=Path.cwd();L=R/'work/active/york/tree42-worker-resume-v1';O=L/'fog-v88-authorized-generation-oct20-v1';O.mkdir(exist_ok=True);sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest();read=lambda p:json.loads(p.read_text())
receipt=L/'recovered-next36-approval-oct20-v1/user-approval-v1.json';assert sha(receipt)=='dce01468c6cecf482182a885e0766c5bd3cfb6e2b754f2dc72b6916896ce8a1a';binding=read(L/'supplementary-input-review-preparation-oct20-v1/fog-approved-input-binding.json');rows=[]
# Exact aliases from staged input transfers; never access the parent checkout.
roots=[L/'supplementary-input-images-oct20-v1',L/'fog-dependent-inputs-oct20-v1']
files={}
for root in roots:
 for p in root.rglob('*'):
  if p.is_file():files[str(p.relative_to(root))]=p
def locate(original):
 marker='level-editor/';key=marker+original.split(marker,1)[1];assert key in files,key;return files[key]
for bound in binding['rows']:
 aid=bound['id'].split('--')[0];D=O/aid;D.mkdir(exist_ok=True);base='level-editor/work/active/york/restart2/restart206-fog-door-texture-preparation-v1/remaining-input-v5-contrast-v88/'+aid
 rebound=[]
 for p in sorted(set(files.values())):
  rel=None
  for root in roots:
   if p.is_relative_to(root):rel=str(p.relative_to(root));break
  if rel and rel.startswith(base+'/'):
   dest=D/rel[len(base)+1:];dest.parent.mkdir(parents=True,exist_ok=True)
   if not dest.exists():os.link(p,dest)
   assert sha(dest)==sha(p);rebound.append({'source':str(p.relative_to(R)),'destination':str(dest.relative_to(R)),'sha256':sha(p)})
 pending=read(D/'pending-approval.json');assert pending['model_sha256']==bound['model_sha256'];worker=locate('level-editor/work/active/york/restart2/restart206-fog-door-texture-preparation-v1/supplemental-seams-v2/'+aid+'/worker.blend');assert sha(worker)==bound['model_sha256'];aux=read(D/'auxiliary-references.json')
 # Write a separate rebind file; frozen approved metadata and byte-identical sheets remain intact.
 for ref in aux['references']:
  source=locate(ref['file']);assert sha(source)==ref['sha256'];ref['approved_original_file']=ref['file'];ref['file']=str(source.resolve())
 (D/'auxiliary-references-rebound.json').write_text(json.dumps(aux,indent=2)+'\n');assert sha(D/'input.png')==aux['input_sha256'];assert sha(D/'lighting-reference.png')==aux['lighting_sha256']
 approval={'status':'approved','approved_by':'user','geometry_revision':pending['geometry_revision'],'model_sha256':bound['model_sha256'],'model':str(worker.resolve()),'input_sha256':sha(D/'input.png'),'solid_sha256':sha(D/'solid.png'),'mask_sha256':sha(D/'mask.png'),'receipt':str(receipt.resolve()),'receipt_sha256':sha(receipt),'card_id':bound['id'],'review_revision':bound['review_revision'],'scope':bound['approval_scope']};(D/'approval.json').write_text(json.dumps(approval,indent=2)+'\n')
 suffix='Continue only the remaining unknown physical undersides and recesses. Preserve every source-known and previously generated texel. Walls, piers, jamb returns and their undersides are weathered stone masonry; only the actual inset door panel is wood and modeled studs are iron. No added doors, beams, openings or architecture. Preserve exact navy background RGB18,35,65, all eight silhouettes, camera views and canvas dimensions. The supplementary orange guide marks the only editable physical surfaces; pale gray guide regions are protected object and navy is empty protected background. Do not paint guide colors or copy guide shading into the result.'
 cmd=['node',str(R/'level-editor/pipeline/src/refinement/generate-textures.ts'),str(D.resolve()),'--generate','--provider','openrouter','--prompt-variant','short','--no-mask','--lighting-reference',str((D/'lighting-reference.png').resolve()),'--auxiliary-references',str((D/'auxiliary-references-rebound.json').resolve()),'--prompt-suffix',suffix]
 pins=[{'path':str(p.relative_to(R)),'sha256':sha(p)}for p in D.rglob('*')if p.is_file()];pins.append({'path':str(worker.relative_to(R)),'sha256':sha(worker)});pins.append({'path':str(receipt.relative_to(R)),'sha256':sha(receipt)})
 for ref in aux['references']:p=Path(ref['file']);pins.append({'path':str(p.relative_to(R)),'sha256':sha(p)})
 rows.append({'asset':aid,'command':cmd,'pins':pins,'aliases':rebound,'scope':bound['approval_scope'],'output_directory':str(D.relative_to(R))})
# Local transitive generation code is pinned separately from environment credentials.
code=[R/'level-editor/pipeline/src/env.ts',*sorted((R/'level-editor/pipeline/src/refinement').glob('*.ts'))]
manifest={'status':'EXACT_NEXT36_INPUTS_READY_ROOT_API_LAUNCH_ONLY','rows':rows,'code_pins':[{'path':str(p.relative_to(R)),'sha256':sha(p)}for p in code],'mask_sent':False,'local_protection':'Repository composites raw only into alpha-zero editable mask; verify all protected RGBA unchanged afterward. Final saved-model review and final appearance approval remain required.','canonical_writes':False,'paid_calls_performed':False};(O/'launch-manifest.json').write_text(json.dumps(manifest,indent=2)+'\n');print(sha(O/'launch-manifest.json'))
