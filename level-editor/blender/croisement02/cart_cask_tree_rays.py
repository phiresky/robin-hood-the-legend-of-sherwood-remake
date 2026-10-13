"""Ray-qualify staged tree context at native suspension-line screen coordinates."""
import hashlib,io,json,math,struct
from pathlib import Path
import numpy as np
from PIL import Image
from scipy.spatial.transform import Rotation
from cart_motion_glb_survey import OUT,SIN,COS
BASE=OUT/'cask-tree-context-v1'

def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()

def primitives(asset):
    path=BASE/'library'/asset['source']['model'];raw=path.read_bytes();n=struct.unpack_from('<I',raw,12)[0];g=json.loads(raw[20:20+n]);buffers=[]
    for b in g['buffers']:
        buffers.append((path.parent/b['uri']).read_bytes()if 'uri'in b else raw[28+n:])
        assert len(buffers[-1])>=b['byteLength']
    def acc(i):
        a=g['accessors'][i];assert not a.get('sparse');v=g['bufferViews'][a['bufferView']];dt={5126:'<f4',5125:'<u4',5123:'<u2',5121:'u1'}[a['componentType']];width={'SCALAR':1,'VEC2':2,'VEC3':3,'VEC4':4}[a['type']];offset=v.get('byteOffset',0)+a.get('byteOffset',0);size=np.dtype(dt).itemsize
        result=np.ndarray((a['count'],width),dtype=dt,buffer=buffers[v['buffer']],offset=offset,strides=(v.get('byteStride',width*size),size))
        if a.get('normalized'):result=result.astype(float)/np.iinfo(np.dtype(dt)).max
        return result
    images={}
    def texture(i):
        tex=g['textures'][i];assert not tex.get('extensions');index=tex['source']
        if index not in images:
            im=g['images'][index];view=g['bufferViews'][im['bufferView']];start=view.get('byteOffset',0);images[index]=np.array(Image.open(io.BytesIO(buffers[view['buffer']][start:start+view['byteLength']])).convert('RGBA'))
        sampler=g['samplers'][tex['sampler']]if 'sampler'in tex else {}
        return images[index],sampler
    t=asset['placement']['transform'];assert t['rot_deg']==0
    placement=np.array([t['dx'],t['dz']/COS,t['dy']/SIN]);origin=asset['descriptor_origin'];assert np.allclose(placement,[origin[0],origin[2],-origin[1]])
    def visit(index,parent):
        node=g['nodes'][index];m=np.eye(4)
        if 'matrix'in node:m=np.array(node['matrix']).reshape(4,4).T
        else:m[:3,:3]=Rotation.from_quat(node.get('rotation',[0,0,0,1])).as_matrix()@np.diag(node.get('scale',[1,1,1]));m[:3,3]=node.get('translation',[0,0,0])
        m=parent@m
        if 'mesh'in node:
            for p in g['meshes'][node['mesh']]['primitives']:
                assert p.get('mode',4)==4;v=acc(p['attributes']['POSITION']);v=v@m[:3,:3].T+m[:3,3]+placement;f=acc(p['indices']).reshape(-1,3);screen=np.c_[v[:,0],v[:,2]*SIN-v[:,1]*COS];tri=screen[f]
                keep=(tri[:,:,0].min(1)<=1200)&(tri[:,:,0].max(1)>=1170)&(tri[:,:,1].min(1)<=835)&(tri[:,:,1].max(1)>=450)
                f=f[keep];tri=tri[keep]
                if not len(f):continue
                material=g['materials'][p['material']];mode=material.get('alphaMode','OPAQUE');assert mode in ['OPAQUE','MASK']
                texinfo=material.get('pbrMetallicRoughness',{}).get('baseColorTexture');uv=None;im=None;sampler={};color=None
                if mode=='MASK':
                    assert texinfo and not texinfo.get('extensions');uv=acc(p['attributes'][f"TEXCOORD_{texinfo.get('texCoord',0)}"])[f];im,sampler=texture(texinfo['index'])
                    if 'COLOR_0'in p['attributes']:
                        colors=acc(p['attributes']['COLOR_0'])
                        if colors.shape[1]==4:color=colors[f,3]
                yield dict(asset=asset['source']['id'],node=node.get('name',str(index)),tri=tri,world=v[f],uv=uv,image=im,sampler=sampler,color=color,material=material)
        for child in node.get('children',[]):yield from visit(child,m)
    for index in g['scenes'][g.get('scene',0)]['nodes']:yield from visit(index,np.eye(4))

