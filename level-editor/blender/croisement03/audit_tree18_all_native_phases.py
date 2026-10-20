"""Verify all native leaf phases against pinned source composites and wood guards."""
import argparse
import hashlib
import json
import subprocess
import shutil
import sys
from pathlib import Path
import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'level-editor/refinement'))
from render_slots import acquire, release

p = argparse.ArgumentParser()
p.add_argument('model', type=Path)
p.add_argument('baseline', type=Path)
p.add_argument('output', type=Path)
p.add_argument('--pool', type=Path, required=True)
a = p.parse_args()
assert not a.output.exists()
script = Path(__file__).with_name('audit_tree18_interior_visibility.py')
source_paths = [a.baseline / ('source-fronts.png' if phase == 0 else f'phase-{phase:02d}/source-fronts.png') for phase in range(14)]
pins = {str(path): hashlib.sha256(path.read_bytes()).hexdigest() for path in [a.model, script, *source_paths]}
assert a.pool.name == 'render-slots' and a.pool.parent.name == 'lincoln-refinement'
a.output.mkdir(parents=True)
(a.output / 'input-pins.json').write_text(json.dumps(pins, indent=2) + '\n')
def resources():
    memory = int(next(line.split()[1] for line in Path('/proc/meminfo').read_text().splitlines() if line.startswith('MemAvailable:'))) * 1024
    assert memory >= 10 * 1024**3, 'Memory reserve below 10 GiB'
    assert shutil.disk_usage(a.output.parent).free >= 10 * 1024**3, 'Disk reserve below 10 GiB'
resources()
acquire(directory=a.pool)
try:
    resources()
    for path, digest in pins.items():
        assert hashlib.sha256(Path(path).read_bytes()).hexdigest() == digest, path
    rows = []
    for phase in range(14):
        dest = a.output / f'phase-{phase:02d}'
        subprocess.run([sys.executable, str(script), str(a.model), str(dest), '--phase', str(phase), '--include-wood'], check=True)
        report = json.loads((dest / 'report.json').read_text())
        baseline = np.asarray(Image.open(source_paths[phase]).convert('RGBA'))
        source = np.asarray(Image.open(dest / 'source-fronts.png').convert('RGBA'))
        report['source_rgba_changed_pixels'] = int(np.any(baseline != source, axis=-1).sum())
        failures = {key: report[key] for key in ['source_rgba_changed_pixels', 'source_hidden_by_interior_pixels', 'interior_outside_accepted_source_pixels', 'terminal_contacts_in_front_of_source_pixels', 'wood_in_front_of_source_pixels'] if report[key] != 0}
        report['guard_failures'] = failures
        rows.append(report)
        (a.output / 'progress.json').write_text(json.dumps(rows, indent=2) + '\n')
        print(json.dumps({'phase': phase, 'failures': failures}), flush=True)
    for path, digest in pins.items():
        assert hashlib.sha256(Path(path).read_bytes()).hexdigest() == digest, path
    summary = {'status': 'PASS' if all(not row['guard_failures'] for row in rows) else 'FAIL', 'phases': rows, 'limitations': ['Native-center CPU nearest sampling only; no GPU filtering or whole-map foreign occluder proof.']}
    (a.output / 'all-phase-summary.json').write_text(json.dumps(summary, indent=2) + '\n')
finally:
    release()
