"""Source annotation and orthographic geometry diagrams for the private sprig."""
from pathlib import Path
import json,sys
import numpy as np
from PIL import Image
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.collections import PolyCollection
ROOT=Path(__file__).resolve().parents[4]
OUT=ROOT/(sys.argv[1] if len(sys.argv)>1 else 'level-editor/work/active/croisement02/connected-sprig-prototype-v1')
a=np.load(OUT/'solid-mesh.npz');v=a['art_depth_vertices'];t=a['triangles'];report=json.loads((OUT/'topology-and-interpretation.json').read_text())
fig,axs=plt.subplots(1,2,figsize=(12,6))
source=ROOT/'level-editor/work/active/croisement02/temporal-v3-diagnostic-input/input/independent-native-windows/frame-00-source-window.png'
for ax in axs:
 ax.set_facecolor('#585858');ax.imshow(Image.open(source),extent=[490,526,40,9],interpolation='nearest');ax.set_xlim(494,518);ax.set_ylim(31,13);ax.set_aspect('equal');ax.set_xlabel('Original art X');ax.set_ylabel('Original art Y')
axs[0].set_title('Observed source artwork, frame 0')
axs[1].set_title('Inferred attachment and lobe axes')
for item in report['controls']:
 p=np.array([item['start'],item['end']]);axs[1].plot(p[:,0],p[:,1],color='cyan' if 'foliage'not in item['name'] else 'magenta',lw=1.2)
axs[1].annotate('Inferred attachment',(498.5,21),(494.5,29),color='white',arrowprops=dict(arrowstyle='->',color='white'))
axs[1].annotate('Upper leafy tip',(507.5,17.5),(507,14),color='white',arrowprops=dict(arrowstyle='->',color='white'))
axs[1].annotate('Lower leafy sprig',(511,25),(509,30),color='white',arrowprops=dict(arrowstyle='->',color='white'))
fig.tight_layout();fig.savefig(OUT/'source-interpretation.png',dpi=150);plt.close(fig)
fig,axs=plt.subplots(2,2,figsize=(10,10));center=v.mean(0);local=v-center
for ax,(yaw,pitch,title)in zip(axs.flat,[(0,0,'Original camera / art view'),(.7,.35,'Right oblique'),(1.57,0,'Side / depth'),(2.4,-.4,'Rear underside')]):
 cy,sy=np.cos(yaw),np.sin(yaw);cp,sp=np.cos(pitch),np.sin(pitch)
 R=np.array([[cy,0,sy],[sp*sy,cp,-sp*cy],[-cp*sy,sp,cp*cy]])
 p=local@R.T;tri=p[t];normal=np.cross(tri[:,1]-tri[:,0],tri[:,2]-tri[:,0]);normal/=np.linalg.norm(normal,axis=1)[:,None]
 light=np.array([-.3,-.5,1]);light/=np.linalg.norm(light);shade=.35+.65*np.maximum(0,normal@light);colors=np.c_[.62*shade,.72*shade,.4*shade,np.ones(len(shade))]
 order=np.argsort(tri[:,:,2].mean(1));ax.add_collection(PolyCollection(tri[order,:,:2],facecolors=colors[order],edgecolors='none',rasterized=True));ax.autoscale();ax.set_aspect('equal');ax.invert_yaxis();ax.axis('off');ax.set_title(title)
fig.suptitle('Connected solid prototype • orthographic CPU geometry diagrams • materials not applied');fig.tight_layout();fig.savefig(OUT/'focused-solid-review.png',dpi=160);plt.close(fig)