def hits(parts,point):
    result=[]
    for p in parts:
        if '_screen_min'not in p:p['_screen_min']=p['tri'].min(1);p['_screen_max']=p['tri'].max(1)
        selected=np.nonzero(np.all(p['_screen_min']<=np.array(point)+1e-6,axis=1)&np.all(p['_screen_max']>=np.array(point)-1e-6,axis=1))[0]
        if not len(selected):continue
        tri=p['tri'][selected];a=tri[:,0];b=tri[:,1]-a;c=tri[:,2]-a;q=np.array(point)-a;det=b[:,0]*c[:,1]-b[:,1]*c[:,0];valid=abs(det)>1e-10
        if not p['material'].get('doubleSided',False):valid&=det<0
        u=np.divide(q[:,0]*c[:,1]-q[:,1]*c[:,0],det,out=np.zeros_like(det),where=valid);v=np.divide(b[:,0]*q[:,1]-b[:,1]*q[:,0],det,out=np.zeros_like(det),where=valid);valid&=(u>=-1e-6)&(v>=-1e-6)&(u+v<=1+1e-6)
        for local_i in np.nonzero(valid)[0]:
            i=int(selected[local_i]);weights=np.array([1-u[local_i]-v[local_i],u[local_i],v[local_i]]);alpha=1.;sampled_rgba=None
            if p['image']is not None:
                uv=weights@p['uv'][i];im=p['image'];coords=[]
                for value,size,wrap in zip(uv,[im.shape[1],im.shape[0]],[p['sampler'].get('wrapS',10497),p['sampler'].get('wrapT',10497)]):
                    if wrap==10497:value%=1
                    elif wrap==33071:value=np.clip(value,0,1)
                    else:raise ValueError('Unsupported texture wrapping')
                    coords.append(min(size-1,int(value*size)))
                sampled_rgba=im[coords[1],coords[0]].tolist();alpha=im[coords[1],coords[0],3]/255*p['material'].get('pbrMetallicRoughness',{}).get('baseColorFactor',[1,1,1,1])[3]
                if p['color']is not None:alpha*=weights@p['color'][i]
                if alpha<p['material'].get('alphaCutoff',.5):continue
            world=weights@p['world'][i];result.append(dict(asset=p['asset'],node=p['node'],world=world.tolist(),camera_depth=float(world@[0,SIN,COS]),alpha=float(alpha),sampled_rgba=sampled_rgba,observed=p['material'].get('extras',{}).get('foliage_observed')))
    return sorted(result,key=lambda r:-r['camera_depth'])

def main():
    context=json.loads((BASE/'context.json').read_text())
    for path,h in context['files'].items():assert sha(BASE/path)==h,path
    parts=[p for a in context['assets']for p in primitives(a)]
    rope=json.loads((OUT/'south-cart/cask-handoff-source-v1/visible-rope-starts.json').read_text())['samples'];rows=[]
    for r in rope:
        found=hits(parts,r['visible_line_start']);rows.append(dict(**r,first_hit=found[0]if found else None,wood_hits=[h for h in found if 'wood'in h['node'].lower()]))
    grid=[]
    for x in [1180,1184,1188,1192]:
        for y in range(450,756,5):
            found=hits(parts,[x,y]);wood=[h for h in found if 'wood'in h['node'].lower()]
            if wood:grid.append(dict(screen=[x,y],first_hit=found[0],wood_hits=wood))
    dest=OUT/'south-cart/cask-tree-ray-audit-v1';dest.mkdir(exist_ok=True);(dest/'rays.json').write_text(json.dumps(dict(status='Geometric tree intersections; not rope anchor approval',context_sha256=sha(BASE/'context.json'),triangles_in_corridor=sum(len(p['tri'])for p in parts),visible_line_starts=rows,wood_corridor=grid,limits=['Texture mask sampled nearest; filtered edge coverage needs production-render confirmation.','Tree intersection alone does not prove suspension ownership or hidden rope routing.','Line-start coordinates are visible source limits, not fixed anchor constraints.']),indent=2)+'\n');print(json.dumps({'triangles':sum(len(p['tri'])for p in parts),'line_start_first_hits':[(r['native_frame'],r['first_hit']['asset']if r['first_hit']else None)for r in rows],'wood_corridor_samples':len(grid)}))
if __name__=='__main__':main()
