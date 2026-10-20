"""Test a persistent long-log identity for the foreshortened bank-edge fragment."""
from pathlib import Path
import json
import numpy as np
from scipy.spatial.transform import Rotation
from scipy.spatial import ConvexHull
D=Path('level-editor/work/active/croisement02/log-trap-completion-oct13-v1');O=D/'eighteen-terminal-bank-span-identity-oct20-v1';O.mkdir(exist_ok=False);m=json.loads((D/'eighteen-terminal-hidden-seed-oct20-v1/fit.json').read_text());poses=m['poses'];S=np.sin(np.deg2rad(35));C=np.cos(np.deg2rad(35));P=np.array([[1,0,0],[0,-C,S]]);ray=np.array([0,S,C])
def principal(v):
 v=np.asarray(v);_,_,axes=np.linalg.svd(v-v.mean(0),full_matrices=False);a=axes[0];return a if a[0]>=0 else -a
old1=np.array(poses[1]['vertices']);old3=np.array(poses[3]['vertices']);axis1=principal(old1);axis3=principal(old3);length1=np.ptp(old1@axis1);length3=np.ptp(old3@axis3);projected=P@axis1*(length1/length3);new_axis=P.T@projected+ray*np.sqrt(1-projected@projected)
def transfer(index,target_center,target_axis):
 q=poses[index];v=np.array(q['vertices']);a=principal(v);rot=Rotation.align_vectors([target_axis],[a])[0].as_matrix();center=np.array(target_center);new=(v-np.array(q['center']))@rot.T+center
 return dict(q,center=center.tolist(),rotation=(rot@np.array(q['rotation'])).tolist(),vertices=new.tolist(),triangles=ConvexHull(new).simplices.tolist(),identity_inference='Long piece3 owns foreshortened bank fragment; medium piece1 inferred behind tree. Requires source/contact review.')
new1=transfer(1,poses[3]['center'],axis3);new3=transfer(3,poses[1]['center'],new_axis);poses[1]=new1;poses[3]=new3
(O/'fit.json').write_text(json.dumps({'status':'PRIVATE_IDENTITY_SWAP_HYPOTHESIS','poses':poses,'source_axis_projection_error':float(np.linalg.norm(P@new_axis*length3-P@axis1*length1)),'limits':['Exact original eighteen solids retained rigidly.','The fragment-to-piece correspondence is inferred, not established native identity.','Bank contact, source visibility and collision checks required.']},indent=2)+'\n');print('long bank axis',new_axis,'old/new lengths',length1,length3)
