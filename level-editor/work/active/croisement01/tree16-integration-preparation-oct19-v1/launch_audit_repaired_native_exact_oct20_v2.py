import sys,subprocess
from pathlib import Path
P=Path(__file__).resolve().parent
sys.path.insert(0,str(P.parent/'tree17-gray-diagnosis-v1/input'))
from render_slots import acquire,release
pool='/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/level-editor/work/needs-review/lincoln-refinement/render-slots'
acquire(slots=4,directory=pool)
try:
 sys.exit(subprocess.run(['/usr/bin/blender','--background','--factory-startup','--threads','2','--python-exit-code','1','--python',str(P/'audit_repaired_native_exact_oct20_v2.py')]).returncode)
finally:release()
