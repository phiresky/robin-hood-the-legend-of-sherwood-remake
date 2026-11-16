"""Hardlink unchanged private stage files and bind the qualified native derivative."""
import argparse,hashlib,json,os
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('previous',type=Path);p.add_argument('qualified',type=Path);p.add_argument('output',type=Path);a=p.parse_args();assert not a.output.exists();old=a.previous/'library';new=a.output/'library';new.mkdir(parents=True);sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest();native='3d-assets/croisement03/croisement03-tree18-native-source-fronts/model.glb';entries=json.loads((a.previous/'entries.json').read_text());mutable={e['contract']['path']for e in entries}|{native,'mission-states/index.json'}
for source in old.rglob('*'):
 if source.is_file():
  rel=str(source.relative_to(old));dest=new/rel;dest.parent.mkdir(parents=True,exist_ok=True)
  if rel not in mutable:os.link(source,dest)
os.link(a.qualified/'model.glb',new/native);pin=sha(new/native)
for e in entries:
 path=e['contract']['path'];c=json.loads((old/path).read_text());assert len(c['physical']['targets'])==1;c['physical']['targets'][0]['source']['model_sha256']=pin;(new/path).write_text(json.dumps(c,indent=2)+'\n');e['contract']['sha256']=sha(new/path)
index=json.loads((old/'mission-states/index.json').read_text());byid={e['id']:e for e in entries};index['entries']=[byid.get(e['id'],e)for e in index['entries']];(new/'mission-states/index.json').write_text(json.dumps(index,indent=2)+'\n');(a.output/'entries.json').write_text(json.dumps(entries,indent=2)+'\n');os.link(a.previous/'source-verification.json',a.output/'source-verification.json');plan=json.loads((a.previous/'staging-plan.json').read_text());plan['status']='QUALIFIED_UNLIT_STAGE_REQUIRES_ROOT_GPU_PROOF';plan['library']=str(new.resolve());plan['files']=[{'path':str(p.relative_to(new)),'sha256':sha(p),'bytes':p.stat().st_size}for p in sorted(new.rglob('*'))if p.is_file()];plan['material_equivalence_receipt']=str((a.qualified/'receipt.json').resolve());plan['material_preflight']=str((a.qualified/'material-preflight.json').resolve());(a.output/'staging-plan.json').write_text(json.dumps(plan,indent=2)+'\n');print({'files':len(plan['files']),'native_sha256':pin,'unchanged_files_hardlinked':len(plan['files'])-len(mutable)})
