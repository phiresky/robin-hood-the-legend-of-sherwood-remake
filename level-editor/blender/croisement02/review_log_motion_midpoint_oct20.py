"""Review the saved motion midpoint from eight directions with full-motion framing."""
from pathlib import Path
import sys,json,shutil
import numpy as np
import bpy
R=Path.cwd();sys.path[:0]=[str(R/'level-editor/refinement'),str(R/'level-editor/refinement/blender')]
from render_slots import acquire,release
from render_multiview_asset import render
args=sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else [];D=R/'level-editor/work/active/croisement02/log-trap-completion-oct13-v1';I=D/(args[0] if args else 'eighteen-motion-package-oct20-v1');O=D/(args[2] if args else 'eighteen-motion-midpoint-review-oct20-v1');tick=float(args[3]) if len(args)>3 else 43.5;O.mkdir(exist_ok=False);m=json.loads((D/(args[1] if args else 'eighteen-native-shared-banklift-oct20-v2')/'motion.json').read_text());source=json.loads((D/'source-short-blunt-left-end-v46/fit.json').read_text());old=json.loads((D/'approved-v46-texture-input-oct20-v1/actual-frames.json').read_text());M=np.array([[1,0,0],[0,0,-1],[0,1,0]]);local=[np.array(v)-np.mean(v,axis=0)for v in source['custom_vertices']];allpoints=np.concatenate([(v@np.array(p['rotation']).T+p['center'])@M.T for sample in m['samples']for v,p in zip(local,sample['poses'])]);center=(allpoints.min(0)+allpoints.max(0))/2;views=[]
for v in old['views']:
 matrix=np.array(v['camera_matrix_world']);rot=matrix[:3,:3];projected=(allpoints-center)@rot;target=center+rot@((projected.min(0)+projected.max(0))/2);matrix[:3,3]=target+rot[:,2]*10000;views.append(dict(v,camera_matrix_world=matrix.tolist(),ortho_scale=float(max(np.ptp(projected[:,0]),np.ptp(projected[:,1]))*1.1),crop={'width':384,'height':384}))
frames=dict(old,views=views,scope=f'Saved animation tick{tick}, full-motion framing. Existing static appearance is illustrative; gray faces await fill.');(O/'frames.json').write_text(json.dumps(frames,indent=2)+'\n')
acquire(directory=Path('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/level-editor/work/needs-review/lincoln-refinement/render-slots'))
try:
 assert shutil.disk_usage(R).free>10*1024**3;bpy.ops.wm.open_mainfile(filepath=str(I/'model.blend'));bpy.context.scene.frame_set(round(tick*4) if args else 175);bpy.context.view_layer.update();render(O/'frames.json',O/'actual',modes=('solid','textured'),width=384)
finally:release()
