"""Complete saved proper-solid v25 views, reusing exact focused solids; supplements explain rear/underside."""
from pathlib import Path
import sys,json,hashlib
WT=Path(__file__).resolve().parents[4];B=WT/'level-editor/work/active/croisement03/recovery-oct12-v1';H=B/'rocks-completion-oct24-v1';D=B/'rock068-repair-oct25-v1';O=D/'rock069-solid-v25';mode=sys.argv[1];assert mode in ['standard','supplement'];sys.path.insert(0,str(WT/'level-editor/refinement'));from render_slots import acquire,release
model=O/'model.glb';sha=lambda p:hashlib.sha256(Path(p).read_bytes()).hexdigest();pin='f74966567716a85a053ad1a3c8cfe3253839fae2c5d9d93f7d51b41a923ed0c1';assert sha(model)==pin
acquire(directory=Path('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/level-editor/work/needs-review/lincoln-refinement/render-slots'))
try:
 job=json.loads((O/'focused-job.json').read_text());job['out']=str(O/('full-eight' if mode=='standard' else 'lowrear-underside'));job['model_sha256']=pin;job['note']='Solid receiver ochre; textured uses exact saved materials. Original game camera is view0.' if mode=='standard' else 'view4=rear at15deg elevation; view6=underside direction [0,.25,-.9682458] in Blender axes. These are supplemental camera IDs, not standard orbit angles.';jp=O/(mode+'-job.json');jp.write_text(json.dumps(job,indent=2)+'\n')
 source=(H/'tools/orbit_render.py').read_text().replace('c = np.array([158, 163, 173.]) * shade[ti]',"c = np.array([130,100,55.] if 'source-ground receiver' in p['node'] else [158,163,173.]) * shade[ti]")
 if mode=='standard':
  source=source.replace('            if i == 0:',"            if mode=='solid' and i in [1,5]:\n                img=np.array(Image.open("+repr(str(O/'focused-solid'))+"+f'/solid-v{i}.png'))\n            elif i == 0:")
 else:
  source=source.replace('for i in range(8):','for i in [4,6]:').replace('d = np.array([math.sin(i * math.pi / 4) * C, -math.cos(i * math.pi / 4) * C, S])','d = np.array([0,math.cos(math.radians(15)),math.sin(math.radians(15))]) if i==4 else np.array([0,.25,-.9682458366])')
 ns={'__file__':str(H/'tools/orbit_render.py'),'__name__':'fullreview'};exec(compile(source,str(H/'tools/orbit_render.py'),'exec'),ns);ns['main'](str(jp));assert sha(model)==pin
finally:release()
