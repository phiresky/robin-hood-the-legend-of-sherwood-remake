"""Build a rigid, camera-plane hypothesis for the isolated weight's final owner."""
import hashlib,json,math,struct
from pathlib import Path
import numpy as np
from scipy.spatial.transform import Rotation
from scipy.spatial import ConvexHull
from PIL import Image,ImageDraw
from cart_motion_glb_survey import load,SIN,COS,LIB,OUT

def sha(b): return hashlib.sha256(b).hexdigest()

def main():
    evidence_path=OUT/'south-cart/cask-source-constraints-v1/constraints.json'
    evidence=json.loads(evidence_path.read_text()); samples=evidence['samples']; assert len(samples)==30
    scope=json.loads((OUT/'inputs/cart-scoped-inputs.json').read_text())['rows'][0]
    clocks=[]
    for mission,owner_index in [('Emb05_FoB_MP',33),('Tac19_FoB_EC',23)]:
        trace_path=OUT/'inputs/native'/mission/'trace.jsonl';raw_trace=trace_path.read_bytes();first={}
        for line in raw_trace.splitlines():
            event=json.loads(line);owner=next(o for o in event['owners']if o['source_index']==owner_index)['sprite']
            if owner['active'] and owner['row']==1:first.setdefault(owner['frame'],event['tick'])
        assert sorted(first)==list(range(30))
        local=[first[i]-first[0]for i in range(30)]
        clocks.append(dict(mission=mission,source_index=owner_index,trace_sha256=sha(raw_trace),start_tick=first[0],local_ticks=local))
    assert clocks[0]['local_ticks']==clocks[1]['local_ticks']
    native_ticks=clocks[0]['local_ticks']

    binding=next(b for b in scope['family']['physical']['applied'] if b['model_sha256'].startswith('c6e415'))
    objects=load(binding);vertices=np.concatenate([v for _,v,_ in objects]); final=samples[-1]
    center=np.array(final['screen_centroid']); y=float((vertices[:,1].min()+vertices[:,1].max())/2)
    pivot=np.array([center[0],y,(center[1]+y*COS)/SIN]);origin=np.array(binding['position']);local_pivot=pivot-origin
    final_angle=math.atan2(*final['screen_major_axis'][::-1]); keys=[]; poses=[]
    for s in samples:
        delta=np.array(s['screen_centroid'])-center
        angle=math.atan2(*s['screen_major_axis'][::-1])-final_angle
        rotation=Rotation.from_rotvec(-angle*np.array([0,SIN,COS]));matrix=rotation.as_matrix()
        translation=local_pivot+np.array([delta[0],-delta[1]*COS,delta[1]*SIN])-matrix@local_pivot
        frame=s['native_frame'];tick=native_ticks[frame]
        row=dict(native_frame=frame,local_tick=tick,translation=translation.tolist(),rotation=rotation.as_quat().tolist(),screen_angle_delta_radians=angle)
        keys.append(row);poses.append((matrix,translation))
        if frame<29 and native_ticks[frame+1]>tick+1:keys.append(dict(row,local_tick=native_ticks[frame+1]-1))
    assert np.allclose(keys[-1]['translation'],0) and np.allclose(keys[-1]['rotation'],[0,0,0,1])
    raw=(LIB/binding['model']).read_bytes();assert sha(raw)==binding['model_sha256']
    n=struct.unpack_from('<I',raw,12)[0];doc=json.loads(raw[20:20+n]);binary=bytearray(raw[28+n:]);old=bytes(binary);assert not doc.get('animations')
    root=len(doc['nodes']);scene=doc['scenes'][doc.get('scene',0)];doc['nodes'].append(dict(name='Private cask owner tail',children=scene['nodes']));scene['nodes']=[root]
    def append(rows,kind):
        while len(binary)%4:binary.append(0)
        a=np.array(rows,dtype='<f4');start=len(binary);binary.extend(a.tobytes());v=len(doc['bufferViews']);doc['bufferViews'].append(dict(buffer=0,byteOffset=start,byteLength=a.nbytes));i=len(doc['accessors']);accessor=dict(bufferView=v,componentType=5126,count=len(rows),type=kind)
        if kind=='SCALAR':accessor.update(min=[float(a.min())],max=[float(a.max())])
        doc['accessors'].append(accessor);return i
    times=append([[k['local_tick']/25]for k in keys],'SCALAR');samplers=[];channels=[]
    for prop,kind in [('translation','VEC3'),('rotation','VEC4')]:
        output=append([k[prop]for k in keys],kind);channels.append(dict(sampler=len(samplers),target=dict(node=root,path=prop)));samplers.append(dict(input=times,output=output,interpolation='LINEAR'))
    doc['animations']=[dict(name='Private isolated cask tail',samplers=samplers,channels=channels)];doc['buffers'][0]['byteLength']=len(binary);assert binary[:len(old)]==old
    encoded=json.dumps(doc,separators=(',',':')).encode();encoded+=b' '*((-len(encoded))%4);binary+=b'\0'*((-len(binary))%4)
    result=struct.pack('<4sII',b'glTF',2,28+len(encoded)+len(binary))+struct.pack('<I4s',len(encoded),b'JSON')+encoded+struct.pack('<I4s',len(binary),b'BIN\0')+binary
    dest=OUT/'south-cart/cask-tail-prototype-v1';dest.mkdir(exist_ok=True);(dest/'candidate.glb').write_bytes(result)
    contract=json.loads((LIB/scope['contract']['path']).read_text());owner=next(e for e in contract['native']['elements']if e['id']==evidence['source_owner'])
    sheet=Image.new('RGB',(900,1800),(15,25,43));draw=ImageDraw.Draw(sheet);diagnostics=[]
    for k,i in enumerate([0,7,15,23,29]):
        s=samples[i];f=owner['frames'][s['presentation_frame']];source=Image.open(LIB/f['path']).convert('RGBA');offset=np.array(owner['display_position'])+f['offset'];lo=np.array([1140,685]);scale=2
        x=0;y=k*360; canvas=Image.new('RGBA',(450,360));canvas.alpha_composite(source.resize((source.width*scale,source.height*scale)),tuple(((offset-lo)*scale).astype(int)));sheet.paste(canvas,(x,y),canvas)
        matrix,t=poses[i];faces=[];projected=[]
        for name,v,tri in objects:
            transformed=(v-origin)@matrix.T+t+origin;p=np.c_[transformed[:,0],transformed[:,2]*SIN-transformed[:,1]*COS];projected.append(p);depth=transformed[:,2]*COS+transformed[:,1]*SIN
            hull=ConvexHull(p);faces.append((float(depth.mean()),[tuple(q)for q in ((p[hull.vertices]-lo)*scale)+[450,y]]))
        for _,polygon in sorted(faces,key=lambda item:item[0]):draw.polygon(polygon,fill=(175,181,191))
        draw.text((2,y+2),f'Native frame{i}: source / projected mesh envelope',fill='white');allp=np.concatenate(projected);bounds=np.r_[allp.min(0),allp.max(0)];diagnostics.append(dict(native_frame=i,projected_bounds=bounds.tolist(),source_support_bounds=s['screen_bounds'],maximum_bbox_difference=float(np.max(np.abs(bounds-s['screen_bounds'])))))
    sheet.save(dest/'source-envelope-diagnostic.png')
    (dest/'manifest.json').write_text(json.dumps(dict(status='PRIVATE RIGID TAIL HYPOTHESIS; no suspension or full motion approval',model_sha256=sha(result),source_model_sha256=binding['model_sha256'],evidence_sha256=sha(evidence_path.read_bytes()),position=binding['position'],native_clocks=clocks,keys=keys,geometry_texture_payload_preserved=True,final_pose_identity=True,diagnostics=diagnostics,limits=['Projected review uses each mesh convex envelope; not full surface or depth review.','Camera-plane depth is an inferred hypothesis.','Missing rope and earlier primary-owner motion are not represented.','Principal-axis fit does not recover axial rotation or foreshortening.','Integer clock indices follow native owner135..165; no production contract installed.']),indent=2)+'\n')
    print(json.dumps(diagnostics))
if __name__=='__main__':main()
