"""Reproduce corrected contracts from the retained raw mission and historical binding bytes."""
from pathlib import Path
import argparse,json,hashlib
p=argparse.ArgumentParser();p.add_argument('bundle',type=Path);p.add_argument('output',type=Path);a=p.parse_args();a.output.mkdir(exist_ok=False);sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
for source in sorted((a.bundle/'historical-contracts').glob('*.json')):
 doc=json.loads(source.read_text());fam=doc['families'][0];native=next(p for p in doc['native']['patch_states'] if p['id']==fam['patch_ids'][0]);mission=json.loads((a.bundle/'sources'/(doc['native']['mission']+'.mission.json')).read_text());raw=mission['mission_patches'][native['source']['index']];assert hashlib.sha256(json.dumps(raw,separators=(',',':'),ensure_ascii=False).encode()).hexdigest()==native['source']['sha256'];assert raw['end_animation_valid'] is False and native['final']==[];assert fam['physical']['applied']==fam['physical']['motion']['model_frames'][2];fam['physical']['applied']={'kind':'absent'};out=a.output/source.name;out.write_text(json.dumps(doc,indent=2,ensure_ascii=False)+'\n');assert sha(out)==sha(a.bundle/'corrected-contracts'/source.name)
print('REPRODUCED_FIVE_TERMINAL_CONTRACTS')
