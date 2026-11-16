"""Replace only the exposed smooth crown fronts with irregular small foliage patches."""
from pathlib import Path
import hashlib
import io
import json
import math
import struct
import sys

import numpy as np
from PIL import Image
from scipy.spatial import Delaunay
from build_border_shells import CONFIGS,S,C

WT=Path(__file__).resolve().parents[4]
B=WT/'level-editor/work/active/croisement03/recovery-oct12-v1'
O=B/'border-crowns50-53-63-oct26-v1'
sys.path.insert(0,str(B/'mission-families-oct23-v2/tools'))
import glbio


def main():
    fine='--fine' in sys.argv
    out=O/('patch-front-candidate-v9' if fine else 'patch-front-candidate-v8');out.mkdir(exist_ok=False);reports=[]
    for mid,cfg in CONFIGS.items():
        src=O/f'volume-candidate-v7/border-mask{mid}.glb'
        d,buf=glbio.load(src);binary=bytearray(buf)
        original_hidden=json.dumps(d['meshes'][0]['primitives'][1],sort_keys=True)
        rgba=np.array(Image.open(io.BytesIO(glbio.view_bytes(d,buf,d['images'][0]['bufferView']))).convert('RGBA'))
        owned=np.array(Image.open(O/f'source-proposal-v1/mask{mid}-owned-source.png'))
        # The inferred overlap is retained in the unchanged internal foliage.
        # The new observed front owns only its unique native source pixels.
        rgba[20:220,40:490,3]=owned[...,3]
        alpha=rgba[...,3]>0
        rng=np.random.default_rng(8000+mid);cx,cy,rx,ry,rd,zc=cfg;dc=(zc+cy*C)/S
        ax,ay,bx,by=80,740,600,1200;step=6 if fine else 10
        points=[]
        for y in range(ay,by+1,step):
            for x in range(ax,bx+1,step):
                jitter=rng.uniform(-step*.35,step*.35,2) if ax<x<bx and ay<y<by else [0,0]
                points.append([x+jitter[0],y+jitter[1]])
        points=np.asarray(points);triangles=Delaunay(points).simplices
        positions=[];uv=[];faces=[]
        for ids in triangles:
            p=points[ids];lo=np.floor(p.min(0)-[ax,ay]).astype(int);hi=np.ceil(p.max(0)-[ax,ay]).astype(int)
            lo=np.maximum(lo,0);hi=np.minimum(hi,[520,460])
            if not alpha[lo[1]:hi[1],lo[0]:hi[0]].any():continue
            # A conservative lower bound keeps all new source patches ahead
            # of the unchanged internal foliage, across the entire triangle.
            xmin,ymin=p.min(0);xmax,ymax=p.max(0)
            dx=max(xmin-cx,0,cx-xmax);dy=max(ymin-cy,0,cy-ymax)
            previous_max=dc+rd*math.sqrt(max(.06,1-(dx/rx)**2-(dy/ry)**2))
            slopes=rng.uniform(-.65,.65,2)
            offsets=(p-p.mean(0))@slopes
            dep=previous_max+2+rng.uniform(0,4 if fine else 10)+offsets-offsets.min()
            index=len(positions)
            for (x,y),depth in zip(p,dep):
                positions.append([x,-y*C+depth*S,y*S+depth*C])
                uv.append([(x-ax)/520,(y-ay)/460])
            faces.append([index,index+1,index+2])
        def append(data):
            while len(binary)%4:binary.append(0)
            i=len(d['bufferViews']);d['bufferViews'].append({'buffer':0,'byteOffset':len(binary),'byteLength':len(data)})
            binary.extend(data);return i
        def accessor(array,kind):
            a=np.asarray(array,dtype='<u4' if kind=='SCALAR' else '<f4')
            row={'bufferView':append(a.tobytes()),'componentType':5125 if kind=='SCALAR' else 5126,'count':len(a),'type':kind}
            if kind=='VEC3':row.update(min=a.min(0).tolist(),max=a.max(0).tolist())
            i=len(d['accessors']);d['accessors'].append(row);return i
        prim=d['meshes'][0]['primitives'][0]
        prim['attributes']={'POSITION':accessor(positions,'VEC3'),'TEXCOORD_0':accessor(uv,'VEC2')}
        prim['indices']=accessor(np.array(faces).ravel(),'SCALAR')
        encoded=io.BytesIO();Image.fromarray(rgba).save(encoded,format='PNG')
        d['images'][0]['bufferView']=append(encoded.getvalue())
        while len(binary)%4:binary.append(0)
        d['buffers'][0]['byteLength']=len(binary)
        raw=json.dumps(d,separators=(',',':')).encode();raw+=b' '*(-len(raw)%4)
        target=out/f'border-mask{mid}.glb'
        target.write_bytes(struct.pack('<4sII',b'glTF',2,28+len(raw)+len(binary))+struct.pack('<II',len(raw),0x4e4f534a)+raw+struct.pack('<II',len(binary),0x004e4942)+binary)
        assert json.dumps(d['meshes'][0]['primitives'][1],sort_keys=True)==original_hidden
        assert bytes(binary[:len(buf)])==buf
        reports.append({'mask':mid,'source_sha256':hashlib.sha256(src.read_bytes()).hexdigest(),'model_sha256':hashlib.sha256(target.read_bytes()).hexdigest(),
            'front_patch_count':len(faces),'hidden_geometry_and_material_byte_preserved':True,
            'scope':'Only front geometry and front alpha ownership changed; inferred overlap remains covered by unchanged internal foliage. Native source pixels still require independent raster verification.'})
    (out/'report.json').write_text(json.dumps({'status':'PRIVATE_FOCUSED_FRONT_CORRECTION','rows':reports},indent=2)+'\n')
    print(json.dumps(reports,indent=2))


if __name__=='__main__':main()
