from pathlib import Path
import subprocess,sys,time
P=Path(__file__).resolve().parent
sys.path.insert(0,str(P.parent/'tree17-gray-diagnosis-v1/input'))
from render_slots import acquire,release
POOL='/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/level-editor/work/needs-review/lincoln-refinement/render-slots'
for n in [9,10,12,13,15]:
 acquire(slots=4,directory=POOL)
 try:
  free=next(int(s.split()[1])for s in Path('/proc/meminfo').read_text().splitlines()if s.startswith('MemAvailable:'))
  assert free>=10*1024**2,'Less than10GiB available; stop before Blender'
  result=subprocess.run(['/usr/bin/blender','--background','--factory-startup','--threads','2','--python-exit-code','1','--python',str(P/'prepare_crown.py'),'--',str(n)])
 finally:release()
 if result.returncode:raise SystemExit(result.returncode)
