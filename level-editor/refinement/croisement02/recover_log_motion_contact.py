"""Run the frozen thirty-pose contact solver in an isolated recovery workspace."""
import argparse
import hashlib
import json
import runpy
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'level-editor/refinement'))
import render_slots

parser = argparse.ArgumentParser()
parser.add_argument('--shared-pool', required=True, type=Path)
args = parser.parse_args()
if not args.shared_pool.is_dir():
    raise RuntimeError('Existing machine-wide render pool is required')
render_slots.POOL = args.shared_pool.resolve()
folder = ROOT / 'level-editor/work/active/croisement02/log-trap-completion-oct13-v1'
rows = json.loads((folder / 'recovery-inputs-oct19.json').read_text())
for row in rows:
    actual = hashlib.sha256((ROOT / row['path']).read_bytes()).hexdigest()
    if actual != row['sha256']:
        raise RuntimeError(f"Recovery input changed: {row['path']}")
output = folder / 'source-motion-full-contact-v7'
if output.exists():
    raise RuntimeError('Existing output requires explicit recovery review')
script = folder / 'fit_motion_full_contacts_v7.py'
if hashlib.sha256(script.read_bytes()).hexdigest() != '701f02a63ced206f0ca8cda3db547ca4c5cc2fc30436c500f0d1089a7cd538b1':
    raise RuntimeError('Frozen solver recipe changed')
try:
    runpy.run_path(str(script), run_name='__main__')
finally:
    render_slots.release()
motion = json.loads((output / 'motion.json').read_text())
if [row['tick'] for row in motion['samples']] != list(range(0, 88, 3)):
    raise RuntimeError('Solver did not produce all thirty poses')
runpy.run_path(str(folder / 'review_motion_full_contacts_v7.py'), run_name='__main__')
print('Thirty-pose private motion candidate and source comparisons complete; review required.')
