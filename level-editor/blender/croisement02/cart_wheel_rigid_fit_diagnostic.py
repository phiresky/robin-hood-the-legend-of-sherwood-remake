"""Test rigid projected-circle feasibility against retained terminal outline observations."""
import json,math,hashlib
from pathlib import Path
import numpy as np
from scipy.optimize import least_squares
ROOT=Path(__file__).resolve().parents[3]
BASE=ROOT/'level-editor/work/active/croisement02/cart-motion-completion-oct13-v1/north-cart'
# Existing retained terminal source trace, in crop coordinates, kept unchanged.
points=np.array([(128,98),(131,102),(133,111),(132,120),(128,127),(122,132),(114,134),(107,131),(102,127),(99,121),(101,115),(104,108),(108,104),(117,102),(124,99)],float)+[1202,220]
def fit(radius):
 c=points.mean(0);theta=np.arctan2(points[:,1]-c[1],points[:,0]-c[0]);best=None
 for angle in np.arange(0,math.pi,math.pi/6):
  # Orthographic circle projection has fixed major radius; plane tilt controls minor.
  start=np.r_[c,14,angle,theta-angle]
  def evaluate(x):
   co,si=np.cos(x[3]),np.sin(x[3]);local=np.column_stack((radius*np.cos(x[4:]),x[2]*np.sin(x[4:])));return local@np.array([[co,si],[-si,co]])+x[:2]
  solve=least_squares(lambda x:(evaluate(x)-points).ravel(),start,bounds=(np.r_[[1200,300,0,-10],np.full(len(points),-20)],np.r_[[1400,400,radius,10],np.full(len(points),20)]),max_nfev=2000)
  err=np.linalg.norm(evaluate(solve.x)-points,axis=1)
  if best is None or np.mean(err**2)<best['mean_squared_error']:best=dict(radius=radius,center=solve.x[:2].tolist(),projected_minor_radius=float(solve.x[2]),major_axis_radians=float(solve.x[3]),rms=float(np.sqrt(np.mean(err**2))),maximum=float(err.max()),mean_squared_error=float(np.mean(err**2)),fitted_points=evaluate(solve.x).tolist())
 return best
out=BASE/'wheel-rigid-fit-diagnostic-v1';out.mkdir(exist_ok=False)
rows=[fit(r)for r in [19.72279719558539,22]]
report=dict(status='DIAGNOSTIC_ONLY_ENDPOINT_CONSTRAINT_NOT_40_FRAME_RIG',trace_points=points.tolist(),fits=rows,trace_recipe_sha256=hashlib.sha256((ROOT/'level-editor/blender/croisement02/restart3_north_cart_terminal.py').read_bytes()).hexdigest(),limits=['Reuses retained source polygon observations, not independently remeasured source edge pixels. Trace has 1–3 pixel manual uncertainty and occluded/spoke-adjacent segments.','Fit is projected circular rim centerline diagnostic; ignores finite thickness, paint and occlusion.','Depth, plane-normal sign, rotation phase and physical ground contact remain undetermined.','A good silhouette fit cannot authorize endpoint geometry replacement or wheel shrinking.','Flat wheel is partly occluded; its retained whole-circle radius cannot be treated as a fully observed diameter.'])
(out/'fit.json').write_text(json.dumps(report,indent=2)+'\n');print([(r['radius'],r['rms'],r['maximum'])for r in rows])
if __name__=='__main__':pass
