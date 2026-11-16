"""Break regular rear foliage bands without changing observed fronts or source projection."""
from pathlib import Path
import hashlib
import json
import struct
import sys
import numpy as np
from build_border_shells import CONFIGS,S,C

WT=Path(__file__).resolve().parents[4]
B=WT/'level-editor/work/active/croisement03/recovery-oct12-v1'
O=B/'border-crowns50-53-63-oct26-v1'
sys.path.insert(0,str(B/'mission-families-oct23-v2/tools'))
import glbio


def main():
    out=O/'scattered-depth-candidate-v10';out.mkdir(exist_ok=False);rows=[]
    for mid,cfg in CONFIGS.items():
        src=O/f'patch-front-candidate-v9/border-mask{mid}.glb';d,b=glbio.load(src)
        binary=bytearray(b);front=json.dumps(d['meshes'][0]['primitives'][0],sort_keys=True)
        prim=d['meshes'][0]['primitives'][1];positions=glbio.accessor(d,b,prim['attributes']['POSITION']).astype(float)
        before=positions.copy();indices=glbio.accessor(d,b,prim['indices']).reshape(-1,6)
        rng=np.random.default_rng(10000+mid);cx,cy,rx,ry,rd,_=cfg;deltas=[]
        for row in indices:
            ids=np.unique(row);assert len(ids)==4
            q=positions[ids].mean(0);x=q[0];y=q[2]*S-q[1]*C
            radius=rd*np.sqrt(max(.06,1-((x-cx)/rx)**2-((y-cy)/ry)**2))
            delta=-rng.uniform(0,.25*radius)
            positions[ids]+=np.array([0,S,C])*delta;deltas.append(float(delta))
        a=positions.astype('<f4')
        while len(binary)%4:binary.append(0)
        bv=len(d['bufferViews']);d['bufferViews'].append({'buffer':0,'byteOffset':len(binary),'byteLength':a.nbytes});binary.extend(a.tobytes())
        ai=len(d['accessors']);d['accessors'].append({'bufferView':bv,'componentType':5126,'count':len(a),'type':'VEC3','min':a.min(0).tolist(),'max':a.max(0).tolist()});prim['attributes']['POSITION']=ai
        d['buffers'][0]['byteLength']=len(binary);raw=json.dumps(d,separators=(',',':')).encode();raw+=b' '*(-len(raw)%4)
        target=out/f'border-mask{mid}.glb';target.write_bytes(struct.pack('<4sII',b'glTF',2,28+len(raw)+len(binary))+struct.pack('<II',len(raw),0x4e4f534a)+raw+struct.pack('<II',len(binary),0x004e4942)+binary)
        assert json.dumps(d['meshes'][0]['primitives'][0],sort_keys=True)==front
        assert bytes(binary[:len(b)])==b
        rows.append({'mask':mid,'source_sha256':hashlib.sha256(src.read_bytes()).hexdigest(),'model_sha256':hashlib.sha256(target.read_bytes()).hexdigest(),
                     'front_geometry_material_bytes_preserved':True,'internal_patch_count':len(deltas),'camera_depth_shift_range':[min(deltas),max(deltas)],
                     'max_native_y_float32_drift':float(np.max(np.abs((a[:,2]*S-a[:,1]*C)-(before[:,2]*S-before[:,1]*C))))})
    (out/'report.json').write_text(json.dumps({'status':'PRIVATE_INTERNAL_DEPTH_DECORRELATION','rows':rows,'scope':'All internal patch shifts point away from the native camera. Original front geometry, source/opacity images, UVs and off-map domains are unchanged. Raster/native and oblique review still required.'},indent=2)+'\n');print(json.dumps(rows,indent=2))


if __name__=='__main__':main()
