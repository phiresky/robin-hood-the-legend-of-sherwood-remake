"""Private deep border-crown shell hypothesis; observed RGB and inferred leaves remain distinct."""
from pathlib import Path
import hashlib
import io
import json
import math
import struct
import sys

import numpy as np
from PIL import Image

WT = Path(__file__).resolve().parents[4]
B = WT / 'level-editor/work/active/croisement03/recovery-oct12-v1'
O = B / 'border-crowns50-53-63-oct26-v1'
S, C = math.sin(math.radians(35)), math.cos(math.radians(35))
CONFIGS={50:[344,950,160,155,190,240],53:[430,982,145,155,185,255],63:[207,982,95,105,120,220]}


def model(mid, cfg, out, clustered=False, volume=False, safe=False, smooth=False, complete=False, scoped=False):
    cx, cy, rx, ry, rd, zcenter = cfg
    atlas_box = [80,740,600,1200]
    ax, ay, bx, by = atlas_box
    yy, xx = np.mgrid[ay:by, ax:bx]
    source = np.array(Image.open(O / f'source-proposal-v1/mask{mid}-owned-source.png'))
    alpha = np.zeros((by-ay,bx-ax), np.uint8)
    known = np.zeros((*alpha.shape,4), np.uint8)
    known[760-ay:960-ay,120-ax:570-ax] = source
    alpha[:] = known[...,3]
    if complete:
        full_native=np.array(Image.open(O/f'source-proposal-v1/mask{mid}-full-domain.png'))
        alpha[760-ay:960-ay,120-ax:570-ax]=full_native
    # No source art exists below the map. Continue the crown with explicitly
    # inferred leaf gaps and uneven edge, leaving its appearance neutral gray.
    radial = ((xx+.5-cx)/rx)**2 + ((yy+.5-cy)/ry)**2
    noise = np.sin(xx*.71+yy*.39)*np.sin(xx*.29-yy*.83)
    inferred = (yy>=960) & (radial < 1+.08*np.sin(xx*.11)) & (noise>-.52)
    if clustered:
        # An explicitly inferred continuation uses irregular leaf gaps sampled
        # from this crown's own native mask, with low-frequency displacement.
        full=np.array(Image.open(O/f'source-proposal-v1/mask{mid}-full-domain.png'))>0
        blend=np.clip((yy-960)/16,0,1) if complete else 1
        sample_x=np.floor(xx-120+5*np.sin(yy*.047)*blend).astype(int)
        sample_y=np.floor(959-(yy-960)*.85-760+4*np.sin(xx*.043)*blend).astype(int)
        valid=(sample_x>=0)&(sample_x<450)&(sample_y>=0)&(sample_y<200)
        sampled=full[np.clip(sample_y,0,199),np.clip(sample_x,0,449)]
        inferred=(yy>=960)&valid&sampled&(radial<1.06)
    alpha[inferred] = 255
    front = np.full_like(known, 127); front[...,3] = alpha
    observed = known[...,3] > 0
    front[observed] = known[observed]
    back = np.full_like(front,127); back[...,3] = alpha
    pos=[]; uv=[]; tris=[[],[]]
    nlat,nlon=32,64
    depcenter=(zcenter+cy*C)/S
    for j in range(nlat+1):
        theta=math.pi*j/nlat
        for i in range(nlon+1):
            phi=2*math.pi*i/nlon
            sx=math.sin(theta)*math.cos(phi)
            sy=math.cos(theta)
            sd=math.sin(theta)*math.sin(phi)
            # Broad gentle lobes, not the shallow extruded reference depth.
            lobe=1+.055*math.sin(3*phi)*math.sin(theta)**2+.035*math.cos(5*theta)
            x=cx+rx*sx*lobe; y=cy+ry*sy*lobe; dep=depcenter+rd*sd*lobe
            # glTF Y-up; native screen y = Z*sin35 - Y*cos35.
            pos.append([x, -y*C+dep*S, y*S+dep*C])
            uv.append([(x-ax)/(bx-ax),(y-ay)/(by-ay)])
    for j in range(nlat):
        for i in range(nlon):
            a=j*(nlon+1)+i; b=a+1; c=a+nlon+1; d=c+1
            group=0 if math.sin(2*math.pi*(i+.5)/nlon)>0 else 1
            if j:tris[group].append([a,c,b])
            if j<nlat-1:tris[group].append([b,c,d])
    if clustered:
        pos=[];uv=[];tris=[[],[]]
        rng=np.random.default_rng(mid)
        size=8 if smooth else 12
        fore_masks={m:np.array(Image.open(O/f'source-proposal-v1/mask{m}-full-domain.png'))>0 for m in (53,63)} if complete and mid==50 else {}
        def foreground_limit(gx,gy):
            result=float('inf')
            for fm,domain in fore_masks.items():
                xa,xb=max(0,gx-120),min(450,gx+size-120)
                ya,yb=max(0,gy-760),min(200,gy+size-760)
                if xa>=xb or ya>=yb or not domain[ya:yb,xa:xb].any():continue
                fx,fy,frx,fry,frd,fz=CONFIGS[fm]
                fdep=(fz+fy*C)/S
                result=min(result,min(fdep+frd*math.sqrt(max(.06,1-((qx-fx)/frx)**2-((qy-fy)/fry)**2))-2 for qx in (gx,gx+size) for qy in (gy,gy+size)))
            return result
        for gy in range(ay,by,size):
            for gx in range(ax,bx,size):
                mx,my=gx+size/2,gy+size/2
                if not alpha[gy-ay:min(gy-ay+size,by-ay),gx-ax:min(gx-ax+size,bx-ax)].any():continue
                normalized=((mx-cx)/rx)**2+((my-cy)/ry)**2
                radius=rd*math.sqrt(max(.06,1-normalized))
                front_limit=foreground_limit(gx,gy)
                fractions=np.linspace(1,-1,9) if volume else (1,.35,-.35,-1)
                for layer,fraction in enumerate(fractions):
                    index=len(pos)
                    slope=1.2 if smooth else 2.5 if volume else .35
                    slopes=rng.uniform(-slope,slope,2) if layer else np.zeros(2)
                    depth=depcenter+radius*fraction
                    jitter=rng.uniform(-size*.4,size*.4,2) if volume and layer else np.zeros(2)
                    patch_limit=float('inf')
                    if safe and layer:
                        qxs=[ax+(math.floor((gx+jitter[0]+delta-ax)/size)+.5)*size for delta in (0,size)]
                        qys=[ay+(math.floor((gy+jitter[1]+delta-ay)/size)+.5)*size for delta in (0,size)]
                        if smooth:
                            qxs=[qxs[0]-size/2,qxs[-1]+size/2]
                            qys=[qys[0]-size/2,qys[-1]+size/2]
                        patch_limit=min(depcenter+rd*math.sqrt(max(.06,1-((qx-cx)/rx)**2-((qy-cy)/ry)**2))-1 for qx in qxs for qy in qys)
                        if scoped:
                            cell_x=[ax+math.floor((gx+jitter[0]+delta-ax)/size)*size for delta in (0,size)]
                            cell_y=[ay+math.floor((gy+jitter[1]+delta-ay)/size)*size for delta in (0,size)]
                            patch_limit=min(patch_limit,min(foreground_limit(qx,qy)-1 for qx in cell_x for qy in cell_y))
                    for x,y in ((gx,gy),(gx+size,gy),(gx+size,gy+size),(gx,gy+size)):
                        x+=jitter[0];y+=jitter[1]
                        dep=depth+slopes[0]*(x-mx)+slopes[1]*(y-my)
                        if smooth and layer==0:
                            dep=depcenter+rd*math.sqrt(max(.06,1-((x-cx)/rx)**2-((y-cy)/ry)**2))
                        dep=min(dep,front_limit-(1 if layer else 0))
                        if volume and layer:
                            qx=ax+(math.floor((x-ax)/size)+.5)*size
                            qy=ay+(math.floor((y-ay)/size)+.5)*size
                            limit=depcenter+rd*math.sqrt(max(.06,1-((qx-cx)/rx)**2-((qy-cy)/ry)**2))-1
                            dep=min(dep,limit,patch_limit)
                        pos.append([x,-y*C+dep*S,y*S+dep*C])
                        uv.append([(x-ax)/(bx-ax),(y-ay)/(by-ay)])
                    material=0 if layer==0 else 1
                    tris[material].extend([[index,index+2,index+1],[index,index+3,index+2]])
    doc={'asset':{'version':'2.0','generator':'private border crown hypothesis'},'scene':0,
         'scenes':[{'nodes':[0]}],'nodes':[{'name':f'foliage-border-mask{mid}','mesh':0}],
         'meshes':[{'name':f'foliage-border-mask{mid}','primitives':[]}],
         'buffers':[{'byteLength':0}],'bufferViews':[],'accessors':[],
         'images':[],'textures':[],'samplers':[{'magFilter':9728,'minFilter':9728,'wrapS':33071,'wrapT':33071}],
         'materials':[],'extensionsUsed':['KHR_materials_unlit']}
    binary=bytearray()
    def view(data):
        while len(binary)%4:binary.append(0)
        index=len(doc['bufferViews']);doc['bufferViews'].append({'buffer':0,'byteOffset':len(binary),'byteLength':len(data)})
        binary.extend(data);return index
    def accessor(array,kind):
        array=np.asarray(array,dtype='<u4' if kind=='SCALAR' else '<f4')
        entry={'bufferView':view(array.tobytes()),'componentType':5125 if kind=='SCALAR' else 5126,'count':len(array),'type':kind}
        if kind=='VEC3':entry.update(min=array.min(0).tolist(),max=array.max(0).tolist())
        index=len(doc['accessors']);doc['accessors'].append(entry);return index
    pa=accessor(pos,'VEC3');ua=accessor(uv,'VEC2')
    for k,image in enumerate((front,back)):
        raw=io.BytesIO();Image.fromarray(image).save(raw,format='PNG')
        doc['images'].append({'bufferView':view(raw.getvalue()),'mimeType':'image/png'})
        doc['textures'].append({'source':k,'sampler':0})
        doc['materials'].append({'name':'native-front-and-inferred-continuation' if k==0 else 'inferred-rear',
            'extensions':{'KHR_materials_unlit':{}},'alphaMode':'MASK','alphaCutoff':.5,'doubleSided':True,
            'pbrMetallicRoughness':{'baseColorTexture':{'index':k},'metallicFactor':0,'roughnessFactor':1}})
        doc['meshes'][0]['primitives'].append({'attributes':{'POSITION':pa,'TEXCOORD_0':ua},
            'indices':accessor(np.asarray(tris[k]).ravel(),'SCALAR'),'material':k})
    while len(binary)%4:binary.append(0)
    doc['buffers'][0]['byteLength']=len(binary)
    raw=json.dumps(doc,separators=(',',':')).encode();raw+=b' '*(-len(raw)%4)
    path=out/f'border-mask{mid}.glb'
    path.write_bytes(struct.pack('<4sII',b'glTF',2,28+len(raw)+len(binary))+struct.pack('<II',len(raw),0x4e4f534a)+raw+struct.pack('<II',len(binary),0x004e4942)+binary)
    p=np.array(pos); extent=np.ptp(p,axis=0)
    return {'mask':mid,'model':str(path),'sha256':hashlib.sha256(path.read_bytes()).hexdigest(),
            'width':float(extent[0]),'depth':float(extent[2]),'height':float(extent[1]),
            'observed_pixels':int(observed.sum()),'inferred_offmap_projection_pixels':int(inferred.sum()),
            'parameters':cfg,'geometry':('Nine scattered foliage layers with varied patch normals; inferred depth and own-source opacity continuation.' if volume else 'Four layers of small foliage patches; inferred internal/back depth and own-source opacity continuation.' if clustered else 'Deep lobed crown shell, no trunk; all position/depth and rear/offmap appearance inferred.')}


