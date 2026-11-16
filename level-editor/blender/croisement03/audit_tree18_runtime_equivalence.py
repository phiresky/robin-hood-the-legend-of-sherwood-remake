"""Check all14 native source phases before and after runtime material conversion."""
import argparse,hashlib,json,shutil,subprocess,sys
from pathlib import Path
import numpy as np
from PIL import Image
p=argparse.ArgumentParser();p.add_argument('before',type=Path);p.add_argument('after',type=Path);p.add_argument('output',type=Path);p.add_argument('--pool',type=Path,required=True);a=p.parse_args();assert not a.output.exists();root=Path(__file__).resolve().parents[3];sys.path.insert(0,str(root/'level-editor/refinement'));from render_slots import acquire,release
assert a.pool.name=='render-slots'and a.pool.parent.name=='lincoln-refinement';script=Path(__file__).with_name('audit_tree18_interior_visibility.py');sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest();pins={str(p.resolve()):sha(p)for p in [a.before,a.after,script]}
def ready():
 assert shutil.disk_usage(a.output.parent).free>=10*1024**3
 assert int(next(x.split()[1]for x in Path('/proc/meminfo').read_text().splitlines()if x.startswith('MemAvailable:')))*1024>=10*1024**3
ready();acquire(directory=a.pool)
try:
 ready();a.output.mkdir();rows=[]
 for phase in range(14):
  stats=[]
  for tag,model in [('before',a.before),('after',a.after)]:
   dest=a.output/f'{tag}-{phase:02}';subprocess.run([sys.executable,str(script),str(model),str(dest),'--phase',str(phase)],check=True,stdout=subprocess.DEVNULL);stats.append(json.loads((dest/'report.json').read_text()))
  first=np.asarray(Image.open(a.output/f'before-{phase:02}/source-fronts.png'));second=np.asarray(Image.open(a.output/f'after-{phase:02}/source-fronts.png'));changed=int(np.any(first!=second,axis=-1).sum());assert changed==0;keys=['source_front_pixels','interior_pixels','source_hidden_by_interior_pixels','interior_outside_accepted_source_pixels'];assert all(stats[0][k]==stats[1][k]for k in keys);rows.append({'phase':phase,'source_rgba_changed_pixels':changed,'before':{k:stats[0][k]for k in keys},'after':{k:stats[1][k]for k in keys}});(a.output/'progress.json').write_text(json.dumps(rows,indent=2)+'\n');print(rows[-1],flush=True)
 for path,h in pins.items():assert sha(Path(path))==h
 (a.output/'receipt.json').write_text(json.dumps({'status':'PASS_14_PHASE_RGBA_AND_COVERAGE_EQUIVALENCE_CPU','pins':pins,'phases':rows,'limits':['CPU native-center nearest sampling, not GPU filtering proof.','Static bank and whole-map source ownership remain separate.']},indent=2)+'\n')
finally:release()
