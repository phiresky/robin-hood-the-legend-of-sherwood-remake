"""Run a small saved-tree diagnostic under one lease from the shared FIFO pool."""
import argparse, hashlib, json, os, runpy, shutil, sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(ROOT/'level-editor/refinement'))
from render_slots import acquire, release
parser=argparse.ArgumentParser();parser.add_argument('model',type=Path);parser.add_argument('output',type=Path);parser.add_argument('--pool',type=Path,required=True);parser.add_argument('--diagnostic-layers',action='store_true');parser.add_argument('--all-views',action='store_true')
a=parser.parse_args(sys.argv[sys.argv.index('--')+1:]);script=Path(__file__).with_name('render_tree18_depth_review.py')
assert a.pool.name=='render-slots' and a.pool.parent.name=='lincoln-refinement'
assert not a.output.exists()
pins={str(p.resolve()):hashlib.sha256(p.read_bytes()).hexdigest() for p in [a.model,script,ROOT/'level-editor/refinement/render_slots.py']}
def verify():
 for name,digest in pins.items():assert hashlib.sha256(Path(name).read_bytes()).hexdigest()==digest,name

def resources():
 mem={line.split(':')[0]:int(line.split()[1])*1024 for line in Path('/proc/meminfo').read_text().splitlines()}
 assert mem['MemAvailable']>=10*1024**3,'Memory reserve below 10 GiB'
 assert shutil.disk_usage(a.output.parent).free>=10*1024**3,'Disk reserve below 10 GiB'
verify();resources()
# acquire's slots parameter is the number of pool choices, not a requested
# lease count: its normal call holds exactly one available lock out of four.
acquire(directory=a.pool)
try:
 verify();resources();os.environ['TREE18_FOCUSED_ADMITTED']='1';os.environ['TREE18_ALL_VIEWS']='1'if a.all_views else'0';os.environ['TREE18_DIAGNOSTIC_LAYERS']='1'if a.diagnostic_layers else'0';sys.argv=[str(script),'--',str(a.model),str(a.output)];runpy.run_path(str(script),run_name='__main__');verify();(a.output/'single-slot-admission.json').write_text(json.dumps({'status':'PASS_SINGLE_SLOT_DIAGNOSTIC','pool':str(a.pool),'input_pins':pins,'lease_count':1},indent=2)+'\n')
finally:release()