def main():
    scoped='--scoped-depth' in sys.argv
    complete='--complete-overlap' in sys.argv or scoped
    smooth='--smooth-volume' in sys.argv or complete
    safe='--safe-volume' in sys.argv or smooth
    volume='--volume' in sys.argv or safe
    clustered='--clustered' in sys.argv or volume
    out=O/('volume-candidate-v7' if scoped else 'volume-candidate-v6' if complete else 'volume-candidate-v5' if smooth else 'volume-candidate-v4' if safe else 'volume-candidate-v3' if volume else 'cluster-candidate-v2' if clustered else 'shell-candidate-v1');out.mkdir(exist_ok=False)
    # Centers and unobserved depth are hypotheses, not actor-mask foot lines.
    rows=[model(mid,cfg,out,clustered,volume,safe,smooth,complete,scoped) for mid,cfg in CONFIGS.items()]
    (out/'report.json').write_text(json.dumps({'status':'PRIVATE_UNREVIEWED_GEOMETRY_HYPOTHESIS','rows':rows,
        'limitations':['Single shell per crown is an initial coarse volume diagnostic; leaf-cluster refinement and source/native/contact tests remain required.',
        'In-map rear alpha follows source projection to protect leaf gaps. Oblique opacity/shape needs independent review.',
        'Off-map leaf pattern and all gray surfaces are inferred; no paid texture generation.']},indent=2)+'\n')
    print(json.dumps(rows,indent=2))


if __name__=='__main__':main()
