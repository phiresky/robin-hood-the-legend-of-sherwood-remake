"""Read pinned cart meshes into a source-camera solid diagnostic without changing assets."""
import hashlib,json,math,struct
from pathlib import Path
import numpy as np
from PIL import Image,ImageDraw
ROOT=Path(__file__).resolve().parents[3]
OUT=ROOT/'level-editor/work/active/croisement02/cart-motion-completion-oct13-v1'
LIB=ROOT/'level-editor/library'
SIN,COS=math.sin(math.radians(35)),math.cos(math.radians(35))

def load(binding):
    p=LIB/binding['model'];data=p.read_bytes();assert hashlib.sha256(data).hexdigest()==binding['model_sha256'];n=struct.unpack_from('<I',data,12)[0];g=json.loads(data[20:20+n]);binary=data[28+n:];out=[]
    def acc(i):
        a=g['accessors'][i];v=g['bufferViews'][a['bufferView']];dt={5126:'<f4',5125:'<u4',5123:'<u2',5121:'u1'}[a['componentType']];width={'SCALAR':1,'VEC2':2,'VEC3':3,'VEC4':4}[a['type']];offset=v.get('byteOffset',0)+a.get('byteOffset',0);size=np.dtype(dt).itemsize
        return np.ndarray((a['count'],width),dtype=dt,buffer=binary,offset=offset,strides=(v.get('byteStride',width*size),size)).copy()
    def visit(i,parent):
        n=g['nodes'][i];m=np.eye(4)
        if 'matrix'in n:m=np.array(n['matrix']).reshape(4,4).T
        else:
            x,y,z,w=n.get('rotation',[0,0,0,1]);m[:3,:3]=[[1-2*(y*y+z*z),2*(x*y-z*w),2*(x*z+y*w)],[2*(x*y+z*w),1-2*(x*x+z*z),2*(y*z-x*w)],[2*(x*z-y*w),2*(y*z+x*w),1-2*(x*x+y*y)]];m[:3,:3]=m[:3,:3]@np.diag(n.get('scale',[1,1,1]));m[:3,3]=n.get('translation',[0,0,0])
        m=parent@m
        if 'mesh'in n:
            node_vertices=[];node_faces=[];vertex_offset=0
            for primitive in g['meshes'][n['mesh']]['primitives']:
                assert primitive.get('mode',4)==4
                v=acc(primitive['attributes']['POSITION']);v=(np.c_[v,np.ones(len(v))]@m.T)[:,:3]+binding['position'];f=acc(primitive['indices']).reshape(-1,3);node_vertices.append(v);node_faces.append(f+vertex_offset);vertex_offset+=len(v)
            out.append((n.get('name',str(i)),np.concatenate(node_vertices),np.concatenate(node_faces)))
        for j in n.get('children',[]):visit(j,m)
    for i in g['scenes'][g.get('scene',0)]['nodes']:visit(i,np.eye(4))
    return out

def main():
    scopes=json.loads((OUT/'inputs/cart-scoped-inputs.json').read_text())['rows'];report=[]
    for row in [scopes[0],scopes[2]]:
        for phase in ['initial','applied']:
            bindings=row['family']['physical'][phase]
            if not isinstance(bindings,list):continue
            objects=[item for b in bindings for item in load(b)];projected=[np.c_[v[:,0],v[:,2]*SIN-v[:,1]*COS] for _,v,_ in objects];allp=np.concatenate(projected);lo=np.floor(allp.min(0)-10);hi=np.ceil(allp.max(0)+10);scale=3;image=Image.new('RGB',tuple(((hi-lo)*scale).astype(int)),(15,25,43));draw=ImageDraw.Draw(image);faces=[];rows=[]
            for k,((name,v,f),p)in enumerate(zip(objects,projected)):
                color=(110+(k*43)%120,105+(k*31)%110,100+(k*71)%130)
                depth=v[:,2]*COS+v[:,1]*SIN
                for face in f:faces.append((depth[face].mean(),[tuple(q) for q in ((p[face]-lo)*scale)],color))
                rows.append(dict(name=name,vertices=len(v),triangles=len(f),screen_bounds=[*p.min(0).tolist(),*p.max(0).tolist()],world_bounds=[*v.min(0).tolist(),*v.max(0).tolist()]))
            for _,points,color in sorted(faces,key=lambda f:f[0]):draw.polygon(points,fill=color)
            family=row['family']['id'];image.save(OUT/family/f'{phase}-pinned-solid-diagnostic.png');report.append(dict(family=family,phase=phase,screen_origin=lo.tolist(),objects=rows))
    (OUT/'pinned-geometry-survey.json').write_text(json.dumps(dict(status='Source-camera triangle-sort diagnostic; not final render/contact proof',records=report),indent=2)+'\n')
if __name__=='__main__':main()
