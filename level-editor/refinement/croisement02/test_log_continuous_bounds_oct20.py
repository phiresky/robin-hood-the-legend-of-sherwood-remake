"""Regression checks for collisions that occur strictly between endpoint poses."""
from pathlib import Path
import ast,itertools
import numpy as np
from scipy.spatial import ConvexHull
from scipy.spatial.transform import Rotation

def functions(path,names,namespace):
 tree=ast.parse(Path(path).read_text());selected=ast.Module(body=[n for n in tree.body if isinstance(n,ast.FunctionDef)and n.name in names],type_ignores=[]);exec(compile(selected,str(path),'exec'),namespace)

cube=np.array(list(itertools.product((-1.,1.),repeat=3)));h=ConvexHull(cube);ns=dict(np=np,Rotation=Rotation,local=[cube,cube],hulls=[h,h],radius=np.array([np.sqrt(3)]*2),edges=[np.eye(3),np.eye(3)],TOL=1e-5,MAX_DEPTH=14);functions('level-editor/refinement/croisement02/audit_log_continuous_pairs_oct20.py',{'geometry','interval_pair'},ns)
def pair(ax,bx):return [(np.eye(3),np.array([ax,0.,0.])),(np.eye(3),np.array([bx,0.,0.]))]
left=pair(-3,0);right=pair(-3,0);assert ns['interval_pair'](0,1,left,right,ns['geometry'](left),ns['geometry'](right))[0]
left=pair(-3,0);right=pair(3,0);assert not ns['interval_pair'](0,1,left,right,ns['geometry'](left),ns['geometry'](right))[0]
# Both endpoint rods clear the plane; the intermediate rotation penetrates it.
rod=cube*np.array([3.,.2,.2]);ns=dict(np=np,Rotation=Rotation,ConvexHull=ConvexHull,local=[rod],radii=[np.linalg.norm(rod,axis=1).max()],corners=cube,TOL=.001,MAX_DEPTH=12,clearance=lambda v:float(v[:,1].min()));functions('level-editor/refinement/croisement02/audit_log_continuous_bank_oct20.py',{'check'},ns)
center=np.array([0.,2.,0.]);assert ns['check'](0,np.eye(3),center,np.eye(3),center)[0]
assert not ns['check'](0,np.eye(3),center,Rotation.from_euler('z',180,degrees=True).as_matrix(),center)[0]
print('Continuous certificates reject crossing bodies and intermediate terrain penetration despite clear endpoint poses.')
