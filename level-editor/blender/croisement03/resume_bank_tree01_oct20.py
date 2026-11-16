"""Replay staged bank and tree inputs inside the worker, using the shared pool."""
import argparse,hashlib,json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];sys.path[:0]=[str(Path(__file__).parent),str(ROOT/'level-editor/refinement')]
import render_slots
p=argparse.ArgumentParser();p.add_argument('task',choices=['bank','tree01-union']);p.add_argument('input',type=Path);p.add_argument('output',type=Path);p.add_argument('--pool',type=Path,required=True);a=p.parse_args(sys.argv[sys.argv.index('--')+1:]);a.input=a.input.resolve();a.output=a.output.resolve();assert not a.output.exists()
rows=json.loads((a.input/'transfer.json').read_text())['files']
def verify():
 for row in rows:assert hashlib.sha256((a.input/row['path']).read_bytes()).hexdigest()==row['sha256'],row['path']
verify();render_slots.POOL=a.pool
if a.task=='tree01-union':
 import restart2_tree01_root_union as task
 task.B=a.input;task.I=a.input/'restart2/tree01-cpu-upper-v1';task.O=a.output;task.main()
else:
 import restart2_bank_curved_saved as task
 task.B=a.input;task.whole.B=a.input;task.whole.P=a.input/'restart2/bank-whole-source-plan-v1/plan.json';task.base.B=a.input
 sys.argv=[str(Path(__file__)),'--','--input',str(a.input/'restart2/bank-strata-relief-cpu-v1'),'--output',str(a.output)];task.main()
verify();(a.output/'staged-replay-inputs.json').write_text(json.dumps({'status':'INPUT_HASHES_PRESERVED','task':a.task,'pool':str(a.pool),'transfer_sha256':hashlib.sha256((a.input/'transfer.json').read_bytes()).hexdigest(),'files':len(rows),'limits':['Private replay; no canonical source replacement or geometry approval.']},indent=2)+'\n')
